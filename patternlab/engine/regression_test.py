"""Extra v3 regression tests, including spawn, persistent cache, and CUDA-mask CPU reference."""
import queue, os, time, tempfile, hashlib, json, threading, random, sqlite3, multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import engine
from engine import features,generate,make_labels,screen_many,screen_labels,fast_evaluate,evaluate,matches,config_key
from gpu_screen import build_masks,reduce_masks
from pine_export import make_pine,UnsupportedFeature
from search_config import FAMILIES
from campaign import init_worker, slice_worker

def fixture(folder,n=4200):
    folder.mkdir(parents=True); step=3600000;launch=1700000000000//step*step;t=launch+np.arange(n)*step;rng=np.random.default_rng(78);c=100*np.exp(np.cumsum(np.sin(np.arange(n)/9)*.005+rng.normal(0,.001,n)));o=np.r_[c[0],c[:-1]];a=np.c_[o,np.maximum(o,c)*1.001,np.minimum(o,c)*.999,c,rng.uniform(100,200,n)]
    with sqlite3.connect(folder/'market.sqlite') as db:
        db.executescript('CREATE TABLE meta(k TEXT PRIMARY KEY,v TEXT);CREATE TABLE candles(t INTEGER PRIMARY KEY,o REAL,h REAL,l REAL,c REAL,v REAL);CREATE TABLE funding(t INTEGER PRIMARY KEY,r REAL);CREATE TABLE oi(t INTEGER PRIMARY KEY,x REAL);CREATE TABLE btc(t INTEGER PRIMARY KEY,x REAL);')
        db.executemany('INSERT INTO meta VALUES (?,?)',[('launch',str(launch)),('cutoff',str(t[-1]+step-1)),*((k+'_done','1') for k in ('candles','funding','oi','btc'))]);db.executemany('INSERT INTO candles VALUES (?,?,?,?,?,?)',[(int(tm),*map(float,row)) for tm,row in zip(t,a)]);db.executemany('INSERT INTO funding VALUES (?,?)',[(int(tm),.00001) for tm in t[::8]]);db.executemany('INSERT INTO oi VALUES (?,?)',[(int(tm),1000+float(np.sin(i/13))) for i,tm in enumerate(t)]);db.executemany('INSERT INTO btc VALUES (?,?)',[(int(tm),float(v)) for tm,v in zip(t,c)])
    return t,a

def main():
    old=engine.DATA
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);engine.DATA=root;os.environ['BPE_DATA_DIR']=tmp
        t,a=fixture(root/'AAAUSDT_60');fixture(root/'BBBUSDT_60');n=len(a);names,X,Q,atr=features(a,int(n*.6));rng=random.Random(42);C=np.array([generate(rng,len(names),[]) for _ in range(100)],np.int64);C[0,4]=2;C[1,4]=3
        bounds=np.array([200,2520,2800,3080,3360]);cost=.00085;fund=np.zeros(n);label=make_labels(a,200,2520,cost);labels,bases,mapping=label;ids=np.array([mapping[c[11],c[0]] for c in C],np.int64)
        plain=screen_many(a,X,Q,C,200,2520,cost);mask=build_masks(np,X,Q,C,200,2520)
        np.testing.assert_array_equal(plain,screen_labels(X,Q,C,200,2520,labels,bases,ids));np.testing.assert_array_equal(plain,reduce_masks(mask,C,labels,bases,ids,200,2520,199))
        for i in range(10):np.testing.assert_array_equal(mask[i],np.array([matches(X,Q,C[i],j) for j in range(199,2520)]))
        args=(a,X,Q,atr,fund,C,bounds,cost,10,1.1);np.testing.assert_array_equal(evaluate(*args),fast_evaluate(*args,label_data=label))
        stop=threading.Event();logs=[];cfg=(5.5,3.,2.,1.05,2);r=engine.Research('AAAUSDT','60',*cfg,stop,logs.append);assert r.X.flags.writeable==False
        key='1,1,0,0,1,0,0,0,0,0,0,6,200,300,0,0';packet=r.packet(key,1.,{'summary':[2.,.55,1.2,.1,.3,40.,.6,.5,50.],'blocks':np.zeros((4,11)).tolist()});digest=r.digest;new_path=r.dbpath;r.close()
        code=make_pine(packet);assert '//@version=6' in code and 'strategy.exit' in code and 'strategy.close' in code
        p=dict(packet);p['conditions']=[{'feature':'OI change 6','operator':'>','threshold':0.}]
        try:make_pine(p)
        except UnsupportedFeature:pass
        else:raise AssertionError('External feature was silently substituted')
        # Simulate a genuine v2.2 row and existing holdout. Preserve old DB.
        for suffix in ('','-wal','-shm'):
            path=Path(str(new_path)+suffix)
            if path.exists():path.unlink()
        legacy=root/'AAAUSDT_60'/f'research_{digest}_{hashlib.sha256(str(("2.2.0",*cfg[:4])).encode()).hexdigest()[:12]}.sqlite'
        with sqlite3.connect(legacy) as db:db.execute('CREATE TABLE tested(k TEXT PRIMARY KEY,rank REAL,metrics TEXT)');db.execute('INSERT INTO tested VALUES (?,?,?)',(key,1.,json.dumps(packet['metrics'])))
        with sqlite3.connect(root/'AAAUSDT_60'/'holdout.sqlite') as db:db.execute('CREATE TABLE exams(snapshot TEXT PRIMARY KEY,candidate TEXT,research TEXT,result TEXT)');db.execute('INSERT INTO exams VALUES (?,?,?,?)',(digest,key,legacy.name,'{"passed":false}'))
        logs.clear();r=engine.Research('AAAUSDT','60',*cfg,stop,logs.append);assert r.total==1 and r.exam_cache[1]=={'passed':False};assert any('raw cache hit' in l for l in logs) and any('Feature cache: hit' in l for l in logs)
        try:r.exam(key)
        except ValueError as e:assert 'вскрыт' in str(e)
        else:raise AssertionError('Old holdout reopened')
        r.close();assert legacy.exists()
        ctx=mp.get_context('spawn')
        ev, q = ctx.Event(), ctx.Queue()
        try:
            with ProcessPoolExecutor(max_workers=2,mp_context=ctx,initializer=init_worker,initargs=(ev,q)) as pool:
                family='RSI'
                fs=[pool.submit(slice_worker,(symbol,'60'),(5.5,3.,2.,1.05,1),64,FAMILIES[family],
                                family,'Fast',64) for symbol in ('AAAUSDT','BBBUSDT')]
                deadline=time.monotonic()+120
                while not all(f.done() for f in fs) and time.monotonic()<deadline:
                    try:q.get(timeout=.3)
                    except queue.Empty:pass
                assert [f.result(timeout=1) for f in fs]==[(64,64),(64,64)]
                while True:
                    try:q.get(timeout=.1)
                    except queue.Empty:break
        finally:
            q.close()
            q.join_thread()
        r=engine.Research('AAAUSDT','60',*cfg,stop,logs.append,family='RSI');assert r.total==65 and r.progress_count==64 and r.db.execute('SELECT count(*) FROM discovery_v5').fetchone()[0]==64
        for k, in r.db.execute('SELECT k FROM tested WHERE k!=?',(key,)):
            c=list(map(int,k.split(',')));assert all('RSI' in r.names[c[2+3*j]] for j in range(c[1]))
        r.close()
    engine.DATA=old;os.environ.pop('BPE_DATA_DIR',None)
    print('PASS: reference screen equality, cross/onset masks, fixed thresholds, Pine export and unsupported feature rejection, raw+feature cache, legacy migration and locked holdout, two spawn processes, family quota, persistent full-simulation discovery')
if __name__=='__main__':mp.freeze_support();main()

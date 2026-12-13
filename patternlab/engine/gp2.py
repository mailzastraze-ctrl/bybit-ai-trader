"""Append-only GP evolution; legacy feature indices and thresholds untouched."""
import json, os, random, uuid
from pathlib import Path
import numpy as np
from extended import tree, paths, get, put, canonical, nodes, depth, ev, describe
from settings import QUANTILES, HORIZONS
from search_config import QUANTILES as _SCQ, HORIZONS as _SCH
assert QUANTILES==_SCQ and HORIZONS==_SCH, "settings and search_config grids must match"

def evolve(X,names,a,atr,funding,train,cost,legacy,budget=192,keep=32):
    from engine import direction_screen,simulate
    r=random.Random(410);split=200+int((train-200)*.65);pool=[];ledger=[];seen=set();n=len(names)
    def tup(x):return tuple(tup(v) if isinstance(v,list) else v for v in x)
    seeds=[tup(v['tree']) for v in legacy if v.get('proxy_score') is not None]
    seeds=seeds[:64];base_n=n
    if train-split<200:return [],[]
    # Genome = tree + direction, quantile, operator, horizon, stop/take/trail, onset.
    def recipe():return (r.choice([-1,1]),r.choice([2,3,7,8]),r.randrange(2),r.choice([3,6,12,24]),r.choice([150,200,300]),r.choice([200,300,400]),r.choice([0,150,250]),r.randrange(2))
    features={}; existing=set(names)
    for step in range(budget*12):
        if len(ledger)>=budget:break
        if pool and r.random()<.8:
            _,t,g=r.choice(pool[:32]);g=list(g)
            if r.random()<.65:
                donor=r.choice(pool)[1] if r.random()<.5 else tree(r,base_n,3);t=put(t,r.choice(list(paths(t))),get(donor,r.choice(list(paths(donor)))))
            if r.random()<.8:
                j=r.randrange(len(g));g[j]=recipe()[j]
            g=tuple(g)
        else:t=seeds.pop(0) if seeds else tree(r,base_n,5);g=recipe()
        t=canonical(t)
        if len(t)==1 or nodes(t)>23 or depth(t)>5 or (t,g) in seen:continue
        seen.add((t,g));score=None;screen=False;simulated=False
        # Score only the prefix through train, never selection or holdout.
        z=ev(t,X[:,:train]);ok=np.isfinite(z[200:split]);side,q,op,h,sl,tp,trail,onset=g
        if ok.sum()>=100 and np.std(z[200:split][ok])>1e-12:
            zz=np.ascontiguousarray(z.reshape(1,-1));Q=np.zeros((1,12));Q[0,:11]=np.nanquantile(z[200:split],QUANTILES)
            c=np.array([side,1,0,q,op,0,0,0,0,0,0,h,sl,tp,trail,onset],np.int64)
            screen=bool(direction_screen(a,zz,Q,c,split,train,cost))
            if screen:
                m,_=simulate(a,zz,Q,atr,funding,c,split,train,cost,False,0.,.005);simulated=True
                if m[0]>=20 and m[3]>0 and m[6]==0 and m[2]>1 and m[4]<=.35:
                    score=float(np.log(min(m[2],5))+m[5]/max(m[0],1)*10-2*m[4]+.1*np.log1p(m[0])-.005*nodes(t));pool=sorted(pool+[(score,t,g)],key=lambda x:x[0],reverse=True)[:64]
        ledger.append(dict(tree=t,genome=g,direction_pass=screen,simulated=simulated,score=score,trials=1))
    out=[]
    for score,t,g in pool:
        name='GP:'+describe(t,names)
        if name in existing:continue
        existing.add(name);out.append((name,ev(t,X),g))
        if len(out)>=keep:break
    return out,ledger

def append_gp2(folder,digest,train,a,names,X,Q,atr,funding,cost,legacy,log):
    # Cost is deliberately frozen per feature schema: different research settings
    # must not change feature indices for existing stored rules.
    path=Path(folder)/f'features_gp2_{digest}_{train}';path.mkdir(exist_ok=True);manifest=path/'manifest.json'
    def read():
        m=json.loads(manifest.read_text(encoding='utf-8'))
        if m['base']!=names:raise ValueError('GP2 legacy prefix mismatch')
        xx=np.load(path/m['X'],mmap_mode='r');qq=np.load(path/m['Q'],mmap_mode='r')
        if xx.shape!=(len(m['names']),len(a)) or qq.shape!=(len(m['names']),12):raise ValueError('GP2 cache shape mismatch')
        return m['names'],xx,qq,m['seeds'],m['ledger']
    if manifest.exists():return read()
    # Reference discovery execution is frozen for stable append-only indices.
    out,ledger=evolve(X,names,a,atr,funding,train,.00085,legacy)
    nn=names+[v[0] for v in out];seeds=[];xx=X;qq=Q
    if out:
        E=np.ascontiguousarray(np.array([v[1] for v in out]));q=np.column_stack((np.nanquantile(E[:,200:train],QUANTILES,axis=1).T,np.zeros(len(E))))
        xx=np.vstack((X,E));qq=np.vstack((Q,q))
        for i,(_,_,g) in enumerate(out,len(names)):
            side,j,op,h,sl,tp,tr,on=g;seeds.append([side,1,i,j,op,0,0,0,0,0,0,h,sl,tp,tr,on])
    token=uuid.uuid4().hex;m=dict(base=names,names=nn,ledger=ledger,seeds=seeds,reference_cost=.00085)
    for k,v in [('X',xx),('Q',qq)]:
        file=token+'-'+k+'.npy';np.save(path/file,v,allow_pickle=False);m[k]=file
    tmp=path/(token+'.json');tmp.write_text(json.dumps(m,allow_nan=False),encoding='utf-8');os.replace(tmp,manifest)
    log(f'GP2: {len(out)} новых формул, {len(ledger)} геномов (train only)');return read()

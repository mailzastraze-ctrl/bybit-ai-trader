"""Resumable public auxiliary data. Missing coverage stays NaN, never filled with future data."""
import numpy as np
import pandas as pd

def series(db, name, symbol, iv, launch, cutoff, stop, log, api, step):
    # tables are fixed internal names, never user input
    cols='t INTEGER PRIMARY KEY, x REAL' if name!='mark' else 't INTEGER PRIMARY KEY, o REAL,h REAL,l REAL,c REAL'
    db.execute(f'CREATE TABLE IF NOT EXISTS {name}({cols})')
    def get(k):
        r=db.execute('SELECT v FROM meta WHERE k=?',(k,)).fetchone();return r[0] if r else None
    def put(k,v):db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',(k,str(v)))
    if get(name+'_done')!='1':
        cursor=int(get(name+'_cursor') or cutoff); pages=0
        while cursor>=launch:
            if stop.is_set():raise InterruptedError('Остановлено')
            if name=='oi':
                oi_iv={'5':'5min','15':'15min','30':'30min','60':'1h','120':'1h','240':'4h','360':'1h','720':'4h','D':'1d'}[iv]
                p={'category':'linear','symbol':symbol,'intervalTime':oi_iv,'endTime':cursor,'limit':200}; path='/v5/market/open-interest'
            else:
                p={'category':'linear','symbol':symbol if name=='mark' else 'BTCUSDT','interval':iv,'end':cursor,'limit':1000};path='/v5/market/mark-price-kline' if name=='mark' else '/v5/market/kline'
            rows=api(path,p,stop)['list']
            if not rows:break
            if name=='oi': vals=[(int(r['timestamp']),float(r['openInterest'])) for r in rows];times=[r[0] for r in vals]
            elif name=='mark':vals=[(int(r[0]),*map(float,r[1:5])) for r in rows];times=[r[0] for r in vals]
            else:vals=[(int(r[0]),float(r[4])) for r in rows];times=[r[0] for r in vals]
            nxt=min(times)-1
            if nxt>=cursor:raise RuntimeError(f'{name}: pagination stalled')
            vals=[r for r in vals if r[0]<=cutoff and r[0]+step>=launch]
            db.executemany(f'INSERT OR REPLACE INTO {name} VALUES ('+','.join('?' for _ in range(5 if name=='mark' else 2))+')',vals)
            put(name+'_cursor',nxt);db.commit();cursor=nxt;pages+=1
            if pages%20==1:log(f'{name}: {db.execute("SELECT count(*) FROM "+name).fetchone()[0]:,} строк')
            if stop.wait(.10):raise InterruptedError('Остановлено')
        put(name+'_done',1);db.commit()
    return pd.read_sql_query(f'SELECT * FROM {name} ORDER BY t',db)

def aligned(raw,t,step,kind):
    if not len(raw):return np.full(len(t),np.nan)
    tt=raw.t.to_numpy(np.int64);v=raw.x.to_numpy(float)
    # strict previous timestamp for OI, previous completed BTC candle for BTC.
    if kind=='btc':
        idx=np.searchsorted(tt,t,side='left')-1;ok=(idx>=0)&(tt[np.maximum(idx,0)]==t-step)
    else:
        idx=np.searchsorted(tt,t,side='left')-1;ok=(idx>=0)&(t-tt[np.maximum(idx,0)]<=max(step,86400000 if step==86400000 else 14400000))
    out=np.full(len(t),np.nan);out[ok]=v[idx[ok]];return out

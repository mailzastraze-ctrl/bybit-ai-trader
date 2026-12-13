"""Causal derived features and bounded symbolic genetic search (train only)."""
import os, json, random, hashlib, tempfile
from pathlib import Path
import numpy as np
import pandas as pd
from settings import QUANTILES, FORMULA_BUDGET, FORMULA_KEEP, HORIZONS
from search_config import QUANTILES as _SCQ, HORIZONS as _SCH
assert QUANTILES==_SCQ and HORIZONS==_SCH, "settings and search_config grids must match"
OPS=('add','sub','mul','div','abs','neg','tanh','min','max')
UNARY={'abs','neg','tanh'}
def nodes(t):return 1+sum(nodes(x) for x in t[1:])
def depth(t):return 1+max((depth(x) for x in t[1:]),default=0)
def canonical(t):
    if len(t)==1:return t
    a=tuple(canonical(x) for x in t[1:]);return (t[0],*sorted(a,key=repr)) if t[0] in ('add','mul','min','max') else (t[0],*a)
def tree(r,n,d):
    if d<=1 or r.random()<.30:return (r.randrange(n),)
    op=r.choice(OPS);return (op,tree(r,n,d-1)) if op in UNARY else (op,tree(r,n,d-1),tree(r,n,d-1))
def paths(t,p=()):
    yield p
    for i,x in enumerate(t[1:],1):yield from paths(x,p+(i,))
def get(t,p):return t if not p else get(t[p[0]],p[1:])
def put(t,p,v):
    if not p:return v
    a=list(t);a[p[0]]=put(a[p[0]],p[1:],v);return tuple(a)
def ev(t,X):
    if len(t)==1:return X[t[0]]
    a=ev(t[1],X);op=t[0]
    with np.errstate(all='ignore'):
        if op in UNARY:return {'abs':np.abs,'neg':np.negative,'tanh':np.tanh}[op](a)
        b=ev(t[2],X)
        if op=='div':return np.divide(a,b,out=np.full_like(a,np.nan),where=np.abs(b)>1e-8)
        return np.clip({'add':np.add,'sub':np.subtract,'mul':np.multiply,'min':np.minimum,'max':np.maximum}[op](a,b),-1e6,1e6)
def describe(t,names):return names[t[0]] if len(t)==1 else t[0]+'('+','.join(describe(x,names) for x in t[1:])+')'
def symbolic(X,names,a,train,budget=FORMULA_BUDGET):
    # train-only future open-to-open target; discovery proxy, not an execution backtest.
    r=random.Random(403);rng=np.random.default_rng(403);ix=np.arange(200,train-2)
    if len(ix)>8192:ix=np.sort(rng.choice(ix,8192,replace=False))
    sample=X[:,ix];y=a[ix+2,0]/a[ix+1,0]-1;seen=set();pool=[];ledger=[]
    for _ in range(budget*10):
        if len(seen)>=budget:break
        if pool and r.random()<.75:
            p=r.choice(pool)[1];q=r.choice(list(paths(p))); donor=r.choice(pool)[1] if r.random()<.4 else tree(r,len(X),3); t=put(p,q,get(donor,r.choice(list(paths(donor)))))
        else:t=tree(r,len(X),4)
        t=canonical(t)
        if t in seen or nodes(t)>15 or depth(t)>4 or len(t)==1:continue
        seen.add(t);z=ev(t,sample);ok=np.isfinite(z)
        score=None
        if ok.sum()>=100 and np.std(z[ok])>1e-12:
            score=float(abs(np.corrcoef(z[ok],y[ok])[0,1])-.001*nodes(t))
            if np.isfinite(score):pool=sorted(pool+[(score,t)],key=lambda x:x[0],reverse=True)[:FORMULA_KEEP*2]
            else:score=None
        ledger.append({'tree':t,'proxy_score':score})
    out=[]
    for _,t in pool:
        z=ev(t,X);s=z[200:train];ok=np.isfinite(s)
        if ok.sum()>=100 and np.std(s[ok])>1e-12:out.append(('GP:'+describe(t,names),z))
        if len(out)>=FORMULA_KEEP:break
    return out,ledger

def append_formulas(folder,digest,train,a,names,X,Q,atr,log):
    # Original 3.0 columns and all 12 thresholds remain bit-for-bit identical.
    path=Path(folder)/f'features_v4a_{digest}_{train}';path.mkdir(exist_ok=True)
    manifest=path/'manifest.json'
    def read():
        m=json.loads(manifest.read_text(encoding='utf-8'))
        xx=np.load(path/m['X'],mmap_mode='r');qq=np.load(path/m['Q'],mmap_mode='r')
        if m['base']!=names or xx.shape!=(len(m['names']),len(a)) or qq.shape!=(len(m['names']),12):raise ValueError('Formula cache mismatch')
        return m['names'],xx,qq,atr,m['ledger']
    try:
        out=read();log('Symbolic cache: hit');return out
    except FileNotFoundError:pass
    # Invalid existing cache must not silently change indices of saved rules.
    formulas,ledger=symbolic(X,names,a,train)
    if formulas:
        E=np.ascontiguousarray(np.array([v for _,v in formulas],dtype=np.float64));q=np.column_stack((np.nanquantile(E[:,200:train],QUANTILES,axis=1).T,np.zeros(len(E))))
        XX=np.ascontiguousarray(np.vstack((X,E)));QQ=np.ascontiguousarray(np.vstack((Q,q)));nn=names+[k for k,_ in formulas]
    else:XX,QQ,nn=X,Q,names
    import uuid
    token=uuid.uuid4().hex;m={'base':names,'names':nn,'ledger':ledger}
    for k,v in [('X',XX),('Q',QQ)]:
        f=token+'-'+k+'.npy';np.save(path/f,v,allow_pickle=False);m[k]=f
    tmp=path/(token+'.json');tmp.write_text(json.dumps(m,allow_nan=False),encoding='utf-8');os.replace(tmp,manifest)
    log(f'Symbolic discovery: {len(formulas)} formulas / {len(ledger)} trials');return read()

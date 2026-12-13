"""Statistical diagnostics for aligned periodic net returns. No annualization."""
import math, sqlite3, hashlib, json, itertools
import numpy as np
from scipy.special import ndtr, ndtri
from scipy.stats import rankdata


def sharpe(x, axis=0):
    m=np.mean(x,axis=axis); s=np.std(x,axis=axis,ddof=1)
    return np.divide(m,s,out=np.zeros_like(m),where=s>1e-15)


def dsr(x, trials, reference=None):
    x=np.asarray(x,float); n,m=x.shape
    if n<30 or trials<m: raise ValueError('Need >=30 observations and trials >= columns')
    sr=sharpe(x); ref=sr if reference is None else np.asarray(reference,float)
    if len(ref)<2: raise ValueError('Need >=2 comparable trial Sharpe values')
    # Expected maximum under zero-centered normal approximation; conservative count supplied externally.
    benchmark=0. if trials==1 else np.std(ref,ddof=1)*((1-0.5772156649)*ndtri(1-1/trials)+0.5772156649*ndtri(1-1/(math.e*trials)))
    z=x-x.mean(0); std=np.sqrt(np.mean(z*z,axis=0)); u=np.divide(z,std,out=np.zeros_like(z),where=std>1e-15)
    skew=np.mean(u**3,axis=0); kurt=np.mean(u**4,axis=0)
    den=1-skew*sr+(kurt-1)*sr**2/4
    val=ndtr((sr-benchmark)*np.sqrt(n-1)/np.sqrt(np.maximum(den,1e-15)))
    val[(std<=1e-15)|(den<=0)]=np.nan
    return sr,val,float(benchmark)


def pbo(x, blocks=8):
    x=np.asarray(x,float); n,m=x.shape
    if blocks not in (4,6,8,10,12,14,16) or n//blocks<5 or m<2: raise ValueError('Insufficient PBO sample')
    # Drop earliest remainder so each CSCV block has exactly equal length.
    a=x[n%blocks:].reshape(blocks,-1,m); k=a.shape[1]; ss=(a*a).sum(1); s=a.sum(1); total=s.sum(0); total2=ss.sum(0); count=k*(blocks//2)
    def score(v,w):
        sd=np.sqrt(np.maximum((w-v*v/count)/(count-1),0)); return np.divide(v/count,sd,out=np.full_like(v,-np.inf),where=sd>1e-15)
    bad=0.; logits=[]
    for ix in itertools.combinations(range(blocks),blocks//2):
        v=s[list(ix)].sum(0); w=ss[list(ix)].sum(0); ins=score(v,w); oos=score(total-v,total2-w)
        if not np.isfinite(ins).any() or not np.isfinite(oos).any(): continue
        # Ties in selection: average over tied winners instead of arbitrary column order.
        winners=np.flatnonzero(ins==np.max(ins)); ranks=rankdata(oos,method='average'); omega=ranks[winners]/(m+1); l=np.log(omega/(1-omega)); bad+=np.mean(l<=0); logits.append(float(np.mean(l)))
    if not logits: raise ValueError('No valid PBO splits')
    return float(bad/len(logits)),len(logits)


def max_bootstrap(x, repeats=499, block=10, seed=42, batch=32):
    """Centered circular-block max-t; shared indices preserve cross-strategy dependence.
    Fixed submitted family only; not a correction for unobserved adaptive search."""
    x=np.asarray(x,float); n,m=x.shape
    if not 1<=block<=n or repeats<1: raise ValueError('Invalid bootstrap settings')
    sd=x.std(0,ddof=1); active=sd>1e-15
    if not active.any(): raise ValueError('No nonconstant return series')
    obs=np.divide(x.mean(0)*np.sqrt(n),sd,out=np.full(m,np.nan),where=active); z=x-x.mean(0); rng=np.random.default_rng(seed); exceed=np.zeros(m,int)
    # Moving-block sums; no full bootstrap path tensor.
    ext=np.concatenate((z,z[:block-1]),axis=0); cs=np.vstack([np.zeros((1,m)),np.cumsum(ext,axis=0)]); sums=cs[block:block+n]-cs[:n]; q,r=divmod(n,block)
    if r: partial=cs[r:r+n]-cs[:n]
    for start in range(0,repeats,batch):
        b=min(batch,repeats-start); counts=np.zeros((b,n)); ids=rng.integers(n,size=(b,q)); np.add.at(counts,(np.repeat(np.arange(b),q),ids.ravel()),1); v=counts@sums
        if r:v+=partial[rng.integers(n,size=b)]
        mx=np.max(v[:,active]/(np.sqrt(n)*sd[active]),axis=1); exceed+=np.sum(mx[:,None]>=obs[None,:],axis=0)
    result=(exceed+1)/(repeats+1);result[~active]=np.nan
    return result


class Ledger:
    def __init__(self,path):
        self.db=sqlite3.connect(path,timeout=30);self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('CREATE TABLE IF NOT EXISTS trials(scope TEXT, key TEXT, status TEXT, sharpe REAL, PRIMARY KEY(scope,key))')
    def record(self,scope,rows):
        self.db.executemany('INSERT INTO trials VALUES(?,?,?,?) ON CONFLICT(scope,key) DO UPDATE SET status=excluded.status,sharpe=excluded.sharpe',[(scope,*r) for r in rows]);self.db.commit()
    def count(self,scope):return self.db.execute('SELECT COUNT(*) FROM trials WHERE scope=?',(scope,)).fetchone()[0]
    def close(self):self.db.close()

def pbo_block_moments(sums, squares, observations, batch=4096):
    """Exact CSCV for a fixed complete cohort using bounded-memory two-pass ranking.

    Input rows are candidates, columns equal-length time blocks. Constant
    overall strategies must already be removed. Exact ties in selection use
    first candidate in persistent rowid order; OOS ties use average rank.
    """
    n,blocks=sums.shape
    if n<2 or blocks<4 or blocks%2 or observations<5:raise ValueError('Insufficient cohort')
    combos=list(itertools.combinations(range(blocks),blocks//2)); design=np.zeros((blocks,len(combos)))
    for i,ix in enumerate(combos):design[list(ix),i]=1
    count=observations*(blocks//2)
    def scores(s,w):
        sd=np.sqrt(np.maximum((w-s*s/count)/(count-1),0));return np.divide(s/count,sd,out=np.full_like(s,-np.inf),where=sd>1e-15)
    def chunk(i):
        a=np.asarray(sums[i:i+batch]);b=np.asarray(squares[i:i+batch]);s=a@design;w=b@design
        return scores(s,w),scores(a.sum(1)[:,None]-s,b.sum(1)[:,None]-w)
    best=np.full(len(combos),-np.inf);chosen=best.copy();any_oos=np.zeros(len(combos),bool)
    for i in range(0,n,batch):
        ins,oos=chunk(i);idx=np.argmax(ins,axis=0);col=np.arange(len(combos));candidate=ins[idx,col];take=candidate>best;best[take]=candidate[take];chosen[take]=oos[idx,col][take];any_oos|=np.isfinite(oos).any(0)
    less=np.zeros(len(combos),np.int64);equal=less.copy()
    for i in range(0,n,batch):
        _,oos=chunk(i);less+=(oos<chosen).sum(0);equal+=(oos==chosen).sum(0)
    ok=np.isfinite(best)&any_oos
    if not ok.any():raise ValueError('No valid CSCV splits')
    rank=less+(equal+1)/2
    return float(np.mean(rank[ok]/(n+1)<=.5)),int(ok.sum())

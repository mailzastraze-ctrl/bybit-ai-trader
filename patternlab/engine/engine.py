"""Local research engine. No keys, no orders. UTC throughout."""
import os, time, json, hashlib, sqlite3, random, math
from pathlib import Path
import numpy as np
import pandas as pd
from numba import njit, prange, set_num_threads, config
from indicators import INDICATOR_SCHEMA, append_indicators
from search_config import BATCH, PARENT_REFRESH, SIBLINGS, HORIZONS, QUANTILES, FAMILIES, OPS, FEATURE_SCHEMA
from feature_cache import load_features
from market_data import INTERVALS, api, dbopen, download as download_market, interval_ms, snapshot_info
from settings import slippage_atr_mult as ATR_SLIP, liq_threshold as LIQ_THRESHOLD

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("BPE_DATA_DIR", str(ROOT / "data")))
DATA.mkdir(parents=True, exist_ok=True)
VERSION = "6.0.0"
STORAGE_VERSION = "4.0.1"  # Preserve original rule indices and database identity.
NCOND = 3


def download(symbol, iv, stop, log):
    return download_market(DATA, symbol, iv, stop, log, api, dbopen)


def features(a,train_end,aux=None):
    o,h,l,c,v=(pd.Series(a[:,i]) for i in range(5)); prev=c.shift(); tr=pd.concat([h-l,(h-prev).abs(),(l-prev).abs()],axis=1).max(axis=1); atr=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    feats={}; eps=1e-15
    # Reuse identical causal inputs and only rolling results used again by another feature.
    ret1=c.pct_change(); delta=c.diff(); gains=delta.clip(lower=0); losses=-delta.clip(upper=0)
    body=(c-o)/atr; abs_delta=delta.abs(); prev_h=h.shift(); prev_l=l.shift()
    positive=(ret1>0).astype(float); ret_lag=ret1.shift(); positive_lag=positive.shift()
    volume_ret=v.pct_change(fill_method=None)
    means={}; stds={}; volatilities={}; volume_means={}; returns={}
    def cached(store, p, make, shared):
        if p not in shared:return make(p)
        if p not in store:store[p]=make(p)
        return store[p]
    def cmean(p):return cached(means,p,lambda n:c.rolling(n).mean(),(12,24,48))
    def cstd(p):return cached(stds,p,lambda n:c.rolling(n).std(),(12,24,48))
    def volatility(p):return cached(volatilities,p,lambda n:ret1.rolling(n).std(),(6,24,96))
    def vmean(p):return cached(volume_means,p,lambda n:v.rolling(n).mean(),(6,24,96))
    def ret(p):return ret1 if p==1 else cached(returns,p,lambda n:c.pct_change(n),(6,24,96))
    def add(n,x): feats[n]=x.replace([np.inf,-np.inf],np.nan).to_numpy(float)
    add('body / ATR',(c-o)/atr); add('upper wick / ATR',(h-pd.concat([o,c],axis=1).max(axis=1))/atr); add('lower wick / ATR',(pd.concat([o,c],axis=1).min(axis=1)-l)/atr); add('close location',(c-l)/(h-l+eps)); add('range / ATR',(h-l)/atr); add('ATR / price',atr/c)
    for p in [3,6,12,24,48,96,200]:
        r=ret(p); ma=cmean(p); sd=cstd(p); hi=prev_h.rolling(p).max(); lo=prev_l.rolling(p).min(); up=gains.ewm(alpha=1/p,adjust=False,min_periods=p).mean(); dn=losses.ewm(alpha=1/p,adjust=False,min_periods=p).mean()
        add(f'return {p}',r); add(f'zscore {p}',(c-ma)/(sd+eps)); add(f'RSI {p}',100*up/(up+dn+eps)); add(f'volume ratio {p}',v/(vmean(p)+eps)); add(f'breakout high {p}',(c-hi)/atr); add(f'breakout low {p}',(c-lo)/atr); add(f'EMA distance {p}',(c-c.ewm(span=p,adjust=False,min_periods=p).mean())/atr); add(f'volatility {p}',volatility(p)); add(f'path efficiency {p}',(c-c.shift(p)).abs()/(abs_delta.rolling(p).sum()+eps))
    for lag in [1,2,3,5,8]:
        add(f'body lag {lag}',body.shift(lag)); add(f'return lag {lag}',ret1.shift(lag))
    m=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    add('MACD 12/26',m/atr)
    add('MACD histogram 12/26/9',(m-m.ewm(span=9,adjust=False).mean())/atr)
    for p in [6,24,96]:
        add(f'volatility regime {p}',volatility(p)/(volatility(p*4)+eps))
        add(f'volume shock {p}',(v-vmean(p))/(v.rolling(p).std()+eps))
        add(f'return acceleration {p}',ret(p)-ret(p).shift(p))
    for p in [4,8,16,32,64]:
        r=ret1
        add(f'positive return fraction {p}',positive.rolling(p,min_periods=p).mean())
        add(f'lag1 autocorrelation {p}',r.rolling(p).corr(ret_lag))
        add(f'return skew {p}',r.rolling(p).skew())
        add(f'body imbalance {p}',body.rolling(p).sum()/(body.abs().rolling(p).sum()+eps))
        add(f'compression {p}',(h.rolling(p).max()-l.rolling(p).min())/(atr*p))
        add(f'volume-price correlation {p}',r.rolling(p).corr(volume_ret))
    for kind,values in sorted((aux or {}).items()):
        z=pd.Series(values)
        if z.iloc[200:train_end].notna().sum()<100:continue
        if kind=='funding':add('last settled funding',z);add('funding change',z.diff(6))
        elif kind=='oi':
            for p in [1,6,24,96]:
                r=z.pct_change(p,fill_method=None);add(f'OI change {p}',r);add(f'OI price divergence {p}',r-ret(p))
        elif kind=='btc':
            for p in [6,24,96]:
                r=z.pct_change(p,fill_method=None);add(f'BTC return {p}',r);add(f'relative BTC return {p}',ret(p)-r);add(f'BTC correlation {p}',ret1.rolling(p).corr(z.pct_change(fill_method=None)))
    def valid(v):
        z=v[200:train_end]; return np.isfinite(z).sum()>=100 and np.nanmax(z)>np.nanmin(z)
    feats={k:v for k,v in feats.items() if valid(v)}
    # Append causal features; never reorder the existing v2.2 prefix.
    old=dict(feats)
    for name in ('RSI 6','RSI 12','RSI 24','zscore 12','zscore 24','zscore 48','MACD 12/26','MACD histogram 12/26/9','EMA distance 24','volatility regime 24','volume ratio 24'):
        if name in old:
            z=pd.Series(old[name]);add(name+' slope 3',z-z.shift(3));add(name+' slope 8',z-z.shift(8))
    for x,y in [('RSI 6','RSI 24'),('zscore 12','zscore 48'),('EMA distance 12','EMA distance 48'),('MACD 12/26','MACD histogram 12/26/9'),('return 6','return 24')]:
        if x in old and y in old:add(x+' minus '+y,pd.Series(old[x])-pd.Series(old[y]))
    for x,y in [('volatility 6','volatility 24'),('volume ratio 6','volume ratio 24'),('ATR / price','volatility 24')]:
        if x in old and y in old:
            denom=pd.Series(old[y]);add(x+' divided by '+y,pd.Series(old[x])/denom.where(denom.abs()>eps))
    for n in (12,24,48):
        mid=cmean(n);sd=cstd(n);add(f'bollinger width {n}',4*sd/(mid+eps));add(f'bollinger position {n}',(c-mid)/(2*sd+eps))
    for n in (12,24,48):
        r=positive;prob=r.rolling(n).mean().clip(eps,1-eps)
        add(f'direction entropy {n}',-(prob*np.log2(prob)+(1-prob)*np.log2(1-prob)))
        # Mutual information of current return sign vs previous return sign, trailing window only.
        x=r;y=positive_lag;mi=pd.Series(0.,index=r.index);px=x.rolling(n).mean();py=y.rolling(n).mean()
        for u in (0,1):
            for w in (0,1):
                joint=((x==u)&(y==w)).astype(float).rolling(n).mean();prod=(px if u else 1-px)*(py if w else 1-py)
                mi=mi+joint*np.log2((joint+eps)/(prod+eps))
        add(f'sign mutual information {n}',mi)
    for name in ('RSI 12','zscore 24','MACD histogram 12/26/9','volatility regime 24'):
        if name in old:
            for lag in (1,3):add(name+f' previous {lag}',pd.Series(old[name]).shift(lag))
    feats={k:v for k,v in feats.items() if k in old or valid(v)}
    X=np.ascontiguousarray(np.array(list(feats.values()),dtype=np.float64)); thresholds=np.ascontiguousarray(np.column_stack((np.nanquantile(X[:,200:train_end],QUANTILES,axis=1).T,np.zeros(len(X)))))
    return list(feats),X,thresholds,atr.to_numpy(float)

# vector integer encoding: direction, condition count, 3 triples (feature, quantile, > or <), horizon, stop ATR x100, take ATR x100, trail ATR x100, signal mode (state / onset)
@njit(cache=True,nogil=True)
def matches(X,Q,c,i):
    if i<200:return False
    for k in range(c[1]):
        j=2+3*k; x=X[c[j],i]; q=Q[c[j],c[j+1]]
        if not np.isfinite(x) or not np.isfinite(q):return False
        op=c[j+2]
        if op==1:
            if x<=q:return False
        elif op==0:
            if x>=q:return False
        else:
            prev=X[c[j],i-1]
            if not np.isfinite(prev):return False
            if op==2:
                if not (prev<=q and x>q):return False
            elif not (prev>=q and x<q):return False
    return True

@njit(cache=True,nogil=True)
def simulate(a,X,Q,atr,funding,c,start,end,cost,detail=False,
             slippage_atr_mult=None,liq_threshold=LIQ_THRESHOLD,baseline_override=-1.):
    # Legacy zero-cost direct calls stay frictionless. Research passes settings explicitly.
    if slippage_atr_mult is None:
        slippage_atr_mult=ATR_SLIP if cost!=0. else 0.
    # fixed-notional 1x return, single position, signal at close -> next open. No boundary crossing.
    n=0; wins=0; grosspos=0.; grossneg=0.; sm=0.; logeq=0.; peak=0.; dd=0.; bad=0; fsum=0.; events=0; evwins=0; baseline=0; bn=0
    if detail:
        out=np.empty((end-start,5),np.float64)
    else: out=np.empty((0,5),np.float64)
    side=c[0]; horizon=c[11]; i=max(start,200); last=end-1
    # unconditional direction for same horizon and costs (overlap; descriptive only)
    if baseline_override < 0.:
        for j in range(i,last-horizon+1):
            r=side*(a[j+horizon,3]/a[j+1,0]-1.)-2*cost
            bn+=1; baseline+=r>0
        baseline_override = baseline/max(bn,1)
    # Measure direction on non-overlapping, fixed-horizon signal windows, independent of exits.
    j=i
    while j+horizon<end:
        if matches(X,Q,c,j) and (c[15]==0 or not matches(X,Q,c,j-1)):
            events+=1; evwins+=side*(a[j+horizon,3]/a[j+1,0]-1.)-2*cost>0
            j+=horizon
        else:j+=1
    while i<last:
        if not matches(X,Q,c,i) or (c[15]==1 and matches(X,Q,c,i-1)) or not np.isfinite(atr[i]) or atr[i]<=0:
            i+=1; continue
        e=i+1; z=e+horizon-1
        if z>=end: break
        liquidated=False; entry=a[e,0]; st=entry-side*atr[i]*c[12]/100.; tp=entry+side*atr[i]*c[13]/100.; trail=atr[i]*c[14]/100.; best=entry; carry=0.; ex=z; price=a[z,3]
        # One adverse price offset per fill, normalized by the raw entry.
        fill_slip=slippage_atr_mult*atr[i]/entry
        for j in range(e,z+1):
            op,hi,lo,cl=a[j,0],a[j,1],a[j,2],a[j,3]
            # conservative funding allocation: same-bar funding charged if held; exact intrabar time unknown
            carry+=side*funding[j]*op/entry
            adverse=lo if side==1 else hi
            # Opening gap first; otherwise compare stop and liquidation along adverse path.
            if 1.+side*(op/entry-1.)-cost*(1.+op/entry)-2.*fill_slip-carry<=liq_threshold*op/entry:
                ex=j;price=op;liquidated=True;break
            hit_stop=(side==1 and lo<=st) or (side==-1 and hi>=st)
            probe=st if hit_stop else adverse
            if 1.+side*(probe/entry-1.)-cost*(1.+probe/entry)-2.*fill_slip-carry<=liq_threshold*probe/entry:
                # Favorable opening take or adverse opening stop precedes later extremes.
                if not ((side==1 and (op<=st or op>=tp)) or (side==-1 and (op>=st or op<=tp))):
                    ex=j;price=probe;liquidated=True;break
            # Conservative intrabar drawdown: adverse excursion before exit, bounded by stop.
            opening_exit=(side==1 and (op<=st or op>=tp)) or (side==-1 and (op>=st or op<=tp))
            ddpx=op if opening_exit else probe
            ddret=side*(ddpx/entry-1.)-cost*(1.+ddpx/entry)-2.*fill_slip-carry
            dd=max(dd,1.-math.exp(max(-100.,logeq+math.log(max(1e-44,1.+ddret))-peak)))
            if side==1:
                if op<=st:price=op; ex=j; break
                if op>=tp:price=tp; ex=j; break
                if lo<=st:price=st; ex=j; break
                if hi>=tp:price=tp; ex=j; break
                best=max(best,hi)
                if trail>0:st=max(st,best-trail)
            else:
                if op>=st:price=op; ex=j; break
                if op<=tp:price=tp; ex=j; break
                if hi>=st:price=st; ex=j; break
                if lo<=tp:price=tp; ex=j; break
                best=min(best,lo)
                if trail>0:st=min(st,best+trail)
            markret=side*(cl/entry-1.)-cost*(1.+cl/entry)-2.*fill_slip-carry
            peak=max(peak,logeq+math.log(max(1e-44,1.+markret)))
        ret=side*(price/entry-1.)-cost*(1.+price/entry)-2.*fill_slip-carry
        if liquidated or 1.+ret<=liq_threshold*price/entry:ret=-1.
        fsum+=carry; sm+=ret; n+=1
        if ret>0:wins+=1; grosspos+=ret
        else:grossneg-=ret
        if ret<=-1:bad+=1; logeq=-100.
        else:logeq+=math.log1p(ret)
        peak=max(peak,logeq); dd=max(dd,1.-math.exp(max(-100.,logeq-peak)))
        if detail:out[n-1,0]=e;out[n-1,1]=ex;out[n-1,2]=ret;out[n-1,3]=entry;out[n-1,4]=price
        i=ex+1
        if bad:break
    pf=grosspos/max(grossneg,1e-12) if n else 0.
    return np.array([n,wins,pf,sm,dd,logeq,bad,fsum,events,evwins,baseline_override]),out[:n] if detail else out

@njit(cache=True,nogil=True)
def direction_screen(a,X,Q,c,start,end,cost):
    h=c[11];side=c[0]; n=0;wins=0;bn=0;bw=0;j=start
    for i in range(start,end-h):
        bw+=side*(a[i+h,3]/a[i+1,0]-1)>2*cost;bn+=1
    while j+h<end:
        if matches(X,Q,c,j) and (c[15]==0 or not matches(X,Q,c,j-1)):
            n+=1;wins+=side*(a[j+h,3]/a[j+1,0]-1)>2*cost;j+=h
        else:j+=1
    return n>=30 and wins/max(n,1)>=.53 and wins/max(n,1)>bw/max(bn,1)+.01

@njit(cache=True,nogil=True,parallel=True)
def evaluate(a,X,Q,atr,funding,C,bounds,cost,mintr,pfmin,slippage_atr_mult=None,liq_threshold=LIQ_THRESHOLD):
    out=np.zeros((len(C),4,11),np.float64)
    for i in prange(len(C)):
        if not direction_screen(a,X,Q,C[i],bounds[0],bounds[1],cost):continue
        m,_=simulate(a,X,Q,atr,funding,C[i],bounds[0],bounds[1],cost,False,slippage_atr_mult,liq_threshold); out[i,0]=m
        if m[0]<mintr or m[2]<pfmin or m[3]<=0 or m[4]>.5 or m[6]>0:continue
        for k in range(3):
            m,_=simulate(a,X,Q,atr,funding,C[i],bounds[k+1],bounds[k+2],cost,False,slippage_atr_mult,liq_threshold); out[i,k+1]=m
    return out

@njit(cache=True,nogil=True,parallel=True)
def screen_many(a,X,Q,C,start,end,cost):
    out=np.zeros(len(C),np.bool_)
    for i in prange(len(C)):
        out[i]=direction_screen(a,X,Q,C[i],start,end,cost)
    return out

@njit(cache=True,nogil=True,parallel=True)
def screen_labels(X,Q,C,start,end,labels,baselines,ids):
    out=np.zeros(len(C),np.bool_)
    for k in prange(len(C)):
        c=C[k];h=c[11];idx=ids[k];j=start;n=0;wins=0
        while j+h<end:
            if matches(X,Q,c,j) and (c[15]==0 or not matches(X,Q,c,j-1)):
                n+=1;wins+=labels[idx,j-start];j+=h
            else:j+=1
        out[k]=n>=30 and wins/max(n,1)>=.53 and wins/max(n,1)>baselines[idx]+.01
    return out

def make_labels(a,start,end,cost):
    labels=np.zeros((len(HORIZONS)*2,end-start),dtype=np.bool_);bases=np.zeros(len(labels));mapping={}
    for i,(h,side) in enumerate((h,s) for h in HORIZONS for s in (-1,1)):
        mapping[h,side]=i
        if end-start<=h:continue
        v=side*(a[start+h:end,3]/a[start+1:end-h+1,0]-1)>2*cost
        labels[i,:len(v)]=v;bases[i]=np.count_nonzero(v)/len(v)
    return labels,bases,mapping

@njit(cache=True,nogil=True,parallel=True)
def evaluate_screened(a,X,Q,atr,funding,C,bounds,cost,mintr,pfmin,passed,slippage_atr_mult=None,liq_threshold=LIQ_THRESHOLD):
    out=np.zeros((len(C),4,11),np.float64)
    for i in prange(len(C)):
        if not passed[i]:continue
        m,_=simulate(a,X,Q,atr,funding,C[i],bounds[0],bounds[1],cost,False,slippage_atr_mult,liq_threshold);out[i,0]=m
        if m[0]<mintr or m[2]<pfmin or m[3]<=0 or m[4]>.5 or m[6]>0:continue
        for k in range(3):
            m,_=simulate(a,X,Q,atr,funding,C[i],bounds[k+1],bounds[k+2],cost,False,slippage_atr_mult,liq_threshold);out[i,k+1]=m
    return out

def entry_key(c):return tuple(c[:12])+ (int(c[15]),)

def fast_evaluate(a,X,Q,atr,funding,C,bounds,cost,mintr,pfmin,cache=None,label_data=None,gpu=None,slippage_atr_mult=None,liq_threshold=LIQ_THRESHOLD):
    # Screen once per distinct rule/direction/horizon, not once per SL/TP variant.
    cache={} if cache is None else cache
    missing={entry_key(c):c for c in C if entry_key(c) not in cache}
    if missing:
        M=np.array(list(missing.values()),dtype=np.int64)
        if label_data is not None and all((c[11],c[0]) in label_data[2] for c in M):
            labels,bases,mapping=label_data;ids=np.array([mapping[c[11],c[0]] for c in M],np.int64)
            results=gpu.screen(M,int(bounds[0]),int(bounds[1]),labels,bases,ids) if gpu is not None else screen_labels(X,Q,M,bounds[0],bounds[1],labels,bases,ids)
        else:results=screen_many(a,X,Q,M,bounds[0],bounds[1],cost)
        cache.update(zip(missing,results))
    passed=np.array([cache[entry_key(c)] for c in C],dtype=np.bool_)
    return gpu.evaluate(a,X,Q,atr,funding,C,bounds,cost,mintr,pfmin,passed,slippage_atr_mult,liq_threshold) if gpu is not None and hasattr(gpu,"evaluate") else evaluate_screened(a,X,Q,atr,funding,C,bounds,cost,mintr,pfmin,passed,slippage_atr_mult,liq_threshold)

def warmup(threads=2):
    # Same array mutability/layout as production (read-only mmap inputs).
    set_num_threads(max(1,min(threads,config.NUMBA_NUM_THREADS)))
    a=np.ones((240,5),np.float64);X=np.ones((2,240));Q=np.zeros((2,12));atr=np.ones(240);f=np.zeros(240)
    for z in (X,Q,atr):z.flags.writeable=False
    C=np.array([[1,1,0,0,1,0,0,0,0,0,0,2,100,100,0,0]],np.int64);bounds=np.array([200,210,220,230,240],np.int64)
    fast_evaluate(a,X,Q,atr,f,C,bounds,.00085,1,1.2,label_data=make_labels(a,200,210,.00085));simulate(a,X,Q,atr,f,C[0],200,240,.00085,True)
    simulate(a,X,Q.copy(),atr,f,C[0],200,240,.00085,False)
    from portfolio import trades_leveraged
    trades_leveraged(a,a[:,:4].copy(),X,Q,atr,f,C[0],200,240,.00085,1.,.005)

def config_key(c): return ','.join(map(str,c))
def normalize(c):
    if len(c)!=16:raise ValueError("Configuration must contain 16 fields")
    c[:]=list(map(int,c));n=max(1,min(3,c[1]))
    triples=sorted(set(tuple(c[2+3*k:5+3*k]) for k in range(n)))
    if not triples:triples=[(0,0,1)]
    triples=triples[:3]
    c[1]=len(triples); c[2:11]=[x for tr in triples for x in tr]+[0]*(9-3*len(triples))
    c[0]=1 if c[0]>=0 else -1
    c[11]=int(c[11]); c[12]=int(c[12]); c[13]=int(c[13]); c[14]=int(c[14]); c[15]=1 if c[15] else 0
    return c

def generation_pool(nf,parents,allowed=None):
    pool=list(range(nf) if allowed is None else allowed);pool_set=set(pool)
    if not pool:raise ValueError('Нет доступных признаков для генерации')
    # Validate once per parent refresh in the hot loop; direct callers still validate every call.
    safe_parents=[p for p in parents if len(p)==16 and 1<=p[1]<=3 and all(p[2+3*j] in pool_set for j in range(p[1]))] if parents else []
    return pool,pool_set,safe_parents

def generate(rng,nf,parents,allowed=None,trials=0,names=None,family="All",_prepared=None):
    pool,pool_set,safe_parents=generation_pool(nf,parents,allowed) if _prepared is None else _prepared
    def atom():return [rng.choice(pool),rng.randrange(11),rng.choices([0,1,2,3],[4,4,1,1])[0]]
    exploit=min(.82,.48+.34*trials/100000)
    if safe_parents and rng.random()<exploit:
        c=list(rng.choice(safe_parents)); action=rng.randrange(7)
        if action==0:c[0]*=-1
        elif action==1:
            old=c[1];c[1]=rng.randint(1,3)
            for k in range(old,c[1]):c[2+3*k:5+3*k]=atom()
        elif action==2:
            k=rng.randrange(c[1]); c[2+3*k:5+3*k]=atom()
        elif action==3:
            k=rng.randrange(c[1]); q=c[3+3*k]
            # Fixed zero threshold (index 11) stays zero; perturb only quantile slots 0..10.
            if q!=11:c[3+3*k]=max(0,min(10,q+rng.choice([-2,-1,1,2])))
        elif action==4:c[11]=rng.choice(HORIZONS)
        elif action==5:c[rng.choice([12,13,14])]=rng.choice([100,150,200,250,300,400,500,600])
        else:c[15]=1-c[15]
    else:
        c=[rng.choice([-1,1]),rng.choice([1,1,2,2,3])]+[x for _ in range(3) for x in atom()]+[rng.choice(HORIZONS),rng.choice([100,150,200,250,300,400,500]),rng.choice([100,150,200,250,300,400,500,600]),rng.choice([0,0,150,250,400]),rng.randrange(2)]
    if family=='MACD / zero-side' and names and rng.random()<.35 and 'MACD 12/26' in names and 'MACD histogram 12/26/9' in names:
        mi,hi=names.index('MACD 12/26'),names.index('MACD histogram 12/26/9')
        if mi in pool_set and hi in pool_set:
            c[1]=2;c[2:8]=[mi,11,1 if c[0]==1 else 0,hi,11,2 if c[0]==1 else 3];c[15]=0
    return normalize(c)

def score(m,months,minfreq,minpf):
    # m[0] training, m[1:] selection blocks; selection metrics are not holdout evidence
    if m[0,0]<=0:return None
    v=m[1:]; count=v[:,0].sum(); freq=count/sum(months[1:]); wr=v[:,1].sum()/max(count,1)
    if (v[:,0]<8).any() or (v[:,3]<=0).any() or (v[:,2]<minpf).any() or (v[:,4]>.35).any() or (v[:,6]>0).any() or freq<minfreq:return None
    if m[0,0]/months[0]<minfreq:return None
    # Directional objective: observed >55% after costs, better than asset baseline.
    event_n=v[:,8].sum(); event_p=v[:,9].sum()/max(event_n,1); base=float(np.average(v[:,10],weights=np.maximum(v[:,8],1)))
    if event_n<40 or event_p<.55 or event_p<=base+.02:return None
    # worst block PF, return consistency, trades and drawdown; reward above-baseline direction only modestly
    robust=float(np.min(v[:,2])); dd=float(np.max(v[:,4])); growth=float(v[:,5].sum()); monthly=v[:,5]/np.array(months[1:]); consistency=float(np.min(monthly));
    rank=2*math.log(min(robust,5))+2*consistency+min(growth/sum(months[1:]),.5)+.15*math.log1p(freq)-3*dd+2*(event_p-base)
    return rank, [float(freq),float(wr),robust,dd,growth,float(count),float(event_p),base,float(event_n)]

def bootstrap(trades,t,iv,seed=42,start=None,end=None):
    # non-overlapping calendar blocks, including inactive periods, then resample blocks
    if trades is None:return None
    try:trades=np.asarray(trades,dtype=np.float64);t=np.asarray(t)
    except (TypeError,ValueError):return None
    if trades.ndim!=2 or trades.shape[0]<20 or trades.shape[1]<3 or t.ndim!=1 or not len(t) or not np.isfinite(trades[:,[0,2]]).all():return None
    if start is not None and not 0<=start<len(t):return None
    if end is not None and not 0<end<=len(t):return None
    if start is not None and end is not None and end<=start:return None
    step=interval_ms(iv); day=86400000; length=max(7*day,96*step)
    if np.any(trades[:,0]<0) or np.any(trades[:,0]>=len(t)) or np.any(trades[:,0]!=np.floor(trades[:,0])):return None
    entries=trades[:,0].astype(int)
    idx=(t[entries]-t[0])//length
    first=int((t[start]-t[0])//length) if start is not None else int(idx.min()); last=int((t[end-1]-t[0])//length) if end is not None else int(idx.max())
    if last<first or idx.min()<first or idx.max()>last:return None
    blocks=np.bincount(idx-first,weights=trades[:,2],minlength=last-first+1); rng=np.random.default_rng(seed)
    logs=np.bincount(idx-first,weights=np.log1p(np.maximum(trades[:,2],-.999999)),minlength=last-first+1)
    if len(blocks)<8:return None
    vals=np.empty(2000); dds=np.empty(2000); finals=np.empty(2000)
    for i in range(0,len(vals),256):
        j=min(i+256,len(vals));take=rng.integers(0,len(blocks),size=(j-i,len(blocks)))
        vals[i:j]=blocks[take].mean(axis=1);eq=np.column_stack((np.zeros(j-i),np.cumsum(logs[take],axis=1)));dds[i:j]=1.-np.exp(np.min(eq-np.maximum.accumulate(eq,axis=1),axis=1));finals[i:j]=eq[:,-1]
    return {'block_close_dd_p95':float(np.quantile(dds,.95)),'log_growth_p05':float(np.quantile(finals,.05)),'blocks':len(blocks),'lower_mean_block':float(np.quantile(vals,.025)),'upper_mean_block':float(np.quantile(vals,.975)),'positive_fraction':float(np.mean(vals>0))}

def feature_bundle(folder, digest, train, a, aux, funding, log):
    from extended import append_formulas
    from gp2 import append_gp2

    names, X, Q, atr = load_features(folder, digest, train, a, aux, features, log)
    names, X, Q, atr, gp1 = append_formulas(folder, digest, train, a, names, X, Q, atr, log)
    names, X, Q, seeds, gp2 = append_gp2(folder, digest, train, a, names, X, Q, atr, funding, .00085, gp1, log)
    names, X, Q = append_indicators(folder, digest, train, a, names, X, Q, atr, log)
    return names, X, Q, atr, seeds, gp1, gp2


class Research:
    def __init__(self,symbol,iv,fee,slip,minfreq,minpf,threads,stop,log,family="All",backend="CPU",gate_mode="Off"):
        self.symbol=symbol;self.iv=iv;self.fee=fee;self.slip=slip;self.cost=(fee+slip)/10000;self.minfreq=minfreq;self.minpf=minpf;self.stop=stop;self.log=log
        self.folder,self.t,self.a,self.funding,self.digest,self.aux=download(symbol,iv,stop,log); n=len(self.t); self.train=int(n*.6); self.lock=int(n*.8)
        self.bounds=np.array([200,self.train,self.train+(self.lock-self.train)//3,self.train+2*(self.lock-self.train)//3,self.lock],np.int64)
        self.months=[max((self.t[b-1]-self.t[a])/2629800000,.01) for a,b in zip(self.bounds[:-1],self.bounds[1:])]
        self.coverage = snapshot_info(self.folder)
        (self.names, self.X, self.Q, self.atr, self.gp_seeds,
         self.formula_ledger, self.gp2_ledger) = feature_bundle(self.folder, self.digest, self.train, self.a, self.aux, self.funding, log)
        self.gate_mode, self.gate_error = gate_mode, None
        if gate_mode not in ("Off", "Fast", "Full"):
            raise ValueError("Неизвестный режим статистической проверки.")
        self.family = family
        self.allowed = [i for i, name in enumerate(self.names) if np.isfinite(self.Q[i, 0]) and
                        (not FAMILIES.get(family) or any(token.lower() in name.lower() for token in FAMILIES[family]))]
        self.screen_cache, self.wf_cache = {}, {}
        self.label_data = make_labels(self.a, int(self.bounds[0]), int(self.bounds[1]), self.cost)
        if family=='Pine compatible':
            from pine_export import supported_feature
            self.allowed = [i for i in self.allowed if supported_feature(self.names[i])]
        self.gpu=None
        if backend in ('Auto','CUDA'):
            try:
                from gpu_execution import CudaEngine
                self.gpu=CudaEngine(self.X,self.Q);self.log('CUDA: screen + simulation, CPU parity guard')
            except Exception as e:self.log(f'CUDA недоступна, CPU fallback: {e}')
        if not self.allowed:raise ValueError('В выбранной семье нет доступных признаков для этого снимка')
        set_num_threads(max(1,min(threads,config.NUMBA_NUM_THREADS)))
        self.dbpath=self.folder/f'research_{self.digest}_{hashlib.sha256(str((STORAGE_VERSION,fee,slip,minfreq,minpf)).encode()).hexdigest()[:12]}.sqlite'
        self.db=dbopen(self.dbpath); self.db.executescript('CREATE TABLE IF NOT EXISTS tested(k TEXT PRIMARY KEY,rank REAL,metrics TEXT); CREATE INDEX IF NOT EXISTS rank_idx ON tested(rank DESC); CREATE TABLE IF NOT EXISTS screens(k TEXT PRIMARY KEY,passed INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT); CREATE TABLE IF NOT EXISTS gate_results(k TEXT,mode TEXT,policy TEXT,trials INTEGER,status TEXT,result TEXT,PRIMARY KEY(k,mode,policy)); CREATE TABLE IF NOT EXISTS gate_epochs(mode TEXT,policy TEXT,trials INTEGER,PRIMARY KEY(mode,policy));')
        # Preserve original v3 feature indices, trials, screen cache, RNG and family counters.
        v3=self.folder/f'research_{self.digest}_{hashlib.sha256(str(("3.0.0",fee,slip,minfreq,minpf)).encode()).hexdigest()[:12]}.sqlite'
        legacy=self.folder/f'research_{self.digest}_{hashlib.sha256(str(("2.2.0",fee,slip,minfreq,minpf)).encode()).hexdigest()[:12]}.sqlite'
        source=v3 if v3.exists() else legacy
        if source.exists() and not self.db.execute("SELECT 1 FROM meta WHERE k='legacy_import'").fetchone():
            self.db.execute('ATTACH DATABASE ? AS legacy',(str(source),))
            self.db.execute('INSERT OR IGNORE INTO tested SELECT k,rank,metrics FROM legacy.tested')
            tables={x[0] for x in self.db.execute("SELECT name FROM legacy.sqlite_master WHERE type='table'")}
            if source==v3:
                if 'screens' in tables:self.db.execute('INSERT OR IGNORE INTO screens SELECT k,passed FROM legacy.screens')
                if 'meta' in tables:self.db.execute("INSERT OR IGNORE INTO meta SELECT k,v FROM legacy.meta WHERE k!='legacy_import'")
            self.db.execute("INSERT INTO meta VALUES ('legacy_import',?)",(source.name,));self.db.commit();self.db.execute('DETACH DATABASE legacy');self.log('Previous trials imported from '+source.name+'; original DB preserved')
        # Preserve every prior rule and old metric, but invalidate the previous execution model.
        if not self.db.execute("SELECT 1 FROM meta WHERE k='execution_5_1'").fetchone():
            with self.db:
                self.db.execute('CREATE TABLE IF NOT EXISTS archive_pre51 AS SELECT * FROM tested')
                self.db.execute("UPDATE tested SET rank=NULL,metrics=?", (json.dumps({"blocks": []}),))
                for table in ('discovery_v5','gate_results','gate_epochs','statistical_audits'):
                    if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                        self.db.execute(f'CREATE TABLE IF NOT EXISTS archive_pre51_{table} AS SELECT * FROM {table}')
                        self.db.execute(f'DELETE FROM {table}')
                self.db.execute("DELETE FROM meta WHERE k LIKE 'v5_%'")
                self.db.execute("INSERT INTO meta VALUES ('execution_5_1','1')")
            if self.db.execute('SELECT 1 FROM tested LIMIT 1').fetchone():
                self.log('Прежние метрики архивированы. Правила доступны для повторного расчёта.')
        # Preserve rules and holdout lock; invalidate execution-dependent results.
        self.execution_parameters={'slippage_atr_mult':ATR_SLIP,'liq_threshold':LIQ_THRESHOLD}
        model=json.dumps(self.execution_parameters,sort_keys=True)
        previous=self.db.execute("SELECT v FROM meta WHERE k='execution_atr'").fetchone()
        if previous is None or previous[0]!=model:
            archive='archive_exec_'+hashlib.sha256((previous[0] if previous else '5.1.0').encode()).hexdigest()[:12]
            with self.db:
                for table in ('tested','discovery_v5','research_rank_v6','activity_v6','gate_results','gate_epochs','statistical_audits'):
                    if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                        self.db.execute(f'CREATE TABLE IF NOT EXISTS {archive}_{table} AS SELECT * FROM {table}')
                        if table!='tested':self.db.execute(f'DELETE FROM {table}')
                self.db.execute("UPDATE tested SET rank=NULL,metrics=?",(json.dumps({'blocks':[]}),))
                self.db.execute("DELETE FROM meta WHERE k LIKE 'v5_%' OR k LIKE 'seed_v6_%' OR k='v6_archive_end'")
                self.db.execute("INSERT OR REPLACE INTO meta VALUES ('execution_atr',?)",(model,))
        self.rng=random.Random(int(self.digest,16)); state=self.db.execute("SELECT v FROM meta WHERE k='rng'").fetchone();
        if state:
            ver,inner,gauss=json.loads(state[0]); self.rng.setstate((ver,tuple(inner),gauss))
        self.exam_cache=None
        if (self.folder/'holdout.sqlite').exists():
            with sqlite3.connect(self.folder/'holdout.sqlite') as ledger:
                row=ledger.execute('SELECT snapshot,candidate,research,result FROM exams LIMIT 1').fetchone()
                if row and row[0]==self.digest and row[2] in (self.dbpath.name,legacy.name,v3.name) and row[3].startswith('{'):self.exam_cache=(row[1],json.loads(row[3]))
        self.total=self.db.execute('SELECT count(*) FROM tested').fetchone()[0]
        self.family_key='family_'+hashlib.sha256(json.dumps([family,list(FAMILIES.get(family,()))],ensure_ascii=False).encode()).hexdigest()[:20]
        row=self.db.execute('SELECT v FROM meta WHERE k=?',(self.family_key,)).fetchone();self.family_total=int(row[0]) if row else 0
        self.log(f'Продолжение: {self.total:,} всего; семья {family}: {self.progress_count:,}; признаков: {len(self.allowed)} / {len(self.names)}.')
    @property
    def progress_count(self):return self.total if self.family=='All' else self.family_total
    def close(self):self.db.close()
    def top(self,limit=100):return self.db.execute('SELECT k,rank,metrics FROM tested WHERE rank IS NOT NULL ORDER BY rank DESC LIMIT ?',(limit,)).fetchall()
    def eligible_top(self,limit=100):
        if self.gate_mode=='Off':return self.top(limit)
        if self.gate_error:return []
        from gate import POLICY
        return self.db.execute("SELECT t.k,t.rank,t.metrics FROM tested t JOIN gate_results g ON g.k=t.k WHERE t.rank IS NOT NULL AND g.mode=? AND g.policy=? AND g.status='PASS' AND g.trials>? ORDER BY t.rank DESC LIMIT ?",(self.gate_mode,POLICY,self.total-4096,limit)).fetchall()
    def gate_checkpoint(self,force=False):
        if self.gate_mode=='Off':return
        from gate import checkpoint
        try:
            if checkpoint(self,force or bool(self.gate_error)):self.gate_error=None
        except InterruptedError:raise
        except Exception as exc:
            self.gate_error=str(exc);self.log('Statistical gate ERROR (fail closed; search continues): '+str(exc))
    def run(self,notify,limit=0):
        start=time.monotonic(); initial=self.total; mintr=max(20,int(self.minfreq*self.months[0])); parents=[]; next_refresh=initial; prepared=None
        while not self.stop.is_set() and (not limit or self.total-initial<limit):
            if self.total>=next_refresh:
                parents=[list(map(int,r[0].split(','))) for r in self.top(100)]+self.gp_seeds; next_refresh=self.total+PARENT_REFRESH; prepared=generation_pool(len(self.names),parents,self.allowed)
            batch={}
            target=min(BATCH,limit-(self.total-initial)) if limit else BATCH
            # Bulk membership queries, with bounded retries. Group exits around a single entry.
            while len(batch)<target:
                if self.stop.is_set():return
                proposed={}
                while len(proposed)<min(BATCH*2,max(32,(target-len(batch))*2)):
                    if self.stop.is_set():return
                    c=generate(self.rng,len(self.names),parents,self.allowed,self.total,self.names,self.family,_prepared=prepared)
                    proposed[config_key(c)]=c
                    for _ in range(SIBLINGS-1):
                        z=c.copy();z[12]=self.rng.choice([100,150,200,250,300,400,500]);z[13]=self.rng.choice([100,150,200,250,300,400,500,600]);z[14]=self.rng.choice([0,0,150,250,400]);proposed[config_key(z)]=z
                keys=list(proposed);existing=set()
                for off in range(0,len(keys),500):
                    chunk=keys[off:off+500];existing.update(k for k, in self.db.execute('SELECT k FROM tested WHERE k IN ('+','.join('?' for _ in chunk)+')',chunk))
                for k,c in proposed.items():
                    if k not in existing and k not in batch:batch[k]=c
                    if len(batch)>=target:break
            C=np.array(list(batch.values()),dtype=np.int64)
            if len(self.screen_cache)>200000:self.screen_cache.clear()
            missing_keys={entry_key(c) for c in C if entry_key(c) not in self.screen_cache}
            encoded={config_key(k):k for k in missing_keys};keys=list(encoded)
            for off in range(0,len(keys),500):
                chunk=keys[off:off+500]
                for k,passed in self.db.execute('SELECT k,passed FROM screens WHERE k IN ('+','.join('?' for _ in chunk)+')',chunk):self.screen_cache[encoded[k]]=bool(passed)
            try:metrics=fast_evaluate(self.a,self.X,self.Q,self.atr,self.funding,C,self.bounds,self.cost,mintr,self.minpf,self.screen_cache,self.label_data,self.gpu,ATR_SLIP,LIQ_THRESHOLD)
            except Exception as e:
                if self.gpu is None:raise
                self.log(f'CUDA screen error; CPU fallback: {e}');self.gpu=None;self.screen_cache.clear();metrics=fast_evaluate(self.a,self.X,self.Q,self.atr,self.funding,C,self.bounds,self.cost,mintr,self.minpf,self.screen_cache,self.label_data,None,ATR_SLIP,LIQ_THRESHOLD)
            rows=[]
            empty_payload=json.dumps({"blocks":np.zeros((4,11)).tolist()},separators=(",",":"))
            for k,m in zip(batch,metrics):
                if m[0,0]==0 and not m.any():
                    rows.append((k,None,empty_payload));continue
                s=score(m,self.months,self.minfreq,self.minpf)
                payload={'blocks':m.tolist()}
                if s:
                    c=np.array(batch[k],np.int64); full,tr=simulate(self.a,self.X,self.Q,self.atr,self.funding,c,self.train,self.lock,self.cost,True,ATR_SLIP,LIQ_THRESHOLD); stress,_=simulate(self.a,self.X,self.Q,self.atr,self.funding,c,self.train,self.lock,self.cost*2,False,2*ATR_SLIP,LIQ_THRESHOLD)
                    robust=self.robustness(k); ci=bootstrap(tr,self.t,self.iv,start=self.train,end=self.lock)
                    payload.update(summary=s[1],continuous_selection=full.tolist(),stress_2x=stress.tolist(),robustness=robust,bootstrap=ci)
                    if full[4]>.35 or full[6]>0 or full[2]<self.minpf or stress[2]<=1 or stress[3]<=0 or robust['parameter_pass_fraction']<.7 or any(w['pf']<=1 or w['net']<=0 or w['trades']<8 for w in robust['walk_forward_recalibrated']) or not ci or ci['lower_mean_block']<=0:s=None
                    else:s=(s[0]-2*full[4]-.5*ci['block_close_dd_p95']+.25*robust['parameter_pass_fraction'],s[1])
                rows.append((k,s[0] if s else None,json.dumps(payload,separators=(',',':'),allow_nan=False)))
            self.db.executemany('INSERT OR IGNORE INTO screens VALUES (?,?)',[(config_key(k),int(self.screen_cache[k])) for k in missing_keys]);self.db.executemany('INSERT INTO tested VALUES (?,?,?)',rows);self.db.execute("INSERT OR REPLACE INTO meta VALUES ('rng',?)",(json.dumps(self.rng.getstate()),));self.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',(self.family_key,str(self.family_total+len(rows))));self.db.commit();self.total+=len(rows);self.family_total+=len(rows)
            if self.gate_mode!='Off' and (self.total//4096!=(self.total-len(rows))//4096):self.gate_checkpoint()
            notify(self.total,(self.total-initial)/max(time.monotonic()-start,.001),self.top(50))
        if not self.stop.is_set():self.gate_checkpoint(True)
    def discover(self,notify,limit=0):
        from discovery import run
        return run(self,notify,limit)
    def display_packets(self,limit=40,preview=True):
        from discovery import packets
        return packets(self,limit,preview)
    def describe(self,k):
        c=list(map(int,k.split(','))); parts=[]
        for j in range(c[1]):
            f,q,d=c[2+j*3:5+j*3];parts.append(f'{self.names[f]} {OPS[d]} {self.Q[f,q]:.9g}')
        return ('LONG' if c[0]==1 else 'SHORT')+' | '+' AND '.join(parts)+f' | {c[11]} bars; SL {c[12]/100} ATR; TP {c[13]/100} ATR; trail {c[14]/100} ATR; '+('onset' if c[15] else 'state')
    def packet(self,k,rank,metrics):
        c=list(map(int,k.split(',')))
        from gate import POLICY
        if self.gate_mode!='Off':
            row=self.db.execute('SELECT result FROM gate_results WHERE k=? AND mode=? AND policy=?',(k,self.gate_mode,POLICY)).fetchone()
        else:
            row=self.db.execute('SELECT result FROM gate_results WHERE k=? AND policy=? ORDER BY trials DESC LIMIT 1',(k,POLICY)).fetchone()
        metrics=dict(metrics);metrics['statistical_gate']=json.loads(row[0]) if row else {'status':'UNCHECKED','mode':self.gate_mode}
        g=metrics['statistical_gate'];g['local_trials_now']=self.total
        if self.gate_mode!='Off' and self.gate_error:g.update(status='ERROR',error=self.gate_error)
        if g.get('status')=='PASS' and self.total-g.get('checkpoint_trials',0)>=4096:g['status']='STALE'
        conditions=[]
        for j in range(c[1]):
            f,q,d=c[2+j*3:5+j*3]; conditions.append({'feature':self.names[f],'feature_index':f,'quantile_index':q,'operator':OPS[d],'threshold':float(self.Q[f,q])})
        def stamp(i):return pd.to_datetime(self.t[i],unit='ms',utc=True).isoformat()
        return {'id':hashlib.sha256((self.symbol+self.iv+self.digest+k).encode()).hexdigest()[:20], 'symbol':self.symbol,'interval':self.iv,'snapshot':self.digest,'engine_version':VERSION,'execution_parameters':self.execution_parameters,'feature_schema':FEATURE_SCHEMA+'+GP1+GP2+'+INDICATOR_SCHEMA,'campaign_filter':self.family,'trials':self.total,'score':rank,'status':'SELECTION_ONLY','configuration':c,'conditions':conditions,'direction':'LONG' if c[0]==1 else 'SHORT','entry':'next bar open after signal bar closes','signal_mode':'onset' if c[15] else 'state','horizon_bars':c[11],'stop_atr':c[12]/100,'take_atr':c[13]/100,'trail_atr':c[14]/100,'fee_bp_per_side':self.fee,'spread_slippage_bp_per_side':self.slip,'min_trades_month':self.minfreq,'min_pf':self.minpf,'leverage':1,'rule':self.describe(k),'coverage': self.coverage, 'history':{'start':stamp(0),'end':stamp(len(self.t)-1),'candles':len(self.t),'training_start':stamp(int(self.bounds[0])),'selection_start':stamp(self.train),'holdout_start':stamp(self.lock),'selection_blocks':[{'start':stamp(int(a)),'end':stamp(int(b)-1)} for a,b in zip(self.bounds[1:-1],self.bounds[2:])]},'metrics':metrics,'holdout_exam':self.exam_cache[1] if self.exam_cache and self.exam_cache[0]==k and self.exam_cache[1].get('engine_version') in ('5.1.0', VERSION) and self.exam_cache[1].get('execution_parameters')==self.execution_parameters else None,'execution_model':'ATR from signal, next open, stop before take on ambiguous bars, trail updates next bar, skips exit bar signal, approximate bar funding, adverse excursion drawdown, ATR per-fill slippage, configurable trade-price 1x liquidation proxy'}
    def detail(self,k,hold=False):
        c=np.array(list(map(int,k.split(','))),np.int64); start,end=(self.lock,len(self.t)) if hold else (self.train,self.lock)
        m,tr=simulate(self.a,self.X,self.Q,self.atr,self.funding,c,start,end,self.cost,True,ATR_SLIP,LIQ_THRESHOLD)
        return m,tr,bootstrap(tr,self.t,self.iv,start=start,end=end)
    def robustness(self,k):
        c=list(map(int,k.split(','))); variants=[]
        for j in range(c[1]):
            for delta in [-1,1]:
                q=c.copy();i=3+3*j;q[i]=max(0,min(10,(int(np.argmin(np.abs(self.Q[c[i-1],:11]))) if q[i]==11 else q[i])+delta))
                if q!=c:variants.append(q)
        for i in [11,12,13,14]:
            if i == 14 and c[i] == 0:
                q=c.copy();q[i]=100;variants.append(q);continue
            for f in [.8,1.2]:
                q=c.copy();q[i]=max(1,round(q[i]*f))
                if q!=c and q not in variants:variants.append(q)
        passed=0;worst=1e9
        for q in variants:
            m,_=simulate(self.a,self.X,self.Q,self.atr,self.funding,np.array(q,np.int64),self.train,self.lock,self.cost,False,ATR_SLIP,LIQ_THRESHOLD)
            passed+=bool(m[0]>=20 and m[2]>1 and m[3]>0 and m[4]<=.35);worst=min(worst,m[2])
        # Expanding-window calibration of thresholds, fixed rule structure. Selection diagnostic, not untouched evidence.
        wf=[]
        for a,b in zip(self.bounds[1:-1],self.bounds[2:]):
            if int(a) not in self.wf_cache:self.wf_cache[int(a)]=np.ascontiguousarray(np.column_stack((np.nanquantile(self.X[:,200:a],QUANTILES,axis=1).T,np.zeros(len(self.X)))))
            Q=self.wf_cache[int(a)]
            m,_=simulate(self.a,self.X,Q,self.atr,self.funding,np.array(c,np.int64),int(a),int(b),self.cost,False,ATR_SLIP,LIQ_THRESHOLD)
            wf.append({'pf':float(m[2]),'trades':int(m[0]),'dd':float(m[4]),'net':float(m[3])})
        return {'parameter_variants':len(variants),'parameter_pass_fraction':passed/max(1,len(variants)),'parameter_worst_pf':float(worst),'walk_forward_recalibrated':wf}
    def statistical_audit(self,k,mode="Balanced"):
        from audit import audit
        result=audit(self,k,mode)
        self.db.execute('CREATE TABLE IF NOT EXISTS statistical_audits(k TEXT,mode TEXT,trials INTEGER,result TEXT,PRIMARY KEY(k,mode,trials))')
        self.db.execute('INSERT OR REPLACE INTO statistical_audits VALUES (?,?,?,?)',(k,mode,self.total,json.dumps(result,allow_nan=False)));self.db.commit()
        return result
    def exam(self,k):
        # one-shot across all research parameter sets for this immutable market snapshot
        ledger=dbopen(self.folder/'holdout.sqlite')
        try:
            ledger.execute('CREATE TABLE IF NOT EXISTS exams(snapshot TEXT PRIMARY KEY, candidate TEXT, research TEXT, result TEXT)'); ledger.execute('BEGIN IMMEDIATE')
            if ledger.execute('SELECT 1 FROM exams LIMIT 1').fetchone():raise ValueError('Holdout уже вскрыт для этого снимка. Повторный независимый экзамен требует новых данных.')
            self.gate_checkpoint(True)
            top=self.eligible_top(1)
            if not top or top[0][0]!=k:raise ValueError('Экзамен только для текущего лидера.')
            qualification=json.loads(top[0][2]).get('qualification_policy','LEGACY_DIRECTION');economic=qualification=='ECONOMIC_V5'
            robustness=self.robustness(k)
            if robustness['parameter_pass_fraction']<(.8 if economic else .7) or any((w['pf']<1.05 or w['dd']>.30 if economic else w['pf']<=1) or w['net']<=0 or w['trades']<8 for w in robustness['walk_forward_recalibrated']):raise ValueError('Не пройдена устойчивость параметров / walk-forward. Holdout не открыт. '+json.dumps(robustness))
            ledger.execute('INSERT INTO exams VALUES (?,?,?,?)',(self.digest,k,str(self.dbpath.name),'SEALED / started'));ledger.commit()
            m,tr,ci=self.detail(k,True)
            # cost stress, same fixed rule; separately measured in the reserved segment
            c=np.array(list(map(int,k.split(','))),np.int64);stress,_=simulate(self.a,self.X,self.Q,self.atr,self.funding,c,self.lock,len(self.t),self.cost*2,False,2*ATR_SLIP,LIQ_THRESHOLD)
            months=(self.t[-1]-self.t[self.lock])/2629800000; freq=float(m[0]/max(months,.01)); passed=bool(m[0]>=30 and freq>=self.minfreq and m[2]>=self.minpf and m[4]<=.35 and m[6]==0 and stress[2]>1 and stress[3]>0 and ci and ci['lower_mean_block']>0)
            pn=float(m[9]/max(m[8],1)); nn=float(m[8]); z=1.96
            wilson=(pn+z*z/(2*max(nn,1))-z*math.sqrt((pn*(1-pn)+z*z/(4*max(nn,1)))/max(nn,1)))/(1+z*z/max(nn,1))
            if economic:passed=bool(passed and m[0]>=40 and m[4]<=.30 and stress[2]>=1.05 and stress[4]<=.35 and stress[6]==0)
            else:passed=bool(passed and nn>=40 and pn>=.55 and pn>m[10]+.02 and wilson>.5)
            result={'engine_version':VERSION,'execution_parameters':self.execution_parameters,'qualification_policy':qualification,'robustness':robustness,'direction':pn,'direction_events':nn,'direction_baseline':float(m[10]),'direction_wilson_lower_descriptive':wilson,'metrics':m.tolist(),'stress_2x':stress.tolist(),'bootstrap':ci,'frequency':freq,'passed':passed,'rule':self.describe(k)}
            ledger.execute('UPDATE exams SET result=? WHERE snapshot=?',(json.dumps(result),self.digest));ledger.commit(); self.exam_cache=(k,result); (self.folder/'holdout_result.json').write_text(json.dumps(result,indent=2),encoding='utf-8');return result,tr
        finally:ledger.close()

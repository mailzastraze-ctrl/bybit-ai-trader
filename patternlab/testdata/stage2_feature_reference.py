"""Frozen pre-optimization feature reference for exact parity tests."""
import numpy as np
import pandas as pd
from search_config import QUANTILES

def features(a,train_end,aux=None):
    o,h,l,c,v=(pd.Series(a[:,i]) for i in range(5)); prev=c.shift(); tr=pd.concat([h-l,(h-prev).abs(),(l-prev).abs()],axis=1).max(axis=1); atr=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    feats={}; eps=1e-15
    def add(n,x): feats[n]=x.replace([np.inf,-np.inf],np.nan).to_numpy(float)
    add('body / ATR',(c-o)/atr); add('upper wick / ATR',(h-pd.concat([o,c],axis=1).max(axis=1))/atr); add('lower wick / ATR',(pd.concat([o,c],axis=1).min(axis=1)-l)/atr); add('close location',(c-l)/(h-l+eps)); add('range / ATR',(h-l)/atr); add('ATR / price',atr/c)
    for p in [3,6,12,24,48,96,200]:
        r=c.pct_change(p); ma=c.rolling(p).mean(); sd=c.rolling(p).std(); hi=h.shift().rolling(p).max(); lo=l.shift().rolling(p).min(); delta=c.diff(); up=delta.clip(lower=0).ewm(alpha=1/p,adjust=False,min_periods=p).mean(); dn=(-delta.clip(upper=0)).ewm(alpha=1/p,adjust=False,min_periods=p).mean()
        add(f'return {p}',r); add(f'zscore {p}',(c-ma)/(sd+eps)); add(f'RSI {p}',100*up/(up+dn+eps)); add(f'volume ratio {p}',v/(v.rolling(p).mean()+eps)); add(f'breakout high {p}',(c-hi)/atr); add(f'breakout low {p}',(c-lo)/atr); add(f'EMA distance {p}',(c-c.ewm(span=p,adjust=False,min_periods=p).mean())/atr); add(f'volatility {p}',c.pct_change().rolling(p).std()); add(f'path efficiency {p}',(c-c.shift(p)).abs()/(c.diff().abs().rolling(p).sum()+eps))
    for lag in [1,2,3,5,8]:
        add(f'body lag {lag}',((c-o)/atr).shift(lag)); add(f'return lag {lag}',c.pct_change().shift(lag))
    add('MACD 12/26',(c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean())/atr)
    add('MACD histogram 12/26/9',((m:=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean())-m.ewm(span=9,adjust=False).mean())/atr)
    for p in [6,24,96]:
        add(f'volatility regime {p}',c.pct_change().rolling(p).std()/(c.pct_change().rolling(p*4).std()+eps))
        add(f'volume shock {p}',(v-v.rolling(p).mean())/(v.rolling(p).std()+eps))
        add(f'return acceleration {p}',c.pct_change(p)-c.pct_change(p).shift(p))
    for p in [4,8,16,32,64]:
        r=c.pct_change(); body=(c-o)/atr
        add(f'positive return fraction {p}',(r>0).astype(float).rolling(p,min_periods=p).mean())
        add(f'lag1 autocorrelation {p}',r.rolling(p).corr(r.shift()))
        add(f'return skew {p}',r.rolling(p).skew())
        add(f'body imbalance {p}',body.rolling(p).sum()/(body.abs().rolling(p).sum()+eps))
        add(f'compression {p}',(h.rolling(p).max()-l.rolling(p).min())/(atr*p))
        add(f'volume-price correlation {p}',r.rolling(p).corr(v.pct_change(fill_method=None)))
    for kind,values in sorted((aux or {}).items()):
        z=pd.Series(values)
        if z.iloc[200:train_end].notna().sum()<100:continue
        if kind=='funding':add('last settled funding',z);add('funding change',z.diff(6))
        elif kind=='oi':
            for p in [1,6,24,96]:
                r=z.pct_change(p,fill_method=None);add(f'OI change {p}',r);add(f'OI price divergence {p}',r-c.pct_change(p))
        elif kind=='btc':
            for p in [6,24,96]:
                r=z.pct_change(p,fill_method=None);add(f'BTC return {p}',r);add(f'relative BTC return {p}',c.pct_change(p)-r);add(f'BTC correlation {p}',c.pct_change().rolling(p).corr(z.pct_change(fill_method=None)))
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
        mid=c.rolling(n).mean();sd=c.rolling(n).std();add(f'bollinger width {n}',4*sd/(mid+eps));add(f'bollinger position {n}',(c-mid)/(2*sd+eps))
    for n in (12,24,48):
        r=(c.pct_change()>0).astype(float);prob=r.rolling(n).mean().clip(eps,1-eps)
        add(f'direction entropy {n}',-(prob*np.log2(prob)+(1-prob)*np.log2(1-prob)))
        # Mutual information of current return sign vs previous return sign, trailing window only.
        x=r;y=r.shift();mi=pd.Series(0.,index=r.index);px=x.rolling(n).mean();py=y.rolling(n).mean()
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

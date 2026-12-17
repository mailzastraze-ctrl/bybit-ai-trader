"""Discovery-only fixed hierarchical ridge comparison; sealed holdout excluded from fitting and evaluation."""
import json, sys, zipfile
import numpy as np
import pandas as pd

H = 3600000
ms = lambda s: int(pd.Timestamp(s, tz='UTC').timestamp()*1000)
cut = ms('2025-05-25')
train_end = ms('2025-04-01')
validation_start = ms('2025-04-08')
start = ms('2025-01-01')
rows = []
with zipfile.ZipFile(sys.argv[1]) as z:
    for name in sorted(n for n in z.namelist() if n.endswith('__1h.json')):
        raw = json.loads(z.read(name)); t0 = np.asarray(raw['t'], dtype=np.int64); keep = t0 < cut
        t = t0[keep]; c = np.asarray(raw['c'])[keep]; o = np.asarray(raw['o'])[keep]
        if len(t) < 200 or t[0] > start or np.any(np.diff(t) != H): continue
        f = json.loads(z.read(name.replace('__1h', '__funding')))
        ft = np.asarray(f['t']); fr = np.asarray(f['r']); mask = ft < cut; ft, fr = ft[mask], fr[mask]
        if not len(ft) or ft[0] > start+8*H or ft[-1] < cut-12*H or np.any(np.diff(ft)>12*H): continue
        r = pd.Series(np.log(c)).diff(); v6 = r.rolling(6).std(); v48 = r.rolling(48).std()
        # Three different causal economic factors: normalized short move, trend position, volatility state.
        x1 = (pd.Series(np.log(c)).diff(6)/(v48*np.sqrt(6))).to_numpy()
        x2 = ((pd.Series(np.log(c))-pd.Series(np.log(c)).ewm(span=48,adjust=False).mean())/(v48*np.sqrt(48))).to_numpy()
        x3 = np.log(v6/v48).to_numpy()
        for i in range(48,len(t)-7):
            if t[i]<start or (t[i]//H+1)%6 or not np.isfinite([x1[i],x2[i],x3[i]]).all(): continue
            if not (t[i+7]<train_end or t[i]>=validation_start): continue
            a,b=t[i+1],t[i+7]; middle=fr[(ft>a)&(ft<b)]; edge=fr[(ft==a)|(ft==b)]
            rows.append((name,t[i],x1[i],x2[i],x3[i],o[i+7]/o[i+1]-1.,middle.sum(),np.maximum(edge,0).sum(),np.maximum(-edge,0).sum()))
if not rows: raise RuntimeError('No complete discovery samples')
market=np.array([r[0] for r in rows]); vals=np.array([r[1:] for r in rows]); t=vals[:,0]; x=vals[:,1:4]; y=vals[:,4]
tr=t<train_end; va=t>=validation_start
mu=x[tr].mean(axis=0); sd=x[tr].std(axis=0); x=np.clip((x-mu)/sd,-4,4)
a,b,c=x.T
main=np.column_stack((a,b,c)); pair=np.column_stack((a*b,a*c,b*c)); triple=(a*b*c)[:,None]
report={'assets':len(set(market)),'train':int(tr.sum()),'validation':int(va.sum()),'cost_bps':15,'ridge':.01,'trials_per_arm':1,'arms':{}}
for order,features in [(1,main),(2,np.column_stack((main,pair))),(3,np.column_stack((main,pair,triple)))]:
    # Standardize every interaction on training only; one fixed ridge fit per order.
    m=features[tr].mean(0); s=features[tr].std(0); z=(features-m)/s
    X=np.column_stack((np.ones(len(z)),z)); penalty=np.eye(X.shape[1])*.01*tr.sum(); penalty[0,0]=0
    w=np.linalg.solve(X[tr].T@X[tr]+penalty,X[tr].T@y[tr]); p=X[va]@w
    side=np.where(p>.0015,1,np.where(p<-.0015,-1,0)); mask=side!=0
    realized=side*(y[va]-vals[va,5])-.0015-np.where(side>0,vals[va,6],vals[va,7]); ret=realized[mask]
    report['arms'][str(order)]={'mse':float(np.mean((p-y[va])**2)),'trades':int(mask.sum()),'pf':float(ret[ret>0].sum()/max(-ret[ret<0].sum(),1e-15)),'mean_net_bps':float(ret.mean()*1e4),'positive_assets':int(sum(realized[(market[va]==k)&mask].sum()>0 for k in set(market[va])))}
print(json.dumps(report,indent=2))

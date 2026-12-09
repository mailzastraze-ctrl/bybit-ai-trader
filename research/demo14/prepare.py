import json,os,datetime as dt,gzip
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np,pandas as pd
from aitrader.research import universe as U
D=Path("work/demo14"); C=Path("work/native"); D.mkdir(parents=True,exist_ok=True); C.mkdir(parents=True,exist_ok=True)
base=json.loads(Path("config/demo-approvals.json").read_text())
assert len(base["approved"])==11 and base["approved"]["MNT/USDT:USDT"]=="uni-eb93b51347" and "BEL/USDT:USDT" not in base["approved"]
frozen=json.loads(Path("research/demo14/frozen.json").read_text())
cand={"approved":{},"coins":{}}
for coin,tf,fam,p,e in frozen:
    pair=coin+"/USDT:USDT";sid="compare-"+coin
    cand["approved"][pair]=sid
    cand["coins"][pair]=[{"id":sid,"pair":pair,"strategy":"compare_frozen","timeframe":str(tf)+"h","params":{},"exits":dict(zip(["sl","tp","tr"],e))}]
for name,obj in [("baseline11",base),("candidate3",cand)]:
    (D/(name+".json")).write_text(json.dumps(obj))
assert len(cand["approved"])==3
union={"approved":base["approved"]|cand["approved"],"coins":{**base["coins"],**cand["coins"]}}
(D/"union.json").write_text(json.dumps(union))
assert len(union["approved"])==14
assert all(union["approved"][p]==sid and union["coins"][p]==base["coins"][p] for p,sid in base["approved"].items())
(D/"combined14.json").write_text(json.dumps(union))
inst={x["pair"]:x for x in json.loads(Path("research/universe/instruments.json").read_text())["crypto"]}
end=int(dt.datetime(2026,12,7,tzinfo=dt.UTC).timestamp()*1000);start=int(dt.datetime(2024,12,1,tzinfo=dt.UTC).timestamp()*1000)
U.HISTORY_DAYS=1200;U.TIMEFRAMES.update({"1h":60})
requirements={}
for obj in [base,cand]:
    for pair,sid in obj["approved"].items():
        row=next(x for x in obj["coins"][pair] if x["id"]==sid)
        requirements.setdefault(pair,set()).update([row["timeframe"],"2h"])
# The universe inventory is a screened snapshot, not an authoritative list of Bybit contracts.
# Resolve *all* missing symbols directly against the public instruments endpoint before downloading.
catalog_relay=U.Relay(os.environ["LAB_SERVER"],os.environ["GITHUB_RUN_ID"])
for pair in sorted(requirements):
    if pair in inst: continue
    sym=pair.split("/")[0]+"USDT"
    rows=catalog_relay.get("/v5/market/instruments-info",{"category":"linear","symbol":sym}).get("list",[])
    matches=[r for r in rows if r.get("symbol")==sym and r.get("contractType")=="LinearPerpetual" and r.get("quoteCoin")=="USDT" and r.get("settleCoin")=="USDT"]
    assert len(matches)==1,(pair,"exact USDT perpetual not found",rows)
    r=matches[0]
    inst[pair]={"pair":pair,"symbol":sym,"base":r["baseCoin"],"launch":int(r["launchTime"])}
    assert inst[pair]["launch"]<=start,(pair,"contract listed after test start")
    print("Resolved outside screened inventory",pair,inst[pair],flush=True)
assert all(p in inst for p in requirements)
(D/"resolved-instruments.json").write_text(json.dumps({p:inst[p] for p in requirements},indent=2))
def download(item):
    pair,tfs=item;relay=U.Relay(os.environ["LAB_SERVER"],os.environ["GITHUB_RUN_ID"]);cover=[]
    for tf in sorted(tfs):
        U.download(relay,inst[pair],tf,C,end)
        raw=json.loads((C/U.series_file(pair,tf)).read_text());ts=raw["t"];step=U.TIMEFRAMES[tf]*60000
        assert len(ts)>300 and ts[300]<=start and ts[-1]>=end-step,(pair,tf,ts[0],ts[-1])
        gaps=sum(b-a!=step for a,b in zip(ts,ts[1:]) if a>=start)
        assert gaps==0,(pair,tf,gaps)
        cover.append({"pair":pair,"tf":tf,"bars":len(ts),"gaps":gaps,"first":ts[0],"last":ts[-1]})
    U.download_funding(relay,inst[pair],C,end)
    f=json.loads((C/U.series_file(pair,"funding")).read_text())
    assert f["t"][0]<=start and f["t"][-1]>=end-86400000,(pair,"funding coverage")
    print(pair,"ready",flush=True)
    return cover
with ThreadPoolExecutor(max_workers=4) as ex: cover=sum(ex.map(download,requirements.items()),[])
(D/"coverage.json").write_text(json.dumps(cover))
def cross(a,b):return (a>b)&(a.shift()<=(b.shift() if isinstance(b,pd.Series) else b))
def ema(a,n):return a.ewm(span=n,adjust=False).mean()
def flow(coin,tf,index):
    rows=[]
    for path in Path("work/flow").rglob("*.json.gz"):
        if path.parent.name!=coin+"USDT":continue
        with gzip.open(path,"rt") as fh:
            for day,val in json.load(fh)["days"].items():
                b=np.asarray(val["b"],dtype=float)
                if b.size!=1056:continue
                rows.append(pd.DataFrame(b.reshape(96,11)[:,[5,6]],index=pd.date_range(day,periods=96,freq="15min",tz="UTC"),columns=["q","buy"]))
    assert rows,coin
    f=pd.concat(rows).sort_index();f=f[~f.index.duplicated()];f=f.resample(f"{tf}h").sum(min_count=tf*4).reindex(index)
    assert f.loc["2024-12-01":"2026-12-06"].notna().all(axis=1).mean()>=.995,coin
    return f
for coin,tf,fam,p,e in frozen:
    pair=coin+"/USDT:USDT";raw=json.loads((C/U.series_file(pair,str(tf)+"h")).read_text())
    d=pd.DataFrame({k:raw[k] for k in "ohlc"},index=pd.to_datetime(raw["t"],unit="ms",utc=True));c,h,l=d.c,d.h,d.l
    atr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1).ewm(alpha=1/14,adjust=False).mean()
    if fam=="macd":
        fast,slow,sg,ad,mode=p;m=ema(c,fast)-ema(c,slow);hist=m-ema(m,sg)
        L=cross(hist,0);S=cross(-hist,0);el=S.copy();es=L.copy()
        u=h.diff();v=-l.diff()
        plus=100*u.where((u>v)&(u>0),0).ewm(alpha=1/14,adjust=False).mean()/atr
        minus=100*v.where((v>u)&(v>0),0).ewm(alpha=1/14,adjust=False).mean()/atr
        adx=(100*(plus-minus).abs()/(plus+minus)).ewm(alpha=1/14,adjust=False).mean()
        L&=(m>0)&(adx>ad);S&=(m<0)&(adx>ad)
    elif fam=="rsi":
        n,lower,x,trend,mode=p;delta=c.diff();r=100-100/(1+delta.clip(lower=0).ewm(alpha=1/n,adjust=False).mean()/(-delta.clip(upper=0)).ewm(alpha=1/n,adjust=False).mean())
        L=cross(r,lower)&(c>ema(c,trend));S=cross(-r,-(100-lower))&(c<ema(c,trend));el=cross(r,x);es=cross(-r,-(100-x))
    elif fam=="zscore":
        n,th,x,mode=p;z=(c-c.rolling(n).mean())/c.rolling(n).std(ddof=0)
        L=cross(z,-th);S=cross(-z,-th);el=cross(z,-x);es=cross(-z,-x)
        if mode=="trend":L&=c>ema(c,100);S&=c<ema(c,100)
        if mode=="climax":
            f=flow(coin,tf,d.index);cond=(f.q/f.q.rolling(48).median()).rolling(3).max()>1.5;L&=cond;S&=cond
    elif fam=="channel":
        n,mode=p;hh=h.rolling(n).max().shift();ll=l.rolling(n).min().shift();mid=(hh+ll)/2;f=flow(coin,tf,d.index)
        if mode=="breakvol":
            vol=f.q/f.q.rolling(48).median();L=cross(c,hh)&(vol>1.5);S=cross(-c,-ll)&(vol>1.5)
        else:
            imbalance=2*f.buy.rolling(3).sum()/f.q.rolling(3).sum()-1;L=(l<ll)&(c>ll)&(imbalance>0);S=(h>hh)&(c<hh)&(imbalance<0)
        el=cross(-c,-mid);es=cross(c,mid)
    else:raise ValueError(fam)
    L.iloc[:100]=False;S.iloc[:100]=False
    # Match the original signed signal encoding: simultaneous opposite signals cancel.
    ent=L.fillna(False).astype(int)-S.fillna(False).astype(int); ex=el.fillna(False).astype(int)-es.fillna(False).astype(int)
    sig={k:x.astype(int).tolist() for k,x in [("longEntry",ent==1),("shortEntry",ent==-1),("longExit",ex==1),("shortExit",ex==-1)]}
    (C/U.series_file(pair,str(tf)+"h")).with_suffix(".signals.json").write_text(json.dumps(sig))
    print(coin,"signals",int(L.sum()),int(S.sum()),flush=True)

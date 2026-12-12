"""Historical L2 audit: enumerate all archive days since launch; reconstruct books on every archived trade-event day.
Fixed candle path, not a tick-by-tick strategy replay; unknown fills never counted as successful."""
import collections, datetime as dt, json, math, pathlib, statistics, sys, tempfile, zipfile
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
D=86400000;H=3600000;M=60000;UTC=dt.timezone.utc
CAP=[1000,10000,50000,100000,250000,500000,1000000,3000000]
def date(t):return dt.datetime.fromtimestamp(t/1000,UTC).date().isoformat()
def ms(d):return int(dt.datetime.fromisoformat(d).replace(tzinfo=UTC).timestamp()*1000)
def pct(a,p):return sorted(a)[int((len(a)-1)*p)] if a else None
def pf(a):
    loss=-sum(x for x in a if x<0)
    return sum(x for x in a if x>0)/loss if loss>0 else None
def listing(s,sym,start,end):
    out={};errors=[]
    for t in range(ms(start),ms(end)+D,7*D):
        a,b=date(t),date(min(t+6*D,ms(end)))
        try:
            r=s.get("https://api2.bybit.com/quote/public/support/download/list-files",params={"bizType":"contract","productId":"orderbook","symbols":sym,"interval":"daily","periods":"","startDay":a,"endDay":b},timeout=45);r.raise_for_status()
            j=r.json()
            if str(j.get("retCode",j.get("ret_code",0)))!="0" or not isinstance((j.get("result") or {}).get("list"),list):raise ValueError("invalid archive listing")
            for f in j["result"]["list"]:
                if f.get("date") and f.get("url") and a<=f["date"][:10]<=b:out[f["date"][:10]]=f
        except Exception as e:errors.append([a,b,str(e)])
    return out,errors
def sweep(levels,side,mid,quote):
    target=quote/mid;rem=target;cash=0;filled=0
    for p,q in levels:
        x=min(rem,q);cash+=x*p;filled+=x;rem-=x
        if rem<=target*1e-9:break
    return [min(1,filled/target),max(0,side*(cash/filled/mid-1)*1e4) if rem<=target*1e-9 and filled else None]
def sample(b,a,stamp,t,qs):
    if not b or not a:return None
    bb=max(b);ba=min(a)
    if not 0<bb<ba:return None
    mid=(bb+ba)/2;out={}
    for key,side,notional in qs:
        lv=sorted((a if side>0 else b).items(),reverse=side<0)
        out[key]={"offset":stamp-t,"spread":(ba-bb)/mid*1e4,"depth25":sum(p*q for p,q in lv if side*(p/mid-1)*1e4<=25),"capacity":{str(c):sweep(lv,side,mid,c*7/9) for c in CAP}|{"actual":sweep(lv,side,mid,notional)}}
    return out
def parse_day(s,url,queries):
    times=sorted(queries);i=0;last=None;ready=False;bid={};ask={};u0=None;out={};counts=collections.Counter()
    with tempfile.TemporaryDirectory() as td:
        p=pathlib.Path(td)/"d.zip"
        with s.get(url,stream=True,timeout=(30,240)) as r:
            r.raise_for_status()
            with p.open("wb") as f:
                for ch in r.iter_content(1<<20):f.write(ch)
        counts["bytes"]=p.stat().st_size
        with zipfile.ZipFile(p) as z:
            names=[n for n in z.namelist() if not n.endswith("/")]
            if len(names)!=1:raise ValueError("unexpected archive members")
            with z.open(names[0]) as f:
                for raw in f:
                    try:
                        j=json.loads(raw);t=int(j.get("ts") or j.get("cts") or 0);d=j["data"];typ=j["type"];u=d.get("u")
                        if not t or typ not in ("snapshot","delta"):raise ValueError("invalid message")
                        b=[(float(p),float(q)) for p,q in d.get("b",[])];a=[(float(p),float(q)) for p,q in d.get("a",[])]
                        if any(p<=0 or q<0 or not math.isfinite(p+q) for p,q in b+a):raise ValueError("invalid level")
                    except Exception:
                        counts["parseErrors"]+=1;ready=False;continue
                    if last is not None and t<last:counts["backwards"]+=1;ready=False;continue
                    while i<len(times) and times[i]<t:
                        k=times[i]
                        if ready and last is not None and 0<=k-last<=2000:
                            q=sample(bid,ask,last,k,queries[k])
                            if q:out[k]=q
                        i+=1
                    if typ=="snapshot":bid={};ask={};ready=True;u0=None;counts["snapshots"]+=1
                    elif isinstance(u,int) and isinstance(u0,int) and u<u0:ready=False;counts["reversals"]+=1
                    if ready:
                        for book,levels in ((bid,b),(ask,a)):
                            for p,q in levels:
                                if q>0:book[p]=q
                                else:book.pop(p,None)
                    last=t;u0=u;counts["messages"]+=1
                    # A post-target sample is execution latency, not a pre-signal feature.
                    k=i-1
                    while ready and k>=0 and 0<=t-times[k]<=2000:
                        qtime=times[k]
                        if qtime not in out:
                            q=sample(bid,ask,t,qtime,queries[qtime])
                            if q:out[qtime]=q
                        k-=1
                    if i>=len(times) and t>times[-1]+2000:break
        while i<len(times):
            k=times[i]
            if ready and last is not None and 0<=k-last<=2000:
                q=sample(bid,ask,last,k,queries[k])
                if q:out[k]=q
            i+=1
    return out,dict(counts)
def main(sym):
    s=requests.Session();s.headers["User-Agent"]="aitrader-flow-lab";s.mount("https://",HTTPAdapter(max_retries=Retry(total=3,backoff_factor=1,status_forcelist=[429,500,502,503,504])))
    doc=json.loads(pathlib.Path("work/portfolio/portfolio.json").read_text())
    row=next(x for x in doc["rows"] if x["mode"]=="staggered")
    pair=sym[:-4]+"/USDT:USDT";src=next(x for x in doc["sources"] if x["pair"]==pair)
    tr=[x for x in row["trades"] if x["coin"]==pair]
    end=ms(row["end"][:10]);files,errors=listing(s,sym,src["launch"][:10],date(end-D))
    print("ARCHIVE",sym,len(files),min(files,default=None),max(files,default=None),"listing errors",len(errors),flush=True)
    events={};queries=collections.defaultdict(list)
    for i,x in enumerate(tr):
        et=int(x["entry"]);xt=int(x["exit"]);side=x["dir"]
        for kind,ts,sg,q in [("entry",[et],side,x["notional"]),("exit",[] if x["reason"]=="liq" else [min(xt,end-1)] if x["reason"] in ("signal/time","end") else list(range(max(et,xt-H),min(xt,end-1)+1,M)),-side,x["notional"]*x["xp"]/x["ep"])]:
            key=f"{i}:{kind}";events[key]=ts
            for t in ts:queries[t].append((key,sg,q))
    days=collections.defaultdict(dict)
    for t,q in queries.items():days[date(t)][t]=q
    observed={};failed={};counts=collections.Counter()
    for day,qs in sorted(days.items()):
        if day not in files:continue
        try:
            got,c=parse_day(s,files[day]["url"],qs);observed.update(got);counts.update(c)
            print("BOOKDAY",sym,day,len(got),len(qs),flush=True)
        except Exception as e:failed[day]=str(e);print("BOOKFAIL",sym,day,str(e),flush=True)
    ev={}
    for key,ts in events.items():
        a=[observed[t][key] for t in ts if t in observed and key in observed[t]]
        ev[key]={"required":len(ts),"observed":len(a),"complete":bool(ts) and len(a)==len(ts),"depth25":min((x["depth25"] for x in a),default=None),"spreadMax":max((x["spread"] for x in a),default=None),"capacity":{k:{"fill":min((x["capacity"][k][0] for x in a),default=None),"bp":max((x["capacity"][k][1] for x in a),default=None) if a and all(x["capacity"][k][1] is not None for x in a) else None} for k in [str(c) for c in CAP]+["actual"]}}
    matched=[(x,ev[f"{i}:entry"],ev[f"{i}:exit"]) for i,x in enumerate(tr) if ev[f"{i}:entry"]["complete"] and ev[f"{i}:exit"]["complete"]]
    res={}
    for k in [str(c) for c in CAP]+["actual"]:
        net=[];base=[];cost=[];fills=[]
        for x,a,b in matched:
            a=a["capacity"][k];b=b["capacity"][k];fills.append(min(a["fill"],b["fill"]))
            if a["bp"] is None or b["bp"] is None:continue
            q=x["xp"]/x["ep"];extra=max(0,a["bp"]-2)+q*(max(0,b["bp"]-(0 if x["reason"]=="tp" else 2))+(3.5 if x["reason"]=="tp" else 0))
            r=x["pnl"]/x["notional"];base.append(r);net.append(r-extra/1e4);cost.append(extra)
        res[k]={"matched":len(matched),"fullFill":len(net),"fillShare":len(net)/len(matched) if matched else None,"p10Fill":pct(fills,.1),"extraCostP95Bp":pct(cost,.95),"baselinePfSameSubset":pf(base),"stressPfSameSubset":pf(net),"meanNetBp":statistics.mean(net)*1e4 if net else None}
    out={"symbol":sym,"id":src["id"],"archiveFirst":min(files,default=None),"archiveLast":max(files,default=None),"archiveDays":len(files),"listingErrors":errors,"eventDays":len(days),"listedEventDays":sum(d in files for d in days),"failedDays":failed,"trades":len(tr),"entryComplete":sum(v["complete"] for k,v in ev.items() if k.endswith(":entry")),"matchedNonLiq":len(matched),"samples":len(observed),"requestedSamples":len(queries),"counts":dict(counts),"capacity":res,"qualified":False,"limitations":"All dates queried since listing; only event days downloaded. Hourly path fixed; intrabar exit liquidity sampled every minute, not actual trigger. Instantaneous book depth, no queue/replenishment. Partial/unknown fills excluded from PF; coverage explicit."}
    p=pathlib.Path("work/book");p.mkdir(parents=True,exist_ok=True);(p/(sym+".json")).write_text(json.dumps({"summary":out,"events":ev},allow_nan=False))
    print("BOOKRESULT",json.dumps(out,allow_nan=False),flush=True)
if __name__=="__main__":main(sys.argv[1])

"""Research only: enumerate exact recoverable archived candidates and acquire native history."""
import json, pathlib, sys, os, math, re, subprocess, time
from collections import defaultdict
P=pathlib.Path
ROOT=P("research/top25-exam")
PRO=json.loads((ROOT/"protocol.json").read_text())
END=1796774400000 # replaced from ISO below
from datetime import datetime, timezone
END=int(datetime(2026,12,9,tzinfo=timezone.utc).timestamp()*1000)
D=86400000
def load(p):
    try:return json.loads(p.read_text())
    except Exception:return {}
def inventory():
    seen={}; rejected=defaultdict(int); sources=defaultdict(int)
    def walk(x,source,force=False,pair=None):
        if isinstance(x,list):
            for v in x:walk(v,source,force,pair)
        elif isinstance(x,dict):
            p=x.get("pair",pair)
            if isinstance(p,str) and re.fullmatch(r"[A-Z0-9]+/USDT:USDT",p) and isinstance(x.get("params"),dict) and isinstance(x.get("exits"),dict) and isinstance(x.get("strategy"),str) and str(x.get("timeframe")) in ["15m","1h","2h","4h","6h","12h","1d"]:
                if p.startswith("LIT/"):rejected["LIT identity previously invalidated"]+=1;return
                b=x.get("bybit") or {}
                m=x.get("A") or (b.get("pre") if isinstance(b,dict) else None) or x.get("early") or {}
                status=str(x.get("single",x.get("verdict","")))
                plausible=force or "✓" in status or "кандидат" in status or (isinstance(m,dict) and isinstance(m.get("pf"),(int,float)) and m["pf"]>=1.2 and m.get("trades",0)>=15)
                if plausible:
                    c={k:x[k] for k in ("strategy","timeframe","params","exits")}
                    c["pair"]=p
                    k=json.dumps(c,sort_keys=True)
                    if k not in seen:
                        seen[k]={**c,"id":x.get("id") or "arch-"+__import__("hashlib").sha256(k.encode()).hexdigest()[:14],"sources":[source]}
                        sources[source]+=1
                    elif source not in seen[k]["sources"]:seen[k]["sources"].append(source)
            for k,v in x.items():
                if isinstance(v,(list,dict)):walk(v,source,force,k if re.fullmatch(r"[A-Z0-9]+/USDT:USDT",k) else p)
    walk(load(P("config/demo-approvals.json")),"config/demo-approvals.json",True)
    walk(load(P("research/owner-demo-history.json")),"research/owner-demo-history.json",True)
    walk(load(P("research/deep-native/archive-seeds.json")),"research/deep-native/archive-seeds.json",True)
    for f in sorted(P("research").rglob("*.json")):
        if ROOT in f.parents or f.name in ("ledger.json","instruments.json") or f.stat().st_size>40_000_000:continue
        walk(load(f),str(f))
    # Include snapshots of overwritten historic screen and approvals; dedup by exact configuration.
    for path in ["research/universe/best.json","research/deep/best.json","config/demo-approvals.json"]:
        revs=subprocess.run(["git","log","--format=%H","--",path],capture_output=True,text=True,check=True).stdout.splitlines()
        for rev in revs:
            x=subprocess.run(["git","show",rev+":"+path],capture_output=True,text=True)
            if x.returncode:continue
            try:walk(json.loads(x.stdout),path+"@"+rev[:12],path.startswith("config/"))
            except Exception:continue
    pairs=defaultdict(list)
    for x in seen.values():pairs[x["pair"]].append(x)
    out={"pairs":dict(sorted(pairs.items())),"sources":dict(sources),"excluded":dict(rejected),"configs":len(seen)}
    P("work").mkdir(exist_ok=True)
    P("work/inventory.json").write_text(json.dumps(out,ensure_ascii=False))
    print("INVENTORY",len(pairs),"assets",len(seen),"exact configs",len(sources),"sources",flush=True)
def fetch(shard,n):
    from aitrader.research import universe as U
    relay=U.Relay(os.environ["LAB_SERVER"],os.environ["GITHUB_RUN_ID"])
    U.TIMEFRAMES.update({"15m":15,"1h":60,"1d":1440})
    pairs=json.loads(P("work/inventory.json").read_text())["pairs"]
    P("work/native").mkdir(parents=True,exist_ok=True)
    P("work/results").mkdir(parents=True,exist_ok=True)
    retry=P("work/retry-pairs.json")
    selected=sorted(set(json.loads(retry.read_text())) & set(pairs)) if retry.exists() else sorted(pairs)
    for p in selected[shard::n]:
        try:
            sym=p.split("/")[0]+"USDT"
            rows=relay.get("/v5/market/instruments-info",{"category":"linear","symbol":sym}).get("list",[])
            row=next(x for x in rows if x.get("symbol")==sym and x.get("contractType")=="LinearPerpetual" and x.get("quoteCoin")=="USDT")
            launch=int(row.get("launchTime") or 0)
            if not launch or END-launch<PRO["gates"]["minHistoryDays"]*D:raise ValueError("launch missing or history too short")
            U.HISTORY_DAYS=math.ceil((END-launch)/D)+2
            coin={"pair":p,"symbol":sym,"launch":launch}
            C=P("work/native")
            tfset=sorted({c["timeframe"] for c in pairs[p]})
            coverage={}
            for tf in tfset:
                try:
                    U.download(relay,coin,tf,C,END)
                    d=load(C/U.series_file(p,tf)); t=d["t"]; step=U.TIMEFRAMES[tf]*60000
                    assert len(t)>500 and t[-1]>=END-step, (tf,"history endpoints",t[:1],t[-1:])
                    assert all(b-a==step for a,b in zip(t,t[1:])),(tf,"gapped candle history")
                    coverage[tf]={"usable":True,"first":t[0],"last":t[-1],"launchGapMs":max(0,t[0]-launch),"fromLaunch":t[0]<=launch+2*step}
                except Exception as exc:
                    coverage[tf]={"usable":False,"error":str(exc)}
                    print("TIMEFRAME UNAVAILABLE",p,tf,str(exc),flush=True)
            if not any(x["usable"] for x in coverage.values()):raise ValueError("no continuous usable timeframe")
            # Full funding pagination; fail closed on missing pages rather than padding zero.
            end=END-1; rates=[]
            while end>=launch:
                page=relay.get("/v5/market/funding/history",{"category":"linear","symbol":sym,"endTime":end,"limit":200}).get("list",[])
                if not page:break
                rates.extend(page)
                nxt=min(int(x["fundingRateTimestamp"]) for x in page)-1
                if nxt>=end:raise ValueError("non-progressing funding cursor")
                end=nxt
                if len(page)<200:break
            f=U.merge_funding(None,rates,launch)
            assert f["t"] and f["t"][0]<=launch+2*D and f["t"][-1]>=END-D and max((b-a for a,b in zip(f["t"],f["t"][1:])),default=0)<=D,"incomplete funding"
            (C/U.series_file(p,"funding")).write_text(json.dumps(f))
            tiers=relay.get("/v5/market/risk-limit",{"category":"linear","symbol":sym}).get("list",[])
            tiers=sorted([[float(x["riskLimitValue"]),float(x["maintenanceMargin"])*100,float(x["maxLeverage"])] for x in tiers if x.get("symbol")==sym])
            if not tiers:raise ValueError("missing risk tiers")
            (C/U.series_file(p,"meta")).write_text(json.dumps({"launch":launch,"end":END,"symbol":sym,"tiers":tiers,"coverage":coverage}))
            print("DATA OK",p,tfset,flush=True)
            rc=subprocess.run(["node","research/top25-exam/exam.js",p,str(C),"work/inventory.json","work/results"]).returncode
            if rc:raise RuntimeError("engine return "+str(rc))
        except Exception as e:
            print("DATA/ENGINE FAIL",p,str(e),flush=True)
            (P("work/results")/(p.split("/")[0]+".error.json")).write_text(json.dumps({"pair":p,"error":str(e)}))
        finally:
            for f in P("work/native").glob(p.split("/")[0]+"_USDT_USDT__*.json"):f.unlink()
if __name__=="__main__":
    if sys.argv[1]=="inventory":inventory()
    else:fetch(int(sys.argv[1]),int(sys.argv[2]))

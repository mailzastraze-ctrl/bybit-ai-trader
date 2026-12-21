"""Replay the actual downloader on an immutable native archive, with and without a 24h-old seed.
Counts are simulated exchange-page requests, not a network timing benchmark."""
import bisect
import json
import math
import tempfile
from pathlib import Path
import data as S
from aitrader.research import universe as U

U.TIMEFRAMES.update({"15m":15,"1h":60,"1d":1440})
ROOT=Path("work/native")

class Relay:
    def __init__(self, candles, funding):
        self.candles = candles
        self.funding = funding
        self.calls = 0
    def get(self, path, p):
        self.calls += 1
        if path.endswith("/kline"):
            d = self.candles[int(p["interval"])]
            a = bisect.bisect_left(d["t"], p["start"])
            b = bisect.bisect_right(d["t"], p["end"])
            return {"list": [[str(d[k][i]) for k in ("tohlcvq" if "q" in d else "tohlcv")] for i in range(b-1,a-1,-1)][:p["limit"]]}
        assert path.endswith("/funding/history")
        d = self.funding
        b = bisect.bisect_right(d["t"], p["endTime"])
        return {"list": [{"fundingRateTimestamp":str(d["t"][i]),"fundingRate":str(d["r"][i])}
                         for i in range(b-1,max(-1,b-p["limit"]-1),-1)]}

def trim(d, cutoff):
    n = bisect.bisect_left(d["t"], cutoff)
    return {k:v[:n] for k,v in d.items()}

def main():
    inventory = json.loads(Path("work/inventory.json").read_text())
    published = json.loads(Path("work/published.json").read_text())
    rows = {(r["pair"],r["id"],r["group"],r["rank"]):r for r in published["strategies"]}
    count = {"pairs":0,"series":0,"candles":0,"funding":0,"cold_requests":0,"warm_requests":0,"unavailable":[]}
    for pair in sorted(inventory["pairs"]):
        m = S.load(S.file(ROOT,pair,"meta"))
        recipes = inventory["pairs"][pair]
        known = [rows[(pair,c["id"],c["group"],c["rank"])] for c in recipes if c["strategy"]!="benchmark"]
        if not m:
            if known and all(r.get("error") for r in known):
                count["unavailable"].append(pair)
                continue
            raise ValueError("missing metadata "+pair)
        end, launch = m["end"], m["launch"]
        requested = {c["timeframe"] for c in recipes} | {"1h"}
        tfset = sorted(tf for tf in requested if m["coverage"].get(tf,{}).get("usable"))
        for tf in requested-set(tfset):
            if any(r["timeframe"]==tf and not r.get("error") for r in known):
                raise ValueError("missing usable timeframe "+pair+" "+tf)
            count["unavailable"].append(pair+" "+tf)
        if not tfset:
            continue
        series = {tf:S.load(S.file(ROOT,pair,tf)) for tf in tfset}
        funding = S.load(S.file(ROOT,pair,"funding"))
        if not all(S.valid_series(d,U.TIMEFRAMES[tf]*60000,end) for tf,d in series.items()) or not S.valid_funding(funding,launch,end):
            raise ValueError("invalid native archive "+pair)
        old_end=end-24*S.H
        oldmeta={**m,"end":old_end,"coverage":{}}
        coin={"pair":pair,"symbol":m["symbol"],"launch":launch,
              **({"atlas_anchor":m["atlas_anchor"]} if "atlas_anchor" in m else {})}
        U.HISTORY_DAYS=math.ceil((end-launch)/S.D)+2
        cold=Relay({U.TIMEFRAMES[tf]:d for tf,d in series.items()},funding)
        warm=Relay(cold.candles,funding)
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/"cold",Path(tmp)/"warm"
            a.mkdir(); b.mkdir()
            for tf,d in series.items():
                step=U.TIMEFRAMES[tf]*60000
                seed=trim(d,old_end//step*step)
                assert seed["t"]
                S.file(b,pair,tf).write_text(json.dumps(seed))
                oldmeta["coverage"][tf]={"usable":True,"first":seed["t"][0],"last":seed["t"][-1]}
            S.file(b,pair,"meta").write_text(json.dumps(oldmeta))
            S.file(b,pair,"funding").write_text(json.dumps(trim(funding,old_end)))
            S.prepare_seed(b,pair,launch,end,tfset,U.TIMEFRAMES)
            for tf,d in series.items():
                assert S.file(b,pair,tf).exists(),(pair,tf,"seed unexpectedly rejected")
                for relay,folder in ((cold,a),(warm,b)):
                    if tf=="15m" and "q" in d:
                        S.atlas_candles(relay,coin,folder,end)
                    else:
                        U.download(relay,coin,tf,folder,end)
                        S.repair_gaps(relay,coin,tf,folder,end)
                    assert S.load(S.file(folder,pair,tf))==d,(pair,tf,"candle mismatch")
                count["series"]+=1; count["candles"]+=len(d["t"])
            for relay,folder in ((cold,a),(warm,b)):
                old=S.load(S.file(folder,pair,"funding"))
                out=U.merge_funding(old,S.funding_rows(relay,m["symbol"],launch,end,old),launch)
                assert out==funding,(pair,"funding mismatch")
            count["funding"]+=len(funding["t"])
        count["pairs"]+=1
        count["cold_requests"]+=cold.calls
        count["warm_requests"]+=warm.calls
    assert count["warm_requests"]<count["cold_requests"]
    count["request_reduction"]=count["cold_requests"]/count["warm_requests"]
    print(json.dumps(count,indent=2))
    Path("work/cache-benchmark.json").write_text(json.dumps(count,indent=2))

if __name__=="__main__":
    main()


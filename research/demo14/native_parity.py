"""Read-only parity on the real historical Bybit data and the original archived trade turnover."""
import gzip
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from aitrader.families import get_family
from aitrader.families.demo14 import NAME, candidate_rows
from aitrader.research.screen import to_params
from aitrader.research.universe import Relay

START = pd.Timestamp("2024-12-01", tz="UTC")
END = pd.Timestamp("2026-12-07", tz="UTC")
SINCE = END - pd.Timedelta(days=1200)
COLS = ["long_sig", "short_sig", "exit_long_sig", "exit_short_sig"]
OUT = Path("work/demo14-parity.json")


def native(relay, row):
    tf, pair = row["timeframe"], row["pair"]
    minutes = int(tf[:-1]) * 60
    step = minutes * 60_000
    symbol = pair.split("/")[0] + "USDT"
    info = relay.get("/v5/market/instruments-info", {"category": "linear", "symbol": symbol})["list"]
    match = next(x for x in info if x["symbol"] == symbol and x["contractType"] == "LinearPerpetual"
                 and x["quoteCoin"] == x["settleCoin"] == "USDT")
    since = max(int(SINCE.timestamp()*1000), int(match["launchTime"]))
    end = int(END.timestamp()*1000)
    s = since // step * step
    rows = []
    while s <= end-step:
        e = min(s+999*step, end-step)
        response = relay.get("/v5/market/kline", {"category": "linear", "symbol": symbol,
                                                   "interval": str(minutes), "start": s, "end": e, "limit": 1000})
        assert response["symbol"] == symbol and response["category"] == "linear"
        rows.extend(response["list"])
        s = e+step
    parsed = [[int(r[0]), *map(float,r[1:7])] for r in rows if int(r[0]) >= since and int(r[0]) < end]
    assert all(len(r) == 7 for r in parsed)
    d = pd.DataFrame(parsed, columns=["t","open","high","low","close","volume","quote_turnover"]).sort_values("t")
    assert not d.t.duplicated().any() and d.t.diff().iloc[1:].eq(step).all()
    assert d.t.iloc[-1] == end-step and d.t.iloc[300] <= int(START.timestamp()*1000)
    d["date"] = pd.to_datetime(d.t,unit="ms",utc=True)
    assert np.isfinite(d.iloc[:,1:7]).all().all()
    return d.reset_index(drop=True)


def archived_q(index):
    rows = []
    for path in Path("work/flow").rglob("*.json.gz"):
        if path.parent.name != "ETHFIUSDT":
            continue
        with gzip.open(path,"rt") as fh:
            for day,val in json.load(fh)["days"].items():
                b=np.asarray(val["b"],dtype=float)
                if b.size!=1056:
                    continue
                rows.append(pd.Series(b.reshape(96,11)[:,5],index=pd.date_range(day,periods=96,freq="15min",tz="UTC")))
    assert rows, "missing ETHFI archive"
    q=pd.concat(rows).sort_index()
    q=q[~q.index.duplicated()]
    return q.resample("4h").sum(min_count=16).reindex(index).to_numpy()


def original(d, variant):
    c=d.close
    def cross(a,b):
        return (a>b)&(a.shift()<=b)
    if variant == 1:
        delta=c.diff()
        r=100-100/(1+delta.clip(lower=0).ewm(alpha=1/5,adjust=False).mean()/(-delta.clip(upper=0)).ewm(alpha=1/5,adjust=False).mean())
        ema=c.ewm(span=100,adjust=False).mean()
        L=cross(r,25)&(c>ema); S=cross(-r,-75)&(c<ema)
        el=cross(r,45); es=cross(-r,-55)
    else:
        n,th=(52,3.5) if variant==0 else (10,2.5)
        z=(c-c.rolling(n).mean())/c.rolling(n).std(ddof=0)
        L=cross(z,-th); S=cross(-z,-th); el=cross(z,0); es=cross(-z,0)
        if variant==2:
            q=d.quote_turnover
            cond=(q/q.rolling(48).median()).rolling(3).max()>1.5
            L&=cond; S&=cond
    L.iloc[:100]=False; S.iloc[:100]=False
    en=L.fillna(False).astype(int)-S.fillna(False).astype(int)
    ex=el.fillna(False).astype(int)-es.fillna(False).astype(int)
    return pd.DataFrame(dict(zip(COLS,[en==1,en==-1,ex==1,ex==-1],strict=True)))


def main():
    relay=Relay(os.environ["LAB_SERVER"],os.environ["GITHUB_RUN_ID"])
    result={"start":str(START),"end":str(END),"adapter_revision":os.environ["ADAPTER_SHA"],"pairs":[]}
    for i,row in enumerate(candidate_rows()):
        d=native(relay,row)
        hist=d.copy()
        window=(d.date>=START)&(d.date<END)
        x={"pair":row["pair"],"bars":int(window.sum())}
        if i==2:
            hist["quote_turnover"]=archived_q(pd.DatetimeIndex(d.date))
            valid=window & hist.quote_turnover.notna() & (hist.quote_turnover>0)
            x["archive_coverage"]=float(valid.sum()/window.sum())
            assert x["archive_coverage"]>=.995
            relative=(d.quote_turnover[valid]-hist.quote_turnover[valid]).abs()/hist.quote_turnover[valid]
            x["turnover_relative_error_p50"]=float(relative.quantile(.5))
            x["turnover_relative_error_p99"]=float(relative.quantile(.99))
            x["turnover_relative_error_max"]=float(relative.max())
        expected=original(hist,i)
        fam=get_family(NAME)
        frozen=fam.populate(hist,to_params(row))[COLS]
        live=fam.populate(d,to_params(row))[COLS]
        x["reference_formula_mismatch"]=int((expected[window]!=frozen[window]).sum().sum())
        x["native_input_mismatch"]=int((expected[window]!=live[window]).sum().sum())
        x["reference_entries"]=int(expected.loc[window,COLS[:2]].sum().sum())
        x["native_entries"]=int(live.loc[window,COLS[:2]].sum().sum())
        x["same_side_entry_exit_conflicts"]=int(((live.long_sig&live.exit_long_sig)|(live.short_sig&live.exit_short_sig))[window].sum())
        result["pairs"].append(x)
        print(json.dumps(x),flush=True)
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text(json.dumps(result,indent=2))
    assert all(x["reference_formula_mismatch"]==0 and x["native_input_mismatch"]==0
               and x["same_side_entry_exit_conflicts"]==0 for x in result["pairs"]), "signal parity is not complete"


if __name__=="__main__":
    main()

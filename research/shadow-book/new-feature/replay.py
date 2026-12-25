"""Manual Bybit research replay with separate frozen prospective ledgers."""
import argparse
import concurrent.futures
import importlib.util
import json
from pathlib import Path
from datetime import datetime, timezone
from statistics import mean

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("market_fetch", HERE.parents[1] / "exit-quality/fetch.py")
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)
H = fetch.HOUR
D = 24 * H
W = 7 * D
Q = H // 4
ALTS = ("SOL", "XRP", "LINK", "SUI", "DOGE", "ADA", "HYPE", "AVAX", "BNB", "AAVE")
COST = .002
HISTORICAL_END = 1798210800000  # 2026-12-25 15:00 UTC
FREEZE = 1798243200000  # 2026-12-26 00:00 UTC


def iso(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).isoformat()


def spot_arrays(archive, coin, tf):
    path = archive / "native" / f"{coin}_USDT_USDT__{tf}.json"
    return json.loads(path.read_text())


def universe(archive, end):
    instruments = fetch.request("instruments-info", {"settleCoin": "USDC", "limit": 1000})
    pairs = {row["baseCoin"]: row for row in instruments if row.get("settleCoin") == "USDC"
             and row.get("contractType") == "LinearPerpetual" and row["status"] == "Trading"
             and int(row["launchTime"]) < end - D}
    ranked = []
    for coin, row in pairs.items():
        try:
            data = spot_arrays(archive, coin, "1h")
        except FileNotFoundError:
            continue
        turnover = [v * c for t, v, c in zip(data["t"], data["v"], data["c"]) if end-D <= t < end]
        if len(turnover) == 24:
            ranked.append((sum(turnover), coin, row["symbol"], int(row["fundingInterval"])))
    return sorted(ranked, reverse=True)[:20]


def timed_funding(symbol, start, end):
    data = fetch.funding(symbol, start, end)
    return dict(zip(data["t"], data["r"]))


def schedule_present(rates, start, step):
    return all(t in rates for t in range(start, start+W, step))


def paired(archive, item, end, actual=False):
    _, coin, other, minutes = item
    monday = ((end // D - 4) // 7 * 7 + 4) * D
    start = monday - 16*W
    try:
        usdt = spot_arrays(archive, coin, "funding")
        a = dict(zip(usdt["t"], usdt["r"]))
    except FileNotFoundError:
        a = timed_funding(coin+"USDT",start,end)
    b = timed_funding(other, start, monday)
    info = fetch.request("instruments-info", {"symbol":coin+"USDT"})[0]
    step_a = int(info["fundingInterval"]) * 60_000
    spreads = []
    trades = []
    priced = []
    covered = 0
    candidates = 0
    for t in range(start, monday, W):
        window = spreads[-4:]
        signal = 0
        if len(window) == 4 and all(x is not None for x in window):
            if min(window) > .0034:
                signal = 1
            if max(window) < -.0034:
                signal = -1
        complete = schedule_present(a, t, step_a) and schedule_present(b, t, minutes*60_000)
        spread = .5*(sum(v for k,v in a.items() if t < k < t+W)-sum(v for k,v in b.items() if t < k < t+W)) if complete else None
        spreads.append(spread)
        if t < start+4*W:
            continue
        covered += int(complete)
        candidates += bool(signal)
        if signal and complete:
            trades.append({"entry":t,"exit":t+W,"funding":signal*spread,"less_stress":signal*spread-.0034})
            if actual and t >= FREEZE and t+W < end:
                bars_a = fetch.series(coin+"USDT",60,t,t+W+H)
                bars_b = fetch.series(other,60,t,t+W+H)
                prices_a, _ = columns(bars_a)
                prices_b, _ = columns(bars_b)
                if all(ts in prices for ts in (t,t+W) for prices in (prices_a,prices_b)):
                    gross = .5*signal*(prices_b[t+W]/prices_b[t]-prices_a[t+W]/prices_a[t])
                    priced.append([t,t+W,signal,gross,signal*spread,gross+signal*spread-COST])
    return {"family":"funding","coin":coin,"usdc":other,"weeks":12,"covered":covered,
            "signals":candidates,"funding_only":trades,"trades":priced,
            "max_spread_bp": max((abs(x)*10000 for x in spreads[4:] if x is not None), default=None)}


def oi_data(coin, start, end):
    points = {}
    for left in range(start, end, 180*H):
        right = min(end,left+180*H)
        rows = fetch.request("open-interest", {"symbol":coin+"USDT","intervalTime":"1h",
                             "startTime":left,"endTime":right-1,"limit":200})
        points.update((int(r["timestamp"]),float(r["openInterest"])) for r in rows
                      if left <= int(r["timestamp"]) < right and float(r["openInterest"]) > 0)
    return points


def columns(data):
    return dict(zip(data["t"],data["o"])), dict(zip(data["t"],data["c"]))


def income(rates, grid, enter, leave, direction):
    if any(t not in rates for t in range(((enter//grid)+1)*grid,leave+1,grid)):
        return None
    return -direction * sum(r for t,r in rates.items() if enter < t <= leave)


def trade(opens, rates, grid, enter, leave, direction):
    if not opens.get(enter) or not opens.get(leave):
        return None
    fund = income(rates,grid,enter,leave,direction)
    if fund is None:
        return None
    change = direction*(opens[leave]/opens[enter]-1)
    return [enter,leave,direction,change,fund,change+fund-COST]


def direction_rows(archive, coin, anchor, start, end):
    try:
        hour = spot_arrays(archive,coin,"1h")
        if hour["t"][0] > start-14*H:
            raise FileNotFoundError("insufficient archive start")
    except FileNotFoundError:
        hour = fetch.series(coin+"USDT",60,start-14*H,end)
    op, cl = columns(hour)
    try:
        funding = spot_arrays(archive,coin,"funding")
        rates = dict(zip(funding["t"],funding["r"]))
    except FileNotFoundError:
        rates = timed_funding(coin+"USDT",start-D,end)
    info = fetch.request("instruments-info", {"symbol":coin+"USDT"})[0]
    grid = int(info["fundingInterval"])*60_000
    results = []
    try:
        oi = oi_data(coin,start-13*H,end)
        for hours in (4,8,12):
            ledger = []
            coverage = 0
            for t in range((start//(12*H)+1)*12*H,end-12*H+1,12*H):
                seen = t-H
                past = seen-hours*H
                if not all(x in oi and x-H in cl for x in (seen,past)):
                    continue
                coverage += 1
                move = cl[seen-H]-cl[past-H]
                if move and oi[seen] > oi[past]:
                    row = trade(op,rates,grid,t,t+12*H,-1 if move > 0 else 1)
                    if row:
                        ledger.append(row)
            results.append({"family":"oi","coin":coin,"lookback":hours,"known":coverage,"trades":ledger})
    except (OSError,ValueError) as exc:
        results.append({"family":"oi","coin":coin,"error":str(exc)})
    try:
        alt = fetch.series(coin+"USDT",15,start-2*H,end)
        alt_open, alt_close = columns(alt)
        for minutes in (15,30,60):
            ledger = []
            coverage = 0
            for t in range(start+H,end-H-Q+1,H):
                enter = t+Q
                first = t-Q-minutes*60_000
                last = t-Q
                data = (*anchor,alt_close)
                if not all(first in prices and last in prices for prices in data):
                    continue
                coverage += 1
                btc, eth, alt_move = (prices[last]/prices[first]-1 for prices in data)
                direction = 1 if min(btc,eth) > 0 and alt_move < min(btc,eth) else (
                    -1 if max(btc,eth) < 0 and alt_move > max(btc,eth) else 0)
                if direction:
                    row = trade(alt_open,rates,grid,enter,enter+H,direction)
                    if row:
                        ledger.append(row)
            results.append({"family":"lead_lag","coin":coin,"lookback":minutes,"known":coverage,"trades":ledger})
    except (OSError,ValueError) as exc:
        results.append({"family":"lead_lag","coin":coin,"error":str(exc)})
    return results


def summarize(rows):
    result = {}
    for family in ("funding","oi","lead_lag"):
        subset = [r for r in rows if r["family"] == family and "error" not in r]
        trades = [t[-1] for r in subset for t in r.get("trades",[])]
        gains = sum(max(t,0) for t in trades)
        losses = sum(max(-t,0) for t in trades)
        result[family] = {"variants":len(subset),"trades":len(trades),"pf":gains/losses if losses else None,
                          "mean_bp":10000*mean(trades) if trades else None,
                          "priced_weeks":sum(r.get("covered",0) for r in subset),
                          "signals":sum(r.get("signals",0) for r in subset)}
    return result


def historical(archive, end, frozen=None, from_time=None):
    if frozen is None:
        universe_rows = universe(archive,end)
    else:
        info = fetch.request("instruments-info", {"settleCoin":"USDC","limit":1000})
        steps = {row["symbol"]:int(row["fundingInterval"]) for row in info if row.get("settleCoin") == "USDC"}
        universe_rows = [(0,r["coin"],r["usdc"],steps[r["usdc"]]) for r in frozen if r["family"]=="funding"]
    start = end-15*D if from_time is None else from_time
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        anchors = [pool.submit(fetch.series,coin+"USDT",15,start-2*H,end) for coin in ("BTC","ETH")]
        spread = {pool.submit(paired,archive,item,end,frozen is not None):item[1] for item in universe_rows}
        anchor = [columns(job.result())[1] for job in anchors]
        direction = {pool.submit(direction_rows,archive,coin,anchor,start,end):coin for coin in ALTS}
        rows = []
        for family,jobs in (("funding",spread),("direction",direction)):
            for job in concurrent.futures.as_completed(jobs):
                try:
                    value = job.result()
                    rows.extend(value if isinstance(value,list) else [value])
                    print("OK",family,jobs[job],flush=True)
                except (OSError,ValueError,KeyError,IndexError) as exc:
                    rows.append({"family":family,"coin":jobs[job],"error":str(exc)})
                    print("ERROR",family,jobs[job],str(exc),flush=True)
    return universe_rows, sorted(rows,key=lambda row:(row["family"],row["coin"],row.get("lookback",0)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive",type=Path)
    parser.add_argument("--out",type=Path,default=HERE)
    parser.add_argument("--forward",action="store_true")
    args = parser.parse_args()
    end = json.loads((args.archive/"inventory.json").read_text())["end"]
    target = args.out/"shadow.json"
    if args.forward:
        doc = json.loads(target.read_text())
        if doc["freeze"] != iso(FREEZE) or end <= FREEZE:
            raise ValueError("forward snapshot must end after the frozen start")
        last = int(datetime.fromisoformat(doc.get("through",doc["freeze"])).timestamp()*1000)
        if end < last:
            raise ValueError("forward snapshots must be monotone")
        if end == last:
            return
        _, rows = historical(args.archive,end,doc["recipes"],max(FREEZE,last-D))
        closed = {tuple(row["key"]):row for row in doc["closed"]}
        for row in rows:
            for trade_row in row.get("trades",[]):
                if trade_row[0] >= FREEZE:
                    key = (row["family"],row["coin"],row.get("lookback"),trade_row[0])
                    closed.setdefault(key,{"key":key,"trade":trade_row})
        doc["closed"] = sorted(closed.values(),key=lambda row:(row["trade"][0],str(row["key"])))
        errors = [{k:r[k] for k in ("family","coin","error")} for r in rows if "error" in r]
        if not errors:
            doc["through"] = iso(end)
        doc["refresh_errors"] = errors
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc,separators=(",",":"))+"\n")
        tmp.replace(target)
        return
    if end != HISTORICAL_END:
        raise ValueError("historical replay requires the registered 25 December archive")
    markets, rows = historical(args.archive,end)
    summary = summarize(rows)
    args.out.mkdir(parents=True,exist_ok=True)
    payload = {"through":iso(end),"budget":80,"attempted":len(markets)+6*len(ALTS),
               "summary":summary,"rows":rows}
    (args.out/"result.json").write_text(json.dumps(payload,separators=(",",":"))+"\n")
    tickets = [{"family":"funding","coin":coin,"usdc":symbol} for _,coin,symbol,_ in markets]
    tickets += [{"family":family,"coin":coin,"lookback":size} for coin in ALTS
                for family,sizes in (("oi",(4,8,12)),("lead_lag",(15,30,60))) for size in sizes]
    manifest = {"tag":"new-feature","freeze":iso(FREEZE),"recipes":tickets,
                "closed":[],"source":"independent manual shadow ledger",
                "note":"Only observations after freeze can enter this ledger."}
    if target.exists() and json.loads(target.read_text())["recipes"] != tickets:
        raise ValueError("refusing to overwrite existing frozen recipes")
    if not target.exists():
        target.write_text(json.dumps(manifest,indent=2)+"\n")
    print(json.dumps(summary,ensure_ascii=False),flush=True)


if __name__ == "__main__":
    main()

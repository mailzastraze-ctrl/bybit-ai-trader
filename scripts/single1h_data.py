"""1h candles for the single-asset champions v2 (research/single1h/protocol.json).

The first single-asset search (research/single/) worked on 2h candles: 2h–12h strategies hold 30–185 trades in three
years, which is why only two of them could pass the correction for ~300 checks. 1h candles give a 1h strategy about
twice the trades in the same years. Bybit's 1h history cannot be fetched from GitHub runners, so both windows come
from Binance's public archive, for the same asset as on Bybit (the 2h identity check of scripts/prehistory_data.py:
over the first 60 days of the Bybit series both closes agree within 2 % after a power-of-ten scale and the moves
correlate ≥ 0.9):

    PAIR__pre.json     1h candles before the cutoff (the first Bybit candle any search saw, as in research/single/)
    PAIR__recent.json  1h candles from the cutoff on (the Bybit years, on Binance's prices), with funding

USDT-M futures where they exist, spot (scaled) for the months futures do not have. Complete months only.

    python scripts/single1h_data.py --instruments I --extra L --shard N --candles DIR[,DIR] --out DIR

--pairs P1,P2 (instead of a shard): only these assets, whatever their shard (the candidates' recheck).
--mark: also the futures' 15m/1h mark-price candles from the cutoff on (PAIR__mark.json) – the liquidation price's source.
--bybit-funding: the recent window carries Bybit's own funding (the screen's cache PAIR__funding.json) instead of Binance's.
"""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import prehistory_data as P

IV = "1h"   # --interval 15m: the 15m archive (single-asset champions v3)


def klines(market: str, sym: str, month: str) -> list[tuple]:
    blob = P._get(f"{P.ROOT}/{P.MARKETS[market]}/{sym}/{IV}/{sym}-{IV}-{month}.zip")
    out = []
    for p in P._csv(blob) if blob else []:
        t = int(float(p[0]))
        t = t // 1000 if t > 10**14 else t
        out.append((t, float(p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5])))
    return out


def match(base: str, bybit: dict) -> dict:
    """The Binance markets that are this Bybit asset (identity checked on 2h, as the first search did)."""
    t0 = int(bybit["t"][0])
    check_months = sorted({P._month(t0), P._month(t0 + 31 * P.DAY_MS), P._month(t0 + 59 * P.DAY_MS)})
    picked, tried = {}, []
    for market in ("futures", "spot"):
        for sym in P.candidates(base):
            avail2 = P.months(f"{P.MARKETS[market]}/{sym}/2h/", max(check_months))
            if not avail2 or not any(m in avail2 for m in check_months):
                continue
            rows = [r for m in check_months if m in avail2 for r in P.klines(market, sym, m)]
            chk = P.same_asset(rows, bybit, t0)
            tried.append({"market": market, "symbol": sym, "check": chk})
            if chk and chk["ok"]:
                picked[market] = {"symbol": sym, "check": chk,
                                  "months": P.months(f"{P.MARKETS[market]}/{sym}/{IV}/", P._month(int(time.time() * 1000)))}
                break
    return {"picked": picked, "tried": tried}


def mark_candles(fut: dict, cutoff: int, now_ms: int) -> dict:
    """Binance USDT-M mark-price candles of the matched futures symbol from the cutoff on (scaled like the prices)."""
    s, this_month, out = fut["check"]["scale"], P._month(now_ms), {}
    for mo in P.months(f"data/futures/um/monthly/markPriceKlines/{fut['symbol']}/{IV}/", this_month):
        if mo < P._month(cutoff) or mo >= this_month:
            continue
        blob = P._get(f"{P.ROOT}/data/futures/um/monthly/markPriceKlines/{fut['symbol']}/{IV}/{fut['symbol']}-{IV}-{mo}.zip")
        for p in P._csv(blob) if blob else []:
            t = int(float(p[0]))
            t = t // 1000 if t > 10**14 else t
            if t >= cutoff:
                out[t] = (float(p[1]) * s, float(p[2]) * s, float(p[3]) * s, float(p[4]) * s)
    ts = sorted(out)
    return {"t": ts, "o": [out[t][0] for t in ts], "h": [out[t][1] for t in ts], "l": [out[t][2] for t in ts],
            "c": [out[t][3] for t in ts]}


def history(pair: str, base: str, bybit: dict, now_ms: int) -> dict:
    t0 = int(bybit["t"][0])
    cutoff = min(t0, now_ms - P.SEARCH_DAYS * P.DAY_MS)
    m = match(base, bybit)
    picked = m["picked"]
    if not picked:
        return {"pair": pair, "ok": False, "cutoff": cutoff, "why": "no Binance market is the same asset", "tried": m["tried"]}
    this_month = P._month(now_ms)
    bars: dict[int, tuple] = {}
    used = {"futures": [], "spot": []}
    fut = picked.get("futures")
    for market in ("futures", "spot"):   # futures first; spot only for months futures do not have
        p = picked.get(market)
        if not p:
            continue
        s = p["check"]["scale"]
        for mo in p["months"]:
            if mo >= this_month or (market == "spot" and fut and mo in fut["months"]):
                continue
            n0 = len(bars)
            for t, o, h, lo, c, v in klines(market, p["symbol"], mo):
                if t not in bars:
                    bars[t] = (o * s, h * s, lo * s, c * s, v / s)
            if len(bars) > n0:
                used[market].append(mo)
    fund_t, fund_r = [], []
    if fut:
        for mo in used["futures"]:
            for t, r in P.funding(fut["symbol"], mo):
                fund_t.append(t)
                fund_r.append(r)
    # young on Bybit (scripts/prehistory_data.py LATE_DAYS): nothing before its Bybit start – the same ticker may have been
    # another coin on Binance (LIT: Litentry there for years, Lighter on Bybit since 30.12.2025)
    floor = t0 if t0 > cutoff + P.LATE_DAYS * P.DAY_MS else 0
    ts = sorted(t for t in bars if t >= floor)
    src = {"futures": fut and {"symbol": fut["symbol"], "months": len(used["futures"]), "check": fut["check"]},
           "spot": picked.get("spot") and {"symbol": picked["spot"]["symbol"], "months": len(used["spot"]),
                                           "check": picked["spot"]["check"]}}

    def part(sel) -> dict:
        tt = [t for t in ts if sel(t)]
        ft = [(t, r) for t, r in zip(fund_t, fund_r, strict=True) if sel(t)]
        return {"t": tt, "o": [bars[t][0] for t in tt], "h": [bars[t][1] for t in tt], "l": [bars[t][2] for t in tt],
                "c": [bars[t][3] for t in tt], "v": [bars[t][4] for t in tt],
                "fund": {"t": [t for t, _ in ft], "r": [r for _, r in ft]}}
    return {"pair": pair, "ok": bool(ts), "cutoff": cutoff, "bybit_from": t0, "young": bool(floor), "source": src, "tried": m["tried"],
            "pre": part(lambda t: t < cutoff), "recent": part(lambda t: t >= cutoff), "_fut": fut}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--instruments", required=True)
    ap.add_argument("--extra", default="")
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--candles", required=True, help="the Bybit 2h candle cache(s) of this shard, comma-separated")
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval", default="1h", choices=["1h", "15m"])
    ap.add_argument("--pairs", default="", help="comma-separated pairs (any shard) instead of the shard's")
    ap.add_argument("--mark", action="store_true", help="also the futures' mark-price candles from the cutoff on")
    ap.add_argument("--bybit-funding", action="store_true", help="Bybit's funding (the screen's cache) in the recent window")
    a = ap.parse_args()
    global IV
    IV = a.interval
    base_min = 60 if IV == "1h" else 15
    inst = {c["pair"]: c for c in json.loads(Path(a.instruments).read_text()).get("crypto", [])}
    if a.extra and Path(a.extra).exists():
        for c in json.loads(Path(a.extra).read_text()).get("assets", []):
            if c.get("kind") == "young" and c["pair"] not in inst:
                inst[c["pair"]] = c
    folders = [Path(x) for x in str(a.candles).split(",") if x]
    wanted = {x.strip() for x in a.pairs.split(",") if x.strip()}
    pairs = sorted(p for p in inst if (p in wanted if wanted else inst[p].get("shard") == a.shard))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    now_ms = int(time.time() * 1000)

    def one(pair: str) -> dict:
        f = next((d / P.series_file(pair, "2h") for d in folders if (d / P.series_file(pair, "2h")).exists()), None)
        if f is None:
            return {"pair": pair, "ok": False, "why": "no Bybit 2h candles in the cache"}
        try:
            doc = history(pair, inst[pair]["base"], json.loads(f.read_text()), now_ms)
        except Exception as e:  # noqa: BLE001 – one coin never stops the shard
            return {"pair": pair, "ok": False, "why": str(e)[:200]}
        fut = doc.pop("_fut", None)
        if doc.get("ok") and a.bybit_funding:
            ff = f.parent / P.series_file(pair, "funding")
            if ff.exists():
                bf = json.loads(ff.read_text())
                doc["recent"]["fund"] = {"t": bf.get("t") or [], "r": bf.get("r") or []}
                doc["funding_source"] = "bybit"
        if doc.get("ok") and a.mark and fut:
            mk = mark_candles(fut, doc["cutoff"], now_ms)
            if mk["t"]:
                (out / P.series_file(pair, "mark")).write_text(json.dumps(mk | {"pair": pair}, separators=(",", ":")))
            doc["mark_bars"] = len(mk["t"])
        info = {k: v for k, v in doc.items() if k not in ("pre", "recent")}
        for key in ("pre", "recent"):
            d = doc.get(key)
            info[key] = len(d["t"]) if d else 0
            if d and d["t"]:
                (out / P.series_file(pair, key)).write_text(json.dumps(
                    d | {"cutoff": doc["cutoff"], "source": f"binance-{IV}", "pair": pair, "base_minutes": base_min},
                    separators=(",", ":")))
        return info

    with ThreadPoolExecutor(8) as ex:
        docs = list(ex.map(one, pairs))
    (out / f"coverage-{a.shard}.json").write_text(json.dumps(docs, ensure_ascii=False))
    print(f"shard {a.shard}: {len(pairs)} assets, {IV} history for {sum(1 for d in docs if d.get('ok'))}")
    for d in docs:
        print(f"  {d['pair']}: " + (f"{d['pre']} early + {d['recent']} recent {IV} bars, cutoff "
                                     f"{datetime.fromtimestamp(d['cutoff'] / 1000, UTC):%Y-%m-%d}" if d.get("ok")
                                     else f"none ({d.get('why')})"))


if __name__ == "__main__":
    main()

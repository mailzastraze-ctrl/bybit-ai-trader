"""Early history for the prehistory exam (screener/prehistory.js; research/prehistory/protocol.json).

For every coin of one shard that has a configuration to test: Binance's public archive (data.binance.vision, reachable
from GitHub runners, unlike Bybit's API) gives the 2h candles of the same coin from before the first Bybit candle any
search of the project saw. USDT-M futures where they exist (with their funding), spot for older months.

The Binance symbol is accepted only if it is the same asset as on Bybit: over the first 60 days of the Bybit series
both markets' 2h closes must agree within 2 % (after a power-of-ten price scale such as 1000FLOKI ↔ FLOKI) and their
2h moves must correlate ≥ 0.9. Nothing after the cutoff is kept.

    python scripts/prehistory_configs.py OUT                     # the configurations (all shards)
    python scripts/prehistory_data.py --configs C --instruments I --shard N --candles DIR --out DIR
"""

from __future__ import annotations

import argparse
import io
import json
import math
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

ROOT = "https://data.binance.vision"
LIST = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
DAY_MS = 86_400_000
H2 = 7_200_000
SEARCH_DAYS = 1215          # the screen keeps 1 200 days; 15 days of margin for screens up to two weeks old
# An asset whose Bybit series starts more than LATE_DAYS after the search window began is young on Bybit: the identity
# check covers its first 60 Bybit days only, and Binance may have used the same ticker for another coin before (LIT:
# Litentry on Binance for years, Lighter on Bybit since 30.12.2025). Its Binance history before its Bybit start is not used.
LATE_DAYS = 30
MARKETS = {"futures": "data/futures/um/monthly/klines", "spot": "data/spot/monthly/klines"}


def _session():
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = "aitrader-research/1.0"
    return s


SESSION = None


def _get(url: str) -> bytes | None:
    global SESSION
    SESSION = SESSION or _session()
    for i in range(4):
        try:
            r = SESSION.get(url, timeout=60)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except Exception as e:  # noqa: BLE001 – network hiccups: retry, then give up on this file
            if i == 3:
                print(f"  {url}: {str(e)[:120]}")
                return None
            time.sleep(2 * (i + 1))
    return None


LISTING_OK: bool | None = None   # None: not tried yet; False: the bucket listing is unreachable → probe files


def _probe(prefix: str, until: str) -> list[str]:
    """Without the listing: months are contiguous from the listing month on, so find the first one by bisection."""
    sym = prefix.rstrip("/").split("/")[-2]
    first_year = 2019 if "/futures/" in prefix else 2017

    def has(m: str) -> bool:
        import requests
        try:
            return requests.head(f"{ROOT}/{prefix}{sym}-2h-{m}.zip", timeout=30).status_code == 200
        except requests.RequestException:
            return False
    y, mo = map(int, until.split("-"))
    allm = [f"{yy}-{mm:02d}" for yy in range(first_year, y + 1) for mm in range(1, 13) if f"{yy}-{mm:02d}" <= until]
    if not allm or not has(allm[-1]):
        return []
    lo, hi = 0, len(allm) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if has(allm[mid]):
            hi = mid
        else:
            lo = mid + 1
    return allm[lo:]


def months(prefix: str, until: str = "") -> list[str]:
    """Months (YYYY-MM) with a file under an archive folder, from the bucket's listing (or by probing)."""
    global LISTING_OK
    if LISTING_OK is False:
        return _probe(prefix, until)
    out, marker = [], ""
    for page in range(10):
        blob = _get(f"{LIST}?delimiter=/&prefix={prefix}" + (f"&marker={marker}" if marker else ""))
        if not blob:
            if page == 0 and LISTING_OK is None:
                LISTING_OK = False
                print("  the archive listing is unreachable: probing files instead")
                return _probe(prefix, until)
            break
        LISTING_OK = True
        root = ElementTree.fromstring(blob)
        ns = {"s": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
        keys = [k.text or "" for k in root.findall("s:Contents/s:Key" if ns else "Contents/Key", ns)]
        for k in keys:
            m = re.search(r"-(\d{4}-\d{2})\.zip$", k)
            if m:
                out.append(m.group(1))
        trunc = root.find("s:IsTruncated" if ns else "IsTruncated", ns)
        if trunc is None or (trunc.text or "").lower() != "true" or not keys:
            break
        marker = keys[-1]
    return sorted(set(out))


def _csv(blob: bytes) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        raw = z.read(z.namelist()[0]).decode()
    return [ln.split(",") for ln in raw.strip().splitlines() if ln and ln[0].isdigit()]


def klines(market: str, sym: str, month: str) -> list[tuple]:
    blob = _get(f"{ROOT}/{MARKETS[market]}/{sym}/2h/{sym}-2h-{month}.zip")
    out = []
    for p in _csv(blob) if blob else []:
        t = int(float(p[0]))
        t = t // 1000 if t > 10**14 else t
        out.append((t, float(p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5])))
    return out


def funding(sym: str, month: str) -> list[tuple]:
    blob = _get(f"{ROOT}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{month}.zip")
    out = []
    for p in _csv(blob) if blob else []:
        try:
            out.append((int(float(p[0])), float(p[2])))
        except (IndexError, ValueError):
            continue
    return out


def candidates(base: str) -> list[str]:
    """Binance symbols that may be the Bybit coin (the price scale is checked against Bybit later)."""
    names = [base]
    m = re.match(r"^(1000000|100000|10000|1000)(.+)$", base)
    if m:
        names += [m.group(2), "1000" + m.group(2)]
    m = re.match(r"^(.+?)(1000)$", base)
    if m:
        names += ["1000" + m.group(1), m.group(1)]
    if not base[0].isdigit():
        names += ["1000" + base]
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n + "USDT")
    return out


def _month(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m")


def same_asset(bin_rows: list[tuple], bybit: dict, t0: int) -> dict | None:
    """Binance and Bybit over the first 60 days of the Bybit series: price scale, agreement, correlation."""
    by = {t: c for t, c in zip(bybit["t"], bybit["c"], strict=False) if t0 <= t < t0 + 60 * DAY_MS}
    pts = sorted((t, r[4], by[t]) for r in bin_rows if (t := r[0]) in by and r[4] > 0 and by[t] > 0)
    if len(pts) < 100:
        return None
    ratios = sorted(b / a for _, a, b in pts)
    med = ratios[len(ratios) // 2]
    k = round(math.log10(med))
    if abs(math.log10(med) - k) > 0.05:
        return None
    scale = 10.0 ** k
    adj = med / scale
    ra = [math.log(pts[i][1] / pts[i - 1][1]) for i in range(1, len(pts)) if pts[i][0] - pts[i - 1][0] == H2]
    rb = [math.log(pts[i][2] / pts[i - 1][2]) for i in range(1, len(pts)) if pts[i][0] - pts[i - 1][0] == H2]
    if len(ra) < 80:
        return None
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb, strict=True))
    va, vb = sum((x - ma) ** 2 for x in ra), sum((y - mb) ** 2 for y in rb)
    corr = cov / math.sqrt(va * vb) if va > 0 and vb > 0 else 0.0
    if abs(adj - 1) > 0.02 or corr < 0.9:
        return {"ok": False, "scale": scale, "ratio": round(adj, 4), "corr": round(corr, 3), "points": len(pts)}
    return {"ok": True, "scale": scale, "ratio": round(adj, 4), "corr": round(corr, 3), "points": len(pts)}


def coin_history(pair: str, base: str, bybit: dict, now_ms: int) -> dict:
    t0 = int(bybit["t"][0])
    cutoff = min(t0, now_ms - SEARCH_DAYS * DAY_MS)
    if t0 > cutoff + LATE_DAYS * DAY_MS:
        return {"pair": pair, "ok": False, "cutoff": cutoff, "bybit_from": t0,
                "why": "young on Bybit: Binance history before its Bybit start is not verified as the same asset"}
    check_months = sorted({_month(t0), _month(t0 + 31 * DAY_MS), _month(t0 + 59 * DAY_MS)})
    picked: dict[str, dict] = {}
    tried = []
    for market in ("futures", "spot"):
        for sym in candidates(base):
            avail = months(f"{MARKETS[market]}/{sym}/2h/", max(check_months))
            if not avail:
                continue
            early = [m for m in avail if m <= _month(cutoff)]
            if not early:
                tried.append({"market": market, "symbol": sym, "why": "listed after the cutoff"})
                continue
            rows = [r for m in check_months if m in avail for r in klines(market, sym, m)]
            chk = same_asset(rows, bybit, t0)
            tried.append({"market": market, "symbol": sym, "check": chk})
            if chk and chk["ok"]:
                picked[market] = {"symbol": sym, "months": early, "check": chk}
                break
    if not picked:
        return {"pair": pair, "ok": False, "cutoff": cutoff, "bybit_from": t0, "tried": tried}
    bars: dict[int, tuple] = {}
    used = {"futures": [], "spot": []}
    fut = picked.get("futures")
    for market in ("futures", "spot"):   # futures first; spot only for months futures do not have
        p = picked.get(market)
        if not p:
            continue
        for m in p["months"]:
            if market == "spot" and fut and m in fut["months"]:
                continue
            s = p["check"]["scale"]
            n0 = len(bars)
            for t, o, h, lo, c, v in klines(market, p["symbol"], m):
                if t < cutoff and t not in bars:
                    bars[t] = (o * s, h * s, lo * s, c * s, v / s)
            if len(bars) > n0:
                used[market].append(m)
    fund_t, fund_r = [], []
    if fut:
        for m in used["futures"]:
            for t, r in funding(fut["symbol"], m):
                if t < cutoff:
                    fund_t.append(t)
                    fund_r.append(r)
    ts = sorted(bars)
    return {"pair": pair, "ok": bool(ts), "cutoff": cutoff, "bybit_from": t0,
            "t": ts, "o": [bars[t][0] for t in ts], "h": [bars[t][1] for t in ts], "l": [bars[t][2] for t in ts],
            "c": [bars[t][3] for t in ts], "v": [bars[t][4] for t in ts],
            "fund": {"t": fund_t, "r": fund_r},
            "source": {"futures": fut and {"symbol": fut["symbol"], "months": used["futures"], "check": fut["check"]},
                       "spot": picked.get("spot") and {"symbol": picked["spot"]["symbol"], "months": used["spot"],
                                                       "check": picked["spot"]["check"]}},
            "tried": tried}


def series_file(pair: str, tf: str) -> str:   # as aitrader.research.universe.series_file
    b = pair
    for ch in ["/", " ", ".", "@", "$", "+", ":"]:
        b = b.replace(ch, "_")
    return f"{b}__{tf}.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", required=True)
    ap.add_argument("--instruments", required=True)
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--candles", required=True, help="the Bybit candle cache(s) of this shard, comma-separated")
    ap.add_argument("--out", required=True)
    ap.add_argument("--all", action="store_true", help="every coin of the shard, not only those with a configuration")
    ap.add_argument("--extra", default="", help="the new assets lab's list.json: its young coins join the instruments")
    ap.add_argument("--window", default="early", choices=["early", "recent"],
                    help="early: Binance before Bybit; recent: the screen's own Bybit candles (cross-coin configurations)")
    a = ap.parse_args()
    configs = json.loads(Path(a.configs).read_text())
    inst = {c["pair"]: c for c in json.loads(Path(a.instruments).read_text()).get("crypto", [])}
    if a.extra and Path(a.extra).exists():
        for c in json.loads(Path(a.extra).read_text()).get("assets", []):
            if c.get("kind") == "young" and c["pair"] not in inst:
                inst[c["pair"]] = c
    folders = [Path(x) for x in str(a.candles).split(",") if x]
    wanted = set(inst) if a.all else {c["pair"] for c in configs}
    pairs = sorted(p for p in wanted if p in inst and inst[p].get("shard") == a.shard)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    now_ms = int(time.time() * 1000)

    def one(pair: str) -> dict:
        f = next((d / series_file(pair, "2h") for d in folders if (d / series_file(pair, "2h")).exists()), None)
        if f is None:
            return {"pair": pair, "ok": False, "why": "no Bybit 2h candles in the cache"}
        bybit = json.loads(f.read_text())
        k = max(0, len(bybit["t"]) - 360)   # the last 30 days of 2h candles: turnover in USDT a day
        turnover = sum(float(c) * float(v) for c, v in zip(bybit["c"][k:], bybit["v"][k:], strict=False)) / 30
        if a.window == "recent":
            d = bybit
            ff = f.parent / series_file(pair, "funding")
            fund = json.loads(ff.read_text()) if ff.exists() else {"t": [], "r": []}
            (out / series_file(pair, "recent")).write_text(json.dumps(
                {k: d[k] for k in ("t", "o", "h", "l", "c", "v")} | {"fund": fund, "cutoff": d["t"][-1], "source": "bybit", "pair": pair},
                separators=(",", ":")))
            return {"pair": pair, "ok": True, "bars": len(d["t"]), "first": d["t"][0], "source": "bybit", "turnover": round(turnover)}
        try:
            doc = coin_history(pair, inst[pair]["base"], bybit, now_ms)
        except Exception as e:  # noqa: BLE001 – one coin never stops the shard
            return {"pair": pair, "ok": False, "why": str(e)[:200]}
        if doc.get("ok"):
            (out / series_file(pair, "pre")).write_text(json.dumps(
                {k: doc[k] for k in ("t", "o", "h", "l", "c", "v", "fund", "cutoff", "source")} | {"pair": pair},
                separators=(",", ":")))
        return {k: v for k, v in doc.items() if k not in ("t", "o", "h", "l", "c", "v", "fund")} | {
            "bars": len(doc.get("t") or []), "first": (doc.get("t") or [None])[0], "turnover": round(turnover)}

    with ThreadPoolExecutor(8) as ex:
        docs = list(ex.map(one, pairs))
    (out / f"coverage-{a.shard}.json").write_text(json.dumps(docs, ensure_ascii=False))
    ok = [d for d in docs if d.get("ok")]
    print(f"shard {a.shard}: {len(pairs)} coins, early history for {len(ok)}")
    for d in docs:
        first = d.get("first")
        print(f"  {d['pair']}: " + (f"{d['bars']} bars from {datetime.fromtimestamp(first / 1000, UTC):%Y-%m-%d}"
                                     if d.get("ok") else f"none ({d.get('why') or 'no matching Binance market'})"))


if __name__ == "__main__":
    main()

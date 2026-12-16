"""Every Bybit asset, each with its own best strategy (owner, 29.11.2026).

"Extend trading to all Bybit assets that trade on demo (crypto and stocks). Give each coin only its
best strategy, regardless of how many trades a month – by stability and return alone."

The lab's autopilot (`screener/screen.js`, swing mode: the owner's Strategy Lab engine, 10 rules ×
parameters × exits on 2h–12h, seven checks) used to run on the top 15 coins. Here it runs on every
USDT perpetual Bybit lists, sharded over parallel GitHub runners (`universe-screen.yml`):

  list            every linear USDT perpetual in status Trading (instruments-info through the EU
                  relay). Crypto with at least `MIN_DAYS` since listing goes to the screen; TradFi
                  perpetuals (stocks, ETFs, commodities – `marketRegion`/`underlyingTicker` set) are
                  recorded for the TradFi lane (their history is far too short for the checks).
  candles --shard 2h/4h/6h/12h Bybit candles and the funding history of the shard's coins (~3.3
                  years, incremental cache); the engine charges funding (a squeezed short pays it).
  merge           the target–decoy acceptance (≤ 20 % luck share) once over ALL shards – the same
                  rule as `screen.js` uses within one run – then, per coin, the accepted
                  configurations ranked by stability × return (`desk_score`) → the live server
                  (`universe_screen`) and `research/universe/`.

Stdlib + requests only: the shard jobs need no Docker image.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import tempfile
import time
import zlib
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger("universe")

BYBIT = "https://api.bybit.com"
SHARDS = 12
MIN_DAYS = 900                 # the seven checks need ~2.5 years (search ≥ 1 y + walk-forward year + 90 days)
HISTORY_DAYS = 1200            # ~3.3 years, as the autopilot
TIMEFRAMES = {"2h": 120, "4h": 240, "6h": 360, "12h": 720}
FDR_Q = 0.2                    # largest accepted list whose expected decoy (luck) share is ≤ 20 %
TOP_PER_COIN = 5               # the coin's list of best for the owner's choice
STABLE = {"USDC", "USDE", "FDUSD", "DAI", "TUSD", "USDD", "PYUSD", "USD1", "RLUSD"}
# commodities Bybit lists as TradFi perpetuals; stocks/ETFs carry `marketRegion`
METALS = {"XAU", "XAG", "XPT", "XPD"}
ENERGY = {"CL", "WTI", "BRENT", "USOIL", "UKOIL", "NG", "NATGAS"}
NOT_TRADFI = {"SPX"}           # SPX6900 – a memecoin, not the S&P 500
DAY_MS = 86_400_000


# ---------------------------------------------------------------------------- relay
class Relay:
    """Bybit public market data through the live server's EU relay (Bybit blocks US runners).
    The token is refreshed when it expires."""

    def __init__(self, server: str, run_id: str):
        from aitrader.research.labclient import LabClient
        self.lab = LabClient(server, run_id)
        self.base, self.token = "", ""
        self._renew()

    def _renew(self) -> None:
        r = self.lab.relay()
        if not r:
            raise RuntimeError("Bybit relay unavailable (server or OIDC)")
        self.base, self.token = r

    def get(self, path: str, params: dict) -> dict:
        import requests
        url = self.base + BYBIT + path
        for attempt in range(6):
            try:
                r = requests.get(url, params=params, headers={"X-Lab-Token": self.token}, timeout=30)
            except requests.RequestException as e:
                log.warning("relay %s: %s", path, e)
                time.sleep(2 + 3 * attempt)
                continue
            if r.status_code == 401:
                self._renew()
                continue
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 + 3 * attempt)
                continue
            r.raise_for_status()
            try:
                d = r.json()
            except ValueError:
                log.warning("relay %s: invalid JSON", path)
                time.sleep(2 + 3 * attempt)
                continue
            if not isinstance(d, dict) or "retCode" not in d:
                raise RuntimeError(f"bybit {path}: missing response status")
            if d["retCode"] != 0:
                if d["retCode"] in (10006, 10018):   # rate limit
                    time.sleep(2 + 3 * attempt)
                    continue
                raise RuntimeError(f"bybit {path}: {d.get('retCode')} {d.get('retMsg')}")
            result = d.get("result")
            if not isinstance(result, dict):
                raise RuntimeError(f"bybit {path}: invalid result")
            return result
        raise RuntimeError(f"bybit {path}: no answer")


# ---------------------------------------------------------------------------- instruments
def pair_of(base: str) -> str:
    return f"{base}/USDT:USDT"


def tradfi_kind(it: dict) -> str | None:
    """'stock' (stocks, ETFs – `marketRegion` set), 'metal', 'energy' or None (crypto)."""
    base = str(it.get("baseCoin") or "").upper()
    if base in NOT_TRADFI:
        return None
    if str(it.get("marketRegion") or "").strip() or str(it.get("underlyingTicker") or "").strip():
        return "metal" if base in METALS else ("energy" if base in ENERGY else "stock")
    if base in METALS:
        return "metal"
    if base in ENERGY:
        return "energy"
    return None


def shard_of(symbol: str, shards: int = SHARDS) -> int:
    return zlib.crc32(symbol.encode()) % shards


def classify(items: list[dict], now_ms: int, shards: int = SHARDS) -> dict:
    """Bybit instruments-info rows → the screen's coins (with shards) and the TradFi instruments."""
    crypto, tradfi, skipped = [], [], {"stable": 0, "young": 0, "other": 0}
    for it in items:
        if it.get("contractType") != "LinearPerpetual" or it.get("quoteCoin") != "USDT" \
                or it.get("settleCoin") != "USDT" or it.get("status") != "Trading" or it.get("isPreListing"):
            skipped["other"] += 1
            continue
        base, sym = str(it.get("baseCoin") or ""), str(it.get("symbol") or "")
        if not base or not sym:
            skipped["other"] += 1
            continue
        if base.upper() in STABLE or any(x in base.upper() for x in ("BULL", "BEAR")):
            skipped["stable"] += 1
            continue
        try:
            launch = int(it.get("launchTime") or 0)
        except ValueError:
            launch = 0
        age = (now_ms - launch) / DAY_MS if launch else 0.0
        row = {"pair": pair_of(base), "symbol": sym, "base": base, "launch": launch, "age_days": round(age, 1)}
        kind = tradfi_kind(it)
        if kind:
            tradfi.append(row | {"kind": kind, "region": str(it.get("marketRegion") or ""),
                                 "underlying": str(it.get("underlyingTicker") or ""),
                                 "name": str(it.get("fullName") or it.get("displayName") or base)})
            continue
        if age < MIN_DAYS:
            skipped["young"] += 1
            continue
        crypto.append(row | {"shard": shard_of(sym, shards)})
    crypto.sort(key=lambda r: r["symbol"])
    tradfi.sort(key=lambda r: r["symbol"])
    return {"crypto": crypto, "tradfi": tradfi, "skipped": skipped, "shards": shards}


def list_instruments(relay: Relay) -> list[dict]:
    out, cursor = [], ""
    for _ in range(20):
        params = {"category": "linear", "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        res = relay.get("/v5/market/instruments-info", params)
        out += res.get("list") or []
        cursor = res.get("nextPageCursor") or ""
        if not cursor:
            break
    return out


# ---------------------------------------------------------------------------- candles
def series_file(pair: str, tf: str) -> str:
    base = pair
    for ch in ["/", " ", ".", "@", "$", "+", ":"]:
        base = base.replace(ch, "_")
    return f"{base}__{tf}.json"


def merge_rows(old: dict | None, rows: list[list], since_ms: int) -> dict:
    """Append Bybit kline rows ([start, o, h, l, c, v, ...] strings) to a series, sorted, unique,
    trimmed to `since_ms`."""
    by = {}
    if old and old.get("t"):
        for i, t in enumerate(old["t"]):
            by[int(t)] = (old["o"][i], old["h"][i], old["l"][i], old["c"][i], old["v"][i])
    for r in rows:
        try:
            by[int(r[0])] = (float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]))
        except (TypeError, ValueError, IndexError):
            continue
    ts = sorted(t for t in by if t >= since_ms)
    return {"t": ts, "o": [by[t][0] for t in ts], "h": [by[t][1] for t in ts], "l": [by[t][2] for t in ts],
            "c": [by[t][3] for t in ts], "v": [by[t][4] for t in ts]}


def _write_series(path: Path, data: dict) -> None:
    """Publish a complete cache atomically; interrupted writes retain the previous file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, separators=(",", ":"), allow_nan=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def download(relay: Relay, coin: dict, tf: str, folder: Path, now_ms: int) -> int:
    """Incremental: only candles after the cached series' last one; the forming candle is never kept."""
    iv = TIMEFRAMES[tf] * 60_000
    f = folder / series_file(coin["pair"], tf)
    old = json.loads(f.read_text()) if f.exists() else None
    since = now_ms - HISTORY_DAYS * DAY_MS
    start = max(since, coin.get("launch") or 0)
    if old and old.get("t"):
        start = max(start, int(old["t"][-1]) + iv)
    last_closed = (now_ms // iv) * iv - iv          # start of the last closed candle
    rows: list[list] = []
    s = (start // iv) * iv
    while s <= last_closed:
        e = min(s + 999 * iv, last_closed)
        res = relay.get("/v5/market/kline", {"category": "linear", "symbol": coin["symbol"],
                                              "interval": str(TIMEFRAMES[tf]), "start": s, "end": e, "limit": 1000})
        rows += res.get("list") or []
        s = e + iv
    if not rows and old:
        return len(old["t"])
    d = merge_rows(old, [r for r in rows if int(r[0]) <= last_closed], since)
    _write_series(f, d)
    return len(d["t"])


def merge_funding(old: dict | None, rows: list[dict], since_ms: int) -> dict:
    by = dict(zip((old or {}).get("t") or [], (old or {}).get("r") or [], strict=False))
    for x in rows:
        try:
            by[int(x["fundingRateTimestamp"])] = float(x["fundingRate"])
        except (KeyError, TypeError, ValueError):
            continue
    ts = sorted(t for t in by if t >= since_ms)
    return {"t": ts, "r": [by[t] for t in ts]}


def download_funding(relay: Relay, coin: dict, folder: Path, now_ms: int) -> int:
    """The coin's funding history (`PAIR__funding.json`), so the engine charges what a position
    really pays (Bybit pages backwards from `endTime`, 200 records a page)."""
    f = folder / series_file(coin["pair"], "funding")
    old = json.loads(f.read_text()) if f.exists() else None
    since = now_ms - HISTORY_DAYS * DAY_MS
    stop = max(since, coin.get("launch") or 0, int(old["t"][-1]) + 1 if old and old.get("t") else 0)
    rows, end = [], now_ms
    for _ in range(60):
        res = relay.get("/v5/market/funding/history", {"category": "linear", "symbol": coin["symbol"],
                                                        "endTime": end, "limit": 200})
        page = res.get("list") or []
        if not page:
            break
        rows += page
        first = min(int(x["fundingRateTimestamp"]) for x in page)
        if first <= stop or len(page) < 200:
            break
        end = first - 1
    d = merge_funding(old, rows, since)
    _write_series(f, d)
    return len(d["t"])


# ---------------------------------------------------------------------------- merge
def accept(survivors: list[dict], decoy_scores: list[float], decoys: int, q: float = FDR_Q) -> list[dict]:
    """Target–decoy control over all shards (as `screen.js` within one run): the largest list of
    the best-scoring real configurations whose expected share of decoy-level luck is ≤ q."""
    nd = max(1, int(decoys))
    real = sorted(survivors, key=lambda x: -float(x.get("score") or 0))
    dec = sorted((float(v) for v in decoy_scores), reverse=True)
    accepted = 0
    j = 0  # decoys with score ≥ the current real score (dec is sorted, scores fall)
    for k, x in enumerate(real, 1):
        sc = float(x.get("score") or 0)
        while j < len(dec) and dec[j] >= sc:
            j += 1
        if (j / nd) / k <= q:
            accepted = k
    out = real[:accepted]
    for i, x in enumerate(out, 1):
        sc = float(x.get("score") or 0)
        x["luck_share"] = round(sum(1 for v in dec if v >= sc) / nd / i, 3)
    return out


def desk_score(sv: dict) -> dict:
    """Stability × return on the ~3 years the configuration was found on: the yearly return
    (compounded, engine at 100 % of capital, 1x) divided by the maximum drawdown, times the
    straightness of the equity curve (R²). Trade frequency plays no part (owner, 29.11)."""
    a = sv.get("A") or {}
    years = max(float(a.get("years") or 0) or 1.0, 0.5)
    net = float(a.get("net") or 0.0)
    dd = max(float(a.get("dd") or 0.0), 1.0)
    cagr = ((1 + net / 100) ** (1 / years) - 1) * 100 if net > -100 else -100.0
    r2 = max(float(sv.get("r2") or 0.0), 0.0)
    return {"cagr": round(cagr, 2), "calmar": round(cagr / dd, 3), "desk_score": round(cagr / dd * r2, 3)}


def uni_id(sv: dict) -> str:
    key = json.dumps([sv.get("strategy"), sv.get("pair"), sv.get("timeframe"), sv.get("params"), sv.get("exits"), "u1"],
                     sort_keys=True)
    return "uni-" + hashlib.sha1(key.encode()).hexdigest()[:10]


KEEP = ("strategy", "family", "name", "pair", "timeframe", "params", "exits", "A", "B", "r2", "robust", "wf",
        "mc", "p", "score", "holdout_from", "wf_from")


def merge(raw_docs: list[dict], listing: dict | None = None, run_id: str = "", q: float = FDR_Q) -> dict:
    survivors, decoy_scores, decoys, evaluated, seconds, tested = [], [], 0, 0, 0, 0
    series = 0
    for d in raw_docs:
        survivors += d.get("survivors") or []
        decoy_scores += d.get("decoy_scores") or []
        decoys = max(decoys, int(d.get("decoys") or 0))
        evaluated += int(d.get("evaluated") or 0)
        seconds = max(seconds, int(d.get("seconds") or 0))
        tested += int(d.get("swing_tested") or 0)
        series += int(d.get("series") or 0)
    acc = accept([dict(x) for x in survivors], decoy_scores, decoys, q)
    accepted = {uni_id(x) for x in acc}
    # Frozen candidates face the same target/decoy gate plus a separate fixed-null
    # Holm correction and signal parity. Never displace existing screen approvals.
    ext_results = [r for d in raw_docs for r in d.get("external_results", [])]
    ext_survivors = [r for d in raw_docs for r in d.get("external_survivors", [])]
    ext_decoys = [v for d in raw_docs for v in d.get("external_decoy_scores", [])]
    ext_by_id = {r["id"]: r for r in ext_results}
    registry_path = Path("research/market-audit-next/candidates.json")
    ext_registry = json.loads(registry_path.read_text())["candidates"] if registry_path.exists() and ext_results else []
    planned = len(ext_registry)
    for cfg in ext_registry:
        if cfg["id"] not in ext_by_id:
            r = {"id": cfg["id"], "pair": cfg["pair"], "config": cfg, "status": "no_eligible_data"}
            ext_results.append(r)
            ext_by_id[cfg["id"]] = r
    ordered_ext = sorted(ext_results, key=lambda r: float((r.get("nulls") or {}).get("p", 1)))
    adj = 0.0
    for i, r in enumerate(ordered_ext):
        adj = max(adj, min(1.0, (max(planned, len(ext_results))-i)*float((r.get("nulls") or {}).get("p", 1))))
        r["holm_fixed_null_p"] = adj
    complete = len(raw_docs) == SHARDS and all("external_results" in d for d in raw_docs) and planned > 0
    # Include all parity-valid native candidates and their matched decoys, without
    # retrospectively discarding losing decoys; keep ordinary approvals unchanged.
    ext_accept = {uni_id(x) for x in accept([dict(x) for x in survivors+ext_survivors],
                                           decoy_scores+ext_decoys, decoys, q)} if complete and decoys == 3 else set()

    # Owner, 29.11: "on every asset the best of all strategies selected for that asset, if it is
    # profitable". Every configuration that passed the seven checks (profitable on ~3 years, steady,
    # robust, walk-forward year and last 3 months not losing) is a candidate for its coin; the
    # decoy comparison is reported per configuration (`luck`: the share of decoy copies that score
    # at least as high, `beats_luck`: inside the ≤ q list) – information, not a filter.
    nd = max(1, int(decoys))
    dec = sorted((float(v) for v in decoy_scores), reverse=True)
    coins: dict[str, list[dict]] = {}
    for x in survivors:
        sc = float(x.get("score") or 0)
        row = {k: x.get(k) for k in KEEP} | desk_score(x) | {
            "id": uni_id(x), "beats_luck": uni_id(x) in accepted,
            "luck": round(sum(1 for v in dec if v >= sc) / nd, 2)}
        if row["desk_score"] > 0 and float((x.get("A") or {}).get("net") or 0) > 0:
            coins.setdefault(x["pair"], []).append(row)
    for pair, xs in coins.items():
        xs.sort(key=lambda r: (-r["desk_score"], -float(r.get("score") or 0)))
        coins[pair] = xs[:TOP_PER_COIN]
    # New candidates are added only after ALL gates. Retain every original top-five
    # entry, including the incumbent green, even if a new candidate ranks higher.
    for x in ext_survivors:
        r = ext_by_id[x["candidate_id"]]
        uid = uni_id(x)
        green = (complete and uid in ext_accept and r.get("parity") is True
                 and r.get("holm_fixed_null_p", 1) <= 0.05
                 and all(r.get("checks", {}).values()))
        r["green"] = bool(green)
        r["status"] = "green" if green else "failed_luck_or_incomplete"
        if not green:
            continue
        sc = float(x["score"])
        row = {k: x.get(k) for k in KEEP} | desk_score(x) | {
            "id": uid, "beats_luck": True, "candidate_id": x["candidate_id"],
            "luck": round(sum(1 for v in decoy_scores+ext_decoys if v >= sc)/max(decoys,1),2)}
        if row["desk_score"] <= 0:
            r["green"], r["status"] = False, "failed_rank"
            continue
        coins.setdefault(x["pair"], []).append(row)
        coins[x["pair"]].sort(key=lambda z: (-z["desk_score"], -float(z.get("score") or 0)))
    best = sorted(((p, xs[0]) for p, xs in coins.items()), key=lambda kv: -kv[1]["desk_score"])
    listing = listing or {}
    tested_coins = sorted({x.get("pair") for x in survivors})
    return {
        "created": datetime.now(UTC).isoformat().replace("+00:00", "Z"), "run_id": run_id,
        "rules": {"checks": "screen.js swing: 2h–12h, ~3.3 years: 0.5–12 trades/month and ≥ 20 trades, PF ≥ 1.4, every third "
                            "profitable, R² ≥ 0.75, DD ≤ 25 %; neighbours ≥ 70 % profitable; walk-forward year profitable; "
                            "last 3 months not losing; Monte Carlo DD95 ≤ 35 %, P(loss) ≤ 10 %",
                  "luck": f"target–decoy control over all shards, luck share ≤ {q}",
                  "best": "per coin: every profitable configuration that passed the seven checks, ranked by yearly "
                          "return ÷ max drawdown × equity R² (desk_score); trade frequency not used; luck = information"},
        "stats": {"instruments": len(listing.get("crypto") or []) + len(listing.get("tradfi") or []),
                  "crypto_screened": len(listing.get("crypto") or []), "tradfi": len(listing.get("tradfi") or []),
                  "skipped": listing.get("skipped"), "series": series, "evaluated": evaluated, "seconds": seconds,
                  "reached_checks": tested, "passed_seven": len(survivors), "coins_with_passes": len(tested_coins),
                  "decoy_survivors_per_copy": round(len(decoy_scores) / max(decoys, 1), 1), "decoys": decoys,
                  "accepted": len(acc), "coins": len(coins), "coins_beating_luck": len({x["pair"] for x in acc})},
        "coins": coins,
        "external_exam": {"planned": planned, "complete": complete, "results": ext_results},
        "order": [p for p, _ in best],
        "tradfi": listing.get("tradfi") or [],
    }


# ---------------------------------------------------------------------------- backtest history
# Owner, 29.11.2026: "proper charts and trade histories of every strategy on the backtest". Every
# universe configuration (the screen's list of best per coin, and every one a desk trades, even if a
# later screen dropped it) is re-run by `screener/history.js` on the shard's candle cache: the
# owner's engine exactly as the screen judged it → every trade and the equity curve → the server
# (`engine_history`, web/chart.store_engine_history). Read-only: no desk, screen or trade changes.
CFG_KEYS = ("id", "pair", "timeframe", "strategy", "name", "params", "exits", "holdout_from", "screen_at")


def demo_1h_pairs(path: Path = Path("config/demo-approvals.json")) -> set[str]:
    """The pairs of the demo's approved 1h strategies (their backtest charts need 1h candles)."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return set()
    return {p for p, sid in (doc.get("approved") or {}).items()
            for c in (doc.get("coins") or {}).get(p) or [] if c.get("id") == sid and c.get("timeframe") == "1h"}


def history_plan(best: dict | None, book: list[dict] | None) -> dict:
    """The configurations to backtest, in the shape of best.json (`coins`: pair → configurations):
    the committed screen result plus the server's `engine_book` (what the desks trade now)."""
    coins: dict[str, dict[str, dict]] = {}
    for pair, xs in ((best or {}).get("coins") or {}).items():
        for x in xs or []:
            if x.get("id") and x.get("strategy"):
                coins.setdefault(pair, {})[x["id"]] = {k: x.get(k) for k in CFG_KEYS if x.get(k) is not None}
    for x in book or []:
        if isinstance(x, dict) and x.get("id") and x.get("pair") and x.get("strategy") and x.get("timeframe"):
            coins.setdefault(x["pair"], {}).setdefault(x["id"], {k: x.get(k) for k in CFG_KEYS if x.get(k) is not None})
    return {"created": (best or {}).get("created"), "run_id": (best or {}).get("run_id"),
            "coins": {p: list(v.values()) for p, v in sorted(coins.items())}}


def history_merge(docs: list[dict]) -> dict:
    """Shard results of `history.js` → one document for the server (a failed result never replaces
    a good one of the same configuration)."""
    res: dict[str, dict] = {}
    for d in docs:
        for r in d.get("results") or []:
            if isinstance(r, dict) and r.get("id") and (r.get("ok") or r["id"] not in res):
                res[r["id"]] = r
    ok = [r for r in res.values() if r.get("ok")]
    return {"created": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "best_created": next((d.get("best_created") for d in docs if d.get("best_created")), None),
            "stats": {"configs": len(res), "ok": len(ok), "failed": len(res) - len(ok),
                      "trades": sum(len(r.get("trades") or []) for r in ok)},
            "results": sorted(res.values(), key=lambda r: (r.get("pair") or "", r["id"]))}


# ---------------------------------------------------------------------------- commands
def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "candles", "candles-1h", "merge", "history-plan", "history-merge"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--server", default=os.environ.get("LAB_SERVER", ""))
    ap.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    ap.add_argument("--shards", type=int, default=SHARDS)
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--raw", type=Path, help="merge: folder with raw-*.json shard results")
    ap.add_argument("--import", dest="do_import", action="store_true", help="merge: send the result to the server")
    ap.add_argument("--best", type=Path, help="history-plan: research/universe/best.json")
    ap.add_argument("--configs", type=Path, help="candles-1h: the history plan (work/eh/configs.json)")
    ap.add_argument("--list", type=Path, default=Path("research/universe/instruments.json"), help="candles-1h: the instruments")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    now_ms = int(time.time() * 1000)
    if a.cmd == "list":
        relay = Relay(a.server, a.run_id)
        doc = classify(list_instruments(relay), now_ms, a.shards)
        doc["created"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        (a.out / "list.json").write_text(json.dumps(doc, indent=1))
        log.info("instruments: %d crypto for the screen (%s skipped), %d TradFi", len(doc["crypto"]), doc["skipped"],
                 len(doc["tradfi"]))
        return
    if a.cmd == "candles":
        doc = json.loads((a.out / "list.json").read_text())
        coins = [c for c in doc["crypto"] if c["shard"] == a.shard]
        relay = Relay(a.server, a.run_id)
        folder, n, failed = a.out / "candles", 0, []
        candidate_path = Path("research/market-audit-next/candidates.json")
        extra_1h = {x["pair"] for x in json.loads(candidate_path.read_text())["candidates"]
                    if x["timeframe"] == "1h"} if candidate_path.exists() else set()
        extra_1h |= demo_1h_pairs()   # the demo's 1h strategies need 1h candles for their charts (desk-history.yml)
        for c in coins:
            for tf in (*TIMEFRAMES, *(("1h",) if c["pair"] in extra_1h else ())):
                if tf == "1h":
                    TIMEFRAMES["1h"] = 60
                try:
                    if download(relay, c, tf, folder, now_ms) > 0:
                        n += 1
                except Exception as e:  # noqa: BLE001 – one coin never stops the shard
                    failed.append(f"{c['symbol']} {tf}")
                    log.warning("candles %s %s: %s", c["symbol"], tf, e)
                finally:
                    if tf == "1h":
                        TIMEFRAMES.pop("1h", None)
            try:
                download_funding(relay, c, folder, now_ms)
            except Exception as e:  # noqa: BLE001 – without funding the engine leaves the cost out
                log.warning("funding %s: %s", c["symbol"], e)
        keep = {series_file(c["pair"], tf) for c in coins for tf in (*TIMEFRAMES, "funding")}
        keep.update(series_file(c["pair"], "1h") for c in coins if c["pair"] in extra_1h)
        for f in folder.glob("*.json"):  # a coin that left this shard (delisted) is not screened
            if f.name not in keep:
                f.unlink()
        log.info("shard %d: %d coins, %d series, %d failed", a.shard, len(coins), n, len(failed))
        return
    if a.cmd == "candles-1h":
        # desk-history.yml: a 1h configuration whose 1h candles the screen's cache does not hold yet (a strategy that
        # just joined the demo) gets them here, so its chart is computed in this run (the cache itself stays read-only)
        plan = json.loads(a.configs.read_text()) if a.configs and a.configs.exists() else {}
        want = {p for p, xs in (plan.get("coins") or {}).items() for x in xs or [] if x.get("timeframe") == "1h"}
        doc = json.loads(a.list.read_text())
        coins = [c for c in doc.get("crypto") or [] if c.get("shard") == a.shard and c["pair"] in want
                 and not (a.out / "candles" / series_file(c["pair"], "1h")).exists()]
        if not coins:
            log.info("shard %d: every 1h configuration has its candles", a.shard)
            return
        relay = Relay(a.server, a.run_id)
        TIMEFRAMES["1h"] = 60
        try:
            for c in coins:
                try:
                    download(relay, c, "1h", a.out / "candles", now_ms)
                except Exception as e:  # noqa: BLE001 – one coin never stops the shard
                    log.warning("candles %s 1h: %s", c["symbol"], e)
        finally:
            TIMEFRAMES.pop("1h", None)
        log.info("shard %d: 1h candles for %s", a.shard, ", ".join(c["symbol"] for c in coins))
        return
    if a.cmd == "history-plan":
        best = json.loads(a.best.read_text()) if a.best and a.best.exists() else {}
        book = []
        if a.server:
            try:
                from aitrader.research.labclient import LabClient
                book = (LabClient(a.server, a.run_id).state() or {}).get("engine_book") or []
            except Exception as e:  # noqa: BLE001 – the committed screen result still gets its history
                log.warning("server engine book unavailable: %s", e)
        doc = history_plan(best, book)
        (a.out / "configs.json").write_text(json.dumps(doc))
        log.info("backtest history plan: %d configurations on %d coins (%d from the server's desks)",
                 sum(len(v) for v in doc["coins"].values()), len(doc["coins"]), len(book))
        return
    if a.cmd == "history-merge":
        docs = [json.loads(f.read_text()) for f in sorted((a.raw or a.out).rglob("hist-*.json"))]
        doc = history_merge(docs)
        (a.out / "engine-history.json").write_text(json.dumps(doc))
        log.info("backtest history: %s", doc["stats"])
        if a.do_import and a.server and doc["stats"]["ok"]:
            from aitrader.research.labclient import LabClient
            res = LabClient(a.server, a.run_id).import_batch({"engine_history": doc})
            log.info("server import: %s", res)
            if not res:
                raise SystemExit("server import failed")
        return
    raws = [json.loads(f.read_text()) for f in sorted((a.raw or a.out).rglob("raw-*.json"))]
    listing = json.loads((a.out / "list.json").read_text()) if (a.out / "list.json").exists() else {}
    doc = merge(raws, listing, a.run_id)
    (a.out / "best.json").write_text(json.dumps(doc, indent=1))
    st = doc["stats"]
    log.info("universe: %d shards, %d passed all seven checks, decoys %.1f per copy → %d accepted on %d coins",
             len(raws), st["passed_seven"], st["decoy_survivors_per_copy"], st["accepted"], st["coins"])
    if a.do_import and a.server:
        from aitrader.research.labclient import LabClient
        res = LabClient(a.server, a.run_id).import_batch({"universe_screen": doc})
        log.info("server import: %s", res)


if __name__ == "__main__":
    main()

"""Fast incremental Bybit history for the pattern lab (owner, 13.12.2026: «основная проблема этого движка в загрузке
истории активов»).

The desktop engine pages every series backwards one request at a time with a pause after each page, from scratch for
every snapshot, and re-downloads BTC and open interest for every coin and timeframe. Here:
- every series is stored once per asset (`<root>/<SYMBOL>/*.npz`, compressed) and later runs fetch only the candles
  after the last stored one;
- a full download splits the time range into exact 1000-candle / 200-point windows fetched in parallel;
- BTC candles are one shared series per timeframe, open interest one per OI interval (60 and 120 share «1h»), funding
  one per asset;
- `snapshot()` builds exactly the arrays the engine's own downloader would (candles, funding per bar, aux OI / BTC /
  funding, the same digest), frozen at a cutoff, so `engine.Research` never touches the network.
Requests go through the live server's EU relay in the lab (Bybit blocks US runners); `get` is any callable
(path, params) -> Bybit `result`.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import math
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "engine"))

HOUR, DAY = 3_600_000, 86_400_000
MIN_BARS = 1500
OI_INTERVAL = {"5": "5min", "15": "15min", "30": "30min", "60": "1h", "120": "1h", "240": "4h", "360": "1h",
               "720": "4h", "D": "1d"}
OI_MS = {"5min": 300_000, "15min": 900_000, "30min": 1_800_000, "1h": HOUR, "4h": 4 * HOUR, "1d": DAY}


def step_ms(interval):
    return (1440 if interval == "D" else int(interval)) * 60_000


def relay_get(server, run_id, workers=6):
    """Thread-safe GET through the lab relay with token renewal and bounded retries."""
    import requests
    sys.path.insert(0, str(HERE.parent / "src"))
    from aitrader.research.labclient import LabClient
    lab, lock, local, box = LabClient(server, run_id), threading.Lock(), threading.local(), {}

    def renew():
        with lock:
            r = lab.relay()
            if not r:
                raise RuntimeError("Bybit relay unavailable (server or OIDC)")
            box["base"], box["token"] = r[0] + "https://api.bybit.com", r[1]
    renew()

    def get(path, params):
        if not hasattr(local, "s"):
            local.s = requests.Session()
        for attempt in range(7):
            try:
                res = local.s.get(box["base"] + path, params=params, headers={"X-Lab-Token": box["token"]}, timeout=30)
            except requests.RequestException:
                time.sleep(1 + 2 * attempt)
                continue
            if res.status_code == 401:
                renew()
                continue
            if res.status_code in (403, 429, 500, 502, 503, 504):
                time.sleep(1 + 2 * attempt)
                continue
            res.raise_for_status()
            d = res.json()
            code = d.get("retCode")
            if code in (10006, 10016, 10018, 10000):
                time.sleep(1 + 2 * attempt)
                continue
            if code not in (0, None):
                raise RuntimeError(f"Bybit {path}: {code} {d.get('retMsg')}")
            return d.get("result") or {}
        raise RuntimeError(f"Bybit {path}: no answer after retries")
    get.workers = workers
    return get


class Store:
    def __init__(self, root, get, log=print):
        self.root, self.get, self.log = Path(root), get, log
        self.workers = getattr(get, "workers", 6)
        self.root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ files
    def _file(self, symbol, name):
        d = self.root / symbol
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{name}.npz"

    def _load(self, symbol, name, keys):
        f = self._file(symbol, name)
        if not f.exists():
            return None
        with np.load(f, allow_pickle=False) as z:
            return tuple(z[k] for k in keys)

    def _save(self, symbol, name, **arrays):
        f = self._file(symbol, name)
        tmp = f.with_name(f.stem + ".tmp.npz")
        np.savez_compressed(tmp, **arrays)
        os.replace(tmp, f)

    def launch(self, symbol):
        meta = self.root / symbol / "meta.json"
        if meta.exists():
            return json.loads(meta.read_text())["launch"]
        rows = self.get("/v5/market/instruments-info", {"category": "linear", "symbol": symbol}).get("list", [])
        inst = next((i for i in rows if i.get("symbol") == symbol and i.get("contractType") == "LinearPerpetual"
                     and i.get("settleCoin") == "USDT"), None)
        if inst is None or not int(inst.get("launchTime") or 0):
            raise ValueError(f"{symbol}: not a Bybit USDT perpetual (or no listing date)")
        meta.parent.mkdir(parents=True, exist_ok=True)
        meta.write_text(json.dumps({"symbol": symbol, "launch": int(inst["launchTime"])}))
        return int(inst["launchTime"])

    def _parallel(self, fn, windows):
        out = []
        with cf.ThreadPoolExecutor(self.workers) as ex:
            for part in ex.map(fn, windows):
                out.extend(part)
        return out

    # ------------------------------------------------------------------ candles
    def klines(self, symbol, interval, upto):
        """Closed candles with open time <= upto, stored and extended incrementally."""
        step = step_ms(interval)
        old = self._load(symbol, f"kline_{interval}", ("t", "a"))
        launch = self.launch(symbol)
        lo = int(old[0][-1]) + step if old is not None and len(old[0]) else launch // step * step
        hi = upto // step * step
        rows = []
        if hi >= lo:
            def page(left):
                right = min(hi, left + 999 * step)
                got = self.get("/v5/market/kline", {"category": "linear", "symbol": symbol, "interval": interval,
                                                    "start": left, "end": right, "limit": 1000}).get("list", [])
                return [r for r in got if left <= int(r[0]) <= right]
            rows = self._parallel(page, range(lo, hi + 1, 1000 * step))
        t, a = self._merge_prices(old, rows, step)
        gaps = [(int(t[j] + step), int(t[j + 1] - step)) for j in np.flatnonzero(np.diff(t) > step)] if len(t) else []
        if gaps and rows:  # one refetch of every hole in this update
            more = []
            for g0, g1 in gaps:
                for left in range(g0, g1 + 1, 1000 * step):
                    right = min(g1, left + 999 * step)
                    more += [r for r in self.get("/v5/market/kline", {"category": "linear", "symbol": symbol,
                             "interval": interval, "start": left, "end": right, "limit": 1000}).get("list", [])
                             if left <= int(r[0]) <= right]
            if more:
                t, a = self._merge_prices((t, a), more, step)
        if rows or old is None:
            self._save(symbol, f"kline_{interval}", t=t, a=a)
        return t, a

    @staticmethod
    def _merge_prices(old, rows, step):
        new = {}
        for r in rows:
            ts = int(r[0])
            v = tuple(map(float, r[1:6]))
            o, h, l, c, vol = v
            if ts % step or not all(map(math.isfinite, v)) or min(o, h, l, c) <= 0 or h < max(o, c) or l > min(o, c) or vol < 0:
                raise ValueError(f"invalid Bybit candle at {ts}")
            if ts in new and new[ts] != v:
                raise ValueError(f"Bybit returned two different candles at {ts}")
            new[ts] = v
        t0 = old[0] if old is not None else np.zeros(0, np.int64)
        a0 = old[1] if old is not None else np.zeros((0, 5))
        if not new:
            return t0, a0
        tn = np.array(sorted(new), np.int64)
        an = np.array([new[k] for k in tn], np.float64)
        keep = ~np.isin(t0, tn)
        t = np.concatenate([t0[keep], tn])
        a = np.concatenate([a0[keep], an])
        o = np.argsort(t, kind="stable")
        return np.ascontiguousarray(t[o]), np.ascontiguousarray(a[o])

    # ------------------------------------------------------------------ funding / open interest
    def funding(self, symbol, upto):
        old = self._load(symbol, "funding", ("t", "r"))
        launch = self.launch(symbol)
        stop_at = int(old[0][-1]) if old is not None and len(old[0]) else launch - 1
        rows, cursor = {}, upto
        while cursor > stop_at:
            page = self.get("/v5/market/funding/history", {"category": "linear", "symbol": symbol,
                                                           "endTime": cursor, "limit": 200}).get("list", [])
            if not page:
                break
            ts = [int(x["fundingRateTimestamp"]) for x in page]
            for x, t in zip(page, ts):
                if stop_at < t <= upto:
                    rows[t] = float(x["fundingRate"])
            nxt = min(ts) - 1
            if nxt >= cursor:
                raise RuntimeError(f"{symbol}: funding pagination stalled")
            cursor = nxt
        t0, r0 = old if old is not None else (np.zeros(0, np.int64), np.zeros(0))
        if rows:
            t = np.concatenate([t0, np.array(sorted(rows), np.int64)])
            r = np.concatenate([r0, np.array([rows[k] for k in sorted(rows)], float)])
            self._save(symbol, "funding", t=t, r=r)
            return t, r
        return t0, r0

    def open_interest(self, symbol, oi_iv, upto):
        name, step = f"oi_{oi_iv}", OI_MS[oi_iv]
        old = self._load(symbol, name, ("t", "x"))
        launch = self.launch(symbol)
        lo = int(old[0][-1]) + step if old is not None and len(old[0]) else launch // step * step
        rows = []
        if upto >= lo:
            def page(left):
                right = min(upto, left + 199 * step)
                got = self.get("/v5/market/open-interest", {"category": "linear", "symbol": symbol, "intervalTime": oi_iv,
                                                            "startTime": left, "endTime": right, "limit": 200}).get("list", [])
                return [(int(x["timestamp"]), float(x["openInterest"])) for x in got if left <= int(x["timestamp"]) <= right]
            rows = self._parallel(page, range(lo, upto + 1, 200 * step))
        t0, x0 = old if old is not None else (np.zeros(0, np.int64), np.zeros(0))
        if rows:
            d = dict(rows)
            tn = np.array(sorted(d), np.int64)
            keep = ~np.isin(t0, tn)
            t = np.concatenate([t0[keep], tn])
            x = np.concatenate([x0[keep], np.array([d[k] for k in tn], float)])
            o = np.argsort(t, kind="stable")
            t, x = t[o], x[o]
            self._save(symbol, name, t=t, x=x)
            return t, x
        return t0, x0

    # ------------------------------------------------------------------ update / snapshot
    def update(self, symbol, intervals, now):
        """Bring every series of one asset up to `now`: candles to the last closed one, funding and OI to now."""
        t0 = time.monotonic()
        jobs = [("kline", iv) for iv in intervals] + [("funding", None)]
        jobs += [("oi", oi) for oi in sorted({OI_INTERVAL[iv] for iv in intervals})]
        done = {}
        for kind, arg in jobs:
            try:
                if kind == "kline":
                    st = step_ms(arg)
                    t, _ = self.klines(symbol, arg, now // st * st - st)
                    done[f"kline_{arg}"] = len(t)
                elif kind == "funding":
                    done["funding"] = len(self.funding(symbol, now)[0])
                else:
                    done[f"oi_{arg}"] = len(self.open_interest(symbol, arg, now // OI_MS[arg] * OI_MS[arg])[0])
            except Exception as exc:  # noqa: BLE001 – one series' failure must not stop the others
                done[f"{kind}_{arg}"] = f"error: {exc}"[:300]
        self.log(f"{symbol}: {done} in {time.monotonic() - t0:.0f}s")
        return done

    def snapshot(self, symbol, interval, cutoff):
        """Engine arrays frozen at `cutoff` (last candle opens at cutoff + 1 - step), as market_data.download builds them."""
        from auxiliary import aligned
        import pandas as pd
        step = step_ms(interval)
        loaded = self._load(symbol, f"kline_{interval}", ("t", "a"))
        if loaded is None:
            raise ValueError(f"{symbol} {interval}: no stored candles")
        t, a = loaded
        last = cutoff + 1 - step
        m = t <= last
        t, a = t[m], a[m]
        if not len(t) or t[-1] != last:
            raise ValueError(f"{symbol} {interval}: candles end before the snapshot cutoff")
        launch = self.launch(symbol)
        candle_start, count = int(t[0]), len(t)
        holes = np.flatnonzero(np.diff(t) != step)
        trimmed_gap = None
        if len(holes):  # an unrecoverable hole: test the continuous history after the last one
            j = int(holes[-1]) + 1
            trimmed_gap = [int(t[j - 1]), int(t[j])]
            t, a = t[j:], a[j:]
        fl = self._load(symbol, "funding", ("t", "r"))
        if fl is None or not len(fl[0]):
            raise ValueError(f"{symbol}: no funding history")
        ft, rates = fl
        sel = (ft >= t[0]) & (ft <= cutoff)
        ft, rates = ft[sel], rates[sel]
        if not len(ft) or cutoff - ft[-1] > 24 * HOUR:
            raise ValueError(f"{symbol}: funding history ends early")
        start = int(np.searchsorted(t, ft[0], side="right") - 1) if ft[0] - t[0] > 24 * HOUR else 0
        big = np.flatnonzero(np.diff(ft) > 24 * HOUR)
        if len(big):  # funding hole > 24 h: keep the part after it
            start = max(start, int(np.searchsorted(t, ft[big[-1] + 1], side="right") - 1))
            ft, rates = ft[big[-1] + 1:], rates[big[-1] + 1:]
        if start:
            t, a = t[start:], a[start:]
        if len(t) < MIN_BARS:
            raise ValueError(f"{symbol} {interval}: {len(t)} continuous candles, the engine needs {MIN_BARS}")
        funding = np.zeros(len(t))
        inds = np.searchsorted(t, ft, side="right") - 1
        ok = (inds >= 0) & (inds < len(t))
        np.add.at(funding, inds[ok], rates[ok])
        aux = {}
        oi = self._load(symbol, f"oi_{OI_INTERVAL[interval]}", ("t", "x"))
        if oi is not None and len(oi[0]):
            keep = (oi[0] <= cutoff) & (oi[0] + step >= launch)
            aux["oi"] = aligned(pd.DataFrame({"t": oi[0][keep], "x": oi[1][keep]}), t, step, "oi")
        if symbol != "BTCUSDT":
            btc = self._load("BTCUSDT", f"kline_{interval}", ("t", "a"))
            if btc is not None and len(btc[0]):
                keep = btc[0] <= cutoff
                aux["btc"] = aligned(pd.DataFrame({"t": btc[0][keep], "x": btc[1][keep, 3]}), t, step, "btc")
        idx = np.searchsorted(ft, t, side="left") - 1
        aux["funding"] = np.where(idx >= 0, rates[np.maximum(idx, 0)], np.nan)
        h = hashlib.sha256(a.tobytes())
        for part in (t, ft, rates):
            h.update(part.tobytes())
        for k, v in sorted(aux.items()):
            h.update(k.encode())
            h.update(v.tobytes())
        digest = h.hexdigest()[:20]
        info = {"symbol": symbol, "interval": interval, "digest": digest, "launch": launch, "candle_start": candle_start,
                "start": int(t[0]), "end": int(t[-1]), "cutoff": cutoff, "candle_count": count, "tested_candles": len(t),
                "funding_start": int(ft[0]), "funding_end": int(ft[-1]), "funding_count": len(ft),
                "starts_after_listing": candle_start > launch + 2 * step, "sliced_for_funding": bool(start),
                "trimmed_gap": trimmed_gap, "aux_coverage": {k: float(np.isfinite(v).mean()) for k, v in aux.items()}}
        return t, np.ascontiguousarray(a), funding, digest, aux, info


def epoch_cutoff(now_ms=None, months=1):
    """Snapshot cutoff: the last millisecond before the first day of the current month (UTC)."""
    from datetime import datetime, timezone
    now = datetime.fromtimestamp((now_ms or time.time() * 1000) / 1000, timezone.utc)
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return int(first.timestamp() * 1000) - 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol")
    ap.add_argument("--intervals", default="30,60,120")
    ap.add_argument("--root", default="plhist")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    get = relay_get(os.environ["LAB_SERVER"], os.environ["GITHUB_RUN_ID"], args.workers)
    store = Store(args.root, get, lambda s: print(s, flush=True))
    ivs = args.intervals.split(",")
    res = store.update(args.symbol, ivs, int(time.time() * 1000))
    bad = {k: v for k, v in res.items() if isinstance(v, str)}
    if bad and all(isinstance(v, str) for k, v in res.items() if k.startswith("kline")):
        sys.exit(f"{args.symbol}: no candles: {bad}")


if __name__ == "__main__":
    main()

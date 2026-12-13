"""Pattern lab: the owner's Pattern Engine 6.0 as a lean, resumable lab job (owner, 13.12.2026: «интегрировать в нашу
лабораторию этот движок … поработать над супер быстрым вычислением и жесткой оптимизацией чтобы память очищалась,
лишний мусор удалялся и заново не считался»).

What changes against the desktop app (the engine's own modules in `patternlab/engine/` are unchanged):
- discovery uses `fastsim.simulate_batch` (one signal pass per rule, bit-identical metrics);
- no per-rule rows: the desktop database keeps a JSON row per tested rule in several tables (1.5 million rules →
  gigabytes, an hour to zip). Here a tested rule is an 8-byte hash in a sorted array (`seen.npy`); only the ranked
  leaders, the active cohort and strict passes keep their metrics. Nothing is ever simulated twice for one snapshot;
- the market snapshot is frozen per job (its own SQLite + npz, cached between runs); a new snapshot (new data) starts a
  new state and the old one is dropped, so no stale state accumulates; the feature matrices live in a temporary folder
  that is deleted at the end;
- the last 20 % (the engine's sealed holdout) never feeds the search or the parents. After the search the top leaders
  are replayed over the whole history once, for the report only: holdout, last year, last 3 months and 3-month blocks.
"""
import argparse
import gc
import hashlib
import json
import math
import os
import random
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "engine"))
sys.path.insert(0, str(HERE))

LEADERS, ACTIVITY, REPORTED = 300, 120, 12
BATCH = 512


def clean(x):
    """JSON-safe copy: NaN and ±inf become None (the control room parses with JSON.parse)."""
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (float, np.floating)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, np.integer):
        return int(x)
    return x


def key_hash(keys):
    """64-bit hashes of engine config keys ('1,2,…')."""
    return np.array([int.from_bytes(hashlib.blake2b(k.encode(), digest_size=8).digest(), "little") for k in keys],
                    dtype=np.uint64)


class Seen:
    """Sorted unique uint64 set with an append buffer: ~8 bytes per tested rule."""

    def __init__(self, arr=None):
        self.arr = np.unique(arr) if arr is not None and len(arr) else np.zeros(0, np.uint64)
        self.buf = []

    def __len__(self):
        return len(self.arr) + sum(len(b) for b in self.buf)

    def contains(self, h):
        hit = np.zeros(len(h), bool)
        if len(self.arr):
            i = np.searchsorted(self.arr, h)
            ok = i < len(self.arr)
            hit[ok] = self.arr[i[ok]] == h[ok]
        for b in self.buf:
            hit |= np.isin(h, b)
        return hit

    def add(self, h):
        self.buf.append(np.asarray(h, np.uint64))
        if len(self.buf) >= 32:
            self.compact()

    def compact(self):
        if self.buf:
            self.arr = np.unique(np.concatenate([self.arr, *self.buf]))
            self.buf = []
        return self.arr


def relay_session(server, run_id):
    """Route the engine's public Bybit GETs through the live server's EU relay (Bybit blocks US runners)."""
    import requests

    import market_data
    sys.path.insert(0, str(HERE.parent / "src"))
    from aitrader.research.labclient import LabClient
    lab = LabClient(server, run_id)

    class RelaySession(requests.Session):
        def __init__(self):
            super().__init__()
            self.renew()

        def renew(self):
            r = lab.relay()
            if not r:
                raise RuntimeError("Bybit relay unavailable (server or OIDC)")
            market_data.BASE = r[0] + "https://api.bybit.com"
            self.headers["X-Lab-Token"] = r[1]

        def get(self, url, **kw):
            path = url.split("https://api.bybit.com", 1)[-1]
            res = super().get(market_data.BASE + path, **kw)
            if res.status_code == 401:
                self.renew()
                res = super().get(market_data.BASE + path, **kw)
            return res

    market_data.HTTP.session = RelaySession()


def build(symbol, iv, cfg, log, stop):
    import engine as E

    class Lean(E.Research):
        """Research without the per-rule database: data, features and the engine's own methods only."""

        def __init__(self):
            self.symbol, self.iv = symbol, iv
            self.fee, self.slip = cfg["fee_bp"], cfg["slip_bp"]
            self.cost = (self.fee + self.slip) / 10000
            self.minfreq, self.minpf, self.stop, self.log = cfg["min_trades_month"], cfg["min_pf"], stop, log
            if cfg.get("history"):  # the lab: frozen snapshot from the shared incremental store, no network here
                from history import Store
                st = Store(cfg["history"], None, log)
                self.t, self.a, self.funding, self.digest, self.aux, self.coverage = st.snapshot(symbol, iv, cfg["cutoff"])
                self.folder = cfg["feature_dir"]
            else:  # the desktop path
                self.folder, self.t, self.a, self.funding, self.digest, self.aux = E.download(symbol, iv, stop, log)
            n = len(self.t)
            self.train, self.lock = int(n * .6), int(n * .8)
            self.bounds = np.array([200, self.train, self.train + (self.lock - self.train) // 3,
                                    self.train + 2 * (self.lock - self.train) // 3, self.lock], np.int64)
            self.months = [max((self.t[b - 1] - self.t[a]) / 2629800000, .01) for a, b in zip(self.bounds[:-1], self.bounds[1:])]
            if not cfg.get("history"):
                from market_data import snapshot_info
                self.coverage = snapshot_info(self.folder)
            (self.names, self.X, self.Q, self.atr, self.gp_seeds, self.formula_ledger,
             self.gp2_ledger) = E.feature_bundle(cfg["feature_dir"], self.digest, self.train, self.a, self.aux,
                                                  self.funding, log)
            self.family, self.gate_mode, self.gate_error = "All", "Off", None
            self.allowed = [i for i, _ in enumerate(self.names) if np.isfinite(self.Q[i, 0])]
            self.wf_cache, self.screen_cache = {}, {}
            self.execution_parameters = {"slippage_atr_mult": E.ATR_SLIP, "liq_threshold": E.LIQ_THRESHOLD}
            E.set_num_threads(max(1, min(cfg["threads"], E.config.NUMBA_NUM_THREADS)))

        def close(self):
            pass

    return Lean()


def search(r, state, seen, deadline, log, budget=0, cap=0):
    import discovery as D
    from search_space import SEARCH_HORIZONS, Explorer, seeds

    import fastsim
    rng = random.Random(int(r.digest, 16))
    if state.get("rng"):
        ver, inner, gauss = state["rng"]
        rng.setstate((ver, tuple(inner), gauss))
    leaders = {x["k"]: x for x in state.get("leaders", [])}
    activity = dict(state.get("activity", []))
    strict = {x["k"]: x for x in state.get("strict", [])}
    seed_plan, seed_offset = list(seeds(r)), int(state.get("seed_offset", 0))
    horizons = np.unique(np.r_[SEARCH_HORIZONS, [12, 24, 36, 48, 72, 96, 2, 3, 4, 6, 8, 18]]).astype(np.int64)
    baseline = D.directional_baselines(r.a, horizons, r.bounds, r.cost)
    explorer, next_refresh, trials0, t0 = None, -1, int(state.get("trials", 0)), time.monotonic()
    trials, batches = trials0, 0
    while time.monotonic() < deadline and (not budget or trials - trials0 < budget) and (not cap or trials < cap):
        if trials >= next_refresh:
            top = sorted(leaders.values(), key=lambda x: (x["level"], x["score"]), reverse=True)[:160]
            parents = [list(map(int, x["k"].split(","))) for x in top]
            parents += [list(map(int, k.split(","))) for k, _ in sorted(activity.items(), key=lambda kv: -kv[1])[:120]]
            parents += [list(map(int, k.split(","))) for k in strict]
            explorer, next_refresh = Explorer(r.names, r.allowed, parents + r.gp_seeds), trials + 1024
        new = {}
        attempts = 0
        while len(new) < BATCH:
            proposed = {}
            if seed_offset < len(seed_plan):
                for c in seed_plan[seed_offset:seed_offset + BATCH // 2]:
                    proposed[D.config_key(c)] = c
                seed_offset = min(len(seed_plan), seed_offset + BATCH // 2)
            for _ in range(2 * BATCH):
                c = explorer.propose(rng)
                proposed[D.config_key(c)] = c
            keys = [k for k in proposed if k not in new]
            hs = key_hash(keys)
            fresh = ~seen.contains(hs)
            for k, ok in zip(keys, fresh):
                if ok:
                    new[k] = proposed[k]
                if len(new) >= BATCH:
                    break
            attempts += 1
            if attempts > 200:
                log("search space exhausted for this snapshot")
                deadline = 0
                break
        if not new:
            break
        C = np.asarray(list(new.values()), dtype=np.int64)
        hz = np.unique(C[:, 11])
        if not np.isin(hz, horizons).all():
            horizons = np.unique(np.r_[horizons, hz]).astype(np.int64)
            baseline = D.directional_baselines(r.a, horizons, r.bounds, r.cost)
        M = fastsim.simulate_batch(r.a, r.X, r.Q, r.atr, r.funding, C, r.bounds, r.cost, D.ATR_SLIP, D.LIQ_THRESHOLD, baseline)
        for (k, c), m in zip(new.items(), M):
            res = D.assess(m, r.months, r.minfreq, r.minpf)
            if not res:
                continue
            sc, tier, payload = res
            rank, payload = D.strict_payload(r, k, np.asarray(c, np.int64), m, payload)
            level = 2 if rank is not None else tier
            if rank is not None:
                strict[k] = {"k": k, "rank": float(rank), "score": sc, "payload": payload}
            worst = min((x["level"], x["score"]) for x in leaders.values()) if len(leaders) >= LEADERS else None
            if worst is None or (level, sc) > worst:
                leaders[k] = {"k": k, "score": sc, "level": level, "payload": payload}
                if len(leaders) > LEADERS:
                    drop = min(leaders.values(), key=lambda x: (x["level"], x["score"]))
                    leaders.pop(drop["k"])
            if min(payload["train_frequency"], payload["summary"][0]) >= .8 * r.minfreq and not m[:, 6].any():
                activity[k] = sc
                if len(activity) > ACTIVITY:
                    activity.pop(min(activity, key=activity.get))
        seen.add(key_hash(list(new)))
        trials += len(new)
        batches += 1
        del C, M, new
        if batches % 20 == 0:
            gc.collect()
            rate = (trials - trials0) / max(time.monotonic() - t0, 1e-3)
            log(f"{trials:,} rules ({rate:,.0f}/s), leaders {len(leaders)}, strict {len(strict)}")
    state.update(rng=list(rng.getstate()), seed_offset=seed_offset, trials=trials,
                 leaders=sorted(leaders.values(), key=lambda x: (x["level"], x["score"]), reverse=True),
                 activity=sorted(activity.items(), key=lambda kv: -kv[1]), strict=list(strict.values()))
    return trials - trials0, time.monotonic() - t0


def add_months(ms, months):
    from datetime import datetime, timezone
    d = datetime.fromtimestamp(ms / 1000, timezone.utc)
    y, m = divmod(d.month - 1 + months, 12)
    import calendar
    day = min(d.day, calendar.monthrange(d.year + y, m + 1)[1])
    return int(d.replace(year=d.year + y, month=m + 1, day=day).timestamp() * 1000)


def window(t, tr, a, b):
    """Closed trades with exit in (a, b]: compounded 1x return, closed-trade drawdown, trades, PF."""
    sel = [x for x in tr if a < x[1] <= b]
    eq, peak, dd, gp, gl = 1.0, 1.0, 0.0, 0.0, 0.0
    for _, _, r in sel:
        eq *= 1 + r
        peak = max(peak, eq)
        dd = max(dd, 1 - eq / peak)
        if r > 0:
            gp += r
        else:
            gl -= r
    return {"ret": round(100 * (eq - 1), 2), "dd": round(100 * dd, 2), "n": len(sel),
            "pf": round(gp / gl, 2) if gl > 0 else (99 if gp > 0 else None)}


def report_leader(r, x):
    """One replay of a leader over the whole history, after selection: holdout and the owner's criteria."""
    import engine as E
    k = x["k"]
    c = np.asarray(list(map(int, k.split(","))), np.int64)
    m, out = E.simulate(r.a, r.X, r.Q, r.atr, r.funding, c, 200, len(r.t), r.cost, True, E.ATR_SLIP, E.LIQ_THRESHOLD)
    tr = [(int(r.t[int(e)]), int(r.t[int(z)]), float(ret)) for e, z, ret, _, _ in out]
    end = int(r.t[-1])
    hold, _ = E.simulate(r.a, r.X, r.Q, r.atr, r.funding, c, r.lock, len(r.t), r.cost, False, E.ATR_SLIP, E.LIQ_THRESHOLD)
    hold2, _ = E.simulate(r.a, r.X, r.Q, r.atr, r.funding, c, r.lock, len(r.t), r.cost * 2, False, 2 * E.ATR_SLIP, E.LIQ_THRESHOLD)
    blocks = []
    for j in range(40):
        b, a = add_months(end, -3 * j), add_months(end, -3 * (j + 1))
        if b <= int(r.t[200]):
            break
        w = window(r.t, tr, max(a, int(r.t[200])), b)
        w.update(start=a, end=b, partial=a < int(r.t[200]))
        blocks.append(w)
    blocks.reverse()
    whole = [b for b in blocks if not b["partial"]]
    p = x["payload"]
    summ = p.get("summary") or [None] * 9
    months = (r.t[-1] - r.t[r.lock]) / 2629800000
    return {
        "k": k, "id": hashlib.sha256((r.symbol + r.iv + r.digest + k).encode()).hexdigest()[:20],
        "rule": r.describe(k), "direction": "LONG" if c[0] == 1 else "SHORT", "level": x["level"],
        "tier": "STRICT" if x["level"] == 2 else "TARGET" if x["level"] == 1 else "RESEARCH", "score": x["score"],
        "conditions": [{"feature": r.names[c[2 + 3 * j]], "op": ["<", ">", "cross above", "cross below"][c[4 + 3 * j]],
                        "threshold": float(r.Q[c[2 + 3 * j], c[3 + 3 * j]])} for j in range(c[1])],
        "horizon_bars": int(c[11]), "stop_atr": c[12] / 100, "take_atr": c[13] / 100, "trail_atr": c[14] / 100,
        "signal_mode": "onset" if c[15] else "state",
        "selection": {"trades_month": summ[0], "win_rate": summ[1], "worst_block_pf": summ[2], "worst_block_dd": summ[3],
                      "log_growth": summ[4], "trades": summ[5], "reasons": p.get("research_reasons", []),
                      "train_pf": p.get("train_pf"), "train_frequency": p.get("train_frequency")},
        "holdout": {"from": int(r.t[r.lock]), "trades": int(hold[0]), "per_month": round(hold[0] / max(months, .01), 2),
                    "pf": round(float(hold[2]), 3), "return_sum": round(float(hold[3]) * 100, 2),
                    "growth": round(100 * (math.exp(float(hold[5])) - 1), 2) if hold[6] == 0 else -100.0,
                    "dd": round(100 * float(hold[4]), 2), "liquidations": int(hold[6]),
                    "stress2_pf": round(float(hold2[2]), 3), "stress2_growth": round(100 * (math.exp(float(hold2[5])) - 1), 2) if hold2[6] == 0 else -100.0},
        "owner": {"full": window(r.t, tr, 0, end), "year": window(r.t, tr, add_months(end, -12), end),
                  "q": window(r.t, tr, add_months(end, -3), end), "blocks": blocks,
                  "positive_blocks": sum(b["ret"] > 0 for b in whole), "whole_blocks": len(whole)},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol")
    ap.add_argument("interval")
    ap.add_argument("--state", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=40)
    ap.add_argument("--threads", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--fee-bp", type=float, default=5.5)
    ap.add_argument("--slip-bp", type=float, default=3.0)
    ap.add_argument("--min-trades-month", type=float, default=15.0)
    ap.add_argument("--min-pf", type=float, default=1.2)
    ap.add_argument("--objective", choices=("owner", "engine"), default="owner",
                    help="owner: every 3-month block, sealed last 3 months (owner.py); engine: Pattern Engine 6.0 ranking")
    ap.add_argument("--budget", type=int, default=0, help="new rules per run (0: until the time is up)")
    ap.add_argument("--cap", type=int, default=0, help="rules per monthly snapshot; then the pair only reports until the next month")
    ap.add_argument("--history", help="incremental history store (patternlab/history.py); default: the engine's own downloader")
    ap.add_argument("--cutoff", type=int, default=0, help="snapshot cutoff in ms (default: end of the previous month)")
    args = ap.parse_args()
    started = time.monotonic()
    deadline = started + 60 * args.minutes
    log = lambda s: print(f"[{args.symbol} {args.interval}] {s}", flush=True)  # noqa: E731
    if not args.history and os.environ.get("LAB_SERVER") and os.environ.get("GITHUB_RUN_ID"):
        relay_session(os.environ["LAB_SERVER"], os.environ["GITHUB_RUN_ID"])
    if args.history and not args.cutoff:
        from history import epoch_cutoff
        args.cutoff = epoch_cutoff()
    feature_dir = Path(tempfile.mkdtemp(prefix="pl-features-"))
    cfg = {"fee_bp": args.fee_bp, "slip_bp": args.slip_bp, "min_trades_month": args.min_trades_month,
           "min_pf": args.min_pf, "threads": args.threads, "feature_dir": feature_dir,
           "history": args.history, "cutoff": args.cutoff}
    stop = threading.Event()
    state_dir, out = Path(args.state), Path(args.out)
    state_dir.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    try:
        r = build(args.symbol, args.interval, cfg, log, stop)
        owner_mode = args.objective == "owner"
        if owner_mode:
            import owner as O
        sf, hf = (state_dir / "owner_state.json", state_dir / "owner_seen.npy") if owner_mode else (state_dir / "state.json", state_dir / "seen.npy")
        state = json.loads(sf.read_text()) if sf.exists() else {}
        settings = {k: cfg[k] for k in ("fee_bp", "slip_bp", "min_trades_month", "min_pf")}
        if owner_mode:
            settings.update(objective=O.OBJECTIVE, rule=O.RULE)
        if state.get("digest") != r.digest or state.get("settings") != settings or state.get("engine") != "6.0.0":
            if state:
                log(f"new snapshot or settings: previous state ({state.get('trials', 0):,} rules) dropped")
            state, seen = {"digest": r.digest, "settings": settings, "engine": "6.0.0"}, Seen()
        else:
            seen = Seen(np.load(hf) if hf.exists() else None)
        log(f"snapshot {r.digest}: {len(r.t):,} candles, {len(r.allowed)} features; resume at {state.get('trials', 0):,} rules")
        if owner_mode:
            added, secs, lay, moves = O.search(r, state, seen, deadline - 120, log, cfg, args.budget, args.cap)
        else:
            added, secs = search(r, state, seen, deadline - 120, log, args.budget, args.cap)
        np.save(hf, seen.compact())
        sf.write_text(json.dumps(clean(state), separators=(",", ":"), allow_nan=False))
        top, entries = [], set()
        pool = (state.get("candidates", []) + state["leaders"]) if owner_mode else state["leaders"]
        for x in pool:  # one report per distinct entry (exit / onset variants of it collapse)
            c = list(map(int, x["k"].split(",")))
            if tuple(c[:11]) not in entries:
                entries.add(tuple(c[:11]))
                top.append(x)
            if len(top) >= REPORTED:
                break
        result = {"symbol": args.symbol, "interval": args.interval, "digest": r.digest, "coverage": r.coverage,
                  "settings": settings, "trials": state["trials"], "added": added, "seconds": round(secs, 1),
                  "rate": round(added / max(secs, 1e-3), 1), "seen_bytes": int(hf.stat().st_size),
                  "strict": len(state.get("strict", [])), "history": {"start": int(r.t[0]), "end": int(r.t[-1]),
                  "selection": int(r.t[r.train]), "holdout": int(r.t[r.lock]), "candles": len(r.t)},
                  "objective": state.get("objective", "engine-6.0"), "candidates": len(state.get("candidates", [])),
                  "leaders": [O.report(r, lay, moves, x, i) for i, x in enumerate(top)] if owner_mode
                  else [report_leader(r, x) for x in top]}
        (out / f"{args.symbol}_{args.interval}.json").write_text(json.dumps(clean(result), allow_nan=False))
        log(f"done: +{added:,} rules in {secs:,.0f}s ({result['rate']:,.0f}/s), total {state['trials']:,}, "
            f"state {result['seen_bytes'] / 1e6:.1f} MB")
    except Exception as exc:  # noqa: BLE001 – one job's failure is recorded, the others continue
        (out / f"{args.symbol}_{args.interval}.error.json").write_text(json.dumps({"symbol": args.symbol, "interval": args.interval, "error": str(exc)[:2000]}))
        log(f"FAILED: {exc}")
        raise
    finally:
        shutil.rmtree(feature_dir, ignore_errors=True)
        gc.collect()


if __name__ == "__main__":
    main()

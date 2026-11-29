"""Evaluation of the pre-registered Cameron hypotheses: sessions → trades → R statistics, null
models, the sealed year (opened once), the verdict by the criteria written before the first run,
and `research/cameron/record.json` + `REPORT.md`.

History may be recomputed while the sealed year is closed (same spec, same data → same numbers);
events inside the sealed year are not even simulated then. Opening the sealed year freezes the
hypothesis' whole registration; a changed spec is never re-registered (`spec_changed`).
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from aitrader.evidence import newey_west_t
from cameron import data, events, sim

log = logging.getLogger("cameron.lab")

FORMAT = 1
DAY_MS = 86_400_000
HEALTH = {"max_failed": 0.05, "min_window_coverage": 0.95}
FRACTIONS = [0.001, 0.01, 0.025, 0.10]       # sizing illustration only (risk per trade)


def day_ms(s: str) -> int:
    return int(datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=UTC).timestamp() * 1000)


def day_str(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d")


def spec_hash(spec: dict) -> str:
    core = {k: spec.get(k) for k in ("construction", "params", "event", "session", "exits", "risk_bounds", "costs",
                                     "nulls", "split", "criteria")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def load_specs(folder: Path) -> list[dict]:
    return [json.loads(f.read_text()) for f in sorted(folder.glob("*.json"))]


# ------------------------------------------------------------------------------------ sessions
def make_session(ev: dict, window: dict | None, spec: dict, slip_mult: float = 1.0,
                 funding: tuple[list[int], list[float]] = ([], [])) -> tuple[sim.Session | None, str]:
    ss, costs = spec["session"], spec["costs"]
    warm, mins = int(ss["warmup_minutes"]), int(ss["minutes"])
    ctx = ev.get("ctx")
    if ctx is None:
        return None, "hourly_gap"
    if window is None:
        return None, "no_window"             # not downloaded (yet): counts against the coverage
    if not window.get("t"):
        return None, "empty_window"          # Bybit served no minute bars (reported, a data fact)
    a, _ = data.window_bounds(ev["T"], warm, mins)
    n = warm + mins
    t = a + np.arange(n, dtype=np.int64) * sim.MIN
    idx = (np.asarray(window["t"], dtype=np.int64) - a) // sim.MIN
    keep = (idx >= 0) & (idx < n)
    if keep.sum() < float(ss["min_bar_coverage"]) * n:
        return None, "thin_window"
    cols = {k: np.full(n, np.nan) for k in "ohlcv"}
    for k in "ohlcv":
        cols[k][idx[keep]] = np.asarray(window[k], dtype=float)[keep]
    # a missing minute = a flat bar at the last close without volume
    first = np.flatnonzero(~np.isnan(cols["c"]))[0]
    prev = cols["o"][first]
    for i in range(n):
        if np.isnan(cols["c"][i]):
            for k in "ohlc":
                cols[k][i] = prev
            cols["v"][i] = 0.0
        prev = cols["c"][i]
    slip = float(costs["slippage_per_side"][ev["bucket"]]) * slip_mult
    ft, fr = funding
    lo, hi = t[0], t[-1] + sim.MIN
    sel = [(x, r) for x, r in zip(ft, fr, strict=False) if lo < x <= hi]
    return sim.Session(t=t, o=cols["o"], h=cols["h"], l=cols["l"], c=cols["c"], v=cols["v"], s0=warm,
                       hod0=ctx["hod0"], pv0=ctx["pv0"], v0=ctx["v0"], slip=slip,
                       taker=float(costs["taker_per_side"]),
                       fund_t=np.asarray([x for x, _ in sel], dtype=np.int64),
                       fund_r=np.asarray([r for _, r in sel], dtype=float)), "ok"


def scan_events(hourly: Path, coins: list[dict], ev_spec: dict, ss_spec: dict) -> list[tuple[dict, dict]]:
    """(coin, event) for every event of every coin, in coin order; each event carries the hourly
    part of its session's anchor window (`ctx`), so the hourly series need not stay in memory."""
    out = []
    for c in coins:
        d = data.load_hourly(hourly, c["pair"])
        if not d or not d.get("t"):
            continue
        g = events.grid(d)
        for ev in events.detect(g, ev_spec):
            ev["ctx"] = events.context(g, ev["i"], int(ss_spec["vwap_anchor_hours"]))
            out.append((c, ev))
    return out


class PerCoin:
    """The minute windows and funding of one coin at a time (rows come in coin order)."""

    def __init__(self, minute: Path, funding: Path | None):
        self.minute, self.funding, self.pair = minute, funding, None
        self.windows: dict = {}
        self.fund: tuple[list[int], list[float]] = ([], [])

    def get(self, pair: str) -> tuple[dict, tuple[list[int], list[float]]]:
        if pair != self.pair:
            self.pair, self.windows = pair, data.load_windows(self.minute, pair)
            self.fund = data.load_funding(self.funding, pair)
        return self.windows, self.fund


# ------------------------------------------------------------------------------------ statistics
def trade_stats(R: np.ndarray) -> dict:
    R = np.asarray(R, dtype=float)
    n = len(R)
    if n == 0:
        return {"trades": 0}
    pos, neg = R[R > 0].sum(), -R[R < 0].sum()
    return {"trades": n, "mean_R": round(float(R.mean()), 4), "median_R": round(float(np.median(R)), 4),
            "total_R": round(float(R.sum()), 2), "win_rate": round(float((R > 0).mean()), 3),
            "pf": round(float(pos / neg), 3) if neg > 0 else None,
            "avg_win_R": round(float(R[R > 0].mean()), 3) if (R > 0).any() else None,
            "avg_loss_R": round(float(R[R < 0].mean()), 3) if (R < 0).any() else None}


def daily_t(day_list: list[int], R: np.ndarray, start_ms: int, end_ms: int) -> dict:
    """R summed per UTC day over every calendar day of [start, end) – a day without a trade is 0."""
    days = max(1, (end_ms - start_ms) // DAY_MS)
    x = np.zeros(days)
    for d, r in zip(day_list, R, strict=False):
        j = (d - start_ms) // DAY_MS
        if 0 <= j < days:
            x[j] += r
    sd = float(np.std(x, ddof=1)) if days > 1 else 0.0
    t = float(x.mean() / sd * np.sqrt(days)) if sd > 0 else 0.0
    return {"days": int(days), "days_with_trades": int((x != 0).sum()), "t": round(t, 2),
            "t_nw": round(newey_west_t(x), 2), "mean_R_day": round(float(x.mean()), 4)}


def sizing_illustration(R: np.ndarray) -> list[dict]:
    """Equity multiple and max drawdown if every trade risked a fixed share of equity (trades in
    exit order, one after another). Only an illustration: the demo risks 0.1 % at 1x."""
    out = []
    for f in FRACTIONS:
        eq, peak, dd, ruin = 1.0, 1.0, 0.0, False
        for r in R:
            eq *= max(0.0, 1.0 + f * r)
            if eq <= 1e-9:
                ruin = True
                break
            peak = max(peak, eq)
            dd = max(dd, 1.0 - eq / peak)
        out.append({"risk_per_trade": f, "multiple": round(eq, 4), "max_dd": round(dd, 3), "ruin": ruin})
    return out


# ------------------------------------------------------------------------------------ evaluation
def evaluate(spec: dict, rows: list[tuple[dict, dict]], src: PerCoin, periods: dict[str, tuple[int, int]],
             slip_mult: float = 1.0, nulls: bool = True) -> dict:
    """Trades of one hypothesis in each period ({name: (start_ms, end_ms)}) by event time T."""
    rep_n = int(spec["nulls"]["random_entry"]["replicas"]) if nulls else 0
    rng = np.random.default_rng(int(spec["nulls"]["random_entry"]["seed"]))
    acc = {p: defaultdict(list) for p in periods}
    pool: dict[str, list[sim.Session]] = {p: [] for p in periods}      # every valid window (null model)
    reasons: dict[str, int] = defaultdict(int)
    n_events = {p: 0 for p in periods}
    for coin, ev in rows:
        per = next((p for p, (a, b) in periods.items() if a <= ev["T"] < b), None)
        if per is None:
            continue
        n_events[per] += 1
        windows, fund = src.get(coin["pair"])
        sess, why = make_session(ev, windows.get(str(ev["T"])), spec, slip_mult, fund)
        reasons[why] += 1
        if sess is None:
            continue
        if rep_n:
            pool[per].append(sess)
        trades = sim.run_setup(sess, spec)
        if not trades:
            continue
        a = acc[per]
        for tr in trades:
            exit_ms = int(sess.t[tr["exit"]])
            a["R"].append(tr["R"])
            a["R_gross"].append(tr["R_gross"])
            a["R_fade"].append(tr["R_fade"])
            a["fund_R"].append(tr["fund_R"])
            a["risk"].append(tr["risk"])
            a["day"].append(exit_ms // DAY_MS * DAY_MS)
            a["exit"].append(exit_ms)
            a["year"].append(day_str(ev["T"])[:4])
            a["bucket"].append(ev["bucket"])
            a["minute"].append(tr["k"] - sess.s0)
            a["coin"].append(coin["pair"])
    out = {"events": n_events, "sessions": dict(reasons), "periods": {}}
    for p, (a_ms, b_ms) in periods.items():
        a = acc[p]
        R = np.asarray(a["R"], dtype=float)
        order = np.argsort(np.asarray(a["exit"], dtype=np.int64)) if len(R) else np.zeros(0, dtype=int)
        st = trade_stats(R)
        if len(R):
            st |= {"mean_R_gross": round(float(np.mean(a["R_gross"])), 4),
                   "mean_funding_R": round(float(np.mean(a["fund_R"])), 4),
                   "median_risk": round(float(np.median(a["risk"])), 4),
                   "first_day": day_str(min(a["day"])), "last_day": day_str(max(a["day"])),
                   "coins": len(set(a["coin"])), "median_entry_minute": float(np.median(a["minute"]))}
            first = min(a["day"])
            st["daily"] = daily_t(a["day"], R, max(a_ms, first) // DAY_MS * DAY_MS, min(b_ms, max(a["exit"]) + DAY_MS))
            st["fade"] = trade_stats(np.asarray(a["R_fade"]))
            if rep_n:
                means = random_null(pool[p], np.asarray(a["risk"]), rep_n, sim.trail_tf(spec), rng)
                st["random"] = {"replicas": rep_n, "mean_R": round(float(means.mean()), 4),
                                "p95_R": round(float(np.percentile(means, 95)), 4),
                                "share_above_strategy": round(float((means >= R.mean()).mean()), 3)}
            by_y, by_b = defaultdict(list), defaultdict(list)
            for y, b, r in zip(a["year"], a["bucket"], R, strict=False):
                by_y[y].append(r)
                by_b[b].append(r)
            st["by_year"] = {y: trade_stats(np.asarray(v)) for y, v in sorted(by_y.items())}
            st["by_bucket"] = {b: trade_stats(np.asarray(by_b[b])) for b, _ in events.BUCKETS if b in by_b}
            st["sizing"] = sizing_illustration(R[order])
        out["periods"][p] = st
    return out


def random_null(pool: list[sim.Session], risks: np.ndarray, replicas: int, tf: int,
                rng: np.random.Generator) -> np.ndarray:
    """Mean R of each replica: as many entries as the hypothesis made, each at a random minute of a
    random event window of the period (all windows, traded or not), with a risk fraction drawn from
    the hypothesis' own trades."""
    n, M = len(risks), len(pool)
    if n == 0 or M == 0:
        return np.zeros(replicas)
    rep = np.repeat(np.arange(replicas), n)
    w = rng.integers(0, M, replicas * n)
    r = risks[rng.integers(0, n, replicas * n)]
    sums = np.zeros(replicas)
    order = np.argsort(w, kind="stable")
    w, rep, r = w[order], rep[order], r[order]
    cuts = np.flatnonzero(np.diff(w)) + 1
    for a, b in zip(np.concatenate([[0], cuts]), np.concatenate([cuts, [len(w)]]), strict=False):
        s = pool[w[a]]
        if s.n - 1 <= s.s0:
            continue
        ks = rng.integers(s.s0, s.n - 1, b - a)
        np.add.at(sums, rep[a:b], sim.random_entries(s, ks, r[a:b], tf))
    return sums / n


def verdict(spec: dict, hist: dict, sealed: dict | None) -> dict:
    c = {}
    c["trades_300"] = hist.get("trades", 0) >= 300
    c["mean_R_positive"] = (hist.get("mean_R") or 0) > 0
    d = hist.get("daily") or {}
    c["daily_t_2.5"] = d.get("t", 0) >= 2.5 and d.get("t_nw", 0) >= 2.5
    rnd = hist.get("random") or {}
    c["beats_random"] = bool(rnd) and (hist.get("mean_R") or -9) > rnd.get("p95_R", 9)
    c["beats_fade"] = (hist.get("mean_R") or -9) > ((hist.get("fade") or {}).get("mean_R") or 9)
    if sealed is None:
        return {"criteria": c, "sealed": "not opened", "works": None,
                "text": "history only: a direction, not a verdict (the sealed year is still closed)"}
    c["sealed_positive"] = (sealed.get("total_R") or 0) > 0
    works = all(c.values())
    return {"criteria": c, "works": works,
            "text": ("works on history and the sealed year → shadow, then the owner's decision" if works else
                     "does not work: his published rules, mechanically on Bybit, show no edge after costs "
                     "(this says nothing about his personal discretionary skill)")}


# ------------------------------------------------------------------------------------ record
def run(specs: list[dict], universe: str, hourly: Path, minute: Path, funding_dir: Path | None,
        record: dict | None, now_ms: int, open_sealed: bool = False) -> dict:
    rec = record or {"format": FORMAT, "universes": {}}
    u = rec["universes"].setdefault(universe, {"hypotheses": {}})
    meta = json.loads((hourly / "coins.json").read_text()) if (hourly / "coins.json").exists() else {"coins": []}
    coins = meta.get("coins") or []
    refresh = meta.get("refresh") or {}
    failed = len(refresh.get("failed") or [])
    hourly_ok = bool(coins) and failed <= HEALTH["max_failed"] * len(coins) and not refresh.get("budget_spent")
    few_data = universe != "crypto"
    groups: dict[str, list[dict]] = defaultdict(list)
    for s in specs:
        groups[json.dumps([s["event"], s["session"]], sort_keys=True)].append(s)
    src = PerCoin(minute, funding_dir)
    for _, group in groups.items():
        rows = scan_events(hourly, coins, group[0]["event"], group[0]["session"])
        for spec in group:
            hid, hsh = spec["id"], spec_hash(spec)
            old = u["hypotheses"].get(hid)
            if old and old.get("spec_hash") != hsh:
                old["status"] = "spec_changed"
                continue
            if old and old.get("sealed_opened"):
                continue                                   # frozen: computed once
            sealed_a, sealed_b = day_ms(spec["split"]["sealed_start"]), day_ms(spec["split"]["sealed_end"])
            if few_data:
                periods = {"history": (0, sealed_b)}
            else:
                periods = {"history": (0, sealed_a)}
                if open_sealed:
                    periods["sealed"] = (sealed_a, sealed_b)
            res = evaluate(spec, rows, src, periods)
            stress = evaluate(spec, rows, src, {"history": periods["history"]}, slip_mult=2.0, nulls=False)
            ses = res["sessions"]
            asked = sum(ses.values())
            cover = 1.0 - ses.get("no_window", 0) / asked if asked else 0.0
            healthy = hourly_ok and cover >= HEALTH["min_window_coverage"]
            hist = res["periods"]["history"]
            entry = {"spec_hash": hsh, "registered": spec.get("registered"), "title": spec.get("title"),
                     "universe": universe, "few_data": few_data, "events": res["events"], "sessions": ses,
                     "window_coverage": round(cover, 4), "healthy": healthy, "history": hist,
                     "stress_slippage_x2": {k: v for k, v in stress["periods"]["history"].items()
                                            if k in ("trades", "mean_R", "total_R", "pf", "win_rate")},
                     "provenance": spec.get("provenance"), "computed": datetime.fromtimestamp(now_ms / 1000, UTC).isoformat(timespec="seconds")}
            sealed = None
            if "sealed" in periods:
                if healthy:
                    sealed = res["periods"]["sealed"]
                    entry |= {"sealed": sealed, "sealed_opened": entry["computed"]}
                else:
                    entry["sealed"] = None
                    entry["note"] = "download not healthy: the sealed year stays closed"
            entry["verdict"] = (verdict(spec, hist, sealed) if not few_data else
                                {"works": None, "text": "few data (Bybit stock perpetuals since April 2026): description only, no verdict",
                                 "criteria": verdict(spec, hist, None)["criteria"]})
            u["hypotheses"][hid] = entry
    u["data"] = {"coins": len(coins), "closed": sum(c.get("status") != "Trading" for c in coins),
                 "hourly_refresh": {k: (len(v) if isinstance(v, list) else v) for k, v in refresh.items()},
                 "hourly_ok": hourly_ok}
    rec["updated"] = datetime.fromtimestamp(now_ms / 1000, UTC).isoformat(timespec="seconds")
    return rec


def _fmt(x, pct=False):
    if x is None:
        return "–"
    return f"{x:+.1%}" if pct else (f"{x:+.3f}" if isinstance(x, float) else str(x))


def report_md(rec: dict) -> str:
    L = ["# Cameron event lab — Ross Cameron's published rules on Bybit gappers", "",
         f"Updated {rec.get('updated')}. Pre-registered H9–H11 (`research/cameron/hypotheses/`, docs/ROSS_CAMERON.md). "
         "Research only: nothing here trades.", "",
         "R = profit in units of the risk to the stop, after taker fees, slippage by liquidity and funding. "
         "Null models: random entry in the same event windows (95th percentile of 200 replicas) and the fade (short at the same moment).", ""]
    for uni, u in rec.get("universes", {}).items():
        d = u.get("data") or {}
        L += [f"## Universe: {uni}" + (" — few data, no verdict" if uni != "crypto" else ""), "",
              f"Coins {d.get('coins')} (closed {d.get('closed')}), hourly download ok: {d.get('hourly_ok')}.", "",
              "| Hypothesis | Period | Events | Trades | Mean R | PF | Win | Daily t / NW | Random p95 | Fade R | Slip ×2 R |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for hid, h in sorted(u.get("hypotheses", {}).items(), key=lambda kv: int(kv[0][1:])):
            for per in ("history", "sealed"):
                st = h.get(per)
                if per == "sealed" and not h.get("sealed_opened"):
                    L.append(f"| {hid} | sealed | – | – | closed | – | – | – | – | – | – |")
                    continue
                if not st:
                    continue
                dl, rn, fd = st.get("daily") or {}, st.get("random") or {}, st.get("fade") or {}
                sx = h.get("stress_slippage_x2", {}).get("mean_R") if per == "history" else None
                pf, win = st.get("pf"), st.get("win_rate")
                L.append(f"| {hid} | {per} | {h.get('events', {}).get(per, '–')} | {st.get('trades', 0)} | {_fmt(st.get('mean_R'))} | "
                         f"{'–' if pf is None else f'{pf:.2f}'} | {'–' if win is None else f'{win:.0%}'} | "
                         f"{dl.get('t', '–')} / {dl.get('t_nw', '–')} | "
                         f"{_fmt(rn.get('p95_R'))} | {_fmt(fd.get('mean_R'))} | {_fmt(sx)} |")
        L.append("")
        for hid, h in sorted(u.get("hypotheses", {}).items(), key=lambda kv: int(kv[0][1:])):
            v = h.get("verdict") or {}
            crit = ", ".join(f"{k} {'✓' if ok else '✗'}" for k, ok in (v.get("criteria") or {}).items())
            L += [f"**{hid} {h.get('title', '')}** — {v.get('text', '')}", "", f"Criteria: {crit}." if crit else "", ""]
            st = h.get("history") or {}
            if st.get("by_year"):
                L.append("By year (history): " + "; ".join(f"{y} {s['trades']} tr, {_fmt(s.get('mean_R'))} R" for y, s in st["by_year"].items()) + ".")
            if st.get("by_bucket"):
                L.append("By liquidity (history): " + "; ".join(f"{b} {s['trades']} tr, {_fmt(s.get('mean_R'))} R" for b, s in st["by_bucket"].items()) + ".")
            if st.get("sizing"):
                L.append("Sizing illustration (history, not traded): " + "; ".join(
                    f"{x['risk_per_trade']:.1%} risk → ×{x['multiple']:.3g}, max DD {x['max_dd']:.0%}" + (" (ruin)" if x["ruin"] else "")
                    for x in st["sizing"]) + ".")
            L.append("")
    return "\n".join(L) + "\n"


def save(rec: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "record.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    (out / "REPORT.md").write_text(report_md(rec))

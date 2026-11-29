"""Event lab: the registered protocol (research/intraday/hypotheses.json) on real Bybit data.

  search      every configuration × group on the search period (day-clustered t of net bp)
  null        the same whole search on null markets (signs of hourly returns flipped at random, one
              sign per hour for all coins): the distribution of the search's best t under "no edge"
  calibration null markets with a known edge planted after one pre-chosen signal: how often the
              pipeline finds it (its power)
  gates       G1 search luck, G2 validation, G3 SPA, G4 DSR, G5 breadth – then the sealed period G6,
              opened only after the choices are written

Nothing here trades. A hypothesis that passes everything is "confirmed"; anything else is not traded
as reliable.
"""

from __future__ import annotations

import json
import logging
import os
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from intraday import events as E
from intraday import stats as S
from intraday.panel import BUCKETS, Panel, flipped

log = logging.getLogger("intraday.lab")

PERIOD_H = 120 * 24
MIN_TRADES = 60
GROUPS = ("all", "A", "B", "C")
PLANT = E.Config("REV", (("hold_h", 2), ("regime", "none"), ("window_h", 720), ("z0", 3.0)))
PLANT_BP = (10.0, 20.0, 30.0)
PLANT_EACH = 10

_P: Panel | None = None
_F: dict | None = None
_CFGS: list[E.Config] = []
_ROWS: tuple[int, int] = (0, 0)


def periods(T: int) -> dict[str, tuple[int, int]]:
    return {"search": (0, T - 2 * PERIOD_H), "validation": (T - 2 * PERIOD_H, T - PERIOD_H), "sealed": (T - PERIOD_H, T)}


def in_rows(tr: E.Trades, rows: tuple[int, int]) -> E.Trades:
    return tr.take((tr.t >= rows[0]) & (tr.t < rows[1]))


def group(tr: E.Trades, g: str) -> E.Trades:
    return tr if g == "all" else tr.take(tr.bucket == "ABC".index(g))


def summary(tr: E.Trades, rows: tuple[int, int], stress: float = 1.0) -> dict:
    net = tr.net_at(stress)
    d = S.daily(net, tr.t, rows)
    days = max(1.0, (rows[1] - rows[0]) / 24)
    return {"n": int(len(tr)), "mean_bp": round(float(net.mean()), 2) if len(tr) else 0.0,
            "gross_bp": round(float(tr.gross.mean()), 2) if len(tr) else 0.0, "t": round(S.t_day(d), 3),
            "per_day": round(len(tr) / days, 2), "coins": int(len(set(tr.j.tolist()))), "win": round(float((net > 0).mean()), 3) if len(tr) else 0.0}


def search(p: Panel, f: dict, cfgs: list[E.Config], rows: tuple[int, int], plant: dict | None = None,
           keep: bool = False) -> list[dict]:
    """Every configuration × group on `rows` → tests (t of net bp per day, trades)."""
    out = []
    for cfg in cfgs:
        tr = E.simulate(cfg, f, p, rows, plant_bp=(plant or {}).get(cfg.key, 0.0))
        for g in GROUPS:
            sub = group(tr, g)
            net = sub.net
            d = S.daily(net, sub.t, rows)
            t = S.t_day(d) if len(sub) >= MIN_TRADES else 0.0
            row = {"key": cfg.key, "hyp": cfg.hyp, "group": g, "n": int(len(sub)), "mean_bp": float(net.mean()) if len(sub) else 0.0,
                   "t": float(t), "sr": S.sharpe(d)}
            if keep:
                row["daily"] = d
            out.append(row)
    return out


def best_t(tests: list[dict], exclude: str | None = None) -> float:
    ts = [x["t"] for x in tests if x["n"] >= MIN_TRADES and x["mean_bp"] > 0 and x["key"] + "|" + x["group"] != exclude]
    return max(ts) if ts else 0.0


def _null(seed: int) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        q = flipped(_P, seed)
        f = E.features(q, base=_F)
        tests = search(q, f, _CFGS, _ROWS)
        srs = np.array([x["sr"] for x in tests if x["n"] >= MIN_TRADES])
        out = {"seed": seed, "max": best_t(tests), "sr_max": float(srs.max()) if len(srs) else 0.0,
               "sr_n": int(len(srs)), "sr_sum": float(srs.sum()), "sr_sq": float((srs ** 2).sum())}
        if seed > 10_000:                              # calibration markets: plant a known edge
            k = PLANT.key + "|all"
            other = best_t(tests, exclude=k)
            out["planted"] = {}
            for bp in PLANT_BP:
                tr = E.simulate(PLANT, f, q, _ROWS, plant_bp=bp)
                d = S.daily(tr.net, tr.t, _ROWS)
                tp = S.t_day(d) if len(tr) >= MIN_TRADES and tr.net.mean() > 0 else 0.0
                out["planted"][str(bp)] = max(other, tp)
        return out


def run(p: Panel, out: Path, nulls: int = 200, workers: int = 0, cfgs: list[E.Config] | None = None) -> dict:
    global _P, _F, _CFGS, _ROWS
    t0 = time.time()
    reg = E.registry()
    cfgs = cfgs or E.configs(reg)
    T = len(p.t)
    per = periods(T)
    if per["search"][1] - per["search"][0] < 180 * 24:
        raise RuntimeError("history too short for the registered periods")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        f = E.features(p)
        all_tr = {c.key: E.simulate(c, f, p, (0, T)) for c in cfgs}
    S_rows, V_rows, F_rows = per["search"], per["validation"], per["sealed"]
    tests = []
    for c in cfgs:
        tr = in_rows(all_tr[c.key], S_rows)
        for g in GROUPS:
            sub = group(tr, g)
            d = S.daily(sub.net, sub.t, S_rows)
            tests.append({"key": c.key, "hyp": c.hyp, "group": g, "n": len(sub), "mean_bp": float(sub.net.mean()) if len(sub) else 0.0,
                          "t": S.t_day(d) if len(sub) >= MIN_TRADES else 0.0, "sr": S.sharpe(d), "daily": d})
    real_max = best_t(tests)
    log.info("real search: %d tests, best t %.2f (%.0f s)", len(tests), real_max, time.time() - t0)

    # null markets and calibration (forked workers share the panel)
    _P, _F, _CFGS, _ROWS = p, f, cfgs, S_rows
    seeds = list(range(1, nulls + 1)) + [10_001 + i for i in range(PLANT_EACH)]
    workers = workers or max(1, min(4, (os.cpu_count() or 2)))
    if workers > 1:
        import multiprocessing as mp
        with ProcessPoolExecutor(workers, mp_context=mp.get_context("fork")) as ex:
            res = list(ex.map(_null, seeds))
    else:
        res = [_null(s) for s in seeds]
    null_max = np.array([r["max"] for r in res if r["seed"] <= 10_000])
    q95 = float(np.quantile(null_max, 0.95)) if len(null_max) else float("inf")
    power = {bp: float(np.mean([r["planted"][str(bp)] > q95 for r in res if "planted" in r])) for bp in PLANT_BP}
    log.info("null: %d markets, 95th pct of best t %.2f; power %s (%.0f s)", len(null_max), q95, power, time.time() - t0)
    nl = [r for r in res if r["seed"] <= 10_000]
    sn = sum(r["sr_n"] for r in nl)
    # Deflated Sharpe: the variance of unskilled trials' Sharpe and the expected best Sharpe of the
    # whole search come from the null markets (the real trials may contain real edges)
    null_sr_mean = sum(r["sr_sum"] for r in nl) / sn if sn else 0.0
    null_sr_var = (sum(r["sr_sq"] for r in nl) / sn - null_sr_mean ** 2) if sn > 1 else 0.0
    null_sr_max = float(np.mean([r["sr_max"] for r in nl])) if nl else 0.0

    # per hypothesis: choose on the search period, then validation, SPA, DSR, breadth
    n_trials = len(tests)
    hyps = {}
    for hyp in reg["hypotheses"]:
        cand = [x for x in tests if x["hyp"] == hyp and x["n"] >= MIN_TRADES and x["mean_bp"] > 0]
        mine = [x for x in tests if x["hyp"] == hyp and x["n"] > 0]
        h = {"title": reg["hypotheses"][hyp]["title"], "tests": len([x for x in tests if x["hyp"] == hyp])}
        if not cand:
            h.update({"chosen": None, "gates": {"G1": False}, "confirmed": False})
            hyps[hyp] = h
            continue
        ch = max(cand, key=lambda x: x["t"])
        cfg = next(c for c in cfgs if c.key == ch["key"])
        tr = group(all_tr[cfg.key], ch["group"])
        trS, trV = in_rows(tr, S_rows), in_rows(tr, V_rows)
        sv = in_rows(tr, (S_rows[0], V_rows[1]))
        spa = S.spa(np.vstack([x["daily"] for x in mine]), B=2000)
        dsv = S.daily(sv.net, sv.t, (S_rows[0], V_rows[1]))
        dsr = S.dsr(dsv, n_trials, null_sr_var, sr_mean=null_sr_mean)
        dsr_boot = S.dsr(dsv, n_trials, 0.0, sr0=null_sr_max)
        net = sv.net
        by_coin = {}
        for j, v in zip(sv.j.tolist(), net.tolist(), strict=True):
            by_coin[j] = by_coin.get(j, 0.0) + v
        tot = float(net.sum())
        top = max(by_coin.values()) / tot if tot > 0 and by_coin else 1.0
        sV, sVs = summary(trV, V_rows), summary(trV, V_rows, stress=1.5)
        g = {
            "G1": ch["t"] > q95,
            "G2": sV["n"] > 0 and sV["mean_bp"] > 0 and sV["t"] >= 2.0 and sVs["mean_bp"] > 0,
            "G3": spa["p"] <= 0.05,
            "G4": dsr >= 0.95 and dsr_boot >= 0.95,
            "G5": len(by_coin) >= 20 and top <= 0.25,
        }
        h.update({"chosen": {"config": cfg.p, "key": cfg.key, "group": ch["group"]},
                  "search": summary(trS, S_rows), "search_stress": summary(trS, S_rows, 1.5),
                  "validation": sV, "validation_stress": sVs, "spa": spa, "dsr": round(dsr, 4), "dsr_boot": round(dsr_boot, 4),
                  "coins": len(by_coin), "top_coin_share": round(top, 3), "gates": g})
        h["_tr"] = tr
        hyps[hyp] = h

    # the choices are frozen here; only now is the sealed period opened
    choices = {k: v.get("chosen") for k, v in hyps.items()}
    out.mkdir(parents=True, exist_ok=True)
    (out / "choices.json").write_text(json.dumps({"frozen": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "choices": choices}, indent=1))
    confirmed = []
    for hyp, h in hyps.items():
        tr = h.pop("_tr", None)
        if tr is None:
            continue
        sF = summary(in_rows(tr, F_rows), F_rows)
        h["sealed"] = sF
        h["gates"]["G6"] = sF["n"] > 0 and sF["mean_bp"] > 0
        h["confirmed"] = all(h["gates"].values())
        if h["confirmed"]:
            confirmed.append(hyp)
    rep = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "data": {"coins": len(p.pairs), "hours": T, "from": int(p.t[0]), "to": int(p.t[-1]),
                 "periods": {k: [int(p.t[a]), int(p.t[min(b, T - 1)])] for k, (a, b) in per.items()},
                 "buckets_usd_day": {k: v for k, v in BUCKETS}},
        "search": {"tests": n_trials, "configs": len(cfgs), "best_t": round(real_max, 3)},
        "null": {"sr_mean": round(null_sr_mean, 4), "sr_var": round(null_sr_var, 6), "sr_max_mean": round(null_sr_max, 4), "markets": int(len(null_max)), "q95_best_t": round(q95, 3), "median_best_t": round(float(np.median(null_max)), 3) if len(null_max) else None,
                 "real_beats_share": round(float(np.mean(null_max < real_max)), 3) if len(null_max) else None},
        "calibration": {"planted": PLANT.key, "power_by_bp": {str(k): round(v, 2) for k, v in power.items()}, "markets_each": PLANT_EACH},
        "hypotheses": hyps, "confirmed": confirmed, "seconds": round(time.time() - t0),
    }
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=float))
    (out / "REPORT.md").write_text(markdown(rep))
    return rep


def _fmt(s: dict | None) -> str:
    if not s:
        return "–"
    return f"{s['n']} / {s['per_day']} / {s['mean_bp']:+.1f} / {s['t']:.2f}"


def markdown(rep: dict) -> str:
    d = rep["data"]
    day = lambda ms: time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))  # noqa: E731
    lines = [
        "# Market-wide event lab — report", "",
        f"Updated {rep['created']}. Data: {d['coins']} coins, {day(d['from'])} → {day(d['to'])} (1h). Research only: nothing here trades.",
        f"Periods: search {day(d['periods']['search'][0])} → {day(d['periods']['search'][1])}, validation → {day(d['periods']['validation'][1])}, "
        f"sealed → {day(d['periods']['sealed'][1])} (opened after the choices, `choices.json`).", "",
        f"**Luck control:** the whole search ({rep['search']['tests']} tests) on {rep['null']['markets']} null markets: best t median "
        f"{rep['null']['median_best_t']}, 95th percentile **{rep['null']['q95_best_t']}**; the real search's best t {rep['search']['best_t']}.",
        f"**Calibration** (edge planted after `{rep['calibration']['planted']}`): found in "
        + ", ".join(f"{int(float(k))} bp → {v:.0%}" for k, v in rep["calibration"]["power_by_bp"].items()) + " of markets.", "",
        "| Hypothesis | Chosen (search) | Search: trades / per day / net bp / t | Validation | Validation ×1.5 costs | Sealed | SPA p | DSR | Coins / top share | Gates | Confirmed |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for hyp, h in rep["hypotheses"].items():
        ch = h.get("chosen")
        cfg = ", ".join(f"{k} {v}" for k, v in (ch or {}).get("config", {}).items()) + (f" · {ch['group']}" if ch else "")
        g = h.get("gates") or {}
        gates = " ".join(f"{k}{'✓' if v else '✗'}" for k, v in g.items())
        lines.append(f"| {hyp} — {h['title']} | {cfg or '–'} | {_fmt(h.get('search'))} | {_fmt(h.get('validation'))} | "
                     f"{_fmt(h.get('validation_stress'))} | {_fmt(h.get('sealed'))} | {(h.get('spa') or {}).get('p', '–')} | {h.get('dsr', '–')} | "
                     f"{h.get('coins', '–')} / {h.get('top_coin_share', '–')} | {gates} | {'**yes**' if h.get('confirmed') else 'no'} |")
    lines += ["", f"Confirmed: {', '.join(rep['confirmed']) if rep['confirmed'] else '**none**'}.",
              "Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.",
              "Registration and gates: `research/intraday/hypotheses.json`."]
    return "\n".join(lines) + "\n"

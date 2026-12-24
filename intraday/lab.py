"""Event lab: the registered protocol (research/intraday/hypotheses.json) on real Bybit data.

  search      every configuration × group on the search period (day-clustered t of net bp)
  null        the same whole search on null markets (signs of hourly returns flipped at random, one
              sign per hour for all coins): the distribution of the search's best t under "no edge"
  calibration null markets with a known edge planted after one pre-chosen signal: how often the
              registered rule clears the search threshold (G1 power)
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
from intraday.panel import BUCKETS, H, Panel, flipped

log = logging.getLogger("intraday.lab")

PERIOD_H = 120 * 24
MIN_TRADES = 60
GROUPS = ("all", "A", "B", "C")
PLANT = E.Config("REV", (("hold_h", 2), ("regime", "none"), ("window_h", 720), ("z0", 3.0)))
PLANT_BP = (0.0, 10.0, 20.0, 30.0, 60.0, 100.0)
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


def join_trades(*windows: E.Trades) -> E.Trades:
    return E.Trades(*(np.concatenate([getattr(tr, name) for tr in windows]) for name in E.FIELDS))


def score(cfg: E.Config, tr: E.Trades, rows: tuple[int, int], keep_daily: bool = False) -> list[dict]:
    scores = []
    for g in GROUPS:
        sub = group(tr, g)
        net = sub.net
        d = S.daily(net, sub.t, rows)
        row = {"key": cfg.key, "hyp": cfg.hyp, "group": g, "n": len(sub),
               "mean_bp": float(net.mean()) if len(sub) else 0.0,
               "t": S.t_day(d) if len(sub) >= MIN_TRADES else 0.0, "sr": S.sharpe(d)}
        if keep_daily:
            row["daily"] = d
        scores.append(row)
    return scores


def best_t(tests: list[dict]) -> float:
    return max((x["t"] for x in tests if x["n"] >= MIN_TRADES and x["mean_bp"] > 0), default=0.0)


def planted_scores(tr: E.Trades, rows: tuple[int, int]) -> dict:
    """Perturb the P&L of the frozen all-liquidity rule at the original event times."""
    net = tr.net
    daily_net = S.daily(net, tr.t, rows)
    daily_trades = S.daily(np.ones(len(tr)), tr.t, rows)
    mean = float(net.mean()) if len(tr) else None
    return {
        "trades": len(tr), "mean_without_plant_bp": mean,
        "t_by_bp": {
            str(bp): S.t_day(daily_net + bp * daily_trades)
            if len(tr) >= MIN_TRADES and mean + bp > 0 else None for bp in PLANT_BP
        },
    }


def _null(seed: int) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        q = flipped(_P, seed)
        f = E.features(q, base=_F)
        if seed > 10_000:
            return {"seed": seed, "plant": planted_scores(E.simulate(PLANT, f, q, _ROWS), _ROWS)}

        tests = [row for cfg in _CFGS for row in score(cfg, E.simulate(cfg, f, q, _ROWS), _ROWS)]
        srs = np.array([x["sr"] for x in tests if x["n"] >= MIN_TRADES])
        return {"seed": seed, "max": best_t(tests), "sr_max": float(srs.max()) if len(srs) else 0.0,
                "sr_n": int(len(srs)), "sr_sum": float(srs.sum()), "sr_sq": float((srs ** 2).sum())}


def calibration(results: list[dict], threshold: float) -> dict:
    samples = [{"seed": r["seed"], **r["plant"]} for r in results if "plant" in r]
    hits = {
        str(bp): sum(t is not None and t > threshold
                     for t in (sample["t_by_bp"][str(bp)] for sample in samples)) for bp in PLANT_BP
    }
    return {
        "gate": "G1", "planted": PLANT.key, "group": "all", "markets_each": len(samples),
        "detected_by_bp": hits, "power_by_bp": {bp: n / len(samples) for bp, n in hits.items()},
        "eligible_markets": sum(sample["trades"] >= MIN_TRADES for sample in samples), "samples": samples,
    }


def run(p: Panel, out: Path, nulls: int = 200, workers: int = 0, cfgs: list[E.Config] | None = None) -> dict:
    global _P, _F, _CFGS, _ROWS
    t0 = time.time()
    reg = E.registry()
    cfgs = cfgs or E.configs(reg)
    T = len(p.t)
    per = periods(T)
    if per["search"][1] - per["search"][0] < 180 * 24:
        raise RuntimeError("history too short for the registered periods")
    S_rows, V_rows, F_rows = per["search"], per["validation"], per["sealed"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        f = E.features(p)
        all_tr, tests = {}, []
        for cfg in cfgs:
            training = E.simulate(cfg, f, p, S_rows)
            tests.extend(score(cfg, training, S_rows, keep_daily=True))
            validation = E.simulate(cfg, f, p, V_rows)
            all_tr[cfg.key] = join_trades(training, validation)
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
    cal = calibration(res, q95)
    log.info("null: %d markets, 95th pct of best t %.2f; G1 power %s (%.0f s)",
             len(null_max), q95, cal["power_by_bp"], time.time() - t0)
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
        selected = next(i for i, x in enumerate(mine) if x is ch)
        spa = S.spa(np.vstack([x["daily"] for x in mine]), B=2000, selected=selected)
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
            "G3": spa.get("p_selected", 1.0) <= 0.05,
            "G4": dsr >= 0.95 and dsr_boot >= 0.95,
            "G5": len(by_coin) >= 20 and top <= 0.25,
        }
        h.update({"chosen": {"config": cfg.p, "key": cfg.key, "group": ch["group"]},
                  "search": summary(trS, S_rows), "search_stress": summary(trS, S_rows, 1.5),
                  "validation": sV, "validation_stress": sVs, "spa": spa, "dsr": round(dsr, 4), "dsr_boot": round(dsr_boot, 4),
                  "coins": len(by_coin), "top_coin_share": round(top, 3), "gates": g})
        hyps[hyp] = h

    # the choices are frozen here; only now is the sealed period opened
    choices = {k: v.get("chosen") for k, v in hyps.items()}
    out.mkdir(parents=True, exist_ok=True)
    (out / "choices.json").write_text(json.dumps({"frozen": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "choices": choices}, indent=1))
    confirmed, sealed = [], {}
    by_key = {cfg.key: cfg for cfg in cfgs}
    for hyp, h in hyps.items():
        ch = h.get("chosen")
        if ch is None:
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            trades = E.simulate(by_key[ch["key"]], f, p, F_rows)
        tr = group(trades, ch["group"])
        sealed[ch["key"], ch["group"]] = tr
        sF = summary(tr, F_rows)
        h["sealed"] = sF
        h["gates"]["G6"] = sF["n"] > 0 and sF["mean_bp"] > 0
        h["confirmed"] = all(h["gates"].values())
        if h["confirmed"]:
            confirmed.append(hyp)
    rep = {
        "execution_windows": "flat-purged-v1",
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "data": {"coins": len(p.pairs), "hours": T, "from": int(p.t[0]), "to": int(p.t[-1]),
                 "periods": {k: [int(p.t[a]), int(p.t[b]) if b < T else int(p.t[-1]) + H] for k, (a, b) in per.items()},
                 "buckets_usd_day": {k: v for k, v in BUCKETS}},
        "search": {"tests": n_trials, "configs": len(cfgs), "best_t": round(real_max, 3)},
        "null": {"sr_mean": round(null_sr_mean, 4), "sr_var": round(null_sr_var, 6), "sr_max_mean": round(null_sr_max, 4), "markets": int(len(null_max)), "q95_best_t": round(q95, 3), "median_best_t": round(float(np.median(null_max)), 3) if len(null_max) else None,
                 "real_beats_share": round(float(np.mean(null_max < real_max)), 3) if len(null_max) else None},
        "calibration": cal,
        "hypotheses": hyps, "confirmed": confirmed, "seconds": round(time.time() - t0),
    }
    rep["data"]["coverage"] = {"premium": int(np.isfinite(p.prem).any(axis=0).sum()), "oi": int(np.isfinite(p.oi).any(axis=0).sum()),
                               "funding": int((p.fund != 0).any(axis=0).sum())}
    (out / "report.json").write_text(json.dumps(rep, indent=1, default=float))
    (out / "REPORT.md").write_text(markdown(rep))
    (out / "export.json").write_text(json.dumps(export(p, cfgs, all_tr, sealed, tests, per, rep), separators=(",", ":"), default=float))
    return rep


# --------------------------------------------------------------------------- control room export
HYP_RU = {"REV": "Разворот после движения сильнее BTC", "MOM": "Продолжение движения сильнее BTC",
          "PREM": "Крайняя премия к индексу", "FUND": "Фандинг против толпы после разворота цены",
          "OI": "Цена × открытый интерес"}
GROUP_RU = {"all": "все монеты", "A": "A · ≥ $50 млн/день", "B": "B · $10–50 млн", "C": "C · $2–10 млн"}
DETAIL_TOP = 5
TRADES_MAX = 3000


def vid_of(key: str, g: str) -> str:
    import hashlib
    return "ev-" + hashlib.sha1(f"{key}|{g}".encode()).hexdigest()[:10]


def label(cfg: E.Config, g: str) -> str:
    q, parts = cfg.p, [HYP_RU.get(cfg.hyp, cfg.hyp)]
    if "z0" in q:
        parts.append(f"порог {q['z0']}σ")
    if "pct" in q:
        parts.append(f"фандинг выше {q['pct']}-го процентиля")
    if "branch" in q:
        parts.append("продолжение" if q["branch"] == "momentum" else "исчерпание")
    if "window_h" in q:
        parts.append(f"окно {q['window_h'] // 24} дн")
    parts.append(f"держать {q['hold_h']} ч")
    if q.get("regime") == "btc_calm":
        parts.append("BTC спокоен")
    return " · ".join(parts) + f" · {GROUP_RU.get(g, g)}"


def export(p: Panel, cfgs: list[E.Config], all_tr: dict, sealed: dict, tests: list[dict], per: dict, rep: dict) -> dict:
    """Everything the control room shows: every variant (search + validation figures) and the details
    (daily curve, per-coin figures, trades) of the chosen and the best variants of each hypothesis."""
    by_key = {c.key: c for c in cfgs}
    S_rows, V_rows = per["search"], per["validation"]
    chosen = {(h.get("chosen") or {}).get("key", "") + "|" + (h.get("chosen") or {}).get("group", "")
              for h in rep["hypotheses"].values() if h.get("chosen")}
    variants = []
    for x in tests:
        cfg = by_key[x["key"]]
        tr = group(all_tr[cfg.key], x["group"])
        sS, sV = summary(in_rows(tr, S_rows), S_rows), summary(in_rows(tr, V_rows), V_rows)
        sVs = summary(in_rows(tr, V_rows), V_rows, stress=1.5)
        variants.append({"vid": vid_of(cfg.key, x["group"]), "hyp": cfg.hyp, "group": x["group"], "params": cfg.p, "key": cfg.key,
                         "label": label(cfg, x["group"]), "search": sS, "validation": sV, "validation_stress_bp": sVs["mean_bp"],
                         "chosen": f"{cfg.key}|{x['group']}" in chosen})
    pick = set()
    for hyp in rep["hypotheses"]:
        mine = [v for v in variants if v["hyp"] == hyp and v["search"]["n"] >= 20]
        mine.sort(key=lambda v: (v["search"]["t"], v["search"]["mean_bp"]), reverse=True)
        pick |= {v["vid"] for v in mine[:DETAIL_TOP]}
    pick |= {v["vid"] for v in variants if v["chosen"]}
    details = {}
    for v in variants:
        if v["vid"] not in pick:
            continue
        v["detail"] = True
        tr = group(all_tr[v["key"]], v["group"])
        final = sealed.get((v["key"], v["group"]))
        visible_periods = {key: rows for key, rows in per.items() if key != "sealed" or final is not None}
        details[v["vid"]] = detail(p, join_trades(tr, final) if final is not None else tr, visible_periods)
    hyps = {k: {kk: vv for kk, vv in h.items() if kk != "spa"} | {"spa_p": (h.get("spa") or {}).get("p_selected"),
            "title_ru": HYP_RU.get(k, k), "vid": vid_of(h["chosen"]["key"], h["chosen"]["group"]) if h.get("chosen") else None}
            for k, h in rep["hypotheses"].items()}
    return {"created": rep["created"], "run_id": os.environ.get("GITHUB_RUN_ID", ""), "data": rep["data"], "search": rep["search"],
            "execution_windows": rep["execution_windows"], "null": rep["null"], "calibration": rep["calibration"], "confirmed": rep["confirmed"], "hypotheses": hyps,
            "variants": variants, "details": details,
            "costs": {"fee_bp_side": E.FEE_BP, "slippage_bp_side": dict(zip("ABC", E.SLIP_BP[:3].tolist(), strict=True)), "stress": 1.5}}


def detail(p: Panel, tr: E.Trades, per: dict) -> dict:
    T = max(end for _, end in per.values())
    d = S.daily(tr.net, tr.t, (0, T))
    cum = np.cumsum(d)
    day0 = int(p.t[0])
    curve = [[day0 + i * 86_400_000, round(float(v), 1)] for i, v in enumerate(cum)]
    periods = {k: summary(in_rows(tr, rows), rows) | {"stress_bp": summary(in_rows(tr, rows), rows, 1.5)["mean_bp"]}
               for k, rows in per.items()}
    coins = []
    js = np.unique(tr.j)
    ys, s2 = [], []
    for j in js:
        m = tr.j == j
        net = tr.net[m]
        ys.append(float(net.mean()))
        s2.append(float(net.var(ddof=1) / len(net)) if len(net) > 1 else 1e6)
        coins.append([p.pairs[int(j)], int(m.sum()), round(float(net.mean()), 1), round(float(net.sum()), 1), round(float((net > 0).mean()), 3)])
    if coins:
        post, _, _ = S.shrink(np.array(ys), np.array(s2))
        for row, v in zip(coins, post.tolist(), strict=True):
            row.append(round(float(v), 1))
    coins.sort(key=lambda r: -r[3])
    order = np.argsort(-tr.t)[:TRADES_MAX]
    sub = tr.take(np.sort(order))
    local = {int(j): i for i, j in enumerate(np.unique(sub.j))}
    trades = [[int(p.t[t + 1]), int(p.t[min(e, T - 1)]), local[int(j)], int(sd), round(float(a), 8), round(float(b), 8), round(float(g), 1),
               round(float(c), 1), round(float(fu), 1), round(float(g - c - fu), 1), bool(st)]
              for t, e, j, sd, a, b, g, c, fu, st in zip(sub.t, sub.exit_t, sub.j, sub.side, sub.p0, sub.p1, sub.gross, sub.cost, sub.fund,
                                                         sub.stopped, strict=True)]
    return {"curve": curve, "periods": periods, "coins": coins, "pairs": [p.pairs[j] for j in sorted(local, key=local.get)],
            "trades": trades, "n_trades": int(len(tr)), "shown": len(trades), "from": int(p.t[0]), "to": int(p.t[T - 1])}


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
        f"sealed → {day(d['periods']['sealed'][1])} (chosen rules only, after writing `choices.json`).",
        "Each window starts flat and excludes signals whose scheduled exit reaches its right boundary.", "",
        f"**Luck control:** the whole search ({rep['search']['tests']} tests) on {rep['null']['markets']} null markets: best t median "
        f"{rep['null']['median_best_t']}, 95th percentile **{rep['null']['q95_best_t']}**; the real search's best t {rep['search']['best_t']}.",
        f"**G1 calibration**, fixed rule `{rep['calibration']['planted']}` (all liquidity groups combined): "
        f"{rep['calibration']['eligible_markets']}/{rep['calibration']['markets_each']} markets had enough trades. "
        "The planted rule itself cleared the search threshold in "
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
                     f"{_fmt(h.get('validation_stress'))} | {_fmt(h.get('sealed'))} | {(h.get('spa') or {}).get('p_selected', '–')} | {h.get('dsr', '–')} | "
                     f"{h.get('coins', '–')} / {h.get('top_coin_share', '–')} | {gates} | {'**yes**' if h.get('confirmed') else 'no'} |")
    lines += ["", f"Confirmed: {', '.join(rep['confirmed']) if rep['confirmed'] else '**none**'}.",
              "Net bp = per trade after taker fees 5.5 bp/side, slippage by liquidity bucket and funding. t = day-clustered.",
              "Registration and gates: `research/intraday/hypotheses.json`."]
    return "\n".join(lines) + "\n"

"""The market-wide grid's gates (research/search3/protocol.json `grid`) from `screener/grid.js` world outputs.

A world folder holds pnl.f32 (configs × days, bp of capital), ent.u16 (entries per day), meta.json (per configuration
trades and net bp per period), and for the real and planted worlds coin.f32 (configs × coins × 4 periods, net bp of
notional) and closes.f32 (coins × days). `summarize` reduces one world to what the merge needs; `finish` applies the
thresholds that come from the null worlds (G1, G4) and gives the verdict."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from intraday import stats as IS
from search3 import stats as S

PER = ("external", "search", "validation", "sealed")
MIN_TRADES = 60
DAY_MS = 86_400_000


def load(folder: Path) -> dict:
    meta = json.loads((folder / "meta.json").read_text())
    C, nd = len(meta["configs"]), meta["nd"]
    w = {"meta": meta, "pnl": np.fromfile(folder / "pnl.f32", dtype=np.float32).reshape(C, nd).astype(float),
         "ent": np.fromfile(folder / "ent.u16", dtype=np.uint16).reshape(C, nd)}
    if (folder / "coin.f32").exists():
        w["coin"] = np.fromfile(folder / "coin.f32", dtype=np.float32).reshape(C, meta["coins"], len(PER)).astype(float)
        w["closes"] = np.fromfile(folder / "closes.f32", dtype=np.float32).reshape(meta["coins"], nd).astype(float)
    return w


def nw_rows(X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Newey–West t and mean of every row (the same lag rule as stats.nw)."""
    n = X.shape[1]
    m = X.mean(axis=1)
    e = X - m[:, None]
    L = S.nw_lag(n)
    s = (e * e).sum(axis=1) / n
    for k in range(1, min(L, n - 1) + 1):
        s += 2 * (1 - k / (L + 1)) * (e[:, k:] * e[:, :-k]).sum(axis=1) / n
    se = np.sqrt(np.maximum(s, 0) / n)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(se > 0, m / se, 0.0)
    return t, m


def per_trade(meta: dict, cid: str, k: int, stress: bool = False) -> tuple[int, float]:
    s = meta["summary"][cid]
    n = int(s["n"][k])
    net = (s["net_stress"] if stress else s["net"])[k]
    return n, (float(net) / n if n else 0.0)


def search_stats(w: dict) -> dict:
    meta, pnl = w["meta"], w["pnl"]
    a, b = meta["periods"]["search"]
    t, m = nw_rows(pnl[:, a:b])
    sd = pnl[:, a:b].std(axis=1, ddof=1)
    sr = np.where(sd > 0, m / np.where(sd > 0, sd, 1), 0.0)
    ok = np.array([per_trade(meta, c, 1)[0] >= MIN_TRADES and per_trade(meta, c, 1)[1] > 0 and m[i] > 0
                   for i, c in enumerate(meta["configs"])])
    return {"t": t, "mean": m, "sr": sr, "ok": ok}


def summarize(folder: Path) -> dict:
    """One world → its summary: the best search t (all worlds); for real / planted worlds the chosen configuration and
    every gate that needs no null-world threshold."""
    w = load(folder)
    meta = w["meta"]
    st = search_stats(w)
    tt = np.where(st["ok"], st["t"], -np.inf)
    best = int(np.argmax(tt)) if np.isfinite(tt.max()) else None
    sr = st["sr"]
    out = {"sr_all": {"n": int(len(sr)), "sum": float(sr.sum()), "sq": float(sr @ sr)}, "world": meta["world"], "kind": meta["kind"], "bp": meta.get("bp", 0), "seed": meta.get("seed", 0),
           "max_t": float(tt[best]) if best is not None else 0.0,
           "sr": {"n": int(st["ok"].sum()), "sum": float(st["sr"][st["ok"]].sum()), "sq": float((st["sr"][st["ok"]] ** 2).sum()),
                  "max": float(st["sr"][st["ok"]].max()) if st["ok"].any() else 0.0},
           "planted": meta.get("planted"), "seconds": meta.get("seconds")}
    if meta["kind"] == "null" or best is None:
        out["chosen"] = None if best is None else meta["configs"][best]
        return out
    out.update(gates_local(w, best, st))
    return out


def gates_local(w: dict, c: int, st: dict) -> dict:
    meta, pnl = w["meta"], w["pnl"]
    cid = meta["configs"][c]
    P = meta["periods"]
    sa, sb = P["search"]
    va, vb = P["validation"]
    fa, fb = P["sealed"]
    ea, eb = P["external"]
    day0 = meta["day0"]
    dms = lambda a, b: [int((day0 + d) * DAY_MS) for d in range(a, b)]  # noqa: E731

    val = S.nw(pnl[c, va:vb])
    nv, mv = per_trade(meta, cid, 2)
    _, mvs = per_trade(meta, cid, 2, stress=True)
    g2 = val["t"] >= 2 and mv > 0 and mvs > 0
    spa = IS.spa(pnl[:, sa:sb], B=2000, selected=c)
    spa["p_blocks"] = IS.blocked_max_p(pnl[:, sa:sb], c)
    g3 = max(spa["p"], spa.get("p_selected", 1.0), spa["p_blocks"]) <= 0.05
    coin = w["coin"][c]                                   # coins × periods
    sv = coin[:, 1] + coin[:, 2]
    tot = float(sv.sum())
    active = int((np.abs(sv) > 1e-9).sum())
    top = float(sv.max() / tot) if tot > 0 else 1.0
    labels = S.coin_clusters(w["closes"], (sa, sb))
    res_s = S.residuals(coin[:, 1], labels, pnl[c, sa:sb], dms(sa, sb))
    res_v = S.residuals(coin[:, 2], labels, pnl[c, va:vb], dms(va, vb))
    g5 = active >= 20 and top <= 0.25 and all(r["without_cluster"] > 0 and r["without_month"] > 0 for r in (res_s, res_v))
    res_f = S.residuals(coin[:, 3], labels, pnl[c, fa:fb], dms(fa, fb))
    nf, mf = per_trade(meta, cid, 3)
    g6 = res_f["total"] > 0 and res_f["without_cluster"] > 0 and res_f["without_month"] > 0
    ne, me = per_trade(meta, cid, 0)
    ext_pnl = float(pnl[c, ea:eb].sum()) if eb > ea else 0.0
    g7 = ne >= 60 and ext_pnl > 0
    dsv = pnl[c, sa:vb]
    m, s = dsv.mean(), dsv.std()
    return {
        "chosen": cid, "chosen_t": float(st["t"][c]),
        "search": {"trades": per_trade(meta, cid, 1)[0], "bp_per_trade": round(per_trade(meta, cid, 1)[1], 2), "t": round(float(st["t"][c]), 3),
                   "pnl_bp": round(float(pnl[c, sa:sb].sum()), 2)},
        "validation": {"trades": nv, "bp_per_trade": round(mv, 2), "bp_per_trade_stress": round(mvs, 2), "t": round(val["t"], 3),
                       "pnl_bp": round(float(pnl[c, va:vb].sum()), 2)},
        "sealed": {"trades": nf, "bp_per_trade": round(mf, 2), "pnl_bp": round(res_f["total"], 2), "residuals": res_f},
        "external": {"trades": ne, "bp_per_trade": round(me, 2), "pnl_bp": round(ext_pnl, 2)},
        "spa": {k: round(float(v), 4) for k, v in spa.items()},
        "breadth": {"coins": active, "top_coin_share": round(top, 3), "search": res_s, "validation": res_v},
        "dsr_in": {"sr": float(m / s) if s > 0 else 0.0, "T": int(len(dsv)), "g3": float(np.mean((dsv - m) ** 3) / s ** 3) if s > 0 else 0.0,
                   "g4": float(np.mean((dsv - m) ** 4) / s ** 4) if s > 0 else 3.0, "series": [round(float(x), 4) for x in dsv]},
        "gates_local": {"G2": bool(g2), "G3": bool(g3), "G5": bool(g5), "G6": bool(g6), "G7": bool(g7)},
        "entries_per_day": {k: round(float(w["ent"][c, P[k][0]:P[k][1]].sum()) / max(P[k][1] - P[k][0], 1), 2) for k in PER},
    }


def null_thresholds(summaries: list[dict], n_trials: int) -> dict:
    nl = [s for s in summaries if s["kind"] == "null"]
    mx = np.array([s["max_t"] for s in nl])
    sn = sum(s["sr"]["n"] for s in nl)
    sr_mean = sum(s["sr"]["sum"] for s in nl) / sn if sn else 0.0
    sr_var = (sum(s["sr"]["sq"] for s in nl) / sn - sr_mean ** 2) if sn > 1 else 0.0
    all_stats = [s["sr_all"] for s in nl if "sr_all" in s]
    n_all = sum(x["n"] for x in all_stats)
    mean_all = sum(x["sum"] for x in all_stats) / n_all if n_all else 0.0
    var_all = max(0.0, sum(x["sq"] for x in all_stats) / n_all - mean_all ** 2) if n_all else 0.0
    return {"all_sharpes": n_all, "all_worlds": len(all_stats), "sr_mean_all": mean_all, "sr_var_all": var_all,
            "worlds": len(nl), "q95_best_t": float(np.quantile(mx, 0.95)) if len(mx) else math.inf,
            "median_best_t": float(np.median(mx)) if len(mx) else None, "sr_mean": sr_mean, "sr_var": sr_var,
            "sr_max_mean": float(np.mean([s["sr"]["max"] for s in nl])) if nl else 0.0, "n_trials": n_trials, "max_t": mx.tolist()}


def finish(s: dict, null: dict) -> dict:
    """G1 and G4 from the null worlds; the verdict."""
    if not s.get("gates_local"):
        return s | {"gates": {"G1": False}, "confirmed": False}
    d = np.array(s["dsr_in"]["series"])
    dsr = IS.dsr(d, null["n_trials"], null["sr_var"], sr_mean=null["sr_mean"])
    dsr_b = IS.dsr(d, null["n_trials"], 0.0, sr0=null["sr_max_mean"])
    dsr_all = IS.dsr(d, null["n_trials"], null["sr_var_all"], sr_mean=null["sr_mean_all"])
    complete_null = null["worlds"] > 0 and null["all_worlds"] == null["worlds"] and null["all_sharpes"] == null["worlds"] * null["n_trials"]
    g = {"G1": bool(s["chosen_t"] > null["q95_best_t"]), **{k: s["gates_local"][k] for k in ("G2", "G3")},
         "G4": bool(complete_null and min(dsr, dsr_b, dsr_all) >= 0.95), **{k: s["gates_local"][k] for k in ("G5", "G6", "G7")}}
    return s | {"dsr": round(dsr, 4), "dsr_boot": round(dsr_b, 4), "dsr_all": round(dsr_all, 4), "gates": g, "confirmed": all(g.values())}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (round(max(0.0, c - h), 3), round(min(1.0, c + h), 3))


def calibration(summaries: list[dict], null: dict, planted_id: str) -> dict:
    out = {}
    for bp in sorted({s["bp"] for s in summaries if s["kind"] == "plant"}):
        rows = [finish(s, null) for s in summaries if s["kind"] == "plant" and s["bp"] == bp]
        k = sum(r["confirmed"] for r in rows)
        real_bp = [r["planted"]["mean_net_bp"] for r in rows if r.get("planted")]
        out[str(bp)] = {"worlds": len(rows), "confirmed": k, "power": round(k / len(rows), 3) if rows else None, "ci95": wilson(k, len(rows)),
                        "g1": round(float(np.mean([r["gates"]["G1"] for r in rows])), 3) if rows else None,
                        "chosen_is_planted": round(float(np.mean([r.get("chosen") == planted_id for r in rows])), 3) if rows else None,
                        "realized_net_bp": round(float(np.mean(real_bp)), 2) if real_bp else None}
    return out


def config_rows(w: dict, labels: dict[str, dict]) -> list[dict]:
    """Every configuration's search / validation figures for the control room (sealed and external only for the chosen)."""
    meta, pnl = w["meta"], w["pnl"]
    st = search_stats(w)
    va, vb = meta["periods"]["validation"]
    tv, _ = nw_rows(pnl[:, va:vb])
    P = meta["periods"]
    rows = []
    for i, c in enumerate(meta["configs"]):
        ns, ms = per_trade(meta, c, 1)
        nv, mv = per_trade(meta, c, 2)
        _, mvs = per_trade(meta, c, 2, True)
        lb = labels.get(c, {})
        rows.append({"id": c, "label": lb.get("label", c), "group": lb.get("group"), "rule": lb.get("rule"), "tf": lb.get("tf"),
                     "mask": lb.get("mask"), "exit": lb.get("exit"),
                     "search": {"n": ns, "bp": round(ms, 2), "t": round(float(st["t"][i]), 3),
                                "per_day": round(ns / max(P["search"][1] - P["search"][0], 1), 2)},
                     "validation": {"n": nv, "bp": round(mv, 2), "t": round(float(tv[i]), 3), "stress_bp": round(mvs, 2)},
                     "eligible": bool(st["ok"][i])})
    return rows

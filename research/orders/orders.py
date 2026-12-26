"""«Порядки преимущества» – research only (owner, 15.12.2026; protocol research/orders/PROTOCOL.md, written before the run).

Four questions the project had no answer to, each measured out of sample and nothing of it trades:
  1. second order – does a recipe's edge persist, fade or come back from quarter to quarter, and can its own history say so;
  2. third order  – do its neighbours (the other recipes on the same coin, the same family = strategy × timeframe) add to that;
  3. repeated looks – how often the shadow pipeline's nomination rule (checked after every trade) fires on luck alone;
  4. the demo roster as a portfolio – shared profit, links on bad days, simultaneous losing weeks and quarters.
And the decisive blind test: a forecast frozen now (forecast-2026-12-15.json) is compared with the shadow book's forward
record after 30 / 90 days.

    python3 research/orders/orders.py [pool-all.json] [scorecard.json] [shadow state.json] [out dir]
"""
from __future__ import annotations

import json
import math
import sys
import zlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FROZEN_AT = "2026-12-15T00:00:00Z"          # the shadow book's group D freeze hour = the forecast's hour
FORECAST = "forecast-2026-12-15.json"
PICKS, PER_COIN, MIN_TRAIN, MIN_ROWS = 25, 3, 6, 200
OWN, ALL = ["y4", "last", "share"], ["y4", "last", "share", "coin", "fam"]
SEED = 20261215


# ---------------------------------------------------------------- small statistics
def rank01(x: np.ndarray) -> np.ndarray:
    """Average ranks scaled to 0…1 (ties share their rank); NaN → 0.5 (no information)."""
    x = np.asarray(x, float)
    out = np.full(len(x), 0.5)
    ok = ~np.isnan(x)
    if ok.sum() < 2:
        return out
    v = x[ok]
    order = v.argsort(kind="mergesort")
    r = np.empty(len(v))
    r[order] = np.arange(len(v))
    # average ties
    sv = v[order]
    i = 0
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        if j > i:
            r[order[i:j + 1]] = (i + j) / 2
        i = j + 1
    out[ok] = r / (len(v) - 1)
    return out


def spearman(x, y) -> float:
    a, b = rank01(np.asarray(x, float)), rank01(np.asarray(y, float))
    if a.std() == 0 or b.std() == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def tstat(v) -> float | None:
    v = np.asarray([x for x in v if x is not None and np.isfinite(x)], float)
    if len(v) < 3 or v.std(ddof=1) == 0:
        return None
    return float(v.mean() / v.std(ddof=1) * math.sqrt(len(v)))


def logit_fit(X: np.ndarray, y: np.ndarray, ridge: float = 1e-2) -> np.ndarray:
    """Logistic regression by Newton steps with a small ridge on the slopes (not the intercept)."""
    A = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(A.shape[1])
    R = np.eye(A.shape[1]) * ridge
    R[0, 0] = 0.0
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(A @ w, -30, 30)))
        g = A.T @ (p - y) + R @ w
        H = (A * (p * (1 - p))[:, None]).T @ A + R
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def logit_predict(w: np.ndarray, X: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(w[0] + X @ w[1:], -30, 30)))


def comp(rets) -> float:
    g = 1.0
    for r in rets:
        g *= 1 + r / 100
    return 100 * (g - 1)


def r2(x, k=2):
    return None if x is None or not np.isfinite(x) else round(float(x), k)


# ---------------------------------------------------------------- archive (questions 1, 2, 5)
def load_pool(path: Path):
    doc = json.loads(path.read_text())
    Q, meta = {}, {}
    for r in doc["rows"]:
        bl = {b[0][:7]: float(b[1]) for b in r.get("blocks") or [] if len(b) >= 5 and not b[4]}
        if not bl:
            continue
        k = (r["id"], r["pair"])
        Q[k] = bl
        meta[k] = {"strategy": r["strategy"], "tf": r["timeframe"], "coin": r["pair"].split("/")[0]}
    months = sorted({m for v in Q.values() for m in v})
    return doc.get("end"), Q, meta, months


def boundary(Q, meta, months, t):
    """Features of every recipe at the boundary before months[t] (t == len(months): «now», no target).
    Uses only blocks before the boundary; neighbours exclude the recipe itself."""
    last = months[t - 1]
    prev = months[t - 2] if t >= 2 else None
    target = months[t] if t < len(months) else None
    coin_last, fam_last, fam_pair = defaultdict(list), defaultdict(list), defaultdict(list)
    for k, v in Q.items():
        if last in v:
            m = meta[k]
            coin_last[m["coin"]].append(v[last])
            fam_last[(m["strategy"], m["tf"])].append(v[last])
            if prev in v:
                fam_pair[(m["strategy"], m["tf"])].append((v[prev] > 0, v[last] > 0))
    rows = []
    for k, v in Q.items():
        if last not in v or (target is not None and target not in v):
            continue
        hist = [v[m] for m in months[:t] if m in v]
        if len(hist) < 4:
            continue
        m = meta[k]
        c, f = coin_last[m["coin"]], fam_last[(m["strategy"], m["tf"])]
        last4, older = hist[-4:], hist[:-4]
        streak = 0
        for x in reversed(hist):
            if (x > 0) == (hist[-1] > 0):
                streak += 1
            else:
                break
        rows.append({
            "key": k, "coin": m["coin"], "family": f'{m["strategy"]} {m["tf"]}',
            "y4": comp(last4), "last": hist[-1], "share": sum(x > 0 for x in hist) / len(hist),
            "coin_f": (sum(c) - v[last]) / (len(c) - 1) if len(c) > 1 else math.nan,
            "fam_f": (sum(f) - v[last]) / (len(f) - 1) if len(f) > 1 else math.nan,
            "all4": all(x > 0 for x in last4),
            "blend": len(older) >= 2 and all(x > 0 for x in last4) and sum(x > 0 for x in older) / len(older) >= 0.6,
            "streak": streak if hist[-1] > 0 else -streak,
            "y": v[target] if target is not None else None,
        })
    return rows, fam_pair


def features(rows, names):
    cols = {"y4": "y4", "last": "last", "share": "share", "coin": "coin_f", "fam": "fam_f"}
    return np.column_stack([rank01(np.array([r[cols[n]] for r in rows], float)) - 0.5 for n in names])


def picks(rows, score, eligible=None) -> float | None:
    """Mean next-quarter return of the best PICKS by score, ≤ PER_COIN per coin."""
    idx = [i for i in np.argsort(-np.asarray(score), kind="mergesort") if eligible is None or eligible[i]]
    out, per = [], Counter()
    for i in idx:
        if per[rows[i]["coin"]] >= PER_COIN:
            continue
        per[rows[i]["coin"]] += 1
        out.append(rows[i]["y"])
        if len(out) >= PICKS:
            break
    return float(np.mean(out)) if len(out) >= 5 else None


def blend_pick(rows) -> float | None:
    return picks(rows, [r["y4"] for r in rows], [r["blend"] for r in rows])


def walk_forward(Q, meta, months, coin_half=None):
    """Out of sample in time: at boundary t the models learn only from boundaries before t. coin_half=h → learn on coins of
    half h, judge the picks on the other half."""
    data = []
    for t in range(1, len(months)):
        rows, _ = boundary(Q, meta, months, t)
        if len(rows) >= MIN_ROWS:
            data.append((months[t], rows, features(rows, ALL)))
    half = lambda c: zlib.crc32(c.encode()) % 2  # noqa: E731
    out = []
    for i, (date, rows, X) in enumerate(data):
        if i < MIN_TRAIN:
            continue
        tr_rows = [(r, x) for _, rr, XX in data[:i] for r, x in zip(rr, XX, strict=True)
                   if coin_half is None or half(r["coin"]) == coin_half]
        Xt = np.array([x for _, x in tr_rows])
        yt = np.array([r["y"] > 0 for r, _ in tr_rows], float)
        w2, w3 = logit_fit(Xt[:, :3], yt), logit_fit(Xt, yt)
        if coin_half is not None:
            keep = [j for j, r in enumerate(rows) if half(r["coin"]) != coin_half]
            rows, X = [rows[j] for j in keep], X[keep]
        y = np.array([r["y"] for r in rows])
        p2, p3 = logit_predict(w2, X[:, :3]), logit_predict(w3, X)
        base = float(yt.mean())
        pos = (y > 0).astype(float)
        out.append({
            "date": date, "n": len(rows), "base_rate": r2(base, 3), "pos_rate": r2(pos.mean(), 3),
            "ic_m2": r2(spearman(p2, y), 3), "ic_m3": r2(spearman(p3, y), 3),
            "brier_m3": r2(float(((p3 - pos) ** 2).mean()), 4), "brier_base": r2(float(((base - pos) ** 2).mean()), 4),
            "pick_m3": r2(picks(rows, p3)), "pick_m2": r2(picks(rows, p2)), "pick_blend": r2(blend_pick(rows)),
            "pick_all": r2(float(y.mean())),
        })
    return out


def dynamics(Q, meta, months):
    """Question 1 descriptive: by state at the boundary, how much more (or less) often the next quarter is positive than the
    boundary's own base rate (so a good or bad market for everyone does not count)."""
    states = {"держится": lambda r: r["last"] > 0 and r["y4"] > 0, "слабеет": lambda r: r["last"] <= 0 and r["y4"] > 0,
              "возвращается": lambda r: r["last"] > 0 and r["y4"] <= 0, "потеряно": lambda r: r["last"] <= 0 and r["y4"] <= 0}
    streaks = {"1 квартал в плюсе": 1, "2 подряд в плюсе": 2, "3 подряд в плюсе": 3, "4+ подряд в плюсе": 4,
               "1 квартал в минусе": -1, "2 подряд в минусе": -2, "3+ подряд в минусе": -3}
    lift = defaultdict(list)
    count = Counter()
    hits = Counter()
    for t in range(1, len(months)):
        rows, _ = boundary(Q, meta, months, t)
        if len(rows) < MIN_ROWS:
            continue
        base = float(np.mean([r["y"] > 0 for r in rows]))
        for name, f in states.items():
            sel = [r["y"] > 0 for r in rows if f(r)]
            if len(sel) >= 20:
                lift[name].append(float(np.mean(sel)) - base)
                count[name] += len(sel)
                hits[name] += sum(sel)
        for name, k in streaks.items():
            if k == 4:
                sel = [r["y"] > 0 for r in rows if r["streak"] >= 4]
            elif k == -3:
                sel = [r["y"] > 0 for r in rows if r["streak"] <= -3]
            else:
                sel = [r["y"] > 0 for r in rows if r["streak"] == k]
            if len(sel) >= 20:
                lift[name].append(float(np.mean(sel)) - base)
                count[name] += len(sel)
                hits[name] += sum(sel)

    def row(name):
        v = lift[name]
        return {"state": name, "lift": r2(100 * np.mean(v), 1) if v else None, "t": r2(tstat(v)),
                "better": sum(x > 0 for x in v), "boundaries": len(v), "cases": count[name],
                "p_next": r2(100 * hits[name] / count[name], 1) if count[name] else None}
    return {"states": [row(n) for n in states], "streaks": [row(n) for n in streaks]}


def neighbours(Q, meta, months):
    """Question 2: per boundary, the rank regression of the next quarter on own + neighbour features (+ the family's change
    in breadth); the mean coefficient and its t across boundaries. And the families / coins now."""
    coefs = defaultdict(list)
    for t in range(2, len(months)):
        rows, fam_pair = boundary(Q, meta, months, t)
        if len(rows) < MIN_ROWS:
            continue
        dfam = {}
        for f, pairs in fam_pair.items():
            if len(pairs) >= 8:
                dfam[f] = np.mean([b for _, b in pairs]) - np.mean([a for a, _ in pairs])
        X = features(rows, ALL)
        fd = rank01(np.array([dfam.get(tuple(r["family"].split(" ")), math.nan) for r in rows])) - 0.5
        X = np.column_stack([X, fd])
        y = rank01(np.array([r["y"] for r in rows])) - 0.5
        A = np.column_stack([np.ones(len(X)), (X - X.mean(0)) / np.where(X.std(0) > 0, X.std(0), 1)])
        b = np.linalg.lstsq(A, y / y.std(), rcond=None)[0]
        for name, v in zip(ALL + ["fam_change"], b[1:], strict=True):
            coefs[name].append(float(v))
    coef = {n: {"mean": r2(np.mean(v), 3), "t": r2(tstat(v)), "positive": sum(x > 0 for x in v), "boundaries": len(v)}
            for n, v in coefs.items()}
    # now: the last complete quarter against the one before
    t = len(months)
    last, prev = months[-1], months[-2]
    fam, coin = defaultdict(list), defaultdict(list)
    for k, v in Q.items():
        if last in v and prev in v:
            m = meta[k]
            fam[f'{m["strategy"]} {m["tf"]}'].append((v[prev], v[last]))
            coin[m["coin"]].append((v[prev], v[last]))

    def summ(name, pairs):
        bp, bl = np.mean([a > 0 for a, _ in pairs]), np.mean([b > 0 for _, b in pairs])
        d = bl - bp
        tone = "усиливается" if d >= 0.2 and bl >= 0.6 else "слабеет" if d <= -0.2 and bl <= 0.4 else "ровно"
        return {"name": name, "n": len(pairs), "breadth_prev": r2(100 * bp, 0), "breadth": r2(100 * bl, 0),
                "change": r2(100 * d, 0), "mean": r2(np.mean([b for _, b in pairs]), 1), "tone": tone}
    fams = sorted((summ(n, p) for n, p in fam.items() if len(p) >= 8), key=lambda r: -r["change"])
    coins = sorted((summ(n, p) for n, p in coin.items() if len(p) >= 3), key=lambda r: -r["change"])
    return {"coef": coef, "families": fams, "coins_up": [c for c in coins if c["tone"] == "усиливается"][:10],
            "coins_down": [c for c in coins[::-1] if c["tone"] == "слабеет"][:10], "quarter": last, "_t": t}


# ---------------------------------------------------------------- question 3: repeated looks
STRICT_ALPHA, STRICT_RHO = 0.2, 10.0     # the parallel strict list (protocol, addendum 15.12 before the first D record)
RULE = {"minTrades": 10, "minPf": 1.2, "minT": 1.5, "ddMult": 1.5, "histDd": 25.0, "histPf": 2.0}


def anytime_t(n: np.ndarray, rho: float = 10.0, alpha: float = 0.05) -> np.ndarray:
    """Robbins' normal-mixture boundary in t units, valid however often it is looked at (as src/aitrader/evidence.py)."""
    a = min(2 * alpha, 0.5)
    return np.sqrt((1 + rho / n) * np.log((n + rho) / (rho * a * a)))


def simulate(R: float, world: str, sims: int, horizon: int, rng: np.random.Generator, risk: float = 0.04):
    """Trade sequences for one target/stop ratio R. Returns per horizon the share nominated at the end, ever nominated,
    and ever nominated by the strict (anytime-valid) variant."""
    mean = {"без преимущества, с издержками": -0.05, "без преимущества": 0.0}.get(world)
    if mean is not None:
        p = (1 + mean) / (1 + R)
    else:
        pf = {"прибыль/убыток 1,5": 1.5, "прибыль/убыток 2,0": 2.0}[world]
        p = pf / (pf + R)
    win = rng.random((sims, horizon)) < p
    size = rng.lognormal(-0.045, 0.3, (sims, horizon))          # fills, slippage, early exits: mean ≈ 1
    out = np.where(win, R * size, -size)
    ret = risk * out                                          # trade return on the wallet
    eq = np.cumprod(1 + ret, axis=1)
    peak = np.maximum.accumulate(np.concatenate([np.ones((sims, 1)), eq], axis=1), axis=1)[:, 1:]
    dd = np.maximum.accumulate(1 - eq / peak, axis=1)
    gp = np.cumsum(np.where(ret > 0, ret * np.concatenate([np.ones((sims, 1)), eq[:, :-1]], axis=1), 0), axis=1)
    gl = np.cumsum(np.where(ret < 0, -ret * np.concatenate([np.ones((sims, 1)), eq[:, :-1]], axis=1), 0), axis=1)
    n = np.arange(1, horizon + 1)
    s1, s2 = np.cumsum(ret, axis=1), np.cumsum(ret * ret, axis=1)
    m = s1 / n
    var = np.where(n > 1, (s2 - n * m * m) / np.maximum(n - 1, 1), np.nan)
    t = np.where(var > 0, m / np.sqrt(var / n), 0.0)
    pf = np.where(gl > 0, gp / np.maximum(gl, 1e-12), np.where(gp > 0, 99.0, 0.0))
    need = max(RULE["minPf"], 0.5 * RULE["histPf"])
    base = (n >= RULE["minTrades"]) & (eq > 1) & (pf >= need) & (100 * dd <= RULE["ddMult"] * RULE["histDd"])
    ok = base & (t >= RULE["minT"])
    strict = base & (t >= anytime_t(n.astype(float)))
    mild = base & (t >= anytime_t(n.astype(float), STRICT_RHO, STRICT_ALPHA))
    res = {}
    for h in (20, 40, 60):
        res[h] = {"end": float(ok[:, h - 1].mean()), "ever": float(ok[:, :h].any(axis=1).mean()),
                  "strict_ever": float(strict[:, :h].any(axis=1).mean()), "list_ever": float(mild[:, :h].any(axis=1).mean())}
    return res


def sequential(shadow: dict | None, sims: int = 20000):
    rng = np.random.default_rng(SEED)
    worlds = ["без преимущества, с издержками", "без преимущества", "прибыль/убыток 1,5", "прибыль/убыток 2,0"]
    ratios = [1.0, 1.5, 2.0, 3.0]
    table = []
    for w in worlds:
        acc = defaultdict(lambda: defaultdict(list))
        for R in ratios:
            for h, v in simulate(R, w, sims, 60, rng).items():
                for k, x in v.items():
                    acc[h][k].append(x)
        for h in (20, 40, 60):
            table.append({"world": w, "trades": h, **{k: r2(100 * np.mean(v), 1) for k, v in acc[h].items()},
                          "by_ratio": {k: [r2(100 * x, 1) for x in v] for k, v in acc[h].items()}})
    cands = None
    empirical = {"status": "ждёт записи тени"}
    if shadow:
        rows = shadow.get("strategies") or []
        cands = sum(1 for r in rows if r.get("rule") and r.get("group") in ("A", "B", "D"))
        judged_c = [r for r in rows if r.get("group") == "D" and r.get("rule") and (r.get("fwd") or {}).get("n", 0) >= 10]
        judged_k = [r for r in rows if r.get("group") == "D" and not r.get("rule") and (r.get("fwd") or {}).get("n", 0) >= 10]
        if len(judged_c) >= 20 and len(judged_k) >= 20:
            pc = np.mean([r.get("status") == "выдвинут" for r in judged_c])
            pk = np.mean([r.get("status") == "контроль: прошёл бы по тени" for r in judged_k])
            empirical = {"status": "есть", "candidates": len(judged_c), "control": len(judged_k), "pass_candidates": r2(100 * pc, 1),
                         "pass_control": r2(100 * pk, 1), "not_history": r2(100 * min(1.0, pk / pc), 0) if pc > 0 else None}
        else:
            empirical = {"status": "ждёт записи тени", "candidates": len(judged_c), "control": len(judged_k)}
    strict = {"status": "ждёт записи тени", "alpha": STRICT_ALPHA, "rho": STRICT_RHO}
    if shadow:
        nom = [r for r in shadow.get("strategies") or [] if r.get("status") == "выдвинут"]
        ok = [r for r in nom if (r.get("t") or 0) >= float(anytime_t(np.array([max(1.0, (r.get("fwd") or {}).get("n", 0))]),
                                                                       STRICT_RHO, STRICT_ALPHA)[0])]
        strict = {"status": "есть" if nom else "выдвинутых пока нет", "alpha": STRICT_ALPHA, "rho": STRICT_RHO,
                  "nominated": len(nom), "strict": len(ok),
                  "list": [{"id": r["id"], "coin": r.get("coin") or r["pair"].split("/")[0], "tf": r.get("timeframe"),
                            "n": (r.get("fwd") or {}).get("n"), "t": r.get("t")} for r in ok][:50]}
    null40 = next(r for r in table if r["world"] == worlds[0] and r["trades"] == 40)
    expected = None
    if cands:
        expected = {"candidates": cands, "rate_ever_40": null40["ever"], "count": round(cands * null40["ever"] / 100),
                    "rate_end_40": null40["end"], "count_end": round(cands * null40["end"] / 100)}
    return {"rule": RULE, "ratios": ratios, "sims": sims, "table": table, "expected": expected, "empirical": empirical,
            "strict_now": strict}


# ---------------------------------------------------------------- question 4: the roster as a portfolio
def portfolio(card: dict):
    act = [s for s in card.get("strategies") or [] if s.get("role") == "active" and s.get("curve")]
    if len(act) < 3:
        return {"status": "нет данных"}
    D = 86400000
    end = min(int(s["curve"][-1][0]) for s in act)
    start = end - 365 * D
    names, R = [], []
    for s in act:
        eq = {int(a): float(b) for a, b in s["curve"]}
        days = list(range(start, end + D, D))
        if days[0] not in eq:
            continue
        v = np.array([eq.get(d, np.nan) for d in days])
        v = np.where(np.isnan(v), np.nan, v)
        # carry the last value over a missing day
        for i in range(1, len(v)):
            if np.isnan(v[i]):
                v[i] = v[i - 1]
        names.append(f'{s["coin"]} {s["timeframe"]}')
        R.append(v[1:] / v[:-1] - 1)
    R = np.array(R)
    n, T = R.shape
    C = np.corrcoef(R)
    off = C[~np.eye(n, dtype=bool)]
    book = R.mean(0)
    bad = book < 0
    Cb, Cg = np.corrcoef(R[:, bad]), np.corrcoef(R[:, ~bad])
    enb = n * n / float((C ** 2).sum())
    w = np.linalg.eigvalsh(C)
    pc1 = float(w.max() / n)
    # weeks (non-overlapping, 7 days)
    W = R[:, : (T // 7) * 7].reshape(n, -1, 7).sum(2)
    lose = (W < 0)
    k = math.ceil(n / 2)

    def pbinom_at_least(ps, k):
        dist = np.zeros(len(ps) + 1)
        dist[0] = 1.0
        for p in ps:
            dist[1:] = dist[1:] * (1 - p) + dist[:-1] * p
            dist[0] *= 1 - p
        return float(dist[k:].sum())
    w_obs = float((lose.sum(0) >= k).mean())
    w_exp = pbinom_at_least(lose.mean(1), k)
    nw, hits = W.shape[1], int((lose.sum(0) >= k).sum())
    w_p = pbinom_at_least([w_exp] * nw, hits)               # chance of at least this many such weeks if independent
    # most days a strategy is out of the market (return 0): the link that matters is on the days both hold a position
    both = []
    for i in range(n):
        for j in range(i + 1, n):
            m = (R[i] != 0) & (R[j] != 0)
            if m.sum() >= 20 and R[i, m].std() > 0 and R[j, m].std() > 0:
                both.append((names[i], names[j], int(m.sum()), float(np.corrcoef(R[i, m], R[j, m])[0, 1])))
    in_mkt = float(np.mean(R != 0))
    # quarters from the scorecard's 3-month blocks
    qb = defaultdict(dict)
    for s in act:
        for b in s.get("blocks") or []:
            if not b.get("partial"):
                qb[str(b["from"])[:7]][s["coin"]] = b["ret"]
    qs = [q for q in sorted(qb) if len(qb[q]) >= 4]
    q_obs = q_exp = None
    if len(qs) >= 4:
        lr = Counter()
        tot = Counter()
        for q in qs:
            for c, r in qb[q].items():
                tot[c] += 1
                lr[c] += r < 0
        obs, exp = [], []
        for q in qs:
            ps = [lr[c] / tot[c] for c in qb[q]]
            obs.append(sum(r < 0 for r in qb[q].values()) >= math.ceil(len(qb[q]) / 2))
            exp.append(pbinom_at_least(ps, math.ceil(len(qb[q]) / 2)))
        q_obs, q_exp = float(np.mean(obs)), float(np.mean(exp))
    pairs = sorted(((names[i], names[j], C[i, j], Cb[i, j]) for i in range(n) for j in range(i + 1, n)), key=lambda x: -x[3])
    mean_c, bad_c, good_c = float(off.mean()), float(Cb[~np.eye(n, dtype=bool)].mean()), float(Cg[~np.eye(n, dtype=bool)].mean())
    flags = []
    if enb < n / 2:
        flags.append("независимых ставок меньше половины состава")
    if bad_c >= 2 * max(good_c, 0.01):
        flags.append("в плохие дни связь вдвое сильнее обычной")
    if w_exp > 0 and w_obs >= 1.5 * w_exp:
        flags.append("одновременных убыточных недель в 1,5 раза больше ожидаемого")
    return {"status": "есть", "strategies": names, "days": int(T), "mean_corr": r2(mean_c, 3), "bad_corr": r2(bad_c, 3),
            "other_corr": r2(good_c, 3), "bad_days": int(bad.sum()), "enb": r2(enb, 1), "pc1": r2(100 * pc1, 1),
            "weeks": {"n": int(W.shape[1]), "observed": r2(100 * w_obs, 1), "expected": r2(100 * w_exp, 1), "chance": r2(100 * w_p, 1)},
            "in_market": r2(100 * in_mkt, 0),
            "both": {"pairs": len(both), "mean": r2(np.mean([b[3] for b in both]), 3) if both else None,
                     "top": [{"a": a, "b": b, "days": d, "corr": r2(c, 2)} for a, b, d, c in sorted(both, key=lambda x: -x[3])[:5]]},
            "quarters": {"n": len(qs), "observed": r2(100 * q_obs, 1) if q_obs is not None else None,
                         "expected": r2(100 * q_exp, 1) if q_exp is not None else None},
            "pairs": [{"a": a, "b": b, "corr": r2(c, 2), "bad_corr": r2(cb, 2)} for a, b, c, cb in pairs[:5]],
            "matrix": [[r2(x, 2) for x in row] for row in C], "flags": flags}


# ---------------------------------------------------------------- question 5: the frozen forecast and the forward check
def fit_all(Q, meta, months):
    X, y = [], []
    for t in range(1, len(months)):
        rows, _ = boundary(Q, meta, months, t)
        if len(rows) >= MIN_ROWS:
            X.append(features(rows, ALL))
            y.extend(r["y"] > 0 for r in rows)
    return logit_fit(np.vstack(X), np.array(y, float))


def freeze(Q, meta, months, path: Path, shadow: dict | None):
    if path.exists():
        return json.loads(path.read_text())
    w = fit_all(Q, meta, months)
    rows, _ = boundary(Q, meta, months, len(months))
    p = logit_predict(w, features(rows, ALL))
    in_shadow = None
    if shadow:
        in_shadow = {(r["id"], r["pair"]) for r in shadow.get("strategies") or []
                     if r.get("group") in ("A", "B", "D") and str(r.get("frozen", "")) <= FROZEN_AT}
    out = [[r["key"][0], r["key"][1], round(float(pi), 4), bool(r["blend"])]
           for r, pi in zip(rows, p, strict=True) if in_shadow is None or r["key"] in in_shadow]
    doc = {"frozen": FROZEN_AT, "made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "last_quarter": months[-1],
           "features": ALL, "weights": [round(float(x), 5) for x in w],
           "note": "M3 trained on every archive boundary; p = P(next quarter positive). Frozen: never rewritten.",
           "columns": ["id", "pair", "p", "blend"], "rows": out}
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    return doc


def forward(fc: dict, shadow: dict | None):
    if not shadow:
        return {"status": "нет записи тени"}
    end = datetime.fromisoformat(str(shadow.get("end")).replace("Z", "+00:00"))
    t0 = datetime.fromisoformat(fc["frozen"].replace("Z", "+00:00"))
    days = (end - t0).total_seconds() / 86400
    rec = {(r["id"], r["pair"]): r for r in shadow.get("strategies") or []}
    rows = [(p, (rec[(i, pr)].get("fwd") or {}).get("ret"), pr.split("/")[0], b) for i, pr, p, b in fc["rows"] if (i, pr) in rec]
    rows = [r for r in rows if r[1] is not None]
    base = {"days": r2(days, 1), "recipes": len(rows), "frozen": fc["frozen"], "decide_days": 90, "look_days": 30}
    if days < 30:
        return {**base, "status": f"ждёт: {max(0, days):.0f} дней записи из 30"}
    p = np.array([r[0] for r in rows])
    y = np.array([r[1] for r in rows])
    coins = np.array([r[2] for r in rows])
    blend = np.array([r[3] for r in rows])
    ic = spearman(p, y)
    rng = np.random.default_rng(SEED)
    uc = np.unique(coins)
    idx = {c: np.where(coins == c)[0] for c in uc}
    boots = []
    for _ in range(2000):
        pick = np.concatenate([idx[c] for c in rng.choice(uc, len(uc))])
        boots.append(spearman(p[pick], y[pick]))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    q = np.quantile(p, [0.2, 0.8])
    top, bot = y[p >= q[1]].mean(), y[p <= q[0]].mean()
    ib, inb = spearman(p[blend], y[blend]) if blend.sum() > 20 else None, spearman(p[~blend], y[~blend]) if (~blend).sum() > 20 else None
    passed = lo > 0 and top > bot and (ib or 0) > 0 and (inb or 0) > 0
    status = ("решение: польза подтверждена" if passed else "решение: польза не подтверждена") if days >= 90 else "первый взгляд"
    return {**base, "status": status, "ic": r2(ic, 3), "ci": [r2(lo, 3), r2(hi, 3)], "top_fifth": r2(top), "bottom_fifth": r2(bot),
            "ic_blend": r2(ib, 3), "ic_not_blend": r2(inb, 3), "passed": bool(passed) if days >= 90 else None}


# ---------------------------------------------------------------- verdicts, report
def verdicts(walk, split, nb, seq, port, fwd, dyn):
    common = [w for w in walk if w["pick_m3"] is not None and w["pick_blend"] is not None]
    m3 = np.mean([w["pick_m3"] for w in common]) if common else None
    bl = np.mean([w["pick_blend"] for w in common]) if common else None
    better = sum(w["pick_m3"] > w["pick_blend"] for w in common)
    ic3 = [w["ic_m3"] for w in walk]
    d32 = [w["ic_m3"] - w["ic_m2"] for w in walk]
    halves = []
    for s in split:
        c = [w for w in s if w["pick_m3"] is not None and w["pick_blend"] is not None]
        halves.append((np.mean([w["pick_m3"] for w in c]), np.mean([w["pick_blend"] for w in c])) if c else (None, None))
    a = m3 is not None and m3 > bl and better >= 0.6 * len(common)
    b = (tstat(ic3) or 0) >= 2 and np.mean(ic3) > 0
    c = (tstat(d32) or 0) >= 2 and np.mean(d32) > 0
    d = all(x is not None and x >= y for x, y in halves)
    crit = {"a": bool(a), "b": bool(b), "c": bool(c), "d": bool(d), "m3": r2(m3), "blend": r2(bl), "better": better,
            "common": len(common), "ic_m3": r2(np.mean(ic3), 3), "ic_m3_t": r2(tstat(ic3)), "ic_gain": r2(np.mean(d32), 3),
            "ic_gain_t": r2(tstat(d32)), "halves": [[r2(x), r2(y)] for x, y in halves],
            "brier_skill": r2(100 * (1 - np.mean([w["brier_m3"] for w in walk]) / np.mean([w["brier_base"] for w in walk])), 1)}
    out = []
    ok = a and b and d
    st = {r["state"]: r for r in dyn["states"] + dyn["streaks"]}
    pp = lambda k: f"{st[k]['lift']:+.1f}" if k in st and st[k]["lift"] is not None else "—"  # noqa: E731
    out.append({"part": "Второй порядок: судьба преимущества", "tone": "good" if ok else "off",
                "verdict": ("прогноз лучше «смеси» на архиве — ждём проверки вперёд" if ok else
                            "прогноз не лучше «смеси»: в отбор не внедряется, проверяется вперёд"),
                "text": f"Один плохой квартал после хорошего года — не угасание ({pp('слабеет')} п. к доле следующих в плюсе); "
                        f"один хороший после плохого года — не возвращение ({pp('возвращается')} п.); "
                        f"три минусовых подряд — угасание ({pp('3+ подряд в минусе')} п.). Выбор по прогнозу "
                        f"{crit['m3']:+.1f} % за квартал против {crit['blend']:+.1f} % у «смеси», лучше на {better} из {len(common)}."})
    out.append({"part": "Третий порядок: соседи и семейства", "tone": "good" if c else "off",
                "verdict": "соседи добавляют к своей истории" if c else "сверх своей истории не доказано",
                "text": f"Внутри одного квартала рецепты одной монеты чаще идут вместе (вклад соседей в плюс на "
                        f"{nb['coef'].get('coin', {}).get('positive')} из {nb['coef'].get('coin', {}).get('boundaries')} границ), "
                        f"семейства слабее ({nb['coef'].get('fam', {}).get('positive')} из {nb['coef'].get('fam', {}).get('boundaries')}), "
                        f"рост или спад семейства ничего не предсказывает. Но прогноз вперёд по времени соседи не улучшают: "
                        f"прибавка к связи {crit['ic_gain']:+.3f}."})
    e = seq.get("expected")
    null = next(r for r in seq["table"] if r["world"] == "без преимущества, с издержками" and r["trades"] == 40)
    out.append({"part": "Повторные проверки выдвижения", "tone": "bad" if null["ever"] > 2 * max(null["end"], 0.1) else "good",
                "verdict": f"случайных выдвижений «хоть раз» {null['ever']:.1f} % против {null['end']:.1f} % в момент проверки",
                "text": (f"На {e['candidates']} кандидатов тени это до {e['count']} случайных выдвижений к 40 сделкам "
                         f"(в списке в любой момент ≈ {e['count_end']}). " if e else "") +
                        f"Параллельный строгий список (порог, верный при любом числе проверок): случайных {null['list_ever']:.1f} %. "
                        "Правило конвейера не меняется без владельца."})
    if port.get("status") == "есть":
        out.append({"part": "Портфель состава", "tone": ("bad" if (port["weeks"]["chance"] or 100) < 5 or len(port["flags"]) > 1 else "off")
                if port["flags"] else "good",
                    "verdict": "; ".join(port["flags"]) or "скрытой связи не видно",
                    "text": f"{len(port['strategies'])} стратегий ≈ {port['enb']} независимых ставок; общая часть {port['pc1']} %; "
                            f"связь {port['mean_corr']:+.2f}, когда обе в рынке {port['both']['mean']:+.2f}; недель «половина в минусе» "
                            f"{port['weeks']['observed']} % при ожидаемых {port['weeks']['expected']} % (случайно так бывает в "
                            f"{port['weeks']['chance']} % лет)."})
    out.append({"part": "Проверка вперёд (решающая)", "tone": "good" if fwd.get("passed") else "off", "verdict": fwd.get("status"),
                "text": f"Прогноз заморожен {fwd.get('frozen', FROZEN_AT)[:10]} для {fwd.get('recipes', '—')} рецептов тени; "
                        "первый взгляд — 30 дней, решение — 90 дней."})
    return out, crit


def report_md(res) -> str:
    L = ["# Порядки преимущества", "",
         f"Прогон {res['generated']}, архив до {res['end']}. Протокол (записан до прогона): `research/orders/PROTOCOL.md`. "
         "Только исследование: ничего отсюда не торгует и не меняет правило конвейера.", "", "## Итог", "",
         "| Вопрос | Вывод | Цифры |", "|---|---|---|"]
    L += [f"| {s['part']} | {s['verdict']} | {s['text']} |" for s in res["summary"]]
    c = res["criteria"]
    L += ["", "## 1. Судьба преимущества (второй порядок)", "",
          "Насколько чаще следующий квартал в плюсе, чем у всех рецептов на той же границе (в процентных пунктах):", "",
          "| Состояние | Разница | Границ лучше | Случаев | Следующий в плюсе |", "|---|---|---|---|---|"]
    for r in res["dynamics"]["states"] + res["dynamics"]["streaks"]:
        L.append(f"| {r['state']} | {r['lift']:+.1f} | {r['better']} из {r['boundaries']} | {r['cases']} | {r['p_next']} % |")
    L += ["", "Вне выборки по времени (модель учится только на прошлых границах), выбор 25 рецептов, ≤ 3 на монету:", "",
          "| Граница | Рецептов | Прогноз M3 | Только своя история M2 | «Смесь» | Все подряд | Связь M3 |", "|---|---|---|---|---|---|---|"]
    for w in res["walk"]:
        f = lambda v: "—" if v is None else f"{v:+.1f} %"  # noqa: E731
        L.append(f"| {w['date']} | {w['n']} | {f(w['pick_m3'])} | {f(w['pick_m2'])} | {f(w['pick_blend'])} | {f(w['pick_all'])} | {w['ic_m3']:+.3f} |")
    L += ["", f"Условия протокола: (а) лучше «смеси» — {'да' if c['a'] else 'нет'} ({c['m3']} против {c['blend']}, лучше на "
          f"{c['better']} из {c['common']}); (б) связь > 0 с t ≥ 2 — {'да' if c['b'] else 'нет'} ({c['ic_m3']}, t {c['ic_m3_t']}); "
          f"(в) соседи добавляют — {'да' if c['c'] else 'нет'} ({c['ic_gain']}, t {c['ic_gain_t']}); (г) обе половины монет — "
          f"{'да' if c['d'] else 'нет'} ({c['halves']}). Точность вероятности против простой доли: {c['brier_skill']} %.", ""]
    nb = res["neighbours"]
    L += ["## 2. Соседи и семейства (третий порядок)", "", "Вклад в следующий квартал сверх своей истории (по границам):", "",
          "| Признак | Средний вклад | t | Границ с плюсом |", "|---|---|---|---|"]
    for k, v in nb["coef"].items():
        L.append(f"| {k} | {v['mean']} | {v['t']} | {v['positive']} из {v['boundaries']} |")
    L += ["", f"Семейства сейчас (квартал с {nb['quarter']}, против предыдущего; доля рецептов в плюсе):", "",
          "| Семейство | Рецептов | Было | Стало | Изменение | Средний квартал | Оценка |", "|---|---|---|---|---|---|---|"]
    for f in nb["families"]:
        L.append(f"| {f['name']} | {f['n']} | {f['breadth_prev']} % | {f['breadth']} % | {f['change']:+.0f} | {f['mean']:+.1f} % | {f['tone']} |")
    for title, key in (("Монеты: усиливаются", "coins_up"), ("Монеты: слабеют", "coins_down")):
        L += ["", f"{title}: " + (", ".join(f"{x['name']} ({x['breadth_prev']}→{x['breadth']} %)" for x in nb[key]) or "нет")]
    s = res["sequential"]
    L += ["", "## 3. Повторные проверки правила выдвижения", "",
          f"Монте-Карло, {s['sims']} последовательностей на вариант, соотношения цель/стоп {s['ratios']}, риск 4 % на стоп.", "",
          "| Мир | Сделок | Выдвинут в конце | Хоть раз выдвинут | Строгий список (20 %), хоть раз | Строгий вариант (5 %), хоть раз |",
          "|---|---|---|---|---|---|"]
    for r in s["table"]:
        L.append(f"| {r['world']} | {r['trades']} | {r['end']} % | {r['ever']} % | {r['list_ever']} % | {r['strict_ever']} % |")
    if s.get("expected"):
        e = s["expected"]
        L += ["", f"Кандидатов в тени: {e['candidates']}. Если ни у кого нет преимущества: к 40 сделкам «хоть раз» выдвинутся ≈ "
              f"{e['count']} ({e['rate_ever_40']} %), в момент любой проверки в списке ≈ {e['count_end']}."]
    sn = s["strict_now"]
    L += ["", f"Строгий список сейчас: {sn['status']}" + (f" — из {sn['nominated']} выдвинутых строгую проверку прошли {sn['strict']}."
                                                       if sn.get("nominated") else ".")]
    em = s["empirical"]
    L += ["", "По записи тени: " + (f"прошли правило {em['pass_candidates']} % кандидатов и {em['pass_control']} % контроля — "
          f"≈ {em['not_history']} % выдвижений объясняются не историей." if em.get("status") == "есть" else em["status"] + ".")]
    p = res["portfolio"]
    if p.get("status") == "есть":
        L += ["", "## 4. Состав демо как портфель", "",
              f"{len(p['strategies'])} стратегий, {p['days']} дней (каждая одна, 1x). Средняя связь {p['mean_corr']}, в дни убытка "
              f"состава ({p['bad_days']}) {p['bad_corr']}, в остальные {p['other_corr']}. Независимых ставок ≈ {p['enb']}, "
              f"общая часть {p['pc1']} %. Недель, когда в минусе половина и больше: {p['weeks']['observed']} % (ожидается при "
              f"независимости {p['weeks']['expected']} %, недель {p['weeks']['n']}); кварталов: {p['quarters']['observed']} % "
              f"против {p['quarters']['expected']} % ({p['quarters']['n']}). Вероятность получить столько таких недель при "
              f"независимости — {p['weeks']['chance']} %.", "",
              f"Стратегия в рынке в среднем {p['in_market']} % дней. В дни, когда обе в рынке, средняя связь {p['both']['mean']} "
              f"({p['both']['pairs']} пар): " + ", ".join(f"{x['a']} — {x['b']} ({x['corr']:+.2f}, {x['days']} дн.)" for x in p['both']['top']), "",
              "Самые связанные пары в плохие дни: " + ", ".join(f"{x['a']} — {x['b']} ({x['bad_corr']:+.2f})" for x in p["pairs"]),
              "", "Флаги: " + ("; ".join(p["flags"]) or "нет")]
    f = res["forward"]
    L += ["", "## 5. Проверка вперёд (решающая, слепая)", "",
          f"Прогноз заморожен {f.get('frozen')} — `{FORECAST}` ({f.get('recipes')} рецептов тени). Статус: {f.get('status')}."]
    if f.get("ic") is not None:
        L.append(f"Связь прогноза с доходностью вперёд {f['ic']} (95 %: {f['ci']}); верхняя пятая часть {f['top_fifth']} %, нижняя "
                 f"{f['bottom_fifth']} %; внутри «смеси» {f['ic_blend']}, вне её {f['ic_not_blend']}.")
    L += ["", "Оговорка: архив найден поисками, видевшими эту историю, и до протокола я смотрел связи на всём архиве — поэтому "
          "решает только запись вперёд.", ""]
    return "\n".join(L)


def main(argv):
    pool = Path(argv[0]) if len(argv) > 0 else ROOT / "research/stability/pool-all.json"
    card = Path(argv[1]) if len(argv) > 1 else ROOT / "research/stability/scorecard.json"
    shadow_dir = ROOT / "research/shadow-book"
    archive = shadow_dir / "archive.json"
    shp = Path(argv[2]) if len(argv) > 2 else archive if archive.exists() else shadow_dir / "state.json"
    out = Path(argv[3]) if len(argv) > 3 else HERE
    out.mkdir(parents=True, exist_ok=True)
    end, Q, meta, months = load_pool(pool)
    shadow = json.loads(shp.read_text()) if shp.exists() else None
    walk = walk_forward(Q, meta, months)
    split = [walk_forward(Q, meta, months, coin_half=h) for h in (0, 1)]
    dyn = dynamics(Q, meta, months)
    nb = neighbours(Q, meta, months)
    seq = sequential(shadow)
    port = portfolio(json.loads(card.read_text())) if card.exists() else {"status": "нет данных"}
    fc = freeze(Q, meta, months, out / FORECAST, shadow)
    fwd = forward(fc, shadow)
    summary, crit = verdicts(walk, split, nb, seq, port, fwd, dyn)
    nb.pop("_t", None)
    # small summaries for the control room's «Обзор» (so it never downloads the 2 MB shadow record)
    pool_doc = json.loads(pool.read_text())["rows"]
    now_rows, _ = boundary(Q, meta, months, len(months))
    pool_info = {"recipes": len(pool_doc), "coins": len({r["pair"] for r in pool_doc}),
                 "candidate": sum(1 for r in pool_doc if r.get("candidate")), "blend": sum(1 for r in now_rows if r["blend"])}
    shadow_info = None
    if shadow:
        g = shadow.get("groups") or {}
        shadow_info = {"generated": shadow.get("generated"), "end": shadow.get("end"),
                       "recipes": len(shadow.get("strategies") or []), "counts": (shadow.get("pipeline") or {}).get("counts"),
                       "groups": {k: {f: v.get(f) for f in ("members", "ret", "n", "open", "pf", "btc")} for k, v in g.items()}}
    res = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "end": end, "protocol": "research/orders/PROTOCOL.md",
           "summary": summary, "criteria": crit, "dynamics": dyn, "walk": walk, "split": split, "neighbours": nb,
           "sequential": seq, "portfolio": port, "forward": fwd, "pool": pool_info, "shadow": shadow_info}
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    (out / "REPORT.md").write_text(report_md(res))
    for s in summary:
        print(f"ORDERS {s['part']}: {s['verdict']} — {s['text']}")


if __name__ == "__main__":
    main(sys.argv[1:])

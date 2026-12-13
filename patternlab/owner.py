"""The owner's own search objective (owner, 13.12.2026: «он мог выдать лучший короткий период при ужасной общей истории …
лучше сделай что-то своё на основе всех моих умозаключений и того что я хочу»).

What the owner asks of a strategy (this session and his earlier words): context – in which market it earns; stability –
how steadily it earns; the whole history, the last year and the last 3 months, the history cut into 3-month blocks; a
strategy on its own coin; regular trades; the strictest luck checks.

So a rule is judged on EVERY 3-month block of its history, not on one selection window:
- the snapshot's last 3 months are sealed: the search never sees them; they are the honest check of «последние 3 месяца»;
- before the seal, history is cut into 3-month blocks counted back from the seal; each block is simulated on its own
  (no trade crosses a boundary) with the engine's exact execution (fastsim.simulate_blocks);
- qualification (fixed before any run): ≥ 8 whole blocks (2 years), ≥ 75 % of blocks positive, no block worse than
  −12 %, profit factor ≥ 1.3 and growth over the whole pre-seal history, the last pre-seal year positive with ≥ 3 of 4
  blocks positive and PF ≥ 1.2, drawdown ≤ 35 % at 1x, ≥ min trades a month, no liquidation, doubled costs still
  positive (whole and last year), ≥ 60 % of parameter neighbours still stable;
- ranking rewards the share of positive blocks first, then profit factor, growth, the last year, drawdown, the worst
  block, frequency; a short history or a single strong period cannot win it;
- the market regime of every block (BTC move > +10 % рост, < −10 % падение, otherwise боковик) is recorded and the
  result by regime reported, so the owner sees where a rule earns;
- after the search the leaders are replayed once over the whole history: the sealed 3 months decide «подтверждён».
"""
import math
import random
import time

import numpy as np

OBJECTIVE = "owner-v1"
RULE = {"min_blocks": 8, "positive_share": .75, "worst_block": -.12, "pf": 1.3, "year_pf": 1.2, "year_positive": 3,
        "max_dd": .35, "neighbours": .6}


def add_months(ms, months):
    import calendar
    from datetime import datetime, timezone
    d = datetime.fromtimestamp(ms / 1000, timezone.utc)
    y, m = divmod(d.month - 1 + months, 12)
    day = min(d.day, calendar.monthrange(d.year + y, m + 1)[1])
    return int(d.replace(year=d.year + y, month=m + 1, day=day).timestamp() * 1000)


class Layout:
    """Sealed last 3 months and the 3-month blocks before them, as bar indices of the snapshot."""

    def __init__(self, t, step):
        self.step = step
        end = int(t[-1]) + step
        self.seal_ms = add_months(end, -3)
        self.seal = int(np.searchsorted(t, self.seal_ms))
        bounds = [self.seal]
        k = 1
        while True:
            ms = add_months(self.seal_ms, -3 * k)
            i = int(np.searchsorted(t, ms))
            if i <= 200:
                first_ms = add_months(self.seal_ms, -3 * (k - 1))
                span = first_ms - ms
                # keep a partial first block when it covers at least half a quarter
                if (first_ms - int(t[200])) >= span / 2 and bounds[0] > 200:
                    bounds.insert(0, 200)
                    self.partial_first = True
                else:
                    self.partial_first = False
                break
            bounds.insert(0, i)
            k += 1
        self.idx = np.array(bounds, np.int64)
        self.months = [max((t[min(b, len(t) - 1)] - t[a]) / 2629800000, .01) for a, b in zip(self.idx[:-1], self.idx[1:])]


def regimes(t, btc, idx):
    """BTC move in every block (from the aligned BTC closes of the snapshot); None when not available."""
    out = []
    for a, b in zip(idx[:-1], idx[1:]):
        if btc is None:
            out.append(None)
            continue
        x = btc[a:b]
        x = x[np.isfinite(x)]
        out.append(float(x[-1] / x[0] - 1) if len(x) > 2 else None)
    return out


def label(r):
    return "нет данных" if r is None else "рост" if r > .10 else "падение" if r < -.10 else "боковик"


def summarize(m, lay, btc_moves, min_tpm):
    """Owner metrics of one rule from its per-block simulation m (blocks × 11)."""
    n = m[:, 0]
    pf, sm, dd, lg, bad = m[:, 2], m[:, 3], m[:, 4], m[:, 5], m[:, 6]
    with np.errstate(divide="ignore", invalid="ignore"):
        gn = np.where(np.abs(pf - 1) > 1e-9, sm / (pf - 1), 0.)
    gn = np.where(n > 0, np.maximum(gn, 0.), 0.)
    gp = np.maximum(sm + gn, 0.)
    whole = np.arange(len(n)) >= (1 if lay.partial_first else 0)
    growth = np.where(bad > 0, -1., np.expm1(np.clip(lg, -50, 50)))
    pos = (lg > 0) & (n > 0)
    blocks = int(whole.sum())
    share = float(pos[whole].mean()) if blocks else 0.
    worst = float(growth[whole].min()) if blocks else -1.
    total_n = float(n.sum())
    months = sum(lay.months)
    tpm = total_n / max(months, .01)
    gp_t, gn_t = float(gp.sum()), float(gn.sum())
    pf_t = gp_t / gn_t if gn_t > 0 else (99. if gp_t > 0 else 0.)
    L = float(lg.sum()) if not bad.any() else -50.
    years = months / 12
    cagr = math.exp(L / years) - 1 if years > 0 and L > -50 else -1.
    peak, cum, ddt = 0., 0., 0.
    for k in range(len(n)):
        ddt = max(ddt, 1 - math.exp(cum - peak) * (1 - dd[k]))
        cum += lg[k]
        peak = max(peak, cum)
    y = slice(max(0, len(n) - 4), len(n))
    gpy, gny = float(gp[y].sum()), float(gn[y].sum())
    year = {"growth": float(math.expm1(min(50, lg[y].sum()))) if not bad[y].any() else -1., "trades": int(n[y].sum()),
            "pf": gpy / gny if gny > 0 else (99. if gpy > 0 else 0.), "positive": int(pos[y].sum())}
    reg = {}
    for k in range(len(n)):
        key = label(btc_moves[k])
        a = reg.setdefault(key, {"blocks": 0, "positive": 0, "log_growth": 0.})
        a["blocks"] += 1
        a["positive"] += int(pos[k])
        a["log_growth"] += float(lg[k])
    s = {"blocks": blocks, "positive_share": share, "worst_block": worst, "pf": pf_t, "cagr": cagr, "dd": ddt,
         "trades": int(total_n), "trades_month": tpm, "year": year, "liquidations": int(bad.sum()), "regimes": reg,
         "block_growth": [round(float(g), 4) for g in growth], "block_trades": [int(x) for x in n]}
    score = (3 * share + 1.2 * math.log(max(.05, min(pf_t, 4.))) + .8 * min(max(cagr, -.5), 1.5)
             + .8 * min(max(year["growth"], -.5), 1.5) + .5 * year["positive"] / 4 - 2.5 * ddt
             - 2 * max(0., -worst) + .3 * math.log1p(min(tpm / max(min_tpm, .1), 2.))
             - .5 * max(0, RULE["min_blocks"] - blocks) / RULE["min_blocks"] - (10 if bad.any() else 0)
             - (2 if total_n < 30 else 0))
    s["score"] = float(score)
    s["qualified_core"] = bool(blocks >= RULE["min_blocks"] and share >= RULE["positive_share"]
                               and worst >= RULE["worst_block"] and pf_t >= RULE["pf"] and cagr > 0
                               and year["growth"] > 0 and year["pf"] >= RULE["year_pf"]
                               and year["positive"] >= RULE["year_positive"] and ddt <= RULE["max_dd"]
                               and tpm >= min_tpm and not bad.any())
    return s


def neighbours(c):
    out = []
    for j in range(c[1]):
        i = 3 + 3 * j
        if c[i] == 11:
            continue
        for d in (-1, 1):
            q = list(c)
            q[i] = max(0, min(10, q[i] + d))
            if q != list(c):
                out.append(q)
    for i in (11, 12, 13):
        for f in (.8, 1.25):
            q = list(c)
            q[i] = max(1, int(round(q[i] * f)))
            if q != list(c) and q not in out:
                out.append(q)
    return out


def search(r, state, seen, deadline, log, cfg, budget=0, cap=0):
    import discovery as D
    from search_space import Explorer, seeds

    import fastsim
    from lean import key_hash
    lay = Layout(r.t, int(r.t[1] - r.t[0]))
    btc = r.aux.get("btc") if isinstance(getattr(r, "aux", None), dict) else None
    moves = regimes(r.t, btc, lay.idx)
    min_tpm = cfg["min_trades_month"]
    slip, liq = D.ATR_SLIP, D.LIQ_THRESHOLD
    rng = random.Random(int(r.digest, 16) ^ 0x5EED)
    if state.get("rng"):
        ver, inner, gauss = state["rng"]
        rng.setstate((ver, tuple(inner), gauss))
    leaders = {x["k"]: x for x in state.get("leaders", [])}
    cands = {x["k"]: x for x in state.get("candidates", [])}
    seed_plan, seed_offset = list(seeds(r)), int(state.get("seed_offset", 0))
    trials0 = trials = int(state.get("trials", 0))
    t0, next_refresh, explorer, batches = time.monotonic(), -1, None, 0
    while time.monotonic() < deadline and (not budget or trials - trials0 < budget) and (not cap or trials < cap):
        if trials >= next_refresh:
            top = sorted(leaders.values(), key=lambda x: x["score"], reverse=True)[:200]
            parents = [list(map(int, x["k"].split(","))) for x in top] + [list(map(int, k.split(","))) for k in cands]
            explorer, next_refresh = Explorer(r.names, r.allowed, parents + r.gp_seeds), trials + 1024
        new, attempts = {}, 0
        while len(new) < 512 and attempts < 200:
            proposed = {}
            if seed_offset < len(seed_plan):
                for c in seed_plan[seed_offset:seed_offset + 256]:
                    proposed[D.config_key(c)] = c
                seed_offset = min(len(seed_plan), seed_offset + 256)
            for _ in range(1024):
                c = explorer.propose(rng)
                proposed[D.config_key(c)] = c
            keys = [k for k in proposed if k not in new]
            fresh = ~seen.contains(key_hash(keys))
            for k, ok in zip(keys, fresh):
                if ok:
                    new[k] = proposed[k]
                if len(new) >= 512:
                    break
            attempts += 1
        if not new:
            log("search space exhausted for this snapshot")
            break
        C = np.asarray(list(new.values()), np.int64)
        M = fastsim.simulate_blocks(r.a, r.X, r.Q, r.atr, r.funding, C, lay.idx, r.cost, slip, liq)
        for (k, c), m in zip(new.items(), M):
            if m[:, 0].sum() < 12:
                continue
            s = summarize(m, lay, moves, min_tpm)
            worst = min(x["score"] for x in leaders.values()) if len(leaders) >= 300 else None
            if s["qualified_core"]:
                s = check(r, lay, moves, c, s, cfg, fastsim, slip, liq)
                if s["qualified"]:
                    cands[k] = {"k": k, "score": s["score"], "summary": s}
            if worst is None or s["score"] > worst:
                leaders[k] = {"k": k, "score": s["score"], "summary": s}
                if len(leaders) > 300:
                    leaders.pop(min(leaders.values(), key=lambda x: x["score"])["k"])
        seen.add(key_hash(list(new)))
        trials += len(new)
        batches += 1
        del C, M, new
        if batches % 20 == 0:
            import gc
            gc.collect()
            log(f"{trials:,} rules ({(trials - trials0) / max(time.monotonic() - t0, 1e-3):,.0f}/s), candidates {len(cands)}")
    state.update(objective=OBJECTIVE, rule=RULE, rng=list(rng.getstate()), seed_offset=seed_offset, trials=trials,
                 leaders=sorted(leaders.values(), key=lambda x: x["score"], reverse=True),
                 candidates=sorted(cands.values(), key=lambda x: x["score"], reverse=True))
    return trials - trials0, time.monotonic() - t0, lay, moves


def check(r, lay, moves, c, s, cfg, fastsim, slip, liq):
    """Doubled costs and parameter neighbours, only for rules that already meet the stability core."""
    C = np.asarray([c], np.int64)
    m2 = fastsim.simulate_blocks(r.a, r.X, r.Q, r.atr, r.funding, C, lay.idx, 2 * r.cost, 2 * slip, liq)[0]
    s2 = summarize(m2, lay, moves, cfg["min_trades_month"])
    nb = neighbours(c)
    ok = 0
    if nb:
        Mn = fastsim.simulate_blocks(r.a, r.X, r.Q, r.atr, r.funding, np.asarray(nb, np.int64), lay.idx, r.cost, slip, liq)
        for mn in Mn:
            sn = summarize(mn, lay, moves, cfg["min_trades_month"])
            ok += int(sn["positive_share"] >= .6 and sn["cagr"] > 0)
    frac = ok / max(1, len(nb))
    s = dict(s, stress2={"cagr": s2["cagr"], "year_growth": s2["year"]["growth"], "pf": s2["pf"]}, neighbours=frac)
    s["qualified"] = bool(s2["cagr"] > 0 and s2["year"]["growth"] > 0 and frac >= RULE["neighbours"])
    if s["qualified"]:
        s["score"] += .5
    return s


def report(r, lay, moves, x, rank):
    """One replay over the whole history after the search: the sealed 3 months, the last year, every quarter."""
    import engine as E
    from lean import window
    k = x["k"]
    c = np.asarray(list(map(int, k.split(","))), np.int64)
    s = x["summary"]
    m, out = E.simulate(r.a, r.X, r.Q, r.atr, r.funding, c, 200, len(r.t), r.cost, True, E.ATR_SLIP, E.LIQ_THRESHOLD)
    tr = [(int(r.t[int(e)]), int(r.t[int(z)]), float(ret)) for e, z, ret, _, _ in out]
    seal, _ = E.simulate(r.a, r.X, r.Q, r.atr, r.funding, c, lay.seal, len(r.t), r.cost, False, E.ATR_SLIP, E.LIQ_THRESHOLD)
    seal2, _ = E.simulate(r.a, r.X, r.Q, r.atr, r.funding, c, lay.seal, len(r.t), 2 * r.cost, False, 2 * E.ATR_SLIP, E.LIQ_THRESHOLD)
    step = int(r.t[1] - r.t[0])
    end = int(r.t[-1]) + step
    first = int(r.t[200])
    blocks = []
    for j in range(40):
        b, a = add_months(end, -3 * j), add_months(end, -3 * (j + 1))
        if b <= first:
            break
        w = window(r.t, tr, max(a, first), b)
        w.update(start=a, end=b, partial=a < first)
        blocks.append(w)
    blocks.reverse()
    whole = [b for b in blocks if not b["partial"]]
    sealed_growth = round(100 * (math.exp(float(seal[5])) - 1), 2) if seal[6] == 0 else -100.
    confirmed = bool(s.get("qualified") and seal[0] >= 1 and sealed_growth > 0)
    tier = "CONFIRMED" if confirmed else "CANDIDATE" if s.get("qualified") else "RESEARCH"
    return {
        "k": k, "objective": OBJECTIVE, "rank": rank, "rule": r.describe(k), "direction": "LONG" if c[0] == 1 else "SHORT",
        "tier": tier, "level": 2 if confirmed else 1 if s.get("qualified") else 0, "score": s["score"],
        "conditions": [{"feature": r.names[c[2 + 3 * j]], "op": ["<", ">", "cross above", "cross below"][c[4 + 3 * j]],
                        "threshold": float(r.Q[c[2 + 3 * j], c[3 + 3 * j]])} for j in range(c[1])],
        "horizon_bars": int(c[11]), "stop_atr": c[12] / 100, "take_atr": c[13] / 100, "trail_atr": c[14] / 100,
        "signal_mode": "onset" if c[15] else "state",
        "selection": {"trades_month": s["trades_month"], "worst_block_pf": s["pf"], "positive_share": s["positive_share"],
                      "blocks": s["blocks"], "worst_block": s["worst_block"], "cagr": s["cagr"], "dd": s["dd"],
                      "year": s["year"], "trades": s["trades"], "regimes": s["regimes"], "stress2": s.get("stress2"),
                      "neighbours": s.get("neighbours"), "qualified": bool(s.get("qualified")),
                      "reasons": reasons(s)},
        "holdout": {"from": int(r.t[lay.seal]), "trades": int(seal[0]), "per_month": round(seal[0] / 3, 2),
                    "pf": round(float(seal[2]), 3), "growth": sealed_growth, "dd": round(100 * float(seal[4]), 2),
                    "liquidations": int(seal[6]), "stress2_pf": round(float(seal2[2]), 3),
                    "stress2_growth": round(100 * (math.exp(float(seal2[5])) - 1), 2) if seal2[6] == 0 else -100.},
        "owner": {"full": window(r.t, tr, 0, end), "year": window(r.t, tr, add_months(end, -12), end),
                  "q": window(r.t, tr, add_months(end, -3), end), "blocks": blocks,
                  "positive_blocks": sum(b["ret"] > 0 for b in whole), "whole_blocks": len(whole),
                  "regimes": [label(v) for v in moves]},
    }


def reasons(s):
    out = []
    if s["blocks"] < RULE["min_blocks"]:
        out.append(f"история до проверки {s['blocks']} кварталов (нужно ≥ {RULE['min_blocks']})")
    if s["positive_share"] < RULE["positive_share"]:
        out.append(f"в плюсе {round(100 * s['positive_share'])} % кварталов (нужно ≥ 75 %)")
    if s["worst_block"] < RULE["worst_block"]:
        out.append(f"худший квартал {round(100 * s['worst_block'], 1)} %")
    if s["pf"] < RULE["pf"]:
        out.append(f"прибыль/убыток {round(s['pf'], 2)}")
    if s["year"]["growth"] <= 0 or s["year"]["pf"] < RULE["year_pf"] or s["year"]["positive"] < RULE["year_positive"]:
        out.append("слабый последний год до проверки")
    if s["dd"] > RULE["max_dd"]:
        out.append(f"просадка {round(100 * s['dd'])} %")
    if s["liquidations"]:
        out.append("ликвидация")
    if s.get("stress2") and (s["stress2"]["cagr"] <= 0 or s["stress2"]["year_growth"] <= 0):
        out.append("издержки ×2 в минус")
    if s.get("neighbours") is not None and s["neighbours"] < RULE["neighbours"]:
        out.append(f"соседние параметры устойчивы лишь в {round(100 * s['neighbours'])} %")
    return out

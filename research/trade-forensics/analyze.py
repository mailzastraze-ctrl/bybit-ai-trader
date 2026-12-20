"""Research only (research/trade-forensics/PROTOCOL.md): why trades win and lose. python analyze.py OUT_DIR RESULT.json FORWARD.json"""
import json
import sys
from pathlib import Path

import numpy as np

H, D = 3_600_000, 86_400_000
SPLIT = 1_767_225_600_000  # 2026-01-01 UTC
FEATS = {"volRatio": "волатильность монеты: сутки к 30 дням", "btcVolRatio": "волатильность BTC: сутки к 30 дням", "atr": "ATR, % цены",
         "btc1": "BTC за сутки по сделке, %", "btc7": "BTC за неделю по сделке, %", "btc30": "BTC за 30 дней по сделке, %",
         "coin1": "монета за сутки по сделке, %", "coin7": "монета за неделю по сделке, %", "coin30": "монета за 30 дней по сделке, %",
         "breadth1": "доля растущих монет за сутки по сделке", "breadth7": "доля растущих монет за неделю по сделке",
         "volume": "объём: сутки к 30 дням", "funding": "фандинг по сделке, %", "liq": "ликвидность (log10 $ в день)",
         "range30": "место в 30-дневном диапазоне по сделке", "eff7": "направленность монеты за неделю",
         "btcEff7": "направленность BTC за неделю", "crowd": "монет с сигналом в ту же сторону за сутки", "dist": "расстояние до стопа"}


def r(x, n=3):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


def cluster(y, x, g):
    """OLS y = a + b·x with standard errors clustered by g: (b, t, clusters)."""
    ok = np.isfinite(y) & np.isfinite(x)
    y, x, g = y[ok], x[ok], g[ok]
    if len(y) < 20 or x.std() == 0:
        return None, None, 0
    Xm = np.column_stack([np.ones_like(x), x])
    inv = np.linalg.inv(Xm.T @ Xm)
    beta = inv @ Xm.T @ y
    e = y - Xm @ beta
    u, idx = np.unique(g, return_inverse=True)
    s = np.zeros((len(u), 2))
    np.add.at(s, idx, Xm * e[:, None])
    k = len(u)
    if k < 3:
        return beta[1], None, k
    V = inv @ (s.T @ s) @ inv * k / (k - 1)
    return beta[1], beta[1] / np.sqrt(V[1, 1]) if V[1, 1] > 0 else None, k


def stats(ret):
    if not len(ret):
        return {"n": 0}
    gp, gl = ret[ret > 0].sum(), -ret[ret <= 0].sum()
    return {"n": int(len(ret)), "win": r(100 * (ret > 0).mean(), 1), "mean": r(ret.mean()), "median": r(np.median(ret)),
            "pf": r(gp / gl, 2) if gl > 0 else None, "avgWin": r(ret[ret > 0].mean()) if (ret > 0).any() else None,
            "avgLoss": r(ret[ret <= 0].mean()) if (ret <= 0).any() else None}


def mean_t(v, g):
    """Mean and its t with errors clustered by g."""
    ok = np.isfinite(v)
    v, g = v[ok], g[ok]
    if len(v) < 20:
        return {"n": int(len(v)), "mean": r(v.mean()) if len(v) else None, "t": None}
    _, i = np.unique(g, return_inverse=True)
    s = np.bincount(i, v - v.mean())
    se = np.sqrt((s ** 2).sum() * len(s) / max(len(s) - 1, 1)) / len(v)
    return {"n": int(len(v)), "mean": r(v.mean()), "t": r(v.mean() / se, 2) if len(s) > 2 and se > 0 else None}


def second(out, c, ev, ep, week, edir, uk, inv, closed, period, recs, rec, names, meta):
    """The second step of the protocol."""
    R = c["ret"] / (100 * c["dist"])
    n_ev = len(uk)
    evR = np.bincount(inv, R[closed], minlength=n_ev) / np.bincount(inv, minlength=n_ev)
    s0 = ep == 0
    # 1. size or edge: R and PF in the same fifths
    out["bins2"] = {}
    for k in ("volume", "volRatio", "atr", "eff7", "crowd"):
        cuts = np.nanquantile(ev[k][s0], [.2, .4, .6, .8])
        b = np.where(np.isfinite(ev[k]), np.searchsorted(cuts, ev[k], side="right"), -1)
        row = {}
        for i, n in enumerate(names):
            m = ep == i
            q = m & ((b == 0) | (b == 4))
            d, t, _ = cluster(np.clip(evR[q], -3, 6), (b[q] == 4).astype(float), week[q])
            row[n] = {"R": [r(evR[m & (b == j)].mean()) if (m & (b == j)).any() else None for j in range(5)],
                      "pf": [stats(ev["ret"][m & (b == j)]).get("pf") for j in range(5)], "diffR": r(d), "t": r(t, 2)}
        out["bins2"][k] = row
    # 2. volume × volatility, thirds
    cv, cs = np.nanquantile(ev["volume"][s0], [1 / 3, 2 / 3]), np.nanquantile(ev["volRatio"][s0], [1 / 3, 2 / 3])
    bv, bs = np.searchsorted(cv, ev["volume"], side="right"), np.searchsorted(cs, ev["volRatio"], side="right")
    ok = np.isfinite(ev["volume"]) & np.isfinite(ev["volRatio"])
    out["double"] = {n: [[[int((ok & (ep == i) & (bv == a) & (bs == b)).sum()), *(
        lambda x: (r(x.mean()), r(100 * (x > 0).mean(), 1)) if len(x) else (None, None))(ev["ret"][ok & (ep == i) & (bv == a) & (bs == b)])]
        for b in range(3)] for a in range(3)] for i, n in enumerate(names)}
    # 3. the quiet market: both below their medians of the search period
    mv, ms = float(np.nanmedian(ev["volume"][s0])), float(np.nanmedian(ev["volRatio"][s0]))
    out["quiet"] = {"volume": r(mv, 4), "volRatio": r(ms, 4)}

    def split(y, q, g, label):
        a, b = y[q], y[~q]
        d, t, w = cluster(y, (~q).astype(float), g)
        return {"quiet": stats(a), "rest": stats(b), "diff": r(d), "t": r(t, 2), "weeks": w, "label": label}
    qe = (ev["volume"] < mv) & (ev["volRatio"] < ms)
    for i, n in enumerate(names):
        m = (ep == i) & ok
        out["quiet"][n] = split(ev["ret"][m], qe[m], week[m], "все рецепты")
        for s_, nm in ((1, "long"), (-1, "short")):
            q = m & (edir == s_)
            out["quiet"][n][nm] = {k: v for k, v in split(ev["ret"][q], qe[q], week[q], nm).items() if k in ("diff", "t")}
    roster = np.array([x["group"] == "C" for x in recs])[rec]
    cand = np.array([bool(x["rule"]) for x in recs])[rec]
    qt = (c["volume"] < mv) & (c["volRatio"] < ms)
    okt = np.isfinite(c["volume"]) & np.isfinite(c["volRatio"])
    wt = np.floor((np.floor(c["t"] / D) + 3) / 7)
    out["quiet"]["roster"], out["quiet"]["roster_each"], out["quiet"]["roster_quarters"] = {}, {}, []
    for i, n in enumerate(names):
        m = closed & roster & okt & (period == i)
        out["quiet"]["roster"][n] = split(c["ret"][m], qt[m], wt[m], "состав демо")
    mh = closed & roster & okt & (period < 2)
    out["quiet"]["roster"]["history"] = split(c["ret"][mh], qt[mh], wt[mh], "состав демо, вся история")
    for j in np.unique(rec[mh]):
        m = mh & (rec == j)
        z = split(c["ret"][m], qt[m], wt[m], recs[j]["pair"].split("/")[0])
        out["quiet"]["roster_each"][z["label"]] = z
    quarter = np.array([int(np.datetime64(int(t), "ms").astype("datetime64[M]").astype(int)) // 3 for t in c["t"]])
    for q in np.unique(quarter[mh]):
        m = mh & (quarter == q)
        if qt[m].sum() >= 5 and (~qt[m]).sum() >= 5:
            out["quiet"]["roster_quarters"].append([f"{1970 + q // 4}-Q{q % 4 + 1}", int(qt[m].sum()), r(c["ret"][m & qt].mean()), int((~qt[m]).sum()), r(c["ret"][m & ~qt].mean())])
    mq = np.array([int(np.datetime64(int(d), "D").astype("datetime64[M]").astype(int)) for d in uk[:, 2]])
    out["quiet"]["months"] = [[str(np.datetime64(int(x), "M")), int((ok & qe & (mq == x) & (ep < 2)).sum()), r(ev["ret"][ok & qe & (mq == x) & (ep < 2)].mean()),
                              int((ok & ~qe & (mq == x) & (ep < 2)).sum()), r(ev["ret"][ok & ~qe & (mq == x) & (ep < 2)].mean())]
                             for x in np.unique(mq[ep < 2]) if (ok & qe & (mq == x) & (ep < 2)).sum() >= 30 and (ok & ~qe & (mq == x) & (ep < 2)).sum() >= 30]
    # share of quiet entries by week: was the last week unusually quiet?
    out["quiet"]["share"] = {n: r(100 * qe[ok & (ep == i)].mean(), 1) for i, n in enumerate(names)}
    dm = [(z["pnl"], z.get("volume"), z.get("volRatio"), z["id"]) for z in meta["demo"]]
    out["quiet"]["demo"] = {"quiet": [x[3] for x in dm if x[1] < mv and x[2] < ms], "rest": [x[3] for x in dm if not (x[1] < mv and x[2] < ms)],
                            "pnl_quiet": r(sum(x[0] for x in dm if x[1] < mv and x[2] < ms), 2), "pnl_rest": r(sum(x[0] for x in dm if not (x[1] < mv and x[2] < ms)), 2)}
    # 4. market or strategy
    out["alpha"] = {}
    for i, n in enumerate(names):
        for label, m in (("все", ep == i), ("лонги", (ep == i) & (edir == 1)), ("шорты", (ep == i) & (edir == -1))):
            m = m & np.isfinite(ev["mkt"])
            if m.sum() < 50:
                continue
            y, x = ev["ret"][m], ev["mkt"][m]
            b, _, _ = cluster(y, x, week[m])
            z = mean_t(y - b * x, week[m])
            out["alpha"].setdefault(label, {})[n] = {"beta": r(b), "alpha": z["mean"], "t": z["t"], "raw": r(y.mean()), "mkt": r(x.mean()),
                                                     "r2": r(np.corrcoef(x, y)[0, 1] ** 2)}
    for label, sel in (("состав демо", roster), ("кандидаты по истории", cand)):
        for i, n in enumerate(names):
            m = closed & sel & (period == i) & np.isfinite(c["mkt"])
            if m.sum() < 8:
                continue
            y, x = c["ret"][m], c["mkt"][m]
            b = np.polyfit(x, y, 1)[0]
            z = mean_t(y - b * x, wt[m])
            out["alpha"].setdefault(label, {})[n] = {"beta": r(b), "alpha": z["mean"], "t": z["t"], "raw": r(y.mean()), "mkt": r(x.mean()), "n": int(m.sum())}
    # 5. other exits from the same entries (paired)
    out["exits"] = {}
    for k in ("noTrail", "halfStop", "wideStop", "noTarget", "stale"):
        row = {}
        for label, sel in (("все", np.ones(len(rec), bool)), ("состав", roster)):
            for i, n in enumerate(names):
                m = closed & sel & (period == i) & np.isfinite(c[k])
                if not m.any():
                    continue
                kk = np.stack([c["coin"][m], c["dir"][m], np.floor(c["t"][m] / D)], 1)
                u, iv = np.unique(kk, axis=0, return_inverse=True)
                iv = iv.ravel()
                nn = np.bincount(iv)
                base, var = np.bincount(iv, c["ret"][m]) / nn, np.bincount(iv, c[k][m]) / nn
                z = mean_t(var - base, np.floor((u[:, 2] + 3) / 7))
                row.setdefault(label, {})[n] = {"n": z["n"], "base": r(base.mean()), "variant": r(var.mean()), "diff": z["mean"], "t": z["t"],
                                                "basePf": stats(base)["pf"], "variantPf": stats(var)["pf"]}
        out["exits"][k] = row


def third(out, c, closed, period, recs, rec, names, fam):
    """The third step: what a strategy earns itself, without the market."""
    own, hedged = c["ret"] - c["mkt"], c["ret"] - c["btcIn"] - .11
    day, wk = np.floor(c["t"] / D), np.floor((np.floor(c["t"] / D) + 3) / 7)
    ok = closed & np.isfinite(own) & np.isfinite(hedged)

    def grp(sel):
        row = {}
        for i, n in enumerate(names):
            m = ok & sel & (period == i)
            if m.sum() < 5:
                continue
            kk = np.stack([c["coin"][m], c["dir"][m], day[m]], 1)
            u, iv = np.unique(kk, axis=0, return_inverse=True)
            iv = iv.ravel()
            nn, g = np.bincount(iv), np.floor((u[:, 2] + 3) / 7)
            row[n] = {}
            for nm, v in (("ret", c["ret"]), ("own", own), ("hedged", hedged)):
                e = np.bincount(iv, v[m]) / nn
                z = mean_t(e, g)
                row[n][nm] = {**z, "pf": stats(e)["pf"], "win": stats(e)["win"], "sd": r(e.std(), 2)}
        return row
    side, roster = c["dir"], np.array([x["group"] == "C" for x in recs])[rec]
    out["own"] = {"все": grp(np.ones(len(rec), bool)), "лонги": grp(side == 1), "шорты": grp(side == -1), "состав": grp(roster),
                  "состав, лонги": grp(roster & (side == 1)), "состав, шорты": grp(roster & (side == -1))}
    for f in sorted(set(fam)):
        out["own"][f], out["own"][f + ", лонги"], out["own"][f + ", шорты"] = grp(fam == f), grp((fam == f) & (side == 1)), grp((fam == f) & (side == -1))
    # every recipe
    order = np.argsort(rec, kind="stable")
    cut = np.searchsorted(rec[order], np.arange(len(recs) + 1))
    rows, acc = [], {"🟢": [], "🟡": [], "🔴": []}
    for j, x in enumerate(recs):
        q = order[cut[j]:cut[j + 1]]
        q = q[ok[q]]
        a, b, f = (q[period[q] == i] for i in range(3))
        z = mean_t(own[b], wk[b])
        sa, sb = stats(c["ret"][a]), stats(c["ret"][b])
        good = len(a) and len(b) >= 20 and sa["mean"] > 0 and sb["mean"] > 0 and (z["t"] or 0) >= 2
        bad = len(b) and (sb["mean"] <= 0 or z["mean"] <= 0)
        v = "🟢" if good else "🔴" if bad else "🟡"
        if len(f):
            acc[v].append((float(c["ret"][f].mean()), float(own[f].mean()), int(c["coin"][f][0])))
        rows.append({"id": x["id"], "pair": x["pair"], "group": x["group"], "strategy": x["strategy"], "timeframe": x["timeframe"], "params": x["params"],
                     "v": v, "rule": x["rule"], "search": [sa["n"], sa.get("mean"), sa.get("pf")], "check": [sb["n"], sb.get("mean"), sb.get("pf"), sb.get("win")],
                     "own": [z["mean"], z["t"]], "short": r((c["dir"][b] == -1).mean(), 2) if len(b) else None, "forward": [int(len(f)), r(c["ret"][f].sum()) if len(f) else 0, r(own[f].sum()) if len(f) else 0]})
    out["recipes"] = rows
    out["verdicts"] = {}
    for v, lst in acc.items():
        t = np.array(lst) if lst else np.zeros((0, 3))
        n = sum(x["v"] == v for x in rows)
        out["verdicts"][v] = {"recipes": n, "traded": len(t), "ret": r(t[:, 0].mean()) if len(t) else None, "own": r(t[:, 1].mean()) if len(t) else None,
                              "coin_t": mean_t(t[:, 0], t[:, 2])["t"] if len(t) else None, "own_t": mean_t(t[:, 1], t[:, 2])["t"] if len(t) else None,
                              "positive": r(100 * (t[:, 0] > 0).mean(), 1) if len(t) else None}


def main(src, dst, fwd_dst):
    meta = json.loads((src / "meta.json").read_text())
    cols = meta["cols"]
    a = np.fromfile(src / "rows.bin", dtype=np.float64).reshape(-1, len(cols))
    c = {k: a[:, i] for i, k in enumerate(cols)}
    recs, why = meta["recs"], meta["why"]
    rec = c["rec"].astype(int)
    fam = np.array([x["strategy"] if x["strategy"] != "external_frozen" else "macd" for x in recs])[rec]
    tf = np.array([x["timeframe"] for x in recs])[rec]
    closed = c["why"] != why.index("open")
    period = np.where(c["phase"] == 1, 2, np.where(c["t"] < SPLIT, 0, 1))
    names = ["search", "check", "forward"]
    # events: coin × side × entry day (the mean of its trades)
    ek = np.stack([c["coin"], c["dir"], np.floor(c["t"] / D), period], 1)[closed]
    uk, inv = np.unique(ek, axis=0, return_inverse=True)
    inv = inv.ravel()
    cnt = np.bincount(inv).astype(float)

    def em(v):
        v = v[closed]
        ok = np.isfinite(v)
        n = np.bincount(inv, ok.astype(float), minlength=len(uk))
        return np.where(n > 0, np.bincount(inv, np.where(ok, v, 0), minlength=len(uk)) / np.maximum(n, 1), np.nan)

    ev = {k: em(c[k]) for k in [*FEATS, "ret", "mkt", "btcIn", "after24", "mfe", "mae"]}
    ep, week, edir = uk[:, 3].astype(int), np.floor((uk[:, 2] + 3) / 7), uk[:, 1]
    out = {"end": meta["end"], "check": meta["check"], "bad": meta["bad"][:20], "trades": {}, "events": {}}
    for i, n in enumerate(names):
        out["trades"][n] = stats(c["ret"][closed & (period == i)])
        out["events"][n] = stats(ev["ret"][ep == i])

    # 1. features
    out["features"] = []
    for k, title in FEATS.items():
        v, base = ev[k], ev[k][(ep == 0) & np.isfinite(ev[k])]
        if len(base) < 100:
            continue
        cuts = np.quantile(base, [.2, .4, .6, .8])
        b = np.where(np.isfinite(v), np.searchsorted(cuts, v, side="right"), -1)
        row = {"key": k, "title": title, "cuts": [r(x, 4) for x in cuts]}
        for i, n in enumerate(names):
            m = ep == i
            s = m & ((b == 4) | (b == 0))
            d, t, w = cluster(ev["ret"][s], (b[s] == 4).astype(float), week[s])
            row[n] = {"bins": [r(ev["ret"][m & (b == q)].mean()) if (m & (b == q)).any() else None for q in range(5)],
                      "win": [r(100 * (ev["ret"][m & (b == q)] > 0).mean(), 1) if (m & (b == q)).any() else None for q in range(5)],
                      "n": [int((m & (b == q)).sum()) for q in range(5)], "diff": r(d), "t": r(t, 2), "weeks": w}
            for s_, nm in ((1, "long"), (-1, "short")):
                q = s & (edir == s_)
                d2, t2, _ = cluster(ev["ret"][q], (b[q] == 4).astype(float), week[q])
                row[n][nm] = [r(d2), r(t2, 2)]
            w1, l1 = m & (ev["ret"] > 0), m & (ev["ret"] <= 0)
            row[n]["winners"], row[n]["losers"] = r(np.nanmedian(v[w1]) if w1.any() else np.nan, 4), r(np.nanmedian(v[l1]) if l1.any() else np.nan, 4)
        s0, s1 = row["search"], row["check"]
        row["confirmed"] = bool(s0["t"] and s1["t"] and abs(s0["t"]) >= 3 and abs(s1["t"]) >= 2 and s0["t"] * s1["t"] > 0)
        out["features"].append(row)

    # 2. categories (trades collapsed to events inside each category)
    def cat(label, values, mask=None):
        res = []
        for x in values:
            row = {"key": str(x)}
            for i, n in enumerate(names):
                m = closed & (period == i) & (label == x)
                if mask is not None:
                    m &= mask
                if not m.any():
                    row[n] = {"n": 0}
                    continue
                kk = np.stack([c["coin"][m], c["dir"][m], np.floor(c["t"][m] / D)], 1)
                u, iv = np.unique(kk, axis=0, return_inverse=True)
                iv = iv.ravel()
                e = np.bincount(iv, c["ret"][m]) / np.bincount(iv)
                wk = np.floor((u[:, 2] + 3) / 7)
                g, gi = np.unique(wk, return_inverse=True)
                sums = np.bincount(gi, e - e.mean())
                se = np.sqrt((sums ** 2).sum() * len(g) / max(len(g) - 1, 1)) / len(e) if len(g) > 2 else np.nan
                row[n] = {**stats(e), "trades": int(m.sum()), "t": r(e.mean() / se, 2) if np.isfinite(se) and se > 0 else None}
            res.append(row)
        return res
    fams, tfs = sorted(set(fam)), ["1h", "2h", "4h", "6h", "12h"]
    out["family"] = cat(fam, fams)
    out["family_long"], out["family_short"] = cat(fam, fams, c["dir"] == 1), cat(fam, fams, c["dir"] == -1)
    out["timeframe"] = cat(tf, tfs)
    out["side"] = cat(c["dir"].astype(int), [1, -1])
    hour = (c["t"] // H % 24).astype(int)
    out["hour"] = cat(hour // 4 * 4, range(0, 24, 4))
    out["weekday"] = cat(((c["t"] // D + 3) % 7).astype(int), range(7))
    for nm, v, cut in (("btc30", c["btc30"] * c["dir"], (-10, 10)), ("btc7", c["btc7"] * c["dir"], (-5, 5))):
        reg = np.where(v < cut[0], "падение", np.where(v > cut[1], "рост", "боковик"))
        out["regime_" + nm] = {"long": cat(reg, ["падение", "боковик", "рост"], c["dir"] == 1),
                               "short": cat(reg, ["падение", "боковик", "рост"], c["dir"] == -1)}
    out["exit"] = cat(c["why"].astype(int), range(4))
    for x in out["exit"]:
        x["key"] = why[int(x["key"])]

    # 3. after the fact: how losers lost, how winners won, what the price did after the exit
    out["why"] = {}
    for i, n in enumerate(names):
        m = closed & (period == i)
        lose, win = m & (c["ret"] <= 0), m & (c["ret"] > 0)
        if not lose.any():
            continue
        z = {"losers": {"сразу против": r(100 * (c["mfe"][lose] < .5).mean(), 1), "между": r(100 * ((c["mfe"][lose] >= .5) & (c["mfe"][lose] < 1)).mean(), 1),
                        "была в плюсе и вернула": r(100 * (c["mfe"][lose] >= 1).mean(), 1), "съели издержки": r(100 * (c["gross"][lose] > 0).mean(), 1),
                        "рынок шёл против": r(100 * (c["mkt"][lose] < 0).mean(), 1), "рынок, %": r(np.nanmean(c["mkt"][lose])), "BTC, %": r(np.nanmean(c["btcIn"][lose])),
                        "часов": r(np.median((c["tx"] - c["t"])[lose]) / H, 1)},
             "winners": {"рынок шёл за": r(100 * (c["mkt"][win] > 0).mean(), 1), "рынок, %": r(np.nanmean(c["mkt"][win])), "BTC, %": r(np.nanmean(c["btcIn"][win])),
                         "худший ход, R": r(np.nanmedian(c["mae"][win]), 2), "часов": r(np.median((c["tx"] - c["t"])[win]) / H, 1)},
             "after24": {}, "corr": {}}
        for q, x in enumerate(why[:4]):
            s = m & (c["why"] == q) & np.isfinite(c["after24"])
            if s.sum() > 20:
                kk = np.stack([c["coin"][s], c["dir"][s], np.floor(c["tx"][s] / D)], 1)
                u, iv = np.unique(kk, axis=0, return_inverse=True)
                iv = iv.ravel()
                e = np.bincount(iv, np.clip(c["after24"][s], -5, 5)) / np.bincount(iv)
                wk = np.floor((u[:, 2] + 3) / 7)
                _, gi = np.unique(wk, return_inverse=True)
                sm = np.bincount(gi, e - e.mean())
                se = np.sqrt((sm ** 2).sum()) / len(e)
                z["after24"][x] = {"n": len(e), "R": r(e.mean()), "t": r(e.mean() / se, 2) if se > 0 and len(sm) > 2 else None, "back": r(100 * (e > 0).mean(), 1)}
        mm = ep == i
        for q in ("mkt", "btcIn"):
            s = mm & np.isfinite(ev[q])
            z["corr"][q] = r(np.corrcoef(ev[q][s], ev["ret"][s])[0, 1]) if s.sum() > 20 else None
        out["why"][n] = z

    # 4. all features together
    from sklearn.ensemble import HistGradientBoostingRegressor
    Xm = np.column_stack([ev[k] for k in FEATS] + [edir])
    y = np.clip(ev["ret"], *np.quantile(ev["ret"][ep == 0], [.01, .99]))
    mdl = HistGradientBoostingRegressor(max_depth=3, max_iter=150, learning_rate=.04, min_samples_leaf=200, l2_regularization=5, random_state=1)
    mdl.fit(Xm[ep == 0], y[ep == 0])
    p = mdl.predict(Xm)
    cuts = np.quantile(p[ep == 0], [.2, .4, .6, .8])
    b = np.searchsorted(cuts, p, side="right")
    out["model"] = {}
    for i, n in enumerate(names):
        m = ep == i
        s = m & ((b == 4) | (b == 0))
        d, t, w = cluster(ev["ret"][s], (b[s] == 4).astype(float), week[s])
        out["model"][n] = {"bins": [r(ev["ret"][m & (b == q)].mean()) if (m & (b == q)).any() else None for q in range(5)],
                           "n": [int((m & (b == q)).sum()) for q in range(5)], "diff": r(d), "t": r(t, 2)}

    second(out, c, ev, ep, week, edir, uk, inv, closed, period, recs, rec, names, meta)
    third(out, c, closed, period, recs, rec, names, fam)
    out["demo"] = meta["demo"]
    out["missingDemo"] = [z["id"] for z in meta["missingDemo"]]
    dst.write_text(json.dumps(out, ensure_ascii=False))
    f = c["phase"] == 1
    fwd_dst.write_text(json.dumps({"cols": cols, "why": why, "pairs": meta["pairs"], "recs": [{k: x[k] for k in ("id", "pair", "group", "strategy", "timeframe", "rule")} for x in recs],
                                   "rows": [[None if not np.isfinite(v) else round(float(v), 4) for v in row] for row in a[f]]}, ensure_ascii=False, separators=(",", ":")))
    print("EVENTS", {n: int((ep == i).sum()) for i, n in enumerate(names)}, "mean trades/event", round(cnt.mean(), 2))
    for x in out["features"]:
        print(x["key"], "search", x["search"]["diff"], x["search"]["t"], "check", x["check"]["diff"], x["check"]["t"], "fwd", x["forward"]["diff"], x["confirmed"])
    print("MODEL", json.dumps(out["model"]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))

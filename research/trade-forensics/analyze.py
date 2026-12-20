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
                z["after24"][x] = {"n": len(e), "R": r(e.mean()), "t": r(e.mean() / se, 2) if se > 0 else None, "back": r(100 * (e > 0).mean(), 1)}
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

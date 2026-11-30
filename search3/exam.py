"""The selection exam's merge: S0 / S3 / the random base / cash out of `screener/exam.js` results, the bot's portfolio
limits, daily P&L, the statistics per stage and the verdict (research/search3/protocol.json `exam`)."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import numpy as np

from search3 import protocol as PR
from search3 import stats as S

log = logging.getLogger("search3.exam")

DAY_MS = PR.DAY_MS
FEE_BP, SLIP_BP = 5.5, (2.0, 5.0, 10.0, 25.0)
MAX_OPEN, MAX_SIDE = 80, 40
DRAWS = 100
TOP_CAND = 50
MIN_POOLED_TRADES = 60


def key(c: dict) -> str:
    return json.dumps([c["strategy"], c["timeframe"], c["params"], c["exits"]], sort_keys=True)


def desk_score(p: dict) -> float:
    a = p.get("A") or {}
    years = max(float(a.get("years") or 0) or 1.0, 0.5)
    net = float(a.get("net") or 0.0)
    dd = max(float(a.get("dd") or 0.0), 1.0)
    cagr = ((1 + net / 100) ** (1 / years) - 1) * 100 if net > -100 else -100.0
    return cagr / dd * max(float(p.get("r2") or 0.0), 0.0)


def s0_eligible(passers: list[dict]) -> list[dict]:
    """The universe merge's candidates of a coin: profitable on the search years with a positive desk score."""
    out = []
    for p in passers:
        ds = desk_score(p)
        if ds > 0 and float((p.get("A") or {}).get("net") or 0) > 0:
            out.append(p | {"desk_score": ds})
    out.sort(key=lambda p: (-p["desk_score"], -float(p.get("score") or 0)))
    return out


def cost_bp(bucket: int, stress: float = 1.0) -> float:
    return 2 * (FEE_BP + SLIP_BP[max(0, min(3, int(bucket)))]) * stress


def net_bp(tr: list, stress: float = 1.0) -> float:
    return tr[2] * (tr[4] / tr[3] - 1) * 1e4 + tr[5] - cost_bp(tr[6], stress)


def portfolio(rows: list[tuple]) -> list[int]:
    """rows (et, xt, dir, coin) → accepted indices (screener/s3lib.js `portfolio`, the same rules)."""
    order = sorted(range(len(rows)), key=lambda i: (rows[i][0], rows[i][3]))
    busy: dict[int, float] = {}
    open_: list[tuple[float, int]] = []
    acc, nL, nS = [], 0, 0
    for i in order:
        et, xt, d, coin = rows[i][:4]
        keep = []
        for x, dd in open_:
            if x <= et:
                if dd > 0:
                    nL -= 1
                else:
                    nS -= 1
            else:
                keep.append((x, dd))
        open_ = keep
        if busy.get(coin, -np.inf) > et:
            continue
        if len(open_) >= MAX_OPEN or (nL if d > 0 else nS) >= MAX_SIDE:
            continue
        open_.append((xt, d))
        if d > 0:
            nL += 1
        else:
            nS += 1
        busy[coin] = xt
        acc.append(i)
    return acc


class Book:
    """Daily accounting of a portfolio on the exam's day axis."""

    def __init__(self, day0: int, nd: int):
        self.day0, self.nd = day0, nd

    def run(self, trades: list[tuple[int, list]], stress: float = 1.0) -> dict:
        """trades: (coin, row) with row = [et, xt, dir, ep, xp, fundBp, bucket, reason, [day, bp, …]] (no costs in the bp)."""
        rows = [(r[0], r[1], r[2], c) for c, r in trades]
        acc = portfolio(rows)
        nd = self.nd
        pnl, ent, xn, xnet = np.zeros(nd), np.zeros(nd), np.zeros(nd), np.zeros(nd)
        for i in acc:
            c, r = trades[i]
            half = cost_bp(r[6], stress) / 2
            inc = r[8]
            for j in range(0, len(inc), 2):
                d = int(inc[j])
                if 0 <= d < nd:
                    pnl[d] += inc[j + 1] / MAX_OPEN
            de, dx = int(r[0] // DAY_MS - self.day0), int(r[1] // DAY_MS - self.day0)
            if 0 <= de < nd:
                pnl[de] -= half / MAX_OPEN
                ent[de] += 1
            if 0 <= dx < nd:
                pnl[dx] -= half / MAX_OPEN
                xn[dx] += 1
                xnet[dx] += net_bp(r, stress)
        return {"pnl": pnl, "ent": ent, "xn": xn, "xnet": xnet, "accepted": [trades[i] for i in acc], "raw": len(trades)}


# ---------------------------------------------------------------------------- selection
def index_a(results: list[dict]) -> dict[int, dict[str, dict]]:
    """window k → coin → the coin's result at that date."""
    out: dict[int, dict[str, dict]] = {}
    for r in results:
        if r.get("eligible"):
            out.setdefault(int(r["k"]), {})[r["pair"]] = r
    return out


def candidates(a_idx: dict[int, dict[str, dict]], wins: list[dict]) -> dict:
    """S3 stage 1: per date the 50 unique best S0-eligible passers over all coins."""
    out = {}
    for w in wins:
        rows = []
        for pair, r in a_idx.get(w["k"], {}).items():
            for p in s0_eligible(r.get("passers") or []):
                rows.append((p["desk_score"], pair, p))
        rows.sort(key=lambda x: (-x[0], x[1]))
        seen, top = set(), []
        for _, _, p in rows:
            k = key(p)
            if k in seen:
                continue
            seen.add(k)
            top.append({kk: p[kk] for kk in ("strategy", "timeframe", "params", "exits")})
            if len(top) >= TOP_CAND:
                break
        if top:
            out[str(w["anchor"])] = top
    return {"anchors": out}


def s3_choice(c_rows: list[dict], cands: list[dict]) -> dict:
    """S3 stage 2 at one date: pooled daily net of every candidate over all coins before the date → Newey–West t."""
    n = len(cands)
    length = max((max((d[0] for x in (r.get("cand") or []) if x for d in x["daily"]), default=0) for r in c_rows), default=0) + 1
    vec, trades = np.zeros((n, max(length, 1))), np.zeros(n)
    for r in c_rows:
        for i, x in enumerate(r.get("cand") or []):
            if not x:
                continue
            for d, v in x["daily"]:
                if 0 <= d < vec.shape[1]:
                    vec[i, d] += v
            trades[i] += x["trades"]
    ts = []
    for i in range(n):
        st = S.nw(vec[i])
        ts.append(st["t"] if trades[i] >= MIN_POOLED_TRADES and st["mean"] > 0 else -np.inf)
    best = int(np.argmax(ts)) if n and np.isfinite(max(ts)) else None
    return {"winner": best, "t": [round(float(t), 3) if np.isfinite(t) else None for t in ts], "trades": trades.tolist()}


# ---------------------------------------------------------------------------- the exam
def run(a_results: list[dict], c_results: list[dict], cands: dict, anchors: dict, data_end: int, sealed_open: bool,
        frozen: dict | None = None) -> dict:
    """Everything the report needs: portfolios, stages, verdict, windows, details. `sealed_open` – choices written
    and every sealed window complete; `frozen` – forward picks frozen earlier (date → picks)."""
    day0, nd = anchors["day0"], anchors["nd"]
    book = Book(day0, nd)
    wins = [w for w in anchors["windows"]]
    a_idx = index_a(a_results)
    c_idx: dict[int, list[dict]] = {}
    for r in c_results:
        if r.get("eligible"):
            c_idx.setdefault(int(r["k"]), []).append(r)
    pairs = sorted({r["pair"] for r in a_results})
    ci = {p: i for i, p in enumerate(pairs)}
    frozen = frozen or {}
    s0_tr, s3_tr, s3_info, win_rows = [], [], {}, []
    s0_pick: dict[int, dict[str, dict]] = {}
    for w in wins:
        k = w["k"]
        picks = {}
        fz = frozen.get(str(w["anchor"]))
        for pair, r in a_idx.get(k, {}).items():
            el = s0_eligible(r.get("passers") or [])
            if fz is not None:
                want = (fz.get("S0") or {}).get(pair)
                el_by = {key(p): p for p in el}
                if want in el_by:
                    picks[pair] = el_by[want]
                continue
            if el:
                picks[pair] = el[0]
        s0_pick[k] = picks
        for pair, p in picks.items():
            s0_tr += [(ci[pair], row) for row in p.get("oos") or []]
        cl = cands["anchors"].get(str(w["anchor"])) or []
        ch = s3_choice(c_idx.get(k, []), cl) if cl else {"winner": None}
        if fz is not None:
            wk = (fz.get("S3") or {}).get("winner_key")
            ch["winner"] = next((j for j, c in enumerate(cl) if key(c) == wk), None) if wk else None
        s3_info[k] = ch | {"candidates": len(cl)}
        if ch.get("winner") is not None:
            for r in c_idx.get(k, []):
                x = (r.get("cand") or [None] * (ch["winner"] + 1))[ch["winner"]]
                if x and x.get("pass"):
                    s3_tr += [(ci[r["pair"]], row) for row in x.get("oos") or []]
        win_rows.append({"k": k, "anchor": w["anchor"], "end": w["end"], "stage": w["stage"], "eligible": len(a_idx.get(k, {})),
                         "with_pick": len(picks), "passers": sum(len(r.get("passers") or []) for r in a_idx.get(k, {}).values()),
                         "s3": None if ch.get("winner") is None else cl[ch["winner"]] | {"t": ch["t"][ch["winner"]]},
                         "s3_coins": sum(1 for r in c_idx.get(k, []) if ch.get("winner") is not None
                                         and ((r.get("cand") or [])[ch["winner"]] or {}).get("pass"))})

    S0 = book.run(s0_tr)
    S3 = book.run(s3_tr)
    S0s, S3s = book.run(s0_tr, 1.5), book.run(s3_tr, 1.5)

    # random bases: one random S0-eligible passer per coin per window (100 runs); S3 control: a random one of the 50
    base = np.zeros(nd)
    ctrl = np.zeros(nd)
    base_ent = np.zeros(nd)
    for draw in range(DRAWS):
        rng = np.random.default_rng(10_000 + draw)
        tr, tc = [], []
        for w in wins:
            for pair, r in sorted(a_idx.get(w["k"], {}).items()):
                el = s0_eligible(r.get("passers") or [])
                if el:
                    p = el[int(rng.integers(len(el)))]
                    tr += [(ci[pair], row) for row in p.get("oos") or []]
            cl = cands["anchors"].get(str(w["anchor"])) or []
            if cl:
                j = int(rng.integers(len(cl)))
                for r in c_idx.get(w["k"], []):
                    x = (r.get("cand") or [None] * (j + 1))[j]
                    if x and x.get("pass"):
                        tc += [(ci[r["pair"]], row) for row in x.get("oos") or []]
        b = book.run(tr)
        base += b["pnl"] / DRAWS
        base_ent += b["ent"] / DRAWS
        ctrl += book.run(tc)["pnl"] / DRAWS

    end_day = data_end // DAY_MS - day0          # days < end_day are complete
    def stage_days(st: str) -> tuple[int, int] | None:
        ws = [w for w in wins if w["stage"] == st]
        if not ws:
            return None
        a = min(w["anchor"] for w in ws) // DAY_MS - day0
        b = min(max(w["end"] for w in ws) // DAY_MS - day0, end_day)
        return (a, b) if b > a else None

    stages = {}
    for st in ("open", "sealed", "forward"):
        rng_ = stage_days(st)
        if rng_ is None:
            continue
        complete = all(w["end"] <= data_end for w in wins if w["stage"] == st)
        if st == "sealed" and not (sealed_open and complete):
            stages[st] = {"opened": False, "complete": complete, "days": [int(rng_[0]), int(rng_[1])]}
            continue
        a, b = rng_
        out = {"opened": True, "complete": complete, "days": [int(a), int(b)], "n_days": int(b - a)}
        for name, R, Rs in (("S0", S0, S0s), ("S3", S3, S3s)):
            s, bb = R["pnl"][a:b], base[a:b]
            vb, vc = S.nw(s - bb), S.nw(s)
            ref = ctrl[a:b] if name == "S3" else None
            ratio = S.ratio_ci(R["xnet"][a:b], R["xn"][a:b])
            trades_n = float(R["xn"][a:b].sum())
            out[name] = {
                "pnl_bp": round(float(s.sum()), 2), "base_bp": round(float(bb.sum()), 2),
                "vs_base": {k2: round(v, 4) for k2, v in vb.items()} | {"p": round(S.p_one_sided(vb["t"]), 5), "p_boot": round(S.boot_p(s - bb), 5)},
                "vs_cash": {k2: round(v, 4) for k2, v in vc.items()} | {"p": round(S.p_one_sided(vc["t"]), 5), "p_boot": round(S.boot_p(s), 5)},
                "bp_per_trade": [round(x, 2) for x in ratio], "trades": int(trades_n),
                "bp_per_trade_stress": round(float(Rs["xnet"][a:b].sum() / max(Rs["xn"][a:b].sum(), 1)), 2),
                "entries_per_day": round(float(R["ent"][a:b].sum() / max(b - a, 1)), 2),
                "empty_days": round(float((R["ent"][a:b] == 0).mean()), 3),
                "mde_bp_day": round(S.mde(vb["se"]), 3),
                "mde_bp_trade": round(S.mde(vb["se"]) * MAX_OPEN * (b - a) / trades_n, 1) if trades_n else None,
            }
            if ref is not None:
                vr = S.nw(s - ref)
                out[name]["vs_control"] = {k2: round(v, 4) for k2, v in vr.items()} | {"p": round(S.p_one_sided(vr["t"]), 5)}
        out["base"] = {"pnl_bp": round(float(base[a:b].sum()), 2), "entries_per_day": round(float(base_ent[a:b].sum() / max(b - a, 1)), 2)}
        stages[st] = out

    verdict = {}
    if stages.get("open", {}).get("opened"):
        o = stages["open"]
        ph = S.holm({k2: max(o[k2]["vs_base"]["p"], o[k2]["vs_cash"]["p"]) for k2 in ("S0", "S3")})
        for k2 in ("S0", "S3"):
            ok_open = o[k2]["vs_base"]["t"] >= 2 and o[k2]["vs_cash"]["t"] >= 2 and ph[k2]["reject"]
            sl = stages.get("sealed") or {}
            ok_sealed = None if not sl.get("opened") else (sl[k2]["vs_base"]["t"] >= 2 and sl[k2]["vs_cash"]["t"] >= 2)
            verdict[k2] = {"open": ok_open, "holm": ph[k2], "sealed": ok_sealed,
                           "can_select": bool(ok_open and ok_sealed) if ok_sealed is not None else None}

    # per window: P&L of each portfolio over the window's days (bp of capital)
    for row in win_rows:
        a, b = row["anchor"] // DAY_MS - day0, min(row["end"] // DAY_MS - day0, end_day)
        hide = row["stage"] == "sealed" and not stages.get("sealed", {}).get("opened")
        row["complete"] = row["end"] <= data_end
        if b <= a or hide:
            row.update({"S0": None, "S3": None, "base": None, "entries": None})
            continue
        row.update({"S0": round(float(S0["pnl"][a:b].sum()), 2), "S3": round(float(S3["pnl"][a:b].sum()), 2),
                    "base": round(float(base[a:b].sum()), 2), "entries": int(S0["ent"][a:b].sum())})

    first = min(w["anchor"] for w in wins) // DAY_MS - day0
    sealed0 = [w["anchor"] for w in wins if w["stage"] == "sealed"]
    last = end_day if stages.get("sealed", {}).get("opened") or not sealed0 else min(sealed0) // DAY_MS - day0
    curve = {name: [[int((day0 + d) * DAY_MS), round(float(v), 2)] for d, v in zip(range(first, last), np.cumsum(arr[first:last]), strict=True)]
             for name, arr in (("S0", S0["pnl"]), ("S3", S3["pnl"]), ("base", base))}
    picks_now = {str(w["anchor"]): {"S0": {p: key(x) for p, x in s0_pick.get(w["k"], {}).items()},
                                    "S3": {"winner_key": key(win_rows[i]["s3"]) if win_rows[i]["s3"] else None}}
                 for i, w in enumerate(wins) if w["stage"] == "forward"}
    return {"stages": stages, "verdict": verdict, "windows": win_rows, "curve": curve, "pairs": pairs,
            "trades": {"S0": _trades(S0, pairs, last + day0), "S3": _trades(S3, pairs, last + day0)},
            "s3": {str(k): {kk: v for kk, v in x.items() if kk != "t"} | {"best_t": (x.get("t") or [None])[x["winner"]] if x.get("winner") is not None else None}
                   for k, x in s3_info.items()},
            "forward_picks": picks_now,
            "counts": {"s0_raw": S0["raw"], "s0_accepted": len(S0["accepted"]), "s3_raw": S3["raw"], "s3_accepted": len(S3["accepted"])}}


def _trades(R: dict, pairs: list[str], last_day: int, keep: int = 3000) -> dict:
    rows = sorted(R["accepted"], key=lambda x: x[1][0])
    rows = [x for x in rows if x[1][0] // DAY_MS < last_day][-keep:]
    used = sorted({c for c, _ in rows})
    loc = {c: i for i, c in enumerate(used)}
    out = []
    for c, r in rows:
        g = r[2] * (r[4] / r[3] - 1) * 1e4
        cost = cost_bp(r[6])
        # [entry ms, exit ms, coin index, side, entry, exit, gross bp, cost bp, funding bp, net bp, stopped]
        out.append([int(r[0]), int(r[1]), loc[c], int(r[2]), float(f"{r[3]:.8g}"), float(f"{r[4]:.8g}"), round(g, 1), round(cost, 1),
                    round(-r[5], 1), round(g + r[5] - cost, 1), r[7] in (1, 3)])
    return {"pairs": [pairs[c] for c in used], "trades": out, "n": len(R["accepted"])}


def anchors_doc(now_ms: int) -> dict:
    wins = PR.windows(now_ms)
    day0 = min(w["anchor"] for w in wins) // DAY_MS - 40
    nd = (PR.F0 // DAY_MS + 900) - day0
    return {"history_days": 1200, "min_days": 900, "day0": int(day0), "nd": int(nd), "windows": wins, "created": time.time()}


def load_results(folder: Path, pattern: str) -> list[dict]:
    out = []
    for f in sorted(folder.rglob(pattern)):
        try:
            out += json.loads(f.read_text()).get("results") or []
        except (OSError, ValueError) as e:
            log.warning("%s: %s", f, e)
    return out

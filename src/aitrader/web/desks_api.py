"""Coin desks in the control room: which strategy trades which coin, its live record on that
coin, and the coin's list of best tested strategies for the owner to choose from."""

from __future__ import annotations

import time

from aitrader import demo_approvals
from aitrader import desks as D
from aitrader.lifecycle import OWNER_DEMO, Lifecycle
from aitrader.registry import Registry
from aitrader.util import parse_dt
from aitrader.web import names as N

_cache: dict = {}
CACHE_S = 600
# Owner-approved Demo experiments with a failed research exam: their figures come from the approval itself
# (`config/demo-approvals.json` → A). The 12.12 five (SIGN, RAYDIUM, CORE, DEXE, WAL) were missing here, so the
# «Стратегии» table showed dashes for them (owner, 14.12.2026: «Исправь отображение статистики»).
EXPERIMENT_FAMILIES = ("demo14_frozen", "demo_year_frozen", "atlas_frozen")


def _pf(xs: list[float]) -> float | None:
    g, lo = sum(x for x in xs if x > 0), -sum(x for x in xs if x < 0)
    return round(g / lo, 2) if lo > 0 else (None if not g else 99.0)


def evidence(life: Lifecycle) -> dict:
    """Every tested strategy's record per coin – a few hundred experiment results, so cached
    until the next lab import (or 10 minutes)."""
    key = (life.reg.kv_get("lab") or {}).get("last_import")
    hit = _cache.get("ev")
    if hit and hit[0] == key and time.time() - hit[1] < CACHE_S:
        return hit[2]
    ev = life.desk_evidence()
    _cache["ev"] = (key, time.time(), ev)
    return ev


def _live(reg: Registry, since: str | None) -> dict[tuple, list[float]]:
    """Closed trades per (strategy, coin) opened in this experiment (owner, 23.11: everything starts anew)."""
    out: dict[tuple, list[float]] = {}
    for r in reg.q("SELECT sleeve_id, pair, profit_abs, open_date FROM live_trades"):
        od = parse_dt(r.get("open_date"))
        if since and (od is None or od < parse_dt(since)):
            continue
        out.setdefault((r["sleeve_id"], r["pair"]), []).append(float(r["profit_abs"] or 0))
    return out


def _label(nm: dict, sid: str) -> dict:
    n = nm.get(sid) or {}
    return {"code": n.get("code"), "method": n.get("method") or sid}


def _on_coin(ev: dict, pair: str) -> dict[str, D.Option]:
    return {o.strategy: o for o in (ev or {}).get(pair, [])}


def overview(reg: Registry, open_trades: list[dict], sleeve_pairs: dict[str, list[str]] | None = None,
             ev: dict | None = None, passed_only: bool = False, assignments: list[dict] | None = None,
             approved_snapshot: dict | None = None) -> dict:
    """Each coin: its strategy (or the owner's strategies) and the guests trading it, every number
    on THIS coin only (owner, 23.11: figures across all of a strategy's coins blur the picture)."""
    st = reg.kv_get("desks") or {}
    nm = N.names(reg)
    live = _live(reg, st.get("created"))
    pos = {t.get("pair"): t for t in open_trades or [] if isinstance(t, dict)}
    sleeve_pairs = sleeve_pairs or {}
    runtime = {(r["id"], r["pair"]): r for r in assignments or []}
    coin_rows = dict(st.get("coins") or {})
    screen = reg.kv_get("universe_screen") or {}
    screen_coins = screen.get("coins") or {}
    past_passes = demo_approvals.pass_history(screen, approved_snapshot)
    uni = {c["id"]: c for xs in screen_coins.values()
           for c in xs or [] if isinstance(c, dict) and c.get("id")}
    if passed_only:
        passed = {sid: p["result"] for sid, p in past_passes.items()}
        passed.update({sid: c for sid, c in uni.items() if c.get("beats_luck") is True})
        for sid, c in passed.items():
            pair = c["pair"]
            d = coin_rows.get(pair) or {"pair": pair}
            picks = list(D.picks(d))
            if any(x["strategy"] == sid for x in picks):
                continue
            a = c.get("A") or {}
            picks.append({"strategy": sid, "family": c.get("family"), "timeframe": c.get("timeframe"),
                          "per_month": a.get("tpm"), "max_dd": float(a.get("dd") or 0) / 100,
                          "oos_trades": a.get("trades")})
            coin_rows[pair] = {**d, "picks": picks}
    from aitrader import tradfi
    for (sid, pair), active in runtime.items():
        if not sid or tradfi.is_tradfi(pair):
            continue
        d = coin_rows.get(pair) or {"pair": pair}
        picks = list(D.picks(d))
        if not any(p["strategy"] == sid for p in picks):
            picks.insert(0, {"strategy": sid, "timeframe": active["timeframe"], "manual": active["manual"]})
            coin_rows[pair] = {**d, "picks": picks}
    if assignments is None:
        for sid, (pair, timeframe, _method) in OWNER_DEMO.items():
            if pair in sleeve_pairs.get(sid, []):
                d = coin_rows.get(pair) or {"pair": pair}
                picks = [x for x in D.picks(d) if x["strategy"] != sid]
                picks.insert(0, {"strategy": sid, "timeframe": timeframe, "manual": True})
                coin_rows[pair] = {**d, "picks": picks}
    mine = {x["strategy"] for d in coin_rows.values() for x in D.picks(d)}
    from aitrader.web.chart import EH_INDEX
    histories = (reg.kv_get(EH_INDEX) or {}).get("configs") or {}
    experiments = {}
    for pair, results in (approved_snapshot or {}).get("coins", {}).items():
        for result in results:
            if (result.get("family") not in EXPERIMENT_FAMILIES or result.get("research_status") != "failed"
                    or result.get("beats_luck") is not False or result.get("pair") != pair):
                continue
            sid = result["id"]
            history = histories.get(sid) or {}
            exact = history.get("pair") == pair and all(history.get(key) == result.get(key)
                                                       for key in ("timeframe", "params", "exits"))
            experiments[(sid, pair)] = (result, history if exact else {})
            if not exact:
                continue
            desk = coin_rows.get(pair) or {"pair": pair}
            picks = list(D.picks(desk))
            if not any(p["strategy"] == sid for p in picks):
                coin_rows[pair] = {**desk, "picks": picks + [{"strategy": sid, "timeframe": result["timeframe"]}]}

    def hist(sid: str, pair: str) -> dict:
        if (sid, pair) in experiments or (runtime.get((sid, pair)) or {}).get("experimental") is True:
            row, history = experiments.get((sid, pair), ({}, {}))
            a = history.get("metrics") or row.get("A") or {}
            dd = a.get("dd")
            return {"pf": a.get("pf"), "ret_year": a.get("cagr"), "win": a.get("win"),
                    "per_month": a.get("tpm"), "max_dd": dd / 100 if dd is not None else None,
                    "backtest_trades": a.get("trades"), "years": (row.get("A") or {}).get("years"), "net": a.get("net"),
                    "tf_name": history.get("name") or row.get("name"),
                    "luck": False, "passed_at": None, "luck_x": None, "source": "experiment",
                    "experimental": True, "research_status": "failed"}
        current = uni.get(sid) or {}
        earlier = past_passes.get(sid) or {}
        c = current or earlier.get("result")
        if c and c.get("pair") == pair:
            a = c.get("A") or {}
            return {"pf": a.get("pf"), "ret_year": c.get("cagr"), "win": a.get("win"),
                    "backtest_trades": a.get("trades"), "years": a.get("years"),
                    "luck": current.get("beats_luck") is True, "passed_at": earlier.get("at"),
                    "luck_x": c.get("luck"), "source": "screen", "tf_name": c.get("name")}
        history = histories.get(sid) or {}
        if sid in OWNER_DEMO and history.get("pair") == pair:
            metrics = history.get("metrics") or {}
            dd = metrics.get("dd")
            return {"pf": metrics.get("pf"), "ret_year": metrics.get("cagr"), "win": metrics.get("win"),
                    "per_month": metrics.get("tpm"), "max_dd": dd / 100 if dd is not None else None,
                    "oos_trades": metrics.get("trades"), "luck": False, "luck_x": None, "source": "engine",
                    "tf_name": history.get("name")}
        o = (reg.one("SELECT oos FROM strategies WHERE id=?", (sid,)) or {}).get("oos") or {}
        w = o.get("win_rate")
        return {"pf": o.get("profit_factor"), "ret_year": round(o["annual_return"] * 100, 2) if o.get("annual_return") is not None else None,
                "win": round(w * 100, 1) if w is not None else None, "luck": False, "luck_x": None, "source": "walkforward"}

    def demo(sid: str, pair: str) -> dict:
        xs = live.get((sid, pair), [])
        return {"trades": len(xs), "pnl": round(sum(xs), 2), "pf": _pf(xs), "wins": sum(1 for v in xs if v > 0)}

    rows = []
    for pair, d in coin_rows.items():
        here = _on_coin(ev, pair)
        ps = []
        for x in D.picks(d):
            sid = x["strategy"]
            state = runtime.get((sid, pair)) or {}
            owner = OWNER_DEMO.get(sid)
            explicit = bool(state.get("manual") or (assignments is None and owner and owner[0] == pair
                                                    and pair in sleeve_pairs.get(sid, [])))
            label = _label(nm, sid)
            record = hist(sid, pair)
            if state.get("method"):
                label["method"] = state["method"]
            elif label["method"] == sid and record.get("tf_name"):
                label["method"] = record["tf_name"]
            ps.append({"id": sid, **label, "timeframe": state.get("timeframe") or x.get("timeframe"),
                       "bucket": x.get("bucket"), "per_month": x.get("per_month"), "pnl_month": x.get("pnl_month"),
                       "max_dd": x.get("max_dd"), "oos_trades": x.get("oos_trades"),
                       "manual": bool(explicit or (not passed_only and x.get("manual"))),
                       "previous_choice": bool(passed_only and x.get("manual") and not explicit),
                       "demo": demo(sid, pair), "demo_active": pair in sleeve_pairs.get(sid, []),
                       "demo_status": state.get("status"), "demo_position": state.get("position"), **record})
        ps.sort(key=lambda p: (not p["demo_active"], not p["demo_position"]))
        own = {p["id"] for p in ps}
        guests = []
        for sid in sorted(s for s, cs in sleeve_pairs.items() if pair in (cs or []) and s not in own and s in mine):
            o = here.get(sid)
            guests.append({"id": sid, **_label(nm, sid), "timeframe": o.timeframe if o else None,
                           "per_month": round(o.per_month, 2) if o else None,
                           "pnl_month": round(o.pnl_month, 2) if o else None, "oos_trades": o.trades if o else None,
                           "demo": demo(sid, pair)})
        guests.sort(key=lambda g: -(g["pnl_month"] or 0))
        t = pos.get(pair)
        rows.append({"pair": pair, "coin": D.coin_name(pair), "picks": ps, "guests": guests, "manual": bool(d.get("manual")),
                     "position": None if not t else {
                         "side": "short" if t.get("is_short") else "long", "tag": t.get("enter_tag"),
                         "guest": (t.get("enter_tag") in mine) and t.get("enter_tag") not in own,
                         **_label(nm, t.get("enter_tag") or ""), "profit_abs": t.get("profit_abs"),
                         "profit_ratio": t.get("profit_ratio"), "open_date": t.get("open_date")}})
    return {"epoch": st.get("epoch"), "created": st.get("created"), "summary": D.summary(coin_rows),
            "desks": rows, "tradfi": tradfi_rows(reg, sleeve_pairs, pos, demo)}


def tradfi_rows(reg: Registry, sleeve_pairs: dict[str, list[str]], pos: dict, demo) -> list[dict]:
    """The TradFi lane (stocks, ETFs, metals, oil): each instrument the bot follows, its strategy, the
    strategy's backtest on that instrument (the lab's Freqtrade year) and its demo record there."""
    from aitrader import tradfi
    from aitrader.web import chart
    cfg = reg.kv_get("tradfi_cfg") or {}
    store = reg.kv_get(chart.HISTORY_KEY) or {}
    nm = N.names(reg)
    out = []
    for sid, c in cfg.items():
        h = store.get(sid) or {}
        t0, t1 = chart._ms(h.get("from")), chart._ms(h.get("to"))
        days = (t1 - t0) / 86_400_000 if t0 and t1 else None
        for pair in sorted(sleeve_pairs.get(sid) or []):
            if not tradfi.is_tradfi(pair):
                continue
            rows = (h.get("pairs") or {}).get(pair)
            bt = chart.stats([float(r[5] or 0.0) for r in rows], days) if rows is not None else None
            inst = tradfi.INSTRUMENTS.get(pair) or {}
            t = pos.get(pair)
            out.append({"pair": pair, "coin": D.coin_name(pair), "name": inst.get("name"), "kind": inst.get("kind"),
                        "region": inst.get("region"), "id": sid, **_label(nm, sid), "timeframe": c.get("timeframe") or "4h",
                        "bt": bt, "demo": demo(sid, pair),
                        "position": None if not t else {"side": "short" if t.get("is_short") else "long",
                                                        "profit_abs": t.get("profit_abs")}})
    out.sort(key=lambda r: tradfi.priority(r["pair"]))
    return out


def options(life: Lifecycle, pair: str) -> dict:
    """The coin's list of best tested strategies, best first, with what is chosen now."""
    reg = life.reg
    st = reg.kv_get("desks") or {}
    chosen = {x["strategy"] for x in D.picks((st.get("coins") or {}).get(pair) or {})}
    elsewhere = {x["strategy"]: p for p, d in (st.get("coins") or {}).items() if p != pair for x in D.picks(d)}
    ev = evidence(life)
    cuts = tuple(st.get("cuts") or ()) or None
    opts = sorted((o for o in ev.get(pair, []) if o.qualifies()), key=lambda o: (-o.score, tuple(-x for x in o.rank)))
    if cuts is None:
        cuts = D.bucket_cuts(opts)
    nm = N.names(reg)
    rows = []
    for i, o in enumerate(opts, 1):
        r = reg.one("SELECT stage FROM strategies WHERE id=?", (o.strategy,)) or {}
        rows.append({"rank": i, "id": o.strategy, **_label(nm, o.strategy), "family": o.family, "timeframe": o.timeframe,
                     "bucket": D.bucket(o.per_month, cuts), "per_month": round(o.per_month, 2),
                     "pnl_month": round(o.pnl_month, 2), "max_dd": round(o.dd, 4), "score": round(o.score, 2),
                     "oos_trades": o.trades, "stage": r.get("stage"),
                     "chosen": o.strategy in chosen, "elsewhere": D.coin_name(elsewhere[o.strategy]) if o.strategy in elsewhere else None})
    return {"pair": pair, "coin": D.coin_name(pair), "options": rows}


def coins(life: Lifecycle) -> list[dict]:
    """Coins with at least one qualifying tested strategy, for adding a desk."""
    st = life.reg.kv_get("desks") or {}
    have = {p for p, d in (st.get("coins") or {}).items() if D.picks(d)}
    out = []
    for pair, xs in evidence(life).items():
        q = [o for o in xs if o.qualifies()]
        if q:
            out.append({"pair": pair, "coin": D.coin_name(pair), "options": len(q), "desk": pair in have,
                        "best_score": round(max(o.score for o in q), 2)})
    return sorted(out, key=lambda r: -r["best_score"])


def set_desk(life: Lifecycle, pair: str, ids: list[str]) -> dict:
    _cache.pop("ev", None)  # stages change: rebuild the evidence on the next request
    return life.set_desk(pair, ids)

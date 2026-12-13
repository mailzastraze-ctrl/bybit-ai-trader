"""Research-lab sync (server side).

Heavy research (hyperopt, walk-forward backtests) runs on GitHub Actions runners. The
live server stays light: it tells the lab what to work on (`build_state`), shows the
lab's live progress (`record_progress`) and imports the finished, gate-checked results
(`apply_import`). The learner then turns those results into new search directions,
which the next lab run picks up — a closed loop without heavy compute on the server.

Authentication: GitHub Actions OIDC tokens (no shared secret). A token is accepted only
if GitHub signed it, it was minted for our audience, and it belongs to the configured
repository's main branch.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import timedelta

from aitrader import demo_approvals, forward, tradfi
from aitrader.learner import Learner
from aitrader.lifecycle import DEPLOYED, Lifecycle
from aitrader.registry import Registry
from aitrader.research.generator import Generator
from aitrader.settings import Settings
from aitrader.util import iso, parse_dt, utcnow

log = logging.getLogger(__name__)

OIDC_ISSUER = "https://token.actions.githubusercontent.com"
OIDC_JWKS = OIDC_ISSUER + "/.well-known/jwks"
AUDIENCE = "aitrader-lab"
REVALIDATE_DAYS = 14
STALE_RUNNING_H = 3
_jwk_client = None
_jwk_lock = threading.Lock()


class LabAuthError(Exception):
    pass


def verify_oidc(token: str, repository: str, jwk_client=None) -> dict:
    """Validate a GitHub Actions OIDC token; returns its claims."""
    import jwt  # PyJWT (ships with freqtrade)

    global _jwk_client
    if not token:
        raise LabAuthError("missing token")
    if jwk_client is None:
        with _jwk_lock:
            if _jwk_client is None:
                _jwk_client = jwt.PyJWKClient(OIDC_JWKS, cache_keys=True, lifespan=3600)
            jwk_client = _jwk_client
    try:
        key = jwk_client.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=AUDIENCE, issuer=OIDC_ISSUER,
                            options={"require": ["exp", "iat", "iss", "aud"]})
    except Exception as e:  # noqa: BLE001
        raise LabAuthError(f"invalid token: {e}") from e
    if str(claims.get("repository", "")).lower() != repository.lower():
        raise LabAuthError(f"token belongs to {claims.get('repository')}")
    if claims.get("ref") != "refs/heads/main":
        raise LabAuthError(f"token minted for {claims.get('ref')}, not main")
    return claims


# ---------------------------------------------------------------------------- state
def _expire_lost_runs(reg: Registry) -> None:
    """Remote experiments whose progress stopped (runner cancelled/crashed) → failed."""
    cutoff = utcnow() - timedelta(hours=STALE_RUNNING_H)
    for r in reg.q("SELECT id, progress, started FROM experiments WHERE status='running'"):
        p = r.get("progress") if isinstance(r.get("progress"), dict) else {}
        if not p.get("remote"):
            continue
        ts = parse_dt(p.get("ts") or r.get("started"))
        if ts is None or ts < cutoff:
            reg.update("experiments", r["id"], {"status": "failed", "finished": iso(),
                                                "error": "research-lab run lost (no progress for 3h)"})


def revalidation_due(reg: Registry, now=None) -> list[dict]:
    now = now or utcnow()
    marks = reg.kv_get("revalidated") or {}
    out = []
    for st in reg.q("SELECT id, family, params, pairs, sides, stage, stage_since, oos FROM strategies "
                    "WHERE stage IN ('production','incubation','eligible') ORDER BY score DESC"):
        ref = parse_dt(marks.get(st["id"])) or parse_dt(st.get("stage_since"))
        if ref is not None and (now - ref).days >= REVALIDATE_DAYS:
            out.append({k: st[k] for k in ("id", "family", "params", "pairs", "sides", "stage")}
                       | {"timeframe": (st.get("oos") or {}).get("timeframe") or "1h"})
    return out


def refine_pool(reg: Registry, k: int = 5) -> list[dict]:
    """Research-backed strategies worth refining: positive live forward evidence first,
    then the best out-of-sample candidates. Random/boot placeholders are excluded."""
    rows = reg.q("SELECT id, family, params, pairs, sides, stage, score, oos, live FROM strategies "
                 "WHERE stage IN ('exploratory','exploration','incubation','eligible','production')")
    out = []
    for r in rows:
        if str(r["id"]).startswith(("boot-", "rnd-", "uni-")) or not r.get("pairs"):
            continue  # uni-: the engine's exact configuration on its coin; frozen for the desk experiment
        live = r.get("live") or {}
        if live.get("trades", 0) >= 5 and live.get("pnl", 0) < 0:
            continue  # live evidence says no – don't spend compute polishing it
        prio = (1 if live.get("trades", 0) >= 5 else 0, float(r.get("score") or 0))
        out.append((prio, {k: r.get(k) for k in ("id", "family", "params", "pairs", "sides", "stage", "score")}
                    | {"live": live, "timeframe": (r.get("oos") or {}).get("timeframe") or "1h"}))
    out.sort(key=lambda x: x[0], reverse=True)
    return [x[1] for x in out[:k]]


def purge_broken_runs(reg: Registry) -> int:
    """Experiments that never had pairs (a broken lab run) are not research – remove them."""
    rows = reg.q("SELECT id, spec FROM experiments WHERE status='failed'")
    bad = [r["id"] for r in rows if isinstance(r.get("spec"), dict) and not r["spec"].get("pairs")]
    with reg.conn() as c:
        for eid in bad:
            c.execute("DELETE FROM experiments WHERE id=?", (eid,))
    return len(bad)


def build_state(s: Settings, reg: Registry) -> dict:
    _expire_lost_runs(reg)
    if purge_broken_runs(reg):
        reg.event("research", "lab: removed experiments of a broken run (no pairs) from the research record")
    now = iso()
    learnings = [lr for lr in reg.q("SELECT id, scope, key, insight, adjustment, expires FROM learnings WHERE active=1")
                 if not lr.get("expires") or lr["expires"] > now]
    srs = [r["result"]["oos"]["daily_sharpe"] for r in
           reg.q("SELECT result FROM experiments WHERE status='done' AND finished >= ?",
                 (iso(utcnow() - timedelta(days=90)),))
           if isinstance(r.get("result"), dict) and isinstance(r["result"].get("oos"), dict)
           and "daily_sharpe" in r["result"]["oos"]]
    return {
        "ts": now,
        "paused": bool(reg.kv_get("research_paused", False)),
        "family_stats": Generator(s, reg).family_stats(),
        "learnings": learnings,
        "revalidate": revalidation_due(reg),
        "refine": refine_pool(reg),
        "deployed": [{"id": r["id"], "family": r["family"], "stage": r["stage"], "pairs": r.get("pairs"),
                      "live": r.get("live")} for r in reg.strategies(DEPLOYED)],
        "server_trials_90d": len(srs),
        "universe": reg.kv_get("universe"),
        "shadow": _book_scheduled(reg),
        "history": history_book(reg, tradfi_max=getattr(s.lifecycle, "tradfi_max", 60)),
        "engine_book": engine_book(reg, demo_approvals.snapshot(s.config_dir)),
        "external_tests": external_tests(reg),
        "screen_tested": screen_tested(reg),
    }


def _book_scheduled(reg: Registry) -> list[dict]:
    """The forward book for this lab run; every entry is scheduled (the v3 coverage denominator)."""
    book = forward.book(reg)
    try:
        from aitrader import forward3
        forward3.note_scheduled(reg, book)
    except Exception as ex:  # noqa: BLE001 – bookkeeping must never stop a lab run
        log.warning("forward v3: schedule not stored: %s", ex)
    return book


HISTORY_REFRESH_DAYS = 7  # the year on the charts moves on: each strategy's history is redone weekly
HISTORY_PER_RUN = 40     # strategies whose chart history one lab run backtests (missing ones first)


def history_book(reg: Registry, now=None, tradfi_max: int = 60) -> list[dict]:
    """The strategies trading on demo (coin desks with frozen parameters, the TradFi lane) whose year of
    Freqtrade backtest trades for the owner's charts is missing, older than a week or made with other
    parameters/coins (`shadow.history`). Universe configurations with an engine backtest
    (`engine_history`, desk-history.yml: their whole record, the run their figures come from) are not
    run again here."""
    import hashlib
    import json as _json

    from aitrader import desks as D
    from aitrader.web.chart import EH_INDEX, HISTORY_KEY
    now = now or utcnow()
    have = reg.kv_get(HISTORY_KEY) or {}
    engine = (reg.kv_get(EH_INDEX) or {}).get("configs") or {}
    seen: dict[str, dict] = {}
    for pair, d in ((reg.kv_get("desks") or {}).get("coins") or {}).items():
        for x in D.picks(d):
            sid = x.get("strategy")
            if not sid or not x.get("family") or sid in engine:
                continue
            e = seen.setdefault(sid, {"id": sid, "family": x["family"], "params": x.get("params") or {},
                                      "timeframe": x.get("timeframe") or "1h", "sides": x.get("sides") or ["long", "short"],
                                      "pairs": []})
            for p in [pair, *sorted((x.get("coin_scores") or {}).keys())]:
                if p not in e["pairs"] and not tradfi.is_tradfi(p):
                    e["pairs"].append(p)
    # the TradFi lane (owner 23.11 / 29.11): each configuration on the instruments it trades on demo
    for c in (reg.kv_get("tradfi_cfg") or {}).values():
        if not c.get("id") or not c.get("family"):
            continue
        pairs = tradfi_demo_pairs(c, tradfi_max)
        if pairs:
            seen[c["id"]] = {"id": c["id"], "family": c["family"], "params": c.get("params") or {},
                             "timeframe": c.get("timeframe") or "4h", "sides": c.get("sides") or ["long", "short"],
                             "pairs": pairs, "tradfi": True}
    out = []
    for e in seen.values():
        e["params_key"] = hashlib.sha1(_json.dumps([e["params"], sorted(e["pairs"]), e["timeframe"]],
                                                   sort_keys=True).encode()).hexdigest()[:12]
        h = have.get(e["id"]) or {}
        ts = parse_dt(h.get("ts"))
        if h.get("params_key") == e["params_key"] and ts is not None and (now - ts).days < HISTORY_REFRESH_DAYS:
            continue
        out.append((0 if not h else 1, e))
    # missing charts first; at most HISTORY_PER_RUN per lab run (the shadow job must keep its budget for
    # the forward test)
    return [e for _k, e in sorted(out, key=lambda kv: kv[0])][:HISTORY_PER_RUN]


def tradfi_demo_pairs(c: dict, tradfi_max: int = 60) -> list[str]:
    """What a TradFi lane configuration trades on demo (as Lifecycle.tradfi_demo_pairs)."""
    if c.get("demo_all"):
        skip = set(c.get("demo_exclude") or [])
        return sorted((p for p in tradfi.all_pairs() if p not in skip), key=tradfi.priority)[:max(0, int(tradfi_max))]
    return [p for p in (c.get("demo_pairs", c.get("pairs")) or []) if tradfi.is_tradfi(p)]


def engine_book(reg: Registry, approvals: dict | None = None) -> list[dict]:
    """Universe configurations whose engine backtest the charts need (desk-history.yml): every one on
    the screen's list of best per coin, every one a desk trades (a later screen may have dropped it) and every
    strategy the demo admits (config/demo-approvals.json – owner, 07.12.2026: «добавь уже наконец для абсолютно всех
    стратегий график доходности … он не добавляется автоматически … когда стратегия добавляется в компанию»)."""
    from aitrader import desks as D
    from aitrader.lifecycle import OWNER_DEMO
    keys = ("id", "pair", "timeframe", "strategy", "name", "params", "exits", "holdout_from")
    uni = reg.kv_get("universe_screen") or {}
    at = uni.get("created") or uni.get("ts")
    out: dict[str, dict] = {}
    for _pair, xs in (uni.get("coins") or {}).items():
        for c in xs or []:
            if isinstance(c, dict) and c.get("id") and c.get("strategy"):
                out[c["id"]] = {k: c.get(k) for k in keys} | {"screen_at": at}
    for pair, d in ((reg.kv_get("desks") or {}).get("coins") or {}).items():
        for x in D.picks(d):
            sid = str(x.get("strategy") or "")
            if not sid.startswith("uni-") or sid in out:
                continue
            r = reg.one("SELECT oos, created FROM strategies WHERE id=?", (sid,)) or {}
            o = r.get("oos") or {}
            eng = o.get("engine") or {}
            if eng.get("strategy") and o.get("timeframe"):
                out[sid] = {"id": sid, "pair": pair, "timeframe": o["timeframe"], "strategy": eng["strategy"],
                            "name": eng.get("name"), "params": eng.get("params") or {}, "exits": eng.get("exits") or {},
                            "screen_at": r.get("created")}
    approved = (approvals or {}).get("approved") or {}
    for pair, sid in approved.items():
        c = next((x for x in ((approvals or {}).get("coins") or {}).get(pair) or [] if isinstance(x, dict) and x.get("id") == sid), None)
        if c and c.get("strategy") and c.get("timeframe") and sid not in out:
            out[sid] = {k: c.get(k) for k in keys} | {"pair": pair, "screen_at": (approvals or {}).get("created")}
    for sid, (pair, timeframe, _method) in OWNER_DEMO.items():
        row = reg.one("SELECT oos, pairs FROM strategies WHERE id=? AND stage != 'retired'", (sid,))
        if row and row["pairs"] == [pair]:
            eng = (row.get("oos") or {}).get("engine") or {}
            if eng.get("strategy"):
                out[sid] = {**eng, "id": sid, "pair": pair, "timeframe": timeframe}
    return sorted(out.values(), key=lambda c: (c["pair"], c["id"]))


def screen_tested(reg: Registry, days: int = 21) -> list[str]:
    """Screener survivors already through the walk-forward recently: runners skip them, so
    a stable survivor is not re-tested every run while new ones wait."""
    since = iso(utcnow() - timedelta(days=days))
    out = set()
    for r in reg.q("SELECT spec FROM experiments WHERE status IN ('done','running') AND created >= ?", (since,)):
        sid = (r.get("spec") or {}).get("screen") if isinstance(r.get("spec"), dict) else None
        if sid:
            out.add(sid)
    return sorted(out)


def external_tests(reg: Registry) -> list[dict]:
    """External strategies (e.g. the owner's Strategy Lab) not yet walk-forward tested."""
    done = reg.kv_get("external_tested") or {}
    out = []
    for st in reg.q("SELECT id, family, params, pairs, sides, oos FROM strategies WHERE stage != 'retired'"):
        oos = st.get("oos") or {}
        if oos.get("external") and st["id"] not in done:
            out.append({"id": st["id"], "family": st["family"], "params": st["params"], "pairs": st["pairs"],
                        "sides": st.get("sides"), "timeframe": oos.get("timeframe") or "1h"})
    return out


def record_parity(reg: Registry, data: dict, now: str) -> dict | None:
    """Engine ↔ bot parity of this batch's autopilot replications (`pipeline.parity`). Half or
    more of them collapsing in the bot is a defect alarm for the owner, not a market verdict."""
    rows = [(e.get("spec") or {}, (e.get("result") or {}).get("parity")) for e in data.get("experiments_full") or []]
    rows = [(sp, p) for sp, p in rows if isinstance(p, dict)]
    if not rows:
        return None
    broken = [sp.get("screen") for sp, p in rows if not p.get("ok")]
    like = [p for _, p in rows if not p.get("pooled")]  # compared on the primary coin (2026-11-22 on)
    sig = sum(1 for p in like if not p.get("signals_ok", True))
    gaps = sum(1 for p in like if not p.get("profit_ok", True))
    oth = [p.get("others") or {} for p in like]
    out = {"ts": now, "batch": data.get("batch_id"), "checked": len(rows), "broken": len(broken),
           "signals_broken": sig, "profit_gaps": gaps, "like_for_like": len(like) == len(rows),
           "others": {"trades": sum(int(o.get("trades") or 0) for o in oth),
                      "pnl": round(sum(float(o.get("pnl") or 0.0) for o in oth), 2)},
           "alarm": len(rows) >= 4 and len(broken) >= len(rows) / 2, "examples": broken[:5]}
    reg.kv_set("parity", out)
    if out["alarm"]:
        reg.event("research", f"PARITY ALARM: {len(broken)} of {len(rows)} autopilot configurations do not repeat the "
                  f"owner's engine on their own coin over the same time (signals differ: {sig}, profit gap: {gaps}) – "
                  "check execution (exits/fills/funding)", data={"lab": True})
    return out


# ---------------------------------------------------------------------------- progress
def record_progress(reg: Registry, p: dict) -> None:
    """Live progress of a remote experiment (started / stage / epochs / finished)."""
    eid = str(p.get("experiment") or "")
    if not eid.startswith("x"):
        return
    run = {"remote": True, "run_id": p.get("run_id"), "ts": iso()}
    prog = {k: p[k] for k in ("stage", "epoch", "epochs", "best_loss", "best_trades", "best_profit",
                              "fold", "job", "budget_left_min") if k in p} | run
    row = reg.one("SELECT id, status FROM experiments WHERE id=?", (eid,))
    if row is None:
        spec = p.get("spec") or {}
        reg.upsert("experiments", {"id": eid, "created": iso(), "family": spec.get("family", "?"),
                                   "spec": spec | {"remote": p.get("run_id")}, "status": "running",
                                   "started": iso(), "progress": prog})
        what = ("revalidates " + spec["revalidates"]) if spec.get("revalidates") else \
            ("refines " + spec["refines"]) if spec.get("refines") else "new search"
        reg.event("research", f"lab: experiment {eid} started — {spec.get('family')} on "
                  f"{len(spec.get('pairs') or [])} pairs ({what})",
                  data={"experiment": eid, "family": spec.get("family"), "lab": True})
    elif row["status"] == "running":
        reg.update("experiments", eid, {"progress": prog})
    if p.get("stage") == "failed":
        reg.update("experiments", eid, {"status": "failed", "finished": iso(),
                                        "error": str(p.get("error") or "")[:2000]})
        reg.event("research", f"lab: experiment {eid} failed: {str(p.get('error'))[:200]}", "warning",
                  data={"experiment": eid})
    reg.heartbeat("research", "busy" if p.get("stage") not in ("idle", "failed") else "idle",
                  {"remote": True, "experiment": eid, "stage": p.get("stage"), "run_id": p.get("run_id")})


def record_run(reg: Registry, p: dict) -> None:
    """Run-level lab notices (started / finished / scan)."""
    kind = p.get("kind")
    lab = reg.kv_get("lab") or {}
    lab.update({"ts": iso(), "run_id": p.get("run_id"), "status": kind,
                "budget_min": p.get("budget_min", lab.get("budget_min")),
                "cpus": p.get("cpus", lab.get("cpus")), "public": p.get("public", lab.get("public"))})
    if kind == "start":
        lab["runs"] = int(lab.get("runs", 0)) + 1
        lab["started"] = iso()
        reg.event("research", f"lab: GitHub research run {p.get('run_id')} started "
                  f"({p.get('cpus')} CPUs, budget {p.get('budget_min')} min)", data={"lab": True})
    elif kind == "scan":
        reg.event("scanner", f"lab: universe refreshed on {p.get('exchange')} — {len(p.get('pairs') or [])} pairs",
                  data={"pairs": p.get("pairs")})
    elif kind == "shadow":
        reg.event("research", f"lab: forward test of {p.get('strategies')} frozen strategies on unseen Bybit data "
                  f"— {p.get('trades')} forward trades", data={"lab": True})
        return
    elif kind == "end":
        reg.heartbeat("research", "idle", {"remote": True, "run_id": p.get("run_id")})
    reg.kv_set("lab", lab)


# ---------------------------------------------------------------------------- import
def apply_universe(s: Settings, reg: Registry, doc: dict) -> dict:
    """The universe screen (`research/universe.py`): every Bybit perpetual, per coin the accepted
    configurations ranked by stability × return. Stored for the coin desks; the TradFi perpetuals it
    found go to the TradFi lane (`tradfi.save_instruments`, read by the manager and the bot)."""
    now = iso()
    coins = {p: xs for p, xs in (doc.get("coins") or {}).items() if isinstance(xs, list) and xs and not tradfi.is_tradfi(p)}
    current = {k: v for k, v in doc.items() if k not in {"tradfi", "pass_history"}} | {"coins": coins, "ts": now}
    with reg.conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT value FROM kv WHERE key = 'universe_screen'").fetchone()
        previous = (json.loads(row["value"]) if row else {}) or {}
        current["pass_history"] = demo_approvals.pass_history(previous, demo_approvals.snapshot(s.config_dir))
        current["pass_history"] = demo_approvals.pass_history(current)
        conn.execute("INSERT INTO kv (key, value) VALUES ('universe_screen', ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (json.dumps(current, default=str),))
    n_tf = tradfi.save_instruments(s.manifest_path.parent, doc.get("tradfi") or [], reg) if doc.get("tradfi") else 0
    st = doc.get("stats") or {}
    reg.event("research", f"universe screen: {st.get('crypto_screened', '?')} coins with ≥ 2.5 years of history screened, "
              f"{st.get('passed_seven', 0)} configurations passed all seven checks (decoys alone "
              f"{st.get('decoy_survivors_per_copy', 0)} per copy, {st.get('accepted', 0)} beat them) → a best strategy on "
              f"{len(coins)} coins; "
              f"TradFi perpetuals on Bybit: {n_tf}", data={"lab": True, "universe": st})
    return {"coins": len(coins), "tradfi": n_tf}


# Parts of a lab import that show the labs reached the server (13.12.2026). Since 07.12 the walk-forward search runs only
# by hand, so experiment batches (``last_import``) are rare while the forward test and the daily labs keep arriving: the
# red flag and ``import_age`` follow the last successful import that carried any of these parts (``last_contact``).
CONTACT_PARTS = ("shadow", "history", "engine_history", "screen", "event_lab_status", "event_lab", "search3_status",
                 "search3", "classic", "flow_status", "flow_champions", "flow", "universe_screen", "experiments_full",
                 "candidates")


def _contact(reg: Registry, data: dict, now: str) -> None:
    """Record a successful import that carried data; an empty or failed import is not a contact."""
    if any(data.get(k) for k in CONTACT_PARTS):
        lab = reg.kv_get("lab") or {}
        lab["last_contact"] = now
        reg.kv_set("lab", lab)


def apply_import(s: Settings, reg: Registry, data: dict) -> dict:
    """Store finished experiments, candidates, market scores; learn; act on revalidations."""
    now = iso()
    fw = forward.apply(reg, data["shadow"]) if data.get("shadow") else None
    if data.get("history"):
        from aitrader.web.chart import store_history
        n_hist = store_history(reg, data["history"])
        if n_hist:
            reg.event("research", f"charts: a year of backtest trades for {n_hist} strategies trading on demo", data={"lab": True})
    if data.get("engine_history"):
        from aitrader.web.chart import store_engine_history
        n_eh = store_engine_history(reg, data["engine_history"])
        if n_eh:
            st = (data["engine_history"].get("stats") or {})
            reg.event("research", f"charts: the whole backtest of {n_eh} universe configurations "
                      f"({st.get('trades', '?')} trades) – the engine run their figures come from", data={"lab": True})
    if data.get("screen"):
        sc = data["screen"]
        reg.kv_set("screen", sc | {"ts": now})
        reg.event("research", f"screener: {sc.get('evaluated', 0):,} strategy combinations tested on "
                  f"{sc.get('series', 0)} coin/timeframe series — {sc.get('n_survivors', 0)} stayed profitable with a "
                  "steady curve on the unseen last 40% → walk-forward", data={"lab": True})
        if sc.get("swing_tested") is not None:
            reg.event("research", f"autopilot: {sc.get('swing_passed_checks', 0)} configurations passed all seven checks, "
                      f"{sc.get('swing_survivors', 0)} beat the shuffled-history decoys "
                      f"(decoys alone pass {sc.get('swing_decoy_survivors', 0)}), covering {sc.get('swing_coins_covered', 0)} coins "
                      "→ walk-forward", data={"lab": True})
    if data.get("event_lab_status"):
        from aitrader import eventlab
        eventlab.store_status(reg, data["event_lab_status"])
    if data.get("event_lab"):
        from aitrader import eventlab
        n_ev = eventlab.store_report(reg, data["event_lab"])
        conf = data["event_lab"].get("confirmed") or []
        reg.event("research", f"event lab: {len(data['event_lab'].get('variants') or [])} variants on "
                  f"{(data['event_lab'].get('data') or {}).get('coins', '?')} coins, {n_ev} with details; confirmed: "
                  f"{', '.join(conf) if conf else 'none'}", data={"lab": True})
    if data.get("search3_status"):
        from aitrader import search3lab
        search3lab.store_status(reg, data["search3_status"])
    if data.get("search3"):
        from aitrader import search3lab
        n_s3 = search3lab.store_report(reg, data["search3"])
        g = (data["search3"].get("grid") or {}).get("chosen") or {}
        reg.event("research", f"search v3: selection exam and market-wide grid, {n_s3} details; grid "
                  f"{'confirmed' if g.get('confirmed') else 'not confirmed'}", data={"lab": True})
    if data.get("classic"):
        from aitrader import classiclab
        n_cl = classiclab.store_report(reg, data["classic"])
        reg.event("research", f"«Классика»: {data['classic'].get('tested', 0)} rule × asset pairs on the longest history, "
                  f"{data['classic'].get('passed', 0)} passed ({n_cl} with details)", data={"lab": True})
    if data.get("flow_status"):
        from aitrader import flowlab
        flowlab.store_status(reg, data["flow_status"])
    if data.get("flow_champions"):
        from aitrader import flowlab
        flowlab.store_champions(reg, data["flow_champions"])
        reg.event("research", f"flow lab: the champions' check with volume / flow / book / OI ({len(data['flow_champions'].get('champions') or [])} strategies)",
                  data={"lab": True})
    if data.get("flow"):
        from aitrader import flowlab
        n_fl = flowlab.store_report(reg, data["flow"])
        pr = data["flow"].get("primary") or {}
        reg.event("research", f"flow lab: weekly rolling exam, {len(data['flow'].get('variants') or [])} variants, {n_fl} details; primary "
                  f"{pr.get('id')} {'confirmed' if pr.get('confirmed') else 'not confirmed'}", data={"lab": True})
    uni = apply_universe(s, reg, data["universe_screen"]) if data.get("universe_screen") else None
    if not data.get("experiments_full") and not data.get("candidates"):
        _contact(reg, data, now)
        return {"experiments": 0, "candidates": 0, "forward": fw, **({"universe": uni} if uni else {})}
    n_exp = 0
    for e in data.get("experiments_full", []):
        eid, spec, res = e.get("id"), e.get("spec") or {}, e.get("result")
        if not eid:
            continue
        if res is None:
            reg.upsert("experiments", {"id": eid, "created": now, "family": spec.get("family", "?"),
                                       "spec": spec, "status": "failed", "finished": now,
                                       "error": str(e.get("error") or "")[:3000], "progress": {"stage": "failed", "remote": True}})
            continue
        reg.upsert("experiments", {"id": eid, "created": e.get("created") or now, "family": spec.get("family", "?"),
                                   "spec": spec, "status": "done", "started": e.get("started"),
                                   "finished": e.get("finished") or now, "result": res,
                                   "progress": {"stage": "done", "remote": True}})
        n_exp += 1
        if spec.get("screen"):
            o = res.get("oos") or {}
            reg.event("research", f"screener survivor {spec['screen']} ({spec.get('family')} {spec.get('timeframe')} "
                      f"{', '.join(spec.get('pairs') or [])}): walk-forward PF {o.get('profit_factor')}, "
                      f"{o.get('trades')} trades, curve R² {o.get('curve_r2')} → {res.get('verdict')}")
        if spec.get("external"):
            marks = reg.kv_get("external_tested") or {}
            marks.setdefault(spec["external"], []).append(eid)
            reg.kv_set("external_tested", marks)
            o = res.get("oos") or {}
            reg.event("research", f"{spec['external']}: walk-forward with its fixed configuration on "
                      f"{len(spec.get('pairs') or [])} pair(s) — unseen-window PF {o.get('profit_factor')}, "
                      f"{o.get('trades')} trades, verdict {res.get('verdict')}", data={"strategy": spec["external"]})
        target = spec.get("revalidates")
        if target:
            marks = reg.kv_get("revalidated") or {}
            marks[target] = now
            reg.kv_set("revalidated", marks)
            pf = float((res.get("oos") or {}).get("profit_factor") or 0)
            st = reg.one("SELECT stage FROM strategies WHERE id=?", (target,))
            if st and st["stage"] in ("incubation", "eligible", "production") \
                    and res.get("verdict") == "rejected" and pf < 1.0:
                reg.set_stage(target, "retired", f"revalidation on fresh data: edge gone (OOS PF {pf})")
            else:
                reg.event("research", f"{target}: revalidation {res.get('verdict')} (OOS PF {pf})")
    record_parity(reg, data, now)
    market = data.get("market") or {}
    for pair, sc in market.items():
        reg.upsert("market", {"pair": pair, "ts": now, "data": sc}, key="pair")
    if data.get("universe"):
        reg.kv_set("universe", {"ts": now, "pairs": data["universe"], "source": f"lab:{data.get('exchange')}"})
    life = Lifecycle(s, reg)
    n_cand = life.import_batch(data)
    Learner(s, reg).learn_from_research()
    lab = reg.kv_get("lab") or {}
    full = data.get("experiments_full") or []
    lab.update({"last_import": now, "last_contact": now, "last_batch": data.get("batch_id"),
                "last_batch_total": len(full), "last_batch_failed": sum(1 for e in full if e.get("result") is None),
                "experiments_total": int(lab.get("experiments_total", 0)) + n_exp})
    reg.kv_set("lab", lab)
    reg.event("research", f"lab: batch {data.get('batch_id')} imported — {n_exp} experiments, "
              f"{n_cand} new candidates (DSR over N={data.get('n_trials_for_dsr')} trials)", data={"lab": True})
    return {"experiments": n_exp, "candidates": n_cand, "forward": fw}

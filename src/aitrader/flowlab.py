"""«Поток и стакан» in the control room (owner, 30.11.2026: every new part of the project visible in the control room, with
details) and the top-100 focus of the demo (owner: «Давай отойдем от идеи торговать колоссальным количеством монет … оставим
только топ 100 активов в которые будет входить и крипта и акции»).

Read-only for the lab: the lab (GitHub, `flow-lab.yml`, `flow-champions.yml`) sends its progress, the universe, the
champions' check and, when done, the weekly rolling exam; this module keeps them and serves them to the page.

  kv flow_status   progress of the latest run (universe, archive shards, compute, merge)
  kv flow_focus    the lab's universe: top 80 crypto + 20 TradFi by 30-day turnover (pairs), with its date
  kv flow          the report without the details
  kv flowc         the four champions' check
  kv fld:<id>      one exam variant's detail: daily curve, base, its trades (chart)

The focus: with `LifecycleConfig.focus_top` on (env FOCUS_TOP, default on) the coin desks and the TradFi lane take new entries
only on pairs of the latest focus list and the four champions' coins (`KEEP`); other pairs keep their open trades and
exits, as a delisted coin does. No list yet,
an empty list or a list older than `FOCUS_MAX_AGE_DAYS` → no restriction (the bot never stops on a missing import).
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

from aitrader.registry import Registry
from aitrader.util import iso

STATUS = "flow_status"
FOCUS = "flow_focus"
REPORT = "flow"
CHAMPS = "flowc"
PREFIX = "fld:"
FOCUS_MIN = 50                # a list shorter than this is treated as a failed import
# the four champions (the strategies that beat every null history in the luck recheck) keep trading on their coins
KEEP = frozenset({"MNT/USDT:USDT", "UMA/USDT:USDT", "ARB/USDT:USDT", "MEW/USDT:USDT"})
FOCUS_MAX_AGE_DAYS = 14


def _clean(x: Any) -> Any:
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    return x


def to_pair(symbol: str) -> str:
    s = str(symbol)
    return s[:-4] + "/USDT:USDT" if s.endswith("USDT") else s


def store_status(reg: Registry, upd: dict) -> dict:
    cur = reg.kv_get(STATUS) or {}
    run = str(upd.get("run_id") or "")
    if run and run != str(cur.get("run_id") or ""):
        cur = {"run_id": run, "shards": {}, "started": iso()}
    cur.setdefault("shards", {})
    for k in ("stage", "message"):
        if upd.get(k) is not None:
            cur[k] = upd[k]
    if upd.get("shard") is not None:
        cur["shards"][str(upd["shard"])] = upd.get("fetch") or {}
    uni = upd.get("universe")
    if isinstance(uni, dict) and uni.get("assets"):
        cur["universe"] = {"crypto": uni.get("crypto"), "tradfi": uni.get("tradfi"), "n": len(uni["assets"])}
        store_focus(reg, uni["assets"])
    cur["updated"] = iso()
    reg.kv_set(STATUS, _clean(cur))
    return cur


def store_focus(reg: Registry, assets: list) -> int:
    """assets: [[symbol, kind, turnover30], …] from the lab's universe step."""
    rows = [{"pair": to_pair(a[0]), "kind": a[1], "turnover30": a[2]} for a in assets if isinstance(a, (list, tuple)) and a]
    if len(rows) < FOCUS_MIN:
        return 0
    reg.kv_set(FOCUS, {"ts": time.time(), "created": iso(), "assets": rows})
    return len(rows)


def focus_pairs(reg: Registry) -> set[str] | None:
    """The pairs new entries are limited to, or None (no restriction)."""
    f = reg.kv_get(FOCUS) or {}
    rows = f.get("assets") or []
    if len(rows) < FOCUS_MIN or time.time() - float(f.get("ts") or 0) > FOCUS_MAX_AGE_DAYS * 86400:
        return None
    return {r["pair"] for r in rows if r.get("pair")} | KEEP


def store_report(reg: Registry, doc: dict) -> int:
    doc = _clean(doc)
    details = doc.get("details") or {}
    summary = {k: v for k, v in doc.items() if k != "details"} | {"ts": iso(), "detail_ids": sorted(details)}
    with reg.conn() as c:
        for did, d in details.items():
            c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (PREFIX + did, json.dumps(d, separators=(",", ":"))))
        keep = [PREFIX + v for v in details]
        if keep:
            c.execute(f"DELETE FROM kv WHERE key LIKE 'fld:%' AND key NOT IN ({','.join('?' * len(keep))})", keep)
    reg.kv_set(REPORT, summary)
    store_status(reg, {"run_id": doc.get("run_id") or (reg.kv_get(STATUS) or {}).get("run_id"), "stage": "done"})
    return len(details)


def store_champions(reg: Registry, doc: dict) -> int:
    reg.kv_set(CHAMPS, _clean(doc) | {"ts": iso()})
    return len(doc.get("champions") or [])


def overview(reg: Registry) -> dict[str, Any]:
    f = reg.kv_get(FOCUS) or {}
    return {"status": reg.kv_get(STATUS) or {}, "report": reg.kv_get(REPORT) or {}, "champions": reg.kv_get(CHAMPS) or {},
            "focus": {"created": f.get("created"), "n": len(f.get("assets") or []), "assets": f.get("assets") or [],
                      "active": focus_pairs(reg) is not None}}


def detail(reg: Registry, did: str) -> dict | None:
    d = reg.kv_get(PREFIX + did)
    if d is None:
        return None
    rep = reg.kv_get(REPORT) or {}
    meta = next((r for r in rep.get("variants") or [] if "fl-" + r.get("id", "") == did), None)
    return {"id": did, "meta": meta, "detail": d, "created": rep.get("created")}


def is_sid(sid: str | None) -> bool:
    return bool(sid) and str(sid).startswith("fl-")


def chart_trades(reg: Registry, sid: str, pair: str) -> dict:
    """An exam variant's trades on one asset (rows [et, xt, dir, asset, cfg, ep, xp, net bp, cost bp])."""
    det = reg.kv_get(PREFIX + sid) or {}
    pairs = [to_pair(p) for p in det.get("pairs") or []]
    rows = []
    for r in det.get("trades") or []:
        if 0 <= r[3] < len(pairs) and pairs[r[3]] == pair:
            rows.append({"sid": sid, "short": r[2] < 0, "t0": r[0], "t1": r[1], "p0": r[5], "p1": r[6], "ret": round(r[7] / 1e4, 6),
                         "why": "rule", "hist": True, "fees": round(r[8] / 100, 4), "funding": 0})
    return {"source": "flow", "from": det.get("from"), "trades": rows}


def label(reg: Registry, sid: str) -> dict:
    return {"code": None, "method": "Поток и стакан · " + sid[3:]}

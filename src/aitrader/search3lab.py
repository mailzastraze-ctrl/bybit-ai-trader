"""«Поиск v3» in the control room (owner, 30.11.2026: every new part of the project visible in the control room,
with details). Read-only: the lab (GitHub, `search3.yml`) sends its progress and, when done, the report – the
selection exam, the market-wide grid, the calibration and the shadow forward; this module keeps them and serves
them to the page. Nothing here trades.

  kv search3_status   progress of the latest run (data loading, exam, grid, merge)
  kv search3          the report without the details
  kv s3d:<id>         one portfolio's or configuration's detail: curve, per coin, its trades (chart)
"""

from __future__ import annotations

import json
import math
from typing import Any

from aitrader.registry import Registry
from aitrader.util import iso

STATUS = "search3_status"
REPORT = "search3"
PREFIX = "s3d:"


def _clean(x: Any) -> Any:
    """NaN / ±inf → None (a browser's JSON parser refuses them)."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    return x


def store_status(reg: Registry, upd: dict) -> dict:
    cur = reg.kv_get(STATUS) or {}
    run = str(upd.get("run_id") or "")
    if run and run != str(cur.get("run_id") or ""):
        cur = {"run_id": run, "shards": {}, "started": iso()}
    cur.setdefault("shards", {})
    for k in ("stage", "listing", "message"):
        if upd.get(k) is not None:
            cur[k] = upd[k]
    if upd.get("shard") is not None:
        cur["shards"][str(upd["shard"])] = upd.get("fetch") or {}
    cur["updated"] = iso()
    reg.kv_set(STATUS, _clean(cur))
    return cur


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
            c.execute(f"DELETE FROM kv WHERE key LIKE 's3d:%' AND key NOT IN ({','.join('?' * len(keep))})", keep)
    reg.kv_set(REPORT, summary)
    st = reg.kv_get(STATUS) or {}
    if not st.get("run_id") or str(st.get("run_id")) == str(doc.get("run_id") or st.get("run_id")):
        store_status(reg, {"run_id": doc.get("run_id") or st.get("run_id"), "stage": "done"})
    return len(details)


def overview(reg: Registry) -> dict[str, Any]:
    return {"status": reg.kv_get(STATUS) or {}, "report": reg.kv_get(REPORT) or {}}


def detail(reg: Registry, did: str) -> dict | None:
    rep = reg.kv_get(REPORT) or {}
    d = reg.kv_get(PREFIX + did)
    if d is None:
        return None
    meta = next((r for r in (rep.get("grid") or {}).get("configs") or [] if "s3-" + r.get("id", "") == did), None)
    return {"id": did, "meta": meta, "detail": d, "created": rep.get("created")}


def is_sid(sid: str | None) -> bool:
    return bool(sid) and str(sid).startswith("s3-")


def chart_trades(reg: Registry, sid: str, pair: str) -> dict:
    """The trades of an exam portfolio or a grid configuration on one coin (the event lab's row format)."""
    det = reg.kv_get(PREFIX + sid) or {}
    pairs = det.get("pairs") or []
    rows = []
    for r in det.get("trades") or []:
        if pairs and 0 <= r[2] < len(pairs) and pairs[r[2]] == pair:
            rows.append({"sid": sid, "short": r[3] < 0, "t0": r[0], "t1": r[1], "p0": r[4], "p1": r[5],
                         "ret": round(r[9] / 1e4, 6), "why": "sl" if r[10] else "rule", "hist": True,
                         "fees": round(r[7] / 100, 4), "funding": round(r[8] / 100, 4)})
    return {"source": "search3", "from": det.get("from"), "to": det.get("to"), "trades": rows}


NAMES = {"s3-exam-S0": "Экзамен отбора · S0 (как сейчас: лучшая на монете)", "s3-exam-S3": "Экзамен отбора · S3 (одна на группу монет)",
         "s3-fwd-S0": "Прогон вперёд · S0"}


def label(reg: Registry, sid: str) -> dict:
    if sid in NAMES:
        return {"code": None, "method": NAMES[sid]}
    rep = reg.kv_get(REPORT) or {}
    row = next((r for r in (rep.get("grid") or {}).get("configs") or [] if "s3-" + r.get("id", "") == sid), None)
    return {"code": None, "method": (row or {}).get("label") or sid}

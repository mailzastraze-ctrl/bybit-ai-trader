"""The market-wide event lab in the control room (owner, 29.11.2026: «почему я не вижу вообще
результаты лаборатории, лучшие её варианты и возможность посмотреть всё подробно»).

Read-only: the lab (GitHub, `intraday-lab.yml`) sends its status while it loads data and its
report when it is done (`lab.apply_import`); this module keeps them and serves them to the page.
Nothing here trades.

  kv event_lab_status   data loading and lab progress of the latest run (merged per shard)
  kv event_lab          the report: hypotheses, gates, null markets, calibration, every variant
  kv evt:<vid>          one variant's detail: daily curve, per-coin figures, its trades (chart)
"""

from __future__ import annotations

import json
from typing import Any

from aitrader.registry import Registry
from aitrader.util import iso

STATUS = "event_lab_status"
REPORT = "event_lab"
PREFIX = "evt:"


def store_status(reg: Registry, upd: dict) -> dict:
    """Merge one progress message (list / a shard's fetch / lab start / lab done)."""
    cur = reg.kv_get(STATUS) or {}
    run = str(upd.get("run_id") or "")
    if run and run != str(cur.get("run_id") or ""):
        cur = {"run_id": run, "shards": {}, "started": iso()}
    cur.setdefault("shards", {})
    for k in ("stage", "listing", "shards_total", "message"):
        if upd.get(k) is not None:
            cur[k] = upd[k]
    if upd.get("shard") is not None:
        cur["shards"][str(upd["shard"])] = upd.get("fetch") or {}
    cur["updated"] = iso()
    reg.kv_set(STATUS, cur)
    return cur


def store_report(reg: Registry, doc: dict) -> int:
    """The lab's report (`intraday.lab.export`): the summary in one key, each variant's detail in
    its own key; details of variants the new report no longer has are removed."""
    details = doc.get("details") or {}
    summary = {k: v for k, v in doc.items() if k != "details"} | {"ts": iso()}
    with reg.conn() as c:
        for vid, d in details.items():
            c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (PREFIX + vid, json.dumps(d, separators=(",", ":"), default=float)))
        keep = [PREFIX + v for v in details]
        if keep:
            c.execute(f"DELETE FROM kv WHERE key LIKE 'evt:%' AND key NOT IN ({','.join('?' * len(keep))})", keep)
        else:
            c.execute("DELETE FROM kv WHERE key LIKE 'evt:%'")
    reg.kv_set(REPORT, summary)
    st = reg.kv_get(STATUS) or {}
    if not st.get("run_id") or str(st.get("run_id")) == str(doc.get("run_id") or st.get("run_id")):
        store_status(reg, {"run_id": doc.get("run_id") or st.get("run_id"), "stage": "done"})
    return len(details)


def overview(reg: Registry) -> dict[str, Any]:
    return {"status": reg.kv_get(STATUS) or {}, "report": reg.kv_get(REPORT) or {}}


def variant(reg: Registry, vid: str) -> dict | None:
    rep = reg.kv_get(REPORT) or {}
    meta = next((v for v in rep.get("variants") or [] if v.get("vid") == vid), None)
    det = reg.kv_get(PREFIX + vid)
    if meta is None and det is None:
        return None
    return {"meta": meta, "detail": det, "periods": (rep.get("data") or {}).get("periods"), "created": rep.get("created")}


def is_variant(sid: str | None) -> bool:
    return bool(sid) and str(sid).startswith("ev-")


def chart_trades(reg: Registry, sid: str, pair: str) -> dict:
    """A variant's trades on one coin for the candle chart (same shape as the backtest history)."""
    det = reg.kv_get(PREFIX + sid) or {}
    pairs = det.get("pairs") or []
    rows = []
    for r in det.get("trades") or []:
        # [entry ms, exit ms, coin index, side, entry, exit, gross bp, cost bp, funding bp, net bp, stopped]
        if pairs and 0 <= r[2] < len(pairs) and pairs[r[2]] == pair:
            rows.append({"sid": sid, "short": r[3] < 0, "t0": r[0], "t1": r[1], "p0": r[4], "p1": r[5],
                         "ret": round(r[9] / 1e4, 6), "why": "sl" if r[10] else "time", "hist": True,
                         "fees": round(r[7] / 100, 4), "funding": round(r[8] / 100, 4)})
    return {"source": "event_lab", "from": det.get("from"), "to": det.get("to"), "ts": det.get("ts"), "trades": rows}


def label(reg: Registry, sid: str) -> dict:
    rep = reg.kv_get(REPORT) or {}
    v = next((x for x in rep.get("variants") or [] if x.get("vid") == sid), None)
    return {"code": None, "method": (v or {}).get("label") or sid}

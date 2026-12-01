"""«Классика» in the control room (owner, 01.12.2026: «доработай мой проект»; every new part visible in the
control room, in plain units). Read-only: the lab (GitHub, `classic-lab.yml`) sends its report – every known
rule on every asset with % a year, the worst drop, USDT on 10 000 and the reason when it did not pass; this
module keeps it and serves it to the page. Nothing here trades.

  kv classic          the report without the long lists
  kv cld:<id>         one rule on one asset: weekly equity curve and (when it passed) its trades
"""

from __future__ import annotations

import json
import math
from typing import Any

from aitrader.registry import Registry
from aitrader.util import iso

REPORT = "classic"
PREFIX = "cld:"


def _clean(x: Any) -> Any:
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    return x


def store_report(reg: Registry, doc: dict) -> int:
    doc = _clean(doc)
    details = doc.get("details") or {}
    summary = {k: v for k, v in doc.items() if k != "details"} | {"ts": iso()}
    with reg.conn() as c:
        for did, d in details.items():
            c.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (PREFIX + did, json.dumps(d, separators=(",", ":"))))
        keep = [PREFIX + k for k in details]
        if keep:  # results of earlier runs that are gone
            c.execute(f"DELETE FROM kv WHERE key LIKE 'cld:%' AND key NOT IN ({','.join('?' * len(keep))})", keep)
    reg.kv_set(REPORT, summary)
    return len(details)


def overview(reg: Registry) -> dict:
    return reg.kv_get(REPORT) or {}


def detail(reg: Registry, rid: str) -> dict | None:
    rep = reg.kv_get(REPORT) or {}
    meta = next((r for r in rep.get("results") or [] if r.get("id") == rid), None)
    d = reg.kv_get(PREFIX + rid)
    if meta is None and d is None:
        return None
    return {"meta": meta, "detail": d or {}}

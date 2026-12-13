"""The owner's main engine Atlas 2.2 seen from the bot (observation only).

Owner 13.12.2026 ≈ 14:00 Oslo: «основной движок будет вот этот». Atlas searches in its own Railway service
(atlas/server.go); its failures were visible only in that service's own logs, which nobody reads between the
cycles. Every 15 minutes the supervisor asks the engine for its summary (private network, the token the control
room already uses), keeps a compact state in kv `atlas`, and the HEALTH line shows it as `atlas=[…]`. A search that
neither answers nor moves for SILENT_H hours becomes the red flag `atlas silent > 6h`. A pause by the owner and a
finished snapshot («exhausted», the engine waits for the next one) are normal. Nothing here touches trading.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime

from aitrader.util import iso, parse_dt, utcnow

log = logging.getLogger(__name__)

KV = "atlas"
POLL_S = 900
SILENT_H = 6
RESTING = {"exhausted", "paused"}  # the engine waits by design: a finished snapshot or the owner's pause


def base() -> str | None:
    """Atlas server root behind its token, or None when the bot is not configured for it."""
    token = os.environ.get("ATLAS_TOKEN")
    if not token:
        return None
    return os.environ.get("ATLAS_URL", "http://atlas.railway.internal:8080").rstrip("/") + "/" + token + "/"


def compact(s: dict) -> dict:
    """The few numbers worth keeping from /api/summary (it also carries every finding and exam)."""
    prog = s.get("progress") or {}
    findings = [f for row in (s.get("symbols") or []) for f in (row.get("findings") or []) if not f.get("preview")]
    exams = [f["owner"] for f in findings if isinstance(f.get("owner"), dict)]
    return {"running": bool(s.get("running")), "paused": bool(s.get("paused")), "phase": prog.get("phase") or "",
            "done": prog.get("done") or 0, "tested": s.get("tested") or 0, "covered": s.get("covered") or 0,
            "space": s.get("space") or 0, "contracts": len(s.get("symbols") or []), "findings": len(findings),
            "passed": sum(bool(f.get("passed")) for f in findings), "exams": len(exams),
            "green": sum(e.get("verdict") == "green" for e in exams),
            "error": str(s.get("error") or "")[:160], "version": s.get("version") or ""}


def _moved(old: dict, new: dict) -> bool:
    keys = ("phase", "done", "tested", "covered", "findings", "exams")
    return any(old.get(k) != new.get(k) for k in keys) or new["paused"] or new["phase"] in RESTING


def poll(reg, now: datetime | None = None, get=None) -> dict:
    """Ask the engine once and store kv `atlas`. Never raises: an unreachable engine is a state, not an error."""
    now = now or utcnow()
    url = base()
    old = reg.kv_get(KV) or {}
    if url is None:
        st = {"configured": False, "checked": iso(now)}
        reg.kv_set(KV, st)
        return st
    st = {k: old[k] for k in ("first", "seen", "moved", "state") if k in old}
    st.update(configured=True, checked=iso(now), first=old.get("first") or iso(now))
    try:
        if get is None:
            import requests
            get = requests.get
        r = get(url + "api/summary", timeout=8)
        r.raise_for_status()
        new = compact(r.json())
    except Exception as e:  # noqa: BLE001 – the engine being away must never disturb the bot
        st.update(ok=False, reason=type(e).__name__)
        reg.kv_set(KV, st)
        return st
    if _moved(old.get("state") or {}, new) or not old.get("moved"):
        st["moved"] = iso(now)
    st.update(ok=True, reason="", seen=iso(now), state=new)
    reg.kv_set(KV, st)
    return st


def poll_quietly(reg) -> None:
    """The supervisor's thread: a failure (a busy registry) is one warning line, never a traceback."""
    try:
        poll(reg)
    except Exception as e:  # noqa: BLE001
        log.warning("atlas watch failed: %s", e)


def _age_h(now: datetime, ts) -> float | None:
    t = parse_dt(ts)
    return None if t is None else (now - t).total_seconds() / 3600


def part(reg, now: datetime | None = None) -> str:
    """`atlas=[…]` of the HEALTH line."""
    now = now or utcnow()
    st = reg.kv_get(KV) or {}
    if not st:
        return "?"
    if not st.get("configured"):
        return "off"
    seen = _age_h(now, st.get("seen"))
    if not st.get("ok"):
        return f"unreachable {st.get('reason') or '?'}, seen {f'{seen:.1f}h' if seen is not None else 'never'}"
    s = st.get("state") or {}
    phase = "paused" if s.get("paused") else (s.get("phase") or ("running" if s.get("running") else "stopped"))
    share = f" {100 * s['covered'] / s['space']:.1f}%" if s.get("space") else ""
    moved = _age_h(now, st.get("moved"))
    err = ", error" if s.get("error") else ""
    return (f"{phase}{share}, contracts {s.get('contracts', 0)}, findings {s.get('findings', 0)} passed {s.get('passed', 0)}, "
            f"exams {s.get('exams', 0)} green {s.get('green', 0)}, moved {moved:.1f}h{err}")


def flags(reg, now: datetime | None = None) -> list[str]:
    """`atlas silent > 6h`: configured, and for SILENT_H hours neither answering nor moving."""
    now = now or utcnow()
    st = reg.kv_get(KV) or {}
    if not st.get("configured"):
        return []
    ref = st.get("moved") or st.get("first")
    age = _age_h(now, ref)
    return [f"atlas silent > {SILENT_H}h"] if age is not None and age > SILENT_H else []

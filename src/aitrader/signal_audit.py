"""Read-only one-to-one attribution of entry signals to actual Demo trades."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC
from math import isfinite

from aitrader import reconcile
from aitrader.util import iso, parse_dt

VERSION = 2
LEDGER_KEY = "sigcheck_ledger_v2"
ENTRY_LINKS_KEY = "sigcheck_entry_links_v2"


def dt(v):
    try:
        parsed = parse_dt(v)
        return parsed.astimezone(UTC) if parsed is not None else None
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def side_of(t):
    v = t.get("is_short")
    if v in (True, 1, "1"):
        return "short"
    if v in (False, 0, "0"):
        return "long"
    return None


def trade_spans(trades, now):
    """Stable IDs deduplicate closed/open snapshots. Unidentified rows can establish occupancy,
    never confirmed execution. Manual closes retain their original entry strategy."""
    by_id = {}
    for t in trades or []:
        pair = t.get("pair")
        tag = reconcile.strategy_of(t.get("enter_tag") or t.get("sleeve_id"))
        opened = dt(t.get("open_date"))
        closed = dt(t.get("close_date"))
        side = side_of(t)
        tid = t.get("trade_id")
        if not pair or not tag or not opened or tag.startswith("exec-test") or opened > now:
            continue
        if closed is not None and closed < opened:
            continue
        key = str(tid) if tid is not None else "unknown|" + "|".join((pair, tag, iso(opened), str(side)))
        span = {"id": str(tid) if tid is not None else None, "pair": pair, "tag": tag,
                "side": side, "open": opened, "close": closed or now}
        # The closed snapshot is authoritative if both copies are present.
        if key not in by_id or closed is not None:
            by_id[key] = span
    return sorted(by_id.values(), key=lambda t: (t["open"], t["id"] or "", t["pair"]))


def match(records, trades, prior, grace_min):
    """Assign one trade ID once. Prefer the latest signal at or before the entry
    (one-minute timestamp tolerance only as fallback). Ambiguity counts are recorded,
    not treated as proof the signal caused the trade.
    """
    assigned = {}
    used = set()
    reserved_keys = set()
    current = {r["key"]: r for r in records}
    for k, r in sorted((prior or {}).items()):
        if r.get("v") != "taken" or r.get("trade_id") is None:
            continue
        tid = str(r["trade_id"])
        if tid in used:
            continue
        used.add(tid)
        reserved_keys.add(k)
        if k in current:
            # A record already published with an identified trade is immutable.
            assigned[k] = {f: r[f] for f in ("trade_id", "entry", "delay_s", "candidates") if f in r}
    groups = defaultdict(list)
    for r in records:
        groups[(r["pair"], r["tag"], r["side"])].append(r)
    for t in trades:
        if t["id"] is None or t["id"] in used or t["side"] is None:
            continue
        candidates = [r for r in groups[(t["pair"], t["tag"], t["side"])]
                      if r["key"] not in reserved_keys and r["key"] not in assigned
                      and -60 <= (t["open"] - r["at"]).total_seconds() <= grace_min * 60]
        if not candidates:
            continue
        r = max(candidates, key=lambda r: (r["at"] <= t["open"], r["at"].timestamp() if r["at"] <= t["open"] else -r["at"].timestamp()))
        assigned[r["key"]] = {"trade_id": t["id"], "entry": iso(t["open"]),
                               "delay_s": int((t["open"] - r["at"]).total_seconds()),
                               "candidates": len(candidates)}
        used.add(t["id"])
    return assigned


def signal_ref(value):
    try:
        v = float(value)
        return v if isfinite(v) and v > 0 else None
    except (TypeError, ValueError):
        return None



def archive_links(existing, ledger):
    """Retain unique entry claims after the rolling signal window expires.
    A duplicate or conflicting claim is never silently written over an existing one.
    """
    links = dict(existing or {})
    used = {str(v.get("trade_id")) for v in links.values() if v.get("trade_id") is not None}
    for key, v in sorted((ledger or {}).items()):
        if v.get("v") != "taken" or v.get("trade_id") is None:
            continue
        tid = str(v["trade_id"])
        if key not in links and tid not in used:
            links[key] = v
            used.add(tid)
    return links


def group_report(ledger, since):
    """No inference, just counts and timing of uniquely attributed executions."""
    groups = defaultdict(lambda: {"signals": 0, "taken": 0, "busy": 0, "blocked": 0,
                                  "missed": 0, "unknown": 0, "ambiguous": 0})
    rows = []
    for key, r in (ledger or {}).items():
        at = dt(r.get("close"))
        if at is None or at < since:
            continue
        row = {"key": key, **r, "side": key.rsplit("|", 1)[-1]}
        rows.append(row)
        for k in ("all", "pair:" + str(r.get("pair")), "strategy:" + str(r.get("tag"))):
            g = groups[k]
            g["signals"] += 1
            verdict = r.get("v")
            g[verdict if verdict in ("taken", "busy", "blocked", "missed", "unknown") else "unknown"] += 1
            g["ambiguous"] += int((r.get("candidates") or 0) > 1)
    return {"groups": dict(groups), "rows": sorted(rows, key=lambda r: (r["close"], r["key"]), reverse=True)}


def entry_evidence(rows, ledger, old):
    """Attach a single version-2 record to its exact trade ID. Old time-only matches
    are retained as legacy evidence, never promoted to a confirmed v2 match.
    """
    by_id = defaultdict(list)
    for key, v in (ledger or {}).items():
        if v.get("v") == "taken" and v.get("trade_id") is not None:
            by_id[str(v["trade_id"])].append((key, v))
    for tid, r in rows.items():
        previous = old.get(tid) or {}
        found = by_id.get(tid, [])
        exact = [(key, v) for key, v in found if v.get("pair") == r["pair"] and
                 v.get("tag") == reconcile.strategy_of(r["strategy"]) and
                 key.rsplit("|", 1)[-1] == r["side"] and dt(v.get("entry")) is not None and
                 dt(r["open"]) is not None and abs((dt(v.get("entry")) - dt(r["open"])).total_seconds()) < 1]
        # The legacy v1 result remains available but cannot be labelled confirmed.
        legacy = previous.get("legacy_entry_signal")
        if previous.get("entry_match_version") != VERSION and previous.get("entry_signal_evidence"):
            legacy = previous["entry_signal_evidence"]
        r["legacy_entry_signal"] = legacy
        fields = ("entry_signal_evidence", "entry_delay_s", "entry_signal_source", "entry_signal_candidates",
                  "entry_signal_reference", "entry_signal_timeframe", "entry_reference_move_bps")
        if len(exact) == 1 and len(found) == 1:
            _, v = exact[0]
            ref = signal_ref(v.get("signal_reference"))
            entry = signal_ref(r.get("entry_price"))
            r.update(entry_signal_evidence=v["close"], entry_delay_s=v.get("delay_s"),
                     entry_signal_source=v.get("source"), entry_signal_candidates=v.get("candidates"),
                     entry_signal_reference=ref, entry_signal_timeframe=v.get("timeframe"),
                     entry_reference_move_bps=round((entry/ref-1)*10000*(1 if r["side"]=="long" else -1), 3)
                     if ref is not None and entry is not None else None,
                     entry_match_version=VERSION, entry_signal_status="matched")
        elif not found and previous.get("entry_match_version") == VERSION and previous.get("entry_signal_status") == "matched":
            # Aged-out ledger rows retain their exact prior evidence, only if trade identity is unchanged.
            if all(previous.get(k) == r.get(k) for k in ("pair", "strategy", "side", "open")):
                r.update({k: previous.get(k) for k in fields})
                r.update(entry_match_version=VERSION, entry_signal_status="matched")
            else:
                r.update(entry_match_version=VERSION, entry_signal_status="unverified")
        else:
            r.update(entry_match_version=VERSION, entry_signal_status="conflict" if found else
                     ("legacy_unverified" if legacy else "unverified"))

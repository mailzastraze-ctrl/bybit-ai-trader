"""Versioned monthly overlays on the owner's immutable Bybit Demo approvals."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aitrader import demo_approvals
from aitrader.families import demo_year
from aitrader.manifest import Manifest, manifest_loaded
from aitrader.registry import Registry
from aitrader.research.adaptive_market import TIMEFRAMES
from aitrader.research.adaptive_rules import choices, live_params, month, ms, stable_hash
from aitrader.settings import EQUAL_DEMO_LEVERAGE, equal_demo_margin
from aitrader.util import iso, parse_dt, utcnow

CAPITAL_SLOTS = 5
ACK_TIMEOUT = 300
VERSION_PREFIX = "rwf-"


@dataclass(frozen=True)
class AdaptiveBook:
    identity: str
    window: int
    roots: dict[str, dict]
    leverage: float
    adaptable: frozenset[str]
    capital_slots: int


def book(doc: dict, trade_config: dict) -> AdaptiveBook | None:
    settings = doc.get("adaptive")
    if not isinstance(settings, dict) or not equal_demo_margin(trade_config):
        return None
    exchange = trade_config.get("exchange") or {}
    leverage = (trade_config.get("aitrader") or {}).get("max_leverage")
    if (exchange.get("name") != "bybit" or trade_config.get("trading_mode") != "futures"
            or trade_config.get("margin_mode") != "isolated"
            or not isinstance(leverage, (int, float)) or leverage <= 0):
        return None
    ids = doc.get("approved")
    window = settings.get("window_months")
    if (settings.get("protocol") != 1 or window not in (6, 12, 24)
            or not isinstance(ids, dict) or not settings.get("portfolio_exam")):
        return None
    profile = settings.get("profile")
    if profile == demo_year.PROFILE and ids == (demo_year.ORIGINALS | demo_year.APPROVED | demo_year.RETURNED
                                                | demo_year.ATLAS):
        adaptable = frozenset(demo_year.ORIGINALS)
        capital_slots = demo_year.CAPITAL_SLOTS
    elif profile is None and len(ids) == CAPITAL_SLOTS and len(set(ids.values())) == CAPITAL_SLOTS:
        adaptable = frozenset(ids)
        capital_slots = CAPITAL_SLOTS
    else:
        return None
    leverage = min(leverage, EQUAL_DEMO_LEVERAGE)
    roots = {}
    for pair, sid in sorted(ids.items()):
        rows = (doc.get("coins") or {}).get(pair, [])
        row = next((r for r in rows if r.get("id") == sid and r.get("pair") == pair), None)
        if row is None or row.get("timeframe") not in TIMEFRAMES or not pair.endswith("/USDT:USDT"):
            return None
        if pair not in adaptable:
            if pair in demo_year.RETURNED:  # the owner's returned champion: fixed recipe, no monthly review
                if row.get("beats_luck") is not True or row.get("family") == demo_year.NAME or live_params(row) is None:
                    return None
            elif pair in demo_year.ATLAS:  # the owner's Atlas strategy: fixed recipe, its own admission route
                if not demo_approvals.atlas_experiment(row, doc, trade_config):
                    return None
            elif not demo_approvals.year_experiment(row, doc, trade_config):
                return None
        else:
            if row.get("beats_luck") is not True or row.get("admission") == "owner_demo_experiment":
                return None
            if profile is None:
                exam = row.get("adaptive_exam") or {}
                if (exam.get("strict_pass") is not True or exam.get("independent_forward") is not True
                        or not exam.get("evidence")):
                    return None
            if live_params(row) is None or not choices(row):
                return None
        roots[pair] = row
    proof = {p: {k: row[k] for k in ("id", "family", "strategy", "timeframe", "params", "exits")}
             for p, row in roots.items()}
    identity = stable_hash({"protocol": 1, "profile": profile, "window": window, "roots": proof,
                            "leverage": leverage, "adaptable": sorted(adaptable), "capital_slots": capital_slots})
    return AdaptiveBook(identity, window, roots, float(leverage), adaptable, capital_slots)


def current_configs(reg: Registry, roster: AdaptiveBook) -> dict[str, dict]:
    entries = reg.q("SELECT pair, version, params FROM adaptive_versions WHERE book = ? AND rollback IS NULL "
                    "ORDER BY month, version", (roster.identity,))
    return roster.roots | {
        record["pair"]: version_recipe(roster.roots[record["pair"]], record["version"], record["params"])
        for record in entries
    }


def version_recipe(root: dict, version: str, params: dict) -> dict:
    return root | {"id": version, "params": params, "admission": "adaptive_version"}


def _applied_ids(conn, roster: AdaptiveBook) -> dict[str, str]:
    rows = conn.execute("SELECT pair, version FROM adaptive_versions WHERE book = ? AND rollback IS NULL "
                        "ORDER BY month, version", (roster.identity,))
    return {pair: row["id"] for pair, row in roster.roots.items()} | {r["pair"]: r["version"] for r in rows}


def _promote(conn, roster, cutoff, current, blocked, now):
    row = conn.execute("SELECT decisions FROM adaptive_runs WHERE book = ? AND month = ?",
                       (roster.identity, cutoff)).fetchone()
    if row is None:
        return
    decisions = json.loads(row["decisions"])
    if decisions["lineage"] != current or set(decisions["changes"]) & blocked:
        return
    changes = []
    for pair, params in decisions["changes"].items():
        if pair not in roster.adaptable:
            raise ValueError(f"{pair}: this strategy's parameters are fixed by the owner")
        root = roster.roots[pair]
        if not any(r["params"] == params for r in [root, *choices(root)]):
            raise ValueError(f"{pair}: attempted update outside the approved strategy")
        version = VERSION_PREFIX + stable_hash({"book": roster.identity, "pair": pair, "params": params})[:20]
        if version == current[pair]:
            continue
        changes.append((roster.identity, cutoff, pair, current[pair], version, json.dumps(params), iso(now)))
    conn.executemany("INSERT INTO adaptive_versions (book, month, pair, previous, version, params, applied) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", changes)


def resolve(reg: Registry, roster: AdaptiveBook, manifest_path: Path, *,
            paused: bool, blocked: set[str], now: datetime | None = None) -> dict[str, dict]:
    """Activate a checked monthly batch at a flat boundary and wait for the bot's receipt."""
    now = now or utcnow()
    cutoff = ms(month(now))
    previous = Manifest.load(manifest_path)
    acknowledged = manifest_loaded(manifest_path, previous)
    with reg.conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        pending = conn.execute(
            "SELECT month, version, pair, applied FROM adaptive_versions "
            "WHERE book = ? AND loaded IS NULL AND rollback IS NULL ORDER BY pair", (roster.identity,)
        ).fetchall()
        if pending:
            month_id = pending[0]["month"]
            applied = parse_dt(pending[0]["applied"])
            keys = {(p, sleeve.id) for sleeve in previous.sleeves if sleeve.accept_entries for p in sleeve.pairs}
            if acknowledged and all((r["pair"], r["version"]) in keys for r in pending):
                conn.execute("UPDATE adaptive_versions SET loaded = ? WHERE book = ? AND month = ?",
                             (iso(now), roster.identity, month_id))
            elif applied is None or (now - applied).total_seconds() > ACK_TIMEOUT:
                conn.execute("UPDATE adaptive_versions SET rollback = ? WHERE book = ? AND month = ?",
                             ("bot did not acknowledge the new versions by " + iso(now), roster.identity, month_id))
        elif not paused and acknowledged and not conn.execute(
            "SELECT 1 FROM adaptive_versions WHERE book = ? AND month = ?", (roster.identity, cutoff)
        ).fetchone():
            current = _applied_ids(conn, roster)
            # A stale manifest or a concurrent roster edit must not receive a queued patch.
            if all(previous.owner_of(pair) and previous.owner_of(pair).id == sid
                   for pair, sid in current.items() if pair not in blocked):
                _promote(conn, roster, cutoff, current, blocked, now)
    return current_configs(reg, roster)

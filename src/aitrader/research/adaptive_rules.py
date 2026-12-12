"""Map the research recipe to live parameters without weakening its protections."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from aitrader.families import demo_year, get_family
from aitrader.research import screen

FAMILY = {
    "zscore": "zscore_revert", "supertrend": "supertrend", "macd": "macd_cross",
    "adx_di": "adx_di", "hma_trend": "hull_turn", "rsi_revert": "rsi_revert",
    "stoch": "stoch_cross", "ema_cross": "ema_cross", "bb_revert": "bb_revert",
    "donchian": "turtle", "external_frozen": "external_frozen",
}
MIRRORS = {"upper": "lower", "exitS": "exitL", "hi": "lo"}
FIXED = frozenset({"model", "zero", "hold"})


def stable_hash(doc: dict) -> str:
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def month(t: datetime, offset: int = 0) -> datetime:
    y, m = divmod(t.year * 12 + t.month - 1 + offset, 12)
    return datetime(y, m + 1, 1, tzinfo=UTC)


def ms(t: datetime) -> int:
    return int(t.timestamp() * 1000)


def live_params(recipe: dict) -> dict | None:
    if recipe.get("family") == demo_year.NAME:
        return demo_year.to_params(recipe)
    rule = recipe.get("strategy")
    if rule not in FAMILY or recipe.get("family") != FAMILY[rule]:
        return None
    params = screen.to_params(recipe)
    if params is None:
        return None
    if rule != "external_frozen":
        mapped = screen._map_params(rule, recipe["params"])
        if not mapped or any(not math.isclose(params[k], v, abs_tol=1e-8) for k, v in mapped.items()):
            return None
    exits = recipe["exits"]
    if exits.get("hold_at_open") or exits.get("sl") != params["sl_atr"]:
        return None
    if any(exits.get(k, 0) != params[p] for k, p in (("tp", "lab_tp"), ("tr", "lab_trail"))):
        return None
    if exits.get("hold", 500) != params["max_hold"]:
        return None
    p = recipe["params"]
    if p.get("fast", 0) >= p.get("slow", 1) or p.get("trend", 0) in range(1, 20):
        return None
    if rule == "rsi_revert" and (p["upper"] != round(100 - p["lower"], 1) or
                                 p["exitS"] != round(100 - p["exitL"], 1) or p["exitL"] <= p["lower"]):
        return None
    if rule == "zscore" and not 0 <= p["exit"] < p["entry"]:
        return None
    if rule == "stoch" and p["hi"] != round(100 - p["lo"], 2):
        return None
    if rule == "donchian" and p["exit"] >= p["entry"]:
        return None
    return params


def choices(root: dict) -> list[dict]:
    """Search a bounded neighbourhood of the original, including paired changes."""
    root_live = live_params(root)
    if not root_live:
        return []
    entry_params = {f.name for f in get_family(root["family"]).entry_params}
    p = root["params"]
    mirrored = ({"upper", "exitS"} if root["strategy"] == "rsi_revert"
                else {"hi"} if root["strategy"] == "stoch" else set())
    fields = [k for k, v in p.items() if k not in FIXED | mirrored and isinstance(v, (int, float)) and v]
    points = {}
    for k in fields:
        v = p[k]
        points[k] = sorted(set(
            round(v * (1 + d), 1 if root["strategy"] == "rsi_revert" else 2)
            if k in {"lower", "exitL", "entry", "exit", "lo", "mult"} and (
                root["strategy"] in {"rsi_revert", "zscore", "bb_revert", "stoch", "supertrend"})
            else round(v * (1 + d))
            for d in (-.2, -.1, .1, .2)
        ) - {v})
    variants = {}
    local = [{k: v} for k in fields for v in points[k]]
    combos = [{a: va, b: vb} for a, b in itertools.combinations(fields, 2)
              if points[a] and points[b]
              for va, vb in itertools.product((points[a][0], points[a][-1]), (points[b][0], points[b][-1]))]
    for patch in local + combos:
        q = p | patch
        for k in mirrored:
            q[k] = round(100 - q[MIRRORS[k]], 2)
        recipe = root | {"params": q}
        if (live := live_params(recipe)) is not None:
            if all(live[k] == root_live[k] for k in live if k not in entry_params):
                variants[stable_hash(q)] = recipe
    return list(variants.values())


def run_engine(app: Path, payload: dict, timeout: int = 240) -> dict:
    proc = subprocess.run(
        ["node", "--max-old-space-size=256", str(app / "screener" / "adaptive.js")],
        input=json.dumps(payload, allow_nan=False), text=True, capture_output=True, timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"adaptive replay rc={proc.returncode}: {proc.stderr[-1200:]}")
    return json.loads(proc.stdout)

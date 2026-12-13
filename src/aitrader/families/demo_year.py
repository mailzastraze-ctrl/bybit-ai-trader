"""The five fixed configurations from the owner-approved 12 December Demo portfolio."""

from __future__ import annotations

from copy import deepcopy

from aitrader.families import MACD, RSI_REVERT
from aitrader.families.base import Family, Param
from aitrader.families.external import EXTERNAL, MODELS

NAME = "demo_year_frozen"
PROFILE = "owner-2026-12-12-5plus5"
# VET's allocation went unused after its removal from entries; UMA takes it since 13.12. Owner 13.12.2026 ≈ 14:00 Oslo
# («основной движок будет вот этот … sol добавь в торговлю»): Atlas' SOL strategy is the eleventh – 1/11 each.
CAPITAL_SLOTS = 11
# Owner 13.12.2026 11:10 Oslo: «Также верни uma, на долгосрок это очень доходная стратегия.» The exact archived champion
# (Z-score 4h) trades again with its own fixed recipe; it is not part of the monthly parameter review.
RETURNED = {"UMA/USDT:USDT": "uni-5f012907f0"}
# The owner's Atlas 2.2 strategies admitted to the Demo (aitrader.families.atlas): fixed recipes, no monthly review.
ATLAS = {"SOL/USDT:USDT": "atlas-sol-eff8-v1"}
ORIGINALS = {
    "MNT/USDT:USDT": "uni-eb93b51347",
    "ARPA/USDT:USDT": "uni-0d81fda780",
    "BNB/USDT:USDT": "uni-9a82e0b46f",
    "1000000MOG/USDT:USDT": "uni-772461050a",
}
RECIPES = (
    ("SIGN", "1h", "rsi_revert", {"len": 5, "lower": 20, "upper": 80, "exitL": 55, "exitS": 45, "trend": 480},
     (2, 1.5, 3, 0), "family-867a302361d578"),
    ("RAYDIUM", "6h", "rsi_revert", {"len": 3, "lower": 30, "upper": 70, "exitL": 60, "exitS": 40, "trend": 200},
     (2.4, 2, 0, 12), "family-8992738dc77211"),
    ("CORE", "4h", "external_frozen", {"model": "macd_adx", "fast": 6, "slow": 34, "signal": 8, "zero": 1, "adx": 18},
     (4, 3, 1.8, 48), "family-ca2899afac0f21"),
    ("DEXE", "4h", "macd", {"fast": 10, "slow": 56, "signal": 8, "zero": 1},
     (2, 1.5, 1.5, 12), "family-07857333b7aca4"),
    ("WAL", "4h", "rsi_revert", {"len": 5, "lower": 45, "upper": 55, "exitL": 55, "exitS": 45, "trend": 300},
     (2.5, 1, 0, 24), "family-5ff9a6062592f1"),
)


def signals(df, p):
    _, _, strategy, raw, _, _ = RECIPES[int(p["demo_year_variant"])]
    if strategy == "rsi_revert":
        # Use the archived period literally. The generic research space caps its SMA at 400.
        return RSI_REVERT.signal_fn(df, {
            "rsi_len": raw["len"], "rsi_lower": raw["lower"],
            "rsi_exit": raw["exitL"] - 50, "rsi_trend": raw["trend"],
        })
    if strategy == "macd":
        return MACD.signal_fn(df, {
            "macd_fast": raw["fast"], "macd_gap": raw["slow"] - raw["fast"],
            "macd_signal": raw["signal"], "macd_zero": raw["zero"],
        })
    return EXTERNAL.signal_fn(df, {"ext_model": MODELS.index(raw["model"]),
                                  **{f"ext_{k}": v for k, v in raw.items() if k != "model"}})


FAMILY = Family(
    name=NAME, title="Owner-approved Bybit Demo configurations",
    description="Five immutable recipes from the native one-year replay.",
    entry_params=(Param("demo_year_variant", "int", 0, len(RECIPES) - 1, 0, "buy"),),
    signal_fn=signals,
)

ROWS = tuple({
    "id": f"demo-year-{symbol.lower()}-v1", "pair": f"{symbol}/USDT:USDT", "timeframe": timeframe,
    "family": NAME, "strategy": strategy, "params": raw,
    "exits": dict(zip(("sl", "tp", "tr", "hold"), exits, strict=True)), "source_id": source_id,
} for symbol, timeframe, strategy, raw, exits, source_id in RECIPES)
APPROVED = {row["pair"]: row["id"] for row in ROWS}


def candidate_rows() -> list[dict]:
    return deepcopy(list(ROWS))


def to_params(row: dict) -> dict | None:
    for i, exact in enumerate(ROWS):
        if all(row.get(k) == v for k, v in exact.items()):
            exits = exact["exits"]
            return FAMILY.normalize({"demo_year_variant": i, "exit_mode": 1, "sl_atr": exits["sl"],
                                     "lab_tp": exits["tp"], "lab_trail": exits["tr"],
                                     "max_hold": exits["hold"] or 500, "conv_w": 0})
    return None


def matches(pair: str, timeframe: str, sid: str, params: dict) -> bool:
    for row in ROWS:
        if (pair, timeframe, sid) == (row["pair"], row["timeframe"], row["id"]):
            return params == to_params(row)
    return False


def unlimited_hold(sid: str) -> bool:
    return any(row["id"] == sid and row["exits"]["hold"] == 0 for row in ROWS)

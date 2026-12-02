"""Opt-in equal-weight experiment, strictly confined to the five Bybit Demo desks."""
from __future__ import annotations

import math
import os

PAIRS = frozenset({
    "MNT/USDT:USDT", "UMA/USDT:USDT", "CAKE/USDT:USDT",
    "ATH/USDT:USDT", "1000000MOG/USDT:USDT",
})
LEVERAGE = 2.0
SLOTS = 5
BALANCE_RATIO = 0.99  # keep a fee buffer; target is still 1/5 of full capital


def enabled() -> bool:
    return os.environ.get("AITRADER_FIVE_CHAMPIONS_2X", "").strip() == "1"


def admitted(pair, sleeve) -> bool:
    return (pair in PAIRS and sleeve is not None and sleeve.accept_entries
            and sleeve.pairs == [pair] and sleeve.note.startswith("green exam:"))


def target_margin(tradable: float, ratio: float) -> float:
    """Freqtrade's total stake includes open stakes and already applies the ratio."""
    if not math.isfinite(tradable) or not math.isfinite(ratio) or tradable <= 0 or not 0 < ratio <= 1:
        return 0.0
    return tradable / ratio / SLOTS


def margin(tradable: float, ratio: float, available: float, maximum: float,
           minimum: float | None) -> float:
    target = target_margin(tradable, ratio)
    if not all(math.isfinite(x) for x in (available, maximum, minimum or 0.0)):
        return 0.0
    stake = min(target, available, maximum)
    # Never let an exchange minimum increase the intended allocation.
    return stake if stake > 0 and stake >= (minimum or 0.0) else 0.0

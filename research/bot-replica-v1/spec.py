"""User-supplied rule inventory and explicit research conventions."""

from datetime import datetime

CRYPTO = tuple(
    coin + "USDT"
    for coin in (
        "BTC",
        "ETH",
        "SOL",
        "XRP",
        "BNB",
        "DOGE",
        "ADA",
        "AVAX",
        "LINK",
        "LTC",
        "DOT",
        "NEAR",
        "AAVE",
        "UNI",
        "ATOM",
        "BCH",
        "FIL",
        "SUI",
        "APT",
    )
)
PERPS = CRYPTO + ("XAUTUSDT",)
CLEAN_CARRY = (
    "BTCUSDT",
    "ETHUSDT",
    "LINKUSDT",
    "LTCUSDT",
    "DOGEUSDT",
    "XRPUSDT",
    "ADAUSDT",
    "XAUTUSDT",
)
CLEAN_TREND = CLEAN_CARRY + ("NVDAUSDT", "MSFTUSDT", "METAUSDT", "XAUUSDT")
LINEAR = PERPS + ("NVDAUSDT", "MSFTUSDT", "METAUSDT", "XAUUSDT")
SPOT = PERPS
FOUR_HOURS = 14_400_000
DAY = 86_400_000
CAPITAL = 10_000.0


def ms(date):
    return int(datetime.fromisoformat(date).timestamp() * 1000)


WARMUP = ms("2021-08-01T00:00:00Z")
IS = ms("2022-01-01T00:00:00Z")
OOS = ms("2025-01-01T00:00:00Z")
END = ms("2026-12-26T00:00:00Z")

BOT_SLEEVES = {
    "clean_core": {"dynamic_funding_carry": 0.55, "tsmom_vol_scaled": 0.45},
    "idealalpha": {
        "sticky_carry": 0.25,
        "regime_trend": 0.25,
        "lead_lag": 0.25,
        "crisis_rotation": 0.25,
        "funding_ls": 0.0,
    },
    "flagship_2_5x": {"carry_20": 0.40, "brk_4h": 0.23, "gold_rot": 0.22, "fund_ls": 0.15},
    "martingale_grok": {"martingale_grok": 1.0},
}
GROSS = {"clean_core": 2.0, "idealalpha": 2.5, "flagship_2_5x": 2.5, "martingale_grok": 1.6}
COSTS = {"base": (0.00055, 0.0002), "stress": (0.00085, 0.0005)}
MAKER_FEE = 0.0002

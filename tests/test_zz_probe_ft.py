import inspect

import pytest


def test_probe_freqtrade_source():
    ft = pytest.importorskip("freqtrade.freqtradebot")
    from freqtrade.exchange.bybit import Bybit
    from freqtrade.persistence.trade_model import LocalTrade
    from freqtrade.strategy.interface import IStrategy
    out = []
    for name in ("exit_positions", "handle_stoploss_on_exchange", "create_stoploss_order", "execute_trade_exit",
                 "get_valid_price", "handle_trade", "emergency_exit"):
        f = getattr(ft.FreqtradeBot, name, None)
        out.append(f"==== FreqtradeBot.{name}\n" + (inspect.getsource(f) if f else "MISSING"))
    for name in ("update_trade", "has_open_orders", "has_open_sl_orders", "open_sl_orders"):
        f = getattr(LocalTrade, name, None)
        f = getattr(f, "fget", f)
        out.append(f"==== LocalTrade.{name}\n" + (inspect.getsource(f) if f else "MISSING"))
    for name in ("should_exit",):
        out.append(f"==== IStrategy.{name}\n" + inspect.getsource(getattr(IStrategy, name)))
    out.append("==== Bybit._ft_has\n" + repr(Bybit._ft_has))
    for name in ("_get_stop_params", "get_stop_params", "_get_params"):
        f = getattr(Bybit, name, None)
        if f:
            out.append(f"==== Bybit.{name}\n" + inspect.getsource(f))
    print("\n".join(out))
    raise AssertionError("PROBE-END")

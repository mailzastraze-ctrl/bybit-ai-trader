"""Positions changed by hand outside the bot (owner, 30.11.2026: «я вручную закрыл 4 позиции по стратегии
1060 … моё ручное действие должно отличаться системой, не учитываться в статистику»)."""

from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from aitrader import observe, perf, reconcile
from aitrader.learner import Learner
from aitrader.registry import Registry
from aitrader.settings import Settings
from aitrader.util import iso, parse_dt, write_json_atomic

T0 = parse_dt("2026-11-30T16:00:00Z")


def ms(dt):
    return int(dt.timestamp() * 1000)


def trade(tid, pair, short=False, amount=10.0, tag="uni-1060", opened=T0, open_orders=False):
    return {"trade_id": tid, "pair": pair, "is_short": short, "amount": amount, "enter_tag": tag,
            "open_date": opened.strftime("%Y-%m-%d %H:%M:%S"), "has_open_orders": open_orders,
            "orders": [{"ft_order_side": "sell" if short else "buy", "order_filled_timestamp": ms(opened)}]}


def snap(path, at, positions):
    write_json_atomic(path, {"ts": iso(at), "positions": positions})


class FakeFt:
    def __init__(self, result):
        self.result, self.calls = result, []

    def reload_trade(self, tid):
        self.calls.append(tid)
        return self.result(tid) if callable(self.result) else self.result


def setup(tmp_path):
    s = Settings(data_dir=tmp_path, app_dir=Path(__file__).resolve().parents[1])
    s.ensure_dirs()
    return s, Registry(s.registry_path)


def test_compare_finds_gone_smaller_and_bigger_positions_only():
    at = T0 + timedelta(minutes=30)
    trades = [trade(1, "CRWV/USDT:USDT", short=True), trade(2, "ARM/USDT:USDT", short=True),
              trade(3, "SOL/USDT:USDT"), trade(4, "BTC/USDT:USDT"), trade(5, "ETH/USDT:USDT"),
              trade(6, "DOT/USDT:USDT", open_orders=True), trade(7, "XRP/USDT:USDT", tag="exec-test-1"),
              trade(8, "ADA/USDT:USDT", opened=at - timedelta(seconds=30)), trade(9, "LINK/USDT:USDT", short=True)]
    pos = {"ARM/USDT:USDT": {"side": "short", "size": 4.0}, "SOL/USDT:USDT": {"side": "long", "size": 10.0},
           "BTC/USDT:USDT": {"side": "long", "size": 15.0}, "ETH/USDT:USDT": {"side": "long", "size": 10.1},
           "LINK/USDT:USDT": {"side": "long", "size": 10.0}}  # LINK: the bot is short, the account holds a long
    m = reconcile.compare(trades, {"ts": iso(at), "positions": pos})
    assert {k: v["kind"] for k, v in m.items()} == {"1": "gone", "2": "smaller", "4": "bigger", "9": "gone"}
    assert m["2"]["held"] == 4.0 and m["1"]["strategy"] == "uni-1060"


def test_a_position_closed_by_hand_is_reloaded_after_two_snapshots_and_never_counted(tmp_path):
    s, reg = setup(tmp_path)
    path = reconcile.snapshot_path(s.state_dir)
    open_trades = [trade(41, "CRWV/USDT:USDT", short=True), trade(42, "NVDA/USDT:USDT")]
    held = {"NVDA/USDT:USDT": {"side": "long", "size": 10.0}}
    ft = FakeFt({"trade_id": 41, "is_open": False, "exit_reason": "sold_on_exchange", "close_rate": 101.5,
                 "close_date": "2026-11-30 19:40:00", "profit_abs": -3.2})
    t1 = T0 + timedelta(hours=3)
    snap(path, t1, held)
    r = reconcile.run(reg, ft, path, open_trades, now=t1 + timedelta(seconds=20))
    assert ft.calls == [] and r["pending"]["41"]["kind"] == "gone"   # one snapshot: not yet
    r = reconcile.run(reg, ft, path, open_trades, now=t1 + timedelta(minutes=2))
    assert ft.calls == []                                            # the same snapshot twice is still one
    t2 = t1 + timedelta(minutes=5)
    snap(path, t2, held)
    r = reconcile.run(reg, ft, path, open_trades, now=t2 + timedelta(seconds=20))
    assert ft.calls == [41] and r["acted"] == ["41"]
    rec = reg.kv_get("manual_closes")["41"]
    assert rec["closed"] and rec["exit_reason"] == "sold_on_exchange" and rec["strategy"] == "uni-1060"
    assert any("CRWV short (trade 41" in e["message"] for e in reg.q("SELECT message FROM events WHERE source='reconcile'"))
    # next cycle: Freqtrade no longer lists it – settled, nothing reloaded again
    reconcile.run(reg, ft, path, open_trades[1:], now=t2 + timedelta(minutes=2))
    assert ft.calls == [41] and reg.kv_get("manual_closes")["41"]["resolved"]
    assert not any("outside" in f for f in observe.red_flags(reg, t2 + timedelta(minutes=3)))

    # the closed trade arrives from Freqtrade: stored apart, out of the system's result, listed as manual
    reg.upsert("equity", {"ts": "2026-11-23T15:50", "equity": 50_000.0, "free": 0.0, "open_trades": 0}, key="ts")
    closed = [{"trade_id": 41, "enter_tag": "uni-1060", "pair": "CRWV/USDT:USDT", "is_short": True, "is_open": False,
               "open_date": "2026-11-30 16:00:00", "close_date": "2026-11-30 19:40:00", "open_rate": 100.0,
               "close_rate": 101.5, "profit_ratio": -0.015, "profit_abs": -3.2, "exit_reason": "sold_on_exchange"},
              {"trade_id": 43, "enter_tag": "uni-1060", "pair": "ARM/USDT:USDT", "is_short": True, "is_open": False,
               "open_date": "2026-11-30 16:00:00", "close_date": "2026-11-30 20:00:00", "open_rate": 10.0,
               "close_rate": 9.0, "profit_ratio": 0.1, "profit_abs": 5.0, "exit_reason": "exit_signal"},
              {"trade_id": 44, "enter_tag": "uni-7", "pair": "SOL/USDT:USDT", "is_short": False, "is_open": False,
               "open_date": "2026-11-30 16:00:00", "close_date": "2026-11-30 20:05:00", "open_rate": 1.0,
               "close_rate": 1.1, "profit_ratio": 0.1, "profit_abs": 7.0, "exit_reason": "force_exit"}]
    Learner(s, reg).sync_trades(closed)
    tags = {r["trade_id"]: r["sleeve_id"] for r in reg.q("SELECT trade_id, sleeve_id FROM live_trades")}
    assert tags == {41: "manual-uni-1060", 43: "uni-1060", 44: "manual-uni-7"}
    assert [r["trade_id"] for r in perf.system_trades(reg)] == [43]
    ov = perf.overview(reg, [])
    assert ov["closed"] == 1 and ov["pnl"] == 5.0
    assert ov["manual"]["n"] == 2 and ov["manual"]["pnl"] == 3.8
    assert {t["strategy"] for t in ov["manual"]["trades"]} == {"uni-1060", "uni-7"}
    # the strategy's own live record (per strategy and coin) never sees the manual trades
    assert [r["trade_id"] for r in reg.q("SELECT trade_id FROM live_trades WHERE sleeve_id='uni-1060'")] == [43]


def test_a_partial_close_by_hand_marks_the_trade_manual(tmp_path):
    s, reg = setup(tmp_path)
    path = reconcile.snapshot_path(s.state_dir)
    tr = [trade(51, "ARM/USDT:USDT", short=True)]
    ft = FakeFt({"trade_id": 51, "is_open": True, "amount": 4.0})
    for k in range(2):
        at = T0 + timedelta(hours=1, minutes=5 * k)
        snap(path, at, {"ARM/USDT:USDT": {"side": "short", "size": 4.0}})
        reconcile.run(reg, ft, path, tr, now=at + timedelta(seconds=10))
    rec = reg.kv_get("manual_closes")["51"]
    assert ft.calls == [51] and rec["partial"] and rec["kind"] == "smaller"
    later = {"trade_id": 51, "exit_reason": "exit_signal"}  # the strategy closes the rest later
    assert reconcile.is_manual(later, reg.kv_get("manual_closes"))


def test_nothing_happens_on_a_stale_or_missing_snapshot_and_unsettled_trades_are_flagged(tmp_path):
    s, reg = setup(tmp_path)
    path = reconcile.snapshot_path(s.state_dir)
    tr = [trade(61, "BABA/USDT:USDT", short=True)]
    ft = FakeFt({"trade_id": 61, "is_open": True, "amount": 10.0})  # the reload finds nothing
    now = T0 + timedelta(hours=2)
    r = reconcile.run(reg, ft, path, tr, now=now)
    assert r["stale"] and ft.calls == [] and "positions snapshot stale" in observe.red_flags(reg, now)
    snap(path, now - timedelta(hours=1), {})
    assert reconcile.run(reg, ft, path, tr, now=now)["stale"] and ft.calls == []
    at = now
    for k in range(12):  # 3 reloads, 10 minutes apart; then it is a red flag
        at = now + timedelta(minutes=5 * k)
        snap(path, at, {})
        reconcile.run(reg, ft, path, tr, now=at + timedelta(seconds=10))
    assert ft.calls == [61, 61, 61]
    assert "closed outside the bot, still open: BABA (trade 61)" in observe.red_flags(reg, at + timedelta(seconds=20))
    assert reconcile.summary_part(reg).startswith("outside=[manual 1, pending 1")


def test_a_reload_that_finds_the_bots_own_stop_is_not_manual(tmp_path):
    s, reg = setup(tmp_path)
    path = reconcile.snapshot_path(s.state_dir)
    tr = [trade(71, "MU/USDT:USDT")]
    ft = FakeFt({"trade_id": 71, "is_open": False, "exit_reason": "stoploss_on_exchange", "close_rate": 90.0})
    for k in range(2):
        at = T0 + timedelta(hours=1, minutes=5 * k)
        snap(path, at, {})
        reconcile.run(reg, ft, path, tr, now=at + timedelta(seconds=10))
    closed = {"trade_id": 71, "exit_reason": "stoploss_on_exchange"}
    assert not reconcile.is_manual(closed, reg.kv_get("manual_closes"))


def test_signal_check_counts_the_entry_of_a_trade_closed_by_hand_as_taken():
    since = parse_dt("2026-11-30T00:00:00Z")
    cols = ["date", "enter_tag", "enter_long", "enter_short"]
    candles = {"ARM/USDT:USDT": {"columns": cols, "data": [["2026-11-30T10:00:00Z", "uni-1060", 0, 1]]}}
    trades = [{"sleeve_id": "manual-uni-1060", "pair": "ARM/USDT:USDT", "open_date": "2026-11-30T10:16:00Z",
               "close_date": "2026-11-30T19:40:00Z"}]
    out = observe.signal_check(candles, trades, since, now=parse_dt("2026-11-30T20:00:00Z"))
    assert (out["signals"], out["taken"], out["missed"]) == (1, 1, 0)


def test_the_bot_writes_the_positions_it_sees():
    wallets = {"CRWV/USDT:USDT": SimpleNamespace(position=12.0, side="short"),
               "SOL/USDT:USDT": SimpleNamespace(position=0.0, side="long")}
    d = reconcile.make_snapshot(wallets, T0)
    assert d == {"ts": "2026-11-30T16:00:00Z", "positions": {"CRWV/USDT:USDT": {"side": "short", "size": 12.0}}}


def test_a_future_or_replayed_snapshot_cannot_confirm_a_missing_position(tmp_path):
    s, reg = setup(tmp_path)
    path = reconcile.snapshot_path(s.state_dir)
    tr = [trade(51, "MU/USDT:USDT")]
    ft = FakeFt({"trade_id": 51, "is_open": False})
    now = T0 + timedelta(hours=2)
    for offset in (0, 300, -300, 0):
        snap(path, now + timedelta(seconds=offset), {})
        result = reconcile.run(reg, ft, path, tr, now=now)
        assert len(result["pending"]["51"]["snaps"]) == 1
        assert ft.calls == []
    later = now + timedelta(minutes=5)
    snap(path, later, {})
    assert reconcile.run(reg, ft, path, tr, later)["acted"] == ["51"]


def test_history_repairs_funding_corrections_and_late_external_attribution(tmp_path):
    s, reg = setup(tmp_path)
    learner = Learner(s, reg)
    t = trade(54, "MNT/USDT:USDT") | {"is_open": False, "close_date": "2026-11-30 21:00:00",
                                    "profit_abs": 10.0, "profit_ratio": .05, "exit_reason": "take_profit"}
    assert learner.sync_trades([t]) == 1
    assert learner.sync_trades([t]) == 0
    assert perf.system_trades(reg)[0]["profit_abs"] == 10.0
    reg.kv_set("manual_closes", {"54": {"partial": True}})
    assert learner.sync_trades([t | {"profit_abs": 8.25}]) == 1
    assert not perf.system_trades(reg)
    assert perf.manual(reg)["pnl"] == 8.25
    reg.kv_set("manual_closes", {})
    assert learner.sync_trades([t | {"profit_abs": 8.25}]) == 0
    assert not perf.system_trades(reg)

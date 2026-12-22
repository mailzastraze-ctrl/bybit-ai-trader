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


def test_a_position_closed_by_hand_is_reloaded_after_two_snapshots_and_never_counted(tmp_path, monkeypatch):
    monkeypatch.setenv("SYSTEM_SINCE", perf.SYSTEM_SINCE)  # trades of 30.11: count from the November start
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
    trades = [{"trade_id": 22, "is_short": 1, "sleeve_id": "manual-uni-1060", "pair": "ARM/USDT:USDT", "open_date": "2026-11-30T10:16:00Z",
               "close_date": "2026-11-30T19:40:00Z"}]
    out = observe.signal_check(candles, trades, since, now=parse_dt("2026-11-30T20:00:00Z"))
    assert (out["signals"], out["taken"], out["missed"]) == (1, 1, 0)


def test_the_bot_writes_the_positions_it_sees():
    wallets = {"CRWV/USDT:USDT": SimpleNamespace(position=12.0, side="short"),
               "SOL/USDT:USDT": SimpleNamespace(position=0.0, side="long")}
    d = reconcile.make_snapshot(wallets, T0)
    assert d == {"ts": "2026-11-30T16:00:00Z", "positions": {"CRWV/USDT:USDT": {"side": "short", "size": 12.0}}}


def _trade96(**over):
    """Trade 96 of 12.12 (MNT short 181 619.3 at 0.2279, 7x): the exchange stop at 0.2405 filled 50 000 – Bybit's
    largest MNT market order – twice, the third stop was refused, the bot's emergency market exit filled 50 000 and
    Bybit's last piece (31 619.3) reached Freqtrade as an order it did not place: booked `sold_on_exchange`."""
    t = parse_dt("2026-12-12T15:13:27Z")
    sec = lambda s: ms(t + timedelta(seconds=s))  # noqa: E731
    out = {"trade_id": 96, "pair": "MNT/USDT:USDT", "enter_tag": "uni-eb93b51347", "is_short": True, "is_open": False,
           "open_date": "2026-12-12 14:00:03", "close_date": "2026-12-12 15:13:43", "open_rate": 0.2279,
           "close_rate": 0.2399, "profit_ratio": -0.3689, "profit_abs": -372.56, "realized_profit": -2179.99,
           "stake_amount": 1029.43, "exit_reason": "sold_on_exchange",
           "orders": [
               {"ft_order_side": "sell", "ft_is_entry": True, "filled": 181619.3, "status": "closed",
                "order_filled_timestamp": ms(parse_dt("2026-12-12T14:00:06Z"))},
               {"ft_order_side": "stoploss", "ft_is_entry": False, "filled": 50000.0, "status": "closed",
                "order_filled_timestamp": sec(0)},
               {"ft_order_side": "stoploss", "ft_is_entry": False, "filled": 50000.0, "status": "closed",
                "order_filled_timestamp": sec(10)},
               {"ft_order_side": "buy", "ft_is_entry": False, "filled": 50000.0, "status": "closed",
                "ft_order_tag": "emergency_exit", "order_filled_timestamp": sec(16)},
               {"ft_order_side": "buy", "ft_is_entry": False, "filled": 31619.3, "status": "closed",
                "order_filled_timestamp": sec(16)}]}
    out.update(over)
    return out


def test_bybits_pieces_of_the_bots_own_stop_are_the_strategys_exit_not_a_close_by_hand(tmp_path, monkeypatch):
    monkeypatch.setenv("SYSTEM_SINCE", "2026-12-04T18:00:00Z")
    s, reg = setup(tmp_path)
    t = _trade96()
    assert reconcile.exchange_split_exit(t) and not reconcile.is_manual(t)
    assert reconcile.split_exit_reason(t) == "stoploss_on_exchange"
    Learner(s, reg).sync_trades([t])
    row = reg.one("SELECT sleeve_id, exit_reason, profit_abs FROM live_trades WHERE trade_id=96")
    assert row == {"sleeve_id": "uni-eb93b51347", "exit_reason": "stoploss_on_exchange", "profit_abs": -2179.99}
    assert [r["trade_id"] for r in perf.system_trades(reg)] == [96]
    assert perf.manual(reg)["n"] == 0


def test_a_close_by_hand_stays_manual_even_in_pieces():
    one = _trade96(orders=[{"ft_order_side": "sell", "ft_is_entry": True, "filled": 10.0, "order_filled_timestamp": 1},
                           {"ft_order_side": "buy", "ft_is_entry": False, "filled": 10.0, "order_filled_timestamp": 2}])
    assert reconcile.is_manual(one)                       # one order the bot did not place
    two_clicks = _trade96(orders=[o for o in _trade96()["orders"] if o["ft_order_side"] != "stoploss"
                                  and not o.get("ft_order_tag")])
    two_clicks["orders"].append({"ft_order_side": "buy", "ft_is_entry": False, "filled": 50000.0,
                                 "order_filled_timestamp": two_clicks["orders"][-1]["order_filled_timestamp"] + 5000})
    assert reconcile.is_manual(two_clicks)                # pieces, but none of them the bot's own order
    late = _trade96()
    late["orders"][-1] = {**late["orders"][-1], "order_filled_timestamp": late["orders"][1]["order_filled_timestamp"]
                          + (reconcile.SPLIT_WINDOW_S + 60) * 1000}
    assert reconcile.is_manual(late)                      # a last piece minutes after the stop: a person's close
    seen = {"96": {"kind": "smaller", "closed": True, "exit_reason": "sold_on_exchange"}}
    assert reconcile.is_manual(_trade96(), seen)          # the manager saw the position change outside the bot
    assert reconcile.is_manual({**_trade96(), "exit_reason": "force_exit"})


def test_a_split_exit_stored_as_manual_is_rebooked_to_its_strategy(tmp_path, monkeypatch):
    monkeypatch.setenv("SYSTEM_SINCE", "2026-12-04T18:00:00Z")
    s, reg = setup(tmp_path)
    t = _trade96()
    reg.upsert("live_trades", {"trade_id": 96, "sleeve_id": "manual-uni-eb93b51347", "pair": t["pair"], "is_short": 1,
                               "open_date": t["open_date"], "close_date": t["close_date"], "open_rate": t["open_rate"],
                               "close_rate": t["close_rate"], "profit_ratio": t["profit_ratio"],
                               "profit_abs": t["profit_abs"], "exit_reason": "sold_on_exchange", "raw": t}, key="trade_id")
    assert perf.manual(reg)["n"] == 1 and perf.system_trades(reg) == []
    Learner(s, reg).sync_trades([t])                      # already known: only re-booked, never stored twice
    assert reg.q("SELECT trade_id, sleeve_id, exit_reason FROM live_trades") == [
        {"trade_id": 96, "sleeve_id": "uni-eb93b51347", "exit_reason": "stoploss_on_exchange"}]
    assert perf.manual(reg)["n"] == 0 and [r["trade_id"] for r in perf.system_trades(reg)] == [96]
    assert any("trade 96 MNT/USDT:USDT" in e["message"] for e in reg.q("SELECT message FROM events WHERE source='learner'"))
    assert reg.one("SELECT profit_abs FROM live_trades WHERE trade_id=96")["profit_abs"] == -2179.99  # the whole stop
    Learner(s, reg).sync_trades([])                       # once only
    assert len(reg.q("SELECT id FROM events WHERE source='learner' AND message LIKE 'trade 96%pieces%'")) == 1
    assert len(reg.q("SELECT id FROM events WHERE source='learner' AND message LIKE 'trade 96%several exit fills%'")) == 1


def test_the_whole_trade_counts_when_it_closed_in_several_fills():
    t = _trade96()                                        # Freqtrade: profit_abs = the last fill, realized = the whole
    assert reconcile.full_profit_abs(t) == -2179.99
    no_realized = {k: v for k, v in t.items() if k != "realized_profit"}
    assert reconcile.full_profit_abs(no_realized) == -372.56   # nothing better known: the record stays as it is
    one_fill = _trade96(orders=_trade96()["orders"][:2], profit_abs=-500.0, realized_profit=-500.0)
    assert reconcile.full_profit_abs(one_fill) == -500.0
    already = _trade96(profit_abs=-2179.99)               # a record that is already whole stays as it is
    assert reconcile.full_profit_abs(already) == -2179.99


def _roster_settings(tmp_path, pairs):
    app = tmp_path / "app"
    write_json_atomic(app / "config" / "demo-approvals.json", {"approved": {p: "sid" for p in pairs}})
    s = Settings(data_dir=tmp_path / "data", app_dir=app)
    s.ensure_dirs()
    return s, Registry(s.registry_path)


def test_the_losing_coin_rule_never_closes_a_roster_coin(tmp_path):
    from aitrader.scanner import Scanner
    s, reg = _roster_settings(tmp_path, ["MNT/USDT:USDT"])
    losing = [-20, -18, -22, 4, -19, -21, -20, 3, -18, -22, -20, -19, 2, -21, -20, -18]
    trades = []
    for i, v in enumerate(losing * 2):
        pair = "MNT/USDT:USDT" if i < len(losing) else "XLM/USDT:USDT"
        trades.append({"trade_id": 500 + i, "pair": pair, "enter_tag": "x", "is_short": True, "is_open": False,
                       "open_date": f"2026-12-{1 + i % 28:02d} 10:00:00", "close_date": f"2026-12-{1 + i % 28:02d} 12:00:00",
                       "open_rate": 1.0, "close_rate": 1.0, "profit_ratio": v / 1000, "profit_abs": float(v),
                       "stake_amount": 1000.0, "leverage": 1.0, "exit_reason": "stop_loss"})
    Learner(s, reg).sync_trades(trades)
    Learner(s, reg).analyze_live()
    adj = [r["adjustment"] for r in reg.q("SELECT adjustment FROM learnings WHERE scope='pair'")]
    assert {"exclude_pair": "XLM/USDT:USDT"} in adj and {"roster_flag": "MNT/USDT:USDT"} in adj
    assert {"exclude_pair": "MNT/USDT:USDT"} not in adj
    reg.upsert("learnings", {"id": "old", "ts": iso(), "scope": "pair", "key": "MNT/USDT:USDT", "insight": "older rule",
                             "adjustment": {"exclude_pair": "MNT/USDT:USDT"}, "active": 1, "expires": "2099-01-01T00:00:00Z"})
    assert Scanner(s, reg).excluded_pairs() == ["XLM/USDT:USDT"]   # an exclusion never reaches a roster coin

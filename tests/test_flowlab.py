"""«Поток и стакан» on the server: the control-room page data, the lab import, the liquidation recorder (docs/FLOW.md)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_flow_control_room_store_detail_chart_and_import(tmp_path):
    from aitrader import flowlab, lab
    from aitrader.registry import Registry
    from aitrader.settings import Settings
    s = Settings(data_dir=tmp_path, app_dir=ROOT)
    s.ensure_dirs()
    reg = Registry(s.registry_path)
    lab.apply_import(s, reg, {"flow_status": {"run_id": "7", "stage": "fetch", "shard": 3, "fetch": {"trades_days": 900, "book_days": 300}}})
    rep = {"created": "2026-12-01", "run_id": "7", "primary": {"id": "asset-90-G4", "confirmed": False},
           "variants": [{"id": "asset-90-G4", "scope": "asset", "lookback": 90, "pool": 4}],
           "details": {"fl-asset-90-G4": {"from": 1, "pairs": ["SOLUSDT", "ARBUSDT"], "curve": [1.0, -2.0], "base": [0.0, 0.0], "day0": 20458,
                                          "trades": [[1767600000000, 1767610000000, 1, 0, 5, 140.0, 141.4, 85.0, 15.0]], "configs": {"5": "x"}}}}
    lab.apply_import(s, reg, {"flow": rep})
    lab.apply_import(s, reg, {"flow_champions": {"champions": [{"sym": "MNTUSDT"}], "variants": ["vol"]}})
    ov = flowlab.overview(reg)
    assert ov["status"]["stage"] == "done" and ov["report"]["detail_ids"] == ["fl-asset-90-G4"] and ov["champions"]["champions"][0]["sym"] == "MNTUSDT"
    assert flowlab.detail(reg, "fl-asset-90-G4")["meta"]["lookback"] == 90 and flowlab.detail(reg, "fl-nope") is None
    ch = flowlab.chart_trades(reg, "fl-asset-90-G4", "SOL/USDT:USDT")
    assert len(ch["trades"]) == 1 and ch["trades"][0]["ret"] == 0.0085 and not ch["trades"][0]["short"]
    assert flowlab.chart_trades(reg, "fl-asset-90-G4", "ARB/USDT:USDT")["trades"] == []
    assert flowlab.is_sid("fl-x") and not flowlab.is_sid("s3-x")
    msgs = [r["message"] for r in reg.q("SELECT message FROM events ORDER BY id DESC LIMIT 5")]
    assert any("flow lab" in m for m in msgs)


def test_liquidation_recorder_book_and_parse(tmp_path):
    from aitrader import liqrec
    from aitrader.registry import Registry
    reg = Registry(tmp_path / "r.sqlite")
    msg = {"topic": "allLiquidation.BTCUSDT", "ts": 1796083200500,
           "data": [{"T": 1796083200400, "s": "BTCUSDT", "S": "Buy", "v": "0.5", "p": "90000"},
                    {"T": 1796084100000, "s": "BTCUSDT", "S": "Sell", "v": "1", "p": "91000"}, {"bad": 1}]}
    rows = liqrec.parse(msg)
    assert len(rows) == 2 and liqrec.parse({"topic": "orderbook.1.BTCUSDT", "data": []}) == []
    book = liqrec.Book(reg)
    for r in rows:
        book.add(*r)
    assert book.flush() == 1
    day = liqrec.days(reg, "2026-12-01")["2026-12-01"]["BTCUSDT"]
    assert day["0"] == [45000.0, 0.0, 1] and day["1"] == [0.0, 91000.0, 1]   # long liquidated in bar 0, short in bar 1
    reg.kv_set("liq:2020-01-01", {"x": 1})
    assert liqrec.prune(reg) == 1 and "2020-01-01" not in liqrec.days(reg, "2019-01-01")

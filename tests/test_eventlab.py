"""The event lab in the control room (aitrader/eventlab.py): progress, report, variant details,
trades on the coin chart – what the lab sends is what the page shows."""

from aitrader import eventlab
from aitrader.registry import Registry


def report(vids=("ev-aaa", "ev-bbb")):
    variants = [{"vid": v, "hyp": "REV", "group": "all", "label": f"Разворот · {v}", "key": "REV|x", "search": {"n": 100},
                 "validation": {"n": 30}, "chosen": i == 0, "detail": True} for i, v in enumerate(vids)]
    trade = [1_000_000, 4_600_000, 0, -1, 10.0, 9.8, 200.0, 15.0, 1.0, 184.0, False]
    details = {v: {"curve": [[0, 1.0]], "coins": [["SOL/USDT:USDT", 1, 184.0, 184.0, 1.0, 120.0]], "pairs": ["SOL/USDT:USDT"],
                   "trades": [trade], "n_trades": 1, "shown": 1} for v in vids}
    return {"created": "2026-11-30T00:00:00Z", "run_id": "7", "variants": variants, "details": details, "confirmed": ["REV"],
            "hypotheses": {"REV": {"vid": vids[0]}}, "data": {"coins": 2, "periods": {"search": [0, 1]}}}


def test_progress_merges_shards_and_a_new_run_starts_clean(tmp_path):
    reg = Registry(tmp_path / "r.sqlite")
    eventlab.store_status(reg, {"run_id": "1", "stage": "list", "listing": {"coins": 500}, "shards_total": 8})
    eventlab.store_status(reg, {"run_id": "1", "stage": "fetch", "shard": 3, "fetch": {"coins": 60}})
    eventlab.store_status(reg, {"run_id": "1", "stage": "fetch", "shard": 5, "fetch": {"coins": 61}})
    st = eventlab.overview(reg)["status"]
    assert st["listing"]["coins"] == 500 and set(st["shards"]) == {"3", "5"} and st["stage"] == "fetch"
    eventlab.store_status(reg, {"run_id": "2", "stage": "list"})
    assert eventlab.overview(reg)["status"]["shards"] == {}


def test_report_variant_details_and_chart_trades(tmp_path):
    reg = Registry(tmp_path / "r.sqlite")
    eventlab.store_status(reg, {"run_id": "7", "stage": "lab"})
    assert eventlab.store_report(reg, report()) == 2
    ov = eventlab.overview(reg)
    assert ov["report"]["confirmed"] == ["REV"] and "details" not in ov["report"] and ov["status"]["stage"] == "done"
    v = eventlab.variant(reg, "ev-aaa")
    assert v["meta"]["chosen"] and v["detail"]["trades"][0][9] == 184.0
    assert eventlab.variant(reg, "ev-nope") is None
    ch = eventlab.chart_trades(reg, "ev-aaa", "SOL/USDT:USDT")
    t = ch["trades"][0]
    assert t["short"] and t["t0"] == 1_000_000 and t["ret"] == 0.0184 and t["why"] == "time" and t["hist"]
    assert eventlab.chart_trades(reg, "ev-aaa", "BTC/USDT:USDT")["trades"] == []
    assert eventlab.label(reg, "ev-bbb")["method"].startswith("Разворот")
    eventlab.store_report(reg, report(("ev-ccc",)))          # a new report drops the old details
    assert eventlab.variant(reg, "ev-aaa") is None and eventlab.variant(reg, "ev-ccc")["detail"]


def test_lab_import_keeps_the_event_lab(tmp_path):
    from pathlib import Path

    from aitrader import lab
    from aitrader.settings import Settings
    s = Settings(data_dir=tmp_path, app_dir=Path(__file__).resolve().parents[1])
    s.ensure_dirs()
    reg = Registry(s.registry_path)
    lab.apply_import(s, reg, {"event_lab_status": {"run_id": "7", "stage": "fetch", "shard": 0, "fetch": {"coins": 1}}})
    lab.apply_import(s, reg, {"event_lab": report()})
    ov = eventlab.overview(reg)
    assert ov["report"]["variants"] and ov["status"]["shards"] == {"0": {"coins": 1}}
    msgs = [r["message"] for r in reg.q("SELECT message FROM events ORDER BY id DESC LIMIT 5")]
    assert any("event lab" in m for m in msgs)

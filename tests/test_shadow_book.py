"""The shadow book (research/shadow-book): BTC over the same hours per group, PF from closed trades only (14.12.2026)."""
import json
import math
import runpy
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
H = 3_600_000
D = 24 * H
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def test_publication_uses_the_projection_checked_out_from_main(tmp_path, monkeypatch):
    publish = runpy.run_path(str(ROOT / "research/shadow-book/publish.py"))["publish"]
    output = tmp_path / "book"
    candidate = tmp_path / "candidate"
    output.mkdir()
    candidate.mkdir()
    end = "2026-12-26T16:00:00Z"
    (output / "book.json").write_text(json.dumps({"created": end, "entries": []}))
    (candidate / "state.json").write_text(json.dumps({"created": end, "end": end, "strategies": []}))
    (candidate / "REPORT.md").write_text("Shadow report\n")
    projection = output / "compact.py"

    def projector(version):
        projection.write_text(f"def build(state): return {{'version': {version!r}}}\n"
                              f"def public_view(state): return {{'version': {version!r}}}\n")

    def git(*args, check=True):
        if args[0] == "reset":
            projector("current")
        return SimpleNamespace(returncode=0)

    projector("old")
    monkeypatch.setitem(publish.__globals__, "ROOT", output)
    monkeypatch.setitem(publish.__globals__, "git", git)
    publish(candidate, "test shadow publication")
    assert json.loads((output / "compact.json").read_text()) == {"version": "current"}
    assert json.loads((output / "state.json").read_text()) == {"version": "current"}


def _series(start, hours, base, amp, period):
    t, o, h, lo, c, v = [], [], [], [], [], []
    prev = base
    for i in range(hours):
        price = base * (1 + amp * math.sin(2 * math.pi * i / period)) * (1 + 0.0004 * i)
        t.append(start + i * H)
        o.append(prev)
        c.append(price)
        h.append(max(prev, price) * 1.002)
        lo.append(min(prev, price) * 0.998)
        v.append(1000.0)
        prev = price
    return {"t": t, "o": o, "h": h, "l": lo, "c": c, "v": v}


def _work(tmp_path, with_btc=True):
    start, hours = 1_790_000_000_000 // D * D, 1200
    end = start + hours * H
    native = tmp_path / "native"
    native.mkdir()
    coin = "AAA/USDT:USDT"
    pre = lambda p: native / (p.replace("/", "_").replace(":", "_") + "__")  # noqa: E731
    candles = _series(start, hours, 2.0, 0.08, 97)
    (Path(str(pre(coin)) + "1h.json")).write_text(json.dumps(candles))
    (Path(str(pre(coin)) + "funding.json")).write_text(json.dumps({"t": list(range(start, end, 8 * H)),
                                                                    "r": [0.0001] * (hours // 8)}))
    (Path(str(pre(coin)) + "meta.json")).write_text(json.dumps({
        "launch": start, "end": end, "tiers": [[1e9, 0.5, 50.0]],
        "coverage": {"1h": {"usable": True}}, "qty": {}}))
    if with_btc:
        btc = _series(start, hours, 100_000.0, 0.0, 10)  # rises 0.04 % an hour, no wave
        (Path(str(pre("BTC/USDT:USDT")) + "1h.json")).write_text(json.dumps(btc))
    frozen = start + (hours - 300) * H
    entry = {"id": "t-ema", "pair": coin, "group": "A", "rank": 1, "strategy": "ema_cross", "timeframe": "1h",
             "params": {"fast": 5, "slow": 20, "trend": 0}, "exits": {"sl": 3, "tp": 0, "tr": 0},
             "frozen": datetime.fromtimestamp(frozen / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    inv = {"pairs": {coin: [entry], "BTC/USDT:USDT": [{"id": "benchmark", "strategy": "benchmark", "timeframe": "1h",
                                                       "params": {}, "exits": {}, "role": "benchmark"}]},
           "benchmark": "BTC/USDT:USDT", "created": entry["frozen"]}
    (tmp_path / "inventory.json").write_text(json.dumps(inv))
    out = tmp_path / "final"
    subprocess.run(["node", str(ROOT / "research/shadow-book/shadow.js"), str(tmp_path), str(out)], check=True,
                   capture_output=True, text=True, cwd=ROOT)
    return json.loads((out / "state.json").read_text()), out, btc if with_btc else None, frozen, end


def test_group_carries_btc_over_the_same_hours_and_pf_counts_closed_trades_only(tmp_path):
    st, out, btc, frozen, end = _work(tmp_path)
    g = st["groups"]["A"]
    assert st["benchmark"] == "BTC/USDT:USDT"
    assert not [e for e in st["errors"] if "benchmark" in e["error"]]
    i, j = (frozen - btc["t"][0]) // H, (end - btc["t"][0]) // H - 1
    assert g["btc"] == round(100 * (btc["c"][j] / btc["o"][i] - 1), 2)
    assert g["btc"] > 0
    row = st["strategies"][0]["fwd"]
    assert row["n"] > 0, "the synthetic wave must close trades"
    series = st["strategies"][0]["equity_curve"]
    assert series[0] == [frozen, 0]
    assert series[-1] == [end, row["ret"]]
    assert all(a[0] < b[0] for a, b in zip(series, series[1:], strict=False))
    # the nomination rule fixed 15.12.2026 before the first record of group D (docs/PIPELINE.md)
    assert st["pipeline"]["rule"] == {"minTrades": 10, "minPf": 1.2, "pfShare": 0.5, "ddMult": 1.5, "minT": 1.5, "afterDays": 30}
    for x in [g, row]:
        if x["n"] == 0:
            assert x["pf"] is None and x["win"] is None
    # the report shows the comparison column and stays readable
    subprocess.run([sys.executable, str(ROOT / "research/shadow-book/report.py"), str(out / "state.json"), str(out / "R.md")],
                   check=True)
    md = (out / "R.md").read_text()
    assert "BTC за то же время" in md and "Ошибки данных" not in md


def test_missing_btc_is_named_not_fatal(tmp_path):
    st, out, _, _, _ = _work(tmp_path, with_btc=False)
    assert st["groups"]["A"]["btc"] is None
    assert any(e["pair"] == "BTC/USDT:USDT" and e["error"].startswith("benchmark") for e in st["errors"])
    subprocess.run([sys.executable, str(ROOT / "research/shadow-book/report.py"), str(out / "state.json"), str(out / "R.md")],
                   check=True)
    assert "Ошибки данных: BTC/USDT:USDT" in (out / "R.md").read_text()


def test_open_position_alone_gives_no_pf(tmp_path):
    """One open winner and no closed trade: PF and win share are empty (were «PF 99», «win 100»)."""
    js = (ROOT / "research/shadow-book/shadow.js").read_text()
    body = js[js.index("function stats(sim)"):js.index("// BTC's price change")]
    script = body + """
const sim = {eq: [1000, 1010], worst: [1000, 1005], trades: [{pnl: 10, reason: 'end'}]};
console.log(JSON.stringify(stats(sim)));
"""
    prelude = "const r2 = (v) => Math.round(v * 100) / 100;\n"
    res = subprocess.run(["node", "-e", prelude + script], check=True, capture_output=True, text=True)
    s = json.loads(res.stdout)
    assert s["n"] == 0 and s["open"] == 1 and s["pf"] is None and s["win"] is None and s["ret"] == 1.0


def test_pool_group_d_is_summed_and_the_pipeline_nominates_only_rules_from_history(tmp_path):
    """«Конвейер» (owner, 15.12.2026): group D (the whole pool) is summed per recipe, not one wallet; a recipe with a
    history rule is nominated by its forward record, the same record without a rule stays control (docs/PIPELINE.md)."""
    _work(tmp_path)
    inv = json.loads((tmp_path / "inventory.json").read_text())
    a = inv["pairs"]["AAA/USDT:USDT"][0]
    inv["pairs"]["AAA/USDT:USDT"] += [
        {**a, "id": "d-cand", "group": "D", "evidence": {"candidate": True, "blend": False, "pf": 1.0, "dd": 90.0}},
        {**a, "id": "d-ctrl", "group": "D", "evidence": {"candidate": False, "blend": False, "pf": 1.0, "dd": 90.0}}]
    inv["rule"] = {"minTrades": 2, "afterDays": 2, "minT": 0}
    (tmp_path / "inventory.json").write_text(json.dumps(inv))
    out = tmp_path / "final2"
    subprocess.run(["node", str(ROOT / "research/shadow-book/shadow.js"), str(tmp_path), str(out)], check=True,
                   capture_output=True, text=True, cwd=ROOT)
    st = json.loads((out / "state.json").read_text())
    by = {r["id"]: r for r in st["strategies"]}
    assert by["t-ema"]["fwd"]["n"] >= 2 and by["t-ema"]["fwd"]["ret"] > 0, "the synthetic wave must earn"
    # the same recipe: identical forward record in A and in D, A's wallet unchanged by D
    assert by["d-cand"]["fwd"] == by["t-ema"]["fwd"] == by["d-ctrl"]["fwd"]
    assert by["d-cand"]["rule"] == "критерии владельца" and by["d-cand"]["status"] == "выдвинут" and by["d-cand"]["nominated"]
    assert by["d-ctrl"]["rule"] is None and by["d-ctrl"]["status"] == "контроль: прошёл бы по тени"
    assert "nominated" not in by["d-ctrl"] and by["d-ctrl"]["forward_only"] == by["d-cand"]["nominated"]
    g = st["groups"]["D"]
    assert g["kind"] == "pool" and g["candidates"]["members"] == 1 and g["control"]["members"] == 1
    assert g["mean"] == by["d-cand"]["fwd"]["ret"] and "ret" not in g
    assert st["groups"]["A"]["usable"] == 1, "group D never joins the A wallet"
    p = st["pipeline"]
    assert p["counts"]["выдвинут"] == 2 and p["nominated"] == ["t-ema|AAA/USDT:USDT", "d-cand|AAA/USDT:USDT"]
    assert p["after"]["n"] == 2 and p["after"]["control"] is not None and p["forward_only"]["n"] == 1
    assert p["monthly"] and {"A", "D+", "D−"} <= set().union(*(m["classes"] for m in p["monthly"]))
    subprocess.run([sys.executable, str(ROOT / "research/shadow-book/report.py"), str(out / "state.json"), str(out / "R.md")],
                   check=True)
    md = (out / "R.md").read_text()
    assert "## Конвейер кандидатов" in md and "выдвинуто 2" in md and "Самопроверка" in md and "весь пул — контроль" in md


def test_freeze_d_queues_only_new_pool_recipes_with_both_history_flags(tmp_path, monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("freeze", ROOT / "research/shadow-book/freeze.py")
    fz = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fz)
    q = lambda d, r: [d, r, 5.0, 3, 0]  # noqa: E731  [date, return, drawdown, trades, partial]
    rows = [
        {"id": "x1", "pair": "AAA/USDT:USDT", "strategy": "macd", "timeframe": "4h", "params": {}, "exits": {"sl": 2},
         "candidate": True, "full": {"pf": 2.0, "n": 40, "dd": 20}, "year": {}, "q": {},
         "blocks": [q("2024-01", 1), q("2024-04", 1), q("2024-07", 2), q("2024-10", 3), q("2025-01", 1), q("2025-04", 1)]},
        {"id": "x2", "pair": "AAA/USDT:USDT", "strategy": "macd", "timeframe": "4h", "params": {}, "exits": {"sl": 2},
         "candidate": False, "full": {"pf": 1.1}, "year": {}, "q": {},
         "blocks": [q("2024-01", 1), q("2024-04", -1), q("2024-07", 2), q("2024-10", 3), q("2025-01", 1), q("2025-04", 1)]},
        {"id": "x3", "pair": "AAA/USDT:USDT", "strategy": "macd", "timeframe": "15m", "params": {}, "exits": {}, "full": {},
         "year": {}, "q": {}, "blocks": []},
    ]
    (tmp_path / "research/stability").mkdir(parents=True)
    (tmp_path / "research/stability/pool-all.json").write_text(json.dumps({"rows": rows}))
    monkeypatch.chdir(tmp_path)
    taken = {"old|AAA/USDT:USDT"}
    d = fz.group_d("2026-12-15T01:00:00Z", taken, 0)
    assert [e["id"] for e in d] == ["x1", "x2"], "15m is not replayable"
    assert d[0]["evidence"]["candidate"] and d[0]["evidence"]["blend"] and d[0]["evidence"]["pf"] == 2.0
    assert not d[1]["evidence"]["candidate"] and not d[1]["evidence"]["blend"], "older quarters 50 % < 60 %"
    assert fz.group_d("2026-12-22T01:00:00Z", taken, 2) == [], "the queue never freezes a recipe twice"


def test_signal_accounting_and_distinct_group_identity(tmp_path):
    original, _, _, frozen, _ = _work(tmp_path)
    inv = json.loads((tmp_path / "inventory.json").read_text())
    a = inv["pairs"]["AAA/USDT:USDT"][0]
    # Same strategy ID and pair in A and C, but a later freeze for C.
    later = datetime.fromtimestamp((frozen + 96 * H) / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    inv["pairs"]["AAA/USDT:USDT"].append({**a, "group": "C", "frozen": later})
    (tmp_path / "inventory.json").write_text(json.dumps(inv))
    out = tmp_path / "distinct"
    subprocess.run(["node", str(ROOT / "research/shadow-book/shadow.js"), str(tmp_path), str(out)],
                   check=True, capture_output=True, text=True, cwd=ROOT)
    st = json.loads((out / "state.json").read_text())
    assert st["groups"]["A"] == original["groups"]["A"]
    by = {r["group"]: r for r in st["strategies"]}
    assert by["A"]["trade_history"] == original["strategies"][0]["trade_history"]
    assert by["A"]["fwd"]["hours"] - by["C"]["fwd"]["hours"] == 96
    for row in by.values():
        x = row["execution"]
        assert x["signalBars"] == sum(x[k] for k in ("ambiguous", "blockedPosition", "insufficientWallet",
                                                    "invalidAtr", "sizeRejected", "entries"))
        assert x["entries"] == row["fwd"]["n"] + row["fwd"]["open"]
        assert x["signalBars"] > 0


def test_inventory_endpoint_rejects_stale_shards(tmp_path):
    _, _, _, _, end = _work(tmp_path)
    inv = json.loads((tmp_path / "inventory.json").read_text())
    inv["end"] = end + H
    (tmp_path / "inventory.json").write_text(json.dumps(inv))
    out = tmp_path / "stale"
    proc = subprocess.run(["node", str(ROOT / "research/shadow-book/shadow.js"), str(tmp_path), str(out)],
                          capture_output=True, text=True, cwd=ROOT)
    assert proc.returncode != 0 and "endpoint differs from inventory" in proc.stderr
    assert not (out / "state.json").exists()


def test_atlas_uses_quarter_hour_execution_without_hourly_wallet_mix(tmp_path):
    st, _, _, frozen, end = _work(tmp_path)
    inv_path = tmp_path / "inventory.json"
    inv = json.loads(inv_path.read_text())
    pair = "AAA/USDT:USDT"
    prefix = tmp_path / "native" / "AAA_USDT_USDT__"
    meta_path = Path(str(prefix) + "meta.json")
    meta = json.loads(meta_path.read_text())
    step = H // 4
    times = list(range(meta["launch"] // step * step, end, step))
    n = len(times)
    bars = {"t": times, "o": [100.] * n, "h": [101.] * n, "l": [99.] * n,
            "c": [100.] * n, "v": [1.] * n}
    signal = [False] * n
    signal[times.index(frozen + step) - 1] = True
    Path(str(prefix) + "15m.json").write_text(json.dumps(bars))
    Path(str(prefix) + "atlas-test-atlas.json").write_text(json.dumps(
        {"t": times, "sig": signal, "side": -1, "atr": [1.] * n}))
    meta["coverage"]["15m"] = {"usable": True}
    meta_path.write_text(json.dumps(meta))
    row = {**inv["pairs"][pair][0], "id": "atlas-test", "group": "C", "strategy": "atlas_frozen",
           "timeframe": "15m", "exits": {"sl": 5, "tp": 1, "tr": 0, "hold": 2}}
    inv["pairs"][pair].append(row)
    inv_path.write_text(json.dumps(inv))
    out = tmp_path / "atlas"
    subprocess.run(["node", str(ROOT / "research/shadow-book/shadow.js"), str(tmp_path), str(out)],
                   check=True, capture_output=True, text=True, cwd=ROOT)
    after = json.loads((out / "state.json").read_text())
    atlas = next(x for x in after["strategies"] if x["id"] == "atlas-test")
    assert atlas["trade_history"][0]["entry"] == frozen + step
    assert atlas["trade_history"][0]["exit"] == frozen + 3 * step
    assert after["groups"]["C"]["usable"] == 1 and after["groups"]["C"]["pooled_members"] == 0
    assert after["groups"]["A"] == st["groups"]["A"]


def test_delisted_contract_archive_does_not_nominate_or_create_settlement(tmp_path):
    base, _, _, _, end = _work(tmp_path)
    pair = "AAA/USDT:USDT"
    inv_path = tmp_path / "inventory.json"
    inv = json.loads(inv_path.read_text())
    cutoff = {"end": end, "at": datetime.fromtimestamp(end/1000, UTC).isoformat(), "source": "https://example.test/notice"}
    inv.update(end=end + H, delistings={pair: cutoff})
    active = "BBB/USDT:USDT"
    inv["pairs"][active] = [{**inv["pairs"][pair][0], "pair": active, "id": "active"}]
    native = tmp_path / "native"
    pre = native / "AAA_USDT_USDT__"
    meta_path = Path(str(pre) + "meta.json")
    old_meta = json.loads(meta_path.read_text())
    meta_path.write_text(json.dumps({**old_meta, "terminal": cutoff}))
    for kind in ("1h", "funding", "meta"):
        d = json.loads(Path(str(pre) + kind + ".json").read_text())
        if kind == "1h":
            d["t"].append(end)
            for k in "ohlcv":
                d[k].append(d[k][-1])
        elif kind == "meta":
            d = {**old_meta, "end": end + H}
        (native / ("BBB_USDT_USDT__" + kind + ".json")).write_text(json.dumps(d))
    inv_path.write_text(json.dumps(inv))
    out = tmp_path / "retired"
    subprocess.run(["node", str(ROOT / "research/shadow-book/shadow.js"), str(tmp_path), str(out)],
                   check=True, capture_output=True, text=True, cwd=ROOT)
    report = json.loads((out / "state.json").read_text())
    archived = next(r for r in report["strategies"] if r["pair"] == pair)
    assert archived["terminal"]["complete"]
    assert archived["status"] == "архив: делистинг" and "nominated" not in archived
    assert archived["last_good"]["trade_history"] == base["strategies"][0]["trade_history"]
    assert archived["terminal"]["settlement_pending"] == bool(base["strategies"][0]["fwd"]["open"])
    assert report["coverage"]["current"] == 1 and report["coverage"]["delisted"] == 1
    assert report["groups"]["A"]["pooled_members"] == 1
    assert report["attribution"]["delisted"]["all"]["n"] == archived["last_good"]["fwd"]["n"]


def test_delisting_registry_is_prospective_and_prevents_new_freeze():
    import importlib.util

    spec = importlib.util.spec_from_file_location("freeze", ROOT / "research/shadow-book/freeze.py")
    fz = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fz)
    assert not fz.delisted("PNUT/USDT:USDT", "2026-12-17T08:00:00Z")
    assert fz.delisted("PNUT/USDT:USDT", "2026-12-17T09:00:00Z")
    assert fz.delisted("AIOZ/USDT:USDT", "2026-12-19T09:00:00Z")
    assert not fz.delisted("SOL/USDT:USDT", "2026-12-21T00:00:00Z")

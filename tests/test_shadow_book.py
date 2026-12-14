"""The shadow book (research/shadow-book): BTC over the same hours per group, PF from closed trades only (14.12.2026)."""
import json
import math
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
H = 3_600_000
D = 24 * H
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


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

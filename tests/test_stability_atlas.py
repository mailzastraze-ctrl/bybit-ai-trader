"""Stability scorecard: Atlas recipes of the roster are shown from Atlas' whole-history exam (14.12.2026).

The hourly replay cannot run a 45m Atlas recipe, and the card used to leave SOL out silently (10 of the 11 strategies
that trade). Now its exam row sits next to the others, judged by the same verdict, with BTC and the regime per quarter.
"""
import json
import math
import os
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


def _day(ms):
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d")


def _run(tmp_path):
    start, hours = 1_790_000_000_000 // D * D, 1200
    end = start + hours * H
    native = tmp_path / "native"
    native.mkdir()
    pre = lambda p: str(native / (p.replace("/", "_").replace(":", "_") + "__"))  # noqa: E731
    coin = "AAA/USDT:USDT"
    Path(pre(coin) + "1h.json").write_text(json.dumps(_series(start, hours, 2.0, 0.08, 97)))
    Path(pre(coin) + "funding.json").write_text(json.dumps({"t": list(range(start, end, 8 * H)), "r": [0.0001] * (hours // 8)}))
    Path(pre(coin) + "meta.json").write_text(json.dumps({"launch": start, "end": end, "tiers": [[1e9, 0.5, 50.0]],
                                                         "coverage": {"1h": {"usable": True}}, "qty": {}}))
    btc = _series(start, hours, 100_000.0, 0.0, 10)
    Path(pre("BTC/USDT:USDT") + "1h.json").write_text(json.dumps(btc))
    # Atlas' exam: one partial and one whole quarter inside the candles, so BTC can be measured over the same days.
    a, b, c = start + 2 * D, start + 20 * D, start + 45 * D
    blocks = [{"from": _day(a), "to": _day(b), "n": 5, "ret": 4.0, "pf": 1.5, "dd": 3.0, "win": 60, "partial": True, "coin": 1.0},
              {"from": _day(b), "to": _day(c), "n": 9, "ret": 12.5, "pf": 1.8, "dd": 6.0, "win": 55, "coin": -3.0}]
    exam = {"end": _day(c), "engine": "2.2.0", "results": [{
        "symbol": "SOLUSDT", "id": "173183c8917dcd", "name": "Atlas SOL", "from": _day(a), "to": _day(c), "years": 0.12,
        "cagr": 35.38, "full": {"from": _day(a), "to": _day(c), "n": 680, "ret": 377.51, "pf": 1.25, "dd": 72.42, "win": 52.79, "coin": -61.99},
        "year": {"n": 140, "ret": 161.44, "pf": 2.13, "dd": 13.78}, "q": {"n": 33, "ret": 36.84, "pf": 2.66, "dd": 6.41},
        "stress": {"n": 680, "ret": 98.64, "pf": 1.14, "dd": 82.08}, "blocks": blocks, "verdict": "red",
        "reasons": ["PF за всю историю 1.25"], "config": {"frame": 45}}]}
    (tmp_path / "exam.json").write_text(json.dumps(exam))
    recipe = {"id": "t-ema", "strategy": "ema_cross", "timeframe": "1h", "params": {"fast": 5, "slow": 20, "trend": 0},
              "exits": {"sl": 3, "tp": 0, "tr": 0, "hold": 0}, "role": "active"}
    inv = {"pairs": {coin: [recipe], "BTC/USDT:USDT": [{"id": "benchmark", "strategy": "benchmark", "timeframe": "1h", "params": {},
                                                       "exits": {}, "role": "benchmark"}]},
           "atlas": [{"pair": "SOL/USDT:USDT", "id": "atlas-sol-eff8-v1", "atlas_id": "173183c8917dcd", "role": "active",
                      "frame": "45m", "strategy": "efficiency", "name": "Atlas: Импульс эффективности Кауфмана 45m, шорт"},
                     {"pair": "XYZ/USDT:USDT", "id": "atlas-xyz", "atlas_id": "missing", "role": "active", "frame": "45m"}],
           "benchmark": "BTC/USDT:USDT", "portfolio": {"shares": 3, "leverage": 7, "capital": 60000}}
    (tmp_path / "inventory.json").write_text(json.dumps(inv))
    out = tmp_path / "final"
    subprocess.run(["node", str(ROOT / "research/stability/scorecard.js"), str(tmp_path), str(out)], check=True,
                   capture_output=True, text=True, cwd=ROOT, env={"PATH": os.environ["PATH"], "ATLAS_EXAM": str(tmp_path / "exam.json")})
    return json.loads((out / "scorecard.json").read_text()), out, btc, (a, b, c)


def test_atlas_recipe_is_a_row_with_the_same_verdict_rule_and_btc_per_quarter(tmp_path):
    sc, out, btc, (a, b, c) = _run(tmp_path)
    assert [s["coin"] for s in sc["strategies"]] == ["AAA"], "Atlas rows stay out of the hourly strategies"
    assert [s["coin"] for s in sc["atlas"]] == ["SOL"]
    s = sc["atlas"][0]
    assert s["source"] == "atlas" and s["role"] == "active" and s["timeframe"] == "45m"
    assert s["full"]["cagr"] == 35.38 and s["full"]["blocks"] == 1 and s["full"]["positiveBlocks"] == 1
    assert s["year"]["ret"] == 161.44 and s["q"]["ret"] == 36.84 and s["stress2"]["full"]["ret"] == 98.64
    # the card's own rule (three levels), not Atlas' pass/fail: profitable but weak on PF, drawdown and history length
    assert s["verdict"]["level"] == "yellow"
    why = " ".join(s["verdict"]["why"])
    assert "1.25" in why and "72.42" in why and "короче" in why
    assert s["atlas_verdict"]["level"] == "red"
    i, j = (b - btc["t"][0]) // H, (c - btc["t"][0]) // H - 1
    assert s["blocks"][1]["btc"] == round(100 * (btc["c"][j] / btc["o"][i] - 1), 2)
    assert s["blocks"][1]["regime"] in ("рост", "падение", "боковик")
    # a roster Atlas recipe without an exam result is named, not dropped
    assert any(e["pair"] == "XYZ/USDT:USDT" and e["role"] == "active" and "missing" in e["error"] for e in sc["errors"])
    # the portfolio replay holds only the hourly strategies
    assert sc["portfolio"]["live"]["strategies"] == ["AAA"]


def test_report_lists_the_atlas_row_and_says_it_is_outside_the_portfolio(tmp_path):
    _, out, _, _ = _run(tmp_path)
    subprocess.run([sys.executable, str(ROOT / "research/stability/report.py"), str(out / "scorecard.json"), str(out / "R.md")], check=True)
    md = (out / "R.md").read_text()
    assert "SOL 45m (Atlas)" in md
    assert "Без SOL" in md and "1/3 не используется" in md
    assert "Экзамен Atlas (те же пороги, только «прошёл / не прошёл»): не прошёл" in md
    assert "1/3 на вход" in md

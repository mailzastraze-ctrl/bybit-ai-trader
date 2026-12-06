"""Luck recheck (screener/recheck.js, intraday/recheck.py): the null history keeps every candle's size and
the coin's drift but not its direction; 4h–12h candles are built the same way from 2h ones; p-values and
the multiplicity rules."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from intraday import recheck  # noqa: E402

node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


@node
def test_null_history_keeps_sizes_and_drift_and_aggregates_like_bybit(tmp_path):
    rng = np.random.default_rng(1)
    n = 600
    c = 100 * np.exp(np.cumsum(rng.normal(-0.0005, 0.01, n)))
    o = np.r_[c[0], c[:-1]] * np.exp(rng.normal(0, 0.001, n))
    h, low = np.maximum(o, c) * 1.004, np.minimum(o, c) * 0.996
    t0 = 1_700_006_400_000 // 43_200_000 * 43_200_000            # a 12h boundary
    d = {"t": [t0 + i * 7_200_000 for i in range(n)], "o": o.tolist(), "h": h.tolist(), "l": low.tolist(), "c": c.tolist(), "v": [1] * n}
    f = tmp_path / "d.json"
    f.write_text(json.dumps(d))
    js = ("const R=require(process.argv[1]);const d=JSON.parse(require('fs').readFileSync(process.argv[2]));"
          "const q=R.nullHistory(d,3);process.stdout.write(JSON.stringify({q,a4:R.aggregate(d,2),a12:R.aggregate(q,6)}))")
    out = json.loads(subprocess.run(["node", "-e", js, str(ROOT / "screener" / "recheck.js"), str(f)], check=True,
                                    capture_output=True, text=True, timeout=60).stdout)
    q = out["q"]
    r, rq = np.diff(np.log(c)), np.diff(np.log(q["c"]))
    mu = r.mean()
    assert np.allclose(np.abs(r - mu), np.abs(rq - mu))                # each move mirrored around the mean
    assert 0.35 < np.mean(np.isclose(r, rq)) < 0.65                    # about half the candles flipped
    for i in range(n):
        assert q["h"][i] >= max(q["o"][i], q["c"][i]) - 1e-9 and q["l"][i] <= min(q["o"][i], q["c"][i]) + 1e-9
    a4 = out["a4"]
    assert a4["t"][0] == t0 and a4["o"][0] == d["o"][0] and a4["c"][0] == d["c"][1] and a4["h"][0] == max(d["h"][:2])
    assert all((t - t0) % 14_400_000 == 0 for t in a4["t"]) and len(out["a12"]["t"]) == n // 6


def test_p_values_and_multiplicity():
    nb = [0.0] * 40 + list(np.random.default_rng(2).gumbel(1.0, 0.2, 160))
    hi = recheck.tail_p(nb, 3.5)
    assert hi is not None and hi < 1e-3 and recheck.tail_p(nb, 1.0) > 0.1
    assert recheck.tail_p(nb[:50], 3.5) is None                        # too few nulls for a tail fit
    docs = [{"coins": {
        "MEW/USDT:USDT": {"real_best": 3.5, "nulls": 200, "exceed": 0, "null_best": nb, "real_survivors": [{"name": "MACD", "timeframe": "4h", "score": 3.5}]},
        "MNT/USDT:USDT": {"real_best": 1.2, "nulls": 20, "exceed": 5, "null_best": nb[:20], "stopped_early": True},
        "UMA/USDT:USDT": {"real_best": 0.0, "nulls": 0, "exceed": 0, "null_best": []}}}]
    doc = recheck.merge(docs, desks={f"C{i}/USDT:USDT" for i in range(150)}, screened=223)
    by = {r["pair"]: r for r in doc["coins"]}
    assert doc["rule"] == "targeted"
    assert by["MNT/USDT:USDT"]["p_emp"] == pytest.approx(6 / 21, abs=1e-4) and not by["MNT/USDT:USDT"]["confirmed"]
    assert by["UMA/USDT:USDT"]["p"] == 1.0 and not by["UMA/USDT:USDT"]["confirmed"]
    assert by["MEW/USDT:USDT"]["p_adj"] == pytest.approx(min(1.0, 223 * by["MEW/USDT:USDT"]["p"]))
    assert by["MEW/USDT:USDT"]["confirmed"] is (by["MEW/USDT:USDT"]["p_adj"] <= 0.05)
    md = recheck.markdown(doc, "now")
    assert "MEW" in md and "Protocol" in md and "p × 223" in md


def _coin(e, k=200):
    return {"real_best": 2.2, "nulls": k, "exceed": e, "null_best": [1.0] * k}


def test_hand_picked_coins_are_corrected_for_every_screened_coin():
    # 06.12.2026: eight coins picked because they had the green mark; each beats 199 of 200 null searches.
    # BH over the eight alone "confirmed" them all; they were chosen among 225 screened coins → p × 225.
    picked = {f"P{i}/USDT:USDT": _coin(1) for i in range(8)}
    doc = recheck.merge([{"coins": picked}], desks={f"C{i}/USDT:USDT" for i in range(155)}, screened=225)
    assert doc["rule"] == "targeted" and doc["confirmed"] == []
    assert all(r["bh"] for r in doc["coins"])                          # what the old rule would have confirmed
    assert all(r["p_adj"] == pytest.approx(min(1.0, 225 * 2 / 201)) for r in doc["coins"])


def test_every_desk_coin_rechecked_uses_bh():
    allc = {f"C{i}/USDT:USDT": _coin(1 if i < 2 else 150) for i in range(10)}
    doc = recheck.merge([{"coins": allc}], desks=set(allc), screened=225)
    assert doc["rule"] == "all"
    assert {r["pair"] for r in doc["coins"] if r["confirmed"]} == {r["pair"] for r in doc["coins"] if r["bh"]}
    assert "Benjamini" in recheck.markdown(doc, "now")

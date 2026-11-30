"""«Поток и стакан» (docs/FLOW.md): archive parsing, universe units."""

from __future__ import annotations

import gzip
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
DAY = 1795824000  # 2026-11-28 00:00 UTC
F = 11


def _trades_file(tmp: Path) -> Path:
    rows = ["timestamp,symbol,side,size,price,tickDirection,trdMatchID,grossValue,homeNotional,foreignNotional,RPI"]
    # bar 0: buy 2 @ 100 (00:00:10), sell 1 @ 101 (00:05), buy 10 @ 99 (00:14:59) ; bar 1: sell 3 @ 98 (00:15:00)
    for ts, side, q, p in ((10, "Buy", 2, 100.0), (300, "Sell", 1, 101.0), (899.9, "Buy", 10, 99.0), (900.0, "Sell", 3, 98.0)):
        rows.append(f"{DAY + ts:.4f},ABCUSDT,{side},{q},{p},PlusTick,x,0,{q},{q * p},0")
    f = tmp / "ABCUSDT2026-11-28.csv.gz"
    f.write_bytes(gzip.compress(("\n".join(rows) + "\n").encode()))
    return f


@node
def test_trades_day_bars(tmp_path):
    f = _trades_file(tmp_path)
    out = subprocess.run(["node", str(ROOT / "screener/flowdata.js"), "parse-trades", str(f), "--threshold", "500"],
                         capture_output=True, text=True, check=True)
    d = json.loads(out.stdout)
    b0, b1, b2 = d["b"][0:F], d["b"][F:2 * F], d["b"][2 * F:3 * F]
    # o h l c vb qv bq n bn lb ls
    assert b0 == [100.0, 101.0, 99.0, 99.0, 13.0, 1291.0, 1190.0, 3, 2, 990.0, 0.0]
    assert b1 == [98.0, 98.0, 98.0, 98.0, 3.0, 294.0, 0.0, 1, 0, 0.0, 0.0]
    assert b2 == [None] * F                       # no trade in the bar
    assert d["trades"] == 4 and d["p99"] == 990.0


@node
def test_book_day_samples_minute_ends(tmp_path):
    t0 = DAY * 1000
    lines = [{"topic": "orderbook.200.ABCUSDT", "type": "snapshot", "ts": t0,
              "data": {"b": [["99", "10"], ["98", "10"]], "a": [["101", "5"], ["102", "5"]]}},
             # 00:00:30 the best ask is taken away; 00:01:10 a new minute → the first minute's state is sampled
             {"type": "delta", "ts": t0 + 30_000, "data": {"b": [], "a": [["101", "0"]]}},
             {"type": "delta", "ts": t0 + 70_000, "data": {"b": [["99", "20"]], "a": []}},
             {"type": "delta", "ts": t0 + 16 * 60_000, "data": {"b": [], "a": []}}]
    f = tmp_path / "2026-11-28_ABCUSDT_ob200.data"
    f.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    out = subprocess.run(["node", str(ROOT / "screener/flowdata.js"), "parse-book", str(f)], capture_output=True, text=True, check=True)
    b = json.loads(out.stdout)["b"]
    K = 8   # spr b10 a10 b50 a50 b200 a200 ns
    bar0, bar1 = b[0:K], b[K:2 * K]
    # minute 0: bid 99×10 + 98×10, ask 102×5 (101 removed) → spread (102−99)/100.5; minute 1: bid 99×20 + 98×10
    assert bar0[7] == 2
    assert bar0[1] == round(((99 * 10 + 98 * 10) + (99 * 20 + 98 * 10)) / 2)
    assert bar0[2] == 510
    assert abs(bar0[0] - 3 / 100.5 * 1e4) < 0.01
    assert bar1[7] == 1 and bar1[1] == 99 * 20 + 98 * 10


def test_universe_units_and_shards():
    from flow import universe as U
    assert [U.shard_of(s) for s in U.HEAVY] == [0, 1, 2, 3, 4]
    assert all(5 <= U.shard_of(s) < U.SHARDS for s in ("ARBUSDT", "AAPLUSDT", "XAUUSDT"))
    now = DAY * 1000 + 3_600_000
    doc = {"assets": [{"symbol": "BTCUSDT", "launch": 1585000000000, "shard": 0},
                      {"symbol": "AAPLUSDT", "launch": DAY * 1000 - 40 * 86_400_000, "shard": U.shard_of("AAPLUSDT")}]}
    u = U.units(doc, now)
    btc = u[0]
    trades = [x for x in btc if x.startswith("trades")]
    book = [x for x in btc if x.startswith("book")]
    assert trades[0] == "trades --symbol BTCUSDT --from 2026-11-01 --to 2026-11-27 --first 2024-11-28"
    assert len(trades) == 25 and book[0].startswith("book --symbol BTCUSDT --from 2026-11-01") and book[-1].endswith("--to 2025-12-31")
    aapl = u[U.shard_of("AAPLUSDT")]
    assert aapl[-1] == "book --symbol AAPLUSDT --from 2026-10-19 --to 2026-10-31"

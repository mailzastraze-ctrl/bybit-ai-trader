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
    assert trades[0] == "trades --symbol BTCUSDT --from 2026-11-01 --to 2026-11-27 --first 2024-10-29"
    assert len(trades) == 26 and book[0].startswith("book --symbol BTCUSDT --from 2026-11-01") and book[-1].endswith("--to 2025-12-31")
    aapl = u[U.shard_of("AAPLUSDT")]
    assert aapl[-1] == "book --symbol AAPLUSDT --from 2026-10-19 --to 2026-10-31"


@node
def test_features_use_no_future_bars():
    js = r"""
const FL = require(process.argv[1]);
const n = 400, mk = (seed) => { let s = seed; const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
  const d = { t: new Float64Array(n), o: new Float64Array(n), h: new Float64Array(n), l: new Float64Array(n), c: new Float64Array(n),
    qv: new Float32Array(n), bq: new Float32Array(n), lb: new Float32Array(n), ls: new Float32Array(n), b50: new Float32Array(n), a50: new Float32Array(n) };
  for (let i = 0; i < n; i++) { d.t[i] = 1.7e12 + i * 72e5; d.c[i] = d.o[i] = d.h[i] = d.l[i] = 100 + r(); d.qv[i] = 1 + r(); d.bq[i] = d.qv[i] * r();
    d.lb[i] = r(); d.ls[i] = r(); d.b50[i] = r(); d.a50[i] = r(); } return d; };
const a = mk(3), b = mk(3), cut = 300;
for (let i = cut + 1; i < n; i++) { b.qv[i] *= 7; b.bq[i] = 0; b.lb[i] = 9; b.b50[i] = 0; b.c[i] *= 2; }
const oi = { t: Array.from({ length: n * 2 }, (_, k) => 1.7e12 + k * 36e5), oi: Array.from({ length: n * 2 }, (_, k) => 1000 + k) };
const oiB = { t: oi.t, oi: oi.oi.map((x, k) => (oi.t[k] > a.t[cut] + 72e5 ? x * 3 : x)) };
const f = (d, o) => [FL.relVolume(d, 12)[cut], FL.flowShare(d, 4)[cut], FL.bigShare(d, 4)[cut], FL.bookImbalance(d, 50)[cut], FL.oiChange(d, 72e5, o, 24)[cut]];
process.stdout.write(JSON.stringify([f(a, oi), f(b, oiB)]));
"""
    out = subprocess.run(["node", "-e", js, str(ROOT / "screener/flowlib.js")], capture_output=True, text=True, check=True)
    x, y = json.loads(out.stdout)
    assert all(v is not None for v in x) and x == y


@node
def test_champions_check_runs_on_a_synthetic_coin(tmp_path):
    gen = r"""
const fs = require('fs'), zlib = require('zlib'), path = require('path'), dir = process.argv[1];
const DAY = 864e5, t0 = Date.parse('2024-11-01T00:00:00Z'), t1 = Date.parse('2026-01-31T00:00:00Z');
let p = 1, s = 7; const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
const tr = {}, bk = {};
for (let t = t0; t <= t1; t += DAY) { const date = new Date(t).toISOString().slice(0, 10), b = [], ob = [];
  for (let k = 0; k < 96; k++) { const o = p; p *= 1 + 0.004 * (r() - 0.5); const q = 1e5 * (0.5 + r());
    b.push(o, Math.max(o, p) * 1.001, Math.min(o, p) * 0.999, p, q / p, q, q * r(), 100, 50, q * 0.05 * r(), q * 0.05 * r());
    ob.push(5, 1, 1, 1e5 * r(), 1e5 * r(), 1, 1, 15); }
  const m = date.slice(0, 7);
  (tr[m] = tr[m] || { v: 1, days: {} }).days[date] = { b, p99: 1 };
  if (t >= Date.parse('2025-12-01T00:00:00Z')) (bk[m] = bk[m] || { v: 1, days: {} }).days[date] = { b: ob }; }
for (const [kind, docs] of [['trades', tr], ['book', bk]]) for (const [m, doc] of Object.entries(docs)) {
  const f = path.join(dir, 'cache', kind, 'MNTUSDT', m + '.json.gz'); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, zlib.gzipSync(JSON.stringify(doc))); }
fs.mkdirSync(path.join(dir, 'funding'), { recursive: true });
"""
    subprocess.run(["node", "-e", gen, str(tmp_path)], check=True)
    subprocess.run(["node", str(ROOT / "screener/flowchamp.js"), "--cache", str(tmp_path / "cache"), "--funding", str(tmp_path / "funding"),
                    "--out", str(tmp_path / "out"), "--only", "MNTUSDT"], check=True, capture_output=True, text=True)
    doc = json.loads((tmp_path / "out/champions.json").read_text())
    ch = doc["champions"][0]
    assert ch["sym"] == "MNTUSDT" and ch["periods"]["P1"]["base"]["n"] > 10 and ch["periods"]["P2"]["base"]["n"] > 0
    p1 = ch["periods"]["P1"]["variants"]
    assert p1["book"]["available"] is False and p1["cvd"]["available"] is True
    cvd = p1["cvd"]
    assert cvd["kept"]["n"] + cvd["dropped"]["n"] + cvd["unknown"] == ch["periods"]["P1"]["base"]["n"]
    assert ch["periods"]["P2"]["variants"]["book"]["available"] is True
    assert (tmp_path / "out/CHAMPIONS.md").read_text().startswith("# Четыре чемпиона")
    ex = ch["periods"]["P1"]["execution"]
    assert ex["taker"]["n"] == ch["periods"]["P1"]["base"]["n"] and ex["taker"]["mean"] == ch["periods"]["P1"]["base"]["mean"]
    assert 0 <= ex["fill_rate"] <= 1 and ex["maker_skip"]["n"] + ex["missed"]["n"] == ex["taker"]["n"]


@node
def test_window_uses_only_trades_closed_before_the_date():
    js = r"""
const F = require(process.argv[1]), DAY = 864e5, T = Date.parse('2026-03-02T00:00:00Z');
// three trades: closed 10 days before T, open across T (exit after T), entered after T
const rows = [T - 20 * DAY, T - 10 * DAY, 1, 100, 110, 0, 0,  T - 3 * DAY, T + 2 * DAY, 1, 100, 90, 0, 0,  T + DAY, T + 3 * DAY, -1, 100, 95, 0, 0];
const s = F.series(Float64Array.from(rows));
const w = F.windowStat(s, T, 30);
process.stdout.write(JSON.stringify({ n: w.n, sum: +w.sum.toFixed(2) }));
"""
    out = subprocess.run(["node", "-e", js, str(ROOT / "screener/flow.js")], capture_output=True, text=True, check=True)
    d = json.loads(out.stdout)
    # only the first trade: +10 % = 1 000 bp minus the round trip of bucket A (2 × (5.5 + 2) = 15 bp)
    assert d == {"n": 1, "sum": 985.0}


@node
def test_flow_exam_runs_end_to_end_on_a_synthetic_market(tmp_path):
    gen = r"""
const fs = require('fs'), zlib = require('zlib'), path = require('path'), dir = process.argv[1];
const DAY = 864e5, t0 = Date.parse('2025-09-01T00:00:00Z'), t1 = Date.parse('2026-02-22T00:00:00Z'), uni = { assets: [] };
['AAAUSDT', 'BBBUSDT'].forEach((sym, si) => { let p = 10 + si, s = 5 + si; const r = () => (s = (s * 16807) % 2147483647) / 2147483647, tr = {}, bk = {};
  for (let t = t0; t <= t1; t += DAY) { const date = new Date(t).toISOString().slice(0, 10), b = [], ob = [];
    for (let k = 0; k < 96; k++) { const o = p, q = 7e5 * (0.5 + r()), buy = r(); p *= 1 + 0.003 * (r() - 0.5);
      b.push(o, Math.max(o, p) * 1.001, Math.min(o, p) * 0.999, p, q / p, q, q * buy, 100, 50, q * 0.1 * r(), q * 0.1 * r());
      ob.push(3, 1, 1, 1e5 * r(), 1e5 * r(), 1, 1, 15); }
    const m = date.slice(0, 7); (tr[m] = tr[m] || { v: 1, days: {} }).days[date] = { b, p99: 1 };
    if (t >= Date.parse('2025-12-01T00:00:00Z')) (bk[m] = bk[m] || { v: 1, days: {} }).days[date] = { b: ob }; }
  for (const [kind, docs] of [['trades', tr], ['book', bk]]) for (const [m, doc] of Object.entries(docs)) {
    const f = path.join(dir, 'cache', kind, sym, m + '.json.gz'); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, zlib.gzipSync(JSON.stringify(doc))); }
  uni.assets.push({ symbol: sym, pair: sym.replace('USDT', '') + '/USDT:USDT', kind: 'crypto', launch: 0 }); });
fs.mkdirSync(path.join(dir, 'funding'), { recursive: true });
fs.writeFileSync(path.join(dir, 'universe.json'), JSON.stringify(uni));
"""
    subprocess.run(["node", "-e", gen, str(tmp_path)], check=True)
    subprocess.run(["node", str(ROOT / "screener/flow.js"), "--work", str(tmp_path), "--out", str(tmp_path / "out"), "--workers", "2"],
                   check=True, capture_output=True, text=True, timeout=300)
    doc = json.loads((tmp_path / "out/exam.json").read_text())
    assert len(doc["variants"]) == 30 and len(doc["assets"]) == 2 and doc["missing"] == []
    assert doc["forward_date"] == 1771804800000            # Monday 2026-02-23: the week after the last complete day
    for v in doc["variants"]:
        assert len(v["pnl"]) == len(v["base"]) == doc["day_axis"]["days"]
        assert all(t[0] >= doc["exam_start"] for t in v["trades"])
    from flow import report as RP
    RP.merge(tmp_path, tmp_path / "res", 1771900000000)
    rep = json.loads((tmp_path / "res/report.json").read_text())
    assert rep["primary"]["id"] == "asset-90-G4" and len(rep["ablation"]) == 24
    assert (tmp_path / "res/forward/2026-02-23.json").exists()



@node
def test_edge_map_finds_a_planted_continuation_out_of_sample(tmp_path):
    gen = r"""
const fs = require('fs'), zlib = require('zlib'), path = require('path'), dir = process.argv[1];
const DAY = 864e5, t0 = Date.parse('2026-09-01T00:00:00Z'), t1 = Date.parse('2026-10-20T00:00:00Z');
let p = 100, s = 3, drift = 0; const r = () => (s = (s * 16807) % 2147483647) / 2147483647, tr = {};
for (let t = t0; t <= t1; t += DAY) { const date = new Date(t).toISOString().slice(0, 10), m = [];
  for (let k = 0; k < 1440; k++) { const q = 1e5 * (0.5 + r()), buy = r(), fl = 2 * buy - 1;
    p *= 1 + 0.0005 * (r() - 0.5) + drift; drift = 0.8 * drift + (Math.abs(fl) > 0.97 ? 0.0003 * Math.sign(fl) : 0);
    m.push(p, p * 1.0003, p * 0.9997, Math.round(q), Math.round(q * buy), 0, 0); }
  const mo = date.slice(0, 7); (tr[mo] = tr[mo] || { v: 1, days: {} }).days[date] = { m, p99: 1 }; }
for (const [mo, doc] of Object.entries(tr)) { const f = path.join(dir, 'cache', 'trades1m', 'BTCUSDT', mo + '.json.gz'); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, zlib.gzipSync(JSON.stringify(doc))); }
fs.mkdirSync(path.join(dir, 'funding'), { recursive: true });
"""
    subprocess.run(["node", "-e", gen, str(tmp_path)], check=True)
    subprocess.run(["node", str(ROOT / "screener/flowmap.js"), "--cache", str(tmp_path / "cache"), "--funding", str(tmp_path / "funding"),
                    "--symbols", "BTCUSDT", "--out", str(tmp_path / "out")], check=True, capture_output=True, text=True)
    doc = json.loads((tmp_path / "out/edgemap.json").read_text())
    row = next(r for r in doc["rows"] if r["group"] == "all" and r["type"] == "flow" and r["h"] == 5)
    assert row["direction"] == "continue" and row["oos_t"] > 3 and row["oos_bp"] > 1      # the planted drift, out of sample
    assert all(r["search"]["n"] == 0 for r in doc["rows"] if r["type"] in ("book", "thin", "oi", "fund"))   # no data → no events

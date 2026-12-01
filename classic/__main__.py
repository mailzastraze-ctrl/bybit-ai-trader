"""«Классика» – known rules on the longest history, plain units (owner, 01.12.2026).

    python -m classic binance --out work/classic/series                            # long spot history (archive)
    python -m classic bybit  --out work/classic/series --server URL --run-id ID   # Bybit 1h + funding (relay)
    python -m classic assets --dir work/classic/series                             # one asset list for the simulator
    python -m classic report --result work/classic/result.json --out research/classic
    python -m classic post   --result work/classic/result.json --server URL --run-id ID

The simulator is `classic/sim.js` (node). Long history: Binance's public data archive (data.binance.vision:
BTC/ETH since 2017, PAXG = gold since 2019); Dukascopy refuses GitHub's runners (HTTP 403).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HOUR_MS = 3_600_000
CRYPTO = {  # Bybit linear perpetuals: big coins, the four champions' coins, meme coins
    "BTCUSDT": "Биткоин", "ETHUSDT": "Эфир", "SOLUSDT": "Solana", "XRPUSDT": "XRP", "BNBUSDT": "BNB",
    "DOGEUSDT": "Dogecoin", "ADAUSDT": "Cardano", "LINKUSDT": "Chainlink", "AVAXUSDT": "Avalanche",
    "LTCUSDT": "Litecoin", "TONUSDT": "Toncoin", "SUIUSDT": "Sui", "MNTUSDT": "Mantle", "UMAUSDT": "UMA",
    "ARBUSDT": "Arbitrum", "MEWUSDT": "MEW (мем)", "1000PEPEUSDT": "PEPE (мем)", "WIFUSDT": "WIF (мем)",
    "1000BONKUSDT": "BONK (мем)", "SHIB1000USDT": "SHIB (мем)", "POPCATUSDT": "POPCAT (мем)",
    "FARTCOINUSDT": "FARTCOIN (мем)", "XAUUSDT": "Золото на Bybit",
}
FUNDING_ONLY = ["XAGUSDT", "SPYUSDT", "QQQUSDT", "IWMUSDT", "NVDAUSDT", "TSLAUSDT", "AAPLUSDT", "MSFTUSDT", "AMZNUSDT"]


# Binance spot archive: the longest free hourly history reachable from GitHub (PAXG = tokenized gold)
BINANCE = {  # symbol → (name, first month, Bybit symbol whose funding stands in for the cost of holding a perpetual)
    "BTCUSDT": ("Биткоин (с 2017)", "2017-08", "BTCUSDT"), "ETHUSDT": ("Эфир (с 2017)", "2017-08", "ETHUSDT"),
    "PAXGUSDT": ("Золото (PAXG, с 2019)", "2019-09", "XAUUSDT"), "BNBUSDT": ("BNB (с 2017)", "2017-11", "BNBUSDT"),
    "XRPUSDT": ("XRP (с 2018)", "2018-05", "XRPUSDT"), "LTCUSDT": ("Litecoin (с 2017)", "2017-12", "LTCUSDT"),
    "ADAUSDT": ("Cardano (с 2018)", "2018-04", "ADAUSDT"), "LINKUSDT": ("Chainlink (с 2019)", "2019-01", "LINKUSDT"),
    "DOGEUSDT": ("Dogecoin (с 2019)", "2019-07", "DOGEUSDT"), "SOLUSDT": ("Solana (с 2020)", "2020-08", "SOLUSDT"),
    "AVAXUSDT": ("Avalanche (с 2020)", "2020-09", "AVAXUSDT"),
}
ARCHIVE = "https://data.binance.vision/data/spot"


def _get(url: str):
    import requests
    for i in range(4):
        try:
            r = requests.get(url, timeout=60, headers={"User-Agent": "aitrader-research/1.0"})
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            if i == 3:
                print(f"  {url}: {e}")
                return None
            time.sleep(2 * (i + 1))
    return None


def _rows(blob: bytes) -> list[list[float]]:
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        raw = z.read(z.namelist()[0]).decode()
    out = []
    for ln in raw.strip().splitlines():
        if not ln or not ln[0].isdigit():
            continue
        p = ln.split(",")
        t = int(float(p[0]))
        out.append([t // 1000 if t > 10**14 else t, *map(float, p[1:6])])   # microseconds since 2025 → ms
    return out


def _binance_series(sym: str, first: str, old: dict | None) -> dict:
    from datetime import UTC, datetime, timedelta
    now = datetime.now(UTC)
    y, m = map(int, first.split("-"))
    start = datetime(y, m, 1, tzinfo=UTC)
    if old and old.get("t"):  # cached: from the month of the last candle on
        last = datetime.fromtimestamp(old["t"][-1] / 1000, UTC)
        start = datetime(last.year, last.month, 1, tzinfo=UTC)
    by = {}
    if old and old.get("t"):
        for i, t in enumerate(old["t"]):
            by[t] = (old["o"][i], old["h"][i], old["l"][i], old["c"][i], old["v"][i])
    mo = start
    while mo <= now:
        blob = _get(f"{ARCHIVE}/monthly/klines/{sym}/1h/{sym}-1h-{mo:%Y-%m}.zip")
        if blob is None and (mo.year, mo.month) >= ((now - timedelta(days=40)).year, (now - timedelta(days=40)).month):
            d = mo  # the newest months are only in daily files
            while d <= now and d.month == mo.month:
                b = _get(f"{ARCHIVE}/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
                for r in _rows(b) if b else []:
                    by[r[0]] = tuple(r[1:6])
                d += timedelta(days=1)
        for r in _rows(blob) if blob else []:
            by[r[0]] = tuple(r[1:6])
        mo = (mo + timedelta(days=32)).replace(day=1)
    last_closed = int(now.timestamp() * 1000) // HOUR_MS * HOUR_MS - HOUR_MS
    ts = sorted(t for t in by if t <= last_closed)
    return {"t": ts, "o": [by[t][0] for t in ts], "h": [by[t][1] for t in ts], "l": [by[t][2] for t in ts],
            "c": [by[t][3] for t in ts], "v": [by[t][4] for t in ts]}


def cmd_binance(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    assets = []
    for sym, (name, first, fund) in BINANCE.items():
        f = out / f"binance_{sym}.json"
        old = json.loads(f.read_text()) if f.exists() else None
        try:
            d = _binance_series(sym, first, old)
        except Exception as e:  # noqa: BLE001 – one symbol never stops the others
            print(f"{sym}: {str(e)[:200]}")
            continue
        if not d["t"]:
            print(f"{sym}: no candles")
            continue
        f.write_text(json.dumps(d, separators=(",", ":")))
        assets.append({"id": "B-" + sym.replace("USDT", ""), "name": name, "source": "Binance (спот, архив)", "file": f.name,
                       "funding": fund})
        print(f"{sym}: {len(d['t'])} hours {time.strftime('%Y-%m-%d', time.gmtime(d['t'][0] / 1000))} → "
              f"{time.strftime('%Y-%m-%d', time.gmtime(d['t'][-1] / 1000))}")
    (out / "assets_binance.json").write_text(json.dumps(assets, ensure_ascii=False, indent=1))
    return 0


def _klines(relay, symbol: str, since: int, now_ms: int) -> dict:
    from aitrader.research.universe import merge_rows
    last_closed = (now_ms // HOUR_MS) * HOUR_MS - HOUR_MS
    rows: list = []
    s = (since // HOUR_MS) * HOUR_MS
    while s <= last_closed:
        e = min(s + 999 * HOUR_MS, last_closed)
        res = relay.get("/v5/market/kline", {"category": "linear", "symbol": symbol, "interval": "60",
                                              "start": s, "end": e, "limit": 1000})
        rows += res.get("list") or []
        s = e + HOUR_MS
    return merge_rows(None, [r for r in rows if int(r[0]) <= last_closed], since)


def _funding_per_hour(relay, symbol: str, since: int, now_ms: int) -> float | None:
    """Average funding rate per hour over the last two years at most (Bybit: positive = longs pay)."""
    since = max(since, now_ms - 730 * 24 * HOUR_MS)
    rates, end = [], now_ms
    for _ in range(80):
        res = relay.get("/v5/market/funding/history", {"category": "linear", "symbol": symbol, "endTime": end, "limit": 200})
        lst = res.get("list") or []
        if not lst:
            break
        rates += [(int(x["fundingRateTimestamp"]), float(x["fundingRate"])) for x in lst]
        end = min(int(x["fundingRateTimestamp"]) for x in lst) - 1
        if end < since:
            break
    rates = [r for r in rates if r[0] >= since]
    if len(rates) < 3:
        return None
    hours = (max(t for t, _ in rates) - min(t for t, _ in rates)) / HOUR_MS
    return sum(r for _, r in rates) / hours if hours > 0 else None


def cmd_bybit(a) -> int:
    from aitrader.research.universe import Relay
    relay = Relay(a.server, a.run_id)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    now_ms = int(time.time() * 1000)
    assets, funding = [], {}

    def one(sym: str) -> None:
        try:
            info = (relay.get("/v5/market/instruments-info", {"category": "linear", "symbol": sym}).get("list") or [{}])[0]
            launch = int(info.get("launchTime") or 0)
            if not launch:
                print(f"{sym}: not listed")
                return
            f = _funding_per_hour(relay, sym, launch, now_ms)
            if f is not None:
                funding[sym] = f
            if sym in CRYPTO:
                d = _klines(relay, sym, launch, now_ms)
                name = f"bybit_{sym}.json"
                (out / name).write_text(json.dumps(d, separators=(",", ":")))
                assets.append({"id": sym.replace("USDT", ""), "name": CRYPTO[sym], "source": "Bybit", "file": name,
                               "funding": sym, "symbol": sym})
                print(f"{sym}: {len(d['t'])} hours since {time.strftime('%Y-%m-%d', time.gmtime(launch / 1000))}, "
                      f"funding {(f or 0) * 24 * 365 * 100:+.1f} % a year")
            else:
                print(f"{sym}: funding {(f or 0) * 24 * 365 * 100:+.1f} % a year")
        except Exception as e:  # noqa: BLE001 – one symbol never stops the others
            print(f"{sym}: {str(e)[:200]}")

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(one, list(CRYPTO) + FUNDING_ONLY))
    assets.sort(key=lambda x: list(CRYPTO).index(x["symbol"]))
    (out / "assets_bybit.json").write_text(json.dumps(assets, ensure_ascii=False, indent=1))
    (out / "funding.json").write_text(json.dumps(funding, indent=1))
    return 0


def cmd_assets(a) -> int:
    d = Path(a.dir)
    rows = []
    for name in ("assets_binance.json", "assets_bybit.json"):
        f = d / name
        if f.exists():
            rows += json.loads(f.read_text())
    (d / "assets.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print(f"{len(rows)} assets")
    return 0


def _summary(doc: dict) -> dict:
    """The control-room document: every result without its long lists, details apart."""
    rows, details = [], {}
    for r in doc.get("results") or []:
        rows.append({k: v for k, v in r.items() if k not in ("curve", "trades_list")})
        det = {"curve": r.get("curve") or []}
        if r.get("passed"):
            det["trades"] = r.get("trades_list") or []
        else:  # a thinner curve, no trades: keeps the import small
            c = det["curve"]
            det["curve"] = c[:: max(1, len(c) // 150)] + c[-1:]
        details[r["id"]] = det
    head = {k: v for k, v in doc.items() if k != "results"}
    return head | {"results": rows, "details": details}


def cmd_post(a) -> int:
    from aitrader.research.labclient import LabClient
    doc = _summary(json.loads(Path(a.result).read_text()))
    res = LabClient(a.server, a.run_id).import_batch({"classic": doc})
    print("server import:", res)
    return 0 if res is not None else 1


def _pct(x) -> str:
    return "—" if x is None else f"{x:+.1f} %".replace(".", ",")


def cmd_report(a) -> int:
    doc = json.loads(Path(a.result).read_text())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res = doc.get("results") or []
    ok = sorted([r for r in res if r["passed"]], key=lambda r: -(r.get("ret_dd") or 0))
    lines = [
        "# «Классика» — известные правила на длинной истории",
        "",
        f"Прогон {doc.get('made', '')[:16].replace('T', ' ')} UTC. Издержки Bybit: комиссия {doc['costs']['fee_pct']:.3f} % + "
        f"проскальзывание {doc['costs']['slip_pct']:.2f} % на каждую сторону сделки, плата за удержание позиции — средняя по Bybit. "
        f"Риск на сделку {doc['risk_pct']:.1f} % счёта (как в StrategyQuant), без плеча. Старт 10 000 USDT.",
        "",
        f"Проверено {doc['tested']} пар «правило × актив», прошло **{doc['passed']}**. Правило проходит, если оно в плюсе после "
        f"издержек, в плюсе в каждой из четырёх четвертей истории, в плюсе с соседними параметрами и не падало глубже {doc['max_dd']} %.",
        "",
        f"Для честности: на случайных графиках, где никакой закономерности нет, такие проверки случайно проходит примерно "
        f"{doc.get('luck_pass_pct', 4)} пары из 100. Из {doc['tested']} проверенных так могло пройти около "
        f"{round(doc['tested'] * doc.get('luck_pass_pct', 4) / 100)} — прошедшее правило это кандидат, а не гарантия.",
        "",
        "## Прошли",
        "",
        "| Актив | Правило | Годы | Сделок в год | % в год | Худшее падение | Итог на 10 000 | Последний год | Держать актив: % в год / падение |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in ok:
        lines.append(f"| {r['asset_name']} | {r['title']} | {r['years']} | {r['per_year']} | {_pct(r['cagr'])} | {r['max_dd']} % | "
                     f"{r['final']:,} | {_pct(r.get('last_year_pct'))} | {_pct(r['hold']['cagr'])} / {r['hold']['max_dd']} % |".replace(f"{r['final']:,}", f"{r['final']:,}".replace(",", " ")))
    if not ok:
        lines.append("| — | ничего не прошло | | | | | | | |")
    sq = doc.get("strategyquant_check")
    if sq:
        lines += ["", f"**Ваш тест из StrategyQuant на нашей истории золота (PAXG):** без комиссий, путь внутри часа как в StrategyQuant — "
                  f"{sq['trades']} сделок, PF {sq['pf']}, {_pct(sq['cagr'])} в год, худшее падение {sq['max_dd']} %; "
                  f"осторожный путь (минимум часа раньше входа) — PF {sq['cautious']['pf']}, {_pct(sq['cautious']['cagr'])} в год. "
                  "В StrategyQuant с 2003 года: 724 сделки, PF 1,65, падение 16,98 %."]
    lines += ["", "## Все результаты по активам", ""]
    for asset in sorted({r["asset"] for r in res}):
        rr = [r for r in res if r["asset"] == asset]
        lines += [f"### {rr[0]['asset_name']} ({rr[0]['source']}, {rr[0]['from']} → {rr[0]['to']})", "",
                  "| Правило | % в год | Падение | Сделок | Четверти истории, USDT | Итог | Почему не прошло |", "|---|---|---|---|---|---|---|"]
        for r in rr:
            lines.append(f"| {r['title']} | {_pct(r['cagr'])} | {r['max_dd']} % | {r['trades']} | {' / '.join(str(x) for x in r.get('quarters') or [])} | "
                         f"{'прошло' if r['passed'] else 'нет'} | {'; '.join(r['why'])} |")
        lines.append("")
    lines += ["Оговорка: история прошлого — не обещание будущего. Здесь нет перебора тысяч вариантов: каждое правило записано один раз "
              "со своими числами, поэтому прошедшее правило — это не лучший из тысяч случайных, а известная идея, которая на этой истории работала."]
    (out / "REPORT.md").write_text("\n".join(lines) + "\n")
    small = {k: v for k, v in doc.items() if k != "results"} | {
        "results": [{k: v for k, v in r.items() if k not in ("curve", "trades_list")} for r in res]}
    (out / "summary.json").write_text(json.dumps(small, ensure_ascii=False, indent=1))
    print(f"report: {len(ok)} passed of {len(res)}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="classic")
    sp = p.add_subparsers(dest="cmd", required=True)
    n = sp.add_parser("binance")
    n.add_argument("--out", required=True)
    b = sp.add_parser("bybit")
    b.add_argument("--out", required=True)
    b.add_argument("--server", required=True)
    b.add_argument("--run-id", default="local")
    s = sp.add_parser("assets")
    s.add_argument("--dir", required=True)
    r = sp.add_parser("report")
    r.add_argument("--result", required=True)
    r.add_argument("--out", required=True)
    o = sp.add_parser("post")
    o.add_argument("--result", required=True)
    o.add_argument("--server", required=True)
    o.add_argument("--run-id", default="local")
    a = p.parse_args()
    return {"binance": cmd_binance, "bybit": cmd_bybit, "assets": cmd_assets, "report": cmd_report, "post": cmd_post}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

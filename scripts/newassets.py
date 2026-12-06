"""New assets lab («новые активы»; owner, 06.12.2026: «продолжай вычисления и поиск новых стратегий на новых активах,
не может быть такого что только представленные альткоины годятся для стратегий чемпионов»).

The daily screen and every search so far took only crypto with ≥ 900 days on Bybit (225 coins). This lab takes what
they skipped: the younger coins (≥ 90 days) and Bybit's TradFi perpetuals (stocks, ETFs, metals, energy). Their 2h
candles and funding come through the bot's EU relay (as the daily screen's); 4h–12h are built from the 2h ones.

    python scripts/newassets.py list    --out work/na                     # instruments → list.json (12 shards)
    python scripts/newassets.py candles --out work/na --shard N           # 2h candles + funding → PAIR__recent.json
    python scripts/newassets.py configs --out work/na                     # the shadow's frozen rules on every new asset
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aitrader.research import universe as U  # noqa: E402

MIN_AGE = 90          # days since listing: at least ~3 months of candles
SHARDS = 12


def classify(items: list[dict], now_ms: int) -> list[dict]:
    """Young crypto (90 ≤ age < the screen's 900 days) and every TradFi perpetual."""
    out = []
    for it in items:
        if it.get("contractType") != "LinearPerpetual" or it.get("quoteCoin") != "USDT" \
                or it.get("settleCoin") != "USDT" or it.get("status") != "Trading" or it.get("isPreListing"):
            continue
        base, sym = str(it.get("baseCoin") or ""), str(it.get("symbol") or "")
        if not base or not sym or base.upper() in U.STABLE or any(x in base.upper() for x in ("BULL", "BEAR")):
            continue
        try:
            launch = int(it.get("launchTime") or 0)
        except ValueError:
            launch = 0
        age = (now_ms - launch) / U.DAY_MS if launch else 0.0
        kind = U.tradfi_kind(it)
        if age < MIN_AGE or (not kind and age >= U.MIN_DAYS):
            continue
        out.append({"pair": U.pair_of(base), "symbol": sym, "base": base, "launch": launch, "age_days": round(age, 1),
                    "kind": kind or "young", "name": str(it.get("fullName") or it.get("displayName") or base),
                    "shard": U.shard_of(sym, SHARDS)})
    return sorted(out, key=lambda r: r["symbol"])


def cmd_list(a) -> None:
    relay = U.Relay(a.server, a.run_id)
    rows = classify(U.list_instruments(relay), int(time.time() * 1000))
    doc = {"created": datetime.now(UTC).isoformat(timespec="seconds"), "assets": rows,
           "counts": {k: sum(1 for r in rows if r["kind"] == k) for k in sorted({r["kind"] for r in rows})}}
    (a.out / "list.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    print(f"new assets: {len(rows)} {doc['counts']}")


def cmd_candles(a) -> None:
    doc = json.loads((a.out / "list.json").read_text())
    coins = [c for c in doc["assets"] if c["shard"] == a.shard]
    relay = U.Relay(a.server, a.run_id)
    folder, data = a.out / "candles", a.out / "data"
    data.mkdir(parents=True, exist_ok=True)
    now_ms = int(time.time() * 1000)
    cover = []
    for c in coins:
        try:
            U.download(relay, c, "2h", folder, now_ms)          # incremental on a cached folder
            try:
                U.download_funding(relay, c, folder, now_ms)
            except Exception as e:  # noqa: BLE001 – without funding the engine leaves the cost out
                print(f"funding {c['symbol']}: {e}")
            d = json.loads((folder / U.series_file(c["pair"], "2h")).read_text())
            ff = folder / U.series_file(c["pair"], "funding")
            fund = json.loads(ff.read_text()) if ff.exists() else {"t": [], "r": []}
            k = max(0, len(d["t"]) - 360)
            turnover = sum(float(x) * float(v) for x, v in zip(d["c"][k:], d["v"][k:], strict=False)) / 30
            (data / U.series_file(c["pair"], "recent")).write_text(json.dumps(
                {k2: d[k2] for k2 in ("t", "o", "h", "l", "c", "v")} | {"fund": fund, "cutoff": d["t"][-1], "source": "bybit",
                                                                          "pair": c["pair"]}, separators=(",", ":")))
            cover.append({"pair": c["pair"], "ok": True, "kind": c["kind"], "bars": len(d["t"]), "first": d["t"][0],
                          "turnover": round(turnover), "source": "bybit"})
        except Exception as e:  # noqa: BLE001 – one asset never stops the shard
            cover.append({"pair": c["pair"], "ok": False, "kind": c["kind"], "why": str(e)[:200]})
    (data / f"coverage-{a.shard}.json").write_text(json.dumps(cover, ensure_ascii=False))
    print(f"shard {a.shard}: {len(coins)} assets, {sum(1 for x in cover if x['ok'])} with candles")


def cmd_configs(a) -> None:
    """The shadow's frozen rules (research/shadow/protocol.json) on every new asset: one family per rule."""
    assets = json.loads((a.out / "list.json").read_text())["assets"]
    rules = json.loads(Path("research/shadow/protocol.json").read_text())["variants"]
    names = {"macd": "MACD", "hma_trend": "Разворот Hull MA", "ema_cross": "Пересечение EMA", "supertrend": "SuperTrend"}
    rows = []
    for v in rules:
        for c in assets:
            rows.append({"id": f"{v['id']}@{c['base']}", "pair": c["pair"], "strategy": v["strategy"],
                         "name": names.get(v["strategy"], v["strategy"]), "timeframe": v["timeframe"], "params": v["params"],
                         "exits": v["exits"], "sources": ["cross"], "origin": v["id"], "origin_pair": "правила чемпионов",
                         "kind": c["kind"]})
    (a.out / "configs.json").write_text(json.dumps(rows, ensure_ascii=False))
    print(f"{len(rows)} configurations: {len(rules)} rules × {len(assets)} new assets")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "candles", "configs"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--server", default=os.environ.get("LAB_SERVER", ""))
    ap.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    {"list": cmd_list, "candles": cmd_candles, "configs": cmd_configs}[a.cmd](a)


if __name__ == "__main__":
    main()

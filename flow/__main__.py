"""«Поток и стакан» CLI (workflow `flow-lab.yml`; docs/FLOW.md).

  python -m flow protocol [--write]                 register / check research/flow/protocol.json
  python -m flow universe --out DIR                 top 80 crypto + 20 TradFi by 30-day turnover → universe.json, units-K.txt
  python -m flow funding --out DIR [--symbols A,B]  funding + hourly open interest of every asset (relay) → DIR/funding/*.json
  python -m flow units --symbols A,B --out DIR [--m1]   archive work units of these symbols only (champions / edge map) → units-SYM.txt
  python -m flow top --n 20 --out DIR              the edge map's assets: the most traded crypto (relay) → GITHUB_OUTPUT symbols
  python -m flow fetch-summary --log F --out F      the shard's archive jobs → a summary
  python -m flow merge --work DIR --out research/flow [--import]   statistics, report, forward, control room
  python -m flow import-champions --summary FILE    the champions' check (champions.json) → control room
  python -m flow status --stage S [--shard K] [--summary F] [--message M]     progress for the control room
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger("flow")
ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "research/flow"


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(prog="flow")
    ap.add_argument("cmd", choices=["protocol", "universe", "funding", "units", "fetch-summary", "merge", "status", "import-champions", "top"])
    ap.add_argument("--m1", action="store_true")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--symbols", default="")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--work", type=Path)
    ap.add_argument("--log", type=Path)
    ap.add_argument("--summary", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--shard", type=int)
    ap.add_argument("--stage", default="")
    ap.add_argument("--message", default="")
    ap.add_argument("--import", dest="do_import", action="store_true")
    ap.add_argument("--server", default=os.environ.get("LAB_SERVER", ""))
    ap.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    a = ap.parse_args(argv)
    now_ms = int(time.time() * 1000)

    if a.cmd == "protocol":
        from flow import protocol as PR
        reg = PR.check(write=a.write)
        log.info("protocol %s (%d configurations, %d variants)", reg["spec_hash"][:12], reg["n_configs"], len(reg["variants"]))
        return 0
    if a.cmd == "status":
        return status(a)
    if a.cmd == "fetch-summary":
        rows = []
        for line in a.log.read_text().splitlines() if a.log.exists() else []:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        s = {"units": len(rows), "assets": len({r.get("symbol") for r in rows})}
        for k in ("done", "cached", "missing", "failed", "trades", "mb"):
            s[k] = sum(int(r.get(k) or 0) for r in rows)
        for kind in ("trades", "book"):
            s[kind + "_days"] = sum(int(r.get("done") or 0) + int(r.get("cached") or 0) for r in rows if r.get("kind") == kind)
        a.out.write_text(json.dumps(s))
        log.info("shard %s: %s", a.shard, s)
        return 0
    if a.cmd == "units":
        from flow import universe as U
        a.out.mkdir(parents=True, exist_ok=True)
        for sym in [x for x in a.symbols.split(",") if x]:
            doc = {"assets": [{"symbol": sym, "launch": 0, "shard": 0}]}
            lines = U.units(doc, now_ms)[0]
            if a.m1:   # one-minute bars: 2 years of trades, the book from 01.12.2025
                lines = [x + " --m1 1" for x in lines]
            (a.out / f"units-{sym}.txt").write_text("\n".join(lines) + "\n")
        return 0
    if a.cmd == "import-champions":
        doc = json.loads(a.summary.read_text())
        try:
            from aitrader.research.labclient import LabClient
            res = LabClient(a.server, a.run_id).import_batch({"flow_champions": doc}) if a.server else None
            log.info("champions → control room: %s", res)
        except Exception as e:  # noqa: BLE001 – the report is in the repo either way
            log.warning("champions import: %s", e)
        return 0
    if a.cmd == "merge":
        from flow import report as RP
        return RP.merge(a.work, a.out or RES, now_ms, do_import=a.do_import, server=a.server, run_id=a.run_id)

    from aitrader.research.universe import Relay
    relay = Relay(a.server, a.run_id)
    if a.cmd == "top":
        from flow import universe as U
        from intraday import data as ID
        doc = U.build(relay, ID._instruments(relay), now_ms)
        syms = [r["symbol"] for r in doc["assets"] if r["kind"] == "crypto"][: a.n]
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "top.json").write_text(json.dumps(syms))
        (a.out / "universe.json").write_text(json.dumps(doc))
        a.stage = "universe"
        status(a)          # the same top-100 refreshes the demo's focus list
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a") as fh:
                fh.write(f"symbols={json.dumps(syms)}\ncsv={','.join(syms)}\n")
        log.info("edge map assets: %s", ", ".join(syms))
        return 0
    if a.cmd == "universe":
        from flow import universe as U
        from intraday import data as ID
        doc = U.build(relay, ID._instruments(relay), now_ms)
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "universe.json").write_text(json.dumps(doc, indent=0))
        for s, lines in U.units(doc, now_ms).items():
            (a.out / f"units-{s}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
        log.info("flow universe: %d crypto + %d TradFi; top %s", doc["n_crypto"], doc["n_tradfi"],
                 ", ".join(r["symbol"] for r in doc["assets"][:8]))
        return 0
    if a.cmd == "funding":
        from aitrader.research.universe import download_funding
        if a.symbols:
            doc = {"assets": [{"symbol": x, "pair": x[:-4] + "/USDT:USDT", "launch": 0} for x in a.symbols.split(",") if x]}
        else:
            doc = json.loads((a.out / "universe.json").read_text())
        folder, failed = a.out / "funding", []
        for r in doc["assets"]:
            coin = {"pair": r["pair"], "symbol": r["symbol"], "launch": r.get("launch") or 0}
            try:
                download_funding(relay, coin, folder, now_ms)
                download_oi_1h(relay, coin, folder, now_ms)
            except RuntimeError as e:
                failed.append(r["symbol"])
                log.warning("funding / OI %s: %s", r["symbol"], e)
        log.info("funding + OI: %d assets, %d failed", len(doc["assets"]), len(failed))
        return 0 if len(failed) <= 10 else 1
    return 1


OI_DAYS = 400


def download_oi_1h(relay, coin: dict, folder: Path, now_ms: int, days: int = OI_DAYS) -> int:
    """Hourly open interest (`PAIR__oi1h.json`, t / oi in contracts), newest page first back to the cached end."""
    from aitrader.research.universe import series_file
    f = folder / series_file(coin["pair"], "oi1h")
    old = json.loads(f.read_text()) if f.exists() else None
    since = now_ms - days * 86_400_000
    stop = max(since, coin.get("launch") or 0, int(old["t"][-1]) + 1 if old and old.get("t") else 0)
    by = dict(zip((old or {}).get("t") or [], (old or {}).get("oi") or [], strict=False))
    cursor = ""
    for _ in range(60):
        params = {"category": "linear", "symbol": coin["symbol"], "intervalTime": "1h", "startTime": stop, "endTime": now_ms, "limit": 200}
        if cursor:
            params["cursor"] = cursor
        res = relay.get("/v5/market/open-interest", params)
        page = res.get("list") or []
        for x in page:
            try:
                by[int(x["timestamp"])] = float(x["openInterest"])
            except (KeyError, TypeError, ValueError):
                continue
        cursor = res.get("nextPageCursor") or ""
        if not page or not cursor:
            break
    ts = sorted(int(t) for t in by if int(t) >= since)
    folder.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"t": ts, "oi": [by[t] for t in ts]}, separators=(",", ":")))
    return len(ts)


def status(a) -> int:
    upd: dict = {"run_id": a.run_id, "stage": a.stage, "message": a.message or None}
    if a.shard is not None:
        upd["shard"] = a.shard
        try:
            upd["fetch"] = json.loads(a.summary.read_text()) if a.summary and a.summary.exists() else {}
        except (OSError, ValueError):
            upd["fetch"] = {}
    if a.stage == "universe" and a.out and (a.out / "universe.json").exists():
        doc = json.loads((a.out / "universe.json").read_text())
        upd["universe"] = {"crypto": doc["n_crypto"], "tradfi": doc["n_tradfi"],
                           "assets": [[r["symbol"], r["kind"], r["turnover30"]] for r in doc["assets"]]}
    try:
        from aitrader.research.labclient import LabClient
        res = LabClient(a.server, a.run_id).import_batch({"flow_status": upd}) if a.server else None
        log.info("status %s: %s", a.stage, res)
    except Exception as e:  # noqa: BLE001 – progress is best effort
        log.warning("status %s: %s", a.stage, e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

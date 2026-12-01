"""Engine ↔ bot exit parity, the bot side (runs inside the aitrader image).

For each configuration of the PARITY ALARM (research/imports, 01.12.2026) on its primary coin:
OKX candles, then the research backtest of the bot (AIPortfolio, the configuration's fixed
parameters) twice – the tick trail Freqtrade had (AITRADER_LAB_TRAIL_TICK=1) and the trail on
closed candles – and the candles as JSON for the engine side (scripts/diag/parity_engine.js).

    python scripts/diag/parity_bot.py /data/diag
"""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

from aitrader.manifest import Manifest, Sleeve
from aitrader.registry import Registry
from aitrader.research.ftrunner import FreqtradeRunner, Job, research_config
from aitrader.research.results import load_backtest, strategy_stats
from aitrader.research.screen import series_name, warmup_days
from aitrader.settings import get_settings
from aitrader.util import utcnow, write_json_atomic

# id, family, engine rule, engine params, exits, bot fixed params (from the batch import), coin, tf
CONFIGS = json.loads(Path(__file__).with_name("configs.json").read_text())
START, END = "20240316", "20261201"


def main(out: Path) -> None:
    s = get_settings()
    s.ensure_dirs()
    ft = FreqtradeRunner(s)
    out.mkdir(parents=True, exist_ok=True)
    Registry(out / "reg.sqlite")
    summary = []
    for c in CONFIGS:
        pair, tf = c["coin"], c["tf"]
        job = Job(s.jobs_dir / f"diag-{c['id']}")
        job.root.mkdir(parents=True, exist_ok=True)
        cfg = ft.write_config(job, "config.json", research_config(s, [pair], timeframe=tf, sides=["long", "short"]))
        start = pd.Timestamp(START) - timedelta(days=warmup_days(tf))
        try:
            ft.download(job, cfg, sorted({pair, "BTC/USDT:USDT"}), f"{start:%Y%m%d}-", timeframe=tf)
        except Exception as e:  # noqa: BLE001
            print("download failed", c["id"], e, flush=True)
            continue
        f = s.market_data_dir / "futures" / f"{series_name(pair, tf).replace('__', '-')}-futures.feather"
        df = pd.read_feather(f)
        write_json_atomic(out / f"{c['id']}.candles.json", {
            "t": ((df["date"] - pd.Timestamp(0, tz="UTC")) // pd.Timedelta("1ms")).astype("int64").tolist(),
            "o": df["open"].tolist(), "h": df["high"].tolist(), "l": df["low"].tolist(), "c": df["close"].tolist(),
            "v": df["volume"].tolist()})
        man = Manifest(sleeves=[Sleeve(id=f"bt-{c['id']}", family=c["family"], params=c["bot"], pairs=[pair],
                                       stage="production", risk=0.01, leverage=1, sides=["long", "short"])])
        mpath = job.path("manifest.json")
        write_json_atomic(mpath, man.to_dict())
        overlay = ft.write_config(job, "overlay.json", {"aitrader": {"manifest_path": str(mpath)}})
        res = {"id": c["id"], "coin": pair, "tf": tf}
        for mode in ("tick", "close"):
            os.environ["AITRADER_LAB_TRAIL_TICK"] = "1" if mode == "tick" else "0"
            try:
                d = ft.backtest(job, [cfg, overlay], "AIPortfolio", f"{START}-{END}", s.research.base_fee, f"bt_{mode}")
                trades = strategy_stats(load_backtest(d), "AIPortfolio").get("trades", [])
            except Exception as e:  # noqa: BLE001
                print("backtest failed", c["id"], mode, str(e)[-600:], flush=True)
                trades = []
            res[mode] = [{"open": t.get("open_date"), "close": t.get("close_date"), "ep": t.get("open_rate"),
                          "xp": t.get("close_rate"), "short": bool(t.get("is_short")), "why": t.get("exit_reason"),
                          "profit": t.get("profit_ratio")} for t in trades]
            print(c["id"], mode, len(trades), "trades", flush=True)
        summary.append(res)
    write_json_atomic(out / "bot.json", {"fee": s.research.base_fee, "made": utcnow().isoformat(), "runs": summary})


if __name__ == "__main__":
    main(Path(sys.argv[1]))

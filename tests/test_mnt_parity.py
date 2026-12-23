"""MNT MACD 2h + ADX (uni-eb93b51347): the live bot's signals equal the research engine's, bar for bar.

Owner, 07.12.2026 (global patch «TRADING RELIABILITY & PORTFOLIO VALIDATION»): «Замени текущую MNT на архивную
конфигурацию uni-eb93b51347 (MACD 14/34/9, 2h + фильтр нулевой линии + ADX(14) > 20 на входе, SL 2 ATR, TP 2R,
трейлинг 3 ATR, выход по обратному пересечению MACD). Воспроизведи её точную логику, включая все дополнительные условия.»
The bot computes it with `aitrader.families.external` (Python), every backtest with `screener/external-models.js`
(JS). Both must give the same entries and exits on the same candles, and no candle may change a past signal.
"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from aitrader.families import get_family
from aitrader.families.external import MODELS
from aitrader.research.screen import to_params

ROOT = Path(__file__).resolve().parents[1]
SID = "uni-eb93b51347"


# Expected recipe from the owner's instruction and the immutable universe exam fixture.
ROW = {"id": SID, "pair": "MNT/USDT:USDT", "strategy": "external_frozen", "family": "external_frozen", "timeframe": "2h",
       "params": {"model": "macd_adx", "fast": 14, "slow": 34, "signal": 9, "zero": 1, "adx": 20},
       "exits": {"sl": 2, "tp": 2, "tr": 3, "hold": 500}, "beats_luck": True}


def _row() -> dict:
    return dict(ROW)


def test_the_row_is_the_archived_one():
    fixture = ROOT / "tests/fixtures/mnt-universe-47746986167.json"
    archived = json.loads(fixture.read_text())["result"]
    assert {k: archived[k] for k in ROW} == ROW

    # Verify the admitted recipe whenever this ID is the active MNT approval.
    approvals = json.loads((ROOT / "config/demo-approvals.json").read_text())
    pair = ROW["pair"]
    if approvals["approved"].get(pair) == SID:
        (approved,) = (r for r in approvals["coins"][pair] if r["id"] == SID)
        assert {k: approved[k] for k in ROW} == ROW


def _candles(n: int = 3000, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    # trending and ranging regimes, so that ADX crosses 20 both ways many times
    drift = np.repeat(rng.normal(0, 0.004, n // 150 + 1), 150)[:n]
    r = drift + rng.normal(0, 0.012, n)
    c = 1.0 * np.exp(np.cumsum(r))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.004, n)))
    lo = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.004, n)))
    v = 1e6 * (1 + np.abs(rng.normal(0, 0.5, n)))
    return pd.DataFrame({"open": o, "high": h, "low": lo, "close": c, "volume": v})


def test_archived_mnt_row_is_the_owner_configuration():
    row = _row()
    assert row["pair"] == "MNT/USDT:USDT" and row["timeframe"] == "2h" and row["beats_luck"] is True
    assert row["params"] == {"model": "macd_adx", "fast": 14, "slow": 34, "signal": 9, "zero": 1, "adx": 20}
    assert row["exits"] == {"sl": 2, "tp": 2, "tr": 3, "hold": 500}
    p = to_params(row)
    assert MODELS[int(p["ext_model"])] == "macd_adx"
    assert (p["ext_fast"], p["ext_slow"], p["ext_signal"], p["ext_zero"], p["ext_adx"]) == (14, 34, 9, 1, 20)
    # exits: the engine's own – 2 ATR stop, target 2R, 3 ATR trail from the entry, 500 candles at most
    assert (p["exit_mode"], p["sl_atr"], p["lab_tp"], p["lab_trail"], p["max_hold"]) == (1, 2, 2, 3, 500)
    assert all(p[k] == 0 for k in ("conv_w", "htf_trend", "vol_regime", "session", "no_weekend", "event_guard"))


def test_entries_need_cross_zero_side_and_adx_exits_on_opposite_cross():
    df = _candles()
    out = get_family("external_frozen").populate(df, to_params(_row()))
    from aitrader.families import external as X
    c = df["close"]
    m = X._ema(c, 14) - X._ema(c, 34)
    s = X._ema(m, 9)
    up = (m > s) & (m.shift(1) <= s.shift(1))
    dn = (m < s) & (m.shift(1) >= s.shift(1))
    adx = X._adx(df)
    assert out["long_sig"].any() and out["short_sig"].any()
    assert (out["long_sig"] == (up & (m > 0) & (adx > 20))).all()
    assert (out["short_sig"] == (dn & (m < 0) & (adx > 20))).all()
    # the ADX filter really removes crosses (otherwise it would be the plain MACD of the old row)
    assert (up & (m > 0)).sum() > out["long_sig"].sum()
    assert (out["exit_long_sig"] == dn).all() and (out["exit_short_sig"] == up).all()


def test_no_future_candle_changes_a_past_signal():
    df = _candles()
    fam, p = get_family("external_frozen"), to_params(_row())
    full = fam.populate(df, p)
    cols = ["long_sig", "short_sig", "exit_long_sig", "exit_short_sig"]
    for k in (400, 1111, 2500):
        pd.testing.assert_frame_equal(full.iloc[:k][cols], fam.populate(df.iloc[:k], p)[cols])


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_live_python_equals_research_engine_bar_for_bar(tmp_path):
    df = _candles()
    py = get_family("external_frozen").populate(df, to_params(_row()))
    data = tmp_path / "d.json"
    data.write_text(json.dumps({"o": df.open.tolist(), "h": df.high.tolist(), "l": df.low.tolist(),
                                "c": df.close.tolist(), "v": df.volume.tolist()}))
    js = ("const E=require(process.argv[1]+'/screener/engine.js');const X=require(process.argv[1]+'/screener/external-models.js');"
          "const d=JSON.parse(require('fs').readFileSync(process.argv[2]));"
          "const r=X.native.signals(d,{model:'macd_adx',fast:14,slow:34,signal:9,zero:1,adx:20},E.ta);"
          "console.log(JSON.stringify({le:Array.from(r.longEntry),se:Array.from(r.shortEntry),"
          "lx:Array.from(r.longExit),sx:Array.from(r.shortExit)}))")
    got = json.loads(subprocess.run(["node", "-e", js, str(ROOT), str(data)], capture_output=True, text=True,
                                    check=True).stdout)
    for col, key in (("long_sig", "le"), ("short_sig", "se"), ("exit_long_sig", "lx"), ("exit_short_sig", "sx")):
        assert py[col].astype(int).tolist() == got[key], col
    assert sum(got["le"]) >= 5 and sum(got["se"]) >= 5

"""The research engine must count an opening gap through liquidation before a signal exit."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_signal_exit_cannot_disguise_opening_gap_liquidation():
    if not shutil.which("node") or not (ROOT / "screener" / "engine.js").is_file():
        pytest.skip("research JavaScript engine unavailable")
    script = """
const E = require('./screener/engine.js');
function replay(side, gap, marginMode, liquidation = true) {
    const prices = [100, 100, gap];
    const bars = {t: [0, 3600000, 7200000], o: prices, h: prices, l: prices, c: prices};
    const signals = {
        longEntry: [side === 1, 0, 0], shortEntry: [side === -1, 0, 0],
        longExit: [0, side === 1, 0], shortExit: [0, side === -1, 0],
    };
    const out = E.backtest(bars, signals, {
        capital: 1000, leverage: 2, sizeValue: marginMode === 'cross' ? 100 : 25,
        marginMode, takerFee: 0, slippage: 0, liquidation,
    }, {equity: true});
    return [out.final, out.liq, out.trades[0].reason, out.ruined];
}
console.log(JSON.stringify([
    replay(1, 40, 'isolated'), replay(-1, 160, 'isolated'), replay(1, 40, 'cross'),
    replay(1, 95, 'isolated'), replay(1, 40, 'isolated', false),
]));
"""
    raw = subprocess.check_output(["node", "-e", script], cwd=ROOT, text=True, timeout=15)
    assert json.loads(raw) == [
        [750, 1, "liq", False], [750, 1, "liq", False], [0, 1, "liq", True],
        [975, 0, "signal", False], [700, 0, "signal", False],
    ]

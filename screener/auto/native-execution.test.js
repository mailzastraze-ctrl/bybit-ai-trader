'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const D = require('./data');
const E = require('../engine');
const { backtest } = require('./native-execution');

test('native funding is charged at each actual hour only to the position held through settlement', () => {
  const hour = 3_600_000;
  const stamp = Date.UTC(2025, 0, 1);
  const t = Array.from({ length: 12 }, (_, i) => stamp + i * hour);
  const rateTimes = [t[4], t[5], t[8], t[9]];
  const base = { t, o: t.map(() => 100), h: t.map(() => 100), l: t.map(() => 100),
    c: t.map(() => 100), v: t.map(() => 1) };
  const input = { d: base, fund: { t: rateTimes, r: [0.01, 0.01, 0.01, 0.01] },
    settlementBasis: { t: rateTimes, v: [1, 1.05, 0.95, 1] } };
  const d = D.series(input, '4h');
  const settings = { ...E.DEFAULTS, capital: 1000, category: 'linear', leverage: 1, sizing: 'pct', sizeValue: 100,
    takerFee: 0, makerFee: 0, slippage: 0, funding: true, maxBars: 0, liquidation: false,
    slType: 'none', tpType: 'none', trailType: 'none', execOn: 'open' };
  const signals = (direction) => E.normalizeSignals({ [direction + 'Entry']: Uint8Array.of(1, 0, 0),
    [direction + 'Exit']: Uint8Array.of(0, 1, 0) }, 3);
  const long = backtest(d, signals('long'), settings, [0, 2], true);
  const short = backtest(d, signals('short'), settings, [0, 2], true);
  assert.deepEqual([long.trades[0].et, long.trades[0].xt], [t[4], t[8]]);
  assert.deepEqual([long.trades[0].fund, short.trades[0].fund], [-20, 20]);
  assert.deepEqual([long.m.final, short.m.final], [980, 1020]);
  assert.deepEqual([...long.eq], [1000, 989.5, 980]);
});

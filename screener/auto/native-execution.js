/* Research opt-in. Preserve the signal clock and use the native hourly clock for settlements and fills. */
'use strict';
const E = require('../engine.js');
const HOUR = 3_600_000;
const prepared = new WeakMap();

function prepare(d, atrLen) {
  let exec = prepared.get(d);
  if (exec) return exec;
  const { base, basis } = d._settlementExecution;
  const scale = d._step / HOUR;
  const first = new Int32Array(d.t.length);
  const atr = new Float64Array(base.t.length).fill(NaN);
  const originalAtr = E.ta.atr(d.h, d.l, d.c, atrLen);
  let j = 0;
  for (let i = 0; i < first.length; i++) {
    while (base.t[j] < d.t[i]) j++;
    if (base.t[j] !== d.t[i] || base.t[j + scale - 1] !== d.t[i] + d._step - HOUR)
      throw new Error('Missing execution hour');
    first[i] = j;
    if (i) atr.fill(originalAtr[i - 1], j, j + scale - 1);
    atr[j + scale - 1] = originalAtr[i];
  }
  const funds = E.prepare(base, basis.t, basis.v.map((v, i) => v * d._fundEvents.r[i]), '60').fundBar;
  exec = { base: { ...base, _atr: { [atrLen]: atr } }, first, scale, funds, projections: new WeakMap() };
  prepared.set(d, exec);
  return exec;
}

function backtest(d, signals, settings, window, equity) {
  const { base, first, scale, funds, projections } = prepare(d, settings.atrLen);
  let mapped = projections.get(signals);
  if (!mapped) {
    mapped = {};
    for (const name of ['longEntry', 'longExit', 'shortEntry', 'shortExit']) {
      const flags = new Uint8Array(base.t.length);
      for (let i = 0; i < first.length; i++) flags[first[i] + scale - 1] = signals[name][i];
      mapped[name] = flags;
    }
    projections.set(signals, mapped);
  }
  const from = first[window[0]], to = first[window[1]] + scale - 1;
  const maxBars = settings.maxBars ? (settings.maxBars + 1) * scale - 1 : 0;
  if (to - from !== (window[1] - window[0] + 1) * scale - 1) throw new Error('Gap in native execution window');
  const b = E.backtest(base, mapped, { ...settings, maxBars }, { from, to, fundBar: funds, equity });
  const m = E.computeMetrics(b, base, settings, '60');
  const eq = equity ? Float64Array.from({ length: window[1] - window[0] + 1 }, (_, i) => b.eq[(i + 1) * scale - 1]) : null;
  const trades = b.trades.map(t => ({ ...t, ei: window[0] + Math.floor((t.ei - from) / scale),
    xi: window[0] + Math.floor((t.xi - from) / scale), bars: t.bars / scale }));
  return { m, trades, eq, from: window[0] };
}

module.exports = { backtest };

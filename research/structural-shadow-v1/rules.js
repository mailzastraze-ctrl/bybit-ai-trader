'use strict';

const protocol = require('./protocol.json');

const H = 3600000;

function btcCloseAt(btc, closedAt) {
  const index = (closedAt - btc.t[0]) / H - 1;
  if (!Number.isInteger(index) || index < 0 || index >= btc.t.length) return NaN;
  return btc.c[index];
}

function btcReturn(btc, closedAt, hours) {
  return btcCloseAt(btc, closedAt) / btcCloseAt(btc, closedAt - hours * H) - 1;
}

function boundary(values, end, bars, pick, initial) {
  let value = initial;
  for (let j = end - bars; j < end; j++) value = pick(value, values[j]);
  return value;
}

function entries(data, interval, btc, id, lookback) {
  const side = protocol.recipes.find(recipe => recipe.id === id)?.side;
  if (!side || !protocol.diagnostic_lookbacks.includes(lookback)) throw Error('Unregistered rule or lookback');

  const signals = new Uint8Array(data.t.length);
  const closeTime = i => data.t[i] + interval;
  const high = i => boundary(data.h, i, lookback, Math.max, -Infinity);
  const low = i => boundary(data.l, i, lookback, Math.min, Infinity);
  const midpoint = i => (data.h[i] + data.l[i]) / 2;
  const dayReturn = i => btcReturn(btc, closeTime(i), 24);

  if (id === 'eth-breakout-retest') {
    let pending = null;
    for (let i = lookback; i < signals.length; i++) {
      if (pending && i > pending.until) pending = null;
      if (pending) {
        if (data.c[i] <= pending.level) {
          pending = null;
        } else if (data.l[i] <= pending.level) {
          signals[i] = 1;
          pending = null;
        }
      } else {
        const level = high(i);
        if (data.c[i] > level) pending = {level, until:i + protocol.retest_bars};
      }
    }
  } else if (id === 'sol-sweep-reclaim') {
    for (let i = lookback; i < signals.length; i++) {
      const level = low(i);
      signals[i] = Number(data.l[i] < level && data.c[i] >= level && data.c[i] >= midpoint(i) && dayReturn(i) >= 0);
    }
  } else if (id === 'aave-relative-resumption') {
    const ratios = data.c.map((close, i) => close / btcCloseAt(btc, closeTime(i)));
    for (let i = lookback; i < signals.length; i++) {
      const dip = data.c[i-1] < data.c[i-2] || data.c[i-2] < data.c[i-3] || data.c[i-3] < data.c[i-4];
      const aboveThree = data.c[i] > boundary(data.h, i, 3, Math.max, -Infinity);
      signals[i] = Number(dip && aboveThree && dayReturn(i) >= 0 &&
        ratios[i] > boundary(ratios, i, lookback, Math.max, -Infinity));
    }
  } else if (id === 'avax-failed-rally') {
    for (let i = lookback; i < signals.length; i++) {
      const level = high(i);
      signals[i] = Number(data.h[i] > level && data.c[i] <= level && data.c[i] <= midpoint(i) &&
        dayReturn(i) <= protocol.btc_short_24h && btcReturn(btc, closeTime(i), 168) <= protocol.btc_short_7d);
    }
  }

  return {[side + 'Entry']:signals};
}

module.exports = {entries, btcCloseAt};

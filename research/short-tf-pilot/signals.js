'use strict';
const E = require('../../screener/engine');
const { ta } = E;

function aligned(d, reference) {
  const ix = (d.t[0] - reference.t[0]) / (d.t[1] - d.t[0]);
  if (!Number.isInteger(ix) || ix < 0) throw Error('Reference does not cover the asset start');
  return Object.fromEntries(['t', 'o', 'h', 'l', 'c', 'v'].map(key => {
    const column = reference[key].slice(ix, ix + d.t.length);
    if (key === 't' && (column.length !== d.t.length || column.some((t, i) => t !== d.t[i]))) {
      throw Error('Asset and BTC candles are not time-aligned');
    }
    return [key, column];
  }));
}

function featureCache(d, btc) {
  const atr = ta.atr(d.h, d.l, d.c, 14);
  const volume = ta.sma(d.v, 20);
  const highest = new Map();
  const stats = new Map();
  const btcClose = () => (btc ? aligned(d, btc).c : null);
  let close = null;
  return (family, n) => {
    if (family === 'btc_relative_strength') {
      if (!close) close = btcClose();
      if (!close) throw Error('BTC candles are required for relative strength');
      if (!stats.has(n)) {
        const relative = new Float64Array(d.c.length).fill(NaN);
        const absolute = new Float64Array(d.c.length).fill(NaN);
        for (let i = n; i < d.c.length; i++) {
          absolute[i] = Math.log(d.c[i] / d.c[i - n]);
          const scale = atr[i - 1] / d.c[i - 1] * Math.sqrt(n);
          if (scale > 0) relative[i] = (absolute[i] - Math.log(close[i] / close[i - n])) / scale;
        }
        stats.set(n, { relative, absolute });
      }
      return stats.get(n);
    }
    if (!highest.has(n)) {
      highest.set(n, { upper: ta.highest(d.h, n), lower: ta.lowest(d.l, n) });
    }
    const r = highest.get(n);
    if (family === 'compression_breakout' && !r.compression) {
      const fast = ta.atr(d.h, d.l, d.c, n / 2);
      const slow = ta.atr(d.h, d.l, d.c, n * 2);
      r.compression = fast.map((value, i) => slow[i] > 0 ? value / slow[i] : NaN);
    }
    return { ...r, atr, volume };
  };
}

function signals(d, recipe, features) {
  const { family, lookback, threshold, filtered } = recipe;
  const n = d.c.length;
  const sg = { longEntry: new Uint8Array(n), shortEntry: new Uint8Array(n),
    longExit: new Uint8Array(n), shortExit: new Uint8Array(n) };
  const f = features(family, lookback);
  for (let i = 1; i < n; i++) {
    let up, down;
    if (family === 'btc_relative_strength') {
      up = f.relative[i] >= threshold && f.relative[i - 1] < threshold;
      down = f.relative[i] <= -threshold && f.relative[i - 1] > -threshold;
      if (filtered) {
        up = up && f.absolute[i] > 0;
        down = down && f.absolute[i] < 0;
      }
    } else {
      const hi = f.upper[i - 1], lo = f.lower[i - 1], a = f.atr[i - 1], c = d.c[i];
      if (family === 'failed_breakout') {
        const inside = c < hi && c > lo;
        up = inside && d.l[i] < lo - threshold * a;
        down = inside && d.h[i] > hi + threshold * a;
      } else if (family === 'compression_breakout') {
        const compressed = f.compression[i - 1] <= threshold;
        up = compressed && c > hi + 0.1 * a;
        down = compressed && c < lo - 0.1 * a;
      } else {
        throw Error('Unknown pilot family ' + family);
      }
      if (filtered && !(f.volume[i - 1] > 0 && d.v[i] >= 1.25 * f.volume[i - 1])) continue;
    }
    if (up && !down) sg.longEntry[i] = 1;
    if (down && !up) sg.shortEntry[i] = 1;
  }
  return sg;
}

function originals(d, recipe) {
  const c = d.c, n = c.length;
  const sg = { longEntry: new Uint8Array(n), shortEntry: new Uint8Array(n),
    longExit: new Uint8Array(n), shortExit: new Uint8Array(n) };
  const up = (value, i, level = 0) => value[i] > level && value[i - 1] <= level;
  const down = (value, i, level = 0) => value[i] < level && value[i - 1] >= level;
  if (recipe.macd || recipe.ema) {
    const f = recipe.macd ? ta.macd(c, ...recipe.macd) : null;
    const trend = recipe.ema ? ta.ema(c, recipe.ema[2]) : null;
    const fast = recipe.ema ? ta.ema(c, recipe.ema[0]) : null;
    const slow = recipe.ema ? ta.ema(c, recipe.ema[1]) : null;
    const x = f ? f.hist : fast.map((a, i) => a - slow[i]);
    const adx = recipe.adx ? ta.adx(d.h, d.l, c, 14).adx : null;
    for (let i = 1; i < n; i++) {
      const allowed = !adx || adx[i] > recipe.adx;
      sg.longEntry[i] = up(x, i) && allowed && (f ? f.macd[i] > 0 : c[i] > trend[i]);
      sg.shortEntry[i] = down(x, i) && allowed && (f ? f.macd[i] < 0 : c[i] < trend[i]);
      sg.longExit[i] = down(x, i);
      sg.shortExit[i] = up(x, i);
    }
  } else if (recipe.rsi) {
    const r = ta.rsi(c, recipe.rsi), trend = ta.sma(c, recipe.sma);
    for (let i = 1; i < n; i++) {
      sg.longEntry[i] = up(r, i, recipe.entry[0]) && c[i] > trend[i];
      sg.shortEntry[i] = down(r, i, recipe.entry[1]) && c[i] < trend[i];
      sg.longExit[i] = r[i] >= recipe.exit[0];
      sg.shortExit[i] = r[i] <= recipe.exit[1];
    }
  } else {
    const mean = ta.sma(c, recipe.zscore), sd = ta.stdev(c, recipe.zscore);
    const z = Float64Array.from(c, (x, i) => sd[i] > 0 ? (x - mean[i]) / sd[i] : NaN);
    for (let i = 1; i < n; i++) {
      sg.longEntry[i] = down(z, i, -recipe.entry);
      sg.shortEntry[i] = up(z, i, recipe.entry);
      sg.longExit[i] = z[i] >= -recipe.exit;
      sg.shortExit[i] = z[i] <= recipe.exit;
    }
  }
  return sg;
}

module.exports = { aligned, featureCache, signals, originals };

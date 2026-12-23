/* Autolab – the condition library for new trading logic (docs/AUTOLAB.md §Новые логики).
 *
 * A condition looks only at closed candles up to the one it is evaluated on (the engine then trades on the next
 * candle's open). tests/test_autolab.py checks every condition for look-ahead: the masks computed on a history cut
 * at candle k equal the masks of the full history on every candle before k.
 *
 * Each condition returns { L, S }: 1 where it allows a long / a short. Directional conditions mirror (trend up for
 * longs, down for shorts); setups (`both`) allow both sides (a squeeze, a volume spike, a narrow range).
 * Results are cached on the series, so a condition shared by many genomes is computed once per asset and timeframe.
 */
'use strict';
const E = require('../engine.js');
const C = require('../combo.js');
const { aggregate } = require('../prehistory.js');

const ta = E.ta;
const P = (key, min, max, step) => ({ key, min, max, step });

/* per-series cache with a memory cap (least recently used out): many genomes share indicators, but a long search would
   otherwise keep every parameter's arrays */
let CAP = 256 * 1024 * 1024;
function sizeOf(v) {
  if (!v) return 64;
  if (ArrayBuffer.isView(v)) return v.byteLength;
  if (typeof v === 'object') { let s = 64; for (const k in v) s += sizeOf(v[k]); return s; }
  return 16;
}
function cache(d, key, make) {
  if (!d._auto) { Object.defineProperty(d, '_auto', { value: new Map(), enumerable: false }); Object.defineProperty(d, '_autoBytes', { value: { n: 0 }, enumerable: false, writable: true }); }
  const m = d._auto;
  if (m.has(key)) { const v = m.get(key); m.delete(key); m.set(key, v); return v.v; }
  const v = make(), b = sizeOf(v);
  m.set(key, { v, b });
  d._autoBytes.n += b;
  while (d._autoBytes.n > CAP && m.size > 1) { const k0 = m.keys().next().value; d._autoBytes.n -= m.get(k0).b; m.delete(k0); }
  return v;
}
function setCap(bytes) { CAP = bytes; }
const u8 = (n) => new Uint8Array(n);
const ok = Number.isFinite;

function ema(d, len) { return cache(d, 'ema' + len, () => ta.ema(d.c, len)); }
function atr(d, len) { return cache(d, 'atr' + len, () => ta.atr(d.h, d.l, d.c, len)); }

/* the higher timeframe (hrs hours) of this series, closed bars only: for each candle the last completed HTF close and
   its EMA(len). An HTF bar is complete on the candle whose close time is the HTF bar's close time. */
function htf(d, hrs, len) {
  return cache(d, `htf${hrs}|${len}`, () => {
    const n = d.c.length, step = d._step || (d.t[1] - d.t[0]), HS = hrs * 3600e3;
    const close = new Float64Array(n).fill(NaN), e = new Float64Array(n).fill(NaN);
    const alpha = 2 / (len + 1);
    let cnt = 0, sum = 0, cur = NaN, lastC = NaN;
    for (let i = 0; i < n; i++) {
      if ((d.t[i] + step) % HS === 0) {   // this candle closes an HTF bar
        lastC = d.c[i]; cnt++;
        if (cnt <= len) { sum += lastC; if (cnt === len) cur = sum / len; } else cur = alpha * lastC + (1 - alpha) * cur;
      }
      close[i] = lastC; e[i] = cur;
    }
    return { close, e };
  });
}

/* rolling percentile rank of x[i] among the last w values (0–100) */
const { pctRank } = require('./rank.js');
const { bandMasks } = require('./bands.js');
const { accelBase, accelMasks } = require('./accel.js');

// Project observations onto decision closes. A value published exactly at the next open is conservatively deferred.
function asOf(d, times, values, maxAge) {
  const out = new Float64Array(d.t.length).fill(NaN);
  let j = -1;
  for (let i = 0; i < out.length; i++) {
    const end = d.t[i] + d._step;
    while (j + 1 < times.length && times[j + 1] < end) j++;
    if (j >= 0 && end - times[j] <= maxAge) out[i] = values[j];
  }
  return out;
}

const HOURS = 3600000;
const FUND_MODES = ['высокий', 'низкий', 'растущий', 'падающий'];
const REGIMES = ['направленный тренд', 'флэт', 'высокая волатильность'];

function fundingState(d, p) {
  const L = u8(d.c.length), f = d._fundEvents;
  if (!f) return { L, S: L };
  const codes = new Uint8Array(f.t.length);
  const w = p.n;
  for (let j = w; j < codes.length; j++) {
    // A missing settlement history cannot define a consecutive regime.
    if (f.t[j] - f.t[j - w] > w * 12 * HOURS || f.t[j] - f.t[j - 1] > 12 * HOURS) continue;
    const rate = f.r[j];
    let below = 0, above = 0;
    for (let k = j - w; k < j; k++) { if (f.r[k] < rate) below++; if (f.r[k] > rate) above++; }
    codes[j] = [below >= 0.8 * w, above >= 0.8 * w, rate > f.r[j - 1], rate < f.r[j - 1]][p.mode - 1];
  }
  const projected = asOf(d, f.t, codes, 12 * HOURS);
  for (let i = 0; i < L.length; i++) L[i] = projected[i] === 1;
  return { L, S: L };
}

function multiRegime(d, p) {
  const n = d.c.length, L = u8(n), S = u8(n), duration = p.hrs * HOURS;
  const regime = cache(d, 'regime|' + p.hrs, () => {
    const b = aggregate(d, duration / d._step, d._step), tr = ta.atr(b.h, b.l, b.c, 14);
    const frac = Float64Array.from(tr, (v, j) => v / b.c[j]), reference = ta.sma(frac, 40);
    const code = new Int8Array(b.c.length);
    for (let j = 40; j < b.c.length; j++) {
      if (b.t[j] - b.t[j - 40] !== 40 * duration || !ok(reference[j - 1])) continue;
      let path = 0;
      for (let k = j - 11; k <= j; k++) path += Math.abs(Math.log(b.c[k] / b.c[k - 1]));
      const move = Math.log(b.c[j] / b.c[j - 12]), efficiency = path > 0 ? Math.abs(move) / path : 0;
      if (frac[j] > 1.5 * reference[j - 1]) code[j] = 3;
      else if (efficiency >= 0.35) code[j] = Math.sign(move);
      else if (efficiency <= 0.2) code[j] = 2;
    }
    // Completed HTF bar is known ON its close; exclude it from every earlier constituent candle.
    return asOf(d, b.t.map(t => t + duration - 1), code, duration);
  });
  for (let i = 0; i < n; i++) {
    L[i] = regime[i] === p.mode;
    S[i] = regime[i] === (p.mode === 1 ? -1 : p.mode);
  }
  return { L, S };
}

const PRIMS = {
  trend: { cat: 'trend', params: [P('len', 20, 300, 10)], label: (p) => `цена выше/ниже EMA ${p.len}`,
    make(d, p) { const e = ema(d, p.len), n = d.c.length, L = u8(n), S = u8(n);
      for (let i = 0; i < n; i++) if (ok(e[i])) { L[i] = d.c[i] > e[i]; S[i] = d.c[i] < e[i]; } return { L, S }; } },
  slope: { cat: 'trend', params: [P('len', 10, 200, 10), P('k', 3, 24, 3)], label: (p) => `EMA ${p.len} растёт/падает ${p.k} свечей`,
    make(d, p) { const e = ema(d, p.len), n = d.c.length, L = u8(n), S = u8(n);
      for (let i = p.k; i < n; i++) if (ok(e[i]) && ok(e[i - p.k])) { L[i] = e[i] > e[i - p.k]; S[i] = e[i] < e[i - p.k]; } return { L, S }; } },
  htfx: { cat: 'trend', params: [P('hrs', 4, 48, 4), P('len', 10, 60, 5)], label: (p) => `старший ТФ ${p.hrs} ч: цена выше/ниже EMA ${p.len}`,
    valid: (p, tfH) => p.hrs > tfH && p.hrs % tfH === 0 && 24 % p.hrs === 0 || p.hrs === 48 && 48 % tfH === 0,
    make(d, p) { const h = htf(d, p.hrs, p.len), n = d.c.length, L = u8(n), S = u8(n);
      for (let i = 0; i < n; i++) if (ok(h.e[i])) { L[i] = h.close[i] > h.e[i]; S[i] = h.close[i] < h.e[i]; } return { L, S }; } },
  mom: { cat: 'momentum', params: [P('k', 3, 48, 3), P('thr', 0, 6, 0.5)], label: (p) => `рост/падение за ${p.k} свечей > ${p.thr} %`,
    make(d, p) { const n = d.c.length, L = u8(n), S = u8(n);
      for (let i = p.k; i < n; i++) { const r = 100 * (d.c[i] / d.c[i - p.k] - 1); L[i] = r > p.thr; S[i] = r < -p.thr; } return { L, S }; } },
  body: { cat: 'momentum', params: [P('k', 0.5, 2.5, 0.25)], label: (p) => `сильная свеча > ${p.k} ATR`,
    make(d, p) { const a = atr(d, 14), n = d.c.length, L = u8(n), S = u8(n);
      for (let i = 0; i < n; i++) if (ok(a[i])) { const b = d.c[i] - d.o[i]; L[i] = b > p.k * a[i]; S[i] = -b > p.k * a[i]; } return { L, S }; } },
  rsi: { cat: 'reversion', params: [P('len', 2, 30, 1), P('lvl', 10, 40, 5)], label: (p) => `RSI ${p.len} < ${p.lvl} / > ${100 - p.lvl}`,
    make(d, p) { const x = cache(d, 'rsi' + p.len, () => ta.rsi(d.c, p.len)), n = d.c.length, L = u8(n), S = u8(n);
      for (let i = 0; i < n; i++) if (ok(x[i])) { L[i] = x[i] < p.lvl; S[i] = x[i] > 100 - p.lvl; } return { L, S }; } },
  z: { cat: 'reversion', params: [P('len', 20, 200, 10), P('thr', 1, 3.5, 0.25)], label: (p) => `Z-score ${p.len} за ±${p.thr}σ`,
    make(d, p) { const x = cache(d, 'z' + p.len, () => ta.zscore(d.c, p.len)), n = d.c.length, L = u8(n), S = u8(n);
      for (let i = 0; i < n; i++) if (ok(x[i])) { L[i] = x[i] < -p.thr; S[i] = x[i] > p.thr; } return { L, S }; } },
  bb: { cat: 'reversion', params: [P('len', 10, 60, 2), P('mult', 1.5, 3.5, 0.25)], label: (p) => `за полосой Боллинджера ${p.len}/${p.mult}`,
    make(d, p) { const b = cache(d, 'bbbase|' + p.len, () => ({ mid: ta.sma(d.c, p.len), sd: ta.stdev(d.c, p.len) }));
      return bandMasks(d.c, b, p.mult); } },
  brk: { cat: 'breakout', params: [P('n', 10, 200, 10)], label: (p) => `пробой максимума/минимума ${p.n} свечей`,
    make(d, p) { const hi = cache(d, 'hh' + p.n, () => ta.highest(d.h, p.n)), lo = cache(d, 'll' + p.n, () => ta.lowest(d.l, p.n));
      const n = d.c.length, L = u8(n), S = u8(n);
      for (let i = 1; i < n; i++) if (ok(hi[i - 1])) { L[i] = d.c[i] > hi[i - 1]; S[i] = d.c[i] < lo[i - 1]; } return { L, S }; } },
  fake: { cat: 'breakout', params: [P('n', 10, 120, 10)], label: (p) => `ложный пробой ${p.n} свечей (вынос и возврат)`,
    make(d, p) { const hi = cache(d, 'hh' + p.n, () => ta.highest(d.h, p.n)), lo = cache(d, 'll' + p.n, () => ta.lowest(d.l, p.n));
      const n = d.c.length, L = u8(n), S = u8(n);
      for (let i = 1; i < n; i++) if (ok(hi[i - 1])) { L[i] = d.l[i] < lo[i - 1] && d.c[i] > lo[i - 1]; S[i] = d.h[i] > hi[i - 1] && d.c[i] < hi[i - 1]; }
      return { L, S }; } },
  squeeze: { cat: 'volatility', both: true, params: [P('len', 10, 60, 5), P('pct', 5, 40, 5)], label: (p) => `сжатие: ширина полос ${p.len} в нижних ${p.pct} %`,
    make(d, p) { const r = cache(d, 'bw' + p.len, () => { const b = ta.bb(d.c, p.len, 2), w = new Float64Array(d.c.length);
      for (let i = 0; i < w.length; i++) w[i] = (b.upper[i] - b.lower[i]) / b.mid[i]; return pctRank(w, 250); });
      const n = d.c.length, L = u8(n); for (let i = 0; i < n; i++) L[i] = ok(r[i]) && r[i] < p.pct; return { L, S: L }; } },
  vspike: { cat: 'volume', both: true, params: [P('len', 20, 100, 10), P('z', 1, 4, 0.5)], label: (p) => `всплеск объёма > ${p.z}σ (${p.len})`,
    make(d, p) { const v = Float64Array.from(d.v, (x) => +x || 0), z = cache(d, 'vz' + p.len, () => ta.zscore(v, p.len));
      const n = d.c.length, L = u8(n); for (let i = 0; i < n; i++) L[i] = ok(z[i]) && z[i] > p.z; return { L, S: L }; } },
  streak: { cat: 'structure', params: [P('k', 2, 7, 1)], label: (p) => `${p.k} закрытий подряд вниз/вверх (истощение)`,
    make(d, p) { const n = d.c.length, L = u8(n), S = u8(n);
      let dn = 0, up = 0;
      for (let i = 1; i < n; i++) { dn = d.c[i] < d.c[i - 1] ? dn + 1 : 0; up = d.c[i] > d.c[i - 1] ? up + 1 : 0; L[i] = dn >= p.k; S[i] = up >= p.k; }
      return { L, S }; } },
  struct: { cat: 'structure', params: [P('n', 5, 60, 5)], label: (p) => `структура: максимумы и минимумы ${p.n} выше/ниже прежних`,
    make(d, p) { const hi = cache(d, 'hh' + p.n, () => ta.highest(d.h, p.n)), lo = cache(d, 'll' + p.n, () => ta.lowest(d.l, p.n));
      const n = d.c.length, L = u8(n), S = u8(n);
      for (let i = p.n; i < n; i++) if (ok(hi[i - p.n])) { L[i] = hi[i] > hi[i - p.n] && lo[i] > lo[i - p.n]; S[i] = hi[i] < hi[i - p.n] && lo[i] < lo[i - p.n]; }
      return { L, S }; } },
  nr: { cat: 'structure', both: true, params: [P('n', 4, 20, 1)], label: (p) => `самая узкая свеча из ${p.n}`,
    make(d, p) { const n = d.c.length, L = u8(n);
      for (let i = p.n - 1; i < n; i++) { const r = d.h[i] - d.l[i]; let m = true; for (let k = i - p.n + 1; k < i; k++) if (d.h[k] - d.l[k] <= r) { m = false; break; } L[i] = m; }
      return { L, S: L }; } },
  fund: { cat: 'funding', fund: true, params: [P('len', 60, 720, 60), P('z', 1, 3, 0.5)], label: (p) => `фандинг за ±${p.z}σ (против толпы)`,
    make(d, p) { const n = d.c.length, L = u8(n), S = u8(n), f = d._fund;
      if (!f) return { L, S };
      const last = cache(d, 'fundlast', () => { const x = new Float64Array(n).fill(NaN); let cur = NaN;
        // f[i] = the rates of the funding times inside candle i (engine fundingPerBar): known at its close
        for (let i = 0; i < n; i++) { if (f[i] !== 0) cur = f[i]; x[i] = cur; } return x; });
      const z = cache(d, 'fz' + p.len, () => ta.zscore(last, p.len));
      for (let i = 0; i < n; i++) if (ok(z[i])) { L[i] = z[i] < -p.z; S[i] = z[i] > p.z; } return { L, S }; } },
  fundreg: { cat: 'funding', fund: true, regime: true, both: true, params: [P('mode', 1, 4, 1), P('n', 8, 32, 8)],
    label: p => `фандинг ${FUND_MODES[p.mode - 1]} (окно ${p.n} расчётов)`, make: fundingState },
  oi: { cat: 'positioning', oi: true, both: true, params: [P('mode', 1, 2, 1), P('k', 4, 48, 4), P('pct', 1, 5, 1)],
    label: p => `OI ${p.mode === 1 ? 'вырос' : 'упал'} на ${p.pct}% за ${p.k} свечей`,
    make(d, p) { const L = u8(d.c.length), oi = d._oiEvents;
      if (oi) {
        const a = cache(d, 'oi-close', () => asOf(d, oi.t, oi.v, 36 * HOURS));
        for (let i = p.k; i < L.length; i++) if (d.t[i] - d.t[i - p.k] === p.k * d._step && a[i - p.k] > 0) {
          const change = 100 * (a[i] / a[i - p.k] - 1);
          L[i] = (p.mode === 1 ? change : -change) >= p.pct;
        }
      }
      return { L, S: L }; } },
  volatr: { cat: 'volume', both: true, params: [P('n', 24, 96, 24), P('ratio', 1.25, 3, 0.25)],
    label: p => `относительный объём / относительный ATR выше ${p.ratio} (база ${p.n} свечей)`,
    make(d, p) { const L = u8(d.c.length);
      const ratio = cache(d, 'volatr|' + p.n, () => {
        const frac = Float64Array.from(atr(d, 14), (v, i) => v / d.c[i]);
        const baseATR = ta.sma(frac, p.n), baseVol = ta.sma(d.v, p.n);
        return Float64Array.from(frac, (a, i) => i && a > 0 && baseVol[i - 1] > 0 ? (d.v[i] / baseVol[i - 1]) * (baseATR[i - 1] / a) : NaN);
      });
      for (let i = 0; i < L.length; i++) L[i] = ratio[i] > p.ratio;
      return { L, S: L }; } },
  accel: { cat: 'momentum', params: [P('mode', 1, 2, 1), P('k', 2, 16, 2), P('bps', 5, 40, 5)],
    label: p => `${p.mode === 1 ? 'ускорение' : 'замедление'} импульса за два окна по ${p.k} свечей, порог ${p.bps} б.п.`,
    make(d, p) { const base = cache(d, 'accelbase|' + p.k, () => accelBase(d.c, p.k));
      return accelMasks(base, p.mode, p.bps); } },
  mtreg: { cat: 'regime', regime: true, params: [P('hrs', 4, 48, 4), P('mode', 1, 3, 1)],
    valid: (p, tf) => p.hrs > tf && p.hrs % tf === 0 && (24 % p.hrs === 0 || p.hrs === 48),
    label: p => `${REGIMES[p.mode - 1]} на закрытом ТФ ${p.hrs} ч`, make: multiRegime },

};

/* masks of one condition on one series */
function masks(d, e) {
  const def = PRIMS[e.p];
  if (!def) throw new Error('unknown condition ' + e.p);
  return cache(d, 'm|' + JSON.stringify(e), () => def.make(d, e));
}

// The gate applies to both alternatives on the decision close, before detecting a new entry.
function alternativeMasks(d, entry, regime) {
  const parts = entry.map(e => masks(d, e)), gate = regime && masks(d, regime);
  const L = u8(d.c.length), S = u8(d.c.length);
  for (let i = 0; i < L.length; i++) {
    if (gate && !(gate.L[i] || gate.S[i])) continue;
    let long = 0, short = 0;
    for (const part of parts) { long |= part.L[i]; short |= part.S[i]; }
    L[i] = gate ? long & gate.L[i] : long;
    S[i] = gate ? short & gate.S[i] : short;
  }
  return { L, S };
}

function afterMasks(d, after) {
  return cache(d, 'after|' + JSON.stringify(after), () => {
    const m = masks(d, after.event);
    const lag = (x) => {
      const out = u8(x.length);
      let last = -Infinity;
      for (let i = 1; i < x.length; i++) {
        if (i >= 2 && x[i - 1] && !x[i - 2]) last = d.t[i - 1];
        out[i] = d.t[i] - last <= after.bars * d._step;
      }
      return out;
    };
    return { L: lag(m.L), S: lag(m.S) };
  });
}

/* allowed entries of the bot-twin filters (combo.js: htf, vol, session, weekend, adx, side) */
function filterMasks(d, f) { return C.entryMasks(d, f || {}); }

module.exports = { PRIMS, masks, alternativeMasks, afterMasks, filterMasks, cache, setCap, htf, pctRank };

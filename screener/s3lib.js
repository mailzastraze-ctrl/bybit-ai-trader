/* «Поиск v3» (owner, 30.11.2026; docs/SEARCH3.md, research/search3/protocol.json) – shared pieces of the
 * selection exam (exam.js) and the market-wide grid (grid.js). Research only: nothing here trades.
 *
 *   series     2h candles → 4h / 6h / 12h (complete UTC groups, as recheck.js), cut at a date
 *   daily      per coin: the UTC day's last close and quote turnover; liquidity bucket of each day from the
 *              trailing 30 days (known the day before): A ≥ $50M, B ≥ $10M, C ≥ $2M, D below or unknown
 *   trades     the owner's engine without fees and slippage (funding charged) → compact trades; costs are
 *              charged per trade by the bucket of its entry day (5.5 bp taker + slippage A/B/C/D 2/5/10/25 bp
 *              per side, as the event lab); mark-to-market by UTC day
 *   portfolio  the bot's limits: one position per coin, ≤ 80 open, ≤ 40 per side, equal notional 1/80
 *   worlds     null world: every 2h candle's move mirrored around the coin's average with ONE random sign per
 *              timestamp for all coins (co-movement and |moves| stay, sign lags go); planted world: a price
 *              shift in the trade's direction after every executable signal of one pre-chosen strategy
 *   grid       the 2 000 registered configurations
 */
'use strict';
const E = require('./engine.js');
const S = require('./screen.js');
const C = require('./combo.js');

const DAY = 864e5, H2 = 7.2e6;
const FEE_BP = 5.5, SLIP_BP = [2, 5, 10, 25], BUCKET_USD = [50e6, 10e6, 2e6];
const TF_K = { '2h': 1, '4h': 2, '6h': 3, '12h': 6 };
const TF_MIN = { '2h': 120, '4h': 240, '6h': 360, '12h': 720 };
const MAX_OPEN = 80, MAX_SIDE = 40;

function mulberry(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function hash32(s) { let h = 2166136261 >>> 0; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; } return h; }

// ------------------------------------------------------------------------------------------ series
/* complete UTC-aligned groups of k 2h candles (recheck.js `aggregate`, typed arrays) */
function aggregate(d, k) {
  if (k === 1) return d;
  const step = k * H2, n = d.t.length, T = [], O = [], Hh = [], L = [], Cc = [], V = [];
  let i = 0;
  while (i < n) {
    const b = Math.floor(d.t[i] / step) * step;
    let j = i, hi = -Infinity, lo = Infinity, v = 0;
    while (j < n && d.t[j] < b + step) { if (d.h[j] > hi) hi = d.h[j]; if (d.l[j] < lo) lo = d.l[j]; v += +d.v[j] || 0; j++; }
    if (j - i === k && d.t[i] === b) { T.push(b); O.push(d.o[i]); Cc.push(d.c[j - 1]); Hh.push(hi); L.push(lo); V.push(v); }
    i = j;
  }
  return { t: Float64Array.from(T), o: Float64Array.from(O), h: Float64Array.from(Hh), l: Float64Array.from(L), c: Float64Array.from(Cc), v: Float64Array.from(V) };
}

function typed(d) {
  const f = (a) => (a instanceof Float64Array ? a : Float64Array.from(a, (x) => +x));
  return { t: f(d.t), o: f(d.o), h: f(d.h), l: f(d.l), c: f(d.c), v: f(d.v || new Array(d.t.length).fill(0)) };
}

function sliceRows(d, a, b) { // rows [a, b)
  return { t: d.t.subarray(a, b), o: d.o.subarray(a, b), h: d.h.subarray(a, b), l: d.l.subarray(a, b), c: d.c.subarray(a, b), v: d.v.subarray(a, b) };
}
function lowerBound(t, x) { let lo = 0, hi = t.length; while (lo < hi) { const m = (lo + hi) >> 1; if (t[m] < x) lo = m + 1; else hi = m; } return lo; }

/* 2h candles closed before `endMs` (open + 2h ≤ endMs) and opened at or after `startMs` */
function cut2h(d, startMs, endMs) {
  const a = lowerBound(d.t, startMs), b = lowerBound(d.t, endMs - H2 + 1);
  return sliceRows(d, a, b);
}

function withFund(d, fund, tf) {
  if (fund && fund.t && fund.t.length) d._fund = E.prepare(d, fund.t, fund.r, String(TF_MIN[tf])).fundBar;
  return d;
}

// ------------------------------------------------------------------------------------------ daily
/* day axis: day index = floor(ms / DAY). close[d] = the last 2h close of day d (NaN before the first candle,
   carried forward over days without candles); qv[d] = Σ v × c; bucket[d] from the 30 days before d. */
function coinDaily(d2, day0, nd) {
  const close = new Float64Array(nd).fill(NaN), qv = new Float64Array(nd), seen = new Uint8Array(nd);
  for (let i = 0; i < d2.t.length; i++) {
    const k = Math.floor(d2.t[i] / DAY) - day0;
    if (k < 0 || k >= nd) continue;
    close[k] = d2.c[i]; qv[k] += (+d2.v[i] || 0) * d2.c[i]; seen[k] = 1;
  }
  let first = -1;
  for (let k = 0; k < nd; k++) { if (seen[k] && first < 0) first = k; if (k > 0 && !seen[k] && Number.isFinite(close[k - 1])) close[k] = close[k - 1]; }
  const bucket = new Int8Array(nd).fill(3);
  for (let k = 0; k < nd; k++) {
    const lo = Math.max(0, k - 30), vals = [];
    for (let j = lo; j < k; j++) if (seen[j]) vals.push(qv[j]);
    if (vals.length >= 20) {
      vals.sort((a, b) => a - b);
      const m = vals.length, med = m % 2 ? vals[(m - 1) >> 1] : (vals[m / 2 - 1] + vals[m / 2]) / 2;
      bucket[k] = med >= BUCKET_USD[0] ? 0 : med >= BUCKET_USD[1] ? 1 : med >= BUCKET_USD[2] ? 2 : 3;
    }
  }
  return { close, qv, bucket, first, seen };
}

// ------------------------------------------------------------------------------------------ trades
function grossSettings(x, d) { return Object.assign(S.settings(x, d), { takerFee: 0, makerFee: 0, slippage: 0 }); }

/* engine trades without fees/slippage → compact rows [et, xt, dir, ep, xp, fundBp, bucket, reason(0 rule/1 stop/2 tp/3 trail/4 end)]
   (only trades whose entry time is in [entryFrom, entryTo)) */
const REASON = { signal: 0, sl: 1, tp: 2, trail: 3, end: 4, liq: 1, time: 0 };
function trades(d, sg, x, from, to, daily, day0, entryFrom, entryTo) {
  const bt = E.backtest(d, sg, grossSettings(x, d), { from, to, fundBar: d._fund, equity: false });
  const out = [];
  for (const t of bt.trades) {
    if (t.et < entryFrom || t.et >= entryTo) continue;
    const k = Math.floor(t.et / DAY) - day0;
    const bucket = daily && k >= 0 && k < daily.bucket.length ? daily.bucket[k] : 3;
    const notional = t.qty * t.ep;
    out.push([t.et, t.xt, t.dir, t.ep, t.xp, notional > 0 ? t.fund / notional * 1e4 : 0, bucket, REASON[t.reason] ?? 0]);
  }
  return out;
}

function costBp(bucket, stress) { return 2 * (FEE_BP + SLIP_BP[Math.max(0, Math.min(3, bucket))]) * (stress == null ? 1 : stress); }
function grossBp(tr) { return tr[2] * (tr[4] / tr[3] - 1) * 1e4 + tr[5]; }
function netBp(tr, stress) { return grossBp(tr) - costBp(tr[6], stress); }

/* mark-to-market by UTC day: [day, bp] increments that add up to the trade's net bp (entry cost on the entry
   day, exit cost, funding and the last move on the exit day) */
function mtm(tr, close, day0, stress) {
  const de = Math.floor(tr[0] / DAY) - day0, dx = Math.floor(tr[1] / DAY) - day0, half = costBp(tr[6], stress) / 2;
  const out = [de, -half];
  let prev = 0;
  for (let k = de; k < dx; k++) {
    const c = close[k];
    if (!Number.isFinite(c)) continue;
    const v = tr[2] * (c / tr[3] - 1) * 1e4;
    out.push(k, v - prev); prev = v;
  }
  const last = tr[2] * (tr[4] / tr[3] - 1) * 1e4 + tr[5];
  out.push(dx, last - prev - half);
  return out;
}

// ------------------------------------------------------------------------------------------ portfolio
/* rows: [et, xt, dir, coin, ...] sorted by (et, coin); returns the accepted row indices under the bot's limits */
function portfolio(rows, maxOpen = MAX_OPEN, maxSide = MAX_SIDE) {
  const order = rows.map((_, i) => i).sort((a, b) => (rows[a][0] - rows[b][0]) || (rows[a][3] - rows[b][3]));
  const busy = new Map(), open = [];   // open: [xt, dir]
  const acc = [];
  let nL = 0, nS = 0;
  for (const i of order) {
    const r = rows[i], et = r[0];
    for (let k = open.length - 1; k >= 0; k--) if (open[k][0] <= et) { if (open[k][1] > 0) nL--; else nS--; open.splice(k, 1); }
    if ((busy.get(r[3]) || -Infinity) > et) continue;
    if (open.length >= maxOpen || (r[2] > 0 ? nL : nS) >= maxSide) continue;
    open.push([r[1], r[2]]); if (r[2] > 0) nL++; else nS++;
    busy.set(r[3], r[1]);
    acc.push(i);
  }
  return acc;
}

// ------------------------------------------------------------------------------------------ worlds
function signAt(seed, t) { const r = mulberry((Math.imul(seed, 2654435761) ^ Math.floor(t / H2)) >>> 0); r(); return r() < 0.5 ? -1 : 1; }

/* null world of one coin's 2h candles: the move of each candle against the previous close mirrored around the
   coin's average move when the timestamp's shared sign is −1 (recheck.js nullHistory, one sign per timestamp) */
function nullWorld(d, seed) {
  const n = d.c.length;
  let sum = 0, cnt = 0;
  for (let i = 1; i < n; i++) { const r = Math.log(d.c[i] / d.c[i - 1]); if (Number.isFinite(r)) { sum += r; cnt++; } }
  const mu = cnt ? sum / cnt : 0;
  const o = new Float64Array(n), h = new Float64Array(n), l = new Float64Array(n), c = new Float64Array(n);
  o[0] = d.o[0]; h[0] = d.h[0]; l[0] = d.l[0]; c[0] = d.c[0];
  for (let i = 1; i < n; i++) {
    const p = d.c[i - 1], q = c[i - 1];
    let lo = Math.log(d.o[i] / p), lh = Math.log(d.h[i] / p), ll = Math.log(d.l[i] / p), lc = Math.log(d.c[i] / p);
    if (signAt(seed, d.t[i]) < 0) { const nh = 2 * mu - ll, nl = 2 * mu - lh; lo = -lo; lc = 2 * mu - lc; lh = nh; ll = nl; }
    const oo = q * Math.exp(lo), cc = q * Math.exp(lc);
    o[i] = oo; c[i] = cc; h[i] = Math.max(q * Math.exp(lh), oo, cc); l[i] = Math.min(q * Math.exp(ll), oo, cc);
  }
  return { t: d.t, o, h, l, c, v: d.v };
}

// ------------------------------------------------------------------------------------------ grid
const SCALES = [0.5, 0.75, 1, 1.5, 2];
const WINDOW_KEYS = { ema_cross: ['fast', 'slow'], supertrend: ['len'], rsi_revert: ['len'], bb_revert: ['len'], donchian: ['entry', 'exit'],
  macd: ['fast', 'slow', 'signal'], adx_di: ['len'], hma_trend: ['len'], zscore: ['len'], stoch: ['k'] };
const EXITS = { trend: { sl: 2.5, tp: 0, tr: 3 }, target: { sl: 2, tp: 2, tr: 0 } };
const TREND_RULES = new Set(['ema_cross', 'supertrend', 'donchian', 'macd', 'adx_di', 'hma_trend']);
const MASKS = { none: {}, trend: { htf: 200 }, vol: { vol: 1 }, trend_vol: { htf: 200, vol: 1 } };
const SINGLE = { eu_us: { session: 4 }, no_weekend: { weekend: 1 }, no_event: { event: 1 }, long: { side: 1 }, short: { side: 2 } };
const REGIME = { adx_trend: { adx: 1 }, adx_range: { adx: 2 }, btc: { btc: 200 } };
const TFS = ['2h', '4h', '6h', '12h'];
const PLANT = { rule: 'ema_cross', params: { fast: 12, slow: 26, trend: 0 }, tf: '4h', mask: 'none', exit: 'trend', hold: 12 };

const RULES = E.STRATEGIES.filter((s) => S.FAMILY[s.id]);
function defaults(strat) { const p = {}; for (const q of strat.params) p[q.key] = q.default; return p; }
function scaled(strat, k) {
  const p = defaults(strat);
  for (const key of WINDOW_KEYS[strat.id]) p[key] = Math.max(2, Math.round(p[key] * k));
  return S.symmetric(strat.id, p);
}

/* stand-alone trend entry on the bot's EMA (pandas style): `cross` – the close crosses the EMA in the direction of
   its 24-bar slope; `turn` – the slope changes sign while the close is on the same side. Exit on the opposite. */
function trendRule(form) {
  return {
    id: 'trend_' + form, name: form === 'cross' ? 'Тренд: пересечение EMA по наклону' : 'Тренд: смена наклона EMA',
    params: [{ key: 'len', default: 200, min: 20, max: 800, step: 10, type: 'int' }],
    signals(d, p) {
      const n = d.c.length, e = C.ema(d.c, p.len), r = E.ta.signals(n);
      for (let i = 25; i < n; i++) {
        const s = e[i] - e[i - 24], s1 = e[i - 1] - e[i - 25], c = d.c[i], c1 = d.c[i - 1];
        if (!Number.isFinite(s) || !Number.isFinite(s1)) continue;
        if (form === 'cross') {
          if (c > e[i] && c1 <= e[i - 1] && s > 0) r.longEntry[i] = 1;
          if (c < e[i] && c1 >= e[i - 1] && s < 0) r.shortEntry[i] = 1;
          if (c < e[i]) r.longExit[i] = 1;
          if (c > e[i]) r.shortExit[i] = 1;
        } else {
          if (s > 0 && s1 <= 0 && c > e[i]) r.longEntry[i] = 1;
          if (s < 0 && s1 >= 0 && c < e[i]) r.shortEntry[i] = 1;
          if (s < 0) r.longExit[i] = 1;
          if (s > 0) r.shortExit[i] = 1;
        }
      }
      return r;
    },
  };
}
const TREND = { trend_cross: trendRule('cross'), trend_turn: trendRule('turn') };
function ruleOf(id) { return TREND[id] || E.STRATEGIES.find((s) => s.id === id); }

function gridConfigs() {
  const out = [], seen = new Set();
  const push = (group, rule, tf, params, maskName, filters, exitName) => {
    const key = JSON.stringify([rule, tf, params, filters, exitName]);
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ id: 'g' + String(out.length).padStart(4, '0'), group, rule, tf, params, mask: maskName, filters, exit: exitName, sig: rule + '|' + JSON.stringify(params) });
  };
  for (const st of RULES) for (const tf of TFS) for (const k of SCALES) {
    const p = scaled(st, k);
    for (const [mn, f] of Object.entries(MASKS)) for (const ex of Object.keys(EXITS)) push('main', st.id, tf, p, mn, f, ex);
  }
  for (const st of RULES) for (const tf of TFS) {
    const p = scaled(st, 1), ex = TREND_RULES.has(st.id) ? 'trend' : 'target';
    for (const [mn, f] of Object.entries(SINGLE)) push('single', st.id, tf, p, mn, f, ex);
  }
  for (const st of RULES) for (const tf of TFS) {
    const p = scaled(st, 1), ex = TREND_RULES.has(st.id) ? 'trend' : 'target';
    for (const [mn, f] of Object.entries(REGIME)) push('regime', st.id, tf, p, mn, f, ex);
  }
  for (const form of ['trend_cross', 'trend_turn']) for (const tf of TFS) for (const ex of Object.keys(EXITS)) for (const k of SCALES)
    push('trend', form, tf, { len: Math.round(200 * k) }, 'none', {}, ex);
  return out;
}

function configLabel(c) {
  const st = ruleOf(c.rule), f = C.label(c.filters);
  const p = Object.entries(c.params).filter(([k, v]) => !(k === 'trend' && v === 0) && !(k === 'zero' && v === 0)).map(([k, v]) => `${k} ${v}`).join(', ');
  return `${st ? st.name : c.rule} ${c.tf} (${p})${f ? ' + ' + f : ''} · выход ${c.exit === 'trend' ? 'трендовый' : 'целевой'}`;
}

/* entries allowed by the grid's point-in-time universe on one series: ≥ 180 days since the coin's first candle and
   a liquidity bucket A–C (≥ $2M a day) known the day before */
function eligibleMask(d, first2h, daily, day0, minDays) {
  const n = d.t.length, m = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    if (d.t[i] < first2h + minDays * DAY) continue;
    const k = Math.floor(d.t[i] / DAY) - day0;
    if (k >= 0 && k < daily.bucket.length && daily.bucket[k] <= 2) m[i] = 1;
  }
  return m;
}

function maskedSignals(sg, n, masks) {
  const out = { longEntry: Uint8Array.from(sg.longEntry), shortEntry: Uint8Array.from(sg.shortEntry), longExit: sg.longExit, shortExit: sg.shortExit };
  for (const m of masks) {
    if (!m) continue;
    const L = m.long || m, Sh = m.short || m;
    for (let i = 0; i < n; i++) { if (!L[i]) out.longEntry[i] = 0; if (!Sh[i]) out.shortEntry[i] = 0; }
  }
  return out;
}

module.exports = { DAY, H2, FEE_BP, SLIP_BP, TF_K, TF_MIN, MAX_OPEN, MAX_SIDE, SCALES, EXITS, MASKS, SINGLE, REGIME, TFS, PLANT, RULES,
  mulberry, hash32, aggregate, typed, cut2h, sliceRows, lowerBound, withFund, coinDaily, grossSettings, trades, costBp, grossBp, netBp, mtm,
  portfolio, signAt, nullWorld, gridConfigs, configLabel, ruleOf, scaled, defaults, eligibleMask, maskedSignals, trendRule };

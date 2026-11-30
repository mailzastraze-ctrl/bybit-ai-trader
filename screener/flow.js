/* «Поток и стакан» – every registered configuration on every top-100 asset and the weekly rolling exam
 * (owner, 30.11.2026; docs/FLOW.md, research/flow/protocol.json). Research only: nothing here trades.
 *
 * Configurations (`configs()`), each tagged with the highest group of information it uses:
 *   G0 price · G1 + volume · G2 + order flow (taker side, large trades) · G3 + order book · G4 + OI and funding
 *   - 12 order-flow / book / OI / funding families × parameters × 15m / 1h / 4h × their two natural exits
 *   - the 10 price rules of the old search (textbook parameters) on 1h / 4h, bare and with one confirmation each
 *     (trend regime, volume, taker flow, large trades, book, OI)
 * Trades: the owner's engine without fees (funding charged), entries only where the asset is ≥ 30 days into its data and
 * its liquidity bucket (known the day before) is A–C; costs per trade by that bucket (5.5 bp taker per side + slippage
 * 2 / 5 / 10 / 25 bp).
 *
 * Weekly rolling exam: every Monday 00:00 UTC from EXAM_START, for lookback L ∈ {30, 90, 365} days, pool G0…G4 (nested)
 * and scope (per asset / market-wide), the selection is made on trades closed before the date and traded the next 7 days
 * (entries in the week, exits by their own rules) under the bot's limits (one position per asset, ≤ 80 open, ≤ 40 per side,
 * 1/80 of capital each) → daily P&L. Selection (pre-registered): n ≥ nmin(L), t of net bp ≥ 1.5 (market: ≥ 2), mean net
 * still > 0 at 1.5× costs, the last third of the window not negative (≥ 3 trades there), sum ÷ max drawdown ≥ 1; per asset
 * the highest t, market-wide the 3 highest. Base: a random configuration with n ≥ nmin in the same window for the same
 * assets (20 seeds). Forward: the same selection at the latest Monday, frozen by the merge.
 *
 *   node screener/flow.js --work DIR --out DIR [--workers N]     (DIR/universe.json, DIR/cache, DIR/funding)
 *   node screener/flow.js --list                                 the registered configurations (JSON)
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');
const E = require('./engine.js');
const S = require('./screen.js');
const C = require('./combo.js');
const L = require('./s3lib.js');
const FL = require('./flowlib.js');

const DAY = 864e5, WEEK = 7 * DAY;
const EXAM_START = Date.parse('2026-01-05T00:00:00Z');     // first Monday with ≥ a month of order book
const LOOKBACKS = [30, 90, 365];
const NMIN = { 30: 6, 90: 12, 365: 25 };
const POOLS = [0, 1, 2, 3, 4];
const SCOPES = ['asset', 'market'];
const SEEDS = 20, MARKET_TOP = 3, T_ASSET = 1.5, T_MARKET = 2.0, WARM_DAYS = 30;
const GROUPS = ['цена', '+ объём', '+ поток сделок', '+ стакан', '+ OI и фандинг'];
const TFS = { '15m': 1, '1h': 4, '4h': 16 };
const EXITS = { quick: { sl: 1.5, tp: 0, tr: 0, mb: 8 }, target: { sl: 1.5, tp: 2, tr: 0, mb: 32 }, trend: { sl: 2, tp: 0, tr: 2.5, mb: 96 },
  rule_trend: { sl: 2.5, tp: 0, tr: 3, mb: 0 }, rule_target: { sl: 2, tp: 2, tr: 0, mb: 0 } };
const PRIMARY = 'asset-90-G4';

// ------------------------------------------------------------------------------------------ families
/* each: group, exits, grid of parameters, signals(d, F, p) → { long, short } Uint8Arrays (entry on the next open) */
const FAMILIES = {
  flow_follow: { name: 'Поток: продолжение (покупки/продажи по рынку + объём)', group: 2, exits: ['quick', 'trend'],
    grid: { k: [4, 8], th: [0.15, 0.3], rv: [1.5, 2.5] },
    sig: (d, F, p, i) => { const f = F.cvd(p.k)[i], r = F.rv[i]; if (!(r >= p.rv)) return 0; return f >= p.th && d.c[i] > d.o[i] ? 1 : f <= -p.th && d.c[i] < d.o[i] ? -1 : 0; } },
  flow_absorb: { name: 'Поток против цены: поглощение / истощение', group: 2, exits: ['quick', 'target'],
    grid: { N: [12, 24], th: [0.1, 0.2], mode: ['follow', 'fade'] },
    sig: (d, F, p, i) => {
      if (i < p.N) return 0;
      const up = d.c[i] >= F.maxC(p.N)[i - 1], dn = d.c[i] <= F.minC(p.N)[i - 1], f = F.cvd(p.N)[i];
      if (!Number.isFinite(f)) return 0;
      const s = up && f <= -p.th ? 1 : dn && f >= p.th ? -1 : 0;   // price moved against the aggressive side
      return p.mode === 'follow' ? s : -s;
    } },
  climax_fade: { name: 'Кульминация объёма с отскоком', group: 1, exits: ['quick', 'target'],
    grid: { rv: [3, 5], m: [1.5, 2.5] },
    sig: (d, F, p, i) => {
      if (i < 25 || !(F.rv[i] >= p.rv) || !(d.h[i] - d.l[i] >= p.m * F.atr[i])) return 0;
      const pos = (d.c[i] - d.l[i]) / (d.h[i] - d.l[i]);
      if (d.l[i] <= F.minL(24)[i - 1] && pos >= 0.6) return 1;
      if (d.h[i] >= F.maxH(24)[i - 1] && pos <= 0.4) return -1;
      return 0;
    } },
  sweep_reclaim: { name: 'Снятие стопов и возврат (с агрессивным потоком)', group: 2, exits: ['quick', 'target'],
    grid: { N: [24, 48], th: [0.1, 0.25] },
    sig: (d, F, p, i) => {
      if (i < p.N + 1) return 0;
      const lo = F.minL(p.N)[i - 1], hi = F.maxH(p.N)[i - 1], dr = F.cvd(1)[i];
      if (d.l[i] < lo && d.c[i] > lo && dr <= -p.th) return 1;
      if (d.h[i] > hi && d.c[i] < hi && dr >= p.th) return -1;
      return 0;
    } },
  big_follow: { name: 'Крупные сделки: за ними', group: 2, exits: ['quick', 'trend'],
    grid: { k: [4, 12], z: [0.05, 0.1] },
    sig: (d, F, p, i) => { const b = F.big(p.k)[i]; return b >= p.z ? 1 : b <= -p.z ? -1 : 0; } },
  vwap_revert: { name: 'Возврат к дневному VWAP', group: 1, exits: ['quick', 'target'],
    grid: { dist: [1.5, 2.5] },
    sig: (d, F, p, i) => { const x = F.vwapDist[i], f = F.cvd(1)[i]; return x <= -p.dist && f > 0 ? 1 : x >= p.dist && f < 0 ? -1 : 0; } },
  vwap_trend: { name: 'Пробой дневного VWAP с объёмом и потоком', group: 2, exits: ['quick', 'trend'],
    grid: { rv: [1.5, 2.5] },
    sig: (d, F, p, i) => {
      if (i < 1 || !(F.rv[i] >= p.rv)) return 0;
      const v = F.vwap, f = F.cvd(4)[i];
      if (d.c[i] > v[i] && d.c[i - 1] <= v[i - 1] && f > 0) return 1;
      if (d.c[i] < v[i] && d.c[i - 1] >= v[i - 1] && f < 0) return -1;
      return 0;
    } },
  book_pressure: { name: 'Давление стакана', group: 3, exits: ['quick', 'trend'],
    grid: { lv: [10, 50], th: [0.2, 0.4] },
    sig: (d, F, p, i) => { const x = F.imb(p.lv)[i]; return x >= p.th && d.c[i] > d.o[i] ? 1 : x <= -p.th && d.c[i] < d.o[i] ? -1 : 0; } },
  thin_break: { name: 'Пробой при тонком стакане', group: 3, exits: ['quick', 'trend'],
    grid: { q: [0.6, 0.8], N: [24, 48] },
    sig: (d, F, p, i) => {
      if (i < p.N + 1 || !(F.thin[i] <= p.q) || !(F.rv[i] >= 1.5)) return 0;
      return d.c[i] > F.maxH(p.N)[i - 1] ? 1 : d.c[i] < F.minL(p.N)[i - 1] ? -1 : 0;
    } },
  wall_bounce: { name: 'Отскок от стены в стакане', group: 3, exits: ['quick', 'target'],
    grid: { th: [0.2, 0.4] },
    sig: (d, F, p, i) => {
      if (i < 49 || !(F.rv[i] >= 1.5) || !(d.h[i] - d.l[i] <= 0.6 * F.atr[i])) return 0;
      const x = F.imb(50)[i];
      if (d.l[i] - F.minL(48)[i - 1] <= 0.3 * F.atr[i] && x >= p.th) return 1;
      if (F.maxH(48)[i - 1] - d.h[i] <= 0.3 * F.atr[i] && x <= -p.th) return -1;
      return 0;
    } },
  oi_confirm: { name: 'Движение цены с ростом открытого интереса', group: 4, exits: ['quick', 'trend'],
    grid: { mom: [1, 2], doi: [0.01, 0.03] },
    sig: (d, F, p, i) => { const m = F.mom4h[i], o = F.oi4[i]; if (!(o >= p.doi)) return 0; return m >= p.mom ? 1 : m <= -p.mom ? -1 : 0; } },
  funding_fade: { name: 'Против перегретого фандинга после разворота', group: 4, exits: ['quick', 'target'],
    grid: { th: [0.0003, 0.0007] },
    sig: (d, F, p, i) => { const r = F.fr[i]; return r <= -p.th && d.c[i] > d.o[i] ? 1 : r >= p.th && d.c[i] < d.o[i] ? -1 : 0; } },
};

const CONFIRM = { none: 0, trend: 0, vol: 1, flow: 2, big: 2, book: 3, oi: 4 };
const CONFIRM_NAME = { none: '', trend: 'тренд EMA 200', vol: 'объём ≥ 1,5× нормы', flow: 'поток по сделке', big: 'крупные сделки по сделке',
  book: 'стакан по сделке', oi: 'OI растёт' };
const TREND_RULES = new Set(['ema_cross', 'supertrend', 'donchian', 'macd', 'adx_di', 'hma_trend']);

function product(grid) {
  let out = [{}];
  for (const [k, vals] of Object.entries(grid)) out = out.flatMap((p) => vals.map((v) => Object.assign({}, p, { [k]: v })));
  return out;
}

function configs() {
  const out = [];
  const push = (c) => { c.id = 'f' + String(out.length).padStart(3, '0'); out.push(c); };
  for (const [fam, F] of Object.entries(FAMILIES)) for (const tf of Object.keys(TFS)) for (const p of product(F.grid)) for (const ex of F.exits)
    push({ kind: 'flow', family: fam, tf, params: p, exit: ex, group: F.group });
  for (const st of L.RULES) for (const tf of ['1h', '4h']) for (const [cf, g] of Object.entries(CONFIRM))
    push({ kind: 'price', family: st.id, tf, params: L.scaled(st, 1), exit: TREND_RULES.has(st.id) ? 'rule_trend' : 'rule_target', confirm: cf, group: g });
  for (const c of out) c.label = label(c);
  return out;
}

function label(c) {
  if (c.kind === 'flow') {
    const p = Object.entries(c.params).map(([k, v]) => `${k} ${v}`).join(', ');
    return `${FAMILIES[c.family].name} ${c.tf} (${p}) · выход ${c.exit}`;
  }
  const st = L.ruleOf(c.family);
  return `${st ? st.name : c.family} ${c.tf}${c.confirm !== 'none' ? ' + ' + CONFIRM_NAME[c.confirm] : ''}`;
}

// ------------------------------------------------------------------------------------------ features of one series
function features(d, step, oi, fund) {
  const n = d.t.length, perDay = Math.round(DAY / step), memo = new Map();
  const m = (key, fn) => { if (!memo.has(key)) memo.set(key, fn()); return memo.get(key); };
  const roll = (arr, N, fnc) => { const o = new Float64Array(n).fill(NaN); for (let i = N - 1; i < n; i++) { let x = arr[i]; for (let j = i - N + 1; j < i; j++) x = fnc(x, arr[j]); o[i] = x; } return o; };
  const F = { atr: FL.atr(d), rv: FL.relVolume(d, perDay) };
  F.cvd = (k) => m('cvd' + k, () => FL.flowShare(d, k));
  F.big = (k) => m('big' + k, () => FL.bigShare(d, k));
  F.imb = (lv) => m('imb' + lv, () => FL.bookImbalance(d, lv));
  F.maxC = (N) => m('maxC' + N, () => roll(d.c, N, Math.max));
  F.minC = (N) => m('minC' + N, () => roll(d.c, N, Math.min));
  F.maxH = (N) => m('maxH' + N, () => roll(d.h, N, Math.max));
  F.minL = (N) => m('minL' + N, () => roll(d.l, N, Math.min));
  // daily VWAP from 00:00 UTC (the bar included) and the distance of the close in ATR
  F.vwap = new Float64Array(n).fill(NaN); F.vwapDist = new Float64Array(n).fill(NaN);
  { let day = -1, q = 0, b = 0;
    for (let i = 0; i < n; i++) { const dd = Math.floor(d.t[i] / DAY); if (dd !== day) { day = dd; q = 0; b = 0; } q += d.qv[i]; b += d.vb[i];
      if (b > 0) { F.vwap[i] = q / b; if (F.atr[i] > 0) F.vwapDist[i] = (d.c[i] - F.vwap[i]) / F.atr[i]; } } }
  // book depth (best 50 levels) against its own mean of the previous 7 days (log scale)
  F.thin = new Float64Array(n).fill(NaN);
  { const W = 7 * perDay, lg = new Float64Array(n).fill(NaN);
    for (let i = 0; i < n; i++) { const x = d.b50[i] + d.a50[i]; if (Number.isFinite(x) && x > 0) lg[i] = Math.log(x); }
    let s = 0, c = 0;
    for (let i = 0; i < n; i++) {
      if (i - 1 >= 0 && Number.isFinite(lg[i - 1])) { s += lg[i - 1]; c++; }
      if (i - 1 - W >= 0 && Number.isFinite(lg[i - 1 - W])) { s -= lg[i - 1 - W]; c--; }
      if (c >= 3 * perDay && Number.isFinite(lg[i])) F.thin[i] = Math.exp(lg[i] - s / c);
    } }
  F.oi4 = FL.oiChange(d, step, oi, 4);
  F.oi24 = FL.oiChange(d, step, oi, 24);
  F.fr = FL.asOf(d, step, fund && fund.t, fund && fund.r);
  { const K = Math.max(1, Math.round(4 * 36e5 / step)); F.mom4h = new Float64Array(n).fill(NaN);
    for (let i = K; i < n; i++) if (F.atr[i] > 0) F.mom4h[i] = (d.c[i] - d.c[i - K]) / (F.atr[i] * Math.sqrt(K)); }
  return F;
}

/* one confirmation as long / short masks (NaN → not allowed) */
function confirmMask(d, F, cf) {
  const n = d.t.length, Lm = new Uint8Array(n), Sm = new Uint8Array(n);
  if (cf === 'trend') { const m = C.entryMasks(d, { htf: 200 }, {}); return { long: m.long || m.L || m[0], short: m.short || m.S || m[1] }; }
  for (let i = 0; i < n; i++) {
    let x;
    if (cf === 'vol') { x = F.rv[i] >= 1.5 ? 1 : 0; Lm[i] = Sm[i] = x; continue; }
    if (cf === 'flow') x = F.cvd(8)[i];
    else if (cf === 'big') x = F.big(8)[i];
    else if (cf === 'book') x = F.imb(50)[i];
    else if (cf === 'oi') { Lm[i] = Sm[i] = F.oi24[i] > 0 ? 1 : 0; continue; }
    Lm[i] = x > 0 ? 1 : 0; Sm[i] = x < 0 ? 1 : 0;
  }
  return { long: Lm, short: Sm };
}

// ------------------------------------------------------------------------------------------ trades of one asset
function assetTrades(cfgs, a15, fund, oi) {
  const daily = FL.dailyBuckets(a15), out = new Map(), start = a15.t[0] + WARM_DAYS * DAY;
  for (const [tf, k] of Object.entries(TFS)) {
    const mine = cfgs.filter((c) => c.tf === tf);
    if (!mine.length) continue;
    const d = FL.aggregate(a15, k), n = d.t.length;
    if (n < 300) continue;
    const step = k * FL.M15;
    if (fund && fund.t && fund.t.length) d._fund = E.prepare(d, fund.t, fund.r, String(k * 15)).fundBar;
    const F = features(d, step, oi, fund);
    const elig = new Uint8Array(n);
    for (let i = 0; i < n; i++) { const kd = Math.floor((d.t[i] + step) / DAY) - daily.day0; if (d.t[i] >= start && kd >= 0 && kd < daily.nd && daily.bucket[kd] <= 2) elig[i] = 1; }
    const first = elig.indexOf(1);
    if (first < 0) continue;
    const priceSig = new Map();
    for (const c of mine) {
      let sg;
      if (c.kind === 'flow') {
        const fam = FAMILIES[c.family], le = new Uint8Array(n), se = new Uint8Array(n);
        for (let i = first; i < n; i++) { if (!elig[i]) continue; const s = fam.sig(d, F, c.params, i); if (s > 0) le[i] = 1; else if (s < 0) se[i] = 1; }
        sg = { longEntry: le, shortEntry: se, longExit: new Uint8Array(n), shortExit: new Uint8Array(n) };
      } else {
        if (!priceSig.has(c.family)) { const st = L.ruleOf(c.family), p = E.paramsWithDefaults(st, c.params); priceSig.set(c.family, E.normalizeSignals(st.signals(d, p, E.ta), n)); }
        const base = priceSig.get(c.family), masks = [{ long: elig, short: elig }];
        if (c.confirm !== 'none') masks.push(confirmMask(d, F, c.confirm));
        sg = L.maskedSignals(base, n, masks);
      }
      const x = EXITS[c.exit];
      const st = Object.assign(L.grossSettings(x, d), { maxBars: x.mb || 0 });
      const bt = E.backtest(d, sg, st, { from: Math.max(0, first - 1), to: n - 1, fundBar: d._fund, equity: false });
      const rows = [];
      for (const t of bt.trades) {
        if (t.reason === 'end') continue;
        const kd = Math.floor(t.et / DAY) - daily.day0, b = kd >= 0 && kd < daily.nd ? daily.bucket[kd] : 3, notional = t.qty * t.ep;
        rows.push(t.et, t.xt, t.dir, t.ep, t.xp, notional > 0 ? t.fund / notional * 1e4 : 0, b);
      }
      if (rows.length) out.set(c.idx, Float64Array.from(rows));
    }
  }
  return out;
}
const ROW = 7;   // et, xt, dir, ep, xp, fundBp, bucket

function dailyCloses(a15) {
  const day0 = Math.floor(a15.t[0] / DAY), nd = Math.floor(a15.t[a15.t.length - 1] / DAY) - day0 + 1, close = new Float64Array(nd).fill(NaN);
  for (let i = 0; i < a15.t.length; i++) close[Math.floor(a15.t[i] / DAY) - day0] = a15.c[i];
  for (let k = 1; k < nd; k++) if (!Number.isFinite(close[k])) close[k] = close[k - 1];
  return { day0, close };
}

// ------------------------------------------------------------------------------------------ worker
if (!isMainThread && workerData && workerData.flow) {
  const { work, assets } = workerData, cfgs = configs().map((c, i) => Object.assign(c, { idx: i }));
  const res = [], transfer = [];
  for (const a of assets) {
    const t0 = Date.now();
    const a15 = FL.loadAsset(path.join(work, 'cache'), a.symbol);
    if (!a15) { res.push({ symbol: a.symbol, missing: true }); continue; }
    const fund = FL.readJson(path.join(work, 'funding', FL.seriesFile(a.pair, 'funding')));
    const oi = FL.readJson(path.join(work, 'funding', FL.seriesFile(a.pair, 'oi1h')));
    const tr = assetTrades(cfgs, a15, fund, oi), dc = dailyCloses(a15), daily = FL.dailyBuckets(a15);
    const trades = {};
    for (const [ci, arr] of tr) { trades[ci] = arr; transfer.push(arr.buffer); }
    transfer.push(dc.close.buffer);
    res.push({ symbol: a.symbol, day0: dc.day0, close: dc.close, trades, first: a15.t[0], last: a15.t[a15.t.length - 1], tradeDays: a15.haveTrades,
      bookDays: a15.haveBook, oiPoints: oi && oi.t ? oi.t.length : 0, fundPoints: fund && fund.t ? fund.t.length : 0,
      bucketA_C: Array.from(daily.bucket).filter((b) => b <= 2).length, seconds: (Date.now() - t0) / 1000 });
  }
  parentPort.postMessage(res, transfer);
}

// ------------------------------------------------------------------------------------------ exam
function lowerBound(a, x) { let lo = 0, hi = a.length; while (lo < hi) { const m = (lo + hi) >> 1; if (a[m] < x) lo = m + 1; else hi = m; } return lo; }
function mulberry(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

/* per (config, asset): sorted entry / exit times and prefix sums of net bp, net², cost → window statistics in O(log n) */
function series(arr) {
  const n = arr.length / ROW, et = new Float64Array(n), xt = new Float64Array(n), net = new Float64Array(n), cost = new Float64Array(n);
  const s1 = new Float64Array(n + 1), s2 = new Float64Array(n + 1), sc = new Float64Array(n + 1);
  for (let k = 0; k < n; k++) {
    const o = k * ROW, tr = [arr[o], arr[o + 1], arr[o + 2], arr[o + 3], arr[o + 4], arr[o + 5], arr[o + 6]];
    et[k] = tr[0]; xt[k] = tr[1]; cost[k] = L.costBp(tr[6]); net[k] = L.grossBp(tr) - cost[k];
    s1[k + 1] = s1[k] + net[k]; s2[k + 1] = s2[k] + net[k] * net[k]; sc[k + 1] = sc[k] + cost[k];
  }
  return { n, et, xt, net, cost, s1, s2, sc, arr };
}

function windowStat(s, T, Ld) {
  const lo = lowerBound(s.et, T - Ld * DAY), hi = lowerBound(s.xt, T);
  const n = hi - lo;
  if (n <= 0) return null;
  const sum = s.s1[hi] - s.s1[lo], sq = s.s2[hi] - s.s2[lo], sc = s.sc[hi] - s.sc[lo];
  const mean = sum / n, v = n > 1 ? (sq - n * mean * mean) / (n - 1) : 0;
  return { lo, hi, n, sum, mean, t: v > 0 ? mean / Math.sqrt(v) * Math.sqrt(n) : 0, mean15: (sum - 0.5 * sc) / n };
}

function passes(s, w, T, Ld, nmin, tmin) {
  if (!w || w.n < nmin || w.t < tmin || w.mean15 <= 0) return false;
  const lo3 = Math.max(w.lo, lowerBound(s.et, T - Ld * DAY / 3));
  if (w.hi - lo3 >= 3 && s.s1[w.hi] - s.s1[lo3] < 0) return false;
  let cum = 0, peak = 0, dd = 0;
  for (let k = w.lo; k < w.hi; k++) { cum += s.net[k]; if (cum > peak) peak = cum; if (peak - cum > dd) dd = peak - cum; }
  return dd === 0 || w.sum / dd >= 1;
}

/* candidates of one (lookback, date), computed once and shared by every pool, scope and random seed:
   per asset the configurations with n ≥ nmin (t, passes), market-wide the pooled statistics */
const CAND = new Map();
function candidates(S, cfgs, nA, T, Ld) {
  const key = Ld + '|' + T;
  if (CAND.has(key)) return CAND.get(key);
  const nmin = NMIN[Ld], asset = Array.from({ length: nA }, () => []), market = [];
  for (let ci = 0; ci < cfgs.length; ci++) {
    let n = 0, sum = 0, sq = 0, sc = 0, recent = 0, nr = 0;
    const parts = [];
    for (let a = 0; a < nA; a++) {
      const s = S[ci][a];
      if (!s) continue;
      const w = windowStat(s, T, Ld);
      if (!w) continue;
      if (w.n >= nmin) asset[a].push({ ci, g: cfgs[ci].group, t: w.t, ok: w.t >= T_ASSET && passes(s, w, T, Ld, nmin, T_ASSET) });
      n += w.n; sum += w.sum; sq += s.s2[w.hi] - s.s2[w.lo]; sc += s.sc[w.hi] - s.sc[w.lo];
      const lo3 = Math.max(w.lo, lowerBound(s.et, T - Ld * DAY / 3));
      recent += s.s1[w.hi] - s.s1[lo3]; nr += w.hi - lo3;
      parts.push([s, w]);
    }
    if (n < 4 * nmin) continue;
    const mean = sum / n, v = (sq - n * mean * mean) / Math.max(1, n - 1), t = v > 0 ? mean / Math.sqrt(v) * Math.sqrt(n) : 0;
    market.push({ ci, g: cfgs[ci].group, n, t, pre: t >= T_MARKET && (sum - 0.5 * sc) / n > 0 && (nr < 3 || recent >= 0), parts, dd: null });
  }
  for (const xs of asset) xs.sort((x, y) => y.t - x.t);
  market.sort((x, y) => y.t - x.t);
  const out = { asset, market };
  CAND.set(key, out);
  return out;
}

/* pooled drawdown check of a market-wide candidate (by exit time): sum ÷ max drawdown ≥ 1 */
function marketDD(r) {
  if (r.dd !== null) return r.dd;
  const ev = [];
  for (const [s, w] of r.parts) for (let k = w.lo; k < w.hi; k++) ev.push([s.xt[k], s.net[k]]);
  ev.sort((x, y) => x[0] - y[0]);
  let cum = 0, peak = 0, dd = 0;
  for (const [, x] of ev) { cum += x; if (cum > peak) peak = cum; if (peak - cum > dd) dd = peak - cum; }
  r.dd = dd === 0 || cum / dd >= 1;
  return r.dd;
}

/* the weekly selections of one variant (or one random base seed): [[T, cfgIdx, assetIdx], …] */
function select(S, cfgs, nA, dates, Ld, pool, scope, rnd) {
  const picks = [];
  for (const T of dates) {
    const C = candidates(S, cfgs, nA, T, Ld);
    if (scope === 'asset') {
      for (let a = 0; a < nA; a++) {
        const xs = C.asset[a];
        if (rnd) {
          if (!rnd.assets.has(T + ':' + a)) continue;
          const pool2 = xs.filter((x) => x.g <= pool);
          if (pool2.length) picks.push([T, pool2[Math.floor(rnd.r() * pool2.length)].ci, a]);
        } else {
          const best = xs.find((x) => x.g <= pool && x.ok);
          if (best) picks.push([T, best.ci, a]);
        }
      }
    } else {
      const rows = C.market.filter((r) => r.g <= pool);
      let chosen = [];
      if (rnd) {
        const want = rnd.dates ? rnd.dates.get(T) || 0 : 0, pool2 = rows.slice();
        for (let k = 0; k < want && pool2.length; k++) chosen.push(pool2.splice(Math.floor(rnd.r() * pool2.length), 1)[0]);
      } else {
        for (const r of rows) { if (!r.pre || !marketDD(r)) continue; chosen.push(r); if (chosen.length >= MARKET_TOP) break; }
      }
      for (const r of chosen) for (let a = 0; a < nA; a++) if (S[r.ci][a]) picks.push([T, r.ci, a]);
    }
  }
  return picks;
}

/* the picks' trades in their week → the bot's limits → daily P&L (bp of capital) on the global day axis */
function account(picks, S, closes, day0, nd) {
  const rows = [];
  for (const [T, ci, a] of picks) {
    const s = S[ci][a];
    if (!s) continue;
    for (let k = lowerBound(s.et, T); k < s.n && s.et[k] < T + WEEK; k++) rows.push([s.et[k], s.xt[k], s.arr[k * ROW + 2], a, ci, k]);
  }
  const acc = L.portfolio(rows);
  const pnl = new Float64Array(nd), ent = new Uint16Array(nd), kept = [];
  for (const i of acc) {
    const [et, , , a, ci, k] = rows[i], s = S[ci][a], o = k * ROW;
    const tr = [s.arr[o], s.arr[o + 1], s.arr[o + 2], s.arr[o + 3], s.arr[o + 4], s.arr[o + 5], s.arr[o + 6]];
    const inc = L.mtm(tr, closes[a], day0, 1);
    for (let q = 0; q < inc.length; q += 2) { const dd = inc[q]; if (dd >= 0 && dd < nd) pnl[dd] += inc[q + 1] / L.MAX_OPEN; }
    const de = Math.floor(et / DAY) - day0;
    if (de >= 0 && de < nd) ent[de]++;
    kept.push([tr[0], tr[1], tr[2], a, ci, +tr[3].toPrecision(7), +tr[4].toPrecision(7), +s.net[k].toFixed(1), +s.cost[k].toFixed(1)]);
  }
  return { pnl, ent, trades: kept, raw: rows.length };
}

async function run(opt) {
  const t0 = Date.now(), work = opt.work, out = opt.out;
  const uni = JSON.parse(fs.readFileSync(path.join(work, 'universe.json'), 'utf8'));
  const cfgs = configs().map((c, i) => Object.assign(c, { idx: i }));
  const nw = Math.max(1, Math.min(+opt.workers || os.cpus().length, uni.assets.length));
  const parts = Array.from({ length: nw }, () => []);
  uni.assets.forEach((a, i) => parts[i % nw].push(a));
  const results = (await Promise.all(parts.map((assets) => new Promise((resolve, reject) => {
    const w = new Worker(__filename, { workerData: { flow: true, work, assets } });
    w.once('message', resolve); w.once('error', reject);
  })))).flat();
  const assets = results.filter((r) => !r.missing);
  const nA = assets.length;
  console.log(`assets with data ${nA}/${uni.assets.length}, configurations ${cfgs.length}, ${((Date.now() - t0) / 1000).toFixed(0)} s`);
  // global day axis
  const day0 = Math.min(...assets.map((r) => r.day0)), lastDay = Math.max(...assets.map((r) => r.day0 + r.close.length - 1)), nd = lastDay - day0 + 1;
  const closes = assets.map((r) => { const c = new Float64Array(nd).fill(NaN); c.set(r.close, r.day0 - day0); return c; });
  const S = cfgs.map((c) => assets.map((r) => (r.trades[c.idx] ? series(r.trades[c.idx]) : null)));
  // dates: Mondays from EXAM_START while the week is complete; forward = the latest Monday ≤ the last complete day + 1
  const endMs = (lastDay + 1) * DAY, dates = [];
  for (let T = EXAM_START; T + WEEK <= endMs; T += WEEK) dates.push(T);
  let fwd = EXAM_START; while (fwd + WEEK <= endMs) fwd += WEEK;
  const examDay0 = Math.floor(EXAM_START / DAY) - day0, examDays = Math.floor(endMs / DAY) - day0 - examDay0;
  const variants = [], fwdPicks = {};
  for (const scope of SCOPES) for (const Ld of LOOKBACKS) for (const g of POOLS) {
    const tv = Date.now(), id = `${scope}-${Ld}-G${g}`, picks = select(S, cfgs, nA, dates, Ld, g, scope, null);
    const acc = account(picks, S, closes, day0, nd);
    const pickedAssets = new Set(picks.map(([T, , a]) => T + ':' + a)), pickedDates = new Map();
    if (scope === 'market') { const per = new Map(); for (const [T, ci] of picks) { if (!per.has(T)) per.set(T, new Set()); per.get(T).add(ci); } for (const [T, set] of per) pickedDates.set(T, set.size); }
    const base = new Float64Array(nd), totals = [];
    for (let seed = 1; seed <= SEEDS; seed++) {
      const rp = select(S, cfgs, nA, dates, Ld, g, scope, { r: mulberry(seed * 7919 + g * 131 + Ld), assets: pickedAssets, dates: pickedDates });
      const ra = account(rp, S, closes, day0, nd);
      let tot = 0;
      for (let k = 0; k < nd; k++) { base[k] += ra.pnl[k] / SEEDS; if (k >= examDay0) tot += ra.pnl[k]; }
      totals.push(+tot.toFixed(2));
    }
    const fp = select(S, cfgs, nA, [fwd], Ld, g, scope, null);
    fwdPicks[id] = fp.map(([, ci, a]) => ({ cfg: cfgs[ci].id, asset: assets[a].symbol }));
    const per = (arr) => Array.from(arr.slice(examDay0, examDay0 + examDays), (x) => +x.toFixed(3));
    variants.push({ id, scope, lookback: Ld, pool: g, primary: id === PRIMARY, pnl: per(acc.pnl), ent: Array.from(acc.ent.slice(examDay0, examDay0 + examDays)),
      base: per(base), base_totals: totals, picks: picks.length, raw: acc.raw, trades: acc.trades.filter((r) => r[0] >= EXAM_START) });
    console.log(`${id}: picks ${picks.length}, trades ${acc.trades.length}, total ${acc.pnl.slice(examDay0).reduce((x, y) => x + y, 0).toFixed(1)} bp vs base ${base.slice(examDay0).reduce((x, y) => x + y, 0).toFixed(1)} (${((Date.now() - tv) / 1000).toFixed(1)} s)`);
  }
  // every configuration over the exam period, all assets (entries after EXAM_START)
  const cfgRows = cfgs.map((c, ci) => {
    let n = 0, sum = 0, sq = 0, sc = 0, assetsN = 0;
    for (let a = 0; a < nA; a++) {
      const s = S[ci][a];
      if (!s) continue;
      const lo = lowerBound(s.et, EXAM_START);
      if (lo < s.n) assetsN++;
      for (let k = lo; k < s.n; k++) { n++; sum += s.net[k]; sq += s.net[k] ** 2; sc += s.cost[k]; }
    }
    const mean = n ? sum / n : 0, v = n > 1 ? (sq - n * mean * mean) / (n - 1) : 0;
    return { id: c.id, label: c.label, kind: c.kind, family: c.family, tf: c.tf, params: c.params, exit: c.exit, confirm: c.confirm || null, group: c.group,
      n, assets: assetsN, mean: +mean.toFixed(1), t: v > 0 ? +(mean / Math.sqrt(v) * Math.sqrt(n)).toFixed(2) : 0, cost: n ? +(sc / n).toFixed(1) : 0 };
  });
  fs.mkdirSync(out, { recursive: true });
  const doc = { created: Date.now(), exam_start: EXAM_START, forward_date: fwd, dates, day_axis: { day0: day0 + examDay0, days: examDays },
    groups: GROUPS, lookbacks: LOOKBACKS, pools: POOLS, scopes: SCOPES, primary: PRIMARY, seeds: SEEDS,
    assets: assets.map((r) => ({ symbol: r.symbol, first: r.first, last: r.last, trade_days: r.tradeDays, book_days: r.bookDays, oi_points: r.oiPoints,
      fund_points: r.fundPoints, liquid_days: r.bucketA_C, seconds: r.seconds })),
    missing: results.filter((r) => r.missing).map((r) => r.symbol), configs: cfgRows, variants, forward: fwdPicks,
    seconds: (Date.now() - t0) / 1000 };
  fs.writeFileSync(path.join(out, 'exam.json'), JSON.stringify(doc));
  console.log(`done in ${doc.seconds.toFixed(0)} s`);
}

/* everything the protocol registers (research/flow/protocol.json) */
function spec() {
  return { configs: configs().map(({ id, kind, family, tf, params, exit, confirm, group }) => ({ id, kind, family, tf, params, exit, confirm: confirm || null, group })),
    exits: EXITS, exam_start: EXAM_START, lookbacks: LOOKBACKS, nmin: NMIN, pools: POOLS, groups: GROUPS, scopes: SCOPES, seeds: SEEDS,
    market_top: MARKET_TOP, t_asset: T_ASSET, t_market: T_MARKET, warm_days: WARM_DAYS, primary: PRIMARY,
    costs: { fee_bp: L.FEE_BP, slip_bp: L.SLIP_BP, buckets_usd: [50e6, 10e6, 2e6], entries: 'bucket A–C known the day before' },
    portfolio: { max_open: L.MAX_OPEN, max_side: L.MAX_SIDE, notional: '1/80 each', one_per_asset: true },
    selection: 'n ≥ nmin(L); t of net bp ≥ 1.5 per asset / ≥ 2 market-wide; mean net > 0 at 1.5× costs; last third of the window ≥ 0 when ≥ 3 trades there; sum ÷ max drawdown ≥ 1 (per asset: its trades; market: pooled by exit time); per asset the highest t, market-wide the 3 highest; traded the next 7 days',
    base: 'per seed a random configuration of the same pool with n ≥ nmin (market: ≥ 4·nmin) in the same window, for the same (date, asset) pairs (market: the same number of configurations on the same dates)' };
}

function main() {
  const a = {}, argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i++) if (argv[i].startsWith('--')) { const k = argv[i].slice(2); a[k] = argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[++i] : true; }
  if (a.list) { process.stdout.write(JSON.stringify(configs())); return; }
  if (a.spec) { process.stdout.write(JSON.stringify(spec())); return; }
  run(a).then(() => process.exit(0), (e) => { console.error(e.stack || e.message); process.exit(1); });
}

if (isMainThread && require.main === module) main();
module.exports = { assetTrades, account, configs, FAMILIES, EXITS, LOOKBACKS, NMIN, POOLS, SCOPES, EXAM_START, PRIMARY, features, windowStat, passes, select, series };

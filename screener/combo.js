/* Combinations for the search: one engine rule + entry filters, without changing the engine.
 *
 * Owner, 29.11.2026: «учитываются ли в переборе разные комбинации индикаторов одновременно, допустим
 * добавлять к стратегии заходы только по трендам». Until now the universe screen tried every rule
 * bare – only 3 of 10 rules had any trend filter – while the live bot already has entry genes
 * (families/base.py `_apply_genes`, context.py `entry_filter`). This module adds them to the search.
 *
 * Filters only REMOVE entries; exits and stops stay the rule's own, exactly as in the bot.
 *
 *   twins of the bot's genes (same formulas, bar for bar – tests/test_combo.py):
 *     htf      0 | EMA length   trade with the trend only: long when close > EMA and the EMA rose over
 *                               24 bars, short mirrored          (bot: htf_trend=1, htf_len)
 *     vol      0 | 1 | 2        1 = only when ATR% > its 500-bar median, 2 = only when ≤ (bot: vol_regime)
 *     session  0..4             entries only while Asia / Europe / US / Europe-or-US is open (bot: session)
 *     weekend  0 | 1            1 = no entries on Saturday/Sunday UTC (bot: no_weekend)
 *     event    0 | 1 | 2        no entries ±2 h / ±12 h around US CPI, jobs, Fed (bot: event_guard)
 *     side     0 | 1 | 2        both / long only / short only (bot: the sleeve's `sides`)
 *   lab only until the bot gets them (`needsBot`):
 *     adx      0 | 1 | 2        1 = trend (ADX 14 ≥ 25), 2 = range (ADX 14 < 20)
 *     btc      0 | EMA length   alts long only while BTC closes above its EMA, short only below
 *
 * Indicators here are written like the bot's pandas code (ewm adjust=False with min_periods, Wilder
 * ATR from the first bar, rolling median with min_periods), not like the engine's TradingView-style
 * seeding: a filter must remove the same entries in the lab as in the bot.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const VOL_WINDOW = 500, VOL_MIN = 100, ATR_LEN = 14, HTF_SLOPE = 24;
const ADX_LEN = 14, ADX_TREND = 25, ADX_RANGE = 20;
const MARKETS = [   // context.py MARKETS – regular hours, local time, Monday–Friday
  { tz: 'Asia/Tokyo', open: 9 * 60, close: 15 * 60 + 30, region: 'asia' },
  { tz: 'Asia/Hong_Kong', open: 9 * 60 + 30, close: 16 * 60, region: 'asia' },
  { tz: 'Europe/Berlin', open: 9 * 60, close: 17 * 60 + 30, region: 'europe' },
  { tz: 'Europe/London', open: 8 * 60, close: 16 * 60 + 30, region: 'europe' },
  { tz: 'America/New_York', open: 9 * 60 + 30, close: 16 * 60, region: 'us' },
];
const REGIONS = { 1: ['asia'], 2: ['europe'], 3: ['us'], 4: ['europe', 'us'] };
const GUARD_HOURS = { 1: 2, 2: 12 };
const OFF = { htf: 0, vol: 0, session: 0, weekend: 0, event: 0, side: 0, adx: 0, btc: 0 };
const BOT_GENES = ['htf', 'vol', 'session', 'weekend', 'event', 'side'];

// ------------------------------------------------------------- pandas-style indicators
function ewm(x, alpha, minPeriods) {        // Series.ewm(alpha, adjust=False, min_periods).mean()
  const n = x.length, out = new Float64Array(n).fill(NaN);
  let y = NaN, cnt = 0;
  for (let i = 0; i < n; i++) {
    const v = x[i];
    if (Number.isFinite(v)) { y = Number.isFinite(y) ? alpha * v + (1 - alpha) * y : v; cnt++; }
    if (cnt >= minPeriods && Number.isFinite(y)) out[i] = y;
  }
  return out;
}
const ema = (x, n) => ewm(x, 2 / (n + 1), n);
const rma = (x, n) => ewm(x, 1 / n, n);

function trueRange(d) {
  const n = d.c.length, tr = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const hl = d.h[i] - d.l[i];
    tr[i] = i === 0 ? hl : Math.max(hl, Math.abs(d.h[i] - d.c[i - 1]), Math.abs(d.l[i] - d.c[i - 1]));
  }
  return tr;
}

function rollingMedian(x, w, minPeriods) {  // Series.rolling(w, min_periods).median(), NaN skipped
  const n = x.length, out = new Float64Array(n).fill(NaN), win = [];
  const ins = (v) => { let lo = 0, hi = win.length; while (lo < hi) { const m = (lo + hi) >> 1; if (win[m] < v) lo = m + 1; else hi = m; } win.splice(lo, 0, v); };
  const del = (v) => { let lo = 0, hi = win.length; while (lo < hi) { const m = (lo + hi) >> 1; if (win[m] < v) lo = m + 1; else hi = m; } win.splice(lo, 1); };
  for (let i = 0; i < n; i++) {
    if (Number.isFinite(x[i])) ins(x[i]);
    if (i >= w && Number.isFinite(x[i - w])) del(x[i - w]);
    const k = win.length;
    if (k >= minPeriods) out[i] = k % 2 ? win[(k - 1) >> 1] : (win[k / 2 - 1] + win[k / 2]) / 2;
  }
  return out;
}

function adx(d, n) {                         // indicators.adx (pandas)
  const N = d.c.length, pdm = new Float64Array(N), mdm = new Float64Array(N);
  for (let i = 1; i < N; i++) {
    const up = d.h[i] - d.h[i - 1], dn = d.l[i - 1] - d.l[i];
    pdm[i] = up > dn && up > 0 ? up : 0;
    mdm[i] = dn > up && dn > 0 ? dn : 0;
  }
  const trn = rma(trueRange(d), n), p = rma(pdm, n), m = rma(mdm, n), dx = new Float64Array(N);
  for (let i = 0; i < N; i++) {
    const pl = 100 * p[i] / trn[i], mi = 100 * m[i] / trn[i], s = pl + mi;
    const v = 100 * Math.abs(pl - mi) / (s === 0 ? NaN : s);
    dx[i] = Number.isFinite(v) ? v : 0;        // dx.fillna(0)
  }
  return rma(dx, n);
}

// ------------------------------------------------------------- time context
const offCache = new Map(), formatters = new Map();
function tzOffsetMin(tz, ms) {               // minutes local − UTC, cached per UTC hour
  const key = tz + '|' + Math.floor(ms / 3600000);
  let v = offCache.get(key);
  if (v === undefined) {
    let f = formatters.get(tz);
    if (!f) {
      f = new Intl.DateTimeFormat('en-US', { timeZone: tz, hourCycle: 'h23', year: 'numeric', month: '2-digit',
        day: '2-digit', hour: '2-digit', minute: '2-digit' });
      formatters.set(tz, f);
    }
    const p = Object.fromEntries(f.formatToParts(new Date(Math.floor(ms / 3600000) * 3600000)).map((x) => [x.type, x.value]));
    const local = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute);
    v = Math.round((local - Math.floor(ms / 3600000) * 3600000) / 60000);
    offCache.set(key, v);
  }
  return v;
}

function stepMs(t) {                         // decision_times: the median spacing of the candles
  const n = t.length;
  if (n < 3) return 3600000;
  const df = [];
  for (let i = 1; i < n; i++) df.push(t[i] - t[i - 1]);
  df.sort((a, b) => a - b);
  const k = df.length, med = k % 2 ? df[(k - 1) >> 1] : (df[k / 2 - 1] + df[k / 2]) / 2;
  return med > 0 ? med : 3600000;
}

let EVENTS = null;
function eventTimes() {                      // data/macro_events.json → UTC ms, sorted
  if (EVENTS) return EVENTS;
  const f = path.join(__dirname, '..', 'src', 'aitrader', 'data', 'macro_events.json');
  const doc = JSON.parse(fs.readFileSync(f, 'utf8')), tz = doc.tz || 'America/New_York';
  EVENTS = doc.events.map((e) => {
    const [Y, M, D] = e.date.split('-').map(Number), [h, mi] = e.time.split(':').map(Number);
    const local = Date.UTC(Y, M - 1, D, h, mi);
    let utc = local - tzOffsetMin(tz, local) * 60000;
    utc = local - tzOffsetMin(tz, utc) * 60000;
    return utc;
  }).sort((a, b) => a - b);
  return EVENTS;
}

// ------------------------------------------------------------- masks
function sessionMask(t, session) {
  const step = stepMs(t), regions = REGIONS[session], out = new Uint8Array(t.length);
  for (let i = 0; i < t.length; i++) {
    const at = t[i] + step;
    for (const m of MARKETS) {
      if (!regions.includes(m.region)) continue;
      const loc = new Date(at + tzOffsetMin(m.tz, at) * 60000);
      const wd = loc.getUTCDay(), mins = loc.getUTCHours() * 60 + loc.getUTCMinutes();
      if (wd >= 1 && wd <= 5 && mins >= m.open && mins < m.close) { out[i] = 1; break; }
    }
  }
  return out;
}

function weekdayMask(t) {
  const step = stepMs(t), out = new Uint8Array(t.length);
  for (let i = 0; i < t.length; i++) { const wd = new Date(t[i] + step).getUTCDay(); out[i] = wd >= 1 && wd <= 5 ? 1 : 0; }
  return out;
}

function eventMask(t, guard) {               // 1 = allowed (no event within ±hours, inclusive)
  const ev = eventTimes(), step = stepMs(t), lim = GUARD_HOURS[guard] * 3600000, out = new Uint8Array(t.length);
  for (let i = 0; i < t.length; i++) {
    const at = t[i] + step;
    let lo = 0, hi = ev.length;
    while (lo < hi) { const m = (lo + hi) >> 1; if (ev[m] < at) lo = m + 1; else hi = m; }
    const a = Math.abs(at - ev[Math.max(0, lo - 1)]), b = Math.abs(ev[Math.min(ev.length - 1, lo)] - at);
    out[i] = Math.min(a, b) <= lim ? 0 : 1;
  }
  return out;
}

const ids = new WeakMap();
let nextId = 1;
function seriesId(x) { if (!x) return 0; if (!ids.has(x)) ids.set(x, nextId++); return ids.get(x); }

function cached(d, key, make) {
  if (!d._combo) Object.defineProperty(d, '_combo', { value: new Map(), enumerable: false });
  if (!d._combo.has(key)) d._combo.set(key, make());
  return d._combo.get(key);
}

/* Allowed entries for one filter set on one series: { long, short } as Uint8Array (1 = allowed).
   `ctx.btc` is BTC's series on the same timeframe ({t, c}); without it the btc filter allows nothing. */
function entryMasks(d, f, ctx) {
  f = Object.assign({}, OFF, f || {});
  const n = d.c.length, L = new Uint8Array(n).fill(1), S = new Uint8Array(n).fill(1);
  const and = (a, m) => { for (let i = 0; i < n; i++) if (!m[i]) a[i] = 0; };
  if (f.htf > 0) {
    const m = cached(d, 'htf' + f.htf, () => {
      const e = ema(d.c, f.htf), up = new Uint8Array(n), dn = new Uint8Array(n);
      for (let i = HTF_SLOPE; i < n; i++) {
        up[i] = d.c[i] > e[i] && e[i] > e[i - HTF_SLOPE] ? 1 : 0;
        dn[i] = d.c[i] < e[i] && e[i] < e[i - HTF_SLOPE] ? 1 : 0;
      }
      return { up, dn };
    });
    and(L, m.up); and(S, m.dn);
  }
  if (f.vol) {
    const m = cached(d, 'vol' + f.vol, () => {
      const atr = rma(trueRange(d), ATR_LEN), pct = new Float64Array(n);
      for (let i = 0; i < n; i++) pct[i] = atr[i] / d.c[i];
      const med = cached(d, 'volmed', () => rollingMedian(pct, VOL_WINDOW, VOL_MIN)), ok = new Uint8Array(n);
      for (let i = 0; i < n; i++) ok[i] = f.vol === 1 ? (pct[i] > med[i] ? 1 : 0) : (pct[i] <= med[i] ? 1 : 0);
      return ok;
    });
    and(L, m); and(S, m);
  }
  if (f.session) { const m = cached(d, 'ses' + f.session, () => sessionMask(d.t, f.session)); and(L, m); and(S, m); }
  if (f.weekend) { const m = cached(d, 'wkd', () => weekdayMask(d.t)); and(L, m); and(S, m); }
  if (f.event) { const m = cached(d, 'evt' + f.event, () => eventMask(d.t, f.event)); and(L, m); and(S, m); }
  if (f.side === 1) S.fill(0);
  if (f.side === 2) L.fill(0);
  if (f.adx) {
    const m = cached(d, 'adx' + f.adx, () => {
      const a = adx(d, ADX_LEN), ok = new Uint8Array(n);
      for (let i = 0; i < n; i++) ok[i] = f.adx === 1 ? (a[i] >= ADX_TREND ? 1 : 0) : (a[i] < ADX_RANGE ? 1 : 0);
      return ok;
    });
    and(L, m); and(S, m);
  }
  if (f.btc > 0) {
    const b = ctx && ctx.btc;
    const m = cached(d, 'btc' + f.btc + '|' + seriesId(b), () => {
      const up = new Uint8Array(n), dn = new Uint8Array(n);
      if (!b) return { up, dn };
      const e = ema(b.c, f.btc);
      let j = -1;
      for (let i = 0; i < n; i++) {       // BTC's candle with the same open time, or the last before it
        while (j + 1 < b.t.length && b.t[j + 1] <= d.t[i]) j++;
        if (j < 0 || !Number.isFinite(e[j])) continue;
        up[i] = b.c[j] > e[j] ? 1 : 0;
        dn[i] = b.c[j] < e[j] ? 1 : 0;
      }
      return { up, dn };
    });
    and(L, m.up); and(S, m.dn);
  }
  return { long: L, short: S };
}

/* The engine rule with filters: an object the engine's run/evaluate accept like a built-in rule. */
function wrap(strat, filters, ctx) {
  const f = Object.assign({}, OFF, filters || {});
  if (!active(f)) return strat;
  return {
    id: strat.id, name: strat.name, params: strat.params, valid: strat.valid, filters: f,
    signals(d, p, ta) {
      const s = strat.signals(d, p, ta), n = d.c.length, m = entryMasks(d, f, ctx);
      for (const [k, mk] of [['longEntry', m.long], ['shortEntry', m.short]]) {
        if (!s[k] || s[k].length !== n) continue;
        const a = Uint8Array.from(s[k]);
        for (let i = 0; i < n; i++) if (!mk[i]) a[i] = 0;
        s[k] = a;
      }
      return s;
    },
  };
}

const active = (f) => Object.keys(OFF).some((k) => f && +f[k]);
const needsBot = (f) => !!(f && (+f.adx || +f.btc));

/* Filters → the bot's family parameters and sleeve sides (only the twins; `needsBot` ones have no
   bot counterpart yet and must not be traded). */
function toBot(f) {
  f = Object.assign({}, OFF, f || {});
  return {
    params: { htf_trend: f.htf > 0 ? 1 : 0, htf_len: f.htf > 0 ? f.htf : 200, vol_regime: f.vol, session: f.session,
      no_weekend: f.weekend, event_guard: f.event },
    sides: f.side === 1 ? ['long'] : f.side === 2 ? ['short'] : ['long', 'short'],
    needs_bot: needsBot(f),
  };
}

function label(f) {
  f = Object.assign({}, OFF, f || {});
  const p = [];
  if (f.htf) p.push(`тренд EMA ${f.htf}`);
  if (f.vol) p.push(f.vol === 1 ? 'высокая волатильность' : 'низкая волатильность');
  if (f.session) p.push({ 1: 'Азия', 2: 'Европа', 3: 'США', 4: 'Европа/США' }[f.session]);
  if (f.weekend) p.push('без выходных');
  if (f.event) p.push(f.event === 1 ? 'без новостей ±2 ч' : 'без новостей ±12 ч');
  if (f.side) p.push(f.side === 1 ? 'только лонг' : 'только шорт');
  if (f.adx) p.push(f.adx === 1 ? 'тренд ADX' : 'флэт ADX');
  if (f.btc) p.push(`режим BTC EMA ${f.btc}`);
  return p.join(' + ');
}

module.exports = { OFF, BOT_GENES, entryMasks, wrap, toBot, label, active, needsBot, ema, rma, adx, rollingMedian, trueRange,
  sessionMask, weekdayMask, eventMask, eventTimes, tzOffsetMin };

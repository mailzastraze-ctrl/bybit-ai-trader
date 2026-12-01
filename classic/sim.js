// «Классика» (owner, 01.12.2026: «доработай мой проект … он тупо не находит прибыльных алгоритмов»).
//
// Known trading rules – each written down once, with its own numbers, no search over thousands of
// variants – on the longest history we can get (gold since 2003 from Dukascopy, every Bybit asset
// since its listing), with Bybit's costs. A rule passes on an asset when it made money after costs,
// in EACH quarter of the history, and with its two neighbouring parameter sets too, without a drop
// deeper than MAX_DD. Plain units only: % a year, worst drop %, USDT on 10 000. On random charts these
// checks pass about 4 rule × asset pairs in 100 (LUCK_PASS): a pass is a candidate, not a proof.
//
//   node classic/sim.js --data work/classic/series --out work/classic/result.json [--funding work/classic/funding.json]
'use strict';
const fs = require('fs');
const path = require('path');

const HOUR = 3600e3, DAY = 24 * HOUR;
const COST = { fee: 0.00055, slip: 0.0002 };   // Bybit taker per side + slippage per side
const START = 10000;
const MAX_DD = 30;                             // % – deeper than this does not pass
const LUCK_PASS = 4;                           // % of pairs that pass on random charts (tests/test_classic.py)
const RISK = 0.005;                            // 0.5 % of equity per trade at the stop (as the owner's example)

// ---------------------------------------------------------------- indicators
function atr(b, n) {           // Wilder
  const out = new Float64Array(b.c.length).fill(NaN);
  let a = NaN;
  for (let i = 1; i < b.c.length; i++) {
    const tr = Math.max(b.h[i] - b.l[i], Math.abs(b.h[i] - b.c[i - 1]), Math.abs(b.l[i] - b.c[i - 1]));
    if (i < n) { a = isNaN(a) ? tr : a + tr; if (i === n - 1) a /= n; continue; }
    a = (a * (n - 1) + tr) / n;
    out[i] = a;
  }
  return out;
}
function sma(x, n) {
  const out = new Float64Array(x.length).fill(NaN);
  let s = 0;
  for (let i = 0; i < x.length; i++) { s += x[i]; if (i >= n) s -= x[i - n]; if (i >= n - 1) out[i] = s / n; }
  return out;
}
function rsi(x, n) {
  const out = new Float64Array(x.length).fill(NaN);
  let up = 0, dn = 0;
  for (let i = 1; i < x.length; i++) {
    const d = x[i] - x[i - 1], u = Math.max(d, 0), w = Math.max(-d, 0);
    if (i <= n) { up += u; dn += w; if (i === n) { up /= n; dn /= n; out[i] = dn === 0 ? 100 : 100 - 100 / (1 + up / dn); } continue; }
    up = (up * (n - 1) + u) / n; dn = (dn * (n - 1) + w) / n;
    out[i] = dn === 0 ? 100 : 100 - 100 / (1 + up / dn);
  }
  return out;
}
function rollMax(x, n) {       // max of x[i-n .. i-1] (closed bars before i)
  const out = new Float64Array(x.length).fill(NaN), q = [];
  for (let i = 0; i < x.length; i++) {
    if (i >= n) out[i] = x[q[0]];
    while (q.length && x[q[q.length - 1]] <= x[i]) q.pop();
    q.push(i);
    while (q[0] <= i - n) q.shift();
  }
  return out;
}
function rollMin(x, n) { const neg = Array.from(x, (v) => -v); return rollMax(neg, n).map((v) => -v); }

// 1h → 4h / 1d bars (UTC boundaries); a bar is kept only when complete enough (≥ half its hours)
function resample(b, hours) {
  const span = hours * HOUR, out = { t: [], o: [], h: [], l: [], c: [], n: [] };
  for (let i = 0; i < b.t.length; i++) {
    const k = Math.floor(b.t[i] / span) * span, j = out.t.length - 1;
    if (j >= 0 && out.t[j] === k) {
      out.h[j] = Math.max(out.h[j], b.h[i]); out.l[j] = Math.min(out.l[j], b.l[i]); out.c[j] = b.c[i]; out.n[j]++;
    } else { out.t.push(k); out.o.push(b.o[i]); out.h.push(b.h[i]); out.l.push(b.l[i]); out.c.push(b.c[i]); out.n.push(1); }
  }
  const keep = out.n.map((n) => n >= Math.max(1, hours / 4));   // gold/stocks: no weekend bars; a day with a few hours counts
  const f = (a) => a.filter((_, i) => keep[i]);
  return { t: f(out.t), o: f(out.o), h: f(out.h), l: f(out.l), c: f(out.c) };
}

// ---------------------------------------------------------------- one backtest
// sig(i) at the close of bar i (or at its open for stop orders, see `stopEntry`) → {long, short, exitLong, exitShort}
// Exits: initial stop sl·ATR, chandelier trail tr·ATR from the best closed price (moves when a bar closes),
// optional exit signal. Sizing: RISK of equity per 2 ATR (or the rule's own stop), capped at 1x.
function backtest(b, rule, p, fundPerHour, cost = COST, path = 'low-first') {
  const n = b.c.length, A = atr(b, p.atr || 14);
  const prep = rule.prepare(b, p);
  const barH = (b.t[1] - b.t[0]) / HOUR || 1;
  let eq = START, pos = 0, qty = 0, entry = 0, stop = NaN, best = 0, entryT = 0, entryEq = 0, fees = 0, fund = 0;
  const trades = [], curve = [];
  let peak = START, maxDD = 0;
  const open = (dir, px, i, a) => {
    const fill = px * (1 + dir * cost.slip);
    // every rule is sized the same way: RISK of equity at 2 ATR (or its own stop), never above 1x
    const dist = (rule.sl ? p.sl : 2) * a;
    let notional = eq;
    if (dist > 0) notional = Math.min(eq, eq * RISK / (dist / fill));
    if (!(notional > 0)) return;
    qty = notional / fill; entry = fill; pos = dir; entryT = b.t[i]; entryEq = eq;
    const fee = notional * cost.fee; eq -= fee; fees += fee;
    stop = rule.sl && dist > 0 ? fill - dir * dist : NaN; best = fill;
  };
  const close = (px, i, why) => {
    const fill = px * (1 - pos * cost.slip);
    const fee = qty * fill * cost.fee;
    eq += pos * qty * (fill - entry) - fee; fees += fee;
    trades.push({ t0: entryT, t1: b.t[i], dir: pos, ep: entry, xp: fill, why, pnl: eq - entryEq, pct: (eq - entryEq) / entryEq * 100 });
    pos = 0; qty = 0; stop = NaN;
  };
  let pendStop = null;   // {dir, level} for stop-entry rules, valid for one bar
  let stopFill = -1;     // the bar a stop order filled in: its own stop is tested along the bar's path
  for (let i = 1; i < n; i++) {
    // funding / holding cost over this bar
    if (pos !== 0 && fundPerHour) { const c = pos * qty * b.o[i] * fundPerHour * barH; eq -= c; fund += c; }
    // stop-entry orders placed at the previous close
    if (pos === 0 && pendStop) {
      const { dir, level } = pendStop;
      if (dir > 0 && b.h[i] >= level) { open(1, Math.max(b.o[i], level), i, A[i - 1]); stopFill = i; }
      else if (dir < 0 && b.l[i] <= level) { open(-1, Math.min(b.o[i], level), i, A[i - 1]); stopFill = i; }
    }
    pendStop = null;
    // market orders from the previous close's signal
    if (prep.pending) {
      const pd = prep.pending; prep.pending = null;
      if (pd.exit && pos !== 0) close(b.o[i], i, 'signal');
      if (pd.enter && pos === 0) open(pd.enter, b.o[i], i, A[i - 1]);
    }
    // stops within the bar (the stop set at the last close)
    if (pos !== 0 && !isNaN(stop)) {
      if (i === stopFill && path === 'ohlc') {
        // filled by a stop order inside this bar, StrategyQuant's path on bar data ("selected timeframe only"):
        // up bar O→L→H→C, down bar O→H→L→C – only what comes after the fill can hit the stop. Optimistic: on
        // random charts it earns ~+1.8 % a year more than the cautious path (tests/test_classic.py)
        const up = b.c[i] >= b.o[i];
        const after = pos > 0 ? (up ? b.c[i] : b.l[i]) : (up ? b.h[i] : b.c[i]);
        if (pos > 0 ? after <= stop : after >= stop) close(stop, i, 'stop');
      } else if (pos > 0 && b.l[i] <= stop) close(b.o[i] <= stop ? b.o[i] : stop, i, 'stop');
      else if (pos < 0 && b.h[i] >= stop) close(b.o[i] >= stop ? b.o[i] : stop, i, 'stop');
    }
    // at the close: trail on the closed bar, then the rule
    if (pos !== 0 && rule.tr && !isNaN(A[i])) {
      best = pos > 0 ? Math.max(best, b.h[i]) : Math.min(best, b.l[i]);
      const tr = best - pos * p.tr * A[i];
      stop = isNaN(stop) ? tr : pos > 0 ? Math.max(stop, tr) : Math.min(stop, tr);
    }
    const s = rule.signal(b, prep, i, p, pos);
    if (s) {
      if (s.stopEntry && pos === 0) pendStop = s.stopEntry;
      else if (s.exit || s.enter) prep.pending = { exit: !!s.exit && pos !== 0, enter: s.enter || 0 };
    }
    const mark = eq + (pos !== 0 ? pos * qty * (b.c[i] - entry) : 0);
    if (mark > peak) peak = mark;
    maxDD = Math.max(maxDD, (peak - mark) / peak * 100);
    curve.push([b.t[i], mark]);
    if (eq <= 0) break;
  }
  if (pos !== 0) close(b.c[n - 1], n - 1, 'end');
  return { trades, curve, eq, maxDD, fees, fund };
}

// ---------------------------------------------------------------- the rules (written once)
const RULES = {
  // The owner's StrategyQuant example (01.12.2026): while the last close is below the highest high of
  // N bars, a buy stop at that high, valid one bar; stop 2×ATR(20), trailing 4×ATR(20), no target.
  breakout_stop_long: {
    title: 'Пробой максимума N часов (стоп-ордер), только покупка', tf: 1, sl: true, tr: true, stop: true,
    base: { n: 200, sl: 2, tr: 4, atr: 20 }, around: [{ n: 150 }, { n: 250 }],
    prepare: (b, p) => ({ hi: rollMax(b.h, p.n) }),
    signal: (b, x, i, p, pos) => (pos === 0 && i + 1 < b.c.length && !isNaN(x.hi[i + 1]) && b.c[i] < x.hi[i + 1]
      ? { stopEntry: { dir: 1, level: x.hi[i + 1] } } : null),
  },
  breakout_stop_both: {
    title: 'Пробой максимума / минимума N часов (стоп-ордер), покупка и продажа', tf: 1, sl: true, tr: true, stop: true,
    base: { n: 200, sl: 2, tr: 4, atr: 20 }, around: [{ n: 150 }, { n: 250 }],
    prepare: (b, p) => ({ hi: rollMax(b.h, p.n), lo: rollMin(b.l, p.n) }),
    signal: (b, x, i, p, pos) => {
      if (pos !== 0 || i + 1 >= b.c.length || isNaN(x.hi[i + 1])) return null;
      const up = x.hi[i + 1] - b.c[i], dn = b.c[i] - x.lo[i + 1];   // the nearer level gets the order
      return up <= dn ? { stopEntry: { dir: 1, level: x.hi[i + 1] } } : { stopEntry: { dir: -1, level: x.lo[i + 1] } };
    },
  },
  // What the bot trades as `turtle` with the engine's exits (exit_mode 1): a close above the N-bar high → buy at
  // the next open; ATR(14) as in the bot; its exit channel (500-bar low) and time exit (max_hold 500 bars) included.
  breakout_close_long: {
    title: 'Закрытие выше максимума N часов, только покупка (как торгует бот)', tf: 1, sl: true, tr: true,
    base: { n: 200, sl: 2, tr: 4, atr: 14, hold: 500 }, around: [{ n: 150 }, { n: 250 }],
    prepare: (b, p) => ({ hi: rollMax(b.h, p.n), xlo: rollMin(b.l, 500), since: -1 }),
    signal: (b, x, i, p, pos) => {
      if (pos === 0) { x.since = -1; return b.c[i] > x.hi[i] ? { enter: 1 } : null; }
      if (x.since < 0) x.since = i;
      return b.c[i] < x.xlo[i] || i - x.since + 1 >= p.hold ? { exit: true } : null;
    },
  },
  turtle_4h: {
    title: 'Черепахи: пробой 55 свечей по 4 часа, выход по пробою 20 в обратную сторону', tf: 4, sl: true, tr: false,
    base: { n: 55, x: 20, sl: 2, atr: 20 }, around: [{ n: 40, x: 15 }, { n: 70, x: 25 }],
    prepare: (b, p) => ({ hi: rollMax(b.h, p.n), lo: rollMin(b.l, p.n), xhi: rollMax(b.h, p.x), xlo: rollMin(b.l, p.x) }),
    signal: (b, x, i, p, pos) => {
      if (pos > 0 && b.c[i] < x.xlo[i]) return { exit: true };
      if (pos < 0 && b.c[i] > x.xhi[i]) return { exit: true };
      if (pos === 0 && b.c[i] > x.hi[i]) return { enter: 1 };
      if (pos === 0 && b.c[i] < x.lo[i]) return { enter: -1 };
      return null;
    },
  },
  golden_cross_daily: {
    title: 'Средние 50 и 200 дней: покупка при пересечении вверх, выход при пересечении вниз', tf: 24, sl: false, tr: false,
    base: { f: 50, s: 200 }, around: [{ f: 40, s: 160 }, { f: 60, s: 240 }],
    prepare: (b, p) => ({ f: sma(b.c, p.f), s: sma(b.c, p.s) }),
    signal: (b, x, i, p, pos) => {
      if (isNaN(x.s[i])) return null;
      if (pos === 0 && x.f[i] > x.s[i]) return { enter: 1 };
      if (pos > 0 && x.f[i] < x.s[i]) return { exit: true };
      return null;
    },
  },
  above_ma_daily: {
    title: 'Держать, пока цена выше средней за 200 дней', tf: 24, sl: false, tr: false,
    base: { s: 200 }, around: [{ s: 150 }, { s: 250 }],
    prepare: (b, p) => ({ s: sma(b.c, p.s) }),
    signal: (b, x, i, p, pos) => {
      if (isNaN(x.s[i])) return null;
      if (pos === 0 && b.c[i] > x.s[i]) return { enter: 1 };
      if (pos > 0 && b.c[i] < x.s[i]) return { exit: true };
      return null;
    },
  },
  momentum_daily: {
    title: 'Держать, пока цена выше, чем 30 дней назад', tf: 24, sl: false, tr: false,
    base: { k: 30 }, around: [{ k: 20 }, { k: 60 }],
    prepare: () => ({}),
    signal: (b, x, i, p, pos) => {
      if (i < p.k) return null;
      const up = b.c[i] > b.c[i - p.k];
      if (pos === 0 && up) return { enter: 1 };
      if (pos > 0 && !up) return { exit: true };
      return null;
    },
  },
  rsi2_dip_daily: {
    title: 'Покупка просадки: RSI(2) ниже 10 при цене выше средней за 200 дней, выход выше средней за 5 дней', tf: 24, sl: false, tr: false,
    base: { lo: 10 }, around: [{ lo: 5 }, { lo: 15 }],
    prepare: (b) => ({ r: rsi(b.c, 2), s: sma(b.c, 200), f: sma(b.c, 5) }),
    signal: (b, x, i, p, pos) => {
      if (isNaN(x.s[i])) return null;
      if (pos === 0 && x.r[i] < p.lo && b.c[i] > x.s[i]) return { enter: 1 };
      if (pos > 0 && b.c[i] > x.f[i]) return { exit: true };
      return null;
    },
  },
};
const MIN_TRADES = { golden_cross_daily: 6, above_ma_daily: 10, momentum_daily: 15 };

// ---------------------------------------------------------------- figures in plain units
function figures(r, t0, t1) {
  const years = Math.max((t1 - t0) / (365.25 * DAY), 1e-9);
  const tr = r.trades, wins = tr.filter((x) => x.pnl > 0).length;
  return {
    years: +years.toFixed(1), trades: tr.length, per_year: +(tr.length / years).toFixed(1),
    final: Math.round(r.eq), profit: Math.round(r.eq - START),
    cagr: +((Math.pow(Math.max(r.eq, 1) / START, 1 / years) - 1) * 100).toFixed(2),
    max_dd: +r.maxDD.toFixed(1), win: tr.length ? +(wins / tr.length * 100).toFixed(0) : 0,
    ret_dd: r.maxDD > 0 ? +(((r.eq / START - 1) * 100) / r.maxDD).toFixed(2) : null,
    costs: Math.round(r.fees + r.fund),
  };
}
function hold(b) {             // buy & hold over the same bars, 1x, one round trip of costs
  let peak = b.c[0], dd = 0;
  for (const c of b.c) { peak = Math.max(peak, c); dd = Math.max(dd, (peak - c) / peak * 100); }
  const years = (b.t[b.t.length - 1] - b.t[0]) / (365.25 * DAY), k = b.c[b.c.length - 1] / b.o[0] * (1 - 2 * (COST.fee + COST.slip));
  return { cagr: +((Math.pow(k, 1 / years) - 1) * 100).toFixed(2), max_dd: +dd.toFixed(1), final: Math.round(START * k) };
}
function weekly(curve) {
  const out = [];
  let last = -Infinity;
  for (const [t, v] of curve) if (t - last >= 7 * DAY) { out.push([t, Math.round(v)]); last = t; }
  if (curve.length) out.push([curve[curve.length - 1][0], Math.round(curve[curve.length - 1][1])]);
  return out;
}

function evaluate(asset, b1h, fundPerHour) {
  const out = [];
  const cache = {};
  for (const [id, rule] of Object.entries(RULES)) {
    const b = cache[rule.tf] || (cache[rule.tf] = rule.tf === 1 ? b1h : resample(b1h, rule.tf));
    if (b.c.length < 300) continue;
    const t0 = b.t[0], t1 = b.t[b.t.length - 1], mid = t0 + (t1 - t0) / 2;
    const run = (pp, bb) => { const p = { ...rule.base, ...pp }; const r = backtest(bb, rule, p, fundPerHour); return { r, f: figures(r, bb.t[0], bb.t[bb.t.length - 1]) }; };
    const main = run({}, b);
    // the two halves of the history: the money made by the trades opened in each half (one run, warmed up)
    const half = (a, z) => { const tr = main.r.trades.filter((x) => x.t0 >= a && x.t0 < z); return { trades: tr.length, profit: Math.round(tr.reduce((s, x) => s + x.pnl, 0)) }; };
    const h1 = { f: half(t0, mid) }, h2 = { f: half(mid, t1 + 1) };
    const q = (t1 - t0) / 4, quarters = [0, 1, 2, 3].map((k) => half(t0 + k * q, k === 3 ? t1 + 1 : t0 + (k + 1) * q).profit);
    const nb = rule.around.map((q) => ({ params: q, ...run(q, b).f }));
    // stop-entry rules: the same run with StrategyQuant's bar path (shown beside, never used for the verdict)
    let ohlc = null;
    if (rule.stop) { const r2 = backtest(b, rule, { ...rule.base }, fundPerHour, COST, 'ohlc'); ohlc = figures(r2, b.t[0], b.t[b.t.length - 1]); }
    const cv = main.r.curve, k = cv.findIndex(([t]) => t >= t1 - 365.25 * DAY);
    const lyPct = k >= 0 && cv[k][1] > 0 ? +((cv[cv.length - 1][1] / cv[k][1] - 1) * 100).toFixed(1) : null;
    const minT = MIN_TRADES[id] || 30;
    const why = [];
    if (main.f.profit <= 0) why.push('в минусе после комиссий');
    // each quarter of the history in profit: on random charts without any pattern (tests/test_classic.py,
    // 320 rule × walk pairs) the checks below pass ~4 in 100; with halves instead of quarters, ~17 in 100
    const badQ = quarters.filter((x) => x <= 0).length;
    if (badQ) why.push(`в минусе ${badQ} из 4 четвертей истории`);
    const badNb = nb.filter((x) => x.profit <= 0).length;
    if (badNb) why.push(`соседние параметры в минусе (${badNb} из ${nb.length})`);
    if (main.f.max_dd > MAX_DD) why.push(`падение ${main.f.max_dd} % больше ${MAX_DD} %`);
    if (main.f.trades < minT) why.push(`мало сделок (${main.f.trades})`);
    out.push({
      id: `${asset.id}:${id}`, asset: asset.id, asset_name: asset.name, source: asset.source, rule: id, title: rule.title,
      params: rule.base, from: new Date(t0).toISOString().slice(0, 10), to: new Date(t1).toISOString().slice(0, 10),
      ...main.f, half1: h1.f, half2: h2.f, split: new Date(mid).toISOString().slice(0, 10), quarters, ohlc_path: ohlc,
      neighbours: nb.map((x) => ({ params: x.params, cagr: x.cagr, max_dd: x.max_dd, profit: x.profit })), last_year_pct: lyPct,
      hold: hold(b), funding_per_year_pct: fundPerHour ? +(fundPerHour * 24 * 365 * 100).toFixed(2) : 0,
      passed: why.length === 0, why, curve: weekly(main.r.curve),
      trades_list: main.r.trades.slice(-400).map((t) => [t.t0, t.t1, t.dir, +t.ep.toPrecision(7), +t.xp.toPrecision(7), +t.pct.toFixed(2), t.why]),
    });
  }
  return out;
}

function main() {
  const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
  const dir = arg('--data'), outFile = arg('--out');
  const funding = fs.existsSync(arg('--funding', '')) ? JSON.parse(fs.readFileSync(arg('--funding'), 'utf8')) : {};
  const assets = JSON.parse(fs.readFileSync(path.join(dir, 'assets.json'), 'utf8'));
  const results = [];
  let sq = null;
  for (const a of assets) {
    const f = path.join(dir, a.file);
    if (!fs.existsSync(f)) { console.log(`${a.id}: no data`); continue; }
    const b = JSON.parse(fs.readFileSync(f, 'utf8'));
    if (!b.t || b.t.length < 2000) { console.log(`${a.id}: too short (${(b.t || []).length} hours)`); continue; }
    const fph = funding[a.funding || a.id] ?? a.funding_per_hour ?? 0;
    const r = evaluate(a, b, fph);
    results.push(...r);
    if (a.id === 'B-PAXG') {  // the owner's StrategyQuant test (gold), as it was run there: no commission, no funding
      const rule = RULES.breakout_stop_long, one = (path) => {
        const x = backtest(b, rule, { ...rule.base }, 0, { fee: 0, slip: 0 }, path), f = figures(x, b.t[0], b.t[b.t.length - 1]);
        const pos = x.trades.filter((t) => t.pnl > 0).reduce((s, t) => s + t.pnl, 0), neg = -x.trades.filter((t) => t.pnl < 0).reduce((s, t) => s + t.pnl, 0);
        return { ...f, pf: neg > 0 ? +(pos / neg).toFixed(2) : null };
      };
      sq = { ...one('ohlc'), cautious: one('low-first'), note: 'без комиссии и платы за удержание, путь внутри часа как в StrategyQuant (там: 724 сделки, PF 1,65, +21 562 $, падение 16,98 %)' };
      console.log(`gold (PAXG) as in StrategyQuant: ${sq.trades} trades, PF ${sq.pf}, profit ${sq.profit}, max drop ${sq.max_dd} %, ${sq.cagr} %/y; cautious path: PF ${sq.cautious.pf}, ${sq.cautious.cagr} %/y`);
    }
    const ok = r.filter((x) => x.passed);
    console.log(`${a.id}: ${b.t.length} hours ${new Date(b.t[0]).toISOString().slice(0, 10)}…, passed ${ok.length}/${r.length}` +
      (ok.length ? ' – ' + ok.map((x) => `${x.rule} ${x.cagr}%/y dd ${x.max_dd}%`).join(', ') : ''));
  }
  const doc = { made: new Date().toISOString(), costs: { fee_pct: COST.fee * 100, slip_pct: COST.slip * 100 }, start: START, risk_pct: RISK * 100,
    max_dd: MAX_DD, luck_pass_pct: LUCK_PASS, rules: Object.fromEntries(Object.entries(RULES).map(([k, r]) => [k, { title: r.title, base: r.base, around: r.around, tf_hours: r.tf }])),
    tested: results.length, passed: results.filter((x) => x.passed).length, strategyquant_check: sq, results };
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  fs.writeFileSync(outFile, JSON.stringify(doc));
  console.log(`tested ${doc.tested} rule × asset pairs, passed ${doc.passed}`);
}

if (require.main === module) main();
module.exports = { backtest, RULES, resample, atr, sma, rsi, rollMax, rollMin, figures, evaluate, COST, START };

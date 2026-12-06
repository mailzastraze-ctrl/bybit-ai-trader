/* Prehistory exam («ранняя история», owner 06.12.2026: «Занимайся массовым поиском прибыльных алгоритмов, новых
 * чемпионов»; research/prehistory/protocol.json).
 *
 * Every search of the project (daily screen, mass search, rechecks) sees only Bybit's last ~3.3 years. Many coins
 * traded on Binance years before that window. Those candles were never seen by any search, so they are the
 * cleanest out-of-sample test available: the frozen configuration (rule, parameters, exits – nothing re-fitted)
 * runs on the coin's Binance history that ends before the first Bybit candle the search used.
 *
 * The yardstick is the same configuration on K null versions of that early history (recheck.js nullHistory: each 2h
 * candle's move mirrored around the coin's average move with a random sign). Volatility, fat tails, drift and costs
 * stay, any predictability goes. A configuration whose edge is real earns more on the real early history than on
 * most nulls; one picked for luck, or only for being cheap to trade or long in a rising market, does not.
 * (A first draft compared with random configurations of the same rule: on a pure random walk the screen's picks
 * beat them in 25 % of cases at p ≤ 0.1 just for trading cheaply, so that yardstick was dropped.)
 *
 * Same engine, fees, slippage and funding (where Binance futures have it) as screen.js, 100 % of capital at 1x.
 *
 *   node screener/prehistory.js --configs FILE --data DIR --out FILE [--nulls 200] [--workers 4]
 *   DIR: PAIR__pre.json  { t, o, h, l, c, v (2h candles before the cutoff), cutoff, fund: {t, r}, source }
 *   --judge-from YYYY-MM-DD: only the candles after it are judged (the single-asset split test)
 *   --judge-to YYYY-MM-DD: only the candles before it are judged (a window someone else's search never saw)
 *   --min-days N: judged days needed (default 365; the new-assets lab uses 60 for young coins and stocks)
 *   --suffix recent: PAIR__recent.json, the screen's own Bybit window (for configurations taken to other coins)
 *   --base 60: the data are 1h candles (scripts/single1h_data.py; the single-asset champions v2), 1h–12h built from them;
 *              --base 15: 15m candles, 15m only; the null histories are built from the base candles
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');
const E = require('./engine.js');
const S = require('./screen.js');
const R = require('./recheck.js');

const WARM = 300;                       // as screen.js
const MIN_DAYS = 365;                   // early history judged after the warm-up
const H2 = 2 * 3600e3;
const TFK2 = { '2h': 1, '4h': 2, '6h': 3, '12h': 6 };   // 2h data (the default)
const TFK1 = { '1h': 1, '2h': 2, '4h': 4, '6h': 6, '12h': 12 };   // 1h data (--base 60)
const TFK15 = { '15m': 1 };                              // 15m data (--base 15)
const IVM = { '15m': 15, '1h': 60, '2h': 120, '4h': 240, '6h': 360, '12h': 720 };

function base(pair) { let b = pair; for (const ch of ['/', ' ', '.', '@', '$', '+', ':']) b = b.split(ch).join('_'); return b; }

function aggregate(d, k, baseMs) {   // complete UTC-aligned groups of k base candles (2h unless baseMs; as recheck.js)
  if (k === 1) return { t: d.t, o: d.o, h: d.h, l: d.l, c: d.c, v: d.v };
  const step = k * (baseMs || H2), out = { t: [], o: [], h: [], l: [], c: [], v: [] };
  let i = 0;
  while (i < d.t.length) {
    const b = Math.floor(d.t[i] / step) * step;
    let j = i;
    while (j < d.t.length && d.t[j] < b + step) j++;
    if (j - i === k && d.t[i] === b) {
      let hi = -Infinity, lo = Infinity, vol = 0;
      for (let q = i; q < j; q++) { if (d.h[q] > hi) hi = d.h[q]; if (d.l[q] < lo) lo = d.l[q]; vol += +d.v[q] || 0; }
      out.t.push(b); out.o.push(d.o[i]); out.c.push(d.c[j - 1]); out.h.push(hi); out.l.push(lo); out.v.push(vol);
    }
    i = j;
  }
  return out;
}

function pTrades(pcts) {   // one-sided p that the mean trade return is > 0 (screen.js pValue)
  return S.pValue(pcts.map((pct) => ({ pct })));
}

const r2 = (v) => (Number.isFinite(v) ? +v.toFixed(2) : null);
const r3 = (v) => (Number.isFinite(v) ? +v.toFixed(3) : null);

function metrics(m) {
  return { trades: m.trades, pf: r3(Math.min(m.pf, 99)), net: r2(m.netPct), cagr: r2(m.cagr), dd: r2(m.maxDD),
    sharpe: r3(m.sharpe), win: r2(m.winRate), tpm: r2(m.tradesPerMonth), days: r2(m.days) };
}

/* One job = one coin: its candidates on the real early history and on K null early histories (recheck.js
   nullHistory: each 2h candle's move mirrored around the coin's average move with a random sign – volatility,
   fat tails, drift and the costs stay, any predictability goes). p = share of null histories on which the same
   frozen configuration earns at least its real Sharpe: what it earns only for being cheap to trade, for a long
   bias in a rising market or for its exits is earned on the nulls too and does not count. */
function examJob(job, opt) {
  const raw = JSON.parse(fs.readFileSync(job.file, 'utf8'));
  const out = { pair: job.pair, results: [] };
  const fund = raw.fund && raw.fund.t && raw.fund.t.length ? raw.fund : null;
  const TFK = +opt.base === 60 ? TFK1 : +opt.base === 15 ? TFK15 : TFK2;
  const build = (d2) => {   // timeframe → { d, o } for one 2h (or 1h, --base 60) history
    const by = {};
    for (const tf of new Set(job.configs.map((c) => c.timeframe))) {
      const d = aggregate(d2, TFK[tf], (+opt.base || 120) * 60e3), n = d.c.length, iv = String(IVM[tf]);
      if (fund) d._fund = E.prepare(d, fund.t, fund.r, iv).fundBar;
      by[tf] = { d, n, o: { from: WARM, to: n - 1, iv, fundBar: d._fund } };
    }
    return by;
  };
  const real = build(raw);
  const prep = job.configs.map((c) => {
    const strat = E.STRATEGIES.find((x) => x.id === c.strategy);
    const x = { ...c.exits };
    const r = real[c.timeframe], n = r.n, d = r.d;
    // --judge-from: only the candles after a split date count (the search saw the ones before it)
    let from = WARM;
    if (opt['judge-from']) { const jf = Date.parse(opt['judge-from'] + 'T00:00:00Z'); while (from < n - 1 && d.t[from] < jf) from++; }
    let to = n - 1;
    if (opt['judge-to']) { const jt = Date.parse(opt['judge-to'] + 'T00:00:00Z'); while (to > from && d.t[to] >= jt) to--; }
    const span = n > from ? (d.t[to] - d.t[from]) / 864e5 : 0;
    const info = { id: c.id, from: n ? d.t[0] : null, judged_from: n > from ? d.t[from] : null, to: n ? d.t[to] : null,
      days: r2(span), cutoff: raw.cutoff, source: raw.source || null };
    if (!strat) return { c, info, status: 'unknown rule' };
    if (n <= from || span < (+opt['min-days'] || MIN_DAYS)) return { c, info, status: 'short' };
    const settings = (dd) => ({ ...S.settings(x, dd), timeExitAtOpen: x.hold_at_open === true });
    const params = S.FAMILY[strat.id] ? S.symmetric(strat.id, { ...c.params }) : { ...c.params };
    return { c, info, strat, settings, params, status: 'ok', from, to };
  });
  for (const q of prep) {
    if (q.status !== 'ok') continue;
    const r = real[q.c.timeframe];
    try {
      const run = E.run(r.d, q.strat, q.params, q.settings(r.d), { ...r.o, from: q.from, to: q.to });
      q.m = run.m; q.trades = run.bt.trades; q.eq = run.bt.eq; q.better = 0; q.nulls = 0; q.nullSharpe = [];
    } catch (e) { q.status = 'error'; q.error = String(e.message || e).slice(0, 160); }
  }
  const live = prep.filter((q) => q.status === 'ok');
  for (let s = 1; s <= opt.nulls && live.length; s++) {
    const nul = build(R.nullHistory(raw, 9001 + s));
    for (const q of live) {
      const r = nul[q.c.timeframe];
      const m = E.evaluate(r.d, q.strat, q.params, q.settings(r.d), { ...r.o, from: q.from, to: q.to });
      if (!m) continue;
      q.nulls++; q.nullSharpe.push(m.sharpe);
      if (m.sharpe >= q.m.sharpe) q.better++;
    }
  }
  for (const q of prep) {
    if (q.status !== 'ok') { out.results.push({ ...q.info, status: q.status, error: q.error }); continue; }
    const m = q.m;
    const years = {};
    for (const t of q.trades) { const y = new Date(t.xt).getUTCFullYear(); years[y] = (years[y] || 0) + t.pct; }
    const ns = q.nullSharpe.slice().sort((a, b) => a - b);
    let curve;
    if (opt.curves) {   // daily equity (capital = 1) for the report's portfolio of one rule on many coins
      const d = real[q.c.timeframe].d, eq = q.eq, day = (t) => Math.floor(t / 864e5);
      curve = { d0: day(d.t[q.from]), eq: [] };
      for (let i = 0; i < eq.length; i++) {
        const k = day(d.t[q.from + i]) - curve.d0;
        curve.eq[k] = +(eq[i] / 10000).toFixed(5);
      }
      for (let k = 1; k < curve.eq.length; k++) if (curve.eq[k] == null) curve.eq[k] = curve.eq[k - 1];
    }
    out.results.push({ ...q.info, status: 'ok', pre: metrics(m), p_trades: r3(pTrades(q.trades.map((t) => t.pct))), curve,
      fees: r2(m.fees / 100), funding: r2(m.funding / 100),
      years: Object.fromEntries(Object.entries(years).map(([y, v]) => [y, r2(v)])),
      nulls: q.nulls, null_median_sharpe: ns.length ? r3(ns[Math.floor(ns.length / 2)]) : null,
      p_null: q.nulls ? +((1 + q.better) / (1 + q.nulls)).toFixed(6) : null });   // not rounded to 3 decimals: 10 000 nulls resolve 0.0001
  }
  return out;
}

function parse() {
  const a = process.argv.slice(2), o = { nulls: 200, workers: os.cpus().length, suffix: 'pre', curves: 0 };
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = isNaN(+a[i + 1]) ? a[i + 1] : +a[i + 1];
  return o;
}

if (isMainThread && require.main === module) {
  const opt = parse();
  const configs = JSON.parse(fs.readFileSync(opt.configs, 'utf8'));
  const groups = new Map();
  for (const c of configs) {
    const file = path.join(opt.data, `${base(c.pair)}__${opt.suffix}.json`);
    if (!(+opt.base === 60 ? TFK1 : +opt.base === 15 ? TFK15 : TFK2)[c.timeframe] || !fs.existsSync(file)) continue;
    if (!groups.has(c.pair)) groups.set(c.pair, { pair: c.pair, file, configs: [] });
    groups.get(c.pair).configs.push(c);
  }
  const jobs = [...groups.values()].map((g, k) => ({ ...g, k }));
  const results = [];
  let next = 0, done = 0;
  const t0 = Date.now();
  const finish = () => {
    fs.mkdirSync(path.dirname(opt.out), { recursive: true });
    fs.writeFileSync(opt.out, JSON.stringify({ created: new Date().toISOString(), nulls: opt.nulls,
      seconds: Math.round((Date.now() - t0) / 1000), jobs: results }));
    console.log(`prehistory: ${jobs.length} coins, ` +
      `${results.reduce((s, j) => s + j.results.length, 0)} configurations, ${Math.round((Date.now() - t0) / 1000)} s`);
  };
  if (!jobs.length) { finish(); process.exit(0); }
  const nw = Math.max(1, Math.min(opt.workers, jobs.length));
  let alive = nw;
  for (let w = 0; w < nw; w++) {
    const wk = new Worker(__filename, { workerData: { opt, s3: 'prehistory' } });
    const feed = () => { if (next < jobs.length) wk.postMessage(jobs[next++]); else wk.postMessage(null); };
    wk.on('message', (r) => { results.push(r); done++; feed(); });
    wk.on('error', (e) => { console.error(e); });
    wk.on('exit', () => { if (--alive === 0) finish(); });
    feed();
  }
} else if (!isMainThread && workerData && workerData.s3 === 'prehistory') {
  parentPort.on('message', (job) => {
    if (!job) { process.exit(0); }
    let r;
    try { r = examJob(job, workerData.opt); } catch (e) {
      r = { pair: job.pair, results: job.configs.map((c) => ({ id: c.id, status: 'error', error: String(e.message || e).slice(0, 160) })) };
    }
    parentPort.postMessage(r);
  });
}

module.exports = { aggregate, examJob, base };

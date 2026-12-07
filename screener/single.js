/* Single-asset champions, stage 1 («одиночные чемпионы»; research/single/protocol.json).
 *
 * Owner, 06.12.2026: «Продолжай работу в направлении что мне нужно, поиск единичных очень сильных алгоритмов на разных
 * активах». The daily screen searched each coin's last ~3.3 Bybit years and its picks were close to luck on unseen
 * years: 3.3 years hold too few trades. Here every asset with a long early history is searched on that early history
 * only (Binance, before the first Bybit candle; scripts/prehistory_data.py): the screen's ten rules × 2h/4h/6h/12h ×
 * random draws (the market-wide generator, the same in every shard), each on this one asset. A candidate must earn in
 * both halves of the early window with enough trades; the best few per asset go to stage 2 – the asset's own Bybit
 * years, which this search never sees (prehistory.yml, source single, window recent).
 *
 *   node screener/single.js --data work/pre/data --per 1000 --keep 3 --out FILE [--workers 4]
 *
 * Split (--window split --split YYYY-MM-DD): assets without early history – each asset's Bybit candles up to the split
 * date are searched (≥ 365 days, ≥ 20 trades); the picks are tested on the candles after it, which the search never sees
 * (prehistory.yml, source single-split, window recent, judge_from = the split).
 *
 * Reverse direction (--window recent): the same search on each asset's own Bybit years (PAIR__recent.json); the picks
 * go to the asset's early Binance history, which that search never sees (prehistory.yml, source single-rev, window early).
 *
 * v2, 1h (--base 60 --tfs 1h; research/single1h/protocol.json): the data are 1h candles (scripts/single1h_data.py), the
 * one timeframe is 1h – about twice the trades of a 2h strategy in the same years.
 * v3 (--base 15 --tfs 15m; --max-days N: only assets with fewer judged days than N, e.g. 1–2 early years).
 * Cross-validation (research/single-cv/protocol.json): --group family keeps the best configuration of each rule over all
 * its timeframes (--keep 10 = every rule); --only FILE searches only the assets another stage-1 file searched.
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');
const E = require('./engine.js');
const S = require('./screen.js');
const P = require('./prehistory.js');
const M = require('./marketwide.js');

const WARM = 300;
const TFS = { '15m': 15, '1h': 60, '2h': 120, '4h': 240, '6h': 360, '12h': 720 };
const EXITS = [];   // the screen's exits (as marketwide.js)
for (const sl of [1.5, 2, 2.5, 3, 4]) for (const tp of [0, 1.5, 2, 3, 4]) for (const tr of [0, 2, 3]) EXITS.push({ sl, tp, tr });

function configs(strat, tf, per) {   // marketwide.js configs; 1h has its own seed (marketwide.js knows 2h–12h only)
  if (tf !== '1h' && tf !== '15m') return M.configs(strat, tf, per);
  const ranges = strat.params.map((q) => ({ key: q.key, min: q.min, max: q.max, step: q.step, type: q.type }));
  const seed = 6151 + Object.keys(S.FAMILY).indexOf(strat.id) * 1009 + TFS[tf];
  let rnd = seed;
  return E.randomCombos({}, ranges, per, seed).map((raw, i) => {
    rnd = (rnd * 1103515245 + 12345) & 0x7fffffff;
    return { id: `mw-${strat.id}-${tf}-${i}`, strategy: strat.id, timeframe: tf, params: S.symmetric(strat.id, raw), exits: EXITS[rnd % EXITS.length] };
  });
}
const MIN_DAYS = 730;          // two years of early history judged
const RULES = { trades: 30, pf: 1.3, dd: 35 };

function coinJob(j, opt) {
  const raw = JSON.parse(fs.readFileSync(j.file, 'utf8'));
  const out = { pair: j.pair, days: 0, tested: 0, passed: 0, picks: [] };
  const minDays = +opt['min-days'] || MIN_DAYS;
  const split = opt.window === 'split' ? Date.parse(opt.split + 'T00:00:00Z') : null;
  const minTrades = split ? 20 : RULES.trades;
  const cands = [];
  const baseMin = +opt.base || 120;
  const tfs = String(opt.tfs || '2h,4h,6h,12h').split(',').filter((tf) => TFS[tf]);
  for (const tf of tfs) {
    const iv = String(TFS[tf]);
    const k = TFS[tf] / baseMin;
    if (!Number.isInteger(k) || k < 1) continue;
    const d = P.aggregate(raw, k, baseMin * 60e3);
    if (raw.fund && raw.fund.t && raw.fund.t.length) d._fund = E.prepare(d, raw.fund.t, raw.fund.r, iv).fundBar;
    let n = d.c.length;
    if (split) {   // the search sees only the candles before the split
      let k = n;
      while (k > 0 && d.t[k - 1] >= split) k--;
      n = k;
    }
    if (n <= WARM + 50) continue;
    const days = (d.t[n - 1] - d.t[WARM]) / 864e5;
    out.days = Math.max(out.days, days);
    if (days < minDays) continue;
    if (+opt['max-days'] && days >= +opt['max-days']) continue;   // v3: only the assets the first runs could not search
    const mid = d.t[WARM] + (d.t[n - 1] - d.t[WARM]) / 2;
    const o = { from: WARM, to: n - 1, iv, fundBar: d._fund };
    for (const sid of Object.keys(S.FAMILY)) {
      const strat = E.STRATEGIES.find((x) => x.id === sid);
      for (const c of configs(strat, tf, opt.per)) {
        out.tested++;
        const settings = S.settings(c.exits, d);
        const m = E.evaluate(d, strat, c.params, settings, o);
        if (!m || m.trades < minTrades || !(m.netPct > 0) || m.pf < RULES.pf || m.maxDD > RULES.dd) continue;
        // both halves of the early window must earn (one lucky stretch is not an algorithm)
        const r = E.run(d, strat, c.params, settings, o);
        let a = 0, b = 0;
        for (const t of r.bt.trades) { if (t.xt < mid) a += t.pct; else b += t.pct; }
        if (!(a > 0 && b > 0)) continue;
        out.passed++;
        cands.push({ ...c, early: { trades: m.trades, pf: +Math.min(m.pf, 99).toFixed(3), net: +m.netPct.toFixed(2), cagr: +m.cagr.toFixed(2),
          dd: +m.maxDD.toFixed(2), sharpe: +m.sharpe.toFixed(3), tpm: +m.tradesPerMonth.toFixed(3), halves: [+a.toFixed(1), +b.toFixed(1)],
          from: d.t[WARM], to: d.t[n - 1] } });
      }
    }
  }
  // the best by Sharpe, at most one per rule × timeframe (--group family: one per rule over all its timeframes)
  cands.sort((x, y) => y.early.sharpe - x.early.sharpe);
  const seen = new Set();
  for (const c of cands) {
    const k = opt.group === 'family' ? c.strategy : `${c.strategy}|${c.timeframe}`;
    if (seen.has(k)) continue;
    seen.add(k);
    out.picks.push({ ...c, pair: j.pair });
    if (out.picks.length >= opt.keep) break;
  }
  out.days = +out.days.toFixed(0);
  return out;
}

function parse() {
  const a = process.argv.slice(2), o = { per: 1000, keep: 3, workers: os.cpus().length, window: 'early' };
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = isNaN(+a[i + 1]) ? a[i + 1] : +a[i + 1];
  return o;
}

if (isMainThread && require.main === module) {
  const opt = parse();
  const suffix = opt.window === 'recent' || opt.window === 'split' ? '__recent.json' : '__pre.json';
  // --skip FILE: assets that already had the early-history test (research/single/picks.json, ≥ 730 days) are left out
  const skip = new Set();
  if (opt.skip && fs.existsSync(opt.skip)) for (const c of JSON.parse(fs.readFileSync(opt.skip, 'utf8')).coins || []) if (c.tested) skip.add(c.pair);
  // --only FILE: only the assets another stage-1 file searched (cross-validation: fold 2 on fold 1's assets)
  const only = opt.only ? new Set() : null;
  if (only && fs.existsSync(opt.only)) for (const c of JSON.parse(fs.readFileSync(opt.only, 'utf8')).coins || []) if (c.tested) only.add(c.pair);
  const jobs = fs.readdirSync(opt.data).filter((f) => f.endsWith(suffix)).map((f) => {
    const file = path.join(opt.data, f);
    return { file, pair: JSON.parse(fs.readFileSync(file, 'utf8')).pair || f.replace(suffix, '') };
  }).filter((j) => !skip.has(j.pair) && (!only || only.has(j.pair)));
  const out = { created: new Date().toISOString(), per: opt.per, keep: opt.keep, coins: [] };
  const t0 = Date.now();
  const finish = () => {
    fs.mkdirSync(path.dirname(opt.out), { recursive: true });
    fs.writeFileSync(opt.out, JSON.stringify(out));
    console.log(`single: ${jobs.length} assets, ${out.coins.reduce((s, c) => s + c.picks.length, 0)} picks, ${Math.round((Date.now() - t0) / 1000)} s`);
  };
  if (!jobs.length) { finish(); process.exit(0); }
  let next = 0, alive = 0;
  for (let w = 0; w < Math.max(1, Math.min(opt.workers, jobs.length)); w++) {
    alive++;
    const wk = new Worker(__filename, { workerData: { opt, s3: 'single' } });
    const feed = () => wk.postMessage(next < jobs.length ? jobs[next++] : null);
    wk.on('message', (r) => { out.coins.push(r); feed(); });
    wk.on('error', (e) => console.error(e));
    wk.on('exit', () => { if (--alive === 0) finish(); });
    feed();
  }
} else if (!isMainThread && workerData && workerData.s3 === 'single') {
  parentPort.on('message', (j) => {
    if (!j) process.exit(0);
    let r;
    try { r = coinJob(j, workerData.opt); } catch (e) { r = { pair: j.pair, error: String(e.message || e), picks: [] }; }
    parentPort.postMessage(r);
  });
}

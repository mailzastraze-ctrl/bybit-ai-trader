/* Market-wide rule search, stage 1 («поиск правил для всего рынка»; research/marketwide/protocol.json).
 *
 * Owner, 06.12.2026, chose «Поиск правил для всего рынка»: the prehistory exam showed that «the best strategy on one
 * coin» is mostly luck, while one MACD 12h rule held on dozens of coins and on years no search had seen. So this
 * search judges every configuration on the whole top-80 at once: the same random parameter draws of the screen's ten
 * rules on 2h–12h (identical in every shard: the seed depends only on rule and timeframe), each run on every coin's
 * Bybit candles of the daily screen (fees, slippage, funding). Stage 2 takes the best to the coins' early Binance
 * history, which this search never sees (prehistory.yml, source `picks`).
 *
 *   node screener/marketwide.js --data work/uni/candles --universe research/shadow/universe.json --per 400 --out FILE [--workers 4]
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');
const E = require('./engine.js');
const S = require('./screen.js');

const WARM = 300;
const TFS = { '2h': 120, '4h': 240, '6h': 360, '12h': 720 };
const EXITS = [];   // the screen's exits
for (const sl of [1.5, 2, 2.5, 3, 4]) for (const tp of [0, 1.5, 2, 3, 4]) for (const tr of [0, 2, 3]) EXITS.push({ sl, tp, tr });

function base(pair) { let b = pair; for (const ch of ['/', ' ', '.', '@', '$', '+', ':']) b = b.split(ch).join('_'); return b; }

function configs(strat, tf, per) {   // the same draws in every shard
  const ranges = strat.params.map((q) => ({ key: q.key, min: q.min, max: q.max, step: q.step, type: q.type }));
  const seed = 6151 + Object.keys(S.FAMILY).indexOf(strat.id) * 1009 + TFS[tf];
  let rnd = seed;
  return E.randomCombos({}, ranges, per, seed).map((raw, i) => {
    rnd = (rnd * 1103515245 + 12345) & 0x7fffffff;
    return { id: `mw-${strat.id}-${tf}-${i}`, strategy: strat.id, timeframe: tf, params: S.symmetric(strat.id, raw), exits: EXITS[rnd % EXITS.length] };
  });
}

function job(j, opt) {   // one rule × timeframe on every universe coin of the shard
  const strat = E.STRATEGIES.find((x) => x.id === j.strategy);
  const cfgs = configs(strat, j.tf, opt.per), iv = String(TFS[j.tf]);
  const coins = [];
  for (const pair of j.pairs) {
    const file = path.join(opt.data, `${base(pair)}__${j.tf}.json`);
    if (!fs.existsSync(file)) continue;
    const d = S.withFunding(JSON.parse(fs.readFileSync(file, 'utf8')), file, iv);
    if (d.c.length > WARM + 50) coins.push({ pair, d });
  }
  const res = {};
  for (const c of cfgs) {
    const row = [];
    for (const { pair, d } of coins) {
      const m = E.evaluate(d, strat, c.params, S.settings(c.exits, d), { from: WARM, to: d.c.length - 1, iv, fundBar: d._fund });
      if (!m) continue;
      // [pair, % a year, net %, trades, worst drawdown %, trades a month]
      row.push([pair, +m.cagr.toFixed(2), +m.netPct.toFixed(2), m.trades, +m.maxDD.toFixed(2), +m.tradesPerMonth.toFixed(3)]);
    }
    res[c.id] = row;
  }
  return { strategy: j.strategy, tf: j.tf, configs: cfgs, results: res };
}

function parse() {
  const a = process.argv.slice(2), o = { per: 400, workers: os.cpus().length };
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = isNaN(+a[i + 1]) ? a[i + 1] : +a[i + 1];
  return o;
}

if (isMainThread && require.main === module) {
  const opt = parse();
  const pairs = JSON.parse(fs.readFileSync(opt.universe, 'utf8')).pairs || [];
  const jobs = [];
  for (const id of Object.keys(S.FAMILY)) for (const tf of Object.keys(TFS)) jobs.push({ strategy: id, tf, pairs });
  const out = { created: new Date().toISOString(), per: opt.per, jobs: [] };
  let next = 0, alive = 0;
  const t0 = Date.now();
  const nw = Math.max(1, Math.min(opt.workers, jobs.length));
  for (let w = 0; w < nw; w++) {
    alive++;
    const wk = new Worker(__filename, { workerData: { opt, s3: 'marketwide' } });
    const feed = () => { wk.postMessage(next < jobs.length ? jobs[next++] : null); };
    wk.on('message', (r) => { out.jobs.push(r); feed(); });
    wk.on('error', (e) => console.error(e));
    wk.on('exit', () => {
      if (--alive) return;
      fs.mkdirSync(path.dirname(opt.out), { recursive: true });
      fs.writeFileSync(opt.out, JSON.stringify(out));
      console.log(`marketwide: ${out.jobs.length} rule × timeframe jobs, ${opt.per} configurations each, ${Math.round((Date.now() - t0) / 1000)} s`);
    });
    feed();
  }
} else if (!isMainThread && workerData && workerData.s3 === 'marketwide') {
  parentPort.on('message', (j) => {
    if (!j) process.exit(0);
    let r;
    try { r = job(j, workerData.opt); } catch (e) { r = { strategy: j.strategy, tf: j.tf, configs: [], results: {}, error: String(e.message || e) }; }
    parentPort.postMessage(r);
  });
}

module.exports = { configs };

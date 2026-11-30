/* Luck recheck of the coin desks with null markets (owner, 30.11.2026: «сделать перепроверку, и вообще
 * убедись, чтобы все стратегии проходили эти проверки»).
 *
 * The universe screen's own luck control (shuffled days, 3 decoys pooled over coins) was never calibrated.
 * Here, per coin, the WHOLE swing search (10 rules × 4 timeframes, seven checks, `swingTask`, the same
 * random parameter draws) runs on the coin's real history and on K null histories of the same coin:
 * each 2h candle's move (open, high, low, close against the previous close) is mirrored around the coin's
 * average 2h move with a random sign – volatility, fat tails and the coin's drift stay, any predictability
 * of the next candles goes. 4h / 6h / 12h candles are built from the 2h ones in every history (the real
 * one too), so real and null are made the same way. The coin's real best score is compared with the
 * best scores of its null searches (research/recheck/protocol.json).
 *
 *   node screener/recheck.js --data DIR (--pairs MEW,MNT | --pairs-file F) --nulls 200 --out FILE [--workers 4] [--batch 20]
 *        [--configs research/universe/best.json]   the trading configurations: their score is the statistic
 *        [--stop 5]       a coin stops early once `stop` null searches beat its real best (it cannot pass)
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');

const TFS = { '2h': 1, '4h': 2, '6h': 3, '12h': 6 };
const H2 = 2 * 3600e3;

function base(pair) { let b = pair; for (const ch of ['/', ' ', '.', '@', '$', '+', ':']) b = b.split(ch).join('_'); return b; }

function mulberry(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

/* 2h candles → the null history: each candle's log moves against the previous close mirrored around the
   average move with probability 1/2 (seeded). seed 0 = the real history unchanged. */
function nullHistory(d, seed) {
  if (!seed) return d;
  const n = d.c.length, rnd = mulberry(seed * 2654435761);
  let sum = 0, cnt = 0;
  for (let i = 1; i < n; i++) { const r = Math.log(d.c[i] / d.c[i - 1]); if (Number.isFinite(r)) { sum += r; cnt++; } }
  const mu = cnt ? sum / cnt : 0;
  const out = { t: d.t, o: [d.o[0]], h: [d.h[0]], l: [d.l[0]], c: [d.c[0]], v: d.v };
  for (let i = 1; i < n; i++) {
    const p = d.c[i - 1], q = out.c[i - 1];
    let lo = Math.log(d.o[i] / p), lh = Math.log(d.h[i] / p), ll = Math.log(d.l[i] / p), lc = Math.log(d.c[i] / p);
    if (rnd() < 0.5) { const nh = 2 * mu - ll, nl = 2 * mu - lh; lo = -lo; lc = 2 * mu - lc; lh = nh; ll = nl; }
    const o = q * Math.exp(lo), c = q * Math.exp(lc);
    out.o.push(o); out.c.push(c); out.h.push(Math.max(q * Math.exp(lh), o, c)); out.l.push(Math.min(q * Math.exp(ll), o, c));
  }
  return out;
}

function aggregate(d, k) {          // complete UTC-aligned groups of k 2h candles
  if (k === 1) return d;
  const step = k * H2, out = { t: [], o: [], h: [], l: [], c: [], v: [] };
  let i = 0;
  while (i < d.t.length) {
    const b = Math.floor(d.t[i] / step) * step;
    let j = i;
    while (j < d.t.length && d.t[j] < b + step) j++;
    if (j - i === k && d.t[i] === b) {
      out.t.push(b); out.o.push(d.o[i]); out.c.push(d.c[j - 1]);
      out.h.push(Math.max(...d.h.slice(i, j))); out.l.push(Math.min(...d.l.slice(i, j)));
      out.v.push(d.v.slice(i, j).reduce((a, x) => a + (+x || 0), 0));
    }
    i = j;
  }
  return out;
}

/* Writes one history (real or null) of a coin as the screen's files; returns {tf: file}. */
function writeHistory(dir, pair, d2h, fundFile) {
  fs.mkdirSync(dir, { recursive: true });
  const b = base(pair), files = {};
  for (const [tf, k] of Object.entries(TFS)) {
    const f = path.join(dir, `${b}__${tf}.json`);
    fs.writeFileSync(f, JSON.stringify(aggregate(d2h, k)));
    files[tf] = f;
  }
  if (fundFile && fs.existsSync(fundFile)) fs.copyFileSync(fundFile, path.join(dir, `${b}__funding.json`));
  return files;
}

// ------------------------------------------------------------------------------------------ worker
if (!isMainThread && workerData && workerData.recheck) {
  const S = require('./screen.js');
  parentPort.on('message', (task) => {
    if (!task) process.exit(0);
    if (task.fixed) {
      let f;
      try { f = S.fixedTask(task.job, workerData.opt); } catch (e) { f = { score: 0, error: e.message }; }
      parentPort.postMessage({ id: task.id, fixed: f });
      return;
    }
    let r;
    try { r = S.swingTask(task.job, workerData.opt); } catch (e) { r = { survivors: [], evaluated: 0, error: e.message }; }
    const best = r.survivors.reduce((m, x) => Math.max(m, x.score || 0), 0);
    parentPort.postMessage({ id: task.id, best, evaluated: r.evaluated || 0,
      survivors: task.keep ? r.survivors.map((x) => ({ strategy: x.strategy, name: x.name, timeframe: x.timeframe, params: x.params,
        exits: x.exits, score: x.score, A: x.A, B: x.B, wf: x.wf, r2: x.r2, robust: x.robust })) : [] });
  });
}

// ------------------------------------------------------------------------------------------ main
function parseArgs() {
  const a = process.argv.slice(2), o = { nulls: 200, workers: os.cpus().length, batch: 20, stop: 5, top: 5, swingCombos: 500,
    swingMinTrades: 20, swingMinDays: 900, seed: 7, coins: 0 };
  for (let i = 0; i < a.length; i += 2) { const k = a[i].replace(/^--/, '').replace(/-([a-z])/g, (_, c) => c.toUpperCase()); o[k] = isNaN(+a[i + 1]) ? a[i + 1] : +a[i + 1]; }
  return o;
}

async function main() {
  const opt = parseArgs(), S = require('./screen.js'), E = require('./engine.js');
  const rules = E.STRATEGIES.filter((s) => S.FAMILY[s.id]).map((s) => s.id);
  const list = opt.pairsFile ? fs.readFileSync(opt.pairsFile, 'utf8').replace(/\n/g, ',') : String(opt.pairs || '');
  const pairs = list.split(',').map((s) => s.trim()).filter(Boolean)
    .map((p) => p.includes('/') ? p : `${p}/USDT:USDT`);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'recheck-'));
  const pool = [], waiting = new Map();
  let seq = 0;
  for (let w = 0; w < Math.max(1, opt.workers); w++) {
    const wk = new Worker(__filename, { workerData: { recheck: true, opt } });
    wk.on('message', (m) => { const cb = waiting.get(m.id); waiting.delete(m.id); cb(m); });
    wk.on('error', (e) => console.error('worker', e.message));
    pool.push({ wk, busy: false });
  }
  const queue = [];
  const pump = () => { for (const p of pool) if (!p.busy && queue.length) { const t = queue.shift(); p.busy = true; waiting.set(t.id, (m) => { p.busy = false; t.done(m); pump(); }); p.wk.postMessage({ id: t.id, job: t.job, keep: t.keep, fixed: t.fixed }); } };
  const run = (job, keep, fixed) => new Promise((done) => { queue.push({ id: ++seq, job, keep, fixed, done }); pump(); });

  // one whole search of one coin's history: every rule × timeframe, the same draws (job.k) in every history
  async function search(pair, files, keep) {
    const jobs = [];
    rules.forEach((st, si) => Object.keys(TFS).forEach((tf, ti) => jobs.push({ k: si * 4 + ti, swing: true, tf, strategy: st, files: [{ pair, file: files[tf] }] })));
    const res = await Promise.all(jobs.map((j) => run(j, keep)));
    return { best: res.reduce((m, r) => Math.max(m, r.best), 0), evaluated: res.reduce((a, r) => a + r.evaluated, 0),
      survivors: keep ? res.flatMap((r) => r.survivors).sort((a, b) => b.score - a.score).slice(0, 10) : [] };
  }

  // the configurations that trade (research/universe/best.json): their own score on the real history is
  // the statistic – the null searches are the search that picked them, on histories without predictability
  const configs = opt.configs && fs.existsSync(opt.configs) ? JSON.parse(fs.readFileSync(opt.configs, 'utf8')).coins || {} : {};
  const out = { created: new Date().toISOString(), nulls_max: opt.nulls, batch: opt.batch, stop: opt.stop, coins: {} };
  for (const pair of pairs) {
    const b = base(pair), f2 = path.join(opt.data, `${b}__2h.json`);
    if (!fs.existsSync(f2)) { out.coins[pair] = { error: 'no 2h candles' }; continue; }
    const d = JSON.parse(fs.readFileSync(f2, 'utf8')), fund = path.join(opt.data, `${b}__funding.json`);
    const t0 = Date.now();
    const files0 = writeHistory(path.join(tmp, b, 'u0'), pair, d, fund);
    const real = await search(pair, files0, true);
    const fixed = await Promise.all((configs[pair] || []).map(async (c) => {
      const r = await run({ tf: c.timeframe, strategy: c.strategy, params: c.params, exits: c.exits, files: [{ pair, file: files0[c.timeframe] }] }, false, true);
      return { id: c.id, name: c.name, strategy: c.strategy, timeframe: c.timeframe, params: c.params, exits: c.exits, ...r.fixed };
    }));
    const stat = Math.max(real.best, ...fixed.map((f) => f.score || 0));
    real.best = stat;
    const nulls = [];
    let exceed = 0;
    // a coin whose real search finds nothing that passes the seven checks cannot beat luck: no nulls needed
    for (let k = 1; real.best > 0 && k <= opt.nulls; k += opt.batch) {
      const seeds = []; for (let s = k; s < Math.min(k + opt.batch, opt.nulls + 1); s++) seeds.push(s);
      const got = await Promise.all(seeds.map(async (s) => {
        const dir = path.join(tmp, b, `u${s}`);
        const r = await search(pair, writeHistory(dir, pair, nullHistory(d, s), fund), false);
        fs.rmSync(dir, { recursive: true, force: true });
        return r.best;
      }));
      nulls.push(...got);
      exceed = nulls.filter((x) => x >= real.best).length;
      if (exceed >= opt.stop) break;
    }
    out.coins[pair] = { real_best: +real.best.toFixed(4), fixed, null_best: nulls.map((x) => +x.toFixed(4)), exceed, nulls: nulls.length,
      stopped_early: nulls.length < opt.nulls, real_survivors: real.survivors, evaluated: real.evaluated, seconds: Math.round((Date.now() - t0) / 1000) };
    console.log(`${pair}: real best ${real.best.toFixed(3)}, ${exceed} of ${nulls.length} null searches at least as good (${Math.round((Date.now() - t0) / 1000)} s)`);
    fs.writeFileSync(opt.out, JSON.stringify(out));
  }
  fs.writeFileSync(opt.out, JSON.stringify(out));
  for (const p of pool) p.wk.postMessage(null);
  fs.rmSync(tmp, { recursive: true, force: true });
}

if (isMainThread && require.main === module) main();
module.exports = { nullHistory, aggregate, base };

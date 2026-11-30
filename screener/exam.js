/* «Поиск v3», stage 1 – the selection exam (docs/SEARCH3.md, research/search3/protocol.json).
 *
 * The universe screen's whole procedure (screen.js `swingTask`: 10 rules × 2h/4h/6h/12h, 500 random parameter
 * draws, the seven checks, own coin only) replayed at past dates every 21 days on the coin's 2h history cut at
 * the date (the last 1 200 days before it, as the live screen), then every configuration that passed is traded
 * on the next 21 days (entries in the window, exits by its own rules). The merge (search3/exam.py) picks S0 / S3 /
 * the random base and builds the portfolios. Research only: nothing here trades.
 *
 *   node screener/exam.js --mode a --data DIR --pairs-file F --anchors F --out F [--workers N]
 *        every coin × date: the screen's passers and their trades in the window after the date
 *   node screener/exam.js --mode c --data DIR --pairs-file F --anchors F --candidates F --out F [--workers N]
 *        S3: the 50 candidates of each date on every coin – daily result before the date (pooled t), the
 *        per-configuration checks (screen.js `fixedTask`) and, where they pass, the trades after the date
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');
const L = require('./s3lib.js');

const DAY = L.DAY;
function base(pair) { let b = pair; for (const ch of ['/', ' ', '.', '@', '$', '+', ':']) b = b.split(ch).join('_'); return b; }

// ------------------------------------------------------------------------------------------ worker
function makeLoader(dir, day0, nd) {
  let cur = null;
  return (pair) => {
    if (cur && cur.pair === pair) return cur;
    const f = path.join(dir, `${base(pair)}__2h.json`), ff = path.join(dir, `${base(pair)}__funding.json`);
    if (!fs.existsSync(f)) return null;
    const d2 = L.typed(JSON.parse(fs.readFileSync(f, 'utf8')));
    let fund = null;
    try { fund = fs.existsSync(ff) ? JSON.parse(fs.readFileSync(ff, 'utf8')) : null; } catch (e) { fund = null; }
    cur = { pair, d2, fund, daily: L.coinDaily(d2, day0, nd) };
    return cur;
  };
}

/* the coin's histories at one date: `search` (2h cut to [A − history, A), per timeframe) and `full` (from A − history to
   the end of the data, per timeframe) – the same start, so the indicators the search saw are the ones that trade */
function histories(c, A, opt) {
  const start = A - opt.historyDays * DAY, out = { search: {}, full: {} };
  const cut = L.cut2h(c.d2, start, A), full = L.cut2h(c.d2, start, Infinity);
  for (const [tf, k] of Object.entries(L.TF_K)) {
    out.search[tf] = L.withFund(L.aggregate(cut, k), c.fund, tf);
    out.full[tf] = L.withFund(L.aggregate(full, k), c.fund, tf);
  }
  out.span = cut.t.length ? cut.t[cut.t.length - 1] - cut.t[0] : 0;
  return out;
}

function eligibleAt(c, A, opt) {
  const t = c.d2.t;
  if (!t.length || t[0] > A - opt.minDays * DAY) return false;
  const k = L.lowerBound(t, A) - 1;
  return k >= 0 && t[k] >= A - 2 * DAY;           // still trading at the date
}

/* a configuration's trades with entry in [A, E): compact rows + daily mark-to-market increments without costs */
function oosTrades(c, h, cfg, A, E, opt) {
  const d = h.full[cfg.timeframe], st = L.ruleOf(cfg.strategy);
  if (!d || !st || !d.t.length) return [];
  const E2 = require('./engine.js');
  const p = E2.paramsWithDefaults(st, cfg.params);
  const sg = E2.normalizeSignals(st.signals(d, p, E2.ta), d.c.length);
  const from = L.lowerBound(d.t, A);
  if (from >= d.c.length) return [];
  // from the bar before the date: its close may signal an entry at the date's first open
  const rows = L.trades(d, sg, cfg.exits, Math.max(0, from - 1), d.c.length - 1, c.daily, opt.day0, A, E);
  return rows.map((r) => r.concat([L.mtm(r, c.daily.close, opt.day0, 0)]));
}

function taskA(c, task, opt) {
  const S = require('./screen.js'), E2 = require('./engine.js');
  const A = task.anchor, Eend = task.end;
  if (!eligibleAt(c, A, opt)) return { eligible: false };
  const h = histories(c, A, opt);
  if (h.span < opt.minDays * DAY) return { eligible: false };
  const sopt = { swingCombos: opt.swingCombos, swingMinTrades: 20, swingMinDays: opt.minDays, top: 5, coins: 0,
    seed: 7 + (L.hash32(c.pair + '|' + A) % 1000003) };
  const rules = E2.STRATEGIES.filter((s) => S.FAMILY[s.id]).map((s) => s.id);
  const passers = [];
  let evaluated = 0;
  rules.forEach((rule, ri) => Object.keys(L.TF_K).forEach((tf, ti) => {
    const r = S.swingTask({ k: ri * 4 + ti, swing: true, tf, strategy: rule, series: [{ pair: c.pair, d: h.search[tf] }] }, sopt);
    evaluated += r.evaluated;
    for (const x of r.survivors) {
      const cfg = { strategy: x.strategy, timeframe: x.timeframe, params: x.params, exits: x.exits };
      passers.push({ ...cfg, A: x.A, B: x.B, r2: x.r2, robust: x.robust, score: x.score, mc: x.mc, wf: x.wf && { net: x.wf.net, trades: x.wf.trades },
        oos: oosTrades(c, h, cfg, A, Eend, opt) });
    }
  }));
  return { eligible: true, passers, evaluated };
}

/* S3 at one date on one coin: every candidate's realized daily net (engine costs, by exit day) before the date,
   whether the pair passes the per-configuration checks, and its trades after the date where it does */
function taskC(c, task, opt) {
  const S = require('./screen.js'), E2 = require('./engine.js');
  const A = task.anchor, Eend = task.end;
  if (!eligibleAt(c, A, opt)) return { eligible: false };
  const h = histories(c, A, opt);
  if (h.span < opt.minDays * DAY) return { eligible: false };
  const sopt = { swingCombos: opt.swingCombos, swingMinTrades: 20, swingMinDays: opt.minDays, top: 5, coins: 0, seed: 7 };
  const dayA = Math.floor((A - opt.historyDays * DAY) / DAY);
  const out = [];
  for (const cfg of task.candidates) {
    const st = L.ruleOf(cfg.strategy), d = h.search[cfg.timeframe];
    if (!st || !d || d.c.length < 400) { out.push(null); continue; }
    const p = E2.paramsWithDefaults(st, cfg.params);
    if (st.valid && !st.valid(p)) { out.push(null); continue; }
    const sg = E2.normalizeSignals(st.signals(d, p, E2.ta), d.c.length);
    const bt = E2.backtest(d, sg, S.settings(cfg.exits, d), { from: 300, to: d.c.length - 1, fundBar: d._fund, equity: false });
    const daily = {};
    for (const t of bt.trades) { const k = Math.floor(t.xt / DAY) - dayA; daily[k] = (daily[k] || 0) + t.pct * 100; }
    let fx;
    try { fx = S.fixedTask({ tf: cfg.timeframe, strategy: cfg.strategy, params: cfg.params, exits: cfg.exits, series: [{ pair: c.pair, d }] }, sopt); } catch (e) { fx = { score: 0 }; }
    const pass = (fx.score || 0) > 0;
    out.push({ daily: Object.entries(daily).map(([k, v]) => [+k, +v.toFixed(2)]), trades: bt.trades.length, pass,
      oos: pass ? oosTrades(c, h, cfg, A, Eend, opt) : [] });
  }
  return { eligible: true, day_a: dayA, cand: out };
}

if (!isMainThread && workerData && workerData.s3 === 'exam') {
  const opt = workerData.opt, load = makeLoader(opt.data, opt.day0, opt.nd);
  parentPort.on('message', (task) => {
    if (!task) process.exit(0);
    const t0 = Date.now();
    let r;
    try {
      const c = load(task.pair);
      r = !c ? { eligible: false, error: 'no 2h candles' } : task.mode === 'c' ? taskC(c, task, opt) : taskA(c, task, opt);
    } catch (e) { r = { eligible: false, error: String(e && e.stack || e).slice(0, 400) }; }
    parentPort.postMessage({ id: task.id, pair: task.pair, anchor: task.anchor, seconds: Math.round((Date.now() - t0) / 100) / 10, ...r });
  });
}

// ------------------------------------------------------------------------------------------ main
function parseArgs() {
  const a = process.argv.slice(2), o = { mode: 'a', workers: os.cpus().length, swingCombos: 500 };
  for (let i = 0; i < a.length; i += 2) { const k = a[i].replace(/^--/, '').replace(/-([a-z])/g, (_, c) => c.toUpperCase()); o[k] = isNaN(+a[i + 1]) ? a[i + 1] : +a[i + 1]; }
  return o;
}

async function run(opt) {
  const an = JSON.parse(fs.readFileSync(opt.anchors, 'utf8'));
  Object.assign(opt, { historyDays: an.history_days, minDays: an.min_days, day0: an.day0, nd: an.nd });
  const pairs = fs.readFileSync(opt.pairsFile, 'utf8').split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
  const cand = opt.mode === 'c' ? JSON.parse(fs.readFileSync(opt.candidates, 'utf8')).anchors || {} : {};
  const tasks = [];
  let id = 0;
  for (const pair of pairs) for (const w of an.windows) {
    if (opt.only && !String(opt.only).split(',').includes(String(w.k))) continue;
    if (opt.mode === 'c' && !(cand[String(w.anchor)] || []).length) continue;
    tasks.push({ id: ++id, mode: opt.mode, pair, anchor: w.anchor, end: w.end, k: w.k, candidates: opt.mode === 'c' ? cand[String(w.anchor)] : undefined });
  }
  const out = { created: new Date().toISOString(), mode: opt.mode, pairs: pairs.length, tasks: tasks.length, results: [] };
  if (!tasks.length) { fs.writeFileSync(opt.out, JSON.stringify(out)); return out; }
  const t0 = Date.now();
  await new Promise((resolve) => {
    let next = 0, done = 0;
    const nw = Math.max(1, Math.min(opt.workers, tasks.length));
    for (let w = 0; w < nw; w++) {
      const wk = new Worker(__filename, { workerData: { s3: 'exam', opt } });
      const feed = () => { if (next < tasks.length) wk.postMessage(tasks[next++]); else wk.postMessage(null); };
      wk.on('message', (m) => {
        const t = tasks[m.id - 1];
        out.results.push({ pair: m.pair, anchor: m.anchor, k: t.k, ...m, id: undefined, candidates: undefined });
        done++;
        if (done % 25 === 0 || done === tasks.length) console.log(`${done}/${tasks.length} coin×date tasks (${Math.round((Date.now() - t0) / 1000)} s)`);
        feed();
      });
      wk.on('error', (e) => { console.error('worker', e.message); });
      wk.on('exit', () => { if (done >= tasks.length) resolve(); });
      feed();
    }
  });
  out.seconds = Math.round((Date.now() - t0) / 1000);
  fs.writeFileSync(opt.out, JSON.stringify(out));
  return out;
}

if (isMainThread && require.main === module) run(parseArgs()).then((o) => console.log(`exam ${o.mode}: ${o.tasks} tasks in ${o.seconds || 0} s`));
module.exports = { run, histories, eligibleAt, oosTrades, taskA, taskC, makeLoader, base };

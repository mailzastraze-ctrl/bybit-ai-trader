/* Autolab – old lab vs new lab on the same data and the same budget (owner's patch §8; docs/AUTOLAB.md §Сравнение).
 *
 *   old  the single-asset search that found the demo's champions (screener/single.js): uniform random draws of the
 *        screen's ten rules × 1h–12h × the screen's exits, no filters, judged on the whole discovery window
 *        (≥ 30 trades, in profit, PF ≥ 1.3, drawdown ≤ 35 %, both halves positive), the 3 best by Sharpe per asset
 *        (one per rule × timeframe) go to the holdout
 *   new  Autolab cycles with the same number of planned genomes in total
 * Both are judged by the same sealed-holdout exam and verdict (evalr.js), each with its own count of holdout looks.
 * --null: every asset's history is replaced by a null history first (no predictability anywhere): whatever either lab
 * still calls strong there is a false proof of profitability.
 *
 *   node screener/auto/bench.js --data DIR --out FILE [--per 600] [--cycles 3] [--null 1] [--workers N]
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const D = require('./data.js');
const G = require('./genome.js');
const V = require('./evalr.js');
const ST = require('./stats.js');
const L = require('./lib.js');
const R = require('../recheck.js');
const CY = require('./cycle.js');

const PROTO = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'research', 'auto', 'protocol.json'), 'utf8'));
const EXITS = [];
for (const sl of [1.5, 2, 2.5, 3, 4]) for (const tp of [0, 1.5, 2, 3, 4]) for (const tr of [0, 2, 3]) EXITS.push({ sl, tp, tr });

function oldGenome(rnd, pair) {
  const u = G.uniform(rnd);
  for (;;) {
    const g = G.random(rnd, { pair, kind: 'rule', hasFund: false }, (gene, opts) => (gene === 'nfilt' ? 0 : u(gene, opts)));
    const x = L.pick(rnd, EXITS);
    g.risk = { sl: x.sl, tp: x.tp, tr: x.tr, hold: 0 };
    if (G.validGenome(g)) return G.norm(g);
  }
}

function oldLab(assets, per, seed) {
  const t0 = process.cpuUsage(), w0 = Date.now();
  const out = { tests: 0, unique: 0, picks: 0, looks: 0, levels: { very_strong: 0, strong: 0, candidate: 0, fail: 0 }, found: [] };
  const until = Date.parse(PROTO.epochs.disc_end + 'T00:00:00Z');
  const keys = new Set();
  for (const asset of assets) {
    const rnd = L.mulberry32(L.seedOf('old', asset.pair, seed));
    const S = {};
    const ser = (tf) => S[tf] || (S[tf] = (() => { const d = D.series(asset, tf, until); return { d, w: D.windows(d, PROTO.epochs) }; })());
    if (!ser('1h').w.TV) continue;
    const cands = [];
    let n = 0, s = 0, s2 = 0;
    for (let i = 0; i < per; i++) {
      const g = oldGenome(rnd, asset.pair);
      out.tests++;
      const k = G.key(g);
      if (keys.has(k)) continue;
      keys.add(k); out.unique++;
      const { d, w } = ser(g.tf);
      if (!w.TV) continue;
      const r = V.bt(d, V.signalsOf(d, g), g, w.TV);
      const m = r.m;
      const x = m.sharpe / Math.sqrt(365); n++; s += x; s2 += x * x;
      if (m.trades < 30 || !(m.netPct > 0) || m.pf < 1.3 || m.maxDD > 35) continue;
      const mid = d.t[w.TV[0]] + (d.t[w.TV[1]] - d.t[w.TV[0]]) / 2;
      let a = 0, b = 0;
      for (const t of r.trades) { if (t.xt < mid) a += t.pct; else b += t.pct; }
      if (!(a > 0 && b > 0)) continue;
      cands.push({ g, k, sharpe: m.sharpe });
    }
    cands.sort((a, b) => b.sharpe - a.sharpe);
    const seen = new Set(), picks = [];
    for (const c of cands) { const f = `${c.g.rule}|${c.g.tf}`; if (seen.has(f)) continue; seen.add(f); picks.push(c); if (picks.length >= 3) break; }
    if (!picks.length) continue;
    const srVar = n > 1 ? Math.max(1e-8, (s2 - s * s / n) / (n - 1)) : 1 / 365;
    const exams = V.holdoutMany(asset, picks.map((p) => p.g), PROTO);
    picks.forEach((p, j) => {
      const { d, w } = ser(p.g.tf);
      const tv = V.bt(d, V.signalsOf(d, p.g), p.g, w.TV, { equity: true });
      const dr = L.dailyReturns(tv.eq, d.t, w.TV[0]);
      const ds = ST.dsr(dr.r, n, srVar);
      out.picks++; out.looks++;
      const e = exams[j];
      const vd = e.status === 'ok' ? V.verdict(e, { dsr: { p: ds.dsr } }, PROTO, out.looks) : { level: 'fail' };
      out.levels[vd.level]++;
      if (vd.level !== 'fail') out.found.push({ pair: asset.pair, desc: G.describe(p.g), level: vd.level, h: e.h, p_null: e.p_null });
    });
  }
  const cu = process.cpuUsage(t0);
  out.cpu_s = +((cu.user + cu.system) / 1e6).toFixed(1);
  out.wall_s = Math.round((Date.now() - w0) / 1000);
  return out;
}

async function newLab(dataDir, assets, per, cycles, workers, tmp) {
  const state = path.join(tmp, 'state'), rep = path.join(tmp, 'rep');
  fs.rmSync(tmp, { recursive: true, force: true });
  const budget = Math.round(per * assets.length / cycles);
  const w0 = Date.now();
  await CY.local({ state, data: dataDir, report: rep, budget, cycles, workers, work: path.join(tmp, 'work'), 'deadline-min': 600, pairs: assets.map((a) => a.pair).join(',') });
  const ledger = JSON.parse(fs.readFileSync(path.join(state, 'ledger.json'), 'utf8'));
  const hold = JSON.parse(fs.readFileSync(path.join(state, 'holdout.json'), 'utf8'));
  const mem = CY.memory(state);
  const out = { tests: mem.length, planned: ledger.cycles.reduce((a, c) => a + c.planned, 0), unique: new Set(mem.map((r) => r.k)).size,
    r1: ledger.cycles.reduce((a, c) => a + c.r1, 0), r2: ledger.cycles.reduce((a, c) => a + c.r2, 0), looks: ledger.looks,
    levels: { very_strong: 0, strong: 0, candidate: 0, fail: 0 }, found: [], cpu_s: +ledger.cycles.reduce((a, c) => a + c.cpu_s, 0).toFixed(1),
    wall_s: Math.round((Date.now() - w0) / 1000), learner: ledger.cycles.map((c) => c.learner) };
  for (const h of hold) { out.levels[h.verdict.level]++; if (h.verdict.level !== 'fail') out.found.push({ pair: h.pair, desc: G.describe(h.g), level: h.verdict.level, h: h.h, p_null: h.p_null }); }
  return out;
}

function rates(x) {
  const good = x.levels.very_strong + x.levels.strong;
  return { per1000_tests: +(good / Math.max(1, x.tests) * 1000).toFixed(3), per_cpu_hour: +(good / Math.max(1e-9, x.cpu_s / 3600)).toFixed(3),
    tests_per_cpu_hour: Math.round(x.tests / Math.max(1e-9, x.cpu_s / 3600)), candidates_per1000: +((good + x.levels.candidate) / Math.max(1, x.tests) * 1000).toFixed(3) };
}

async function main() {
  const a = process.argv.slice(2), o = { per: 600, cycles: 6, null: 0 };
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = isNaN(+a[i + 1]) ? a[i + 1] : +a[i + 1];
  if (o.baseline) return require('./bench-paired').paired(o);
  let dir = o.data;
  const tmp = o.tmp || path.join(os.tmpdir(), 'autolab-bench-' + process.pid);
  let pairs = D.listPairs(dir);
  if (o.null) {   // a null copy of the data folder: each asset's 1h history mirrored with random signs (recheck.js)
    const nd = path.join(tmp, 'nulldata');
    fs.mkdirSync(nd, { recursive: true });
    const cov = [];
    for (const pair of pairs) {
      const as = D.loadAsset(dir, pair);
      if (!as || !as.quality.ok) continue;
      const raw = R.nullHistory(as.d, L.seedOf('null', pair) % 100000 + 1);
      fs.writeFileSync(path.join(nd, D.seriesFile(pair, 'recent')), JSON.stringify({ t: raw.t, o: raw.o, h: raw.h, l: raw.l, c: raw.c, v: raw.v, fund: as.fund || undefined, pair, base_minutes: 60 }));
      cov.push({ pair, ok: true });
    }
    fs.writeFileSync(path.join(nd, 'coverage-0.json'), JSON.stringify(cov));
    dir = nd; pairs = cov.map((c) => c.pair);
  }
  // only the assets both labs can search: good data and ≥ min_disc_days of discovery history
  const until = Date.parse(PROTO.epochs.disc_end + 'T00:00:00Z');
  const assets = pairs.map((p) => D.loadAsset(dir, p)).filter((x) => x && x.quality.ok && D.windows(D.series(x, '1h', until), PROTO.epochs).TV);
  const old = oldLab(assets, o.per, 1);
  const neu = await newLab(dir, assets, o.per, o.cycles, o.workers, path.join(tmp, 'new'));
  const res = { created: new Date().toISOString(), null: !!o.null, assets: assets.map((x) => x.pair), per_asset: o.per, cycles: o.cycles,
    old: { ...old, rates: rates(old) }, new: { ...neu, rates: rates(neu) } };
  fs.mkdirSync(path.dirname(o.out), { recursive: true });
  fs.writeFileSync(o.out, JSON.stringify(res));
  console.log(`bench${o.null ? ' (null markets)' : ''}: ${assets.length} assets; old ${old.tests} tests, ${old.levels.very_strong + old.levels.strong} strong, ` +
    `${old.cpu_s} cpu-s; new ${neu.tests} tests, ${neu.levels.very_strong + neu.levels.strong} strong, ${neu.cpu_s} cpu-s`);
}

if (require.main === module) main().then(() => process.exit(0));
module.exports = { oldLab, newLab, rates, oldGenome };

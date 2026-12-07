/* Autolab – the orchestrator (docs/AUTOLAB.md). One cycle = plan → shards → learn.
 *
 *   node screener/auto/cycle.js plan  --state DIR --out plan.json [--budget N] [--shards 12] [--seed S] [--run ID]
 *   node screener/auto/cycle.js shard --plan plan.json --shard K --data DIR --out res.json [--workers N] [--deadline-min M]
 *   node screener/auto/cycle.js learn --state DIR --plan plan.json --results DIR --report DIR [--run ID]
 *   node screener/auto/cycle.js local --state DIR --data DIR --report DIR [--budget N] [--cycles C]   (all three in one process)
 *
 * State (DIR): learner.json, ledger.json, holdout.json, forward.json, memory/cNNNNNN.jsonl.gz (append-only, one file per
 * cycle). `learn` is idempotent: a cycle already ingested is skipped, so a repeated or recovered run never counts twice.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const LR = require('./learner.js');
const G = require('./genome.js');
const SH = require('./shard.js');
const V = require('./evalr.js');
const RP = require('./report.js');
const L = require('./lib.js');

const ROOT = path.join(__dirname, '..', '..');
const PROTO = path.join(ROOT, 'research', 'auto', 'protocol.json');
const VERSION = 'autolab-1';

function args() {
  const a = process.argv.slice(3), o = {};
  for (let i = 0; i < a.length; i++) { const k = a[i].replace(/^--/, ''); const v = a[i + 1]; if (v === undefined || v.startsWith('--')) o[k] = true; else { o[k] = isNaN(+v) ? v : +v; i++; } }
  return o;
}
const readJ = (f, dflt) => (fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : dflt);
const writeJ = (f, x) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, JSON.stringify(x)); };

function loadState(dir, proto) {
  const st = {
    learner: readJ(path.join(dir, 'learner.json'), null) || LR.fresh(proto),
    ledger: readJ(path.join(dir, 'ledger.json'), { v: 1, cycles: [], ingested: [], looks: 0, assets: {}, families: {}, champions: {} }),
    holdout: readJ(path.join(dir, 'holdout.json'), []),
    forward: readJ(path.join(dir, 'forward.json'), []),
  };
  return st;
}
function saveState(dir, st) {
  writeJ(path.join(dir, 'learner.json'), st.learner);
  writeJ(path.join(dir, 'ledger.json'), st.ledger);
  writeJ(path.join(dir, 'holdout.json'), st.holdout);
  writeJ(path.join(dir, 'forward.json'), st.forward);
}

/* every key ever evaluated (memory files), with the pair it belongs to */
function memory(dir) {
  const out = [];
  const md = path.join(dir, 'memory');
  if (!fs.existsSync(md)) return out;
  for (const f of fs.readdirSync(md).filter((x) => x.endsWith('.jsonl.gz')).sort()) {
    for (const line of zlib.gunzipSync(fs.readFileSync(path.join(md, f))).toString().split('\n')) if (line) out.push(JSON.parse(line));
  }
  return out;
}

/* the 12 demo strategies as genomes (config/demo-approvals.json) – for the comparison in the evidence packages */
function champions() {
  const f = path.join(ROOT, 'config', 'demo-approvals.json');
  if (!fs.existsSync(f)) return [];
  const a = JSON.parse(fs.readFileSync(f, 'utf8')), out = [];
  for (const [pair, id] of Object.entries(a.approved || {})) {
    const c = (a.coins[pair] || []).find((x) => x.id === id) || (a.coins[pair] || [])[0];
    if (!c || !G.TFS.includes(c.timeframe) || !G.RULES.includes(c.strategy)) continue;
    const g = G.norm({ v: 1, kind: 'rule', pair, tf: c.timeframe, rule: c.strategy, params: { ...c.params }, filters: {}, risk: { sl: c.exits.sl, tp: c.exits.tp || 0, tr: c.exits.tr || 0, hold: c.exits.hold || 0 } });
    out.push({ id, pair, g, name: `${pair.split('/')[0]} ${c.name} ${c.timeframe}` });
  }
  return out;
}

/* assets: from the ledger (seen by earlier cycles) or, the first time, from the universe's shard map */
function assetList(st, nShards, dataDir) {
  const out = new Map();
  for (const [pair, a] of Object.entries(st.ledger.assets)) out.set(pair, { pair, shard: (a.shard ?? 0) % nShards, hasFund: !!a.hasFund, discOk: a.discOk !== false && a.quality_ok !== false && !a.missing });
  if (dataDir) {   // local runs: the assets of the data folder
    for (const pair of require('./data.js').listPairs(dataDir)) if (!out.has(pair)) out.set(pair, { pair, shard: 0, hasFund: true, discOk: true });
    return [...out.values()];
  }
  const add = (pair, shard) => { if (!out.has(pair)) out.set(pair, { pair, shard: shard % nShards, hasFund: true, discOk: true }); };
  const inst = readJ(path.join(ROOT, 'research', 'universe', 'instruments.json'), { crypto: [] });
  for (const c of inst.crypto || []) if (c.shard != null) add(c.pair, c.shard);
  const na = readJ(path.join(ROOT, 'research', 'newassets', 'list.json'), { assets: [] });
  for (const c of na.assets || []) if (c.kind === 'young' && c.shard != null) add(c.pair, c.shard);
  return [...out.values()];
}

/* ------------------------------------------------------------------ plan */
function makePlan(o) {
  const proto = readJ(PROTO);
  const st = loadState(o.state, proto);
  const nShards = +o.shards || 12;
  const cycle = st.learner.cycle + 1;
  const seed = o.seed != null ? +o.seed : L.seedOf('autolab', cycle);
  const assets = assetList(st, nShards, o['plan-data']).filter((a) => !o.pairs || String(o.pairs).split(',').includes(a.pair));
  const mem = memory(o.state);
  const known = new Set(mem.map((r) => r.k));
  const patterns = {};
  for (const [pair, a] of Object.entries(st.ledger.assets)) if (a.patterns && a.patterns.length) patterns[pair] = a.patterns;
  const items = LR.plan(st.learner, proto, assets, +o.budget || 6000, seed, known, patterns);
  const rnd = L.mulberry32(seed ^ 0x5bd1e995);
  const shardOf = new Map(assets.map((a) => [a.pair, a.shard]));
  const shards = {};
  const job = (pair) => {
    const s = String(shardOf.get(pair));
    shards[s] = shards[s] || [];
    let j = shards[s].find((x) => x.pair === pair);
    if (!j) {
      const la = st.ledger.assets[pair] || {};
      j = { pair, items: [], trials: la.trials || { n: 0, s: 0, s2: 0 }, holdout: [], forward: [], champions: [], mine: !la.mined || la.mined !== la.version };
      shards[s].push(j);
    }
    return j;
  };
  for (const it of items) job(it.g.pair).items.push(it);
  // re-check rejected or missing assets now and then (new month of data, new quality rules): a job without genomes
  const QA = require('./data.js').QA_VERSION;
  for (const [pair, la] of Object.entries(st.ledger.assets)) {
    if (!shardOf.has(pair) || (la.quality_ok && la.discOk && !la.missing)) continue;
    if ((la.qa || 0) < QA || cycle - (la.checked || 0) >= 12) job(pair);
  }
  // the holdout: the best of the queue (learn step), ≤ budget per cycle and per asset; an exam that does not come back
  // (a failed shard) leaves its entry in the queue for the next plan
  const H = proto.holdout;
  const mature = proto.holdout.mature_cycles || 0;
  const queue = (st.ledger.queue || []).filter((q) => shardOf.has(q.pair) && cycle - (q.born || q.cycle) > mature);
  const rank = queue.length ? SH.pareto(queue.map((q) => q.rec)) : [];
  const order = queue.map((q, i) => ({ q, i })).sort((a, b) => rank[a.i] - rank[b.i] ||
    ((b.q.rec.r1.tpm >= 15 && b.q.rec.tv.pf >= 1.2) - (a.q.rec.r1.tpm >= 15 && a.q.rec.tv.pf >= 1.2)) || b.q.rec.tv.sharpe - a.q.rec.tv.sharpe);
  const perAsset = {};
  let taken = 0;
  for (const { q } of order) {
    if (taken >= H.budget_per_cycle) break;
    if ((perAsset[q.pair] || 0) >= H.budget_per_asset_per_cycle) continue;
    perAsset[q.pair] = (perAsset[q.pair] || 0) + 1; taken++;
    const j = job(q.pair);
    (j.holdout = j.holdout || []).push({ k: q.k, g: q.g, family: q.family, rec: q.rec });
  }
  for (const f of st.forward) if (shardOf.has(f.g.pair)) job(f.g.pair).forward.push({ k: f.k, g: f.g, freeze: f.freeze });
  for (const c of champions()) if (shardOf.has(c.pair) && (!st.ledger.champions[c.id] || st.ledger.champions[c.id].version !== (st.ledger.assets[c.pair] || {}).version)) job(c.pair).champions.push(c);
  const known_in_shard = {};
  for (const r of mem) { const s = shardOf.get(r.p); if (s == null) continue; (known_in_shard[s] = known_in_shard[s] || []).push(r.k); }
  const plan = { version: VERSION, cycle, seed, created: new Date().toISOString(), run: o.run || null, proto, budget: +o.budget || 6000,
    weight: st.learner.weight, looks_before: st.ledger.looks, diagWeights: LR.diagWeights(st.learner, rnd), shards, known_in_shard,
    groups: items.reduce((a, x) => (a[x.grp] = (a[x.grp] || 0) + 1, a), {}) };
  writeJ(o.out, plan);
  console.log(`autolab plan: cycle ${cycle}, ${items.length} genomes on ${Object.values(shards).reduce((s, x) => s + x.length, 0)} assets in ` +
    `${Object.keys(shards).length} shards, groups ${JSON.stringify(plan.groups)}, learner weight ${st.learner.weight.toFixed(2)}`);
  return plan;
}

/* ------------------------------------------------------------------ learn */
function compact(r) {
  const o = { k: r.k, c: r.cycle, op: r.op, g2: r.grp, pa: r.parent || undefined, p: r.pair, tf: r.tf, kd: r.kind, s: r.stage, w: r.why || undefined };
  if (r.r0) o.r0 = [r.r0.trades, r.r0.sharpe];
  if (r.r1) o.r1 = [r.r1.trades, r.r1.net, r.r1.pf, r.r1.dd, r.r1.sharpe, r.r1.tpm];
  if (r.v) o.v = [r.v.trades, r.v.net, r.v.pf, r.v.sharpe];
  if (r.stage >= 2) o.g = r.g;
  return o;
}

function learn(o) {
  const proto = readJ(PROTO);
  const st = loadState(o.state, proto);
  const plan = readJ(o.plan);
  const tag = `c${plan.cycle}|${plan.seed}`;
  if (st.ledger.ingested.includes(tag)) { console.log(`autolab learn: cycle ${plan.cycle} already ingested – nothing to do`); return null; }
  if (plan.cycle !== st.learner.cycle + 1) console.log(`autolab learn: plan cycle ${plan.cycle} after state cycle ${st.learner.cycle} (recovered run)`);
  const files = fs.existsSync(o.results) ? fs.readdirSync(o.results, { recursive: true }).filter((f) => /\.json$/.test(f) || /\.partial\.jsonl$/.test(f)) : [];
  const assets = new Map();
  let cpu = 0, wall = 0;
  for (const f of files) {
    const full = path.join(o.results, f);
    if (f.endsWith('.partial.jsonl')) {
      for (const line of fs.readFileSync(full, 'utf8').split('\n')) { if (!line.trim()) continue; try { const r = JSON.parse(line); if (r.cycle === plan.cycle && !assets.has(r.pair)) assets.set(r.pair, r); } catch { /* torn line */ } }
      continue;
    }
    const x = JSON.parse(fs.readFileSync(full, 'utf8'));
    if (x.cycle !== plan.cycle || !x.assets) continue;
    for (const a of x.assets) assets.set(a.pair, a);
    wall = Math.max(wall, x.wall_s || 0);
  }
  const recs = [], ab = [], abl = [], patterns = {}, exams = [];
  for (const a of assets.values()) {
    cpu += a.cpu_s || 0;
    const la = st.ledger.assets[a.pair] || (st.ledger.assets[a.pair] = {});
    const shard = Object.keys(plan.shards).find((s) => plan.shards[s].some((j) => j.pair === a.pair));
    Object.assign(la, { checked: plan.cycle, qa: a.quality ? a.quality.qa : la.qa, trimmed: a.quality ? a.quality.trimmed : la.trimmed, shard: shard != null ? +shard : la.shard, version: a.version || la.version, hasFund: a.hasFund, span: a.span,
      quality_ok: a.quality ? a.quality.ok : la.quality_ok, quality: a.quality ? { ok: a.quality.ok, why: a.quality.why, gap_share: a.quality.gap_share } : la.quality,
      disc_days: a.disc_days, discOk: a.discOk, missing: !!a.missing, error: a.error || undefined });
    if (a.trials) { const t = la.trials || { n: 0, s: 0, s2: 0 }; la.trials = { n: t.n + a.trials.n, s: t.s + a.trials.s, s2: t.s2 + a.trials.s2 }; }
    if (a.patterns) { la.mined = a.version; la.patterns = a.patterns.patterns; patterns[a.pair] = a.patterns.hints; }
    if (a.pbo != null) la.pbo = { cycle: plan.cycle, pbo: a.pbo, k: a.pbo_k };
    for (const r of a.recs) { r.cycle = plan.cycle; recs.push(r); }
    ab.push(...a.ab); abl.push(...a.abl);
    for (const h of a.holdout) exams.push({ ...h, pair: a.pair });
    for (const c of a.champions || []) if (c.r) st.ledger.champions[c.id] = { version: a.version, d0: c.d0, r: c.r, h: c.h };
    for (const f of a.forward || []) { const e = st.forward.find((x) => x.k === f.k); if (e) e.last = { cycle: plan.cycle, ...f }; }
  }
  // memory first (append-only), then the learner (discovery results only), then the holdout ledger
  const md = path.join(o.state, 'memory');
  fs.mkdirSync(md, { recursive: true });
  const memFile = path.join(md, `c${String(plan.cycle).padStart(6, '0')}.jsonl.gz`);
  if (!fs.existsSync(memFile)) fs.writeFileSync(memFile, zlib.gzipSync(recs.map((r) => JSON.stringify(compact(r))).join('\n') + '\n'));
  const lu = LR.update(st.learner, proto, recs.map((r) => ({ k: r.k, g: r.g, op: r.op, grp: r.grp, stage: r.stage, r1: r.r1, v: r.v, tv: r.tv })), ab, abl, patterns, plan.cycle);
  // the queue for the holdout: every R2 passer of this cycle whose family never looked at the holdout
  const queue = st.ledger.queue || (st.ledger.queue = []);
  for (const e of exams) { st.ledger.families[e.family] = plan.cycle; }
  st.ledger.queue = queue.filter((q) => !exams.some((e) => e.k === q.k) && !st.ledger.families[q.family]);
  // one entry per family: the best member by discovery score; a family matures for `mature_cycles` before its one look,
  // so the look goes to the family's best configuration found on discovery data, not to the first one
  const byFam = new Map(st.ledger.queue.map((q) => [q.family, q]));
  for (const r of recs) {
    if (r.stage < 3 || !r.g) continue;
    const family = SH.famKey(r.g);
    if (st.ledger.families[family]) continue;
    const entry = { k: r.k, g: r.g, pair: r.pair, family, cycle: plan.cycle, score: LR.score(r),
      rec: { k: r.k, g: r.g, cycle: plan.cycle, op: r.op, grp: r.grp, parent: r.parent, diagnosis: r.diagnosis, r0: r.r0, r1: r.r1, v: r.v, tv: r.tv,
        stress: r.stress, neighbors: r.neighbors, dsr: r.dsr, null_tv: r.null_tv } };
    const old = byFam.get(family);
    if (!old) { byFam.set(family, entry); st.ledger.queue.push(entry); }
    else if (entry.score > (old.score || -Infinity)) { const born = old.born || old.cycle; Object.assign(old, entry, { born }); }
  }
  for (const q of st.ledger.queue) if (q.born == null) q.born = q.cycle;
  st.ledger.queue = st.ledger.queue.slice(-400);
  st.ledger.looks += exams.length;
  const newEvidence = [];
  for (const e of exams) {
    const vd = e.exam.status === 'ok' ? V.verdict(e.exam, e.rec, proto, st.ledger.looks) : { level: 'fail', label: 'мало данных', why: [e.exam.status] };
    const row = { k: e.k, pair: e.pair, cycle: plan.cycle, g: e.rec.g, verdict: vd, h: e.exam.h, p_null: e.exam.p_null, nulls: e.exam.nulls,
      boot: e.exam.boot, stress: e.exam.stress, ruin: e.exam.ruin, years: e.exam.years, dsr: e.rec.dsr, looks: st.ledger.looks };
    st.holdout.push(row);
    if (vd.level !== 'fail') newEvidence.push({ e, vd });
    if ((vd.level === 'strong' || vd.level === 'very_strong') && !st.forward.some((f) => f.k === e.k)) st.forward.push({ k: e.k, g: e.rec.g, freeze: Date.now(), cycle: plan.cycle, level: vd.level });
  }
  // efficiency of this cycle
  const evals = recs.length, by = (f) => recs.filter(f).length;
  const cycleRow = { cycle: plan.cycle, run: o.run || plan.run, at: new Date().toISOString(), seed: plan.seed, planned: Object.values(plan.shards).reduce((s, x) => s + x.reduce((t, j) => t + j.items.length, 0), 0),
    evaluated: evals, unique: new Set(recs.map((r) => r.k)).size, r0: by((r) => r.stage >= 1), r1: by((r) => r.stage >= 2), r2: by((r) => r.stage >= 3),
    holdout: exams.length, holdout_pass: newEvidence.length, queue: st.ledger.queue.length, cpu_s: +cpu.toFixed(1), wall_s: wall, assets: assets.size,
    assets_planned: Object.values(plan.shards).reduce((s, x) => s + x.length, 0), learner: { weight: +lu.weight.toFixed(3), lift: lu.lift, decision: lu.decision },
    groups: ['control', 'explore', 'guided', 'transfer', 'corrective', 'ablate'].reduce((acc, g) => { const x = recs.filter((r) => r.grp === g); acc[g] = { n: x.length, r1: x.filter((r) => r.stage >= 2).length, r2: x.filter((r) => r.stage >= 3).length }; return acc; }, {}) };
  st.ledger.cycles.push(cycleRow);
  st.ledger.cycles = st.ledger.cycles.slice(-500);
  st.ledger.ingested.push(tag);
  st.ledger.ingested = st.ledger.ingested.slice(-500);
  saveState(o.state, st);
  if (o.report) RP.write(o.report, { proto, st, plan, recs, ab, abl, exams, newEvidence, cycleRow, champions: champions(), mem: memory(o.state) });
  console.log(`autolab learn: cycle ${plan.cycle}: ${evals} experiments (${cycleRow.r1} R1, ${cycleRow.r2} R2), ${exams.length} holdout looks ` +
    `(total ${st.ledger.looks}), ${newEvidence.length} passed something, learner weight ${lu.weight.toFixed(2)} (${lu.decision}, lift ${lu.lift == null ? '—' : lu.lift.toFixed(2)})`);
  return { cycleRow, newEvidence };
}

async function local(o) {
  const cycles = +o.cycles || 1;
  const work = o.work || path.join(o.state, '..', 'work');
  for (let c = 0; c < cycles; c++) {
    fs.mkdirSync(work, { recursive: true });
    const planF = path.join(work, 'plan.json'), resD = path.join(work, 'results');
    fs.rmSync(resD, { recursive: true, force: true });
    fs.mkdirSync(resD, { recursive: true });
    const plan = makePlan({ ...o, out: planF, shards: o.shards || 1, 'plan-data': o.data });
    for (const s of Object.keys(plan.shards)) await SH.runShard({ plan: planF, shard: s, data: o.data, out: path.join(resD, `res-${s}.json`), workers: o.workers, 'deadline-min': o['deadline-min'] || 600, nulls: o.nullsFirst ? { nullsFirst: +o.nullsFirst, nullsMore: +o.nullsMore || +o.nullsFirst } : undefined });
    learn({ ...o, plan: planF, results: resD });
  }
}

if (require.main === module) {
  const cmd = process.argv[2], o = args();
  if (cmd === 'plan') makePlan(o);
  else if (cmd === 'shard') SH.runShard(o).then(() => process.exit(0));
  else if (cmd === 'learn') learn(o);
  else if (cmd === 'local') local(o).then(() => process.exit(0));
  else { console.error('usage: cycle.js plan|shard|learn|local …'); process.exit(2); }
}

module.exports = { makePlan, learn, local, loadState, memory, champions, assetList, compact, VERSION };

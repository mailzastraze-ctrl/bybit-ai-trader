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
const PF = require('./portfolio.js');
const ST = require('./stats.js');
const D = require('./data.js');

const ROOT = path.join(__dirname, '..', '..');
const PROTO = path.join(ROOT, 'research', 'auto', 'protocol.json');
const APPROVALS = path.join(ROOT, 'config', 'demo-approvals.json');
const VERSION = 'autolab-2';

function args() {
  const a = process.argv.slice(3), o = {};
  for (let i = 0; i < a.length; i++) { const k = a[i].replace(/^--/, ''); const v = a[i + 1]; if (v === undefined || v.startsWith('--')) o[k] = true; else { o[k] = isNaN(+v) ? v : +v; i++; } }
  return o;
}
const readJ = (f, dflt) => (fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : dflt);
function atomic(f, data) {
  fs.mkdirSync(path.dirname(f), { recursive: true });
  const tmp = f + '.' + process.pid + '.tmp';
  fs.writeFileSync(tmp, data); fs.renameSync(tmp, f);
}
const writeJ = (f, x) => atomic(f, JSON.stringify(x));
const STATE_FILES = ['learner', 'ledger', 'holdout', 'forward'];
function recoverState(dir) {
  const pending = path.join(dir, '.commit');
  const ready = path.join(pending, 'ready');
  if (!fs.existsSync(ready)) return;
  const { memoryFile } = readJ(ready);
  if (memoryFile && /^c\d+\.jsonl\.gz$/.test(memoryFile)) {
    const source = path.join(pending, memoryFile);
    if (fs.existsSync(source)) {
      const memory = path.join(dir, 'memory');
      fs.mkdirSync(memory, { recursive: true });
      fs.renameSync(source, path.join(memory, memoryFile));
    }
  }
  for (const k of STATE_FILES) {
    const f = k + '.json';
    if (fs.existsSync(path.join(pending, f))) fs.renameSync(path.join(pending, f), path.join(dir, f));
  }
  fs.rmSync(pending, { recursive: true });
}

function loadState(dir, proto) {
  recoverState(dir);
  const st = {
    learner: readJ(path.join(dir, 'learner.json'), null) || LR.fresh(proto),
    ledger: readJ(path.join(dir, 'ledger.json'), { v: 1, cycles: [], ingested: [], looks: 0, assets: {}, families: {}, champions: {} }),
    holdout: readJ(path.join(dir, 'holdout.json'), []),
    forward: readJ(path.join(dir, 'forward.json'), []),
  };
  if (st.ledger.v < 3) {
    const families = {};
    for (const [f, cycle] of Object.entries(st.ledger.families || {})) families[SH.canonicalFamily(f)] = cycle;
    st.ledger.families = families;
    const queue = new Map();
    for (const q of st.ledger.queue || []) {
      q.family = SH.famKey(q.g);
      if (!families[q.family] && (!queue.has(q.family) || q.score > queue.get(q.family).score)) queue.set(q.family, q);
    }
    st.ledger.queue = [...queue.values()]; st.ledger.v = 3;
  }
  LR.migrate(st.learner);
  return st;
}
function saveState(dir, st, recs) {
  const pending = path.join(dir, '.commit');
  const memoryFile = `c${String(st.learner.cycle).padStart(6, '0')}.jsonl.gz`;
  for (const k of STATE_FILES) writeJ(path.join(pending, k + '.json'), st[k]);
  atomic(path.join(pending, memoryFile), zlib.gzipSync(recs.map(r => JSON.stringify(compact(r))).join('\n') + '\n'));
  writeJ(path.join(pending, 'ready'), { memoryFile });
  recoverState(dir);
}

/* every key ever evaluated (memory files), with the pair it belongs to */
function* memoryRows(dir) {
  const md = path.join(dir, 'memory');
  if (!fs.existsSync(md)) return;
  for (const f of fs.readdirSync(md).filter((x) => x.endsWith('.jsonl.gz')).sort()) {
    for (const line of zlib.gunzipSync(fs.readFileSync(path.join(md, f))).toString().split('\n')) if (line) yield JSON.parse(line);
  }
}
const memory = dir => Array.from(memoryRows(dir));

/* Current approved demo strategies as genomes (config/demo-approvals.json) – for the comparison in the evidence packages */
function champions() {
  if (!fs.existsSync(APPROVALS)) return [];
  const a = readJ(APPROVALS), out = [];
  const approved = { ...(a.experimental?.approved || {}), ...a.approved };
  for (const [pair, id] of Object.entries(approved).sort(([a], [b]) => a.localeCompare(b))) {
    const c = (a.coins[pair] || []).find(x => x.id === id);
    const supported = c && G.TFS.includes(c.timeframe) && (G.RULES.includes(c.strategy) || c.strategy === 'external_frozen');
    const g = supported ? G.norm({ v: 1, kind: 'rule', pair, tf: c.timeframe, rule: c.strategy, params: { ...c.params },
      filters: { ...c.filters }, risk: { sl: c.exits.sl, tp: c.exits.tp || 0, tr: c.exits.tr || 0, hold: c.exits.hold || 0 } }) : null;
    out.push({ id, pair, g, name: c ? `${pair.split('/')[0]} ${c.name} ${c.timeframe}` : pair });
  }
  return out;
}

// A historical benchmark runs from a scratch checkout. Both arms read the same approvals file.
function linkBenchmarkApprovals(checkout) {
  const parent = path.join(checkout, 'config');
  fs.mkdirSync(parent);
  if (fs.existsSync(APPROVALS)) fs.symlinkSync(APPROVALS, path.join(parent, path.basename(APPROVALS)));
}

// Pinned research observations for members absent from a market-data shard. Accept only exact approved
// configurations and the same registered epochs. Explicit null-market runs always use their own reference curves.
function referenceCurves(plan, observed) {
  if (!plan.useReference) return observed;
  const file = path.join(__dirname, 'roster-reference.json.gz');
  if (!fs.existsSync(file)) return observed;
  const ref = JSON.parse(zlib.gunzipSync(fs.readFileSync(file)));
  if (ref.epochs !== L.keyOf(plan.proto.epochs) || ref.engine !== referenceVersion()) return observed;
  const out = { ...observed };
  for (const c of plan.roster || []) {
    const fallback = ref.curves[c.id];
    if (!c.g || !fallback || fallback.genome !== G.key(c.g)) continue;
    const current = out[c.id]?.genome === fallback.genome ? out[c.id] : {};
    out[c.id] = { ...fallback, ...current, TV: current.TV || fallback.TV, H: current.H || fallback.H };
  }
  return out;
}

function referenceVersion() {
  return L.sha(['../engine.js', '../screen.js', '../combo.js', '../external-models.js', '../prehistory.js', 'genome.js', 'data.js', 'evalr.js', 'lib.js']
    .map(f => L.sha(fs.readFileSync(path.join(__dirname, f), 'utf8'))).join('|'));
}
function buildReference(o) {
  const proto = readJ(PROTO), curves = {};
  for (const c of champions()) {
    const asset = D.loadAsset(o.data, c.pair);
    if (!c.g || !asset?.quality.ok) throw new Error('Missing reference history: ' + c.pair);
    const TV = V.dailyOn(asset, c.g, proto, 'TV'), H = V.dailyOn(asset, c.g, proto, 'H');
    if (!TV || !H) throw new Error('Incomplete reference calendar: ' + c.pair);
    curves[c.id] = { genome: G.key(c.g), version: asset.version, TV, H };
  }
  fs.writeFileSync(o.out, zlib.gzipSync(JSON.stringify({ epochs: L.keyOf(proto.epochs), engine: referenceVersion(), curves })));
}

/* assets: from the ledger (seen by earlier cycles) or, the first time, from the universe's shard map */
function assetList(st, nShards, dataDir) {
  const out = new Map();
  for (const [pair, a] of Object.entries(st.ledger.assets)) out.set(pair, { pair, shard: (a.shard ?? 0) % nShards, hasFund: !!a.hasFund, hasOI: !!a.hasOI, profile: a.profile, discOk: a.discOk !== false && a.quality_ok !== false && !a.missing });
  if (dataDir) {   // local runs: the assets of the data folder
    const epochs = readJ(PROTO).epochs;
    for (const pair of D.listPairs(dataDir)) if (!out.has(pair)) {
      const until = Date.parse(epochs.disc_end), asset = D.loadAsset(dataDir, pair, until);
      const discovery = asset && D.series(asset, '1h', until);
      out.set(pair, { pair, shard: 0, hasFund: !!discovery?._fundEvents, hasOI: !!discovery?._oiEvents,
        discOk: !!asset?.quality.ok && !!D.windows(discovery, epochs).TV });
    }
    return [...out.values()].sort((a, b) => a.pair.localeCompare(b.pair));
  }
  const add = (pair, shard) => { if (!out.has(pair)) out.set(pair, { pair, shard: shard % nShards, hasFund: false, hasOI: false, discOk: true }); };
  const inst = readJ(path.join(ROOT, 'research', 'universe', 'instruments.json'), { crypto: [] });
  for (const c of inst.crypto || []) if (c.shard != null) add(c.pair, c.shard);
  const na = readJ(path.join(ROOT, 'research', 'newassets', 'list.json'), { assets: [] });
  for (const c of na.assets || []) if (c.kind === 'young' && c.shard != null) add(c.pair, c.shard);
  return [...out.values()].sort((a, b) => a.pair.localeCompare(b.pair));
}

/* ------------------------------------------------------------------ plan */
function makePlan(o) {
  const proto = readJ(PROTO);
  if (o['legacy-search']) proto.search.structural_share = 0;
  const st = loadState(o.state, proto);
  const nShards = +o.shards || 12;
  const cycle = st.learner.cycle + 1;
  const seed = o.seed != null ? +o.seed : L.seedOf('autolab', cycle);
  const replayFile = path.join(__dirname, 'replay-nominations.json');
  const replay = !o['plan-data'] && fs.existsSync(replayFile) ? readJ(replayFile).nominations : [];
  const nativePairs = new Set(replay.filter(r => r.source === 'bybit').map(r => r.g.pair));
  const assets = assetList(st, nShards, o['plan-data']).filter((a) => !o.pairs || String(o.pairs).split(',').includes(a.pair));
  // These pairs have native data independent of the legacy archive's quality record. The shard still applies all QA.
  for (const a of assets) if (nativePairs.has(a.pair)) a.discOk = true;
  const shardOf = new Map(assets.map(a => [a.pair, a.shard]));
  const known = new Set(), known_in_shard = {}, regions = new Map(), trialCounts = new Map();
  for (const r of memoryRows(o.state)) {
    if (r.c >= cycle) continue; // a pre-upgrade crash could leave an uncommitted memory file
    const shard = shardOf.get(r.p);
    if (shard == null) continue;
    known.add(r.k);
    if (r.r0) trialCounts.set(r.p, (trialCounts.get(r.p) || 0) + 1);
    (known_in_shard[shard] ||= []).push(r.k);
    if (r.c >= cycle - 12) LR.observeRegion(regions, r);
  }
  const patterns = {};
  for (const [pair, a] of Object.entries(st.ledger.assets)) if (a.patterns && a.patterns.length) patterns[pair] = a.patterns;
  const proposals = {};
  const items = LR.plan(st.learner, proto, assets, +o.budget || 6000, seed, known, patterns, regions,
    new Set([...Object.keys(st.ledger.families), ...(o.examined || [])]), replay, proposals, o.proposalTrace);
  const rnd = L.mulberry32(seed ^ 0x5bd1e995);
  const shards = {};
  const job = (pair) => {
    const s = String(shardOf.get(pair));
    shards[s] = shards[s] || [];
    let j = shards[s].find((x) => x.pair === pair);
    if (!j) {
      const la = st.ledger.assets[pair] || {};
      j = { pair, items: [], trials: la.trials || { n: 0, s: 0, s2: 0 }, trialCount: trialCounts.get(pair) || 0,
        neighborTrials: la.neighbor_trials || 0, holdout: [], forward: [], champions: [],
        native: nativePairs.has(pair), profiled: !!la.profile, mine: !la.profile || !la.mined || la.mined !== la.version };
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
    LR.score({ ...b.q.rec, stage: 3 }) - LR.score({ ...a.q.rec, stage: 3 }) || b.q.rec.tv.sharpe - a.q.rec.tv.sharpe || a.q.k.localeCompare(b.q.k));
  // Reserve matched blind exams when both arms have a mature family on the same asset from the same discovery cycle.
  const pending = new Map(), paired = new Set(), audit = new Map(), priority = [];
  for (const item of order) {
    const q = item.q, group = q.rec.grp;
    if (group !== 'guided' && group !== 'control') continue;
    const key = q.pair + '|' + q.rec.cycle;
    const arms = pending.get(key) || {};
    if (!arms[group]) arms[group] = item;
    pending.set(key, arms);
    if (!paired.has(q.pair) && arms.guided && arms.control && priority.length + 2 <= H.budget_per_cycle && H.budget_per_asset_per_cycle >= 2) {
      const id = [cycle, arms.guided.q.k, arms.control.q.k].join('|');
      for (const x of [arms.guided, arms.control]) { audit.set(x.q.k, id); priority.push(x); }
      paired.add(q.pair);
    }
  }
  const perAsset = {};
  const structuralLimit = LR.structuralSlots(proto, H.budget_per_cycle);
  let taken = 0, structural = 0;
  for (const { q } of [...priority, ...order.filter(x => !audit.has(x.q.k))]) {
    if (taken >= H.budget_per_cycle) break;
    if ((perAsset[q.pair] || 0) >= H.budget_per_asset_per_cycle) continue;
    if (G.isStructural(q.g)) {
      if (structural >= structuralLimit) continue;
      structural++;
    }
    perAsset[q.pair] = (perAsset[q.pair] || 0) + 1; taken++;
    const j = job(q.pair);
    (j.holdout = j.holdout || []).push({ k: q.k, g: q.g, family: q.family, rec: q.rec, audit: audit.get(q.k), look: st.ledger.looks + taken });
  }
  for (const f of st.forward) if (shardOf.has(f.g.pair)) job(f.g.pair).forward.push({ k: f.k, g: f.g, freeze: f.freeze });
  for (const c of champions()) if (shardOf.has(c.pair) && c.g && (st.ledger.champions[c.id]?.genome !== G.key(c.g) || !st.ledger.champions[c.id]?.TV || st.ledger.champions[c.id].version !== st.ledger.assets[c.pair]?.version)) job(c.pair).champions.push(c);
  const plan = { version: VERSION, cycle, seed, created: new Date(o['as-of'] ?? Date.now()).toISOString(), run: o.run || null, proto, budget: +o.budget || 6000,
    roster: champions(), useReference: o['use-reference'] ?? !o['plan-data'], weight: st.learner.weight, looks_before: st.ledger.looks, diagWeights: LR.diagWeights(st.learner, rnd), shards, known_in_shard,
    proposals, groups: items.reduce((a, x) => (a[x.grp] = (a[x.grp] || 0) + 1, a), {}) };
  writeJ(o.out, plan);
  console.log(`autolab plan: cycle ${cycle}, ${items.length} genomes on ${Object.values(shards).reduce((s, x) => s + x.length, 0)} assets in ` +
    `${Object.keys(shards).length} shards, groups ${JSON.stringify(plan.groups)}, learner weight ${st.learner.weight.toFixed(2)}`);
  return plan;
}

/* ------------------------------------------------------------------ learn */
function compact(r) {
  const o = { k: r.k, c: r.cycle, op: r.op, g2: r.grp, pa: r.parent || undefined, p: r.pair, tf: r.tf, kd: r.kind, s: r.stage, w: r.why || undefined };
  if (r.g) o.region = LR.region(r.g);
  if (r.similarity) o.transfer = r.similarity;
  if (r.r0) o.r0 = [r.r0.trades, r.r0.sharpe];
  if (r.r1) o.r1 = [r.r1.trades, r.r1.net, r.r1.pf, r.r1.dd, r.r1.sharpe, r.r1.tpm];
  if (r.v) o.v = [r.v.trades, r.v.net, r.v.pf, r.v.sharpe];
  if (r.stage >= 2 || (r.g && G.isStructural(r.g))) o.g = r.g;
  if (r.dsr) o.dsr = r.dsr;
  return o;
}

function learn(o) {
  const proto = readJ(PROTO);
  const st = loadState(o.state, proto);
  const plan = readJ(o.plan);
  const tag = `c${plan.cycle}|${plan.seed}`;
  if (st.ledger.ingested.includes(tag)) { console.log(`autolab learn: cycle ${plan.cycle} already ingested – nothing to do`); return null; }
  if (plan.cycle !== st.learner.cycle + 1) throw new Error(`autolab learn: plan cycle ${plan.cycle} after state cycle ${st.learner.cycle} (recovered run)`);
  const files = fs.existsSync(o.results) ? fs.readdirSync(o.results, { recursive: true }).filter((f) => /\.json$/.test(f) || /\.partial\.jsonl$/.test(f)).sort() : [];
  const assets = new Map();
  let cpu = 0, wall = 0, neighborEvaluations = 0;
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
  for (const a of [...assets.values()].sort((a, b) => a.pair.localeCompare(b.pair))) {
    cpu += a.cpu_s || 0;
    const la = st.ledger.assets[a.pair] || (st.ledger.assets[a.pair] = {});
    const shard = Object.keys(plan.shards).find((s) => plan.shards[s].some((j) => j.pair === a.pair));
    Object.assign(la, { checked: plan.cycle, qa: a.quality ? a.quality.qa : la.qa, trimmed: a.quality ? a.quality.trimmed : la.trimmed, shard: shard != null ? +shard : la.shard, version: a.version || la.version, hasFund: a.hasFund, hasOI: a.hasOI, span: a.span,
      quality_ok: a.quality ? a.quality.ok : la.quality_ok, quality: a.quality ? { ok: a.quality.ok, why: a.quality.why, gap_share: a.quality.gap_share } : la.quality,
      disc_days: a.disc_days, discOk: a.discOk, missing: !!a.missing, error: a.error || undefined });
    if (a.profile) la.profile = a.profile;
    if (a.trials) { const t = la.trials || { n: 0, s: 0, s2: 0 }; la.trials = { n: t.n + a.trials.n, s: t.s + a.trials.s, s2: t.s2 + a.trials.s2 }; }
    if (a.patterns) { la.mined = a.version; la.patterns = a.patterns.patterns; patterns[a.pair] = a.patterns.hints; }
    la.neighbor_trials = (la.neighbor_trials || 0) + (a.neighbor_trials || 0);
    neighborEvaluations += a.neighbor_trials || 0;
    if (a.pbo_k != null) la.pbo = { cycle: plan.cycle, pbo: a.pbo, k: a.pbo_k, days: a.pbo_days };
    for (const r of a.recs) { r.cycle = plan.cycle; recs.push(r); }
    ab.push(...a.ab); abl.push(...a.abl);
    for (const h of a.holdout) exams.push({ ...h, family: SH.canonicalFamily(h.family), pair: a.pair });
    for (const c of a.champions || []) if (c.genome) st.ledger.champions[c.id] = { ...c, version: a.version };
    for (const f of a.forward || []) { const e = st.forward.find((x) => x.k === f.k); if (e) e.last = { cycle: plan.cycle, ...f }; }
  }
  const decisionAt = new Date(o['as-of'] ?? Date.now()).getTime();
  if (!Number.isFinite(decisionAt) || (o['as-of'] && decisionAt < Date.parse(plan.created))) throw new Error('Invalid replay clock');
  const roster = plan.roster || champions();
  const curves = referenceCurves(plan, st.ledger.champions);
  const discoveryRef = PF.reference(roster, curves, 'TV');
  for (const r of recs) if (r._validationDaily) {
    const p = PF.compare(r._validationDaily, discoveryRef);
    r.portfolioV = { status: p.status, roster: p.roster, days: p.days, maxCorr: p.maxCorr, qualified: p.qualified,
      deltaPF: p.deltaPF, deltaDD: p.deltaDD, deltaNet: p.deltaNet };
    delete r._validationDaily;
  }
  // The learner sees discovery records. Persistence commits them together with the ledgers below.
  const lu = LR.update(st.learner, proto, recs.map((r) => ({ k: r.k, g: r.g, op: r.op, grp: r.grp, stage: r.stage, r1: r.r1, v: r.v, tv: r.tv, stress: r.stress, portfolioV: r.portfolioV })), ab, abl, patterns, plan.cycle);
  // the queue for the holdout: every R2 passer of this cycle whose family never looked at the holdout
  const queue = st.ledger.queue || (st.ledger.queue = []);
  const scheduled = Object.values(plan.shards).flatMap(shard => shard.flatMap(job => job.holdout || []));
  const reserved = scheduled.filter(e => Number.isSafeInteger(e.look));
  const scheduledByKey = new Map(reserved.map(e => [e.k, e]));
  const returned = new Set(exams.map(e => e.k));
  for (const e of reserved) {
    // A failed worker may have opened H before it lost its output. That family still consumed its look.
    if (!returned.has(e.k)) exams.push({ ...e, pair: e.g.pair, exam: { status: 'missing exam result' } });
  }
  for (const e of exams) {
    e.family = SH.canonicalFamily(e.family);
    st.ledger.families[e.family] = plan.cycle;
  }
  st.ledger.queue = queue.filter((q) => !exams.some((e) => e.k === q.k) && !st.ledger.families[q.family]);
  // one entry per family: the best member by discovery score; a family matures for `mature_cycles` before its one look,
  // so the look goes to the family's best configuration found on discovery data, not to the first one
  const byFam = new Map(st.ledger.queue.map((q) => [q.family, q]));
  for (const r of recs) {
    if (r.stage < 3 || !r.g) continue;
    const family = SH.famKey(r.g);
    if (st.ledger.families[family]) continue;
    const entry = { k: r.k, g: r.g, pair: r.pair, family, cycle: plan.cycle, score: LR.score(r),
      rec: { k: r.k, g: r.g, cycle: plan.cycle, op: r.op, grp: r.grp, parent: r.parent, similarity: r.similarity, diagnosis: r.diagnosis, r0: r.r0, r1: r.r1, v: r.v, tv: r.tv,
        stress: r.stress, portfolioV: r.portfolioV, neighbors: r.neighbors, dsr: r.dsr, null_tv: r.null_tv } };
    const old = byFam.get(family);
    if (!old) { byFam.set(family, entry); st.ledger.queue.push(entry); }
    else if (entry.score > (old.score || -Infinity)) { const born = old.born || old.cycle; Object.assign(old, entry, { born }); }
  }
  for (const q of st.ledger.queue) if (q.born == null) q.born = q.cycle;
  st.ledger.queue = st.ledger.queue.slice(-400);
  const priorLooks = st.ledger.looks;
  st.ledger.looks += exams.length;
  const newEvidence = [];
  const sealedRef = PF.reference(roster, curves, 'H');
  let legacyLook = priorLooks;
  for (const e of exams) {
    const portfolio = PF.compare(e.exam._daily, sealedRef);
    e.exam.portfolio = portfolio;
    const look = scheduledByKey.get(e.k)?.look ?? ++legacyLook;
    const vd = e.exam.status === 'ok' ? V.verdict(e.exam, e.rec, proto, st.ledger.looks, look) : { level: 'fail', label: 'мало данных', why: [e.exam.status] };
    const row = { k: e.k, pair: e.pair, cycle: plan.cycle, g: e.rec.g, verdict: vd, h: e.exam.h, p_null: e.exam.p_null, nulls: e.exam.nulls,
      portfolioLevel: portfolio.qualified ? vd.level : portfolio.status === 'unavailable' ? 'unverified' : 'rejected',
      group: e.rec.grp, origin: e.rec.cycle, audit: e.audit, portfolio, boot: e.exam.boot, stress: e.exam.stress, ruin: e.exam.ruin, years: e.exam.years, dsr: e.rec.dsr, looks: st.ledger.looks, look, evidence_scope: proto.holdout.evidence_scope };
    st.holdout.push(row);
    if (vd.level !== 'fail') newEvidence.push({ e, vd });
    if (portfolio.qualified && (vd.level === 'strong' || vd.level === 'very_strong') && !st.forward.some((f) => f.k === e.k)) st.forward.push({ k: e.k, g: e.rec.g, freeze: Math.max(decisionAt, Date.parse(plan.created), Date.parse(proto.epochs.h_end)), cycle: plan.cycle, level: vd.level });
  }
  // efficiency of this cycle
  const evals = recs.length, by = (f) => recs.filter(f).length;
  const cycleRow = { cycle: plan.cycle, run: o.run || plan.run, at: new Date(decisionAt).toISOString(), seed: plan.seed, planned: Object.values(plan.shards).reduce((s, x) => s + x.reduce((t, j) => t + j.items.length, 0), 0),
    evaluated: evals, unique: new Set(recs.map((r) => r.k)).size, r0: by((r) => r.stage >= 1), r1: by((r) => r.stage >= 2), r2: by((r) => r.stage >= 3),
    proposals: plan.proposals, r0_evaluations: by(r => r.r0), neighbor_evaluations: neighborEvaluations,
    holdout: exams.length, holdout_pass: newEvidence.length, queue: st.ledger.queue.length, cpu_s: +cpu.toFixed(1), wall_s: wall, assets: assets.size,
    assets_planned: Object.values(plan.shards).reduce((s, x) => s + x.length, 0), learner: { weight: +lu.weight.toFixed(3), lift: lu.lift, decision: lu.decision },
    groups: ['control', 'explore', 'guided', 'transfer', 'replay', 'structural', 'corrective', 'ablate'].reduce((acc, g) => { const x = recs.filter((r) => r.grp === g); acc[g] = { n: x.length, r1: x.filter((r) => r.stage >= 2).length, r2: x.filter((r) => r.stage >= 3).length }; return acc; }, {}) };
  st.ledger.cycles.push(cycleRow);
  cycleRow.blindAudit = ST.blindAudit(st.holdout, st.ledger.cycles);
  // These assets share market shocks and the archived dates were used by other laboratories.
  cycleRow.blindAudit = { ...cycleRow.blindAudit, proven: false, scope: 'retrospective_shared_markets' };
  st.ledger.cycles = st.ledger.cycles.slice(-500);
  st.ledger.ingested.push(tag);
  st.ledger.ingested = st.ledger.ingested.slice(-500);
  saveState(o.state, st, recs);
  if (o.report) RP.write(o.report, { proto, st, plan, recs, ab, abl, exams, newEvidence, cycleRow, champions: roster, mem: newEvidence.length ? memory(o.state) : [] });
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
  if (cmd === 'reference') buildReference(o);
  else if (cmd === 'plan') makePlan(o);
  else if (cmd === 'shard') SH.runShard(o).then(() => process.exit(0));
  else if (cmd === 'learn') learn(o);
  else if (cmd === 'local') local(o).then(() => process.exit(0));
  else { console.error('usage: cycle.js plan|shard|learn|local …'); process.exit(2); }
}

module.exports = { makePlan, learn, local, loadState, memory, champions, linkBenchmarkApprovals, assetList, compact, VERSION };

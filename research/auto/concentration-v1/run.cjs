'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { gunzipSync, gzipSync } = require('node:zlib');
const { parseArgs } = require('node:util');
const C = require('../../../screener/auto/cycle');
const D = require('../../../screener/auto/data');
const G = require('../../../screener/auto/genome');
const L = require('../../../screener/auto/lib');
const S = require('../../../screener/auto/shard');
const ST = require('../../../screener/auto/stats');
const V = require('../../../screener/auto/evalr');
const R = require('../../../screener/recheck');
const protocol = require('../protocol.json');
const spec = require('./spec.json');

const cutoff = Date.parse(protocol.epochs.disc_end);
const holdoutEnd = Date.parse(protocol.epochs.h_end);
const names = ['wide', 'focused'];
const markets = spec.markets.map(row => row.pair);
const sha256 = data => createHash('sha256').update(data).digest('hex');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const write = (file, data) => fs.writeFileSync(file, JSON.stringify(data) + '\n');
const sum = values => values.reduce((a, b) => a + b, 0);
const max = values => values.length ? Math.max(...values) : null;
const cpu = start => {
  const elapsed = process.cpuUsage(start);
  return (elapsed.user + elapsed.system) / 1e6;
};
const passesV = v => v && v.trades >= protocol.rungs.R2.trades && v.net > protocol.rungs.R2.net_gt && v.pf >= protocol.rungs.R2.pf;
const passesFull = r => r.stage >= 3 && r.dsrAudit.full >= protocol.rungs.R2.dsr_tv;

function snapshot(dir, keyMarkets = new Set()) {
  assert(!fs.existsSync(path.join(dir, '.commit')), 'The frozen snapshot must not require recovery');
  for (const [key, file] of [
    ['protocol', path.resolve(__dirname, '../protocol.json')],
    ['approvals', path.resolve(__dirname, '../../../config/demo-approvals.json')],
    ['learner', path.join(dir, 'learner.json')],
    ['ledger', path.join(dir, 'ledger.json')],
  ]) assert.equal(sha256(fs.readFileSync(file)), spec.sha256[key], key + ' fingerprint');

  const learner = read(path.join(dir, 'learner.json'));
  const ledger = read(path.join(dir, 'ledger.json'));
  assert.equal(learner.cycle, spec.cycle);
  assert.equal(learner.weight, spec.weight);
  assert.equal(ledger.cycles.at(-1).cycle, spec.cycle);
  assert.equal(ledger.looks, spec.priorLooks);
  assert.deepEqual(ledger.queue, []);

  const memory = path.join(dir, 'memory');
  const files = fs.readdirSync(memory).filter(file => /^c\d+\.jsonl\.gz$/.test(file)).sort();
  assert.equal(files.length, spec.memoryFiles);
  const hash = createHash('sha256');
  const histories = new Map();
  const recent = new Map();
  const keys = new Map(Array.from(keyMarkets, pair => [pair, new Set()]));
  for (const file of files) {
    const bytes = fs.readFileSync(path.join(memory, file));
    hash.update(file + '\0').update(bytes);
    for (const line of gunzipSync(bytes).toString().split('\n')) {
      if (!line) continue;
      const row = JSON.parse(line);
      keys.get(row.p)?.add(row.k);
      const h = histories.get(row.p) || { trials: 0, r0: 0 };
      h.trials++;
      if (row.r0) h.r0++;
      histories.set(row.p, h);

      if (row.c < spec.rankCycles[0] || row.c > spec.rankCycles[1]) continue;
      const m = recent.get(row.p) || { pair: row.p, trials: 0, r1: 0, v: 0 };
      m.trials++;
      if (row.s >= 2) {
        m.r1++;
        if (row.v && passesV({ trades: row.v[0], net: row.v[1], pf: row.v[2] })) m.v++;
      }
      recent.set(row.p, m);
    }
  }
  assert.equal(hash.digest('hex'), spec.sha256.memory, 'complete experiment memory');
  const discoveryLedger = {
    ...ledger,
    cycles: ledger.cycles.map(({ cycle, groups, r2 }) => ({ cycle, groups, r2 })),
    champions: Object.fromEntries(Object.entries(ledger.champions).map(([id, { H, ...discovery }]) => [id, discovery])),
  };
  return { learner, ledger: discoveryLedger, memory, histories, recent, keys };
}

function createState(dir, base) {
  fs.mkdirSync(dir);
  if (base.memory) fs.symlinkSync(base.memory, path.join(dir, 'memory'), 'dir');
  write(path.join(dir, 'learner.json'), base.learner);
  write(path.join(dir, 'ledger.json'), base.ledger);
}

function clip(obs, fields) {
  const indexes = [];
  obs.t.forEach((t, i) => { if (t < cutoff) indexes.push(i); });
  return Object.fromEntries(fields.filter(key => Array.isArray(obs[key]))
    .map(key => [key, indexes.map(i => obs[key][i])]));
}

function discoveryData(source, target, pairs) {
  fs.mkdirSync(target);
  const selected = pairs && new Set(pairs.flatMap(pair => ['pre', 'recent', 'oi'].map(key => D.seriesFile(pair, key))));
  for (const name of fs.readdirSync(source).filter(file => /__(pre|recent|oi)\.json$/.test(file) && (!selected || selected.has(file)))) {
    const raw = read(path.join(source, name));
    const bars = { pair: raw.pair, cutoff: raw.cutoff, ...clip(raw, ['t', 'o', 'h', 'l', 'c', 'v']) };
    for (const [key, field] of [['fund', 'r'], ['oi', 'v'], ['settlement_basis', 'v']]) {
      if (raw[key]?.t) bars[key] = clip(raw[key], ['t', field]);
    }
    write(path.join(target, name), bars);
  }
}

function planArm(name, work, state, base) {
  const file = path.join(work, name + '-plan.json');
  const start = process.cpuUsage();
  const plan = C.makePlan({ state, out: file, budget: spec.budget, shards: spec.shards, seed: spec.seed,
    'as-of': spec.asOf, 'use-reference': false, pairs: name === 'focused' ? markets.join(',') : undefined });
  const planCpu = cpu(start);
  assert.equal(plan.cycle, spec.cycle + 1);
  assert.equal(plan.weight, spec.weight);
  assert.equal(plan.seed, spec.seed);
  const pairs = [];
  const keys = new Set();
  for (const [shard, jobs] of Object.entries(plan.shards)) {
    plan.shards[shard] = jobs.filter(j => j.items.length);
    for (const job of plan.shards[shard]) {
      assert.equal(job.holdout.length + job.forward.length, 0);
      assert.equal(job.trialCount, base.histories.get(job.pair)?.r0 ?? 0, job.pair + ' archived attempts with R0');
      job.champions = [];
      pairs.push(job.pair);
      for (const item of job.items) keys.add(item.k);
    }
  }
  pairs.sort();
  assert.equal(keys.size, spec.budget);
  assert.equal(plan.groups.control, spec.blind);
  assert.equal(sum(Object.values(plan.groups)), spec.budget);
  if (name === 'wide') {
    assert.equal(pairs.length, spec.wideMarkets);
    assert.equal(sha256(pairs.join('\n')), spec.sha256.wideMarkets);
    const ranked = pairs.map(pair => base.recent.get(pair)).sort((a, b) =>
      b.v * a.trials - a.v * b.trials || b.v - a.v || a.pair.localeCompare(b.pair));
    assert.deepEqual(ranked.slice(0, markets.length), spec.markets);
  } else {
    assert.deepEqual(pairs, markets.slice().sort());
  }
  // Save the discovery-only jobs without the multi-million-key archive.
  const { known_in_shard: known, ...frozenPlan } = plan;
  write(file, frozenPlan);
  return { name, file, plan, planCpu, pairs };
}

function auditDsr(job, assetResult, history, source) {
  const beforeAblations = assetResult.recs.filter(r => r.grp !== 'ablate');
  const fullT = beforeAblations.filter(r => r.r1);
  const initial = job.trials;
  const moments = { ...initial };
  for (const r of fullT) {
    const x = r.r1.sharpe / Math.sqrt(365);
    moments.n++;
    moments.s += x;
    moments.s2 += x * x;
  }
  const { n, s, s2 } = moments;
  const srVar = n > 1 ? Math.max(1e-8, (s2 - s * s / n) / (n - 1)) : 1 / 365;
  const r1 = assetResult.recs.filter(r => r.stage >= 2);
  const reserve = sum(beforeAblations.filter(r => r.stage >= 2).map(r =>
    8 + (G.isStructural(r.g) ? 0 : 9 * G.ablations(r.g).length)));
  const newR0 = beforeAblations.filter(r => r.r0).length;
  const priorNeighbors = job.neighborTrials;
  const stockN = Math.max(n, Math.max(initial.n, history.r0) + priorNeighbors + newR0 + reserve);
  const fullN = Math.max(n, Math.max(initial.n, history.trials) + priorNeighbors + beforeAblations.length + reserve);
  const afterAblations = assetResult.recs.length - beforeAblations.length;
  assert.equal(assetResult.neighbor_trials, sum(r1.map(r => r.neighbors.n)));
  assert(reserve >= assetResult.neighbor_trials + afterAblations, job.pair + ' uncharged downstream checks');

  if (r1.length) {
    const asset = D.loadAsset(source, job.pair, cutoff);
    const cache = new Map();
    for (const r of r1) {
      if (!cache.has(r.tf)) {
        const d = D.series(asset, r.tf, cutoff);
        cache.set(r.tf, { d, w: D.windows(d, protocol.epochs), proto: protocol });
      }
      const discovery = V.discover(r.g, cache.get(r.tf), { passedR0: r.r0 });
      assert.equal(discovery.stage, 2, r.k);
      assert.deepEqual(discovery.r1, r.r1);
      assert.deepEqual(discovery.v, r.v);
      const aligned = discovery._tv;
      const legacy = discovery._tvLegacy;
      const stock = Math.min(ST.dsr(aligned, stockN, srVar).dsr, ST.dsr(legacy, n, srVar).dsr);
      const full = Math.min(stock, ST.dsr(aligned, fullN, srVar).dsr);
      assert.equal(r.dsr.trials, stockN, r.k + ' DSR count');
      assert.equal(r.dsr.training_sharpes, n, r.k + ' full T count');
      assert.equal(r.dsr.p, stock, r.k + ' DSR reproduction');
      r.dsrAudit = { aligned: L.moments(aligned), legacy: L.moments(legacy), full };
    }
  }
  return { archive: history, priorNeighbors, initial, newR0, newBeforeAblations: beforeAblations.length,
    ablations: afterAblations, reserve, stockN, fullN, training: moments, srVar };
}

function evaluate(arm, data, base) {
  const resultFile = path.join(path.dirname(arm.file), arm.name + '-results');
  fs.mkdirSync(resultFile);
  const assets = [];
  let auditCpu = 0;
  for (const [shard, jobs] of Object.entries(arm.plan.shards)) {
    const known = new Set(arm.plan.known_in_shard[shard] || []);
    const shardAssets = [];
    for (const job of jobs) {
      job.auditTrials = true;
      const r = S.processAsset(job, { proto: protocol, plan: arm.plan, data: data.binance, nativeData: data.native, known });
      assert(r.quality?.ok && r.discOk && !r.cut, JSON.stringify({ pair: job.pair, quality: r.quality, cut: r.cut }));
      assert.equal(r.version, base.ledger.assets[r.pair].version, job.pair + ' frozen T/V version');
      const expected = new Set(job.items.map(i => i.k));
      assert(r.recs.every(x => x.r0 || x.why === 'short discovery'), job.pair + ' failed evaluation');
      assert.equal(new Set(r.recs.map(x => x.k)).size, r.recs.length, job.pair + ' duplicate genome key');
      assert.equal(r.recs.filter(x => expected.has(x.k)).length, job.items.length, job.pair + ' missing primary proposal');
      assert(r.recs.every(x => x.stage < 2 || Array.isArray(x.r2fails)), job.pair + ' incomplete confirmation');
      r.primary = job.items.length;
      r.native = job.native;
      const start = process.cpuUsage();
      r.dsrAudit = auditDsr(job, r, base.histories.get(job.pair), job.native ? data.native : data.binance);
      auditCpu += cpu(start);
      const hasEligible = r.recs.some(passesFull);
      for (const rec of r.recs) {
        if (!hasEligible) delete rec._validationDaily;
        delete rec.dsrInputs;
        rec.primary = expected.has(rec.k);
      }
      if (hasEligible) shardAssets.push({
        ...r, recs: r.recs.filter(rec => rec.stage < 3 || passesFull(rec)),
      });
      assets.push(r);
    }
    if (shardAssets.length) {
      write(path.join(resultFile, 'shard-' + shard + '.json'), { cycle: arm.plan.cycle, assets: shardAssets });
    }
    for (const a of assets.slice(-jobs.length)) for (const rec of a.recs) delete rec._validationDaily;
    console.log(arm.name, 'shard', shard, jobs.length + ' markets');
  }
  return { name: arm.name, file: arm.file, resultFile, assets, planCpu: arm.planCpu, auditCpu,
    proposals: arm.plan.proposals, groups: arm.plan.groups };
}

function otherGates(arm, data) {
  if ((max(arm.assets.flatMap(a => a.recs.filter(r => r.dsrAudit).map(r => r.dsrAudit.full))) ?? 0) < spec.criteria.partial_dsr) return;
  for (const a of arm.assets) {
    const targets = a.recs.filter(r => r.r2fails?.length === 1 && r.r2fails[0] === 'deflated Sharpe');
    if (!targets.length) continue;
    const asset = D.loadAsset(a.native ? data.native : data.binance, a.pair, cutoff);
    const cut = D.cut(asset.d, cutoff);
    const cache = new Map();
    const test = protocol.rungs.R2.null_tv;
    for (const r of targets) {
      if (!cache.has(r.tf)) {
        const d = D.series(asset, r.tf, cutoff);
        const w = D.windows(d, protocol.epochs);
        const nulls = Array.from({ length: test.nulls }, (_, i) =>
          D.series({ ...asset, d: R.nullHistory(cut, 9101 + i) }, r.tf));
        cache.set(r.tf, { d, w, nulls });
      }
      const { d, w, nulls } = cache.get(r.tf);
      const actual = V.bt(d, V.signalsOf(d, r.g), r.g, w.TV).m.sharpe;
      const better = nulls.filter(nd => V.bt(nd, V.signalsOf(nd, r.g), r.g, w.TV).m.sharpe >= actual).length;
      const p = +((1 + better) / (1 + nulls.length)).toFixed(4);
      r.nullDiagnostic = { nulls: nulls.length, p, passed: p <= test.p_max };
    }
  }
}

function tally(recs) {
  const r1 = recs.filter(r => r.stage >= 2);
  const v = r1.filter(r => passesV(r.v));
  const onlyDsr = r1.filter(r => r.r2fails.length === 1 && r.r2fails[0] === 'deflated Sharpe');
  const bestV = v.reduce((best, r) => !best || r.dsrAudit.full > best.dsrAudit.full ? r : best, null);
  const failures = {};
  for (const r of v) for (const gate of r.r2fails) failures[gate] = (failures[gate] || 0) + 1;
  return {
    primary: recs.filter(r => r.primary).length,
    blind: recs.filter(r => r.grp === 'control').length,
    trials: recs.length, r0: recs.filter(r => r.r0).length, r1: r1.length, v: v.length,
    v_stress: v.filter(r => !r.r2fails.includes('cost stress')).length,
    r1_stress: r1.filter(r => !r.r2fails.includes('cost stress')).length,
    r2: r1.filter(r => r.stage >= 3).length, r2_full: r1.filter(passesFull).length,
    dsr_only_before_nulls: onlyDsr.length,
    dsr_only_nulls_tested: onlyDsr.filter(r => r.nullDiagnostic).length,
    dsr_only_all_other_gates: onlyDsr.filter(r => r.nullDiagnostic?.passed).length,
    max_dsr: max(r1.map(r => r.dsr.p)), max_dsr_after_v: max(v.map(r => r.dsr.p)),
    max_full_dsr: max(r1.map(r => r.dsrAudit.full)), max_full_dsr_after_v: bestV?.dsrAudit.full ?? null,
    best_v: bestV && { k: bestV.k, pair: bestV.pair, tf: bestV.tf, dsr: bestV.dsr.p, full: bestV.dsrAudit.full,
      v: bestV.v, tv: bestV.tv, fails: bestV.r2fails },
    v_failures: failures,
  };
}

function totals(arm) {
  const recs = arm.assets.flatMap(a => a.recs);
  return { ...tally(recs), markets: arm.assets.length, search_cpu_s: arm.planCpu + sum(arm.assets.map(a => a.cpu_s)),
    plan_cpu_s: arm.planCpu, audit_cpu_s: arm.auditCpu, neighbors: sum(arm.assets.map(a => a.neighbor_trials)),
    planned_groups: arm.groups, proposal_outcomes: arm.proposals,
    per_asset: Object.fromEntries(arm.assets.map(a => [a.pair, { ...tally(a.recs), version: a.version,
      stock_trials: a.dsrAudit.stockN, full_trials: a.dsrAudit.fullN, archived_trials: a.dsrAudit.archive.trials,
      sr_var: a.dsrAudit.srVar, pbo: a.pbo, pbo_k: a.pbo_k, search_cpu_s: a.cpu_s }]).sort(([a], [b]) => a.localeCompare(b))),
  };
}

function decide(wide, focused) {
  if (wide.r2 === 0 && focused.r2_full > 0) return 'success';
  if (focused.max_full_dsr >= spec.criteria.partial_dsr && focused.dsr_only_all_other_gates > 0) return 'partial';
  if (focused.r2 === 0 && focused.max_full_dsr !== null && focused.max_full_dsr < spec.criteria.stop_dsr) return 'stop';
  return 'not_confirmed';
}

function reserve(arms, base, work) {
  const best = new Map();
  const origins = new Map();
  for (const a of arms) {
    const survivors = a.assets.flatMap(asset => asset.recs.filter(passesFull));
    if (!survivors.length) continue;
    const keys = new Set(survivors.map(r => r.k));
    for (const k of keys) origins.set(k, [...(origins.get(k) || []), a.name]);
    const state = path.join(work, a.name + '-queue');
    createState(state, { ...base, memory: null });
    C.learn({ state, plan: a.file, results: a.resultFile, 'as-of': spec.asOf });
    for (const q of read(path.join(state, 'ledger.json')).queue.filter(q => keys.has(q.k))) {
      const family = S.canonicalFamily(q.family);
      const previous = best.get(family);
      if (!previous || q.score > previous.score || q.score === previous.score && q.k < previous.k) {
        best.set(family, { ...q, family });
      }
    }
  }
  if (!best.size) return [];
  const queueState = path.join(work, 'holdout-reservations');
  fs.mkdirSync(queueState);
  const ledger = { ...base.ledger, families: { ...base.ledger.families }, queue: [...best.values()] };
  const cycle = spec.cycle + 1 + protocol.holdout.mature_cycles;
  write(path.join(queueState, 'ledger.json'), ledger);
  write(path.join(queueState, 'learner.json'), { ...base.learner, cycle });
  // Use the normal mature queue once. Its unused discovery proposal is never evaluated.
  const plan = C.makePlan({ state: queueState, out: path.join(queueState, 'plan.json'), budget: 1,
    shards: spec.shards, pairs: [...new Set(ledger.queue.map(q => q.pair))].join(','),
    'as-of': spec.asOf, 'use-reference': false });
  const reserved = Object.values(plan.shards).flat().flatMap(j => j.holdout.map(e =>
    ({ ...e, pair: j.pair, native: j.native, cycle: plan.cycle, arms: origins.get(e.k) })));
  for (const e of reserved) {
    assert(!ledger.families[e.family], 'H family already opened');
    assert(e.arms.length);
  }
  return reserved.sort((a, b) => a.look - b.look);
}

function examine(scheduled, source) {
  const rows = [];
  for (const pair of new Set(scheduled.map(r => r.pair))) {
    const group = scheduled.filter(r => r.pair === pair);
    const asset = D.loadAsset(group[0].native ? source.native : source.binance, pair, holdoutEnd);
    const exams = asset?.quality.ok ? V.holdoutMany(asset, group.map(r => r.g), protocol) : [];
    group.forEach((r, i) => {
      const exam = exams[i] || { status: 'missing or failed data quality' };
      const verdict = exam.status === 'ok' ? V.verdict(exam, r.rec, protocol, spec.priorLooks + scheduled.length, r.look)
        : { level: 'unexamined', why: [exam.status] };
      rows.push({ k: r.k, pair, look: r.look, arms: r.arms, verdict, exam, data_version: asset?.version });
    });
  }
  return rows.sort((a, b) => a.look - b.look);
}

function main() {
  const { values: args } = parseArgs({ options: {
    state: { type: 'string' }, data: { type: 'string' }, 'native-data': { type: 'string' },
    out: { type: 'string' }, 'plan-only': { type: 'boolean' },
  } });
  assert(args.state && args.out && (args['plan-only'] || args.data && args['native-data']),
    'Pass --state DIR --data DIR --native-data DIR --out NEW_DIR, or use --plan-only');
  assert.equal(typeof process.threadCpuUsage, 'function', 'Use Node >=22.19');
  const start = process.cpuUsage();
  const base = snapshot(path.resolve(args.state));
  fs.mkdirSync(args.out);
  const state = path.join(args.out, 'discovery-state');
  createState(state, base);
  const data = { binance: path.join(args.out, 'discovery-data'), native: path.join(args.out, 'discovery-native') };
  const source = { binance: args.data, native: args['native-data'] };
  if (!args['plan-only']) {
    discoveryData(source.binance, data.binance);
    discoveryData(source.native, data.native);
  }
  const preparation = cpu(start);
  const arms = [];
  for (const name of names) {
    const arm = planArm(name, args.out, state, base);
    console.log(name, arm.pairs.length + ' markets', JSON.stringify(arm.plan.groups));
    if (!args['plan-only']) arms.push(evaluate(arm, data, base));
  }
  if (args['plan-only']) return;
  const nullStart = process.cpuUsage();
  otherGates(arms[1], data);
  const nullCpu = cpu(nullStart);
  const stats = Object.fromEntries(arms.map(arm => [arm.name, totals(arm)]));
  for (const name of names) {
    assert.equal(stats[name].primary, spec.budget);
    assert.equal(stats[name].blind, spec.blind);
  }
  const found = decide(stats.wide, stats.focused);
  const discovery = { spec, node: process.version, prep_cpu_s: preparation, diagnostic_null_cpu_s: nullCpu,
    arms: stats, decision: found };
  const trials = Object.fromEntries(arms.map(arm => [arm.name, arm.assets]));
  const archive = gzipSync(JSON.stringify({ trials }) + '\n');
  fs.writeFileSync(path.join(args.out, 'trials.json.gz'), archive);
  const scheduled = reserve(arms, base, args.out);
  const frozen = { ...discovery, trial_sha256: sha256(archive), reservations: scheduled };
  write(path.join(args.out, 'frozen-before-H.json'), frozen);

  const hStart = process.cpuUsage();
  const rows = examine(scheduled, source);
  const holdout = Object.fromEntries(names.map(name => [name, {
    reserved: scheduled.filter(x => x.arms.includes(name)).length,
    reached: rows.filter(x => x.arms.includes(name) && x.exam.status === 'ok').length,
  }]));
  const result = { ...frozen, holdout: { ...holdout, rows, cpu_s: cpu(hStart) } };
  write(path.join(args.out, 'result.json'), result);
  console.log(JSON.stringify({ decision: found, trial_sha256: frozen.trial_sha256, arms: Object.fromEntries(
    names.map(name => {
      const { per_asset, ...summary } = stats[name];
      return [name, summary];
    })) }));
}

if (require.main === module) main();

module.exports = { snapshot, createState, discoveryData, evaluate, totals, sha256 };

'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { gzipSync } = require('node:zlib');
const { parseArgs } = require('node:util');
const C = require('../../../screener/auto/cycle');
const D = require('../../../screener/auto/data');
const G = require('../../../screener/auto/genome');
const L = require('../../../screener/auto/lib');
const S = require('../../../screener/auto/shard');
const V = require('../../../screener/auto/evalr');
const protocol = require('../protocol.json');
const spec = require('./baseline.json');

const cutoff = Date.parse(protocol.epochs.disc_end);
const hEnd = Date.parse(protocol.epochs.h_end);
const names = ['baseline', 'decay'];
const sha = data => createHash('sha256').update(data).digest('hex');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const write = (file, data) => fs.writeFileSync(file, JSON.stringify(data) + '\n');
const sum = xs => xs.reduce((a, b) => a + b, 0);
const cpu = start => {
  const elapsed = process.cpuUsage(start);
  return (elapsed.user + elapsed.system) / 1e6;
};
const family = rec => S.canonicalFamily(G.family(rec.g));
const isR2 = rec => rec.stage >= 3;

function snapshot(dir) {
  const config = path.resolve(__dirname, '../../../config/demo-approvals.json');
  for (const [key, file] of [
    ['protocol', path.resolve(__dirname, '../protocol.json')],
    ['approvals', config],
    ['learner', path.join(dir, 'learner.json')],
    ['ledger', path.join(dir, 'ledger.json')],
  ]) assert.equal(sha(fs.readFileSync(file)), spec.sha256[key], key + ' fingerprint');
  const memory = path.join(dir, 'memory');
  const files = fs.readdirSync(memory).filter(f => /^c\d+\.jsonl\.gz$/.test(f)).sort();
  assert.equal(files.length, spec.memoryFiles);
  const hash = createHash('sha256');
  for (const f of files) hash.update(f + '\0').update(fs.readFileSync(path.join(memory, f)));
  assert.equal(hash.digest('hex'), spec.sha256.memory, 'complete experiment memory');
  const learner = read(path.join(dir, 'learner.json'));
  const ledger = read(path.join(dir, 'ledger.json'));
  assert.equal(learner.cycle, spec.cycle);
  assert.equal(ledger.cycles.at(-1).cycle, spec.cycle);
  assert.equal(ledger.looks, spec.priorLooks);
  assert.equal(ledger.queue.length, 0);
  const stall = ledger.cycles.length - 1 - ledger.cycles.findLastIndex(c => c.r2 > 0);
  const discoveryLedger = { ...ledger,
    cycles: ledger.cycles.map(({ cycle, groups, r2 }) => ({ cycle, groups, r2 })),
    champions: Object.fromEntries(Object.entries(ledger.champions)
      .map(([id, { H, ...discovery }]) => [id, discovery])),
  };
  return { learner, ledger: discoveryLedger, memory, files, stall };
}

function clip(obs, fields) {
  const rows = obs.t.flatMap((t, i) => t < cutoff ? [i] : []);
  return Object.fromEntries(fields.filter(key => Array.isArray(obs[key]))
    .map(key => [key, rows.map(i => obs[key][i])]));
}

function discoveryData(source, target) {
  fs.mkdirSync(target);
  for (const name of fs.readdirSync(source).filter(f => /__(pre|recent|oi)\.json$/.test(f))) {
    const doc = read(path.join(source, name));
    const d = { pair: doc.pair, cutoff: doc.cutoff, ...clip(doc, ['t', 'o', 'h', 'l', 'c', 'v']) };
    for (const [key, field] of [['fund', 'r'], ['oi', 'v'], ['settlement_basis', 'v']]) {
      if (doc[key]?.t) d[key] = clip(doc[key], ['t', field]);
    }
    write(path.join(target, name), d);
  }
}

function planArm(base, work, name) {
  const dir = path.join(work, name);
  const state = path.join(dir, 'state');
  const memory = path.join(state, 'memory');
  fs.mkdirSync(memory, { recursive: true });
  for (const f of base.files) {
    fs.copyFileSync(path.join(base.memory, f), path.join(memory, f), fs.constants.COPYFILE_FICLONE);
  }
  const weight = name === 'decay' && base.stall >= spec.zeroCycles
    ? Math.min(base.learner.weight, spec.weightCap) : base.learner.weight;
  write(path.join(state, 'learner.json'), { ...base.learner, weight });
  write(path.join(state, 'ledger.json'), base.ledger);
  const file = path.join(dir, 'plan.json');
  const start = process.cpuUsage();
  const plan = C.makePlan({ state, out: file, budget: spec.budget, shards: spec.shards, 'as-of': spec.asOf, 'use-reference': false });
  const planCpu = cpu(start);
  const jobs = new Map(Object.entries(plan.shards).flatMap(([shard, list]) =>
    list.filter(j => j.items.length).map(j => [j.pair, { ...j, shard: Number(shard) }])));
  for (const shard of Object.keys(plan.shards)) {
    plan.shards[shard] = plan.shards[shard].filter(j => j.items.length);
    for (const job of plan.shards[shard]) {
      assert.equal(job.holdout.length + job.forward.length, 0, 'discovery schedules T/V only');
      job.champions = [];
    }
  }
  const items = [...jobs.values()].flatMap(j => j.items);
  assert.equal(items.length, spec.budget);
  assert.equal(new Set(items.map(i => i.k)).size, spec.budget);
  const control = items.filter(i => i.grp === 'control').map(i => i.k).sort();
  assert.equal(control.length, Math.round(spec.budget * protocol.search.control_share));
  const results = path.join(dir, 'results');
  fs.mkdirSync(results);
  write(file, plan);
  return { name, weight, state, planFile: file, planCpu, groups: plan.groups, seed: plan.seed, cycle: plan.cycle,
    control, results, assets: new Map(), jobs };
}

async function measure(arm, shard, data, nativeData, base, workers) {
  if (![...arm.jobs.values()].some(j => j.shard === shard)) return;
  const out = await S.runShard({ plan: arm.planFile, shard, data, 'native-data': nativeData,
    out: path.join(arm.results, 'shard-' + shard + '.json'), workers, 'deadline-min': 40 });
  assert.deepEqual(out.not_done, []);
  for (const a of out.assets) {
    assert(!a.error && !a.cut && a.quality?.ok && a.discOk, JSON.stringify({ pair: a.pair, error: a.error, quality: a.quality }));
    const job = arm.jobs.get(a.pair);
    assert.equal(a.version, base.ledger.assets[a.pair]?.version, a.pair + ' production T/V data version');
    assert(a.recs.every(r => r.r0 || r.why === 'short discovery'), a.pair + ' unexpected missing R0');
    assert(job.items.every(x => a.recs.some(r => r.k === x.k)), a.pair + ' missing proposal');
    assert(a.recs.every(r => r.stage < 2 || Array.isArray(r.r2fails)), a.pair + ' incomplete confirmation');
    const survivors = a.recs.filter(isR2);
    if (survivors.length) {
      const start = process.cpuUsage();
      const asset = D.loadAsset(job.native ? nativeData : data, a.pair, cutoff);
      for (const r of survivors) {
        const d = D.series(asset, r.g.tf, cutoff);
        const w = D.windows(d, protocol.epochs);
        const stress = V.bt(d, V.signalsOf(d, r.g), r.g, w.TV, { stress: V.STRESS }).m;
        assert.deepEqual(V.brief(stress), r.stress, r.k + ' repeated cost stress');
        r.stress_survives = stress.netPct > protocol.rungs.R2.stress_net_gt;
      }
      a.cpu_s += cpu(start);
    }
    a.primary = job.items.length;
    arm.assets.set(a.pair, a);
  }
}

function totals(arm, pairs) {
  const assets = pairs.map(p => arm.assets.get(p)).filter(Boolean);
  const recs = assets.flatMap(a => a.recs);
  const r1 = recs.filter(r => r.stage >= 2);
  const passedV = r1.filter(r => !r.r2fails.includes('V trades') && !r.r2fails.includes('V profit'));
  const r2 = r1.filter(isR2);
  const cpuSeconds = arm.planCpu + sum(assets.map(a => a.cpu_s));
  const groups = {};
  for (const r of recs) {
    const g = groups[r.grp] ||= { n: 0, r1: 0, r2: 0 };
    g.n++;
    if (r.stage >= 2) g.r1++;
    if (isR2(r)) g.r2++;
  }
  const guide = groups.guided, blind = groups.control;
  const guideRate = guide?.n ? guide.r2 / guide.n : null;
  const blindRate = blind?.n ? blind.r2 / blind.n : null;
  const reasons = {};
  for (const r of passedV) for (const reason of r.r2fails) reasons[reason] = (reasons[reason] || 0) + 1;
  return { markets: assets.length, primary: sum(assets.map(a => a.primary)), trials: recs.length,
    unique: new Set(recs.map(r => r.k)).size, neighbors: sum(assets.map(a => a.neighbor_trials)),
    r0_evaluations: recs.filter(r => r.r0).length, r1: r1.length, v: passedV.length, v_families: new Set(passedV.map(family)).size,
    r2: r2.length, r2_stress: r2.filter(r => r.stress_survives).length, groups, r2_rejections_after_v: reasons,
    max_dsr_after_v: passedV.length ? Math.max(...passedV.map(r => r.dsr.p)) : null,
    guided_control_lift: blindRate && guideRate !== null ? guideRate / blindRate : null,
    guided_control_delta: guideRate !== null && blindRate !== null ? guideRate - blindRate : null,
    cpu_s: cpuSeconds, cpu_s_per_r2: r2.length ? cpuSeconds / r2.length : null };
}

function compare(arms, pairs) {
  const stats = Object.fromEntries(arms.map(arm => [arm.name, totals(arm, pairs)]));
  const { baseline, decay } = stats;
  const counts = arm => Array.from({ length: spec.shards }, (_, shard) =>
    sum(pairs.filter(p => arm.jobs.get(p)?.shard === shard).map(p => arm.assets.get(p).recs.filter(isR2).length)));
  const old = counts(arms[0]), next = counts(arms[1]);
  const wins = next.filter((n, i) => n > old[i]).length;
  const losses = next.filter((n, i) => n < old[i]).length;
  const discordant = wins + losses;
  let term = 2 ** -discordant, p = 0;
  for (let k = 0; k <= discordant; k++) {
    if (k >= wins) p += term;
    term *= (discordant - k) / (k + 1);
  }
  const bothLift = baseline.guided_control_lift !== null && decay.guided_control_lift !== null;
  const field = bothLift ? 'guided_control_lift' : 'guided_control_delta';
  const noWorse = stats.baseline[field] !== null && stats.decay[field] !== null && stats.decay[field] >= stats.baseline[field];
  const improvement = decay.r2 > baseline.r2 && decay.r2_stress > 0 && noWorse;
  return { ...stats, paired_shards: { baseline: old, decay: next, wins, losses, p_nominal: discordant ? p : null },
    no_worse_than_blind: noWorse, zero_baseline_success: improvement && baseline.r2 === 0,
    nominal_r2_gain: improvement && baseline.r2 > 0 && wins > losses && p <= 0.05 };
}

function reserve(arms, base, work) {
  const best = new Map(), origins = new Map();
  for (const arm of arms) {
    C.learn({ state: arm.state, plan: arm.planFile, results: arm.results, 'as-of': spec.asOf });
    for (const a of arm.assets.values()) for (const r of a.recs.filter(isR2)) {
      if (!origins.has(r.k)) origins.set(r.k, []);
      origins.get(r.k).push(arm.name);
    }
    for (const q of read(path.join(arm.state, 'ledger.json')).queue) {
      const prior = best.get(q.family);
      if (!prior || q.score > prior.score || q.score === prior.score && q.k < prior.k) best.set(q.family, q);
    }
  }
  if (!best.size) return [];
  const state = path.join(work, 'holdout-queue');
  fs.mkdirSync(state);
  const ledger = { ...base.ledger, families: { ...base.ledger.families }, queue: [...best.values()] };
  let lastCycle = spec.cycle + 1 + protocol.holdout.mature_cycles;
  const reserved = [];
  while (ledger.queue.length) {
    write(path.join(state, 'ledger.json'), ledger);
    write(path.join(state, 'learner.json'), { ...base.learner, cycle: lastCycle++ });
    // Reuse the normal mature queue scheduler. Its single new proposal is discarded before any evaluation.
    const plan = C.makePlan({ state, out: path.join(state, 'plan.json'), shards: spec.shards, budget: 1,
      pairs: [...new Set(ledger.queue.map(q => q.pair))].join(','), 'as-of': spec.asOf, 'use-reference': false });
    const added = Object.values(plan.shards).flat().flatMap(j => j.holdout.map(x => ({
      ...x, pair: j.pair, native: j.native, cycle: plan.cycle, arms: origins.get(x.k),
    })));
    assert(added.length, 'no eligible matured holdout reservation');
    for (const x of added) {
      assert(!ledger.families[x.family], x.family + ' was previously opened');
      ledger.families[x.family] = plan.cycle;
    }
    reserved.push(...added);
    ledger.looks += added.length;
    ledger.queue = ledger.queue.filter(q => !ledger.families[q.family]);
  }
  return reserved.sort((x, y) => x.look - y.look);
}

function examine(scheduled, source) {
  const rows = [];
  const looks = spec.priorLooks + scheduled.length;
  for (const pair of new Set(scheduled.map(x => x.pair))) {
    const items = scheduled.filter(x => x.pair === pair);
    const data = D.loadAsset(items[0].native ? source.native : source.data, pair, hEnd);
    const exams = data?.quality.ok ? V.holdoutMany(data, items.map(x => x.g), protocol) : [];
    items.forEach((x, i) => {
      const exam = exams[i] || { status: 'missing or failed data quality' };
      const verdict = exam.status === 'ok' ? V.verdict(exam, x.rec, protocol, looks, x.look)
        : { level: 'unexamined', why: [exam.status] };
      rows.push({ ...x, exam, verdict, data_version: data?.version });
    });
  }
  return rows.sort((x, y) => x.look - y.look);
}

async function main() {
  const { values: args } = parseArgs({ options: {
    state: { type: 'string' }, data: { type: 'string' }, 'native-data': { type: 'string' },
    out: { type: 'string' }, workers: { type: 'string', default: '2' },
  } });
  assert(args.state && args.data && args['native-data'] && args.out,
    'Usage: node run.cjs --state DIR --data DIR --native-data DIR --out NEW_DIR');
  assert.equal(typeof process.threadCpuUsage, 'function', 'Use Node >=22.19');
  const base = snapshot(args.state);
  fs.mkdirSync(args.out);
  const source = { data: args.data, native: args['native-data'] };
  const t = process.cpuUsage();
  const data = path.join(args.out, 'discovery-data');
  const native = path.join(args.out, 'discovery-native');
  discoveryData(source.data, data);
  discoveryData(source.native, native);
  const inputCpu = cpu(t);
  const arms = names.map(name => planArm(base, args.out, name));
  assert.deepEqual(arms[0].control, arms[1].control, 'blind proposed genomes differ');
  assert.equal(arms[0].seed, arms[1].seed);
  assert.equal(arms[0].cycle, arms[1].cycle);
  for (let shard = 0; shard < spec.shards; shard++) {
    const order = shard % 2 ? arms.slice().reverse() : arms;
    for (const arm of order) await measure(arm, shard, data, native, base, Number(args.workers));
  }
  const pairs = [...new Set(arms.flatMap(arm => [...arm.assets.keys()]))]
    .sort((a, b) => L.seedOf(arms[0].seed, a) - L.seedOf(arms[0].seed, b) || a.localeCompare(b));
  const equalTrials = compare(arms, pairs);
  for (const name of names) {
    assert.equal(equalTrials[name].primary, spec.budget);
    assert.equal(equalTrials[name].unique, equalTrials[name].trials);
  }
  const horizon = Math.min(...names.map(name => equalTrials[name].cpu_s));
  const spent = arms.map(arm => arm.planCpu);
  const matched = [];
  for (const pair of pairs) {
    arms.forEach((arm, i) => { spent[i] += arm.assets.get(pair)?.cpu_s || 0; });
    if (spent.some(s => s > horizon + 1e-8)) break;
    matched.push(pair);
  }
  const equalCpu = compare(arms, matched);
  const partial = equalCpu.decay.v_families > equalCpu.baseline.v_families;
  const decision = equalCpu.zero_baseline_success && equalTrials.zero_baseline_success ? 'pilot_success'
    : equalCpu.nominal_r2_gain && equalTrials.nominal_r2_gain ? 'nominal_r2_gain'
    : partial ? 'broader_V_only' : 'no_confirmed_improvement';
  const discovery = { spec, cycle: arms[0].cycle, seed: arms[0].seed, stall: base.stall, node: process.version,
    plans: Object.fromEntries(arms.map(a => [a.name, { weight: a.weight, plan_cpu_s: a.planCpu, groups: a.groups }])),
    data_versions: Object.fromEntries(pairs.map(p => [p, (arms[0].assets.get(p) || arms[1].assets.get(p)).version])),
    blind_keys_sha256: sha(arms[0].control.join('\n')), preparation_cpu_s: inputCpu,
    equal_primary_trials: equalTrials, equal_cpu: { horizon_s: horizon, pairs: matched, ...equalCpu }, decision };
  const scheduled = reserve(arms, base, args.out);
  const frozen = { ...discovery, reserved: scheduled };
  write(path.join(args.out, 'frozen-before-H.json'), frozen);
  const beforeH = process.cpuUsage();
  const exams = examine(scheduled, source);
  const h = Object.fromEntries(names.map(name => {
    const picked = exams.filter(x => x.arms.includes(name));
    return [name, { reserved: picked.length, reached: picked.filter(x => x.exam.status === 'ok').length,
      candidate: picked.filter(x => x.verdict.level === 'candidate').length,
      strong: picked.filter(x => ['strong', 'very_strong'].includes(x.verdict.level)).length }];
  }));
  const outcome = { ...discovery, holdout: { ...h, reserved: scheduled.length, cpu_s: cpu(beforeH),
    rows: exams.map(({ k, pair, look, arms, verdict, exam, data_version }) =>
      ({ k, pair, look, arms, verdict, data_version, status: exam.status, h: exam.h, p_null: exam.p_null, nulls: exam.nulls })) } };
  write(path.join(args.out, 'result.json'), outcome);
  const trials = Object.fromEntries(arms.map(arm => [arm.name, [...arm.assets.values()].map(a => ({ ...a,
    recs: a.recs.map(({ _validationDaily, ...r }) => r),
  }))]));
  fs.writeFileSync(path.join(args.out, 'trials.json.gz'), gzipSync(JSON.stringify({ trials, exams })));
  console.log(JSON.stringify({ discovery: equalTrials, equalCpu: { horizon, pairs: matched.length, ...equalCpu }, holdout: h, decision }, null, 2));
}

main().catch(error => { console.error(error); process.exitCode = 1; });

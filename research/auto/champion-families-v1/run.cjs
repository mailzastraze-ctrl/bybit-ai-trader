'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { gunzipSync, gzipSync } = require('node:zlib');
const { parseArgs } = require('node:util');
const C = require('../../../screener/auto/cycle');
const D = require('../../../screener/auto/data');
const G = require('../../../screener/auto/genome');
const L = require('../../../screener/auto/lib');
const V = require('../../../screener/auto/evalr');
const S = require('../../../screener/screen');
const legacy = require('../concentration-v1/run.cjs');
const concentration = require('../concentration-v1/spec.json');
const protocol = require('../protocol.json');
const spec = require('./protocol.json');

const cutoff = Date.parse(protocol.epochs.disc_end);
const markets = concentration.markets.map(row => row.pair);
const marketSet = new Set(markets);
const replace = new Set(spec.plan.replaceGroups);
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const write = (file, data) => fs.writeFileSync(file, JSON.stringify(data, null, 2) + '\n');
const sum = xs => xs.reduce((a, b) => a + b, 0);
const cpu = start => {
  const elapsed = process.cpuUsage(start);
  return (elapsed.user + elapsed.system) / 1e6;
};

// The supplemental index is for prior keys and accounting alone. It has no
// region, reward, validation return, or cycle within the teacher's lookback.
function supplement(base, args) {
  const ledger = read(path.join(args['later-state'], 'ledger.json'));
  assert.equal(ledger.cycles.at(-1).cycle, spec.sources.subsequentCycles.at(-1));
  const index = [];
  const counts = {};
  function register(pair, row, source) {
    if (!marketSet.has(pair) || base.keys.get(pair).has(row.k)) return false;
    base.keys.get(pair).add(row.k);
    const history = base.histories.get(pair);
    history.trials++;
    if (row.r0) history.r0++;
    const sharpe = Array.isArray(row.r1) ? row.r1[4] : row.r1?.sharpe;
    if (Number.isFinite(sharpe)) {
      const moments = base.ledger.assets[pair].trials;
      const daily = sharpe / Math.sqrt(365);
      moments.n++;
      moments.s += daily;
      moments.s2 += daily * daily;
    }
    index.push({ p: pair, k: row.k, c: 0, r0: !!row.r0 });
    counts[source] = (counts[source] || 0) + 1;
    return true;
  }
  for (const pair of markets) {
    const original = base.ledger.assets[pair];
    const increment = (ledger.assets[pair].neighbor_trials || 0) - (original.neighbor_trials || 0);
    assert(increment >= 0, 'Regressed archived neighbor count for ' + pair);
    original.neighbor_trials = (original.neighbor_trials || 0) + increment;
    original.trials ||= { n: 0, s: 0, s2: 0 };
  }
  for (const cycle of spec.sources.subsequentCycles) {
    const file = path.join(args['later-state'], 'memory', 'c' + String(cycle).padStart(6, '0') + '.jsonl.gz');
    for (const line of gunzipSync(fs.readFileSync(file)).toString().trim().split('\n')) {
      const row = JSON.parse(line);
      assert.equal(row.c, cycle);
      register(row.p, row, 'cycle-' + cycle);
    }
  }
  for (const name of ['concentration', 'teacher']) {
    const bytes = fs.readFileSync(args[name + '-archive']);
    assert.equal(legacy.sha256(bytes), spec.sources[name + 'Archive'].sha256);
    const { trials } = JSON.parse(gunzipSync(bytes));
    for (const arm of Object.values(trials)) {
      for (const asset of arm.filter(a => marketSet.has(a.pair))) {
        for (const rec of asset.recs) {
          if (!register(asset.pair, rec, name)) continue;
          base.ledger.assets[asset.pair].neighbor_trials += rec.neighbors?.n || 0;
        }
      }
    }
  }
  return { index, counts };
}

function variants(grid) {
  let rows = [{}];
  for (const [key, value] of Object.entries(grid)) {
    const values = Array.isArray(value) ? value : [value];
    rows = rows.flatMap(row => values.map(choice => ({ ...row, [key]: choice })));
  }
  return rows;
}

const order = (a, b) => L.seedOf(spec.plan.seed, a) - L.seedOf(spec.plan.seed, b) || a.localeCompare(b);

function compactItems(job, known, examined) {
  const fixed = job.items.filter(x => !replace.has(x.grp));
  const left = job.items.length - fixed.length;
  const excluded = new Set(job.items.map(x => x.k));
  const families = new Map();
  for (const tf of spec.plan.timeframes) {
    for (const [rule, grid] of Object.entries(spec.plan.families)) {
      for (const setting of variants(grid)) {
        const { adx = 0, ...params } = setting;
        for (const risk of variants(spec.plan.risk)) {
          const g = G.norm({ v: 1, kind: 'rule', pair: job.pair, tf, rule, params: S.symmetric(rule, { ...params }), filters: { adx }, risk });
          if (!G.validGenome(g)) continue;
          const family = G.family(g);
          const key = G.key(g);
          if (known.has(key) || excluded.has(key) || examined.has(family)) continue;
          if (!families.has(family)) families.set(family, new Map());
          families.get(family).set(key, { g, k: key, op: 'compact-family', grp: 'guided', parent: null });
        }
      }
    }
  }
  const pool = [...families.keys()].sort(order).map(family => {
    const rows = families.get(family);
    return [...rows.keys()].sort(order).slice(0, spec.plan.familyCap).map(key => rows.get(key));
  });
  const selected = [];
  for (let i = 0; i < spec.plan.familyCap && selected.length < left; i++) {
    for (const rows of pool) {
      if (rows[i]) selected.push(rows[i]);
      if (selected.length === left) break;
    }
  }
  assert.equal(selected.length, left, job.pair + ' compact catalog capacity');
  const replacements = selected.values();
  return job.items.map(item => replace.has(item.grp) ? replacements.next().value : item);
}

function frozenPlans(base, extra, out) {
  const working = path.join(out, 'planner');
  legacy.createState(working, { ...base, memory: null });
  const memory = path.join(working, 'memory');
  fs.mkdirSync(memory);
  for (const f of fs.readdirSync(base.memory).filter(f => /^c\d+\.jsonl\.gz$/.test(f))) {
    fs.symlinkSync(path.join(base.memory, f), path.join(memory, f));
  }
  fs.writeFileSync(path.join(memory, 'supplemental.jsonl.gz'), gzipSync(extra.index.map(row => JSON.stringify(row)).join('\n') + '\n'));
  const started = process.cpuUsage();
  const stockFile = path.join(out, 'stock-plan.json');
  const stock = C.makePlan({
    state: working, out: stockFile, pairs: markets.join(','), budget: spec.plan.primaryPerArm,
    shards: concentration.shards, seed: L.seedOf(spec.plan.seed, spec.plan.plannerSeedLabel),
    'as-of': concentration.asOf, 'use-reference': false
  });
  const stockCpu = cpu(started);
  const startCompact = process.cpuUsage();
  assert.equal(stock.weight, spec.plan.weight);
  const compact = { ...stock, shards: {}, proposals: { compact: {} } };
  for (const [shard, jobs] of Object.entries(stock.shards)) {
    stock.shards[shard] = jobs.filter(job => job.items.length);
    const known = new Set(stock.known_in_shard[shard] || []);
    compact.shards[shard] = stock.shards[shard].map(job => {
      assert.equal(job.holdout.length + job.forward.length, 0);
      assert.equal(job.trialCount, base.histories.get(job.pair).r0);
      job.champions = [];
      const items = compactItems(job, known, new Set(Object.keys(base.ledger.families)));
      compact.proposals.compact[job.pair] = items.filter(x => x.op === 'compact-family').length;
      return { ...job, items };
    });
  }
  const arms = [
    { name: 'stock', file: stockFile, plan: stock, planCpu: stockCpu },
    { name: 'compact', file: path.join(out, 'compact-plan.json'), plan: compact, planCpu: stockCpu + cpu(startCompact) },
  ];
  function elements(plan) {
    const jobs = Object.values(plan.shards).flat();
    assert.deepEqual(jobs.map(job => job.pair).sort(), [...markets].sort());
    return jobs.flatMap(job => job.items);
  }
  const a = elements(stock);
  const b = elements(compact);
  const fixedKeys = items => items.filter(x => !replace.has(x.grp)).map(x => x.k);
  assert.deepEqual(fixedKeys(a), fixedKeys(b));
  for (const { file, plan } of arms) {
    const items = elements(plan);
    assert.equal(new Set(items.map(x => x.k)).size, spec.plan.primaryPerArm);
    assert.equal(items.filter(x => x.grp === 'control').length, spec.plan.sharedBlind);
    plan.groups = items.reduce((groups, row) => ({ ...groups, [row.grp]: (groups[row.grp] || 0) + 1 }), {});
    const { known_in_shard, ...publicPlan } = plan;
    write(file, publicPlan);
  }
  return arms;
}

function coverage(data, ledger) {
  const rows = C.champions().filter(row => spec.coverage.includes(row.pair.split('/')[0]));
  assert.equal(rows.length, spec.coverage.length);
  return rows.map(row => {
    const archive = ledger.assets[row.pair] || {};
    const sources = {};
    for (const [source, dir] of Object.entries(data)) {
      const asset = D.loadAsset(dir, row.pair, cutoff);
      if (!asset) {
        sources[source] = { status: 'missing candles' };
        continue;
      }
      const d = D.series(asset, row.g.tf, cutoff);
      const w = D.windows(d, protocol.epochs);
      const detail = { version: asset.version, days: w.disc_days, from: L.iso(asset.from), to: L.iso(asset.to) };
      if (!asset.quality.ok || !w.T) {
        sources[source] = { ...detail, status: 'ineligible', reasons: asset.quality.why };
        continue;
      }
      const r = V.discover(row.g, { d, w, proto: protocol });
      sources[source] = { ...detail, status: 'evaluated', stage: r.stage, reason: r.why, r0: r.r0, r1: r.r1, v: r.v };
    }
    return { pair: row.pair, id: row.id, genome: row.g, representableByStockGenerator: G.RULES.includes(row.g.rule),
      ledger: { missing: archive.missing, quality: archive.quality_ok, discovery: archive.discOk, first: archive.from, last: archive.to }, sources };
  });
}

function summary(arm) {
  const base = legacy.totals(arm);
  const families = new Set();
  const extra = {};
  for (const asset of arm.assets) {
    for (const r of asset.recs) {
      if (r.stage >= 3 && r.dsrAudit.full >= protocol.rungs.R2.dsr_tv && asset.pbo != null) families.add(G.family(r.g));
      if (r.op !== 'compact-family') continue;
      const s = extra[r.g.rule] ||= { primary: 0, r1: 0, v: 0, r2: 0, max_full_dsr: null };
      s.primary++;
      if (r.stage < 2) continue;
      s.r1++;
      if (!r.r2fails.some(x => x === 'V trades' || x === 'V profit')) s.v++;
      if (r.stage >= 3 && r.dsrAudit.full >= protocol.rungs.R2.dsr_tv) s.r2++;
      s.max_full_dsr = Math.max(s.max_full_dsr ?? 0, r.dsrAudit.full);
    }
  }
  return { ...base, qualified_families: [...families].sort(), new_catalog: extra };
}

function main() {
  const { values: args } = parseArgs({ options: {
    state: { type: 'string' }, 'later-state': { type: 'string' }, data: { type: 'string' },
    'native-data': { type: 'string' }, 'teacher-archive': { type: 'string' },
    'concentration-archive': { type: 'string' }, out: { type: 'string' }, 'plan-only': { type: 'boolean' },
  } });
  for (const arg of ['state', 'later-state', 'teacher-archive', 'concentration-archive', 'out']) assert(args[arg], 'Missing --' + arg);
  assert(args['plan-only'] || args.data && args['native-data'], 'Discovery data and native data are required');
  const prep = process.cpuUsage();
  const base = legacy.snapshot(path.resolve(args.state), marketSet);
  const extra = supplement(base, args);
  fs.mkdirSync(args.out);
  const plans = frozenPlans(base, extra, args.out);
  const prior = Object.fromEntries(markets.map(pair => [pair, base.histories.get(pair)]));
  const lock = {
    protocolSha256: legacy.sha256(fs.readFileSync(path.join(__dirname, 'protocol.json'))),
    plans: Object.fromEntries(plans.map(({ name, file }) => [name, legacy.sha256(fs.readFileSync(file))])),
    supplemental: extra.counts, prior,
  };
  const registration = path.join(__dirname, 'registered-plan.json');
  if (fs.existsSync(registration)) assert.deepEqual(lock, read(registration), 'Registered plans differ');
  write(path.join(args.out, 'plan-lock.json'), lock);
  if (args['plan-only']) {
    console.log(JSON.stringify({ ...lock, replacements: plans[1].plan.proposals.compact }, null, 2));
    return;
  }

  const data = { binance: path.join(args.out, 'binance-discovery'), native: path.join(args.out, 'native-discovery') };
  const coveragePairs = [...new Set([...markets, ...spec.coverage.map(symbol => symbol + '/USDT:USDT')])];
  legacy.discoveryData(args.data, data.binance, coveragePairs);
  legacy.discoveryData(args['native-data'], data.native, coveragePairs);
  const preparation = cpu(prep);
  const audit = coverage(data, base.ledger);
  const results = plans.map(plan => legacy.evaluate(plan, data, base));
  const arms = Object.fromEntries(results.map(arm => [arm.name, summary(arm)]));
  const success = arms.compact.qualified_families.length >= 2 && arms.compact.qualified_families.length > arms.stock.qualified_families.length;
  const trials = Object.fromEntries(results.map(arm => [arm.name, arm.assets]));
  const bytes = gzipSync(JSON.stringify({ trials }) + '\n');
  fs.writeFileSync(path.join(args.out, 'trials.json.gz'), bytes);
  const decision = success ? 'success' : arms.stock.r2 === 0 && arms.compact.r2 === 0 ? 'stop' : 'not_confirmed';
  const result = { ...lock, node: process.version, preparation_cpu_s: preparation, coverage: audit, arms, decision,
    trialsSha256: legacy.sha256(bytes), holdout_opened: 0 };
  write(path.join(args.out, 'result.json'), result);
  console.log(JSON.stringify({ decision, holdout_opened: 0, arms: Object.fromEntries(Object.entries(arms).map(([name, s]) => [
    name, { r1: s.r1, v: s.v, r2: s.r2, max_full_dsr: s.max_full_dsr, qualified_families: s.qualified_families }
  ])) }));
}

if (require.main === module) main();

// Registered comparison. Both arms use the production plan, shard, learn and holdout entry points.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const zlib = require('node:zlib');
const { execFileSync } = require('node:child_process');
const G = require('../../screener/auto/genome');
const V = require('../../screener/auto/evalr');
const D = require('../../screener/auto/data');
const L = require('../../screener/auto/lib');
const LR = require('../../screener/auto/learner');
const C = require('../../screener/auto/cycle');
const S = require('../../screener/auto/shard');
const proto = require('../auto/protocol.json');
const BASELINE = 'ce766ea85e1bc4d02c845e9eada14b2ac871914d';
const BUDGET = 320, CYCLES = 4, MARKETS = 6;
const START = Date.parse('2021-06-01'), END = Date.parse('2026-12-01');
const CLOCK = '2026-12-23T08:00:00Z', HTF = 4 * L.HOUR;
const digest = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const json = (file, data) => fs.writeFileSync(file, JSON.stringify(data) + '\n');
const strong = exam => ['strong', 'very_strong'].includes(exam.verdict.level);
const shape = g => g.kind + '|' + G.entryShape(g);

function fixture(index, planted) {
  const seed = 6201 + index, rng = L.mulberry32(seed), compound = index >= 3;
  const pair = 'SYN' + index + '/USDT:USDT';
  const d = { t: [], o: [], h: [], l: [], c: [], v: [] }, events = new Map();
  const htfReturns = [];
  let lastHtf = NaN, flat = false, atr = 0, vol = 0.008, close = 10;
  let run = 0, previousDir = 0, previousSetup = 0, streak = false, body = false, signal = 0;
  for (let t = START, i = 0; t < END; t += L.HOUR, i++) {
    vol = Math.max(0.003, Math.min(0.03, vol * (1 + 0.05 * L.gauss(rng))));
    let ret = vol * L.gauss(rng);
    if (signal) {
      ret += (compound ? 1.25 : 0.80) * vol * signal;
      events.set(t, { dir: signal, streak, body });
    }
    const open = close;
    close = open * Math.exp(ret);
    const high = Math.max(open, close) * (1 + Math.abs(L.gauss(rng)) * vol * 0.3);
    const low = Math.min(open, close) * (1 - Math.abs(L.gauss(rng)) * vol * 0.3);
    d.t.push(t); d.o.push(open); d.h.push(high); d.l.push(low); d.c.push(close); d.v.push(1000 * (1 + rng()));
    atr = i < 14 ? atr + (high - low) / 14 : (13 * atr + high - low) / 14;
    const dir = Math.sign(ret);
    run = dir === previousDir ? run + 1 : 1;
    previousDir = dir;
    if ((t + L.HOUR) % HTF === 0) {
      if (Number.isFinite(lastHtf)) htfReturns.push(Math.log(close / lastHtf));
      if (htfReturns.length > 12) htfReturns.shift();
      const pathLength = htfReturns.reduce((sum, r) => sum + Math.abs(r), 0);
      flat = htfReturns.length === 12 && pathLength > 0 && Math.abs(L.mean(htfReturns) * 12) / pathLength <= 0.20;
      lastHtf = close;
    }
    streak = run >= 3;
    body = i >= 13 && Math.abs(close - open) > 1.25 * atr;
    const setup = flat && (streak || body) ? -dir : 0;
    signal = 0;
    if (planted && compound && setup !== previousSetup) signal = setup;
    if (planted && !compound && streak && dir < 0) signal = 1;
    previousSetup = setup;
  }
  return { pair, seed, d, events, kind: !planted ? 'null' : compound ? 'regime_or' : 'streak' };
}

function saveFixtures(root, fixtures) {
  fs.mkdirSync(root, { recursive: true });
  return fixtures.map(({ pair, seed, d, events, kind }) => {
    assert.equal(d.t.length, (END - START) / L.HOUR);
    assert.ok(d.t.every((t, i) => t === START + i * L.HOUR));
    const bytes = JSON.stringify({ ...d, pair, base_minutes: 60 });
    fs.writeFileSync(path.join(root, D.seriesFile(pair, 'recent')), bytes);
    return { pair, seed, kind, bars: d.t.length, sha256: digest(bytes), injections: events.size,
      injection_sha256: digest(JSON.stringify([...events])) };
  });
}

function parity(oldRoot, fixtures) {
  const oldModules = path.join(oldRoot, 'screener', 'auto');
  const old = require(path.join(oldModules, 'genome')), evalOld = require(path.join(oldModules, 'evalr'));
  const oldLearner = require(path.join(oldModules, 'learner'));
  const oldVersion = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: oldRoot, encoding: 'utf8' }).trim();
  assert.equal(oldVersion, BASELINE);
  const previous = require(path.join(oldRoot, 'research', 'auto', 'protocol.json'));
  assert.deepEqual({ ...proto, search: { ...proto.search, structural_share: undefined } },
    { ...previous, search: { ...previous.search, structural_share: undefined } });
  const pool = fixtures.map(({ pair }) => ({ pair, discOk: true }));
  const base = (learner, rules) => learner.plan(learner.fresh(rules), rules, pool, BUDGET, 71, new Set(), {});
  assert.deepEqual(base(LR, previous), base(oldLearner, previous));
  const rnd = L.mulberry32(3341), oldRnd = L.mulberry32(3341), counts = { rule: 0, and: 0, after: 0 };
  let signalValues = 0;
  for (const { d: raw, pair } of fixtures) {
    const series = new Map(G.TFS.map(tf => [tf, D.series({ d: raw }, tf, Date.parse(proto.epochs.disc_end))]));
    for (let i = 0; i < 24; i++) {
      const options = { pair, hasFund: false }, g = G.random(rnd, options);
      const expected = old.random(oldRnd, options);
      assert.deepEqual(g, expected);
      assert.equal(G.key(g), old.key(g));
      assert.equal(G.family(g), old.family(g));
      counts[g.kind === 'rule' ? 'rule' : g.after ? 'after' : 'and']++;
      const d = series.get(g.tf), a = V.signalsOf(d, g), b = evalOld.signalsOf(d, expected);
      assert.deepEqual(a, b);
      signalValues += Object.values(a).reduce((sum, x) => sum + x.length, 0);
      const w = D.windows(d, proto.epochs).T3;
      assert.deepEqual(V.bt(d, a, g, w), evalOld.bt(d, b, expected, w));
    }
  }
  return { counts, signalValues, comparedBacktests: 24 * fixtures.length, comparedPlan: BUDGET };
}

function causal(root, plan) {
  const items = Object.values(plan.shards).flatMap(shard => shard.flatMap(job => job.items)).filter(x => G.isStructural(x.g));
  const assets = new Map(), until = Date.parse(proto.epochs.disc_end);
  let signalValues = 0;
  for (const { g } of items) {
    if (!assets.has(g.pair)) assets.set(g.pair, D.loadAsset(root, g.pair, until));
    const asset = assets.get(g.pair);
    const full = V.signalsOf(D.series(asset, g.tf, until), g);
    for (const daysBeforeCut of [23, 241, 613]) {
      const partial = V.signalsOf(D.series(asset, g.tf, until - daysBeforeCut * L.DAY), g);
      for (const [k, v] of Object.entries(partial)) {
        assert.deepEqual(v, full[k].slice(0, v.length));
        signalValues += v.length;
      }
    }
  }
  return { recipes: items.length, signalValues };
}

function recovery(exam, fixture, root) {
  const asset = D.loadAsset(root, fixture.pair, END), d = D.series(asset, exam.g.tf, END);
  const w = D.windows(d, proto.epochs).H;
  const trades = V.bt(d, V.signalsOf(d, exam.g), exam.g, w).trades;
  const coincident = trades.filter(t => fixture.events.has(t.et));
  const matches = coincident.filter(t => fixture.events.get(t.et).dir === t.dir);
  return { entries: trades.length, coincident: coincident.length, matched: matches.length,
    streak: matches.filter(t => fixture.events.get(t.et).streak).length,
    body: matches.filter(t => fixture.events.get(t.et).body).length,
    recovered: matches.length >= 10 && 4 * matches.length >= trades.length && 4 * matches.length >= 3 * coincident.length };
}

async function runArm(name, root, dest, fixtures) {
  const state = path.join(dest, 'state'), archive = [], planArgs = { state, 'plan-data': root, budget: BUDGET, shards: 1,
    'legacy-search': name === 'legacy', 'as-of': CLOCK };
  const start = performance.now();
  let prefixPlan;
  const problems = [];
  for (let i = 1; i <= CYCLES; i++) {
    const work = path.join(dest, 'cycle-' + i), planFile = path.join(work, 'plan.json'), results = path.join(work, 'results');
    const plan = C.makePlan({ ...planArgs, out: planFile });
    const planned = Object.values(plan.groups).reduce((sum, n) => sum + n, 0);
    if (planned !== BUDGET) problems.push({ cycle: i, planned });
    if (i === 1) prefixPlan = plan;
    for (const shard of Object.keys(plan.shards)) {
      const out = await S.runShard({ plan: planFile, shard, data: root, out: path.join(results, 'shard-' + shard + '.json'),
        workers: 2, 'deadline-min': 600 });
      problems.push(...out.not_done.map(pair => ({ cycle: i, pair, missing: true })));
      for (const a of out.assets) {
        const job = plan.shards[shard].find(j => j.pair === a.pair);
        const checked = new Set(a.recs.filter(r => r.r0).map(r => r.k));
        const missing = job.items.filter(x => !checked.has(x.k)).map(x => x.k);
        if (a.cut || a.error || a.missing || !a.quality?.ok || a.discOk === false || missing.length)
          problems.push({ cycle: i, pair: a.pair, cut: a.cut, error: a.error, quality: a.quality, missing });
        archive.push({ cycle: i, pair: a.pair, planned: job.items.map(x => x.k), pbo: a.pbo, pbo_k: a.pbo_k,
          neighbor_trials: a.neighbor_trials, ab: a.ab, abl: a.abl, trials: a.recs.map(({ _validationDaily, ...r }) => r) });
      }
    }
    C.learn({ state, plan: planFile, results, 'as-of': CLOCK });
  }
  const seconds = (performance.now() - start) / 1000;
  const { ledger, holdout } = C.loadState(state, proto);
  const trials = archive.flatMap(a => a.trials);
  const counts = {};
  for (const c of ledger.cycles) for (const group of Object.values(c.proposals))
    for (const [k, n] of Object.entries(group)) counts[k] = (counts[k] || 0) + n;
  const markets = fixtures.map(f => {
    const found = holdout.filter(x => x.pair === f.pair && strong(x));
    const effects = f.events.size ? found.map(x => ({ k: x.k, structural: G.isStructural(x.g), ...recovery(x, f, root) })) : [];
    return { pair: f.pair, kind: f.kind, strong: found.length, strong_structural: found.filter(x => G.isStructural(x.g)).length,
      recovered: effects.some(e => e.recovered), effects };
  });
  const summary = {
    planned: ledger.cycles.reduce((sum, c) => sum + c.planned, 0), all_proposals: Object.values(counts).reduce((sum, n) => sum + n, 0),
    proposal_outcomes: counts, r0_evaluations: trials.filter(r => r.r0).length, distinct_keys: new Set(trials.map(r => r.k)).size,
    distinct_forms: new Set(trials.map(r => shape(r.g))).size,
    structural_evaluations: trials.filter(r => r.r0 && G.isStructural(r.g)).length,
    structural_forms: new Set(trials.filter(r => G.isStructural(r.g)).map(r => shape(r.g))).size,
    r1: trials.filter(r => r.stage >= 2).length, r2: trials.filter(r => r.stage >= 3).length,
    structural_r2: trials.filter(r => G.isStructural(r.g) && r.stage >= 3).length,
    neighbors: ledger.cycles.reduce((sum, c) => sum + c.neighbor_evaluations, 0),
    holdout: ledger.looks, levels: holdout.reduce((out, x) => (out[x.verdict.level] = (out[x.verdict.level] || 0) + 1, out), {}),
    queue: ledger.queue.length, seconds: +seconds.toFixed(2),
    cpu_seconds: +ledger.cycles.reduce((sum, c) => sum + c.cpu_s, 0).toFixed(1), problems, markets,
  };
  return { summary, archive: { archive, cycles: ledger.cycles, holdout, queue: ledger.queue },
    causality: name === 'structural' ? causal(root, prefixPlan) : null };
}

async function main() {
  if (process.argv.length !== 4) throw new Error('Usage: node paired.cjs <baseline-checkout> <fresh-output-dir>');
  const old = path.resolve(process.argv[2]), out = path.resolve(process.argv[3]);
  fs.mkdirSync(out);
  const result = { baseline: BASELINE, node: process.version, protocol_sha256: digest(fs.readFileSync(path.join(__dirname, 'PROTOCOL.md'))),
    budget: BUDGET, cycles: CYCLES, workers: 2, cases: {} };
  const raw = {};
  for (const scenario of ['null', 'planted']) {
    const fixtures = Array.from({ length: MARKETS }, (_, i) => fixture(i, scenario === 'planted'));
    const root = path.join(out, scenario, 'data');
    result.cases[scenario] = { inputs: saveFixtures(root, fixtures) };
    if (scenario === 'null') result.parity = parity(old, fixtures);
    raw[scenario] = {};
    const arms = scenario === 'null' ? ['legacy', 'structural'] : ['structural', 'legacy'];
    for (const arm of arms) {
      console.log(`\n${scenario} / ${arm}`);
      const r = await runArm(arm, root, path.join(out, scenario, arm), fixtures);
      result.cases[scenario][arm] = { ...r.summary, causality: r.causality };
      raw[scenario][arm] = r.archive;
    }
  }
  json(path.join(out, 'paired.json'), result);
  fs.writeFileSync(path.join(out, 'trials.json.gz'), zlib.gzipSync(JSON.stringify(raw), { level: 9 }));
}

main().catch(error => { console.error(error); process.exitCode = 1; });

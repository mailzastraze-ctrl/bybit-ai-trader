'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const D = require('./data'), PR = require('./prims'), G = require('./genome'), LR = require('./learner');
const PF = require('./portfolio'), ST = require('./stats'), L = require('./lib'), V = require('./evalr');
const { walk } = require('./selftest');
const H = L.HOUR, t0 = Date.UTC(2020, 0), data = walk(2400, 71, H, t0);
const fund = { t: [], r: [] };
for (let i = 0; i < 300; i++) { fund.t.push(t0 + i * 8 * H); fund.r.push(0.0001 * Math.sin(i)); }
const asset = { d: data, fund, oi: { t: [t0, t0 + 8 * H, t0 + 15 * H], v: [100, 120, 80] } };

test('published observations include zero, expire, and cannot cross a decision close', () => {
  const f = { t: fund.t.slice(0, 12), r: Array(8).fill(0.001).concat([0.007, 0, -0.004, 0.002]) };
  const d = D.series({ ...asset, fund: f }, '1h');
  const rate = mode => PR.masks(d, { p: 'fundreg', mode, n: 8 }).L;
  assert.equal(rate(1)[63], 0); assert.equal(rate(1)[64], 1); assert.equal(rate(3)[64], 1);
  assert.equal(rate(4)[72], 1); assert.equal(rate(2)[72], 1); assert.equal(rate(2)[104], 0);
  const change = mode => PR.masks(d, { p: 'oi', mode, k: 4, pct: 1 }).L;
  assert.equal(change(1)[7], 0); assert.equal(change(1)[8], 1); assert.equal(change(2)[15], 1);
  assert.equal(change(1)[68], 0);
  const none = D.series({ d: data }, '1h');
  assert.equal(PR.masks(none, { p: 'oi', mode: 1, k: 4, pct: 1 }).L.some(Boolean), false);
  assert.equal(G.available('oi', { hasFund: true }), false);
  assert.equal(D.series(asset, '1h', t0 + 8 * H)._oiEvents.t.length, 1);
});

test('temporal entry uses strictly prior onsets; completed HTF and all modes are prefix invariant', () => {
  const d = D.series(asset, '1h');
  const g = G.norm({ v: 1, kind: 'combo', pair: 'T', tf: '1h', entry: [{ p: 'mtreg', hrs: 4, mode: 1 }],
    after: { event: { p: 'accel', mode: 1, k: 2, bps: 5 }, bars: 3 }, filters: {}, exit: { x: 'flip' }, risk: { sl: 2, tp: 0, tr: 0, hold: 6 } });
  const m = PR.masks(d, g.after.event), a = PR.afterMasks(d, g.after);
  assert.ok(a.L.some(Boolean));
  for (let i = 1; i < d.t.length; i++) assert.equal(a.L[i], +[1, 2, 3].some(k => i-k >= 1 && m.L[i-k] && !m.L[i-k-1]));
  assert.equal(PR.afterMasks(d, g.after), a);
  const full = V.signalsOf(d, g);
  assert.ok(full.longEntry.some(Boolean) || full.shortEntry.some(Boolean));
  for (const cut of [577, 1203, 2111]) {
    const part = D.series(asset, '1h', t0 + cut * H);
    const entries = V.signalsOf(part, g);
    for (const key of ['longEntry','shortEntry','longExit','shortExit']) assert.deepEqual(entries[key], full[key].slice(0, cut));
    for (const mode of [1, 2, 3]) {
      const e = { p: 'mtreg', hrs: 4, mode };
      assert.deepEqual(PR.masks(part, e).L, PR.masks(d, e).L.slice(0, cut));
    }
  }
});

test('OR is canonical, respects a shared closed-bar regime and shares its holdout family with AND', () => {
  const d = D.series(asset, '1h');
  const a = { p: 'streak', k: 3 }, b = { p: 'body', k: 1.25 }, regime = { p: 'mtreg', hrs: 4, mode: 2 };
  const g = G.norm({ v: 1, kind: 'combo', pair: 'T', tf: '1h', join: 'or', entry: [a, b], regime,
    filters: {}, exit: { x: 'flip', len: 0 }, risk: { sl: 2, tp: 0, tr: 0, hold: 6 } });
  assert.ok(G.validGenome(g));
  assert.equal(G.key(g), G.key({ ...g, entry: [b, a, a] }));
  const and = G.norm({ ...g, join: undefined, regime: undefined, entry: [a, b, regime] });
  delete and.join;
  delete and.regime;
  assert.equal(G.family(and), G.family(g));
  assert.notEqual(G.key(and), G.key(g));
  assert.ok(!G.validGenome({ ...g, entry: [a, b, { p: 'rsi', len: 5, lvl: 20 }] }));
  assert.ok(!G.validGenome({ ...g, after: { event: b, bars: 1 } }));
  assert.ok(G.key({ ...g, entry: [a, a] }) === G.key(G.norm({ ...and, entry: [a, regime] })));
  const withFunding = { ...g, regime: { p: 'fundreg', n: 8, mode: 1 } };
  assert.equal(G.supported(withFunding, { hasFund: false }), false);
  assert.equal(V.signalsOf(D.series({ d: data }, '1h'), withFunding).longEntry.some(Boolean), false);
  for (const recipe of [g, withFunding, { ...g, regime: undefined }]) {
    const out = V.signalsOf(d, recipe);
    for (const [side, entry, exit] of [['L', 'longEntry', 'shortExit'], ['S', 'shortEntry', 'longExit']]) {
      const left = PR.masks(d, a)[side], right = PR.masks(d, b)[side];
      const gate = recipe.regime && PR.masks(d, recipe.regime)[side];
      let previous = false;
      for (let i = 0; i < left.length; i++) {
        const current = Boolean((left[i] || right[i]) && (!gate || gate[i]));
        const expected = +(i > 0 && current && !previous);
        assert.equal(out[entry][i], expected);
        assert.equal(out[exit][i], expected);
        previous = current;
      }
    }
    assert.ok(out.longEntry.some(Boolean) || out.shortEntry.some(Boolean));
    for (const cut of [577, 1203, 2111]) {
      const prefix = V.signalsOf(D.series(asset, '1h', t0 + cut * H), recipe);
      for (const [k, v] of Object.entries(out)) assert.deepEqual(prefix[k], v.slice(0, cut));
    }
  }
});

test('structural proposals use the existing budget and record rejected attempts', () => {
  const proto = require('../../research/auto/protocol.json');
  const legacy = { ...proto, search: { ...proto.search, structural_share: 0 } };
  const pool = ['A', 'B', 'C'].map(pair => ({ pair, discOk: true, hasFund: false }));
  const state = LR.fresh(proto), budget = 320, seed = 71, tally = {};
  const old = LR.plan(state, legacy, pool, budget, seed, new Set(), {});
  const plan = LR.plan(state, proto, pool, budget, seed, new Set(), {}, new Map(), new Set(), [], tally);
  const proposed = plan.filter(x => G.isStructural(x.g));
  assert.equal(plan.length, old.length);
  assert.equal(new Set(plan.map(x => x.k)).size, budget);
  assert.equal(proposed.length, 48);
  assert.equal(LR.structuralSlots(proto, proto.holdout.budget_per_cycle), 3);
  assert.deepEqual(plan.filter(x => x.grp === 'control'), old.filter(x => x.grp === 'control'));
  assert.equal(proposed.length, tally.structural.accepted);
  assert.ok(proposed.some(x => x.g.regime) && proposed.some(x => !x.g.regime));
  const known = new Set(proposed.map(x => x.k)), rejected = {};
  const retry = LR.plan(state, proto, pool, budget, seed, known, {}, new Map(), new Set(), [], rejected);
  assert.equal(retry.length, budget);
  assert.ok(rejected.structural.known > 0);
  assert.ok(retry.every(x => !known.has(x.k)));
});

test('portfolio uses a common dated calendar, detects a clone and fails closed on incomplete inputs', () => {
  const days = Array.from({ length: 80 }, (_, i) => i + 900);
  const a = { days, r: days.map((_, i) => i % 2 ? 0.01 : -0.009) }, opposite = { days, r: a.r.map(r => -0.8 * r + 0.002) };
  const g = { rule: 'zscore' }, roster = [{ id: 'one', g }], curves = { one: { genome: L.keyOf(g), H: a } };
  const ref = PF.reference(roster, curves, 'H');
  const clone = PF.compare(a, ref);
  assert.equal(clone.status, 'correlated'); assert.equal(clone.deltaDD, 0); assert.equal(clone.deltaPF, 0);
  // Keep one loss in the combined series so PF is defined.
  opposite.r[40] = -0.008;
  assert.equal(PF.compare(opposite, ref).qualified, true);
  const missing = PF.compare(a, PF.reference([...roster, { id: 'two', g }], curves, 'H'));
  assert.equal(missing.qualified, false); assert.deepEqual(missing.missing, ['two']);
  const holes = { days: days.filter((_, i) => i % 3), r: a.r.filter((_, i) => i % 3) };
  const res = PF.compare(holes, ref); assert.equal(res.days, holes.days.length); assert.ok(res.maxCorr > 0.99);
  assert.equal(PF.compare({ days, r: days.map(() => 0) }, ref).maxCorr, undefined);
});

test('only discovery fields affect reward, cold regions retain blind probes, similarity uses overlapping days', () => {
  const r = { stage: 3, v: { tpm: 24, pf: 1.4, net: 10 }, stress: { pf: 1.3, net: 5 }, portfolioV: { status: 'qualified', qualified: true, deltaNet: 1, maxCorr: 0 } };
  assert.ok(LR.score(r) > LR.score({ ...r, v: { ...r.v, tpm: 4 } }));
  assert.ok(LR.score(r) > LR.score({ ...r, stress: { net: -1 } }));
  assert.equal(LR.score(r), LR.score({ ...r, h: { net: -99 }, forward: { net: -99 } }));
  const a = D.profile(D.series(asset, '1h'), t0 + 2400 * H), b = { ...a, d0: a.d0 + 9999 };
  assert.equal(LR.similarity(a, b), null); assert.ok(LR.similarity(a, a).score > 0.99);
  const g = { pair: 'A', tf: '1h', kind: 'rule', rule: 'zscore' }, cells = new Map();
  for (let i = 0; i < 80; i++) LR.observeRegion(cells, { p: g.pair, tf: g.tf, kd: g.kind, s: 0, region: LR.region(g) });
  assert.ok(LR.cold(cells, g));
});

test('proof needs matched exams, discovery lift on both rungs, target frequency and portfolio qualification', () => {
  const hit = { verdict: { level: 'strong' }, h: { pf: 1.4, tpm: 25 }, stress: { net: 1 }, portfolio: { qualified: true }, origin: 1 };
  const rows = Array.from({ length: 8 }, (_, i) => [{ ...hit, pair: 'A'+i, group: 'guided', audit: 'p'+i },
    { ...hit, pair: 'A'+i, verdict: { level: 'fail' }, group: 'control', audit: 'p'+i }]).flat();
  const cycle = [{ cycle: 1, groups: { guided: { n: 100, r1: 20, r2: 10 }, control: { n: 100, r1: 9, r2: 1 } } }];
  assert.equal(ST.blindAudit(rows.slice(0, -1), cycle).proven, false);
  assert.equal(ST.blindAudit(rows, cycle).proven, true);
  assert.equal(ST.blindAudit(rows.map(r => ({ ...r, pair: 'A' })), cycle).pairs, 1);
  assert.equal(ST.blindAudit(rows, []).proven, false);
  assert.equal(ST.blindAudit(rows.map(r => ({ ...r, h: { pf: 1.4, tpm: 3 } })), cycle).proven, false);
});

test('an examined set of conditions cannot get another look by changing its timing', () => {
  const { canonicalFamily } = require('./shard');
  const proto = require('../../research/auto/protocol.json');
  const rnd = L.mulberry32(91), asset = { pair: 'EDGE', discOk: true, hasFund: true };
  const g = G.random(rnd, { ...asset, kind: 'combo', tf: '1h' });
  g.entry = [{ p: 'mtreg', mode: 2, hrs: 4 }, { p: 'rsi', len: 5, lvl: 15 }];
  delete g.after;
  const temporal = { ...g, entry: g.entry.slice(0, 1), after: { event: g.entry[1], bars: 3 } };
  assert.equal(G.family(temporal), G.family(g));
  assert.equal(canonicalFamily('EDGE|1h|combo|mtreg<rsi'), G.family(g));

  const state = LR.fresh(proto);
  const first = LR.plan(state, proto, [asset], 400, 414, new Set(), {});
  const examined = new Set(first.filter(x => x.grp === 'guided').map(x => G.family(x.g)));
  assert.ok(examined.size > 0);
  const next = LR.plan(state, proto, [asset], 400, 414, new Set(), {}, new Map(), examined);
  const control = items => items.filter(x => x.grp === 'control').map(x => x.k);
  assert.deepEqual(control(next), control(first));
  assert.equal(next.length, 400);
  assert.ok(next.filter(x => x.grp === 'guided').every(x => !examined.has(G.family(x.g))));
});

test('discovery windows require observed data in validation', () => {
  const proto = require('../../research/auto/protocol.json').epochs;
  const d = D.series({ d: { ...data, t: data.t.map(t => t - 2 * 365 * L.DAY) } }, '1h');
  assert.equal(D.windows(d, proto).TV, undefined);
});

test('recovery publishes only a complete cycle with its trial memory', () => {
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path'), zlib = require('node:zlib');
  const CY = require('./cycle'), proto = require('../../research/auto/protocol.json');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'autolab-cycle-'));
  try {
    const staging = path.join(dir, '.commit'), { learner, ledger } = CY.loadState(dir, proto);
    fs.mkdirSync(staging);
    learner.cycle = 1;
    ledger.ingested = ['c1|15'];
    fs.writeFileSync(path.join(staging, 'learner.json'), JSON.stringify(learner));
    fs.writeFileSync(path.join(staging, 'ledger.json'), JSON.stringify(ledger));
    const memoryFile = 'c000001.jsonl.gz';
    fs.writeFileSync(path.join(staging, memoryFile), zlib.gzipSync('{"c":1,"k":"first-key"}\n'));
    assert.equal(CY.loadState(dir, proto).learner.cycle, 0);
    assert.deepEqual(CY.memory(dir), []);

    fs.writeFileSync(path.join(staging, 'ready'), JSON.stringify({ memoryFile }));
    const recovered = CY.loadState(dir, proto);
    assert.equal(recovered.learner.cycle, 1);
    assert.deepEqual(recovered.ledger.ingested, ['c1|15']);
    assert.deepEqual(CY.memory(dir), [{ c: 1, k: 'first-key' }]);
    assert.equal(fs.existsSync(staging), false);
    assert.equal(CY.loadState(dir, proto).learner.cycle, 1);
  } finally {
    fs.rmSync(dir, { recursive: true });
  }
});

test('PBO only compares common contiguous observations and does not penalize ties as last rank', () => {
  const rows = Array.from({ length: 4 }, (_, j) => ({
    _tvDays: Array.from({ length: 85 }, (_, i) => i + j),
    _tv: Array.from({ length: 85 }, (_, i) => [0.01, -0.01, 0.02, -0.02][(i + j) % 4]),
  }));
  assert.equal(ST.alignedPbo(rows).days, 82);
  assert.equal(ST.alignedPbo(rows).combos, 252);
  assert.equal(ST.alignedPbo(rows.map(r => ({ ...r, _tvDays: r._tvDays.map(day => 2 * day) }))).pbo, null);
  assert.equal(ST.pbo([[1], [2], [3], [4, 5]]).pbo, null);
  const tied = Array.from({ length: 5 }, () => Array.from({ length: 100 }, (_, i) => i % 2 ? 0.01 : -0.009));
  assert.equal(ST.pbo(tied).median_logit, 0);
});

test('sequential alpha is bounded and a reused window cannot receive the independent grade', () => {
  const sum = Array.from({ length: 10000 }, (_, i) => ST.lookAlpha(i + 1)).reduce((a, b) => a + b);
  assert.ok(sum < 0.05 && sum > 0.04999);
  const proto = require('../../research/auto/protocol.json');
  const h = { trades: 25, net: 15, pf: 2, dd: 4 };
  const rec = { h, boot: { lo: 1 }, stress: h, ruin: { x1: { p: 0 }, x1_blocks: { p_upper95: 0.01 } },
    p_null: 0.0002, nulls: 5000 };
  const disc = { dsr: { p: 0.99 } };
  assert.equal(V.verdict(rec, disc, proto, 1).level, 'strong');
  const independent = { ...proto, holdout: { ...proto.holdout, evidence_scope: 'independent' } };
  assert.equal(V.verdict(rec, disc, independent, 1).level, 'very_strong');
  assert.equal(V.verdict(rec, disc, independent, 34).level, 'strong');
  assert.equal(V.verdict({ ...rec, nulls: 500 }, disc, independent, 1).level, 'strong');
  assert.equal(V.verdict({ ...rec, ruin: { x1: { p: 0 } } }, disc, proto, 1).level, 'candidate');
});

test('a scheduled holdout survives a lost shard and recovery does not spend it twice', () => {
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
  const cycle = require('./cycle');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'autolab-exposure-'));
  try {
    const g = G.random(L.mulberry32(44), { pair: 'X/USDT:USDT', discOk: true });
    const plan = { cycle: 1, seed: 2, created: '2026-12-22T00:00:00Z', roster: [],
      shards: { 0: [{ pair: g.pair, items: [], holdout: [{ k: G.key(g), g, family: G.family(g), look: 1, rec: { g } }] }] } };
    const planFile = path.join(dir, 'plan.json');
    fs.writeFileSync(planFile, JSON.stringify(plan));
    const options = { state: dir, plan: planFile, results: path.join(dir, 'missing') };
    cycle.learn(options);
    assert.equal(cycle.learn(options), null);
    const ledger = JSON.parse(fs.readFileSync(path.join(dir, 'ledger.json')));
    const [exam] = JSON.parse(fs.readFileSync(path.join(dir, 'holdout.json')));
    assert.equal(ledger.looks, 1);
    assert.equal(ledger.families[G.family(g)], 1);
    assert.equal(exam.look, 1);
    assert.equal(exam.verdict.level, 'fail');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

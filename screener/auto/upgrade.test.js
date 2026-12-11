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

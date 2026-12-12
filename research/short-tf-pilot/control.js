'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const D = require('../../screener/auto/data');
const G = require('../../screener/auto/genome');
const CY = require('../../screener/auto/cycle');
const SH = require('../../screener/auto/shard');
const V = require('../../screener/auto/evalr');
const L = require('../../screener/auto/lib');
const { openPanel, spec, proto, read, write, frequency } = require('./pilot');
const discoveryEnd = new Date(proto.epochs.disc_end).toISOString();

function control(work) {
  const pilot = read(path.join(work, 'discovery-results.json'));
  const { panel, audit, hourlyDirectory } = openPanel(work, 'discovery');
  assert.deepEqual(audit, pilot.audit, 'The data differ from the pilot arm');
  const state = path.join(work, 'control-state');
  const results = path.join(state, 'results'), planFile = path.join(state, 'plan.json');
  const ledgerFile = path.join(state, 'ledger.json');
  if (fs.existsSync(ledgerFile)) throw Error('Use a fresh work path for a new benchmark');
  fs.mkdirSync(results, { recursive: true });
  const pairs = pilot.eligible.map(coin => panel.get(coin).pair);
  const assets = new Map(pairs.map(pair => [pair, D.loadAsset(hourlyDirectory, pair)]));
  const champions = {};
  for (const c of CY.champions()) {
    const a = D.loadAsset(hourlyDirectory, c.pair);
    if (a?.quality.ok && c.g) {
      champions[c.id] = { id: c.id, genome: G.key(c.g), version: a.version,
        TV: V.dailyOn(a, c.g, proto, 'TV') };
    }
  }
  write(ledgerFile, { v: 3, cycles: [], ingested: [], looks: 0, assets: {}, families: {}, champions });
  const cpu = process.cpuUsage();
  const known = new Set(), perAsset = {}, passed = [], cycles = [];
  const score = [];
  const nCycles = spec.controlCycles;
  for (let cycle = 1; cycle <= nCycles; cycle++) {
    const final = cycle === nCycles, left = pilot.budget - known.size;
    const cap = Math.floor(left / (nCycles - cycle + 1));
    const requested = final ? cap : Math.floor(cap * 0.88);
    const opts = { state, out: planFile, shards: 1, 'plan-data': hourlyDirectory,
      pairs: pairs.join(','), budget: requested, seed: L.seedOf(spec.seed, cycle),
      'as-of': discoveryEnd };
    const plan = CY.makePlan(opts);
    const jobs = plan.shards['0'] ?? [];
    const primary = new Set(jobs.flatMap(job => job.items.map(r => r.k)));
    assert.equal(primary.size, jobs.reduce((n, j) => n + j.items.length, 0));
    if (final) {
      for (let retry = 0; primary.size < requested && retry < 15; retry++) {
        const extra = CY.makePlan({ ...opts, budget: requested - primary.size,
          seed: L.seedOf(spec.seed, cycle, 'refill', retry) });
        for (const other of extra.shards['0'] ?? []) {
          let job = jobs.find(j => j.pair === other.pair);
          if (!job) {
            job = { ...other, items: [] };
            jobs.push(job);
          }
          for (const r of other.items) {
            if (primary.size >= requested || primary.has(r.k) || known.has(r.k)) continue;
            job.items.push(r);
            primary.add(r.k);
          }
        }
      }
      assert.equal(primary.size, requested, 'Could not fill the control budget');
    }
    let slots = final ? 0 : cap - primary.size;
    for (const job of jobs) {
      // T and V stay physically separated from H on disk. Preserve the queue through the discovery cycles.
      job.holdout = [];
      job.forward = [];
      job.champions = [];
    }
    plan.shards['0'] = jobs;
    write(planFile, plan);
    const admission = { has(k) {
      if (known.has(k) || primary.has(k) || slots <= 0) return true;
      slots--;
      return false;
    } };
    const output = [];
    let r1 = 0, r2 = 0;
    for (const job of jobs.sort((a, b) => a.pair.localeCompare(b.pair))) {
      const res = SH.processAsset(job, { data: hourlyDirectory, proto, plan, known: admission });
      assert(res.quality?.ok && !res.error, 'Invalid control asset ' + job.pair);
      for (const r of res.recs) {
        assert(!known.has(r.k), 'Repeated control configuration ' + r.k);
        known.add(r.k);
        perAsset[job.pair] = (perAsset[job.pair] || 0) + 1;
        r1 += Number(r.stage >= 2);
        if (r.stage < 3) continue;
        r2++;
        const family = SH.canonicalFamily(G.family(r.g));
        const d = D.series(assets.get(job.pair), r.g.tf);
        const w = D.windows(d, proto.epochs).V;
        const sg = V.signalsOf(d, r.g);
        const base = V.bt(d, sg, r.g, w);
        const closed = base.trades.length - Number(base.trades.at(-1)?.reason === 'end');
        const v = { ...r.v, closed, tpm: closed / base.m.days * 30.44 };
        const stressV = V.brief(V.bt(d, sg, r.g, w, { stress: V.STRESS }).m);
        const row = { g: r.g, key: r.k, family, v, stressV, dsr: r.dsr, cycle };
        if (frequency(v) && stressV.net > 0) score.push(row);
        passed.push(row);
      }
      output.push(res);
    }
    write(path.join(results, 'shard.json'), { cycle, assets: output });
    CY.learn({ ...opts, plan: planFile, results });
    cycles.push({ cycle, unique: known.size, r1, r2 });
    console.log('Control totals', JSON.stringify(cycles.at(-1)));
  }
  assert.equal(known.size, pilot.budget);
  const queue = CY.loadState(state, proto).ledger.queue;
  const families = new Set();
  const nominees = [];
  const queueKeys = new Set(queue.map(q => q.k));
  score.sort((a, b) => b.stressV.pf - a.stressV.pf || b.v.pf - a.v.pf || a.v.dd - b.v.dd || a.key.localeCompare(b.key));
  for (const row of score) {
    if (nominees.length === 3) break;
    if (families.has(row.family) || !queueKeys.has(row.key)) continue;
    families.add(row.family);
    nominees.push(row);
  }
  const elapsed = process.cpuUsage(cpu);
  const result = { revision: spec.baselineRevision, eligible: pilot.eligible, perAsset, unique: known.size,
    cpuSeconds: (elapsed.user + elapsed.system) / 1e6, cycles, passed, targetPasses: score.length, nominees };
  write(path.join(work, 'control-results.json'), result);
  return result;
}

if (require.main === module) {
  if (!process.argv[2]) throw Error('usage: control.js WORK');
  control(path.resolve(process.argv[2]));
}

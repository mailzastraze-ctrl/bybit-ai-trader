'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { gzipSync, gunzipSync } = require('node:zlib');
const A = '../../../screener/auto/';
const C = require(A + 'cycle');
const D = require(A + 'data');
const F = require(A + 'evalr');
const G = require(A + 'genome');
const LR = require(A + 'learner');
const S = require(A + 'shard');
const ST = require(A + 'stats');
const proto = require('../../auto/protocol.json');
const prior = require('./historical-ledger.json');
const claimed = require('./snapshot.json');
const names = ['legacy', 'structural'];
const budget = 320, cycles = 4, workers = 2;
const clock = '2026-12-24T05:30:00Z';
const cutoff = Date.parse(proto.epochs.disc_end), end = Date.parse(proto.epochs.h_end);
const hour = 3_600_000;
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const write = (file, data) => fs.writeFileSync(file, JSON.stringify(data, null, 2) + '\n');
const shape = g => g.kind + '|' + G.entryShape(g);
const sum = values => values.reduce((a, b) => a + b, 0);
const iso = n => new Date(n).toISOString();
const strong = row => ['strong', 'very_strong'].includes(row.verdict.level);

function records(source, spec, after, before) {
  const bytes = gunzipSync(fs.readFileSync(path.join(source, spec.file)));
  assert.equal(hash(bytes), spec.json_sha256, spec.file);
  return JSON.parse(bytes).filter(row => row[0] >= after && row[0] < before);
}

function panel(source, directory, until) {
  fs.mkdirSync(directory);
  const windows = {};
  for (const [symbol, info] of Object.entries(claimed.markets)) {
    const pair = symbol.slice(0, -4) + '/USDT:USDT';
    const periods = until === cutoff ? ['T_V_input'] : ['T_V_input', 'between_discovery_and_H', 'H'];
    if (Object.values(info.feeds).some(feed => periods.some(period => feed.coverage_after_listing[period].missing))) {
      windows[pair] = { error: 'incomplete native data', periods };
      continue;
    }
    const lower = Math.max(Date.parse(claimed.from), Number(info.instrument.launchTime));
    const trade = records(source, info.feeds.trade, lower, until);
    const mark = records(source, info.feeds.mark, lower, until);
    const settlements = records(source, info.feeds.funding, lower, until);
    assert.equal(trade.length, (until - lower) / hour);
    assert.equal(mark.length, trade.length);
    trade.forEach(([stamp], i) => assert.equal(stamp, mark[i][0]));
    const [t, o, h, l, c, v] = Array.from({ length: 6 }, (_, i) => trade.map(row => Number(row[i])));
    const fund = { t: settlements.map(r => r[0]), r: settlements.map(r => Number(r[1])) };
    const basis = fund.t.map(stamp => {
      const index = (stamp - lower) / hour;
      assert.equal(t[index], stamp, 'Settlement outside an unambiguous trading hour');
      return Number(index > 0 ? mark[index - 1][4] : mark[0][1]) / o[index];
    });
    const file = path.join(directory, D.seriesFile(pair, 'recent'));
    fs.writeFileSync(file, JSON.stringify({ pair, t, o, h, l, c, v, fund, settlement_basis: { t: fund.t, v: basis } }));
    const data = D.loadAsset(directory, pair, until);
    assert(data.quality.ok, JSON.stringify(data.quality));
    windows[pair] = { version: data.version, cutoffs: {} };
    for (const tf of G.TFS) {
      const series = D.series(data, tf, until);
      const w = D.windows(series, proto.epochs);
      assert(w.TV, pair + ' ' + tf + ' lacks T/V');
      windows[pair].cutoffs[tf] = Object.fromEntries(['T1', 'T2', 'T3', 'T', 'V', 'TV', 'H']
        .filter(key => w[key]).map(key => [key, [iso(series.t[w[key][0]]), iso(series.t[w[key][1]] + series._step)]]));
    }
  }
  return windows;
}

function reserve(cycle, states, seen, scheduled) {
  const pending = new Map();
  states.forEach((st, i) => {
    for (const entry of st.ledger.queue || []) {
      if (seen.has(entry.family) || cycle - entry.born <= proto.holdout.mature_cycles) continue;
      const candidates = pending.get(entry.family) || [];
      candidates.push({ ...entry, arm: names[i] });
      pending.set(entry.family, candidates);
    }
  });
  const byScore = (a, b) => b.score - a.score || a.k.localeCompare(b.k);
  const shortlist = [...pending.values()].map(candidates => {
    const [first] = candidates.sort(byScore);
    const arms = candidates.filter(q => q.k === first.k).map(q => q.arm);
    return { ...first, arms, competed_with: candidates.filter(q => q.k !== first.k).map(({ arm, k }) => ({ arm, k })) };
  });
  const ranks = S.pareto(shortlist.map(c => c.rec));
  const order = shortlist.map((q, i) => ({ q, rank: ranks[i] })).sort((a, b) => a.rank - b.rank || byScore(a.q, b.q));
  const perPair = {};
  let structural = 0, all = 0;
  for (const { q } of order) {
    const isOr = G.isStructural(q.g);
    if (all >= proto.holdout.budget_per_cycle || (perPair[q.pair] || 0) >= proto.holdout.budget_per_asset_per_cycle) continue;
    if (isOr && structural >= LR.structuralSlots(proto, proto.holdout.budget_per_cycle)) continue;
    scheduled.push({ ...q, exam_cycle: cycle, look: prior.looks + scheduled.length + 1 });
    seen.add(q.family);
    perPair[q.pair] = (perPair[q.pair] || 0) + 1;
    all++;
    if (isOr) structural++;
  }
}

function otherReserve(items) {
  const correction = Math.round(items.length * proto.search.corrective_share_max);
  // 16 is a strict bound on enabled filters, conditions, exits and risk ablations of a corrective genome.
  return sum(items.map(x => 9 + (G.isStructural(x.g) ? 0 : 9 * G.ablations(x.g).length)))
    + correction * (9 + 9 * 16);
}

async function discovery(directory, out, activePairs) {
  const stateDirs = names.map(arm => path.join(out, arm, 'state'));
  const past = structuredClone(prior.markets);
  const seen = new Set(Object.keys(prior.families)), scheduled = [], audit = {};
  for (const arm of names) audit[arm] = [];
  const states = () => stateDirs.map(dir => C.loadState(dir, proto));
  for (let cycle = 1; cycle <= cycles; cycle++) {
    const loaded = states();
    reserve(cycle, loaded, seen, scheduled);
    const batches = names.map((arm, i) => {
      const folder = path.join(out, arm, 'cycle-' + cycle);
      const planFile = path.join(folder, 'plan.json'), results = path.join(folder, 'results'), proposals = [];
      const plan = C.makePlan({ state: stateDirs[i], 'plan-data': directory, 'legacy-search': arm === 'legacy',
        out: planFile, shards: 1, budget, 'as-of': clock, pairs: activePairs.join(','), proposalTrace: proposals, examined: seen });
      const jobs = plan.shards['0'] || [];
      assert.equal(sum(jobs.map(j => j.items.length)), budget, 'search budget not filled');
      assert(jobs.filter(j => j.items.some(x => G.isStructural(x.g))).length === 0 || arm === 'structural');
      assert(sum(jobs.flatMap(j => j.items).map(x => +G.isStructural(x.g))) <= LR.structuralSlots(proto, budget));
      for (const j of jobs) {
        Object.assign(j, { champions: [], holdout: [], forward: [], trials: past[j.pair].training,
          trialCount: past[j.pair].r0, neighborTrials: past[j.pair].neighbors, auditTrials: true });
      }
      return { arm, plan, jobs, planFile, results, proposals, state: stateDirs[i] };
    });
    for (const [i, batch] of batches.entries()) {
      for (const j of batch.jobs)
        j.otherArmReserve = otherReserve(batches[1 - i].jobs.find(b => b.pair === j.pair)?.items || []);
      write(batch.planFile, batch.plan);
      const done = await S.runShard({ plan: batch.planFile, shard: 0, data: directory, workers,
        out: path.join(batch.results, 'shard.json'), 'deadline-min': 180 });
      assert.deepEqual(done.not_done, []);
      for (const asset of done.assets) {
        assert(!asset.error && !asset.cut && !asset.missing && asset.quality?.ok && asset.discOk,
          JSON.stringify({ pair: asset.pair, error: asset.error, cut: asset.cut, quality: asset.quality }));
        const found = new Set(asset.recs.filter(r => r.r0).map(r => r.k));
        assert(batch.jobs.find(j => j.pair === asset.pair).items.every(x => found.has(x.k)), 'missing R0');
        const p = past[asset.pair];
        past[asset.pair] = { r0: p.r0 + asset.recs.filter(r => r.r0).length,
          neighbors: p.neighbors + asset.neighbor_trials, training: {
            n: p.training.n + asset.trials.n, s: p.training.s + asset.trials.s, s2: p.training.s2 + asset.trials.s2,
          } };
        for (const rec of asset.recs) delete rec._validationDaily;
      }
      C.learn({ state: batch.state, plan: batch.planFile, results: batch.results, 'as-of': clock });
      audit[batch.arm].push({ cycle, proposals: batch.proposals, plan: batch.plan, result: done });
    }
  }
  for (let cycle = cycles + 1; cycle <= cycles + 1 + proto.holdout.mature_cycles; cycle++) reserve(cycle, states(), seen, scheduled);
  const queue = Object.fromEntries(states().map(({ ledger }, i) => [names[i], ledger.queue || []]));
  for (const item of scheduled) {
    const stats = audit[item.arm].flatMap(c => c.result.assets.flatMap(a => a.recs))
      .find(r => r.k === item.k && r.stage >= 3);
    assert(stats?.dsrInputs, 'missing discovery DSR');
    const { aligned, legacy, srVar } = stats.dsrInputs;
    const p = past[item.pair], moments = p.training;
    const pooled = moments.n > 1 ? (moments.s2 - moments.s ** 2 / moments.n) / (moments.n - 1) : 0;
    const variance = Math.max(srVar, pooled);
    const trials = Math.max(stats.dsr.trials, p.r0 + p.neighbors, moments.n);
    const correction = Math.min(stats.dsr.p, ST.dsr(aligned, trials, variance).dsr, ST.dsr(legacy, moments.n, variance).dsr);
    item.rec.dsr = { ...stats.dsr, p: correction, trials, training_sharpes: moments.n, p_at_R2: stats.dsr.p };
  }
  return { audit, scheduled, queue, past };
}

function exams(frozen, directory, windows) {
  const all = [];
  for (const pair of new Set(frozen.scheduled.map(x => x.pair))) {
    const rows = frozen.scheduled.filter(x => x.pair === pair);
    const active = rows.filter(x => x.rec.dsr.p >= proto.rungs.R2.dsr_tv);
    const asset = windows[pair]?.error ? null : D.loadAsset(directory, pair, end);
    const byKey = new Map(asset && active.length ? F.holdoutMany(asset, active.map(x => x.g), proto)
      .map((exam, i) => [active[i].k, exam]) : []);
    for (const row of rows) {
      const exam = byKey.get(row.k);
      const verdict = exam?.status === 'ok' ? F.verdict(exam, row.rec, proto, prior.looks + frozen.scheduled.length, row.look)
        : { level: 'unexamined', why: [exam?.status || (asset ? 'pooled DSR' : 'incomplete Bybit H')] };
      all.push({ ...row, exam, verdict, evidence_scope: proto.holdout.evidence_scope });
    }
  }
  return all.sort((a, b) => a.look - b.look);
}

function summary(frozen, examined, windows) {
  return Object.fromEntries(Object.entries(windows).map(([pair, coverage]) => {
    const arms = Object.fromEntries(names.map(arm => {
      const runs = frozen.audit[arm];
      const assets = runs.flatMap(c => c.result.assets.filter(a => a.pair === pair));
      const trials = assets.flatMap(a => a.recs);
      const proposals = runs.flatMap(x => x.proposals).filter(x => x.g?.pair === pair);
      const outcomes = examined.filter(row => row.pair === pair && row.arms.includes(arm));
      const r2 = trials.filter(r => r.stage >= 3);
      const or = trials.filter(r => r.r0 && G.isStructural(r.g));
      const main = sum(runs.map(c => c.plan.shards['0']?.find(j => j.pair === pair)?.items.length || 0));
      return [arm, { proposals: proposals.length, main, r0: trials.filter(r => r.r0).length,
        r0_pass: trials.filter(r => r.stage >= 1).length, r1: trials.filter(r => r.stage >= 2).length, r2: r2.length,
        keys: new Set(trials.map(r => r.k)).size, forms: new Set(trials.map(r => shape(r.g))).size,
        or: or.length, or_forms: new Set(or.map(r => shape(r.g))).size, or_r2: r2.filter(r => G.isStructural(r.g)).length,
        neighbors: sum(assets.map(a => a.neighbor_trials)),
        h: outcomes.map(({ k, g, look, verdict, exam, score }) => ({ k, g, look, verdict, score,
          h: exam?.h, stress: exam?.stress, nulls: exam?.nulls, p_null: exam?.p_null })),
        r2_without_reservation: r2.filter(r => !outcomes.some(h => h.k === r.k)).map(r => ({ k: r.k, family: G.family(r.g) })),
      }];
    }));
    const selected = examined.filter(row => row.pair === pair && G.isStructural(row.g) && strong(row))
      .sort((a, b) => b.score - a.score || a.k.localeCompare(b.k));
    return [pair, { ...coverage, arms, qualifying_or: selected.map(x => x.k), selected: selected[0]?.k ?? null }];
  }));
}

async function main() {
  if (process.argv.length !== 4) throw new Error('Usage: node run.cjs <frozen-gzip-directory> <fresh-work-directory>');
  const source = path.resolve(process.argv[2]), out = path.resolve(process.argv[3]);
  fs.mkdirSync(out);
  const tvDir = path.join(out, 'discovery'), historyDir = path.join(out, 'examiner');
  const tv = panel(source, tvDir, cutoff);
  const active = Object.entries(tv).filter(([, status]) => !status.error).map(([pair]) => pair);
  if (!active.length) throw new Error('No markets with verified discovery coverage');
  const start = performance.now();
  const frozen = await discovery(tvDir, out, active);
  write(path.join(out, 'frozen-before-H.json'), frozen);
  const windows = panel(source, historyDir, end);
  const examined = exams(frozen, historyDir, windows);
  const file = path.join(out, 'trials.json.gz');
  fs.writeFileSync(file, gzipSync(JSON.stringify({ ...frozen, examined }), { level: 9 }));
  const seconds = (performance.now() - start) / 1000;
  write(path.join(out, 'summary.json'), { node: process.version, budget, cycles, workers, clock,
    seconds: +seconds.toFixed(2), prior_looks: prior.looks, reserved_looks: frozen.scheduled.length,
    exams: examined.filter(r => r.exam?.status === 'ok').length, discovery_windows: tv,
    markets: summary(frozen, examined, windows), trials_sha256: hash(fs.readFileSync(file)) });
}

main().catch(error => { console.error(error); process.exitCode = 1; });

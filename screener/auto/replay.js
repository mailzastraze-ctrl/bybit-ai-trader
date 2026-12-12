'use strict';
// Replay exact past passes and current Demo controls. Freeze the variants before running discovery.
// Usage: node screener/auto/replay.js seeds.json BYBIT_DATA ledger.json results.json
const fs = require('node:fs');
const path = require('node:path');
const D = require('./data.js');
const G = require('./genome.js');
const L = require('./lib.js');
const P = require('./portfolio.js');
const S = require('./shard.js');
const V = require('./evalr.js');

const protocol = path.join(__dirname, '../../research/auto/protocol.json');
const addedFilters = [
  ['htf', 200], ['vol', 1], ['vol', 2], ['adx', 1], ['adx', 2], ['weekend', 1],
];
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));

function exact(c) {
  if (!c?.pair || !G.TFS.includes(c.timeframe) || !c.params || !c.exits?.sl ||
      (!G.RULES.includes(c.strategy) && c.strategy !== 'external_frozen')) return null;
  const { sl, tp = 0, tr = 0, hold = 0 } = c.exits;
  return G.norm({ v: 1, kind: 'rule', pair: c.pair, tf: c.timeframe, rule: c.strategy,
    params: { ...c.params }, filters: { ...c.filters }, risk: { sl, tp, tr, hold } });
}

function prepare(seeds) {
  const originals = [], entries = new Map();
  function add(g, id, change) {
    const k = G.key(g);
    if (!entries.has(k)) entries.set(k, { k, g, op: change, grp: 'guided', origins: [] });
    entries.get(k).origins.push({ id, change });
    return k;
  }
  for (const { source, config, passed_at, exam_run } of seeds) {
    const g = exact(config), id = config.id;
    const original = { id, name: config.name, source, passed_at, exam_run, pair: config.pair,
      timeframe: config.timeframe, key: g ? add(g, id, 'exact') : null };
    originals.push(original);
    if (!g) continue;
    for (const [filter, value] of addedFilters) {
      if (g.filters[filter]) continue;
      add(G.norm({ ...g, filters: { ...g.filters, [filter]: value } }), id, `add:${filter}=${value}`);
    }
    const sameParams = L.keyOf(g.params);
    const neighbors = G.neighbors(g, 64).filter(n => L.keyOf(n.params) !== sameParams &&
      L.keyOf(n.filters) === L.keyOf(g.filters)).slice(0, 4);
    for (const next of neighbors) add(next, id, 'one parameter step');
  }
  return { originals, entries };
}

function run(input, data, ledger) {
  const proto = read(protocol);
  const until = Date.parse(proto.epochs.disc_end + 'T00:00:00Z');
  const { originals, entries } = prepare(input.seeds);
  const byAsset = new Map();
  for (const entry of entries.values()) {
    if (!byAsset.has(entry.g.pair)) byAsset.set(entry.g.pair, []);
    byAsset.get(entry.g.pair).push(entry);
  }
  const assets = new Map([...byAsset.keys()].map(pair => [pair, D.loadAsset(data, pair, until)]));
  const roster = originals.filter(o => o.source === 'demo').map(o => ({ id: o.id, name: o.name, g: entries.get(o.key)?.g }));
  const curves = {};
  for (const { id, g } of roster) {
    const asset = assets.get(g?.pair);
    if (asset?.quality.ok) curves[id] = { genome: G.key(g), TV: V.dailyOn(asset, g, proto, 'TV') };
  }
  const reference = P.reference(roster, curves, 'TV');
  const looked = new Set(Object.keys(ledger.families || {}).map(S.canonicalFamily));
  const results = [], coverage = [];
  for (const [pair, items] of byAsset) {
    const job = { pair, items, profiled: true, trials: ledger.assets[pair]?.trials };
    const asset = assets.get(pair);
    const shard = S.processAsset(job, { data, proto, plan: { diagWeights: {} }, known: new Set() });
    const recs = new Map(shard.recs.map(r => [r.k, r]));
    const windows = new Map();
    coverage.push({ pair, dataVersion: asset?.version, span: shard.span, quality: shard.quality,
      discoveryDays: shard.disc_days, pbo: shard.pbo, extraTrials: shard.recs.length - items.length });
    for (const item of items) {
      const { k, g } = item, rec = recs.get(k);
      let parentValidation;
      if (asset?.quality.ok && item.origins.some(o => o.change === 'exact')) {
        if (!windows.has(g.tf)) {
          const series = D.series(asset, g.tf, until);
          windows.set(g.tf, { series, valid: D.windows(series, proto.epochs).V });
        }
        const { series, valid } = windows.get(g.tf);
        if (valid) parentValidation = V.brief(V.bt(series, V.signalsOf(series, g), g, valid).m);
      }
      const portfolio = rec?._validationDaily ? P.compare(rec._validationDaily, reference) : null;
      results.push({ k, origins: item.origins, g, description: G.describe(g), stage: rec?.stage ?? null,
        why: rec?.why || (rec ? null : asset?.quality.why.join(', ') || 'missing market data'),
        r0: rec?.r0, r1: rec?.r1, v: rec?.v || parentValidation, stress: rec?.stress,
        neighbors: rec?.neighbors, dsr: rec?.dsr, r2fails: rec?.r2fails, null_tv: rec?.null_tv,
        portfolio: portfolio && { status: portfolio.status, maxCorr: portfolio.maxCorr, deltaPF: portfolio.deltaPF,
          deltaDD: portfolio.deltaDD, deltaNet: portfolio.deltaNet }, familyExamined: looked.has(S.canonicalFamily(G.family(g))) });
    }
    for (const rec of shard.recs.filter(r => !entries.has(r.k))) {
      results.push({ k: rec.k, origins: [{ id: rec.parent, change: rec.op }], g: rec.g, description: G.describe(rec.g),
        stage: rec.stage, why: rec.why, r0: rec.r0, r1: rec.r1, v: rec.v, stress: rec.stress, r2fails: rec.r2fails,
        neighbors: rec.neighbors, dsr: rec.dsr, null_tv: rec.null_tv, familyExamined: looked.has(S.canonicalFamily(G.family(rec.g))) });
    }
  }
  return {
    sourceRun: input.source_run, sourceDigest: input.artifact_digest, ledger: { cycle: ledger.cycles.at(-1)?.cycle, looks: ledger.looks },
    market: 'Bybit native 1h, funding from published settlements', discoveryEnd: proto.epochs.disc_end,
    filters: addedFilters, maxParamVariants: 4, planned: entries.size, originals, coverage, results,
  };
}

if (require.main === module) {
  const [seedFile, data, ledgerFile, out] = process.argv.slice(2);
  if (!out) throw new Error('Expected seed file, data directory, ledger and results path');
  const report = run(read(seedFile), data, read(ledgerFile));
  fs.writeFileSync(out, JSON.stringify(report) + '\n');
  console.log(JSON.stringify({
    originals: report.originals.length, planned: report.planned, evaluated: report.results.filter(r => r.stage != null).length,
    r1: report.results.filter(r => r.stage >= 2).length, r2: report.results.filter(r => r.stage >= 3).length,
  }));
}

module.exports = { prepare, run };

/* Candidate ranking comparison on a shared pool of native Bybit hypotheses.
 * Autolab's thresholds stay fixed. Freeze the one nominee per asset and method before
 * reading the holdout. Run against archived data only. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const D = require('../../screener/auto/data.js');
const V = require('../../screener/auto/evalr.js');
const R = require('../../screener/recheck.js');
const G = require('../../screener/auto/genome.js');
const L = require('../../screener/auto/lib.js');
const ST = require('../../screener/auto/stats.js');

const PROTOCOL = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'auto', 'protocol.json')));
const FAMILIES = new Set();
const BUDGET = 900;
const UNTIL = Date.parse(PROTOCOL.epochs.disc_end);
const SHORT_DAYS = 90;

function discover(dir, pair) {
  const asset = D.loadAsset(dir, pair, UNTIL);
  if (!asset?.quality.ok) return {pair, error: 'invalid or missing native discovery'};
  const series = new Map(), nulls = new Map();
  function seriesOf(tf) {
    if (!series.has(tf)) {
      const d = D.series(asset, tf, UNTIL);
      series.set(tf, {d, w: D.windows(d, PROTOCOL.epochs), proto: PROTOCOL});
    }
    return series.get(tf);
  }
  function nullsTV(tf) {
    if (!nulls.has(tf)) {
      nulls.set(tf, Array.from({length: PROTOCOL.rungs.R2.null_tv.nulls}, (_, i) =>
        D.series({...asset, d: R.nullHistory(asset.d, 9101 + i)}, tf)));
    }
    return nulls.get(tf);
  }
  const random = L.mulberry32(L.seedOf(pair, 'recency-registered-1'));
  const contexts = {pair, hasFund: !!asset.fund, hasOI: !!asset.oi};
  const planned = new Map();
  for (let i = 0; planned.size < BUDGET && i < 2 * BUDGET; i++) {
    const g = G.random(random, {...contexts, kind: i % 4 ? 'combo' : 'rule'});
    if (G.validGenome(g)) planned.set(G.key(g), g);
  }
  for (const g of planned.values()) FAMILIES.add(G.family(g).split('|').slice(1).join('|'));
  const first = [];
  for (const g of planned.values()) {
    const ctx = seriesOf(g.tf);
    if (!ctx.w.V) continue;
    const rec = V.discover(g, ctx, {r0Only: true});
    if (rec.stage >= 1) first.push({...rec, g});
  }
  first.sort((a, b) => b.r0.sharpe - a.r0.sharpe);
  const records = first.slice(0, Math.ceil(first.length * PROTOCOL.rungs.R0.keep_share)).map(row =>
    ({...row, ...V.discover(row.g, seriesOf(row.g.tf), {passedR0: row.r0})}));
  const r1 = records.filter(row => row.stage >= 2);
  const dates = [...new Set(r1.flatMap(r => r._tvDays))].sort((a, b) => a - b);
  const matrix = r1.map(r => {
    const byDay = new Map(r._tvDays.map((day, i) => [day, r._tv[i]]));
    return dates.map(day => byDay.get(day) || 0);
  });
  const pbo = r1.length >= 4 ? ST.pbo(matrix, 10).pbo : null;
  const srVar = Math.max(1e-8, L.sd(records.filter(r => r.r1).map(r => r.r1.sharpe / Math.sqrt(365))) ** 2);
  const r2 = [];
  for (const row of r1) {
    const ctx = seriesOf(row.g.tf);
    V.confirm(row.g, row, {...ctx, pbo, nullsTV}, {n: planned.size, srVar});
    if (row.stage < 3) continue;
    const [start, end] = ctx.w.V;
    const bars = Math.round(SHORT_DAYS * 1440 / D.TF_MIN[row.g.tf]);
    const recent = V.bt(ctx.d, V.signalsOf(ctx.d, row.g), row.g, [Math.max(start, end + 1 - bars), end],
      {stress: V.STRESS}).m;
    row.recent = V.brief(recent);
    r2.push(row);
  }
  const baseline = r2.sort((a, b) => b.v.sharpe - a.v.sharpe || a.k.localeCompare(b.k))[0];
  const recent = r2.filter(r => r.recent.trades >= 6 && r.recent.net > 0)
    .sort((a, b) => b.recent.sharpe - a.recent.sharpe || a.k.localeCompare(b.k))[0];
  return {pair, n: planned.size, version: asset.version, hasOI: !!asset.oi, hasFund: !!asset.fund,
    r0: first.length, r1: r1.length, r2: r2.length, pbo, baseline, recent};
}

function evaluate(dir, rows) {
  const looks = new Set(rows.flatMap(r => ['baseline', 'recent'].flatMap(m => r[m] ? [r.pair + r[m].k] : []))).size;
  return rows.map(({baseline, recent, ...row}) => {
    const asset = D.loadAsset(dir, row.pair, Date.parse(PROTOCOL.epochs.h_end));
    const chosen = [...new Map([baseline, recent].filter(Boolean).map(r => [r.k, r])).values()];
    const exams = asset?.quality.ok ? V.holdoutMany(asset, chosen.map(r => r.g), PROTOCOL) : [];
    const summaries = Object.fromEntries(chosen.map((r, i) => {
      const scored = exams[i];
      return [r.k, {id: r.k, strategy: G.describe(r.g), validation: r.v, recent: r.recent, exam: scored?.h,
        stress: scored?.stress, verdict: scored?.status === 'ok' ? V.verdict(scored, r, PROTOCOL, looks).level : 'missing'}];
    }));
    return {...row, baseline: baseline ? summaries[baseline.k] : null, recent: recent ? summaries[recent.k] : null};
  });
}

const [dir, output, ...pairs] = process.argv.slice(2);
const discovery = pairs.map(pair => discover(dir, pair));
const results = evaluate(dir, discovery);
fs.writeFileSync(output, JSON.stringify({budgetPerAsset: BUDGET, epochs: PROTOCOL.epochs,
  structures: FAMILIES.size, results}, null, 2));

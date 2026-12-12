'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const E = require('../../screener/engine');
const S = require('../../screener/screen');
const PH = require('../../screener/prehistory');
const { nullHistory } = require('../../screener/recheck');
const D = require('../../screener/auto/data');
const CY = require('../../screener/auto/cycle');
const V = require('../../screener/auto/evalr');
const ST = require('../../screener/auto/stats');
const PF = require('../../screener/auto/portfolio');
const L = require('../../screener/auto/lib');
const sig = require('./signals');
const spec = require('./protocol.json');
const proto = require('../auto/protocol.json');

const DISC_END = Date.parse(proto.epochs.disc_end);
const sha = buf => crypto.createHash('sha256').update(buf).digest('hex');
const read = file => JSON.parse(fs.readFileSync(file));
const write = (file, value, flag = 'w') => fs.writeFileSync(file, JSON.stringify(value, null, 2) + '\n', { flag });

function openPanel(work, phase) {
  const directory = path.join(work, phase);
  const output = path.join(work, phase + '-hourly');
  const audit = read(path.join(directory, 'audit.json'));
  const end = phase === 'discovery' ? DISC_END : Date.parse(proto.epochs.h_end);
  assert.equal(audit.end, end);
  fs.mkdirSync(output, { recursive: true });
  const panel = new Map();
  for (const [coin, coverage] of Object.entries(audit.symbols)) {
    const pair = coverage.symbol.slice(0, -4) + '/USDT:USDT';
    const name = D.seriesFile(pair, 'recent'), bytes = fs.readFileSync(path.join(directory, name));
    assert.equal(sha(bytes), coverage.sha256, coin + ' checksum');
    const raw = JSON.parse(bytes);
    assert.equal(raw.t.at(-1) + raw.base_minutes * 60_000, end, coin + ' cutoff');
    const dataOk = coverage.missingUnresolved === 0 && coverage.funding.ok;
    const hourly = dataOk ? series(raw, 60) : null;
    if (hourly) {
      const { t, o, h, l, c, v } = hourly;
      write(path.join(output, name), { pair, base_minutes: 60, t, o, h, l, c, v, fund: raw.fund, oi: raw.oi });
    }
    const windows = hourly ? D.windows(hourly, proto.epochs) : {};
    panel.set(coin, { pair, raw, hourly, windows, dataOk, coverage });
  }
  return { panel, audit, hourlyDirectory: output };
}

function series(raw, minutes) {
  const step = raw.base_minutes * 60_000;
  assert.equal(minutes % raw.base_minutes, 0);
  const d = PH.aggregate(raw, minutes / raw.base_minutes, step);
  d._step = minutes * 60_000;
  d._fund = E.prepare(d, raw.fund.t, raw.fund.r, String(minutes)).fundBar;
  return d;
}

function at(t, time) {
  let lo = 0, hi = t.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (t[mid] < time) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function bounds(d, start, end) {
  const from = at(d.t, start), to = at(d.t, end) - 1;
  return from < to ? [from, to] : null;
}

function anchoredWindows(d, anchor, windows) {
  return Object.fromEntries(['T', 'T1', 'T2', 'T3', 'V', 'TV'].map(name => {
    const [start, end] = windows[name];
    return [name, bounds(d, anchor.t[start], anchor.t[end] + anchor._step)];
  }));
}

function run(d, sg, recipe, w, stress = null, equity = false) {
  const minutes = d._step / 60_000;
  const { sl, tp, hours, trail = 0, maxBars = 0 } = recipe.exit;
  const st = S.settings({ sl, tp, tr: trail, hold: hours ? hours * 60 / minutes : maxBars }, d);
  if (stress) {
    st.takerFee *= stress.fee;
    st.makerFee *= stress.fee;
    st.slippage *= stress.slip;
  }
  const b = E.backtest(d, sg, st, { from: w[0], to: w[1], fundBar: d._fund, equity });
  const m = E.computeMetrics(b, d, st, String(minutes));
  const closed = m.trades - Number(b.trades.at(-1)?.reason === 'end');
  return { m, trades: b.trades, from: w[0], eq: b.eq, closed, tpm: closed / m.days * 30.44 };
}

const brief = r => ({ ...V.brief(r.m), tpm: L.r3(r.tpm), closed: r.closed,
  funding: L.r2(r.m.funding), fees: L.r2(r.m.fees) });
const frequency = r => r.tpm >= spec.target.minTpm && r.tpm <= spec.target.maxTpm;
const distance = r => Math.max(spec.target.minTpm - r.tpm, 0, r.tpm - spec.target.maxTpm);
const key = recipe => L.keyOf(recipe);

function calendar(d, r) {
  const dates = L.dailyReturns(r.eq, d.t, r.from);
  const consecutive = dates.days.map((day, i) => i > 0 && day === dates.days[i - 1] + 1);
  const endsOnBoundary = (r.eq.length
    && (d.t[r.from + r.eq.length - 1] + d._step) % L.DAY === 0);
  const keep = (_, i) => consecutive[i] && (i < dates.days.length - 1 || endsOnBoundary);
  return { days: dates.days.filter(keep), r: dates.r.filter(keep) };
}

function reference(panel, start, end) {
  const roster = CY.champions(), curves = {};
  for (const c of roster) {
    const asset = panel.get(c.pair.split('/')[0]);
    if (!asset?.dataOk || !c.g) continue;
    const d = series(asset.raw, D.TF_MIN[c.g.tf]);
    const w = bounds(d, start, end);
    if (!w) continue;
    const r = V.bt(d, V.signalsOf(d, c.g), c.g, w, { equity: true });
    curves[c.id] = { genome: key(c.g), values: { ...calendar(d, r), h: V.brief(r.m) } };
  }
  return PF.reference(roster, curves, 'values');
}

function grid(coin) {
  const rows = [];
  for (const [family, { lookbacks, thresholds }] of Object.entries(spec.families)) {
    for (const tf of Object.keys(spec.timeframes)) {
      for (const lookback of lookbacks) for (const threshold of thresholds) {
        for (const exit of spec.exits) for (const filtered of [false, true]) {
          rows.push({ coin, family, tf, lookback, threshold, exit, filtered });
        }
      }
    }
  }
  return rows;
}

function training(panel, coin) {
  const asset = panel.get(coin), btc = panel.get(spec.btcReference), ctx = {};
  for (const [tf, minutes] of Object.entries(spec.timeframes)) {
    const d = series(asset.raw, minutes), b = series(btc.raw, minutes);
    const w = anchoredWindows(d, asset.hourly, asset.windows);
    ctx[tf] = { d, b, w, features: sig.featureCache(d, b) };
  }
  const { R0, R1 } = proto.rungs;
  const records = grid(coin).map(recipe => {
    const { d, w, features } = ctx[recipe.tf];
    const sg = sig.signals(d, recipe, features);
    const m0 = run(d, sg, recipe, w.T3).m;
    const eligible = m0.trades >= R0.trades && m0.netPct > R0.net_gt && m0.pf >= R0.pf;
    return { recipe, stage: 0, eligible, r0Sharpe: m0.sharpe,
      r0fail: m0.trades < R0.trades ? 'R0 trades' : 'R0 profit' };
  });
  for (const family of Object.keys(spec.families)) for (const tf of Object.keys(spec.timeframes)) {
    for (const filtered of [false, true]) {
      const rows = records.filter(r => r.eligible && r.recipe.family === family
        && r.recipe.tf === tf && r.recipe.filtered === filtered);
      rows.sort((a, b) => b.r0Sharpe - a.r0Sharpe || key(a.recipe).localeCompare(key(b.recipe)));
      for (const r of rows.slice(0, Math.ceil(rows.length * R0.keep_share))) r.stage = 1;
    }
  }
  for (const r of records) {
    const { d, w, features } = ctx[r.recipe.tf], sg = sig.signals(d, r.recipe, features);
    const t = run(d, sg, r.recipe, w.T);
    r.t = brief(t);
    if (r.stage < 1) {
      r.why = r.eligible ? 'R0 halved' : r.r0fail;
      continue;
    }
    const blocks = [w.T1, w.T2, w.T3].map(([from, to]) => t.trades
      .filter(tr => tr.ei >= from && tr.ei <= to).reduce((sum, tr) => sum + tr.pct, 0));
    if (t.m.trades < R1.trades) r.why = 'R1 trades';
    else if (t.m.netPct <= R1.net_gt || t.m.pf < R1.pf) r.why = 'R1 profit';
    else if (t.m.maxDD > R1.dd) r.why = 'R1 drawdown';
    else if (blocks.filter(pnl => L.r2(pnl) > 0).length < R1.blocks_positive) r.why = 'R1 unstable';
    else r.stage = 2;
  }
  return { records, ctx };
}

function selectTrainingPair(rows) {
  const order = rows.slice().sort((a, b) => {
    const priority = r => 2 * Number(r.stage >= 2 && frequency(r.t)) + Number(frequency(r.t));
    return priority(b) - priority(a) || distance(a.t) - distance(b.t)
      || b.stage - a.stage || b.t.sharpe - a.t.sharpe || key(a.recipe).localeCompare(key(b.recipe));
  });
  const { lookback, threshold, exit } = order[0].recipe;
  return rows.filter(r => r.recipe.lookback === lookback && r.recipe.threshold === threshold
    && r.recipe.exit === exit);
}

function neighbours(recipe) {
  const { lookbacks, thresholds } = spec.families[recipe.family];
  const near = (array, value) => {
    const i = array.indexOf(value);
    return [array[i - 1], array[i + 1]].filter(x => x != null);
  };
  const candidates = [];
  for (const n of [recipe.lookback, ...near(lookbacks, recipe.lookback)]) {
    for (const t of [recipe.threshold, ...near(thresholds, recipe.threshold)]) {
      if (n !== recipe.lookback || t !== recipe.threshold) candidates.push({ ...recipe, lookback: n, threshold: t });
    }
  }
  return candidates;
}

function nullRun(d, btc, recipe, w, seed, paired) {
  const n = { ...d, ...nullHistory(d, seed) };
  const b = paired ? nullHistory(btc, seed) : null;
  const sg = sig.signals(n, recipe, sig.featureCache(n, b));
  return run(n, sg, recipe, w);
}

function confirm(row, ctx, trials, pbo) {
  const { d, b, w, features } = ctx;
  const g = row.recipe, R2 = proto.rungs.R2;
  const sg = sig.signals(d, g, features);
  const v = run(d, sg, g, w.V, null, true);
  const stressV = run(d, sg, g, w.V, V.STRESS);
  row.v = brief(v);
  row.stressV = brief(stressV);
  row._calendar = calendar(d, v);
  const fail = [];
  if (row.stage < 2) return;
  if (v.m.trades < R2.trades) fail.push('V trades');
  if (v.m.netPct <= R2.net_gt || v.m.pf < R2.pf) fail.push('V profit');
  if (!frequency(v)) fail.push('V frequency');
  if (stressV.m.netPct <= 0) fail.push('V cost stress');
  if (fail.length) {
    row.why = 'R2 ' + fail[0];
    row.r2fails = fail;
    return;
  }
  const stress = run(d, sg, g, w.TV, V.STRESS);
  row.stressTV = brief(stress);
  if (stress.m.netPct <= R2.stress_net_gt) fail.push('cost stress');
  const nb = neighbours(g);
  const positive = nb.filter(q => run(d, sig.signals(d, q, features), q, w.T).m.netPct > 0).length;
  row.neighbors = { n: nb.length, positive };
  if (positive / nb.length < R2.neighbors_positive_share) fail.push('neighbours');
  const tv = run(d, sg, g, w.TV, null, true);
  const dsr = ST.dsr(L.dailyReturns(tv.eq, d.t, tv.from).r, trials.n, trials.var);
  row.dsr = { p: L.r4(dsr.dsr), sr: L.r4(dsr.sr), sr0: L.r4(dsr.sr0), trials: trials.n };
  if (dsr.dsr < R2.dsr_tv) fail.push('deflated Sharpe');
  row.pbo = pbo;
  if (pbo == null || pbo > R2.pbo_max) fail.push('PBO of this asset selection');
  if (!fail.length) {
    const paired = g.family === 'btc_relative_strength';
    const btc = paired ? sig.aligned(d, b) : null;
    let better = 0;
    for (let i = 1; i <= R2.null_tv.nulls; i++) {
      if (nullRun(d, btc, g, w.TV, 9100 + i, paired).m.sharpe >= tv.m.sharpe) better++;
    }
    const p = (1 + better) / (1 + R2.null_tv.nulls);
    row.nullTV = { count: R2.null_tv.nulls, p };
    if (p > R2.null_tv.p_max) fail.push('null histories on T+V');
  }
  row.r2fails = fail;
  if (fail.length) row.why = 'R2 ' + fail[0];
  else row.stage = 3;
}

function searchAsset(panel, coin) {
  const { records, ctx } = training(panel, coin);
  const sr = records.map(r => r.t.sharpe / Math.sqrt(365));
  const trials = { n: sr.length, var: Math.max(1e-8, L.sd(sr) ** 2) };
  const candidates = records.filter(r => r.stage >= 2);
  const paths = candidates.map(({ recipe }) => {
    const { d, w, features } = ctx[recipe.tf];
    return calendar(d, run(d, sig.signals(d, recipe, features), recipe, w.TV, null, true));
  });
  const common = paths.length ? paths[0].days.filter(day => paths.every(p => p.days.includes(day))) : [];
  const aligned = paths.map(p => {
    const values = new Map(p.days.map((day, i) => [day, p.r[i]]));
    return common.map(day => values.get(day));
  });
  const pbo = ST.pbo(aligned).pbo;
  const chosen = [];
  for (const family of Object.keys(spec.families)) for (const tf of Object.keys(spec.timeframes)) {
    const group = records.filter(r => r.recipe.family === family && r.recipe.tf === tf);
    chosen.push(...selectTrainingPair(group));
  }
  const refs = {};
  for (const row of chosen) {
    const c = ctx[row.recipe.tf];
    confirm(row, c, trials, pbo);
    if (!refs[row.recipe.tf]) {
      refs[row.recipe.tf] = reference(panel, c.d.t[c.w.V[0]], c.d.t[c.w.V[1]] + c.d._step);
    }
    row.portfolioV = PF.compare(row._calendar, refs[row.recipe.tf]);
    delete row._calendar;
  }
  const reasons = {};
  for (const r of records) if (r.why) reasons[r.why] = (reasons[r.why] || 0) + 1;
  return { coin, tests: records.length, r1: candidates.length,
    r2: chosen.filter(r => r.stage === 3).length, pbo, reasons, validation: chosen };
}

function originalControls(panel, recipes) {
  const controls = Object.entries(recipes);
  const start = Math.max(...controls.flatMap(([coin]) => {
    const a = panel.get(coin);
    return a.windows.V ? [a.hourly.t[a.windows.V[0]]] : [];
  }));
  const begin = Math.ceil(start / L.DAY) * L.DAY;
  if (!Number.isFinite(begin)) return null;
  const metrics = controls.map(([coin, recipe]) => {
    const a = panel.get(coin);
    if (!a.dataOk || !Number.isFinite(begin)) return { coin, recipe, status: 'data unavailable' };
    const d = series(a.raw, recipe.minutes), w = bounds(d, begin, DISC_END);
    if (!w) return { coin, recipe, status: 'insufficient validation history' };
    const sg = sig.originals(d, recipe);
    return { coin, recipe, base: brief(run(d, sg, { exit: recipe }, w)),
      stress: brief(run(d, sg, { exit: recipe }, w, V.STRESS)) };
  });
  return { start: new Date(begin).toISOString(), end: new Date(DISC_END).toISOString(), metrics };
}

function discover(work, originalsFile) {
  const { panel, audit } = openPanel(work, 'discovery');
  assert(panel.get(spec.btcReference)?.dataOk, 'BTC reference data failed QA');
  const markets = spec.markets.filter(coin => coin !== spec.btcReference);
  const eligible = markets.filter(coin => panel.get(coin).windows.T && D.quality(panel.get(coin).hourly).ok);
  assert(eligible.length >= 8, 'Fewer than eight markets passed discovery QA');
  const cpu = process.cpuUsage();
  const assets = eligible.map(coin => {
    const r = searchAsset(panel, coin);
    console.log(coin, 'tests', r.tests, 'R1', r.r1, 'R2', r.r2, 'PBO', r.pbo);
    return r;
  });
  const elapsed = process.cpuUsage(cpu);
  const result = { revision: spec.baselineRevision, audit, eligible, assets,
    exclusions: markets.filter(coin => !eligible.includes(coin)).map(coin => {
      const a = panel.get(coin);
      return { coin, reason: a.dataOk ? 'Autolab history/quality gate' : 'Bybit candle/funding QA',
        discoveryDays: a.windows.disc_days };
    }),
    budget: assets.reduce((n, a) => n + a.tests, 0), cpuSeconds: (elapsed.user + elapsed.system) / 1e6,
    originals: originalsFile ? originalControls(panel, read(originalsFile)) : null };
  write(path.join(work, 'discovery-results.json'), result);
  return result;
}

function compareValidation(a, b) {
  const px = r => Number(r.portfolioV?.qualified);
  return px(b) - px(a) || b.stressV.pf - a.stressV.pf || b.v.pf - a.v.pf
    || a.v.dd - b.v.dd || key(a.recipe).localeCompare(key(b.recipe));
}

function seal(work) {
  const discovery = read(path.join(work, 'discovery-results.json'));
  const control = read(path.join(work, 'control-results.json'));
  assert.equal(control.unique, discovery.budget, 'Unmatched benchmark budget');
  assert.deepEqual(control.eligible, discovery.eligible, 'Unmatched benchmark markets');
  const rows = discovery.assets.flatMap(a => a.validation).filter(r => r.stage === 3);
  const pilot = [];
  for (const family of Object.keys(spec.families)) {
    const best = rows.filter(r => r.recipe.family === family).sort(compareValidation)[0];
    if (best) pilot.push({ recipe: best.recipe, key: key(best.recipe), dsr: best.dsr });
  }
  const manifest = { version: 1, frozenAt: new Date().toISOString(), priorLabLooks: require('../auto/summary.json').totals.looks,
    discoverySha256: sha(fs.readFileSync(path.join(work, 'discovery-results.json'))),
    controlSha256: sha(fs.readFileSync(path.join(work, 'control-results.json'))),
    pilot, control: control.nominees };
  write(path.join(work, 'sealed.json'), manifest, 'wx');
  console.log('Sealed nominees', JSON.stringify({ pilot, control: manifest.control }));
}

function holdout(d, btc, frozen, w) {
  const { recipe, key: id } = frozen, H = proto.holdout;
  const sg = sig.signals(d, recipe, sig.featureCache(d, btc));
  const r = run(d, sg, recipe, w, null, true);
  const dr = L.dailyReturns(r.eq, d.t, r.from);
  const pcts = r.trades.map(t => t.pct);
  const bc = ST.bootCI(dr.r, { seed: L.seedOf(id, 'boot') });
  const ruin = {};
  for (const lev of [1, 3, 7]) {
    ruin['x' + lev] = ST.ruin(pcts, { lev, perYear: r.m.trades / r.m.days * 365, seed: L.seedOf(id, 'ruin' + lev) });
  }
  let better = 0, count = 0;
  const paired = recipe.family === 'btc_relative_strength';
  const b = paired ? sig.aligned(d, btc) : null;
  if (r.m.trades >= H.candidate.trades && r.m.netPct > 0) {
    let limit = H.nulls_first;
    for (let i = 1; i <= limit; i++) {
      if (nullRun(d, b, recipe, w, 7001 + i, paired).m.sharpe >= r.m.sharpe) better++;
      count++;
      if (i === H.nulls_first && (1 + better) / (1 + count) <= H.extend_if_p_below) limit = H.nulls_more;
    }
  }
  return { status: 'ok', h: brief(r), stress: brief(run(d, sg, recipe, w, V.STRESS)),
    boot: { lo: bc.lo == null ? null : bc.lo * 365 * 100, hi: bc.hi == null ? null : bc.hi * 365 * 100 },
    ruin, p_null: count ? (1 + better) / (1 + count) : null, nulls: count, _daily: calendar(d, r) };
}

function examine(work) {
  const f = read(path.join(work, 'sealed.json'));
  assert.equal(f.discoverySha256, sha(fs.readFileSync(path.join(work, 'discovery-results.json'))));
  assert.equal(f.controlSha256, sha(fs.readFileSync(path.join(work, 'control-results.json'))));
  const file = path.join(work, 'holdout-results.json');
  if (fs.existsSync(file)) throw Error('These recipes have already been examined');
  if (!f.pilot.length && !f.control.length) {
    write(file, { pilot: [], control: [], reason: 'No eligible recipe, holdout remained closed' }, 'wx');
    return;
  }
  const { panel, audit, hourlyDirectory } = openPanel(work, 'holdout');
  const btc = panel.get(spec.btcReference);
  const ref = reference(panel, Date.parse(proto.epochs.h_start), Date.parse(proto.epochs.h_end));
  const looks = f.priorLabLooks + f.pilot.length + f.control.length;
  const score = (exam, frozen) => {
    if (exam.status !== 'ok') return { ...frozen, status: exam.status };
    const portfolio = PF.compare(exam._daily, ref);
    const verdict = V.verdict(exam, frozen, proto, looks);
    delete exam._daily;
    const forwardEligible = ['strong', 'very_strong'].includes(verdict.level) && portfolio.qualified
      && frequency(exam.h) && exam.h.pf >= spec.target.holdoutPf;
    return { ...frozen, exam, portfolio, verdict, forwardEligible };
  };
  const pilot = f.pilot.map(frozen => {
    const a = panel.get(frozen.recipe.coin);
    const minutes = spec.timeframes[frozen.recipe.tf];
    if (!a.dataOk || !btc.dataOk) return { ...frozen, status: 'Holdout data QA failed' };
    const d = series(a.raw, minutes), b = series(btc.raw, minutes), w = D.windows(d, proto.epochs).H;
    return score(w ? holdout(d, b, frozen, w) : { status: 'short' }, frozen);
  });
  const control = f.control.map(frozen => {
    const a = D.loadAsset(hourlyDirectory, frozen.g.pair);
    if (!a?.quality.ok) return { ...frozen, status: 'Holdout data QA failed' };
    return score(V.holdoutMany(a, [frozen.g], proto)[0], frozen);
  });
  const forward = [...pilot, ...control].filter(row => row.forwardEligible)
    .map(row => ({ recipe: row.recipe ?? row.g, status: 'awaiting future bars', freeze: f.frozenAt }));
  write(file, { audit, pilot, control, forward, looks }, 'wx');
}

if (require.main === module) {
  const [mode, work, originals] = process.argv.slice(2);
  if (!work || !['discover', 'seal', 'examine'].includes(mode)) throw Error('usage: pilot.js discover|seal|examine WORK');
  ({ discover, seal, examine })[mode](path.resolve(work), originals);
}

module.exports = { openPanel, spec, proto, read, write, frequency };

'use strict';

const fs = require('node:fs');
const path = require('node:path');
const {inv, prep, simulate, retirement, entryKey, releasePair} = require('../shadow-book/shadow');
const protocol = require('./protocol.json');

const H = 3600000;
const end = Date.parse(protocol.replay_end);
const [, , , referenceFile, outputFile] = process.argv;
if (!referenceFile || !outputFile) throw Error('Usage: node stop-replay.js WORK REFERENCE_JSON OUTPUT_JSON');
const reference = JSON.parse(fs.readFileSync(referenceFile));
if (inv.end !== end || Date.parse(reference.end) !== end) throw Error('Wrong inventory or reference endpoint');
const published = new Map(reference.strategies.map(row => [entryKey(row), row]));
const arms = Object.entries(protocol.exit_arms);
const records = [];
const excluded = [];

function maxDrawdown(sim) {
  let peak = sim.eq[0];
  let dd = 0;
  for (let i = 1; i < sim.eq.length; i++) {
    dd = Math.max(dd, 1 - sim.worst[i] / peak);
    peak = Math.max(peak, sim.eq[i]);
  }
  return dd;
}

function replay(item, start, stopPolicy) {
  const sim = simulate([item], {start, end, capital:protocol.wallet_usdt, stopPolicy});
  const closed = sim.trades.filter(t => t.reason !== 'end');
  const open = sim.trades.find(t => t.reason === 'end');
  return {closed, open:Number(Boolean(open)), openKey:open ? open.entry + '/' + open.dir : null, value:sim.eq.at(-1), dd:maxDrawdown(sim), liqs:sim.liqs};
}

function checkReplay(control, row, key) {
  if (control.closed.length !== row.fwd.n || control.open !== row.fwd.open ||
      Math.abs(100 * (control.value / protocol.wallet_usdt - 1) - row.fwd.ret) > .00501)
    throw Error('Baseline summary differs from reference: ' + key);
  const sample = row.trade_history;
  if (sample.length !== control.closed.length || sample.some((before, i) => {
    const actual = control.closed[i];
    return ['entry', 'exit', 'dir', 'reason'].some(field => actual[field] !== before[field]) ||
      ['entryPrice', 'exitPrice', 'pnl', 'qty', 'gross', 'entryFee', 'exitFee', 'funding', 'dist'].some(field =>
        !Number.isFinite(before[field]) || !Number.isFinite(actual[field]) ||
        Math.abs(actual[field] - before[field]) > 1e-9 * Math.max(1, Math.abs(before[field])));
  })) throw Error('Baseline trade differs from reference: ' + key);
}

for (const [pair, recipes] of Object.entries(inv.pairs)) {
  for (const recipe of recipes) {
    if (recipe.strategy === 'benchmark') continue;
    const key = entryKey(recipe, pair);
    const ledger = published.get(key);
    if (!ledger) throw Error('Missing recipe in pinned reference: ' + key);
    if (ledger.error || retirement(pair)) {
      excluded.push({id:recipe.id, pair, group:recipe.group, error:ledger.error || 'delisted archive'});
      continue;
    }
    const item = prep(pair, recipe);
    const start = Math.ceil(Date.parse(recipe.frozen) / H) * H;
    if (!Number.isFinite(start) || start < item.first || start >= end)
      throw Error('Incomplete current cohort: ' + key);
    const scenarios = Object.fromEntries(arms.map(([name, policy]) => [name, replay(item, start, policy)]));
    checkReplay(scenarios.baseline, ledger, key);
    if (!recipe.exits.tr && JSON.stringify(scenarios.baseline) !== JSON.stringify(scenarios.earned_trail))
      throw Error('Delayed trail changed a recipe without a trail: ' + key);
    records.push({pair, trail:recipe.exits.tr > 0, scenarios});
  }
  releasePair(pair);
}
if (records.length + excluded.length !== published.size) throw Error('Pinned cohort size differs');

function pnl(trades, value = trade => trade.pnl) {
  let grossProfit = 0;
  let grossLoss = 0;
  let wins = 0;
  for (const trade of trades) {
    const amount = value(trade);
    grossProfit += Math.max(0, amount);
    grossLoss += Math.max(0, -amount);
    wins += Number(amount > 0);
  }
  return {n:trades.length, wins, grossProfit, grossLoss, net:grossProfit - grossLoss,
    pf:grossLoss > 0 ? grossProfit / grossLoss : null};
}

const sum = (rows, value) => rows.reduce((total, row) => total + value(row), 0);
const quantile = (sorted, p) => {
  const at = (sorted.length - 1) * p;
  const lo = Math.floor(at);
  return sorted.length ? sorted[lo] + (at - lo) * (sorted[Math.ceil(at)] - sorted[lo]) : null;
};

function summary(cohort, arm) {
  const sims = cohort.map(r => r.scenarios[arm]);
  const closed = sims.flatMap(s => s.closed);
  const stops = closed.filter(t => t.reason === 'stop');
  const orderedDrawdowns = sims.map(s => s.dd).sort((a,b) => a - b);
  const returns = closed.map(t => t.ret).sort((a,b) => a - b);
  const types = [...new Set(closed.map(t => t.reason))].sort();
  return {recipes:cohort.length, all:pnl(closed), stops:pnl(stops),
    long:pnl(closed.filter(t => t.dir === 1)), short:pnl(closed.filter(t => t.dir === -1)),
    exits:Object.fromEntries(types.map(reason => [reason, pnl(closed.filter(t => t.reason === reason))])),
    stopTriggers:Object.fromEntries([...new Set(stops.map(t => t.exit_details.trigger || 'stop_level'))]
      .map(trigger => [trigger, pnl(stops.filter(t => (t.exit_details.trigger || 'stop_level') === trigger))])),
    open:sum(sims, s => s.open), liqs:sum(sims, s => s.liqs),
    markedNet:sum(sims, s => s.value - protocol.wallet_usdt),
    meanDd:sum(sims, s => s.dd) / sims.length, p95Dd:quantile(orderedDrawdowns, .95),
    ddOver10:orderedDrawdowns.filter(dd => dd >= .10).length, tradeP05Pct:quantile(returns,.05)};
}

const baselineStops = records.flatMap(r => r.scenarios.baseline.closed.filter(t => t.reason === 'stop'));
const atReference = t => t.dir * (t.exit_details.reference - t.entryPrice) * t.qty;
const adverseBps = t => t.dir * (t.exit_details.reference - t.exitPrice) / t.exit_details.reference * 10000;
const stopAttribution = {
  stopBeforeEntry:baselineStops.filter(t => atReference(t) < 0).length,
  gross_price:pnl(baselineStops, t => t.gross),
  at_reference:pnl(baselineStops, atReference),
  adverse_fill:sum(baselineStops, t => atReference(t) - t.gross),
  average_adverse_bps:sum(baselineStops, adverseBps) / baselineStops.length,
  funding:sum(baselineStops, t => t.funding),
  fees:sum(baselineStops, t => t.entryFee + t.exitFee),
  by_side:Object.fromEntries([['long',1],['short',-1]]
    .map(([name, dir]) => [name, pnl(baselineStops.filter(t => t.dir === dir))])),
  by_market:Object.fromEntries([...new Set(baselineStops.map(t => t.coin))].sort()
    .map(pair => [pair, pnl(baselineStops.filter(t => t.coin === pair))])),
};

function matched(arm) {
  const outcomes = {missing_entry:0, open:0, stop:0, tp:0, 'signal/time':0, liq:0};
  let entries = 0;
  let improved = 0;
  let baselineNet = 0;
  let newNet = 0;
  for (const recipe of records) {
    const scenario = recipe.scenarios[arm];
    const next = new Map(scenario.closed.map(t => [t.entry + '/' + t.dir, t]));
    for (const t of recipe.scenarios.baseline.closed) {
      if (t.reason !== 'stop') continue;
      const match = next.get(t.entry + '/' + t.dir);
      if (match) {
        outcomes[match.reason]++;
        entries++;
        baselineNet += t.pnl;
        newNet += match.pnl;
        improved += Number(match.pnl > t.pnl + 1e-8);
      } else if (scenario.openKey === t.entry + '/' + t.dir) outcomes.open++;
      else outcomes.missing_entry++;
    }
  }
  return {outcomes, closedMatches:entries, improved, baselineNet, newNet};
}

const all = Object.fromEntries(arms.map(([name]) => [name, summary(records, name)]));
const trailed = records.filter(r => r.trail);
const trailSubset = Object.fromEntries(arms.map(([name]) => [name, summary(trailed, name)]));
const result = {run:protocol.native_workflow_run, end:protocol.replay_end, parity:{recipes:records.length, trades:all.baseline.all.n},
  excluded, all, trailSubset, stopAttribution,
  matchedOriginalStops:Object.fromEntries(arms.slice(1).map(([name]) => [name, matched(name)]))};
fs.mkdirSync(path.dirname(outputFile), {recursive:true});
fs.writeFileSync(outputFile, JSON.stringify(result, null, 2) + '\n');
console.log(`${records.length} recipes and ${all.baseline.all.n} trades reconciled, ${excluded.length} excluded`);
console.table(Object.fromEntries(Object.entries(all).map(([arm, row]) => [arm, {
  closed:row.all.n, stops:row.stops.n, stopPF:row.stops.pf, totalPF:row.all.pf, netUSDT:row.all.net,
}])));

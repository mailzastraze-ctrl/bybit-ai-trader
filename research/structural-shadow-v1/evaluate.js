'use strict';

const fs = require('node:fs');
const path = require('node:path');
const {inv, prep, simulate, benchmark} = require('../shadow-book/shadow');
const {pbo} = require('../../screener/auto/stats');
const {entries, btcCloseAt} = require('./rules');
const H = 3600000;
const D = 24 * H;
const [, , work, windowsPath, metricsPath, ruleModule, protocolFile] = process.argv;
if (!windowsPath || !metricsPath) throw Error('Usage: node evaluate.js WORK WINDOWS_JSON OUTPUT_JSON [RULES_JS [PROTOCOL_JSON]]');
const experiment = ruleModule ? require(path.resolve(ruleModule)) : null;
const protocol = protocolFile ? require(path.resolve(protocolFile)) : experiment?.protocol ?? require('./protocol.json');
const folds = JSON.parse(fs.readFileSync(windowsPath));
const first = folds[0].test_start;
const end = folds.at(-1).test_end;
const last = folds.at(-1);
const capital = protocol.wallet_usdt;

if (inv.end !== Date.parse(protocol.replay_end) || end !== Date.parse(protocol.exam_end) || !benchmark)
  throw Error('Examination input differs from the registered snapshot');
if (folds.length !== protocol.folds || end - first !== protocol.test_days * D) throw Error('Wrong exam windows');

function sampleEquity(sim) {
  return Array.from({length:(sim.end - sim.start) / D + 1}, (_, day) => sim.eq[day * D / sim.step]);
}

function dailyReturns(equity) {
  return equity.slice(1).map((current, i) => current / equity[i] - 1);
}

function run(item, start, stop, cost = 1) {
  if (item.first > start || item.meta.end < stop) throw Error('Insufficient historical coverage: ' + item.c.id);
  const sim = simulate([item], {start, end:stop, capital, cm:cost, shares:protocol.shares ?? 1});
  const trades = sim.trades.filter(t => t.reason !== 'end');
  let peak = sim.eq[0];
  let drawdown = 0;
  for (let i = 1; i < sim.eq.length; i++) {
    drawdown = Math.max(drawdown, 1 - sim.worst[i] / peak);
    peak = Math.max(peak, sim.eq[i]);
  }
  const seconds = t => new Date(t).toISOString();
  return {start, end:stop, final_value:sim.eq.at(-1), drawdown, entries:sim.audit.entries, audit:sim.audit,
    unclosed:sim.trades.length - trades.length, liquidations:sim.liqs, returns:dailyReturns(sampleEquity(sim)),
    trades:trades.map(t => ({
      pair:t.coin, open_date:seconds(t.entry), close_date:seconds(Math.min(t.exit, stop - 1)),
      profit_abs:t.pnl, profit_ratio:t.ret / 100, exit_reason:t.reason, is_short:t.dir === -1,
      risk:t.qty * t.entryPrice * t.dist, nominal:t.qty * t.entryPrice,
    }))};
}

function candidate(recipe, lookback) {
  if (experiment) return experiment.prepare({prep, recipe, lookback, benchmark, work});
  return prep(recipe.pair, {...recipe, strategy:'structural_shadow_v1', timeframe:protocol.timeframe,
    exits:protocol.exits, params:{lookback}}, (data, interval) => entries(data, interval, benchmark, recipe.id, lookback));
}

const tests = [];
for (const recipe of protocol.recipes) {
  const variants = (recipe.variants ?? protocol.diagnostic_lookbacks).map(lookback => {
    const item = candidate(recipe, lookback);
    return {lookback, item, train:run(item, folds[0].train_start, folds[0].train_end),
      test:run(item, first, end), final_fold:run(item, last.test_start, last.test_end)};
  });
  const base = variants.find(row => row.lookback === (recipe.anchor ?? protocol.entry_lookback));
  const slices = folds.map((fold, i) => ({
    train:i === 0 ? base.train : run(base.item, fold.train_start, fold.train_end),
    test:fold === last ? base.final_fold : run(base.item, fold.test_start, fold.test_end),
  }));
  tests.push({recipe, base:base.test,
    stress:run(base.item, first, end, protocol.cost_multiplier),
    folds:slices,
    pbo:pbo(variants.map(row => row.test.returns), protocol.pbo_blocks, protocol.pbo_max_combinations),
    variants:variants.map(({lookback, train, final_fold}) => ({lookback, train, final_fold})),
  });
}

const reference = [];
const rosterErrors = [];
for (const [pair, recipes] of Object.entries(inv.pairs)) {
  for (const recipe of recipes.filter(r => r.group === 'C')) {
    try {
      reference.push(prep(pair, recipe));
    } catch (error) {
      rosterErrors.push({id:recipe.id, error:error.message});
    }
  }
}
let roster = {days:0, errors:rosterErrors, legs:[]};
if (reference.length === 11 && rosterErrors.length === 0) {
  const start = Math.ceil(Math.max(first, ...reference.map(item => item.first)) / D) * D;
  const days = (end - start) / D;
  if (days >= protocol.shadow_admission.min_roster_days) {
    const legs = reference.map(item => ({
      id:item.c.id, pair:item.pair, step_minutes:item.step / 60000,
      equity:sampleEquity(simulate([item], {start, end, capital:capital / reference.length})),
    }));
    const combined = legs[0].equity.map((_, i) => legs.reduce((total, leg) => total + leg.equity[i], 0));
    roster = {start, days, errors:rosterErrors, returns:dailyReturns(combined),
      legs:legs.map(({equity, ...leg}) => ({...leg, returns:dailyReturns(equity)}))};
  }
}

const btc = Array.from({length:protocol.test_days}, (_, day) => {
  const start = first + day * D;
  return Math.log(btcCloseAt(benchmark, start + D) / btcCloseAt(benchmark, start));
});
if (!btc.every(Number.isFinite)) throw Error('Missing BTC observations within the examination window');
fs.writeFileSync(metricsPath, JSON.stringify({first, end, tests, roster, btc}));

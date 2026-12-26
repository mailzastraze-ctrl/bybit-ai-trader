'use strict';

const fs = require('node:fs');
const {inv, prep, simulate, benchmark} = require('../shadow-book/shadow');
const {pbo} = require('../../screener/auto/stats');
const spec = require('./protocol.json');

const H = 3600000;
const D = 24 * H;
const end = Date.parse(spec.end);
const cutoff = Date.parse(spec.model_train_end);
const firstExamDay = Date.parse(spec.start);
const [, , , snapshotPath, output] = process.argv;

function empty(n) {
  return Object.fromEntries(['longEntry', 'shortEntry', 'longExit', 'shortExit']
    .map(key => [key, new Uint8Array(n)]));
}

function delayedSignals(data, events, delay) {
  const signal = empty(data.t.length);
  let cursor = 0;
  let side = 0;
  for (let i = 0; i < data.t.length; i++) {
    const decision = data.t[i] + H;
    let next = side;
    while (cursor < events.length && events[cursor][0] + delay * H <= decision) {
      if (events[cursor][3]) next = events[cursor][2];
      cursor++;
    }
    if (next !== side) {
      signal.longExit[i] = Number(side === 1);
      signal.shortExit[i] = Number(side === -1);
      signal.longEntry[i] = Number(next === 1);
      signal.shortEntry[i] = Number(next === -1);
    }
    side = next;
  }
  return signal;
}

function dayReturn(data, stamp) {
  const i = (stamp - data.t[0]) / H - 1;
  if (!Number.isInteger(i) || i < 24 || i >= data.c.length) return NaN;
  return Math.log(data.c[i] / data.c[i-24]);
}

function state(asset, btc, stamp) {
  const a = dayReturn(asset, stamp);
  const b = dayReturn(btc, stamp);
  return Number.isFinite(a) && Number.isFinite(b) ? Number(a > 0) + 2 * Number(b > 0) : null;
}

function trainStyle(events, markets, btc) {
  const cells = Array.from({length:4}, () => [0,0]);
  for (const [t, coin, dir, changed] of events) {
    if (t >= cutoff) break;
    if (!changed || dir === 0) continue;
    const key = state(markets[coin], btc, Math.floor(t / H) * H);
    if (key !== null) cells[key][dir > 0 ? 0 : 1]++;
  }
  return cells;
}

function styleSignals(data, btc, cells, confidence) {
  const signal = empty(data.t.length);
  for (let i = 0; i < data.t.length; i++) {
    const decision = data.t[i] + H;
    if (decision < cutoff || decision % D !== 0) continue;
    const key = state(data, btc, decision);
    if (key === null) continue;
    const [long, short] = cells[key];
    const total = long + short;
    if (total < spec.model_cell_min_actions) continue;
    signal.longEntry[i] = Number(long / total >= confidence);
    signal.shortEntry[i] = Number(short / total >= confidence);
  }
  return signal;
}

function loadMarket(coin) {
  const pair = coin + '/USDT:USDT';
  return prep(pair, {id:coin, strategy:'wallet_replay', timeframe:'1h',
    exits:{sl:2,tp:0,tr:0,hold:0}}, data => empty(data.t.length));
}

function run(list, start, stop, cm = 1, capital = spec.capital_usdt, shares = spec.execution_nominal_divisor) {
  const sim = simulate(list, {start, end:stop, cm, shares, capital, exitMode:'signal/time'});
  let peak = sim.eq[0];
  let drawdown = 0;
  for (let i = 1; i < sim.eq.length; i++) {
    drawdown = Math.max(drawdown, 1 - sim.worst[i] / peak);
    peak = Math.max(peak, sim.eq[i]);
  }
  const equity = Array.from({length:Math.floor((stop - start) / D) + 1}, (_, i) => sim.eq[i * 24]);
  if ((stop - start) % D) equity.push(sim.eq.at(-1));
  const returns = equity.slice(1).map((value, i) => value / equity[i] - 1);
  const trades = sim.trades.filter(t => t.reason !== 'end').map(t => ({
    pair:t.coin, open_date:new Date(t.entry).toISOString(), close_date:new Date(Math.min(t.exit, stop - 1)).toISOString(),
    profit_abs:t.pnl, profit_ratio:t.ret / 100, exit_reason:t.reason, is_short:t.dir < 0,
  }));
  return {start, end:stop, final_value:sim.eq.at(-1), drawdown, equity, returns, trades,
    unclosed:sim.trades.length - trades.length, liquidations:sim.liqs, audit:sim.audit};
}

function study(variants, anchor, start, availableStart, fixedCopy) {
  const base = variants[anchor].list;
  const days = Math.floor((end - start) / D / 4) * 4;
  if (days < 4) return null;
  start = end - days * D;
  const horizon = days * D / 4;
  const trainSpan = spec.train_days * D;
  const folds = Array.from({length:4}, (_, i) => {
    const at = start + i * horizon;
    return {test:run(base, at, at + horizon),
      train:fixedCopy && at - trainSpan >= availableStart ? run(base, at - trainSpan, at) : null};
  });
  const sample = variants.map(({value, list}, i) => ({
    value, oos:run(list, start, end), final:i === anchor ? folds.at(-1).test : run(list, end - horizon, end),
  }));
  return {days, start, end, folds, variants:sample, anchor, base:sample[anchor].oos,
    stress:run(base, start, end, 2), pbo:pbo(sample.map(row => row.oos.returns))};
}

function roster() {
  const legs = [];
  for (const [pair, rows] of Object.entries(inv.pairs))
    for (const recipe of rows.filter(row => row.group === 'C')) legs.push(prep(pair, recipe));
  if (legs.length !== 11) return null;
  const start = Math.ceil(Math.max(firstExamDay, ...legs.map(item => item.first)) / D) * D;
  const equities = legs.map(item => {
    const sim = simulate([item], {start, end, capital:spec.capital_usdt / legs.length});
    return Array.from({length:(end - start) / D + 1}, (_, i) => sim.eq[i * D / sim.step]);
  });
  const equity = equities[0].map((_, i) => equities.reduce((total, e) => total + e[i], 0));
  return {start, returns:equity.slice(1).map((value, i) => value / equity[i] - 1)};
}

function main() {
  if (!snapshotPath || !output) throw Error('Usage: node replay.js WORK SIGNALS_JSON SIMULATIONS_JSON');
  const input = JSON.parse(fs.readFileSync(snapshotPath));
  if (!benchmark || input.end !== end || input.start !== firstExamDay) throw Error('Invalid experiment endpoint');
  const items = Object.fromEntries(spec.markets.map(coin => [coin, loadMarket(coin)]));
  const markets = Object.fromEntries(Object.entries(items).map(([coin, item]) => [coin, item.d]));
  const reports = {};
  const pricedFrom = Math.max(...Object.values(items).map(item => item.first));
  for (const wallet of Object.values(input.cohorts)) {
    const {id, transitions, first_fill:firstFill, gaps} = wallet;
    if (!firstFill || !transitions.length || Object.keys(gaps).length) {
      reports[id] = {status:'no verified position history'};
      continue;
    }
    const available = Math.ceil(Math.max(pricedFrom, firstFill) / D) * D;
    const copyStart = Math.max(available, end - spec.full_exam_days * D, firstExamDay);
    const copy = spec.latencies_hours.map(value => ({value, list:spec.markets.map(coin => ({
      ...items[coin], sg:delayedSignals(markets[coin], transitions.filter(t => t[1] === coin), value),
    }))}));
    const earlier = wallet.calibration?.transitions ?? [];
    const cells = trainStyle([...earlier, ...transitions], markets, benchmark);
    const trainActions = cells.flat().reduce((sum, n) => sum + n, 0);
    const styleStart = Math.max(copyStart, cutoff);
    let style = null;
    if (trainActions >= spec.min_training_actions) {
      const variants = spec.model_confidences.map(value => ({value, list:spec.markets.map(coin => ({
        ...items[coin], c:{...items[coin].c, exits:{...items[coin].c.exits, hold:24}},
        sg:styleSignals(markets[coin], benchmark, cells, value),
      }))}));
      style = study(variants, spec.model_confidences.indexOf(.7), styleStart, available, false);
    }
    const coveredStart = Math.max(Math.ceil(Math.max(pricedFrom, firstFill) / H) * H, firstExamDay);
    const covered = coveredStart < end ? {
      base:run(copy[0].list, coveredStart, end), stress:run(copy[0].list, coveredStart, end, 2),
    } : null;
    reports[id] = {status:'verified', available, cells, trainActions, covered,
      copy:study(copy, 0, copyStart, available, true), style};
  }
  const btcStart = Math.max(pricedFrom, end - spec.full_exam_days * D);
  const btc = {};
  for (let d = Math.ceil(btcStart / D) * D; d < end; d += D) btc[d] = dayReturn(benchmark, d + D);
  fs.writeFileSync(output, JSON.stringify({reports, roster:roster(), btc}));
}

if (require.main === module) main();
module.exports = {delayedSignals, trainStyle, styleSignals};

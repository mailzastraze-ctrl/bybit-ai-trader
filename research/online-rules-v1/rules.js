'use strict';

const fs = require('node:fs');
const path = require('node:path');
const protocol = require('./protocol.json');

const H = 3600000;
const DAY = 24 * H;

const mean = values => values.reduce((sum, value) => sum + value, 0) / values.length;

function median(values) {
  const ordered = values.slice().sort((a, b) => a - b);
  return (ordered[Math.floor((ordered.length - 1) / 2)] + ordered[Math.floor(ordered.length / 2)]) / 2;
}

function atClose(candles, closedAt) {
  const index = (closedAt - candles.t[0]) / H - 1;
  return Number.isInteger(index) ? candles.c[index] : undefined;
}

function btcReturn(btc, closedAt, lookback) {
  return Math.log(atClose(btc, closedAt) / atClose(btc, closedAt - lookback * H));
}

const fallingBtc = (btc, t) => btcReturn(btc, t, 24) < 0 && btcReturn(btc, t, 168) < 0;

function features(data, btc, i) {
  const close = data.c[i];
  const t = data.t[i] + H;
  const assetDay = Math.log(close / data.c[i - 24]);
  const btcDay = btcReturn(btc, t, 24);
  let volSquared = 0;
  let priorVolume = 0;
  for (let j = i - 23; j <= i; j++) {
    volSquared += Math.log(data.c[j] / data.c[j - 1]) ** 2;
    priorVolume += data.v[j - 1];
  }
  const values = [
    Math.log(close / data.c[i - 3]), assetDay - btcDay, btcDay,
    Math.log(data.v[i] / (priorVolume / 24)), Math.sqrt(volSquared / 24),
  ];
  return values.every(Number.isFinite) ? values : null;
}

// All registered ridge penalties make the centered normal matrix positive definite.
function solve(matrix, target) {
  for (let pivot = 0; pivot < target.length; pivot++) {
    for (let row = pivot + 1; row < target.length; row++) {
      const ratio = matrix[row][pivot] / matrix[pivot][pivot];
      for (let col = pivot + 1; col < target.length; col++) matrix[row][col] -= ratio * matrix[pivot][col];
      target[row] -= ratio * target[pivot];
    }
  }
  const beta = target.slice();
  for (let row = target.length - 1; row >= 0; row--) {
    for (let col = row + 1; col < target.length; col++) beta[row] -= matrix[row][col] * beta[col];
    beta[row] /= matrix[row][row];
  }
  return beta;
}

function fit(x, y, penalty) {
  const columns = x[0].length;
  const counts = Array.from({length:columns}, (_, j) => x.map(row => row[j]));
  const centers = counts.map(mean);
  const scales = counts.map((column, i) => Math.sqrt(mean(column.map(v => (v - centers[i]) ** 2))) || 1);
  const intercept = mean(y);
  const matrix = Array.from({length:columns}, (_, i) =>
    Array.from({length:columns}, (_, j) => i === j ? penalty * x.length : 0));
  const target = Array(columns).fill(0);
  for (let k = 0; k < x.length; k++) {
    const z = x[k].map((v, j) => (v - centers[j]) / scales[j]);
    for (let i = 0; i < columns; i++) {
      target[i] += z[i] * (y[k] - intercept);
      for (let j = 0; j < columns; j++) matrix[i][j] += z[i] * z[j];
    }
  }
  return {centers, scales, intercept, beta:solve(matrix, target)};
}

function ridge(data, btc, lookback) {
  const settings = protocol.ridge;
  const horizon = protocol.exits.hold;
  const trainHours = settings.train_days * 24;
  const decisionStep = settings.decision_hours * H;
  const longEntry = new Uint8Array(data.t.length);
  const observations = data.t.map((t, i) => i >= 24 && (t + H) % decisionStep === 0 ? features(data, btc, i) : null);
  let model = null;
  for (let i = trainHours + 24; i < data.t.length; i++) {
    const t = data.t[i] + H;
    if (t % DAY === 0) {
      const x = [];
      const y = [];
      // Training labels must already have settled before this model update.
      for (let j = i - trainHours; j + horizon < i; j++) {
        if ((data.t[j] + H) % decisionStep !== 0) continue;
        if (observations[j] === null) { x.length = 0; break; }
        x.push(observations[j]);
        y.push(Math.log(data.o[j + 1 + horizon] / data.o[j + 1]));
      }
      model = x.length ? fit(x, y, lookback) : null;
    }
    if (!model || !observations[i]) continue;
    const forecast = observations[i].reduce((total, value, j) =>
      total + (value - model.centers[j]) / model.scales[j] * model.beta[j], model.intercept);
    longEntry[i] = Number(forecast > settings.gross_threshold);
  }
  return {longEntry};
}

function fundingRelease(data, btc, funding, lookback) {
  const {prior_settlements:prior, confirmation_hours:hours} = protocol.funding_release;
  const longEntry = new Uint8Array(data.t.length);
  const shortEntry = new Uint8Array(data.t.length);
  for (let k = prior; k < funding.t.length; k++) {
    const rate = funding.r[k];
    if (!rate || Math.abs(rate) < median(funding.r.slice(k - prior, k).map(Math.abs))) continue;
    const event = (funding.t[k] - data.t[0]) / H;
    const last = Math.floor(event);
    const first = Math.ceil(event);
    if (last < lookback || first >= data.t.length) continue;
    let value = 0;
    let volume = 0;
    for (let j = last - lookback; j < last; j++) {
      value += data.c[j] * data.v[j];
      volume += data.v[j];
    }
    if (!volume) continue;
    const reference = value / volume;
    for (let i = first; i < Math.min(first + hours, data.t.length); i++) {
      const t = data.t[i] + H;
      if (k + 1 < funding.t.length && t >= funding.t[k + 1]) break;
      if (rate < 0 && data.c[i - 1] < reference && data.c[i] >= reference) {
        longEntry[i] = 1;
        break;
      }
      if (rate > 0 && data.c[i - 1] > reference && data.c[i] <= reference) {
        shortEntry[i] = Number(fallingBtc(btc, t));
        break;
      }
    }
  }
  return {longEntry, shortEntry};
}

function turnoverAbsorption(data, btc, threshold) {
  const {block_hours:hours, prior_blocks:prior, volume_multiplier:multiple} = protocol.turnover_absorption;
  const longEntry = new Uint8Array(data.t.length);
  const shortEntry = new Uint8Array(data.t.length);
  const start = data.t.findIndex(t => t % (hours * H) === 0);
  const blocks = [];
  if (start < 0) return {longEntry, shortEntry};
  for (let first = start; first + hours <= data.t.length; first += hours) {
    const last = first + hours - 1;
    const t = data.t[last] + H;
    let volume = 0;
    let signed = 0;
    for (let i = first; i <= last; i++) {
      const range = data.h[i] - data.l[i];
      volume += data.v[i];
      if (range > 0) signed += data.v[i] * (2 * data.c[i] - data.h[i] - data.l[i]) / range;
    }
    const typical = blocks.length >= prior ? median(blocks.slice(-prior)) : Infinity;
    blocks.push(volume);
    if (!(volume > 0) || volume < multiple * typical) continue;
    const pressure = signed / volume;
    const move = data.c[last] - data.c[first - 1];
    longEntry[last] = Number(pressure <= -threshold && move > 0);
    shortEntry[last] = Number(pressure >= threshold && move < 0 && fallingBtc(btc, t));
  }
  return {longEntry, shortEntry};
}

function signals(data, context, id, value) {
  const spec = protocol.recipes.find(rule => rule.id === id);
  if (!spec?.variants.includes(value)) throw Error('Unregistered signal specification: ' + id);
  if (id === 'sol-rolling-ridge') return ridge(data, context.benchmark, value);
  if (id === 'eth-funding-release') return fundingRelease(data, context.benchmark, context.funding, value);
  return turnoverAbsorption(data, context.benchmark, value);
}

function prepare({prep, recipe, lookback, benchmark, work}) {
  const nativeName = recipe.pair.replace(/[/:]/g, '_') + '__funding.json';
  const funding = recipe.id === 'eth-funding-release'
    ? JSON.parse(fs.readFileSync(path.join(work, 'native', nativeName))) : null;
  const context = {benchmark, funding};
  return prep(recipe.pair, {...recipe, strategy:'online_rules_v1', params:{lookback},
    timeframe:protocol.timeframe, exits:protocol.exits},
  (data, interval) => {
    if (interval !== H) throw Error('Online rules require hourly bars');
    return signals(data, context, recipe.id, lookback);
  });
}

module.exports = {protocol, prepare, signals};

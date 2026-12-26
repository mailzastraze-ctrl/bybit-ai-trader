'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {test} = require('node:test');

const {entries, btcCloseAt} = require('./rules');
const {exit_arms:arms, entry_lookback:lookback} = require('./protocol.json');

const H = 3600000;
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'bybit-structural-test-'));
let simulate;
try {
  fs.writeFileSync(path.join(work, 'inventory.json'), JSON.stringify({pairs:{}}));
  process.argv[2] = work;
  ({simulate} = require('../shadow-book/shadow'));
} finally {
  fs.rmSync(work, {recursive:true, force:true});
}

function candles(rows, stride = H) {
  return {t:rows.map((_, i) => i * stride), o:rows.map(r => r[0]), h:rows.map(r => r[1]),
    l:rows.map(r => r[2]), c:rows.map(r => r[3])};
}

function trade(rows, policy, trail = 0, dir = 1) {
  const h = candles(rows);
  const item = {
    pair:'TEST/USDT:USDT', c:{exits:{sl:2,tp:2.5,tr:trail,hold:0}}, iv:H, step:H, first:0,
    d:{t:Array.from({length:501 + rows.length}, (_, i) => (i - 501) * H)},
    atr:Array(501 + rows.length).fill(5), h, f:rows.map(() => 0), levMax:1,
    meta:{tiers:[[1e9,.5,1]]},
    sg:{longEntry:{500:dir === 1}, shortEntry:{500:dir === -1}, longExit:{}, shortExit:{}},
  };
  return simulate([item], {start:0, end:rows.length * H, stopPolicy:policy}).trades[0];
}

test('close confirmation ignores a wick and executes on the next opening', () => {
  const rows = [[100,104,87,94],[94,96,83,85],[85,90,84,88]];
  const original = trade(rows, arms.baseline);
  const confirmed = trade(rows, arms.close_confirmed);
  assert.equal(original.exit, H);
  assert.equal(confirmed.exit, 2 * H);
  assert.equal(confirmed.exit_details.trigger, 'confirmed_close');
  assert.ok(Math.abs(confirmed.exitPrice - 85 * (1 - .0002)) < 1e-9);
});

test('insurance remains intrabar on both sides', () => {
  for (const dir of [1,-1]) {
    const rows = dir > 0 ? [[100,112,76,104]] : [[100,124,88,96]];
    const exit = trade(rows, arms.close_confirmed, 0, dir);
    assert.equal(exit.reason, 'stop');
    assert.equal(exit.exit_details.trigger, 'emergency');
    assert.ok(Math.abs(dir * (exit.entryPrice - exit.exit_details.reference) - 20) < 1e-9);
  }
});

test('trail arms at the confirmed price and ignores pre-arm highs', () => {
  const rows = [[100,111,94,106],[106,124,94,111],[111,115,107,111],[111,112,109,110]];
  assert.equal(trade(rows, arms.baseline, 1).exit, H);
  const delayed = trade(rows, arms.earned_trail, 1);
  assert.equal(delayed.reason, 'stop');
  assert.equal(delayed.exit, 4 * H);
  assert.equal(delayed.exit_details.reference, 110);
  assert.deepEqual(trade(rows, arms.earned_trail), trade(rows, arms.baseline));
});

test('profit lock becomes active only on the following candle', () => {
  const rows = [[100,116,95,111],[111,116,100,106]];
  const locked = trade(rows, arms.profit_guard);
  assert.equal(trade(rows, arms.baseline).reason, 'end');
  assert.equal(locked.reason, 'stop');
  assert.equal(locked.exit, 2 * H);
  assert.ok(Math.abs(locked.exit_details.reference - locked.entryPrice - 2.5) < 1e-9);
});

test('ETH retest is one shot and cannot enter on the breakout candle', () => {
  const rows = Array.from({length:lookback}, () => [99,100,98,99]);
  rows.push([100,103,99,102],[102,104,99,103],[103,104,99,102]);
  const signal = entries(candles(rows, 4 * H), 4 * H, null, 'eth-breakout-retest', lookback).longEntry;
  assert.deepEqual([...signal.slice(lookback)], [0,1,0]);
});

test('SOL cannot see a BTC candle whose opening equals the decision time', () => {
  const rows = Array.from({length:lookback}, () => [100,102,98,101]);
  rows.push([99,102,95,100]);
  const closeAt = rows.length * 4 * H;
  const btc = candles(Array.from({length:rows.length * 4 + 2}, () => [100,100,100,100]));
  btc.c[closeAt / H - 1] = 99;
  btc.c[closeAt / H] = 101;
  assert.equal(btcCloseAt(btc, closeAt), 99);
  const alt = candles(rows, 4 * H);
  const signal = () => entries(alt, 4 * H, btc, 'sol-sweep-reclaim', lookback).longEntry.at(-1);
  assert.equal(signal(), 0);
  btc.c[closeAt / H - 1] = 101;
  assert.equal(signal(), 1);
});

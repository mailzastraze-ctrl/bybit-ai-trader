'use strict';

const assert = require('node:assert/strict');
const {test} = require('node:test');
const {signals} = require('./rules');
const H = 3600000;

function flat(hours) {
  return {t:Array.from({length:hours}, (_, i) => i * H), o:Array(hours).fill(100),
    h:Array(hours).fill(102), l:Array(hours).fill(98), c:Array(hours).fill(100), v:Array(hours).fill(10)};
}

test('funding release waits for a published settlement and completed cross', () => {
  const price = flat(200);
  const funding = {t:Array.from({length:24}, (_, i) => i * 6 * H), r:Array(24).fill(.0001)};
  funding.t.push(160 * H);
  funding.r.push(-.0002);
  price.c[160] = 98;
  price.c[161] = 101;
  const result = signals(price, {benchmark:flat(200), funding}, 'eth-funding-release', 6);
  assert.deepEqual(Array.from(result.longEntry).flatMap((value, i) => value ? [i] : []), [161]);
});

test('turnover absorption waits for the whole six-hour block', () => {
  const price = flat(134);
  for (let i = 120; i < 126; i++) {
    price.c[i] = 101;
    price.h[i] = 108;
    price.l[i] = 100;
    price.v[i] = 20;
  }
  const result = signals(price, {benchmark:flat(134)}, 'xrp-turnover-absorption', .25);
  assert.deepEqual(Array.from(result.longEntry).flatMap((v, i) => v ? [i] : []), [125]);
});

test('ridge uses no training targets or BTC prices arriving after a decision', () => {
  const data = flat(24 * 100);
  const benchmark = flat(data.t.length);
  data.o = data.o.map((price, i) => price * Math.exp(i * .001) * (1 + .001 * Math.sin(i)));
  data.c = data.o.map((price, i) => price * (1 + .001 * Math.cos(i)));
  const before = signals(data, {benchmark}, 'sol-rolling-ridge', .1).longEntry;
  const cutoff = 24 * 94;
  assert.ok(before.slice(0, cutoff).some(Boolean));
  for (let i = cutoff; i < data.t.length; i++) {
    data.o[i] *= .02;
    data.c[i] *= 2;
    benchmark.c[i] *= .05;
  }
  assert.deepEqual(signals(data, {benchmark}, 'sol-rolling-ridge', .1).longEntry.slice(0, cutoff),
    before.slice(0, cutoff));
});

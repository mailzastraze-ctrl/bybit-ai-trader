'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const { pctRank } = require('./rank');
function reference(x, w) {
  const out = new Float64Array(x.length).fill(NaN);
  for (let i = w - 1; i < x.length; i++) {
    if (!Number.isFinite(x[i])) continue;
    let below = 0, cnt = 0;
    for (let k = i - w + 1; k <= i; k++) if (Number.isFinite(x[k])) {
      cnt++; if (x[k] < x[i]) below++;
    }
    if (cnt >= w * 0.8) out[i] = 100 * below / cnt;
  }
  return out;
}
test('exact rank parity: ties, missing values, signed zero, infinities, and prefixes', () => {
  const inputs = [[], [NaN, 1, 1, -0, 0, Infinity, 2, -Infinity, 2, 3],
    Array.from({length: 2000}, (_, i) => i % 7 === 0 ? NaN : i % 23),
    Array.from({length: 2000}, (_, i) => Math.sin(i * 123.456) * Math.cos(i * 0.123))];
  for (const a of inputs) for (const w of [1, 2, 3, 5, 10, 250, 1000]) {
    const expected = reference(a, w), actual = pctRank(a, w);
    assert.deepEqual(actual, expected);
    for (const k of [1, 10, 111, 999]) assert.deepEqual(pctRank(a.slice(0, k), w), actual.slice(0, k));
  }
});

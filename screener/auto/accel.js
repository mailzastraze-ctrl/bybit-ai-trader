'use strict';
// Share the expensive log-return calculation across thresholds and both modes.
function accelBase(c, k) {
  const L = new Float64Array(c.length).fill(NaN), S = new Float64Array(c.length).fill(NaN);
  for (let i = 2 * k; i < c.length; i++) {
    const now = Math.log(c[i] / c[i - k]), prev = Math.log(c[i - k] / c[i - 2 * k]);
    const delta = (now - prev) * 10000;
    if (now > 0 && prev > 0) L[i] = delta;
    if (now < 0 && prev < 0) S[i] = -delta;
  }
  return { L, S };
}
function accelMasks(base, mode, bps) {
  const L = new Uint8Array(base.L.length), S = new Uint8Array(base.S.length), sign = mode === 1 ? 1 : -1;
  for (let i = 0; i < L.length; i++) {
    L[i] = sign * base.L[i] >= bps; S[i] = sign * base.S[i] >= bps;
  }
  return { L, S };
}
module.exports = { accelBase, accelMasks };

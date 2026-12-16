'use strict';
// Reuse the exact engine mean and deviation across every Bollinger multiplier.
// The original lower-band finiteness guard and strict comparisons are preserved.
function bandMasks(c, b, mult) {
  const { mid, sd } = b, n = c.length, L = new Uint8Array(n), S = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    const delta = mult * sd[i], lower = mid[i] - delta;
    if (Number.isFinite(lower)) { L[i] = c[i] < lower; S[i] = c[i] > mid[i] + delta; }
  }
  return { L, S };
}
module.exports = { bandMasks };

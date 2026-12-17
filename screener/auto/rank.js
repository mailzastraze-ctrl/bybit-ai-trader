'use strict';
// Exact rolling strict percentile rank; only finite observations in the current window.
function lowerBound(a, x) {
  let lo = 0, hi = a.length;
  while (lo < hi) { const m = (lo + hi) >>> 1; if (a[m] < x) lo = m + 1; else hi = m; }
  return lo;
}
function pctRank(x, w) {
  const n = x.length, out = new Float64Array(n).fill(NaN), a = [];
  for (let i = 0; i < n; i++) {
    if (i >= w && Number.isFinite(x[i - w])) a.splice(lowerBound(a, x[i - w]), 1);
    const v = x[i];
    if (!Number.isFinite(v)) continue;
    const below = lowerBound(a, v);
    a.splice(below, 0, v);
    if (i >= w - 1 && a.length >= w * 0.8) out[i] = 100 * below / a.length;
  }
  return out;
}
module.exports = { pctRank };

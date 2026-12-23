/* Autolab – the luck checks (docs/AUTOLAB.md §Проверки).
 *
 *   dsr        Deflated Sharpe ratio (Bailey & López de Prado 2014): the probability that a Sharpe ratio picked as the best
 *              of N trials is above what the best of N skill-less trials would show, for the observed skew and tails.
 *   pbo        Probability of backtest overfitting by combinatorially symmetric cross-validation (Bailey et al. 2017):
 *              how often the configuration that is best on half of the blocks is below the median on the other half.
 *   bootCI     Circular block bootstrap of daily returns: a confidence interval for the mean that keeps the
 *              autocorrelation of streaks.
 *   ruin       Monte Carlo of the trade sequence: the chance that the account falls by a given share within a year.
 *   bh / holm  Multiple-testing corrections.
 */
'use strict';
const L = require('./lib.js');

const EULER = 0.5772156649015329;

/* Expected maximum of N standard normal trials (the selection bias of picking the best of N) */
function expectedMaxZ(N) {
  if (N <= 1) return 0;
  return (1 - EULER) * L.ninv(1 - 1 / N) + EULER * L.ninv(1 - 1 / (N * Math.E));
}

/* sr: the selected configuration's per-period Sharpe (not annualised), returns: its per-period returns,
   N: trials it was chosen among, srVar: variance of the trials' per-period Sharpe ratios. */
function dsr(returns, N, srVar) {
  const m = L.moments(returns);
  if (m.n < 10 || !(m.sd > 0)) return { dsr: 0, sr: 0, sr0: null, n: m.n };
  const sr = m.mean / m.sd;
  const sr0 = Math.sqrt(Math.max(srVar, 1e-12)) * expectedMaxZ(Math.max(1, N));
  const den = Math.sqrt(Math.max(1e-12, 1 - m.skew * sr + (m.kurt - 1) / 4 * sr * sr));
  const z = (sr - sr0) * Math.sqrt(m.n - 1) / den;
  return { dsr: L.ncdf(z), sr, sr0, n: m.n, skew: m.skew, kurt: m.kurt };
}

/* CSCV: M = array of K configurations, each an array of T per-period returns (same periods). S even number of blocks. */
function pbo(M, S = 10, maxCombos = 252) {
  const K = M.length;
  const unavailable = { pbo: null, combos: 0, k: K };
  if (K < 4 || !Number.isInteger(S) || S < 2 || S % 2 || maxCombos < 1) return unavailable;
  const T = M[0].length, bl = Math.floor(T / S);
  if (bl < 5 || M.some(r => r.length !== T || !r.every(Number.isFinite))) return unavailable;
  // per block mean and sd sums for a quick Sharpe of any block union
  const sums = M.map((r) => {
    const out = [];
    for (let b = 0; b < S; b++) {
      let s = 0, s2 = 0;
      for (let i = b * bl; i < (b + 1) * bl; i++) { s += r[i]; s2 += r[i] * r[i]; }
      out.push([s, s2]);
    }
    return out;
  });
  const sharpe = (k, blocks) => {
    let s = 0, s2 = 0;
    for (const b of blocks) { s += sums[k][b][0]; s2 += sums[k][b][1]; }
    const n = blocks.length * bl, m = s / n, v = Math.max(0, s2 / n - m * m);
    return v > 0 ? m / Math.sqrt(v) : (m > 0 ? 1e6 : m < 0 ? -1e6 : 0);
  };
  const combos = [];
  const rec = (start, chosen) => {
    if (chosen.length === S / 2) { combos.push(chosen.slice()); return; }
    for (let b = start; b < S; b++) { chosen.push(b); rec(b + 1, chosen); chosen.pop(); }
  };
  rec(0, []);
  const use = combos.slice(0, maxCombos);
  let below = 0;
  const lambdas = [];
  for (const is of use) {
    const oos = [];
    for (let b = 0; b < S; b++) if (!is.includes(b)) oos.push(b);
    let best = 0, bestV = -Infinity;
    for (let k = 0; k < K; k++) { const v = sharpe(k, is); if (v > bestV) { bestV = v; best = k; } }
    const oosV = M.map((_, k) => sharpe(k, oos));
    const mine = oosV[best];
    let rank = 0;
    for (const v of oosV) rank += v < mine ? 1 : v === mine ? 0.5 : 0;
    rank -= 0.5; // mid-rank of ties, excluding the selected row itself
    const w = (rank + 1) / (K + 1);
    const lam = Math.log(w / (1 - w));
    lambdas.push(lam);
    if (lam <= 0) below++;
  }
  return { pbo: below / use.length, combos: use.length, k: K, median_logit: lambdas.sort((a, b) => a - b)[Math.floor(lambdas.length / 2)] };
}

// A CSCV diagnostic on the longest contiguous interval shared by every participant.
function alignedPbo(records) {
  if (records.length < 4) return { pbo: null, k: records.length, days: 0 };
  const rows = records.map(r => new Map(r._tvDays.map((day, i) => [day, r._tv[i]])));
  const common = [...rows[0].keys()].filter(day => rows.every(row => row.has(day))).sort((a, b) => a - b);
  let start = 0, first = 0, length = 0;
  for (let i = 0; i < common.length; i++) {
    if (i && common[i] !== common[i - 1] + 1) start = i;
    if (i - start + 1 > length) { first = start; length = i - start + 1; }
  }
  const days = common.slice(first, first + length);
  return { ...pbo(rows.map(row => days.map(day => row.get(day)))), days: days.length };
}

// Union bound over a stream of preassigned looks: sum 1/[j(j+1)] = 1.
function lookAlpha(j) {
  return Number.isSafeInteger(j) && j > 0 ? 0.05 / j / (j + 1) : 0;
}

/* circular block bootstrap CI of the mean of x */
function bootCI(x, { B = 2000, block = 5, alpha = 0.05, seed = 7 } = {}) {
  const n = x.length;
  if (n < 10) return { lo: null, hi: null, mean: L.mean(x) };
  const rnd = L.mulberry32(seed), out = new Float64Array(B), nb = Math.ceil(n / block);
  for (let b = 0; b < B; b++) {
    let s = 0, c = 0;
    for (let j = 0; j < nb && c < n; j++) {
      const st = Math.floor(rnd() * n);
      for (let q = 0; q < block && c < n; q++, c++) s += x[(st + q) % n];
    }
    out[b] = s / n;
  }
  out.sort();
  return { lo: out[Math.floor(alpha / 2 * B)], hi: out[Math.floor((1 - alpha / 2) * B) - 1], mean: L.mean(x) };
}

/* Monte Carlo: trades (in % of equity at 1x) resampled with replacement, `perYear` trades a year, leverage `lev`.
   Returns the chance of a peak-to-trough fall ≥ `ddLimit` (or of losing everything) within one year. */
function ruin(pcts, { perYear, lev = 1, ddLimit = 0.5, paths = 2000, seed = 11, block = 1 } = {}) {
  const n = pcts.length;
  if (n < 10) return { p: null, paths: 0 };
  const steps = Math.max(1, Math.round(perYear || n));
  const rnd = L.mulberry32(seed);
  let hit = 0;
  const dds = new Float64Array(paths);
  for (let p = 0; p < paths; p++) {
    let eq = 1, peak = 1, worst = 0, i = 0;
    for (let s = 0; s < steps; s++) {
      i = s % block === 0 ? Math.floor(rnd() * n) : (i + 1) % n;
      const r = pcts[i] / 100 * lev;
      eq *= Math.max(0, 1 + r);
      if (eq > peak) peak = eq;
      const dd = 1 - eq / peak;
      if (dd > worst) worst = dd;
      if (eq <= 0) { worst = 1; break; }
    }
    dds[p] = worst;
    if (worst >= ddLimit) hit++;
  }
  dds.sort();
  const rate = hit / paths, z = 1.645, a = z * z / paths;
  const upper = (rate + a / 2 + z * Math.sqrt((rate * (1 - rate) + a / 4) / paths)) / (1 + a);
  return { p: rate, p_upper95: upper, paths, block, dd_median: dds[Math.floor(paths / 2)], dd_p95: dds[Math.floor(paths * 0.95)] };
}

/* Benjamini–Hochberg: the largest p that is still a discovery at level q among ps (null if none) */
function bhThreshold(ps, q) {
  const s = ps.filter(Number.isFinite).slice().sort((a, b) => a - b), m = s.length;
  let thr = null;
  for (let i = 0; i < m; i++) if (s[i] <= (i + 1) / m * q) thr = s[i];
  return thr;
}

/* Fisher's combination of independent one-sided p values */
function fisher(ps) {
  const k = ps.length;
  if (!k) return 1;
  let x = 0;
  for (const p of ps) x += -2 * Math.log(Math.max(p, 1e-300));
  // chi-square with 2k dof survival: closed form for even dof
  let term = Math.exp(-x / 2), sum = term;
  for (let i = 1; i < k; i++) { term *= (x / 2) / i; sum += term; }
  return Math.min(1, sum);
}

// Held outside the learner. Only paired, mature exams chosen together before opening H may support the claim.
// Look at completed pairs at powers of two; spend alpha over those predeclared examinations.
function blindAudit(history, cycles) {
  const pairs = new Map();
  for (const row of history) if (row.audit) {
    const pair = pairs.get(row.audit) || {};
    pair[row.group] = row; pairs.set(row.audit, pair);
  }
  // Reusing the same asset's sealed price path in multiple discovery cycles does not add independent evidence.
  const assets = new Set(), complete = [];
  for (const p of pairs.values()) {
    const pair = p.guided?.pair;
    if (!pair || p.control?.pair !== pair || !p.guided.h || !p.control.h || assets.has(pair)) continue;
    assets.add(pair);
    complete.push(p);
  }
  const good = r => r.verdict.level !== 'fail' && r.h?.pf >= 1.3 && r.h.tpm >= 15 && r.h.tpm <= 40 &&
    r.stress?.net > 0 && r.portfolio?.qualified;
  const n = complete.length < 8 ? 0 : 2 ** Math.floor(Math.log2(complete.length));
  let wins = 0, losses = 0;
  for (const p of complete.slice(0, n)) {
    if (good(p.guided) && !good(p.control)) wins++;
    if (good(p.control) && !good(p.guided)) losses++;
  }
  const discord = wins + losses;
  // One-sided exact paired sign test, using log probabilities to avoid underflow in long-running labs.
  let logTerm = -discord * Math.log(2), pv = 0;
  for (let k = 0; k <= discord; k++) {
    if (k >= wins) pv += Math.exp(logTerm);
    if (k < discord) logTerm += Math.log(discord - k) - Math.log(k + 1);
  }
  const look = n ? Math.log2(n) - 2 : 0;
  const alpha = look ? 0.05 / (look * (look + 1)) : 0;
  const origins = new Set(complete.slice(0, n).map(p => p.guided.origin));
  const counts = {};
  for (const arm of ['guided', 'control']) {
    const sum = { n: 0, r1: 0, r2: 0 };
    for (const c of cycles) if (origins.has(c.cycle) && c.groups?.[arm]) for (const k of Object.keys(sum)) sum[k] += c.groups[arm][k];
    counts[arm] = sum;
  }
  const g = counts.guided, c = counts.control;
  const rungs = [...origins].every(o => cycles.some(c => c.cycle === o)) && g.n > 0 && c.n > 0 && g.r1/g.n > c.r1/c.n && g.r2/g.n > c.r2/c.n;
  return { pairs: complete.length, examined: n, wins, losses, p: n ? Math.min(1, pv) : null, alpha, counts,
    proven: !!(n && rungs && wins > losses && pv <= alpha) };
}

module.exports = { expectedMaxZ, dsr, pbo, alignedPbo, lookAlpha, bootCI, ruin, blindAudit, bhThreshold, fisher };

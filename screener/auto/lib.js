/* Autolab – shared helpers: seeded randomness, canonical keys, small statistics (docs/AUTOLAB.md). */
'use strict';
const crypto = require('crypto');

const DAY = 864e5;
const HOUR = 36e5;

function mulberry32(a) {
  a = a >>> 0;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function seedOf(...parts) { return parseInt(sha(parts.join('|')).slice(0, 8), 16); }
function sha(s) { return crypto.createHash('sha1').update(String(s)).digest('hex'); }

/* canonical JSON: sorted keys, numbers rounded to 6 significant digits – one genome, one key */
function canon(x) {
  if (Array.isArray(x)) return '[' + x.map(canon).join(',') + ']';
  if (x && typeof x === 'object') return '{' + Object.keys(x).sort().filter((k) => x[k] !== undefined).map((k) => JSON.stringify(k) + ':' + canon(x[k])).join(',') + '}';
  if (typeof x === 'number') return Number.isFinite(x) ? String(+x.toPrecision(6)) : 'null';
  return JSON.stringify(x);
}
const keyOf = (x) => sha(canon(x)).slice(0, 14);

const pick = (rnd, arr) => arr[Math.floor(rnd() * arr.length) % arr.length];
function weightedPick(rnd, items, w) {
  let s = 0;
  for (const x of w) s += Math.max(0, x);
  if (!(s > 0)) return pick(rnd, items);
  let u = rnd() * s;
  for (let i = 0; i < items.length; i++) { u -= Math.max(0, w[i]); if (u <= 0) return items[i]; }
  return items[items.length - 1];
}
function shuffle(rnd, a) { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }

/* Gamma / Beta sampling (Marsaglia–Tsang) for Thompson sampling */
function gauss(rnd) { let u = 0, v = 0; while (u === 0) u = rnd(); while (v === 0) v = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }
function gammaS(rnd, k) {
  if (k < 1) return gammaS(rnd, k + 1) * Math.pow(rnd() || 1e-12, 1 / k);
  const d = k - 1 / 3, c = 1 / Math.sqrt(9 * d);
  for (;;) {
    let x, v;
    do { x = gauss(rnd); v = 1 + c * x; } while (v <= 0);
    v = v * v * v;
    const u = rnd();
    if (u < 1 - 0.0331 * x ** 4 || Math.log(u) < 0.5 * x * x + d * (1 - v + Math.log(v))) return d * v;
  }
}
function betaS(rnd, a, b) { const x = gammaS(rnd, a), y = gammaS(rnd, b); return x / (x + y); }

/* statistics */
const mean = (x) => (x.length ? x.reduce((s, v) => s + v, 0) / x.length : 0);
function sd(x) { if (x.length < 2) return 0; const m = mean(x); return Math.sqrt(x.reduce((s, v) => s + (v - m) ** 2, 0) / (x.length - 1)); }
function moments(x) {
  const n = x.length, m = mean(x);
  let m2 = 0, m3 = 0, m4 = 0;
  for (const v of x) { const d = v - m; m2 += d * d; m3 += d * d * d; m4 += d * d * d * d; }
  m2 /= n; m3 /= n; m4 /= n;
  return { n, mean: m, sd: Math.sqrt(m2), skew: m2 > 0 ? m3 / m2 ** 1.5 : 0, kurt: m2 > 0 ? m4 / (m2 * m2) : 3 };
}
function erf(x) {   // Abramowitz–Stegun 7.1.26
  const s = Math.sign(x); x = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * x);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
  return s * y;
}
const ncdf = (z) => 0.5 * (1 + erf(z / Math.SQRT2));
function ninv(p) {   // Acklam's inverse normal
  if (p <= 0) return -Infinity; if (p >= 1) return Infinity;
  const a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00];
  const b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01];
  const c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00];
  const d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00];
  const pl = 0.02425;
  if (p < pl) { const q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
  if (p > 1 - pl) { const q = Math.sqrt(-2 * Math.log(1 - p)); return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
  const q = p - 0.5, r = q * q;
  return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}
/* one-sided p that the mean of x is > 0 (t approximated by the normal; used with ≥ 15 observations) */
function pMeanPositive(x) {
  if (x.length < 3) return 1;
  const s = sd(x);
  if (!(s > 0)) return mean(x) > 0 ? 0 : 1;
  return 1 - ncdf(mean(x) / s * Math.sqrt(x.length));
}

/* daily returns from an engine equity curve (eq[k] belongs to candle from+k) */
function dailyReturns(eq, t, from) {
  const out = [], days = [];
  let lastDay = null, lastEq = null, prevClose = null;
  for (let k = 0; k < eq.length; k++) {
    const day = Math.floor(t[from + k] / DAY);
    if (lastDay === null) { lastDay = day; prevClose = eq[0]; }
    if (day !== lastDay) { out.push(prevClose > 0 ? lastEq / prevClose - 1 : 0); days.push(lastDay); prevClose = lastEq; lastDay = day; }
    lastEq = eq[k];
  }
  if (lastEq !== null && prevClose !== null) { out.push(prevClose > 0 ? lastEq / prevClose - 1 : 0); days.push(lastDay); }
  return { r: out, days };
}

const r2 = (v) => (Number.isFinite(v) ? +v.toFixed(2) : null);
const r3 = (v) => (Number.isFinite(v) ? +v.toFixed(3) : null);
const r4 = (v) => (Number.isFinite(v) ? +v.toFixed(4) : null);
const iso = (ms) => new Date(ms).toISOString().slice(0, 10);

module.exports = { DAY, HOUR, mulberry32, seedOf, sha, canon, keyOf, pick, weightedPick, shuffle, gauss, betaS, mean, sd, moments,
  ncdf, ninv, pMeanPositive, dailyReturns, r2, r3, r4, iso };

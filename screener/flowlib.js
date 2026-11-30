/* «Поток и стакан» (docs/FLOW.md) – shared pieces: one asset's archive cache → 15-minute series, bars of a longer
 * timeframe, the order-flow / order-book / OI / funding features, daily liquidity buckets and costs. Research only.
 *
 * Every feature at bar i uses only what is known at the bar's close (the bar itself and earlier bars, the last OI snapshot
 * and the last settled funding at or before the close); a signal at bar i is executed at the next bar's open.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const FD = require('./flowdata.js');

const DAY = 864e5, M15 = 9e5;
const FEE_BP = 5.5, SLIP_BP = [2, 5, 10, 25], BUCKET_USD = [50e6, 10e6, 2e6];
const BOOK_KEYS = ['spr', 'b10', 'a10', 'b50', 'a50', 'b200', 'a200'];

function listMonths(dir) { try { return fs.readdirSync(dir).filter((f) => f.endsWith('.json.gz')).sort(); } catch { return []; } }

/* the asset's cached 15-minute bars from its first archived trade day to its last; empty bars carry the previous close
   (volumes 0); book fields NaN where the book archive has no sample */
function loadAsset(cache, sym) {
  const days = new Map();
  for (const f of listMonths(path.join(cache, 'trades', sym))) {
    const doc = FD.readMonth(path.join(cache, 'trades', sym, f));
    for (const [d, x] of Object.entries(doc.days || {})) if (x && x.b) days.set(d, x.b);
  }
  if (!days.size) return null;
  const book = new Map();
  for (const f of listMonths(path.join(cache, 'book', sym))) {
    const doc = FD.readMonth(path.join(cache, 'book', sym, f));
    for (const [d, x] of Object.entries(doc.days || {})) if (x && x.b) book.set(d, x.b);
  }
  const sorted = [...days.keys()].sort(), d0 = FD.dayMs(sorted[0]), d1 = FD.dayMs(sorted[sorted.length - 1]);
  const nd = Math.round((d1 - d0) / DAY) + 1, n = nd * 96, F = FD.TR_FIELDS.length, K = FD.BK_FIELDS.length;
  const t = new Float64Array(n), o = new Float64Array(n), h = new Float64Array(n), l = new Float64Array(n), c = new Float64Array(n);
  const f32 = () => new Float32Array(n);
  const v = { vb: f32(), qv: f32(), bq: f32(), nt: f32(), bn: f32(), lb: f32(), ls: f32() };
  const bk = {}; for (const k of BOOK_KEYS) bk[k] = new Float32Array(n).fill(NaN);
  let last = NaN, haveTrades = 0, haveBook = 0;
  const trDays = new Uint8Array(nd), bkDays = new Uint8Array(nd);
  for (let di = 0; di < nd; di++) {
    const date = FD.iso(d0 + di * DAY), b = days.get(date), ob = book.get(date);
    if (b) { trDays[di] = 1; haveTrades++; }
    if (ob) { bkDays[di] = 1; haveBook++; }
    for (let k = 0; k < 96; k++) {
      const i = di * 96 + k;
      t[i] = d0 + di * DAY + k * M15;
      const row = b ? b.slice(k * F, k * F + F) : null;
      if (row && row[0] != null) {
        o[i] = row[0]; h[i] = row[1]; l[i] = row[2]; c[i] = row[3]; last = row[3];
        v.vb[i] = row[4]; v.qv[i] = row[5]; v.bq[i] = row[6]; v.nt[i] = row[7]; v.bn[i] = row[8]; v.lb[i] = row[9]; v.ls[i] = row[10];
      } else { o[i] = h[i] = l[i] = c[i] = last; }
      if (ob && ob[k * K + 7] > 0) for (let j = 0; j < BOOK_KEYS.length; j++) bk[BOOK_KEYS[j]][i] = ob[k * K + j];
    }
  }
  // leading bars before the first trade: drop them
  let s = 0; while (s < n && !Number.isFinite(c[s])) s++;
  const cut = (a) => a.subarray(s);
  const out = { sym, t: cut(t), o: cut(o), h: cut(h), l: cut(l), c: cut(c), day0: Math.floor(d0 / DAY), trDays, bkDays, haveTrades, haveBook };
  for (const k of Object.keys(v)) out[k] = cut(v[k]);
  for (const k of BOOK_KEYS) out[k] = cut(bk[k]);
  return out;
}

/* complete UTC-aligned groups of k 15-minute bars (k = 8 → 2h, 16 → 4h, 4 → 1h); sums for volumes, the mean of the
   sampled sub-bars for the book (NaN when none) */
function aggregate(a, k) {
  if (k === 1) return a;
  const step = k * M15, n = a.t.length, idx = [];
  let i = 0;
  while (i < n) {
    const b = Math.floor(a.t[i] / step) * step;
    let j = i; while (j < n && a.t[j] < b + step) j++;
    if (j - i === k && a.t[i] === b) idx.push(i);
    i = j;
  }
  const m = idx.length, F64 = () => new Float64Array(m), F32 = () => new Float32Array(m);
  const out = { sym: a.sym, t: F64(), o: F64(), h: F64(), l: F64(), c: F64() };
  for (const key of ['vb', 'qv', 'bq', 'nt', 'bn', 'lb', 'ls']) out[key] = F32();
  for (const key of BOOK_KEYS) out[key] = F32();
  for (let q = 0; q < m; q++) {
    const s = idx[q], e = s + k;
    out.t[q] = a.t[s]; out.o[q] = a.o[s]; out.c[q] = a.c[e - 1];
    let hi = -Infinity, lo = Infinity;
    for (let j = s; j < e; j++) { if (a.h[j] > hi) hi = a.h[j]; if (a.l[j] < lo) lo = a.l[j]; }
    out.h[q] = hi; out.l[q] = lo;
    for (const key of ['vb', 'qv', 'bq', 'nt', 'bn', 'lb', 'ls']) { let x = 0; for (let j = s; j < e; j++) x += a[key][j]; out[key][q] = x; }
    for (const key of BOOK_KEYS) { let x = 0, c = 0; for (let j = s; j < e; j++) { const y = a[key][j]; if (Number.isFinite(y)) { x += y; c++; } } out[key][q] = c ? x / c : NaN; }
  }
  return out;
}

// ------------------------------------------------------------------------------------------ features
function atr(d, len = 14) {
  const n = d.c.length, out = new Float64Array(n).fill(NaN);
  let s = 0;
  for (let i = 1; i < n; i++) {
    const tr = Math.max(d.h[i] - d.l[i], Math.abs(d.h[i] - d.c[i - 1]), Math.abs(d.l[i] - d.c[i - 1]));
    if (i <= len) { s += tr; if (i === len) out[i] = s / len; } else out[i] = (out[i - 1] * (len - 1) + tr) / len;
  }
  return out;
}

/* volume relative to the same time of day over the previous `days` days (≥ half of them with data) */
function relVolume(d, barsPerDay, days = 20) {
  const n = d.t.length, out = new Float64Array(n).fill(NaN);
  for (let i = barsPerDay * Math.ceil(days / 2); i < n; i++) {
    let s = 0, c = 0;
    for (let k = 1; k <= days; k++) { const j = i - k * barsPerDay; if (j < 0) break; s += d.qv[j]; c++; }
    if (c >= days / 2 && s > 0) out[i] = d.qv[i] / (s / c);
  }
  return out;
}

/* Σ (taker buy − taker sell) / Σ quote volume over the last k bars (−1…1) */
function flowShare(d, k) {
  const n = d.t.length, out = new Float64Array(n).fill(NaN);
  let num = 0, den = 0;
  for (let i = 0; i < n; i++) {
    num += 2 * d.bq[i] - d.qv[i]; den += d.qv[i];
    if (i >= k) { num -= 2 * d.bq[i - k] - d.qv[i - k]; den -= d.qv[i - k]; }
    if (i >= k - 1 && den > 0) out[i] = num / den;
  }
  return out;
}

/* Σ (large taker buy − large taker sell) / Σ quote volume over the last k bars */
function bigShare(d, k) {
  const n = d.t.length, out = new Float64Array(n).fill(NaN);
  let num = 0, den = 0;
  for (let i = 0; i < n; i++) {
    num += d.lb[i] - d.ls[i]; den += d.qv[i];
    if (i >= k) { num -= d.lb[i - k] - d.ls[i - k]; den -= d.qv[i - k]; }
    if (i >= k - 1 && den > 0) out[i] = num / den;
  }
  return out;
}

/* (bid − ask) / (bid + ask) quote in the best L levels, the bar's mean */
function bookImbalance(d, L) {
  const b = d['b' + L], a = d['a' + L], n = d.t.length, out = new Float64Array(n).fill(NaN);
  for (let i = 0; i < n; i++) { const x = b[i], y = a[i]; if (Number.isFinite(x) && Number.isFinite(y) && x + y > 0) out[i] = (x - y) / (x + y); }
  return out;
}

/* the last series value at or before each bar's close (t + step): OI snapshots, settled funding */
function asOf(d, step, ts, vals) {
  const n = d.t.length, out = new Float64Array(n).fill(NaN);
  if (!ts || !ts.length) return out;
  let j = -1;
  for (let i = 0; i < n; i++) {
    const close = d.t[i] + step;
    while (j + 1 < ts.length && ts[j + 1] <= close) j++;
    if (j >= 0) out[i] = vals[j];
  }
  return out;
}

/* relative change of the OI over `hours` (NaN when the older value is missing or older than 2 h past its slot) */
function oiChange(d, step, oi, hours) {
  const n = d.t.length, out = new Float64Array(n).fill(NaN);
  if (!oi || !oi.t || !oi.t.length) return out;
  const now = asOf(d, step, oi.t, oi.oi), lagT = hours * 36e5;
  let j = -1;
  for (let i = 0; i < n; i++) {
    const back = d.t[i] + step - lagT;
    while (j + 1 < oi.t.length && oi.t[j + 1] <= back) j++;
    if (j >= 0 && back - oi.t[j] <= 2 * 36e5 && oi.oi[j] > 0 && Number.isFinite(now[i])) out[i] = now[i] / oi.oi[j] - 1;
  }
  return out;
}

// ------------------------------------------------------------------------------------------ liquidity, costs
/* daily quote turnover from the trade archive → bucket of each day from the 30 days before it (A ≥ $50M … D) */
function dailyBuckets(a15) {
  const day0 = Math.floor(a15.t[0] / DAY), nd = Math.floor(a15.t[a15.t.length - 1] / DAY) - day0 + 1;
  const qv = new Float64Array(nd), seen = new Uint8Array(nd);
  for (let i = 0; i < a15.t.length; i++) { const k = Math.floor(a15.t[i] / DAY) - day0; qv[k] += a15.qv[i]; if (a15.qv[i] > 0) seen[k] = 1; }
  const bucket = new Int8Array(nd).fill(3);
  for (let k = 0; k < nd; k++) {
    const vals = [];
    for (let j = Math.max(0, k - 30); j < k; j++) if (seen[j]) vals.push(qv[j]);
    if (vals.length >= 20) {
      vals.sort((x, y) => x - y);
      const m = vals.length, med = m % 2 ? vals[(m - 1) >> 1] : (vals[m / 2 - 1] + vals[m / 2]) / 2;
      bucket[k] = med >= BUCKET_USD[0] ? 0 : med >= BUCKET_USD[1] ? 1 : med >= BUCKET_USD[2] ? 2 : 3;
    }
  }
  return { day0, nd, qv, bucket };
}
function costBp(bucket, stress = 1) { return 2 * (FEE_BP + SLIP_BP[Math.max(0, Math.min(3, bucket))]) * stress; }

function readJson(f) { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return null; } }
function seriesFile(pair, kind) { let b = pair; for (const ch of ['/', ' ', '.', '@', '$', '+', ':']) b = b.split(ch).join('_'); return `${b}__${kind}.json`; }

module.exports = { DAY, M15, FEE_BP, SLIP_BP, BOOK_KEYS, loadAsset, aggregate, atr, relVolume, flowShare, bigShare, bookImbalance, asOf, oiChange,
  dailyBuckets, costBp, readJson, seriesFile };

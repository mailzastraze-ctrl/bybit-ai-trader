/* Autolab – data: one continuous 1h history per asset, its quality check and the calendar of who may see what
 * (docs/AUTOLAB.md §Данные и эпохи).
 *
 * Source: scripts/single1h_data.py (Binance's public archive, the same asset as on Bybit, USDT-M futures with
 * funding where they exist): PAIR__pre.json + PAIR__recent.json joined into one series.
 *
 * Epochs (registered in research/auto/protocol.json before the first run; the code reads them from there):
 *   discovery  [first candle, DISC_END)          the generator and the learner see only this, and only as
 *              T = first 70 % (three blocks T1 T2 T3), EMBARGO days gap, V = the rest
 *   holdout    [H_START, H_END)                  sealed: never reaches the generator or the learner; every look is
 *                                                  counted in the ledger and raises the bar for the next one
 *   forward    [max(H_END, freeze), …)           candles after a candidate was frozen – the only truly unseen data
 * During discovery the series is physically cut at DISC_END, so nothing after it can leak into a signal.
 */
'use strict';
const fs = require('fs');
const crypto = require('crypto');
const path = require('path');
const E = require('../engine.js');
const PH = require('../prehistory.js');
const L = require('./lib.js');

const H1 = 36e5;
const QA_VERSION = 2;          // bump when the quality rules change: the next plan re-checks every rejected asset
const TRIM_GAP_H = 72;         // a hole longer than 3 days: only the continuous history after the last one is used
const TF_MIN = { '1h': 60, '2h': 120, '4h': 240, '6h': 360, '12h': 720 };
const WARM = 300;

function seriesFile(pair, key) { let b = pair; for (const ch of ['/', ' ', '.', '@', '$', '+', ':']) b = b.split(ch).join('_'); return `${b}__${key}.json`; }

/* Quality check of a joined 1h series. Problems that make it unusable → ok=false with the reason. */
function quality(d) {
  const n = d.t.length, q = { bars: n, gaps_h: 0, max_gap_h: 0, jumps: 0, bad_ohlc: 0, zero_vol: 0, ok: true, why: [] };
  if (n < 24 * 400) { q.ok = false; q.why.push('shorter than 400 days'); return q; }
  for (let i = 0; i < n; i++) {
    const o = d.o[i], h = d.h[i], l = d.l[i], c = d.c[i];
    if (!(o > 0 && h > 0 && l > 0 && c > 0)) { q.ok = false; q.why.push('non-positive price'); break; }
    if (h < Math.max(o, c) * (1 - 1e-9) || l > Math.min(o, c) * (1 + 1e-9)) q.bad_ohlc++;
    if (!(+d.v[i] > 0)) q.zero_vol++;
    if (i) {
      const dt = d.t[i] - d.t[i - 1];
      if (dt <= 0 || dt % H1) { q.ok = false; q.why.push('timestamps not increasing by whole hours'); break; }
      const miss = dt / H1 - 1;
      if (miss > 0) { q.gaps_h += miss; if (miss > q.max_gap_h) q.max_gap_h = miss; }
      if (Math.abs(Math.log(c / d.c[i - 1])) > 0.5) q.jumps++;
    }
  }
  const span = (d.t[n - 1] - d.t[0]) / H1 + 1;
  q.gap_share = +(q.gaps_h / span).toFixed(5);
  q.zero_vol_share = +(q.zero_vol / n).toFixed(4);
  if (q.gap_share > 0.03) { q.ok = false; q.why.push(`missing ${(q.gap_share * 100).toFixed(1)} % of hours`); }
  if (q.max_gap_h > 24 * 10) { q.ok = false; q.why.push(`a gap of ${Math.round(q.max_gap_h / 24)} days`); }
  if (q.jumps > 3) { q.ok = false; q.why.push(`${q.jumps} one-hour moves over 65 % (scale or data error)`); }
  if (q.bad_ohlc > n * 0.001) { q.ok = false; q.why.push('high/low inconsistent with open/close'); }
  if (q.zero_vol_share > 0.2) q.why.push('illiquid: over 20 % of hours without volume');
  return q;
}

/* the asset's joined 1h history, or null; deterministic version hash of what was loaded */
function loadAsset(dir, pair, until = Infinity) {
  const parts = [];
  for (const k of ['pre', 'recent']) {
    const f = path.join(dir, seriesFile(pair, k));
    if (fs.existsSync(f)) parts.push(JSON.parse(fs.readFileSync(f, 'utf8')));
  }
  if (!parts.length) return null;
  const rows = new Map();
  const fund = new Map();
  const interest = new Map();
  const oiFile = path.join(dir, seriesFile(pair, 'oi'));
  if (fs.existsSync(oiFile)) addObservations(interest, JSON.parse(fs.readFileSync(oiFile, 'utf8')), 'v', true);
  for (const p of parts) {
    for (let i = 0; i < p.t.length; i++) if (+p.t[i] < until) rows.set(+p.t[i], [+p.o[i], +p.h[i], +p.l[i], +p.c[i], +(p.v ? p.v[i] : 0) || 0]);
    addObservations(fund, p.fund, 'r');
    addObservations(interest, p.oi, 'v', true);
  }
  if (!rows.size) return null;
  const ts = [...rows.keys()].sort((a, b) => a - b);
  const d = { t: [], o: [], h: [], l: [], c: [], v: [] };
  for (const t of ts) { const r = rows.get(t); d.t.push(t); d.o.push(r[0]); d.h.push(r[1]); d.l.push(r[2]); d.c.push(r[3]); d.v.push(r[4]); }
  // a long hole (a delisting, months missing from the archive): keep the continuous part after the last one
  let trimmed = null;
  for (let i = d.t.length - 1; i > 0; i--) {
    const gapH = (d.t[i] - d.t[i - 1]) / H1 - 1;
    if (gapH > TRIM_GAP_H) {
      trimmed = { from: new Date(d.t[i]).toISOString().slice(0, 10), gap_days: Math.round(gapH / 24), dropped_bars: i };
      for (const k of ['t', 'o', 'h', 'l', 'c', 'v']) d[k] = d[k].slice(i);
      break;
    }
  }
  const events = (map, key) => {
    const t = [...map.keys()].filter(t => t < until && t >= d.t[0]).sort((a, b) => a - b);
    return t.length ? { t, [key]: t.map((k) => map.get(k)) } : null;
  };
  const f = events(fund, 'r'), oi = events(interest, 'v');
  // The frozen native experiment supplies the observed settlement mark / trade-open ratio.
  const basis = new Map();
  for (const p of parts) addObservations(basis, p.settlement_basis, 'v', true);
  const settlementBasis = events(basis, 'v');
  const digest = crypto.createHash('sha256').update(pair);
  for (const a of [...Object.values(d), f?.t, f?.r, oi?.t, oi?.v]) {
    digest.update(`|${a?.length || 0}|`);
    if (a) digest.update(Buffer.from(Float64Array.from(a).buffer));
  }
  if (settlementBasis) for (const a of [settlementBasis.t, settlementBasis.v])
    digest.update(Buffer.from(Float64Array.from(a).buffer));
  const version = digest.digest('hex').slice(0, 16);
  const q = quality(d);
  if (trimmed) q.trimmed = trimmed;
  q.qa = QA_VERSION;
  return { pair, d, fund: f, oi, settlementBasis, version, from: d.t[0], to: d.t[d.t.length - 1], cutoff: parts[0].cutoff || null, quality: q };
}

// Times are UTC milliseconds at which observations became available, including genuine zero funding.
function addObservations(map, observations, key, positive = false) {
  if (!observations?.t || !observations[key]) return;
  for (let i = 0; i < observations.t.length; i++) {
    const value = observations[key][i], timestamp = observations.t[i];
    if (value == null || value === '' || timestamp == null) continue;
    const t = Number(timestamp), v = Number(value);
    if (Number.isSafeInteger(t) && t > 0 && Number.isFinite(v) && (!positive || v > 0)) map.set(t, v);
  }
}

function before(obs, field, end) {
  if (!obs || !obs.t.length || obs.t[0] >= end) return null;
  if (obs.t[obs.t.length - 1] < end) return obs;
  let lo = 0, hi = obs.t.length;
  while (lo < hi) { const mid = (lo + hi) >>> 1; if (obs.t[mid] < end) lo = mid + 1; else hi = mid; }
  return { t: obs.t.slice(0, lo), [field]: obs[field].slice(0, lo) };
}

/* one timeframe of the asset, optionally cut before `until` (ms): { d (with _fund, _step), n } */
function series(asset, tf, until) {
  const k = TF_MIN[tf] / 60;
  const base = until ? cut(asset.d, until) : asset.d;
  const d = PH.aggregate(base, k, H1);
  d._step = k * H1;
  const end = d.t.length ? d.t[d.t.length - 1] + d._step : 0;
  d._fundEvents = before(asset.fund, 'r', end);
  d._oiEvents = before(asset.oi, 'v', end);
  if (d._fundEvents) d._fund = E.prepare(d, d._fundEvents.t, d._fundEvents.r, String(TF_MIN[tf])).fundBar;
  if (asset.settlementBasis) {
    const basis = before(asset.settlementBasis, 'v', end);
    if (!d._fundEvents || !basis || basis.t.length !== d._fundEvents.t.length ||
        basis.t.some((t, i) => t !== d._fundEvents.t[i])) throw new Error('Unmatched native settlement mark');
    d._settlementExecution = { base, basis };
  }
  return d;
}
function cut(d, until) {
  let n = d.t.length;
  while (n > 0 && d.t[n - 1] >= until) n--;
  return { t: d.t.slice(0, n), o: d.o.slice(0, n), h: d.h.slice(0, n), l: d.l.slice(0, n), c: d.c.slice(0, n), v: d.v.slice(0, n) };
}

/* index windows of a series for the epochs of the protocol; null when the asset is too short */
function windows(d, proto, freeze) {
  const n = d.t.length, ms = (s) => Date.parse(s + 'T00:00:00Z');
  const idx = (t) => { let lo = 0, hi = n; while (lo < hi) { const m = (lo + hi) >> 1; if (d.t[m] < t) lo = m + 1; else hi = m; } return lo; };
  const discEnd = ms(proto.disc_end), hStart = ms(proto.h_start), hEnd = ms(proto.h_end), emb = proto.embargo_days * L.DAY;
  const start = d.t[Math.min(WARM, n - 1)];
  const end = Math.min(discEnd, d.t[n - 1] + d._step);
  const discDays = (end - start) / L.DAY;
  const w = { disc_days: Math.round(discDays) };
  if (discDays >= proto.min_disc_days) {
    const vStart = start + (discEnd - start) * proto.t_share;
    const tEnd = vStart - emb;
    const t0 = idx(start), t1 = idx(tEnd) - 1, v0 = idx(vStart), v1 = idx(discEnd) - 1;
    const third = Math.floor((t1 - t0 + 1) / 3);
    if (third > 0 && v1 > v0) Object.assign(w, { T: [t0, t1], T1: [t0, t0 + third - 1], T2: [t0 + third, t0 + 2 * third - 1], T3: [t0 + 2 * third, t1], V: [v0, v1], TV: [t0, v1] });
  }
  const h0 = Math.max(idx(hStart), WARM), h1 = idx(hEnd) - 1;
  if (h1 - h0 > 24 && (d.t[h1] - d.t[h0]) / L.DAY >= proto.min_h_days) w.H = [h0, h1];
  if (freeze != null) { const f0 = Math.max(idx(Math.max(hEnd, freeze)), WARM); if (f0 < n - 1) w.F = [f0, n - 1]; }
  return w;
}

// Discovery-only calendar for transfer; native funding is a daily sum of observed settlements, with missing days explicit.
function profile(d, until) {
  const close = new Map(), funding = new Map();
  const lastDay = Math.floor(until / L.DAY) - 1, start = lastDay - 180;
  d.t.forEach((t, i) => {
    const day = Math.floor(t / L.DAY);
    if (day >= start && day <= lastDay && (t + H1) % L.DAY === 0) close.set(day, d.c[i]);
  });
  const f = d._fundEvents;
  if (f) f.t.forEach((t, i) => {
    const day = Math.floor(t / L.DAY);
    if (day > start && day <= lastDay) funding.set(day, (funding.get(day) || 0) + f.r[i]);
  });
  const r = [], fund = [];
  for (let day = start + 1; day <= lastDay; day++) {
    r.push(close.has(day) && close.has(day - 1) ? L.r4(Math.log(close.get(day) / close.get(day - 1))) : null);
    fund.push(funding.has(day) ? +(funding.get(day)).toFixed(8) : null);
  }
  return { d0: start + 1, r, fund };
}

function listPairs(dir) {
  const out = new Set();
  const files = fs.existsSync(dir) ? fs.readdirSync(dir) : [];
  for (const f of files.filter((x) => /^coverage-.*\.json$/.test(x))) {   // single1h_data.py's list of what it wrote
    try { for (const c of JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'))) if (c.ok && c.pair) out.add(c.pair); } catch { /* skipped */ }
  }
  if (out.size) return [...out].filter((p) => fs.existsSync(path.join(dir, seriesFile(p, 'pre'))) || fs.existsSync(path.join(dir, seriesFile(p, 'recent')))).sort();
  for (const f of files) {
    const m = f.match(/^(.*)__(pre|recent)\.json$/);
    if (!m) continue;
    try { out.add(JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')).pair || m[1]); } catch { /* a broken file is skipped */ }
  }
  return [...out].sort();
}

module.exports = { QA_VERSION, TF_MIN, WARM, seriesFile, quality, loadAsset, profile, series, cut, windows, listPairs };

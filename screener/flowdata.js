/* «Поток и стакан» (owner, 30.11.2026: «все вычисления должны были считать и стакан и объём и всё абсолютно»;
 * docs/FLOW.md). Bybit's public archives → 15-minute bars per asset. Research only: nothing here trades.
 *
 *   trades  https://public.bybit.com/trading/SYM/SYM<YYYY-MM-DD>.csv.gz – every trade with its taker side
 *           → per 15m bar: o h l c (trade prices), vb base volume, qv quote volume, bq taker-buy quote,
 *             n trades, bn taker-buy trades, lb / ls large taker buy / sell quote (a trade ≥ the previous day's
 *             99th percentile of trade size in quote; none on an asset's first archived day)
 *   book    https://api2.bybit.com/quote/public/support/download/list-files (orderbook, contract, daily)
 *           → <date>_SYM_ob200.data.zip (ob500 before 21.08.2025): snapshots + deltas every 100 ms; the book is
 *             rebuilt message by message and sampled at every minute's end (the state before the first message
 *             of the next minute) → per 15m bar the mean of its samples: spr spread bp, b10/a10, b50/a50,
 *             b200/a200 bid / ask quote in the best 10 / 50 / 200 levels, ns samples
 *
 * Cache: DIR/trades/SYM/YYYY-MM.json.gz and DIR/book/SYM/YYYY-MM.json.gz, {days: {date: {...}}}; a day is
 * computed once (a missing archive day older than 3 days is recorded as missing).
 *
 *   node screener/flowdata.js trades --symbol SYM --from YYYY-MM-DD --to YYYY-MM-DD --cache DIR [--first YYYY-MM-DD]
 *   node screener/flowdata.js book   --symbol SYM --from YYYY-MM-DD --to YYYY-MM-DD --cache DIR
 *   node screener/flowdata.js parse-trades FILE.csv[.gz]       (test: one day file → bars on stdout)
 *   node screener/flowdata.js parse-book FILE.data             (test: one day of book lines → bars on stdout)
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const zlib = require('zlib');
const https = require('https');
const { spawn } = require('child_process');

const DAY = 864e5, BAR = 9e5, NB = 96;
const TR_FIELDS = ['o', 'h', 'l', 'c', 'vb', 'qv', 'bq', 'n', 'bn', 'lb', 'ls'];
const M1_TR = ['c', 'h', 'l', 'qv', 'bq', 'lb', 'ls'];           // one-minute bars (the edge map)
const M1_BK = ['spr', 'b10', 'a10', 'b50', 'a50'];              // the book at each minute's end (the edge map)
const BK_FIELDS = ['spr', 'b10', 'a10', 'b50', 'a50', 'b200', 'a200', 'ns'];
const LEVELS = [10, 50, 200];

const iso = (ms) => new Date(ms).toISOString().slice(0, 10);
const dayMs = (s) => Date.parse(s + 'T00:00:00Z');

// ------------------------------------------------------------------------------------------ http
function get(url, timeoutMs = 120000) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, { headers: { 'User-Agent': 'aitrader-flow-lab' }, timeout: timeoutMs }, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) { res.resume(); resolve(get(new URL(res.headers.location, url).href, timeoutMs)); return; }
      resolve(res);
    });
    req.on('timeout', () => req.destroy(new Error('timeout ' + url)));
    req.on('error', reject);
  });
}

async function getJson(url) {
  for (let a = 0; a < 5; a++) {
    try {
      const res = await get(url, 30000);
      const chunks = [];
      for await (const ch of res) chunks.push(ch);
      if (res.statusCode !== 200) throw new Error(`HTTP ${res.statusCode} ${url}`);
      return JSON.parse(Buffer.concat(chunks).toString('utf8'));
    } catch (e) {
      if (a === 4) throw e;
      await new Promise((r) => setTimeout(r, 2000 * (a + 1)));
    }
  }
  return null;
}

/* calls onLine(line) for every line of a readable stream (no allocation of the whole file) */
async function eachLine(stream, onLine) {
  let rest = '';
  for await (const chunk of stream) {
    const s = rest + chunk.toString('utf8');
    let a = 0, b;
    while ((b = s.indexOf('\n', a)) >= 0) { if (b > a) onLine(s.slice(a, b)); a = b + 1; }
    rest = s.slice(a);
  }
  if (rest.length) onLine(rest);
}

// ------------------------------------------------------------------------------------------ cache
function monthFile(cache, kind, sym, date) { return path.join(cache, kind, sym, date.slice(0, 7) + '.json.gz'); }
function readMonth(file) {
  try { return JSON.parse(zlib.gunzipSync(fs.readFileSync(file)).toString('utf8')); } catch { return { v: 1, days: {} }; }
}
function writeMonth(file, doc) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = file + '.tmp';
  fs.writeFileSync(tmp, zlib.gzipSync(JSON.stringify(doc), { level: 6 }));
  fs.renameSync(tmp, file);
}
function round(x, k) { if (!Number.isFinite(x)) return null; const m = 10 ** k; return Math.round(x * m) / m; }
function sig(x) { return Number.isFinite(x) ? +x.toPrecision(7) : null; }

// ------------------------------------------------------------------------------------------ trades
/* one day's trades → { bars: flat NB × TR_FIELDS (null = no trade), p99 } */
function tradesDay(day0, thresholdQuote, m1 = false) {
  const F = TR_FIELDS.length, bars = new Float64Array(NB * F).fill(NaN), first = new Float64Array(NB).fill(Infinity), last = new Float64Array(NB).fill(-Infinity);
  const M = M1_TR.length, mb = m1 ? new Float64Array(1440 * M).fill(NaN) : null, mlast = m1 ? new Float64Array(1440).fill(-Infinity) : null;
  let quotes = new Float64Array(1 << 16), nq = 0, cols = null;
  const st = {
    line(line) {
      if (cols === null) {            // header
        const h = line.trim().split(',');
        cols = { ts: h.indexOf('timestamp'), side: h.indexOf('side'), size: h.indexOf('size'), price: h.indexOf('price'), quote: h.indexOf('foreignNotional') };
        if (cols.ts < 0 || cols.side < 0 || cols.size < 0 || cols.price < 0) throw new Error('trade archive header: ' + line.slice(0, 200));
        return;
      }
      const f = line.split(',');
      let ts = +f[cols.ts];
      if (!Number.isFinite(ts)) return;
      ts = ts > 1e12 ? ts : ts * 1000;
      const k = Math.floor((ts - day0) / BAR);
      if (k < 0 || k >= NB) return;
      const px = +f[cols.price], q = +f[cols.size];
      if (!(px > 0) || !(q > 0)) return;
      let qt = cols.quote >= 0 ? +f[cols.quote] : NaN;
      if (!(qt > 0)) qt = px * q;
      const buy = f[cols.side] === 'Buy', o = k * F;
      if (Number.isNaN(bars[o])) { bars[o] = px; bars[o + 1] = px; bars[o + 2] = px; bars[o + 3] = px; for (let j = 4; j < F; j++) bars[o + j] = 0; }
      if (ts < first[k]) { first[k] = ts; bars[o] = px; }
      if (ts >= last[k]) { last[k] = ts; bars[o + 3] = px; }
      if (px > bars[o + 1]) bars[o + 1] = px;
      if (px < bars[o + 2]) bars[o + 2] = px;
      bars[o + 4] += q; bars[o + 5] += qt; bars[o + 7] += 1;
      if (buy) { bars[o + 6] += qt; bars[o + 8] += 1; }
      if (qt >= thresholdQuote) { if (buy) bars[o + 9] += qt; else bars[o + 10] += qt; }
      if (mb) {
        const mi = Math.floor((ts - day0) / 60000), q0 = mi * M;
        if (Number.isNaN(mb[q0])) { mb[q0] = px; mb[q0 + 1] = px; mb[q0 + 2] = px; for (let j = 3; j < M; j++) mb[q0 + j] = 0; }
        if (ts >= mlast[mi]) { mlast[mi] = ts; mb[q0] = px; }
        if (px > mb[q0 + 1]) mb[q0 + 1] = px;
        if (px < mb[q0 + 2]) mb[q0 + 2] = px;
        mb[q0 + 3] += qt; if (buy) mb[q0 + 4] += qt;
        if (qt >= thresholdQuote) { if (buy) mb[q0 + 5] += qt; else mb[q0 + 6] += qt; }
      }
      if (nq === quotes.length) { const g = new Float64Array(quotes.length * 2); g.set(quotes); quotes = g; }
      quotes[nq++] = qt;
    },
    done() {
      let p99 = null;
      if (nq > 0) { const a = quotes.subarray(0, nq).sort(); p99 = a[Math.min(nq - 1, Math.floor(0.99 * nq))]; }
      const out = new Array(NB * F);
      for (let i = 0; i < NB * F; i++) {
        const j = i % F, v = bars[i];
        out[i] = Number.isNaN(v) ? null : (j < 4 ? sig(v) : j === 7 || j === 8 ? v : round(v, 2));
      }
      if (mb) {
        const m = new Array(1440 * M);
        for (let i = 0; i < m.length; i++) { const v = mb[i]; m[i] = Number.isNaN(v) ? null : (i % M < 3 ? sig(v) : round(v, 0)); }
        return { m, p99: p99 == null ? null : round(p99, 2), trades: nq };
      }
      return { b: out, p99: p99 == null ? null : round(p99, 2), trades: nq };
    },
  };
  return st;
}

async function tradesUrlDay(sym, date, threshold, m1 = false) {
  const url = `https://public.bybit.com/trading/${sym}/${sym}${date}.csv.gz`;
  for (let a = 0; a < 4; a++) {
    try {
      const res = await get(url);
      if (res.statusCode === 404) { res.resume(); return { missing: true }; }
      if (res.statusCode !== 200) { res.resume(); throw new Error(`HTTP ${res.statusCode}`); }
      const st = tradesDay(dayMs(date), threshold, m1);
      await eachLine(res.pipe(zlib.createGunzip()), st.line);
      return st.done();
    } catch (e) {
      if (a === 3) throw new Error(`${url}: ${e.message}`);
      await new Promise((r) => setTimeout(r, 3000 * (a + 1)));
    }
  }
  return null;
}

/* every missing day of one asset in [from, to]; returns counts */
async function runTrades(sym, from, to, cache, firstDay, m1 = false) {
  const today = Date.now(), months = new Map(), stats = { done: 0, cached: 0, missing: 0, failed: 0, trades: 0 }, kind = m1 ? 'trades1m' : 'trades';
  const load = (date) => { const f = monthFile(cache, kind, sym, date); if (!months.has(f)) months.set(f, { doc: readMonth(f), dirty: false }); return months.get(f); };
  let threshold = Infinity;
  const start = Math.max(dayMs(from), firstDay ? dayMs(firstDay) : 0);
  // the previous day's threshold: from the cache, else computed from its archive (another unit stores that day)
  const prev = load(iso(start - DAY)).doc.days[iso(start - DAY)];
  if (prev && prev.p99) threshold = prev.p99;
  else if (!prev && (!firstDay || start - DAY >= dayMs(firstDay))) {
    try { const r = await tradesUrlDay(sym, iso(start - DAY), Infinity); if (r && r.p99) threshold = r.p99; } catch { /* first day without large trades */ }
  }
  months.delete(monthFile(cache, kind, sym, iso(start - DAY)));   // never rewrite the other unit's month
  for (let t = start; t <= dayMs(to); t += DAY) {
    const date = iso(t), m = load(date), have = m.doc.days[date];
    if (have && (have.b || have.m || have.missing)) { stats.cached++; threshold = have.p99 || threshold; continue; }
    let r;
    try { r = await tradesUrlDay(sym, date, threshold, m1); } catch (e) { stats.failed++; process.stderr.write(e.message + '\n'); continue; }
    if (r.missing) {
      stats.missing++;
      if (today - t > 3 * DAY) { m.doc.days[date] = { missing: true }; m.dirty = true; }
      threshold = Infinity;   // the next day has no previous day
      continue;
    }
    m.doc.days[date] = r; m.dirty = true; stats.done++; stats.trades += r.trades;
    threshold = r.p99 || Infinity;
    if (stats.done % 30 === 0) for (const [f, x] of months) if (x.dirty) { writeMonth(f, x.doc); x.dirty = false; }
  }
  for (const [f, x] of months) if (x.dirty) writeMonth(f, x.doc);
  return stats;
}

// ------------------------------------------------------------------------------------------ book
/* a two-sided L2 book rebuilt from snapshot / delta messages, sampled at minute ends */
function bookDay(day0, m1 = false) {
  const F = BK_FIELDS.length, sums = new Float64Array(NB * F), MB = M1_BK.length, mins = m1 ? new Array(1440 * MB).fill(null) : null;
  let bids = new Map(), asks = new Map(), minute = -1, lastTs = -1;
  const sample = (m) => {
    const k = Math.floor((m * 60000 - day0) / BAR);
    if (k < 0 || k >= NB || !bids.size || !asks.size) return;
    const b = [...bids.keys()].sort((x, y) => y - x), a = [...asks.keys()].sort((x, y) => x - y);
    const bb = b[0], ba = a[0];
    if (!(bb > 0) || !(ba > bb)) return;
    const mid = (bb + ba) / 2, o = k * F;
    sums[o] += (ba - bb) / mid * 1e4;
    for (let li = 0; li < LEVELS.length; li++) {
      const L = LEVELS[li];
      let sb = 0, sa = 0;
      for (let i = 0; i < Math.min(L, b.length); i++) sb += b[i] * bids.get(b[i]);
      for (let i = 0; i < Math.min(L, a.length); i++) sa += a[i] * asks.get(a[i]);
      sums[o + 1 + 2 * li] += sb; sums[o + 2 + 2 * li] += sa;
    }
    sums[o + 7] += 1;
    if (mins) {
      const mi = m - Math.floor(day0 / 60000);
      if (mi >= 0 && mi < 1440) {
        const q0 = mi * MB, top = (L, side, keys) => { let x = 0; for (let i = 0; i < Math.min(L, keys.length); i++) x += keys[i] * side.get(keys[i]); return round(x, 0); };
        mins[q0] = round((ba - bb) / mid * 1e4, 3); mins[q0 + 1] = top(10, bids, b); mins[q0 + 2] = top(10, asks, a); mins[q0 + 3] = top(50, bids, b); mins[q0 + 4] = top(50, asks, a);
      }
    }
  };
  const apply = (side, rows) => {
    for (const r of rows) {
      const p = +r[0], q = +r[1];
      if (!(p > 0)) continue;
      if (q > 0) side.set(p, q); else side.delete(p);
    }
  };
  return {
    line(line) {
      let m;
      try { m = JSON.parse(line); } catch { return; }
      const ts = +(m.ts || m.cts || 0), d = m.data || {};
      if (!ts) return;
      const mi = Math.floor(ts / 60000);
      if (minute >= 0 && mi > minute) sample(minute);
      minute = mi; lastTs = ts;
      if (m.type === 'snapshot') { bids = new Map(); asks = new Map(); }
      apply(bids, d.b || []); apply(asks, d.a || []);
    },
    done() {
      if (minute >= 0) sample(minute);
      const out = new Array(NB * F);
      for (let k = 0; k < NB; k++) {
        const ns = sums[k * F + 7];
        for (let j = 0; j < F; j++) out[k * F + j] = j === 7 ? ns : ns > 0 ? round(sums[k * F + j] / ns, j === 0 ? 3 : 0) : null;
      }
      return mins ? { m: mins, last: lastTs } : { b: out, last: lastTs };
    },
  };
}

async function bookList(sym, from, to) {
  const out = {};
  for (let t = dayMs(from); t <= dayMs(to); t += 7 * DAY) {
    const a = iso(t), b = iso(Math.min(t + 6 * DAY, dayMs(to)));
    const url = `https://api2.bybit.com/quote/public/support/download/list-files?bizType=contract&productId=orderbook&symbols=${sym}&interval=daily&periods=&startDay=${a}&endDay=${b}`;
    const d = await getJson(url);
    for (const x of (d && d.result && d.result.list) || []) if (x.date && x.url) out[x.date] = { url: x.url, size: +x.size || 0, file: x.filename };
  }
  return out;
}

async function download(url, file) {
  for (let a = 0; a < 4; a++) {
    try {
      const res = await get(url, 600000);
      if (res.statusCode !== 200) { res.resume(); throw new Error(`HTTP ${res.statusCode}`); }
      await new Promise((resolve, reject) => { const w = fs.createWriteStream(file); res.pipe(w); w.on('finish', resolve); w.on('error', reject); res.on('error', reject); });
      return;
    } catch (e) {
      if (a === 3) throw new Error(`${url}: ${e.message}`);
      await new Promise((r) => setTimeout(r, 5000 * (a + 1)));
    }
  }
}

async function bookFileDay(file, day0, m1 = false) {
  const st = bookDay(day0, m1);
  const p = spawn('unzip', ['-p', file], { stdio: ['ignore', 'pipe', 'inherit'] });
  const exit = new Promise((r) => p.on('close', r));
  await eachLine(p.stdout, st.line);
  const code = await exit;
  if (code !== 0) throw new Error('unzip exit ' + code);
  return st.done();
}

async function runBook(sym, from, to, cache, m1 = false) {
  const today = Date.now(), months = new Map(), stats = { done: 0, cached: 0, missing: 0, failed: 0, mb: 0 }, kind = m1 ? 'book1m' : 'book';
  const load = (date) => { const f = monthFile(cache, kind, sym, date); if (!months.has(f)) months.set(f, { doc: readMonth(f), dirty: false }); return months.get(f); };
  const need = [];
  for (let t = dayMs(from); t <= dayMs(to); t += DAY) { const date = iso(t), have = load(date).doc.days[date]; if (have && (have.b || have.m || have.missing)) stats.cached++; else need.push(date); }
  if (!need.length) return stats;
  const list = await bookList(sym, need[0], need[need.length - 1]);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ob-'));
  // one download ahead while the previous day is parsed
  let next = null;
  const fetchDay = (date) => { const f = path.join(tmp, date + '.zip'); return download(list[date].url, f).then(() => f); };
  const avail = need.filter((d) => list[d]);
  for (const date of need) if (!list[date]) { stats.missing++; if (today - dayMs(date) > 3 * DAY) { const m = load(date); m.doc.days[date] = { missing: true }; m.dirty = true; } }
  for (let i = 0; i < avail.length; i++) {
    const date = avail[i], m = load(date);
    let f;
    try { f = await (next || fetchDay(date)); } catch (e) { stats.failed++; process.stderr.write(e.message + '\n'); next = null; continue; }
    next = i + 1 < avail.length ? fetchDay(avail[i + 1]).catch((e) => { throw e; }) : null;
    if (next) next.catch(() => {});
    try {
      stats.mb += fs.statSync(f).size / 1e6;
      m.doc.days[date] = await bookFileDay(f, dayMs(date), m1); m.dirty = true; stats.done++;
    } catch (e) { stats.failed++; process.stderr.write(`${sym} ${date}: ${e.message}\n`); }
    fs.rmSync(f, { force: true });
    if (stats.done % 10 === 0) for (const [fl, x] of months) if (x.dirty) { writeMonth(fl, x.doc); x.dirty = false; }
  }
  for (const [fl, x] of months) if (x.dirty) writeMonth(fl, x.doc);
  fs.rmSync(tmp, { recursive: true, force: true });
  stats.mb = Math.round(stats.mb);
  return stats;
}

// ------------------------------------------------------------------------------------------ cli
function args(argv) { const a = {}; for (let i = 0; i < argv.length; i++) if (argv[i].startsWith('--')) { a[argv[i].slice(2)] = argv[i + 1]; i++; } else (a._ = a._ || []).push(argv[i]); return a; }

async function main() {
  const [cmd, ...rest] = process.argv.slice(2), a = args(rest), t0 = Date.now();
  if (cmd === 'trades' || cmd === 'book') {
    const m1 = a.m1 === '1';
    const st = cmd === 'trades' ? await runTrades(a.symbol, a.from, a.to, a.cache, a.first, m1) : await runBook(a.symbol, a.from, a.to, a.cache, m1);
    console.log(JSON.stringify({ kind: cmd + (m1 ? '1m' : ''), symbol: a.symbol, ...st, seconds: Math.round((Date.now() - t0) / 1000) }));
    return;
  }
  if (cmd === 'parse-trades') {
    const f = a._[0], day = path.basename(f).match(/(\d{4}-\d{2}-\d{2})/)[1];
    const st = tradesDay(dayMs(day), +(a.threshold || Infinity), a.m1 === '1');
    let s = fs.createReadStream(f);
    if (f.endsWith('.gz')) s = s.pipe(zlib.createGunzip());
    await eachLine(s, st.line);
    console.log(JSON.stringify(st.done()));
    return;
  }
  if (cmd === 'parse-book') {
    const f = a._[0], day = path.basename(f).match(/(\d{4}-\d{2}-\d{2})/)[1];
    const st = bookDay(dayMs(day), a.m1 === '1');
    await eachLine(fs.createReadStream(f), st.line);
    console.log(JSON.stringify(st.done()));
    return;
  }
  throw new Error('usage: trades|book|parse-trades|parse-book');
}

if (require.main === module) main().catch((e) => { console.error(e.stack || e.message); process.exit(1); });

module.exports = { TR_FIELDS, BK_FIELDS, M1_TR, M1_BK, NB, BAR, tradesDay, bookDay, readMonth, monthFile, iso, dayMs };

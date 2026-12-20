'use strict';
// Research only (research/trade-forensics/PROTOCOL.md): every trade of the shadow book's recipes – before their freeze (history)
// and after it (forward) – with what was known at the entry and what happened during and after it. One position per recipe at 1x
// with the fills of research/shadow-book/shadow.js; the forward trades must equal its state.json.
//   node research/trade-forensics/forensics.js WORK STATE.json OUT_DIR
const fs = require('fs'), path = require('path');
const E = require('../../screener/engine.js'), X = require('../../screener/external-models.js');
const H = 3600000, D = 24 * H, FEE = .00055, MAKER = .0002, SLIP = .0002;
const [W, STATE, OUT] = process.argv.slice(2);
const inv = JSON.parse(fs.readFileSync(path.join(W, 'inventory.json')));
const file = (p, k) => path.join(W, 'native', p.replace(/[/:]/g, '_') + '__' + k + '.json');
const read = (p, k) => JSON.parse(fs.readFileSync(file(p, k)));
const has = (p, k) => fs.existsSync(file(p, k));
const interval = (tf) => /^\d+h$/.test(tf) ? parseInt(tf) * H : parseInt(tf) * D;
const BENCH = 'BTC/USDT:USDT';
const END = inv.end, T0 = Date.UTC(2021, 0, 1), NH = (END - T0) / H;

// ---------- hourly helpers (all on one grid from T0) ----------
function prefix(x) { const s = new Float64Array(x.length + 1); for (let i = 0; i < x.length; i++) s[i + 1] = s[i] + x[i]; return s; }
function hourly(h) {
  const n = h.t.length, off = (h.t[0] - T0) / H, r = new Float64Array(n), a = new Float64Array(n), q = new Float64Array(n);
  for (let i = 1; i < n; i++) { r[i] = Math.log(h.c[i] / h.c[i - 1]); a[i] = Math.abs(r[i]); }
  for (let i = 0; i < n; i++) q[i] = h.v[i] * h.c[i];
  const r2 = r.map((x) => x * x);
  return {h, n, off, S: prefix(r), S2: prefix(r2), A: prefix(a), Q: prefix(q)};
}
// the last `n` closed hours before index i (bars i-n … i-1)
const win = (P, i, n) => P[i] - P[i - n];
const ret = (y, i, n) => i - 1 - n < 0 ? NaN : 100 * (y.h.c[i - 1] / y.h.c[i - 1 - n] - 1);
const vol = (y, i, n) => { if (i < n + 1) return NaN; const m = win(y.S, i, n) / n; return Math.sqrt(Math.max(0, win(y.S2, i, n) / n - m * m)); };
const eff = (y, i, n) => i < n + 1 ? NaN : Math.abs(win(y.S, i, n)) / (win(y.A, i, n) || NaN);

const pairs = Object.keys(inv.pairs).filter((p) => has(p, '1h'));
const HR = new Map();
const up24 = new Float64Array(NH + 1), n24 = new Float64Array(NH + 1), up7 = new Float64Array(NH + 1), n7 = new Float64Array(NH + 1);
const sumR = new Float64Array(NH + 1), cntR = new Float64Array(NH + 1);
for (const p of pairs) {
  const y = hourly(read(p, '1h')); HR.set(p, y);
  if (p === BENCH) continue;
  for (let i = 1; i < y.n; i++) {
    const g = y.off + i;
    sumR[g] += y.S[i + 1] - y.S[i]; cntR[g]++;
    if (i >= 25) { n24[g + 1]++; if (y.h.c[i] > y.h.c[i - 24]) up24[g + 1]++; }     // known at the open of hour g+1
    if (i >= 169) { n7[g + 1]++; if (y.h.c[i] > y.h.c[i - 168]) up7[g + 1]++; }
  }
}
const alt = new Float64Array(NH + 2);                                               // equal-weight market of the book's coins
for (let g = 0; g <= NH; g++) alt[g + 1] = alt[g] + (cntR[g] ? sumR[g] / cntR[g] : 0);
const btc = HR.get(BENCH);

// ---------- one recipe ----------
// one trade from a fixed entry; e = {sl, tp, tr, hold} (tp in stops of the recipe, tpDist – its price distance), stale: close after
// 24 hours when the trade is not in profit
function walk(x, y, f, k, i0, dir, t0, to, e) {
  const {d, sg, atr, iv} = x, h = y.h;
  const ep = h.o[i0] * (1 + dir * SLIP), dist = e.sl * atr[k], sl = ep - dir * dist;
  const tp = e.tpDist > 0 ? ep + dir * e.tpDist * atr[k] : null;
  let trail = e.tr > 0 ? ep - dir * e.tr * atr[k] : null, hi = ep, lo = ep, fund = 0, done = null;
  const adverse = (px, lv) => dir > 0 ? px <= lv : px >= lv, fav = (px, lv) => dir > 0 ? px >= lv : px <= lv;
  let i = i0, t = t0;
  for (; t < to; t += H, i++) {
    if (t > t0) {
      fund += -dir * h.o[i] * f[i];
      const q = (t - d.t[0]) / iv - 1;
      if (Number.isInteger(q) && ((dir > 0 ? sg.longExit[q] : sg.shortExit[q]) || (e.hold > 0 && t - t0 >= e.hold * iv))) {
        done = [h.o[i] * (1 - dir * SLIP), 'signal', t, FEE, t]; break; }
      if (e.stale && t - t0 === D && dir * (h.o[i] - ep) <= 0) { done = [h.o[i] * (1 - dir * SLIP), 'signal', t, FEE, t]; break; }
    }
    const stop = trail === null ? sl : (dir > 0 ? Math.max(sl, trail) : Math.min(sl, trail)), o = h.o[i];
    const bad = dir > 0 ? h.l[i] : h.h[i], good = dir > 0 ? h.h[i] : h.l[i], why = stop === sl ? 'stop' : 'trail';
    if (adverse(o, stop)) { done = [o * (1 - dir * SLIP), why, t, FEE, t + H]; break; }
    if (tp !== null && fav(o, tp)) { done = [o, 'tp', t, MAKER, t + H]; break; }
    if (adverse(bad, stop)) { done = [stop * (1 - dir * SLIP), why, t + H, FEE, t + H]; hi = Math.max(hi, o); lo = Math.min(lo, o); break; }
    if (tp !== null && fav(good, tp)) { done = [tp, 'tp', t + H, MAKER, t + H]; hi = Math.max(hi, tp); lo = Math.min(lo, tp); break; }
    hi = Math.max(hi, h.h[i]); lo = Math.min(lo, h.l[i]);
    const q = (t + H - d.t[0]) / iv - 1;
    if (trail !== null && Number.isInteger(q) && Number.isFinite(atr[q])) {
      const nx = dir > 0 ? hi - e.tr * atr[q] : lo + e.tr * atr[q]; trail = dir > 0 ? Math.max(trail, nx) : Math.min(trail, nx); }
  }
  if (!done) done = [h.c[i - 1] * (1 - dir * SLIP), 'open', to, FEE, to];
  const [px, why, tx, fee, nextFree] = done, gross = dir * (px - ep) / ep;
  return {t: t0, tx, dir, ep, px, dist: dist / ep, why, gross: 100 * gross, ret: 100 * (gross - FEE - fee * px / ep + fund / ep) / (1 + FEE),
    mfe: dir * ((dir > 0 ? hi : lo) - ep) / dist, mae: dir * ((dir > 0 ? lo : hi) - ep) / dist, atr: 100 * atr[k] / ep, nextFree};
}
const plan = (e) => ({sl: e.sl, tr: e.tr > 0 ? e.tr : 0, hold: e.hold > 0 ? e.hold : 0, tpDist: e.tp > 0 ? e.tp * e.sl : 0});
const VARIANTS = {noTrail: (p) => p.tr > 0 ? {...p, tr: 0} : null, halfStop: (p) => ({...p, sl: p.sl / 2}), wideStop: (p) => ({...p, sl: p.sl * 1.5}),
  noTarget: (p) => p.tpDist > 0 ? {...p, tpDist: 0} : null, stale: (p) => ({...p, stale: true})};

function trades(x, y, f, from, to) {
  const {d, sg, atr, iv, exits, first} = x, h = y.h, out = [];
  let free = Math.max(from, first);
  const k0 = Math.max(500, Math.ceil((free - d.t[0]) / iv) - 1);
  for (let k = k0; k < d.t.length; k++) {
    const t0 = d.t[k] + iv;
    if (t0 < free) continue; if (t0 >= to) break;
    const l = sg.longEntry[k], s = sg.shortEntry[k];
    if ((!l && !s) || (l && s) || !(atr[k] > 0)) continue;
    const dir = l ? 1 : -1, i0 = (t0 - h.t[0]) / H; if (!Number.isInteger(i0) || i0 < 0 || i0 >= h.t.length) continue;
    const p = plan(exits), z = walk(x, y, f, k, i0, dir, t0, to, p);
    if (z.why === 'open' && to < END) break;
    // the paired variants look past the freeze hour up to the last candle: same entry, other exits (history only: complete trades)
    for (const [n, mod] of Object.entries(VARIANTS)) { const e = mod(p), v = e && walk(x, y, f, k, i0, dir, t0, END, e); z[n] = v && v.why !== 'open' ? v.ret : NaN; }
    out.push(z);
    free = z.nextFree;
  }
  return out;
}

// ---------- features ----------
const COLS = ['rec', 'coin', 'phase', 't', 'tx', 'dir', 'ret', 'gross', 'why', 'dist', 'mfe', 'mae', 'mkt', 'btcIn', 'after24',
  'volRatio', 'btcVolRatio', 'atr', 'btc1', 'btc7', 'btc30', 'coin1', 'coin7', 'coin30', 'breadth1', 'breadth7', 'volume', 'funding',
  'liq', 'range30', 'eff7', 'btcEff7', 'crowd', 'noTrail', 'halfStop', 'wideStop', 'noTarget', 'stale'];
const WHY = ['stop', 'trail', 'tp', 'signal', 'open'];
function features(pair, y, fund, z) {
  const i = (z.t - y.h.t[0]) / H, g = y.off + i, b = g - btc.off, d = z.dir, j = (z.tx - y.h.t[0]) / H, gx = Math.round((z.tx - T0) / H);
  const g0 = Math.floor(g), i0 = Math.floor(i), b0 = Math.floor(b), j0 = Math.min(y.n, Math.round(j));
  let hi = -Infinity, lo = Infinity; for (let q = Math.max(0, i0 - 720); q < i0; q++) { if (y.h.h[q] > hi) hi = y.h.h[q]; if (y.h.l[q] < lo) lo = y.h.l[q]; }
  let fr = NaN; { let a = 0, c = fund.t.length; while (a < c) { const m = (a + c) >> 1; if (fund.t[m] < z.t) a = m + 1; else c = m; } if (a > 0) fr = 100 * fund.r[a - 1]; }
  const a24 = j0 + 23 < y.n ? d * (y.h.c[j0 + 23] - z.px) / (z.dist * z.ep) : NaN;
  const d30 = i0 >= 720 ? win(y.Q, i0, 720) / 30 : NaN;
  return {mkt: 100 * d * (alt[Math.max(gx, g0)] - alt[g0]), btcIn: 100 * d * (btc.S[Math.min(btc.n, gx - btc.off)] - btc.S[b0]), after24: a24,
    volRatio: vol(y, i0, 24) / vol(y, i0, 720), btcVolRatio: vol(btc, b0, 24) / vol(btc, b0, 720), atr: z.atr,
    btc1: d * ret(btc, b0, 24), btc7: d * ret(btc, b0, 168), btc30: d * ret(btc, b0, 720),
    coin1: d * ret(y, i0, 24), coin7: d * ret(y, i0, 168), coin30: d * ret(y, i0, 720),
    breadth1: n24[g0] ? 100 * d * (up24[g0] / n24[g0] - .5) : NaN, breadth7: n7[g0] ? 100 * d * (up7[g0] / n7[g0] - .5) : NaN,
    volume: i0 >= 720 ? win(y.Q, i0, 24) / d30 : NaN, funding: d * fr, liq: d30 > 0 ? Math.log10(d30) : NaN,
    range30: hi > lo ? d * (2 * (y.h.c[i0 - 1] - lo) / (hi - lo) - 1) : NaN, eff7: eff(y, i0, 168), btcEff7: eff(btc, b0, 168)};
}

// ---------- run ----------
const recs = [], rows = [], bad = [];
const st = JSON.parse(fs.readFileSync(STATE));
const key = (r, p = r.pair) => JSON.stringify([r.id, p, r.group, r.rank]);
const want = new Map(st.strategies.filter((r) => r.fwd).map((r) => [key(r), r]));
const demo = JSON.parse(fs.readFileSync(path.join(__dirname, 'demo.json'))), demoRows = [];
let same = 0, diff = 0; const diffs = [];
for (const [pair, cs] of Object.entries(inv.pairs)) {
  if (pair === BENCH && cs.every((c) => c.strategy === 'benchmark')) continue;
  if (!has(pair, 'meta') || !HR.has(pair)) { bad.push(pair); continue; }
  const meta = read(pair, 'meta'), fund = read(pair, 'funding'), y = HR.get(pair), tfs = new Map(), ci = pairs.indexOf(pair);
  const f = E.prepare(y.h, fund.t, fund.r, '60').fundBar;
  const pairDemo = demo.filter((z) => z.pair === pair);
  for (const z of pairDemo.filter((z) => z.direct)) {      // no recipe in the book (SOL of Atlas): features at the real hours
    const t = Math.floor(Date.parse(z.open) / H) * H, tx = Math.floor(Date.parse(z.close) / H) * H;
    const i0 = (t - y.h.t[0]) / H, j = (tx - y.h.t[0]) / H; let hi = -Infinity, lo = Infinity;
    z.dist = z.sl * E.ta.atr(y.h.h, y.h.l, y.h.c, 14)[i0 - 1] * Math.sqrt(45 / 60) / z.ep;   // its stop is in ATR of 45m bars: scaled from 1h
    for (let q = i0; q <= j; q++) { hi = Math.max(hi, y.h.h[q]); lo = Math.min(lo, y.h.l[q]); }
    const v = {t, tx, dir: z.dir, ep: z.ep, px: z.px, dist: z.dist, atr: 100 * z.dist / z.sl, mfe: z.dir * ((z.dir > 0 ? hi : lo) - z.ep) / (z.dist * z.ep),
      mae: z.dir * ((z.dir > 0 ? lo : hi) - z.ep) / (z.dist * z.ep), why: z.why, ret: 100 * z.dir * (z.px / z.ep - 1) - .11, gross: 100 * z.dir * (z.px / z.ep - 1)};
    demoRows.push({...z, sim: v, ...features(pair, y, fund, v)});
  }
  for (const c of cs) {
    if (c.strategy === 'benchmark') continue;
    try {
      if (!meta.coverage[c.timeframe]?.usable) throw Error('timeframe');
      const iv = interval(c.timeframe);
      if (!tfs.has(c.timeframe)) { const d = read(pair, c.timeframe); tfs.set(c.timeframe, {d, atr: E.ta.atr(d.h, d.l, d.c, 14)}); }
      const {d, atr} = tfs.get(c.timeframe), base = c.strategy === 'external_frozen' ? X.native : E.getBuiltin(c.strategy);
      const sg = E.normalizeSignals(base.signals(d, E.paramsWithDefaults(base, c.params), E.ta), d.c.length);
      const x = {d, atr, sg, iv, exits: c.exits, first: Math.ceil(Math.max(d.t[500] + iv, y.h.t[0], fund.t[0]) / H) * H};
      const frozen = Math.ceil(Date.parse(c.frozen) / H) * H, ri = recs.length;
      recs.push({id: c.id, pair, group: c.group, rank: c.rank, strategy: c.strategy, timeframe: c.timeframe, params: c.params, exits: c.exits,
        evidence: c.evidence || {}, rule: want.get(key(c, pair))?.rule ?? null});
      const past = trades(x, y, f, 0, frozen).filter((z) => z.why !== 'open'), fwd = trades(x, y, f, frozen, END);
      const ref = want.get(key(c, pair));
      if (ref) {
        const a = fwd.map((z) => [z.t, z.tx, z.dir]), b = ref.trades.map((z) => z.slice(0, 3));
        const ok = JSON.stringify(a) === JSON.stringify(b) && fwd.every((z, i) => Math.abs(z.ret - ref.trades[i][3]) < .12);
        ok ? same++ : (diff++, diffs.length < 12 && diffs.push({id: c.id, pair, mine: fwd.map((z) => [z.t, z.tx, z.dir, +z.ret.toFixed(2), z.why]), state: ref.trades}));
      }
      for (const [ph, list] of [[0, past], [1, fwd]]) for (const z of list) rows.push([ri, ci, ph, z, features(pair, y, fund, z)]);
      for (const z of pairDemo.filter((q) => q.sid === c.id && !q.direct && !q.done)) {
        const tx = Date.parse(z.close), hit = trades(x, y, f, 0, END).filter((q) => q.dir === z.dir && q.why !== 'open')
          .map((q) => [Math.abs(q.tx - tx), q]).sort((p, q) => p[0] - q[0])[0];
        if (hit && hit[0] <= 3 * H) { z.done = true; demoRows.push({...z, sim: hit[1], ...features(pair, y, fund, hit[1])}); }
      }
    } catch (e) { bad.push(pair + ' ' + c.id + ': ' + e.message); }
  }
}
// signals of other coins in the same direction over the 24 hours before the entry (each coin once)
rows.sort((a, b) => a[3].t - b[3].t);
{
  const q = {1: [], '-1': []}, live = {1: new Map(), '-1': new Map()}, head = {1: 0, '-1': 0};
  for (let a = 0; a < rows.length;) {
    let b = a; while (b < rows.length && rows[b][3].t === rows[a][3].t) b++;
    for (const s of [1, -1]) { const T = rows[a][3].t - D; while (head[s] < q[s].length && q[s][head[s]][0] < T) { const c = q[s][head[s]++][1], m = live[s].get(c) - 1; m ? live[s].set(c, m) : live[s].delete(c); } }
    for (let k = a; k < b; k++) { const s = rows[k][3].dir, o = live[s]; rows[k][4].crowd = o.size - (o.has(rows[k][1]) ? 1 : 0); }
    for (let k = a; k < b; k++) { const s = rows[k][3].dir, c = rows[k][1]; q[s].push([rows[k][3].t, c]); live[s].set(c, (live[s].get(c) || 0) + 1); }
    a = b;
  }
}
fs.mkdirSync(OUT, {recursive: true});
const buf = new Float64Array(rows.length * COLS.length);
rows.forEach(([ri, ci, ph, z, v], n) => {
  const o = {rec: ri, coin: ci, phase: ph, ...z, ...v, why: WHY.indexOf(z.why)};
  COLS.forEach((k, j) => { buf[n * COLS.length + j] = o[k] === undefined || o[k] === null ? NaN : o[k]; });
});
fs.writeFileSync(path.join(OUT, 'rows.bin'), Buffer.from(buf.buffer));
fs.writeFileSync(path.join(OUT, 'meta.json'), JSON.stringify({end: END, cols: COLS, why: WHY, pairs, recs, demo: demoRows,
  check: {same, diff, diffs}, bad, missingDemo: demo.filter((z) => !z.done && !z.direct)}));
console.log('ROWS', rows.length, 'RECIPES', recs.length, 'FORWARD SAME', same, 'DIFF', diff, 'DEMO', demoRows.length, 'BAD', bad.length);

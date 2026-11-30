/* «Поиск v3», stage 2 – the market-wide grid (docs/SEARCH3.md, research/search3/protocol.json).
 *
 * 2 000 registered configurations (s3lib `gridConfigs`), each one on every coin at once: entries only where the
 * coin is ≥ 180 days old and in liquidity bucket A–C (≥ $2M a day, known the day before), the owner's engine
 * without fees (funding charged), costs by the entry day's bucket, the bot's limits (one position per coin,
 * ≤ 80 open, ≤ 40 per side, equal notional 1/80), daily mark-to-market. The same frozen grid runs on the real
 * world, on null worlds (one random sign per 2h timestamp for all coins) and on planted worlds (a null world with
 * a price shift after every executable signal of the pre-chosen EMA 12/26 4h strategy). Research only.
 *
 *   node screener/grid.js --panel DIR --worlds real,null:1,plant:20:10001 --out DIR [--workers N]
 *        per world: pnl.f32 (configs × days, bp of capital), ent.u16 (entries per day), meta.json; for the real
 *        and planted worlds also coin.f32 (configs × coins × 4 periods) and closes.f32 (coins × days)
 *   node screener/grid.js --panel DIR --detail g0056,g0123 --out FILE [--cut-day D]
 *        every accepted trade of these configurations on the real world (control room)
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');
const L = require('./s3lib.js');
const E = require('./engine.js');
const C = require('./combo.js');

const DAY = L.DAY, MIN_AGE_DAYS = 180, PERIODS = ['external', 'search', 'validation', 'sealed'];

// ------------------------------------------------------------------------------------------ panel
function readPanel(dir, metaOnly) {
  const meta = JSON.parse(fs.readFileSync(path.join(dir, 'panel.json'), 'utf8'));
  if (metaOnly) return { meta, coins: meta.coins.map((c) => ({ pair: c.pair, first: c.first })) };
  const fund = JSON.parse(fs.readFileSync(path.join(dir, 'panel_fund.json'), 'utf8'));
  const size = fs.statSync(path.join(dir, 'panel.bin')).size, ab = new ArrayBuffer(size), u8 = new Uint8Array(ab);
  const fd = fs.openSync(path.join(dir, 'panel.bin'), 'r');
  let got = 0;
  while (got < size) got += fs.readSync(fd, u8, got, Math.min(1 << 28, size - got), got);
  fs.closeSync(fd);
  const coins = meta.coins.map((c) => {
    const n = c.n, f = (o) => Float64Array.from(new Float32Array(ab, c.off + 8 * n + 4 * n * o, n));
    return { pair: c.pair, first: c.first, d2: { t: new Float64Array(ab, c.off, n), o: f(0), h: f(1), l: f(2), c: f(3), v: f(4) }, fund: fund[c.pair] || null };
  });
  return { meta, coins };
}

// ------------------------------------------------------------------------------------------ worlds
function parseWorld(w) {
  const [kind, a, b] = String(w).split(':');
  if (kind === 'real') return { kind: 'real', name: 'real' };
  if (kind === 'null') return { kind: 'null', seed: +a, name: `null-${a}` };
  if (kind === 'plant') return { kind: 'plant', bp: +a, seed: +b, name: `plant-${a}-${b}` };
  throw new Error('world ' + w);
}

/* planted world of one coin: after every executable signal of the pre-chosen strategy (entries allowed by the
   grid's universe) the 2h candles of the next `hold` 4h bars move by X bp net + the round trip's cost in the
   trade's direction; the following signals are recomputed on the shifted prices. Returns the strategy's trades. */
function plantCoin(d2, fund, first, daily, day0, X) {
  const P = L.PLANT, st = L.ruleOf(P.rule), x = L.EXITS[P.exit], k = L.TF_K[P.tf], steps = P.hold * k;
  const o = d2.o, h = d2.h, l = d2.l, c = d2.c;
  let cursor = -Infinity, guard = 0, last = [];
  for (;;) {
    const d = L.withFund(L.aggregate(d2, k), fund, P.tf);
    if (d.c.length < 300) return [];
    const sg = L.maskedSignals(E.normalizeSignals(st.signals(d, E.paramsWithDefaults(st, P.params), E.ta), d.c.length), d.c.length,
      [L.eligibleMask(d, first, daily, day0, MIN_AGE_DAYS)]);
    const rows = L.trades(d, sg, x, 0, d.c.length - 1, daily, day0, -Infinity, Infinity);
    last = rows;
    const nx = rows.find((r) => r[0] > cursor && r[7] !== 4);
    if (!nx || ++guard > 5000) break;
    const j0 = L.lowerBound(d2.t, nx[0]);
    const g = nx[2] * (X + L.costBp(nx[6])) / steps / 1e4;
    for (let j = j0; j < d2.t.length; j++) {
      const fo = Math.exp(g * Math.min(Math.max(j - j0, 0), steps)), fc = Math.exp(g * Math.min(Math.max(j - j0 + 1, 0), steps));
      o[j] *= fo; c[j] *= fc; h[j] *= fc; l[j] *= fc;
      if (h[j] < o[j]) h[j] = o[j]; if (h[j] < c[j]) h[j] = c[j]; if (l[j] > o[j]) l[j] = o[j]; if (l[j] > c[j]) l[j] = c[j];
    }
    cursor = nx[0];
  }
  return last.filter((r) => r[7] !== 4);
}

function worldCoin(coin, world, day0, nd) {
  let d2 = coin.d2;
  if (world.kind !== 'real') d2 = L.nullWorld(d2, world.seed);
  else d2 = { t: d2.t, o: d2.o.slice(), h: d2.h.slice(), l: d2.l.slice(), c: d2.c.slice(), v: d2.v };
  let daily = L.coinDaily(d2, day0, nd), planted = null;
  if (world.kind === 'plant') {
    const tr = plantCoin(d2, coin.fund, coin.first, daily, day0, world.bp);
    planted = tr.map((r) => L.netBp(r));
    daily = L.coinDaily(d2, day0, nd);
  }
  const tfs = {};
  for (const [tf, k] of Object.entries(L.TF_K)) {
    const d = L.withFund(L.aggregate(d2, k), coin.fund, tf);
    const elig = L.eligibleMask(d, coin.first, daily, day0, MIN_AGE_DAYS);
    tfs[tf] = { d, elig, first: elig.indexOf(1) };
  }
  return { tfs, daily, planted };
}

// ------------------------------------------------------------------------------------------ worker
if (!isMainThread && workerData && workerData.s3 === 'grid') {
  const { panel: pdir, lo, hi } = workerData;
  const P = readPanel(pdir), day0 = P.meta.day0, nd = P.meta.nd, cfgs = L.gridConfigs();
  const btcIdx = P.coins.findIndex((c) => c.pair === 'BTC/USDT:USDT');
  let W = null, BTC = null;
  parentPort.on('message', (m) => {
    if (!m) process.exit(0);
    if (m.type === 'world') {
      const world = parseWorld(m.world), t0 = Date.now();
      W = [];
      const planted = [];
      for (let i = lo; i < hi; i++) { const w = worldCoin(P.coins[i], world, day0, nd); W.push(w); if (w.planted) planted.push(...w.planted); }
      BTC = btcIdx >= 0 ? (btcIdx >= lo && btcIdx < hi ? W[btcIdx - lo] : worldCoin(P.coins[btcIdx], world, day0, nd)) : null;
      const closes = new Float32Array((hi - lo) * nd);
      W.forEach((w, j) => closes.set(Float32Array.from(w.daily.close), j * nd));
      parentPort.postMessage({ type: 'world', closes, planted, seconds: (Date.now() - t0) / 1000 }, [closes.buffer]);
      return;
    }
    if (m.type === 'batch') {
      const out = {};
      const ids = new Set(m.ids);
      const mine = cfgs.filter((c) => ids.has(c.id));
      const bySig = new Map();
      for (const c of mine) { const key = c.tf + '|' + c.sig; if (!bySig.has(key)) bySig.set(key, []); bySig.get(key).push(c); }
      for (const c of mine) out[c.id] = [];
      W.forEach((w, j) => {
        const ci = lo + j;
        for (const [, group] of bySig) {
          const c0 = group[0], tf = w.tfs[c0.tf], d = tf.d, n = d.c.length;
          // no entry is possible before the first bar the universe allows (age and liquidity): the backtest starts flat
          // one bar before it – the same trades as from the coin's first candle; a coin never allowed is skipped
          if (n < 300 || tf.first < 0) continue;
          const st = L.ruleOf(c0.rule), p = E.paramsWithDefaults(st, c0.params);
          if (st.valid && !st.valid(p)) continue;
          const sg = E.normalizeSignals(st.signals(d, p, E.ta), n);
          const from = Math.max(0, tf.first - 1);
          if (from >= n - 1) continue;
          for (const c of group) {
            const masks = [tf.elig];
            if (C.active(c.filters)) masks.push(C.entryMasks(d, c.filters, { btc: BTC ? BTC.tfs[c.tf].d : null }));
            const rows = L.trades(d, L.maskedSignals(sg, n, masks), L.EXITS[c.exit], from, n - 1, w.daily, day0, -Infinity, Infinity);
            for (const r of rows) out[c.id].push(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], ci);
          }
        }
      });
      const packed = {}, transfer = [];
      for (const [id, a] of Object.entries(out)) { packed[id] = Float64Array.from(a); transfer.push(packed[id].buffer); }
      parentPort.postMessage({ type: 'batch', rows: packed }, transfer);
    }
  });
}

// ------------------------------------------------------------------------------------------ main
const ROW = 9;   // et, xt, dir, ep, xp, fundBp, bucket, reason, coin

function periodOf(meta) {
  const per = new Int8Array(meta.nd).fill(-1);
  PERIODS.forEach((name, k) => { const [a, b] = meta.periods[name]; for (let d = Math.max(0, a); d < Math.min(meta.nd, b); d++) per[d] = k; });
  return per;
}

/* one configuration on one world: the bot's limits → daily P&L (bp of capital), entries per day, per coin × period */
function account(flat, closes, meta, per, withCoins, stress) {
  const n = flat.length / ROW, rows = new Array(n);
  for (let i = 0; i < n; i++) { const o = i * ROW; rows[i] = [flat[o], flat[o + 1], flat[o + 2], flat[o + 8], o]; }
  const acc = L.portfolio(rows);
  const nd = meta.nd, day0 = meta.day0, pnl = new Float64Array(nd), ent = new Uint16Array(nd);
  const coin = withCoins ? new Float64Array(meta.coins.length * PERIODS.length) : null;
  const pt = { n: [0, 0, 0, 0], net: [0, 0, 0, 0] };
  for (const i of acc) {
    const o = rows[i][4], tr = [flat[o], flat[o + 1], flat[o + 2], flat[o + 3], flat[o + 4], flat[o + 5], flat[o + 6]], ci = flat[o + 8];
    const inc = L.mtm(tr, closes[ci], day0, stress);
    for (let k = 0; k < inc.length; k += 2) {
      const dd = inc[k];
      if (dd < 0 || dd >= nd) continue;
      pnl[dd] += inc[k + 1] / L.MAX_OPEN;
      if (coin && per[dd] >= 0) coin[ci * PERIODS.length + per[dd]] += inc[k + 1];
    }
    const de = Math.floor(tr[0] / DAY) - day0;
    if (de >= 0 && de < nd) { ent[de]++; if (per[de] >= 0) { pt.n[per[de]]++; pt.net[per[de]] += L.netBp(tr, stress); } }
  }
  return { pnl, ent, coin, raw: n, accepted: acc.length, pt };
}

async function runWorlds(opt) {
  const P = readPanel(opt.panel, true), meta = P.meta, nc = P.coins.length, nd = meta.nd;
  const only = opt.only ? new Set(String(opt.only).split(',')) : null;
  const cfgs = L.gridConfigs().filter((c) => !only || only.has(c.id));
  const per = periodOf(meta);
  const nw = Math.max(1, Math.min(opt.workers || os.cpus().length, nc));
  const chunks = [];
  for (let w = 0; w < nw; w++) chunks.push([Math.floor(w * nc / nw), Math.floor((w + 1) * nc / nw)]);
  const workers = chunks.map(([lo, hi]) => new Worker(__filename, { workerData: { s3: 'grid', panel: opt.panel, lo, hi } }));
  const ask = (wk, msg) => new Promise((res) => { wk.once('message', res); wk.postMessage(msg); });
  const batches = [];
  {
    const groups = new Map();
    for (const c of cfgs) { const k = c.tf + '|' + c.sig; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(c.id); }
    let cur = [];
    for (const ids of groups.values()) { cur.push(...ids); if (cur.length >= (opt.batch || 120)) { batches.push(cur); cur = []; } }
    if (cur.length) batches.push(cur);
  }
  const worlds = String(opt.worlds).split(',').filter(Boolean);
  fs.mkdirSync(opt.out, { recursive: true });
  for (const wname of worlds) {
    const world = parseWorld(wname), t0 = Date.now(), dir = path.join(opt.out, world.name);
    if (fs.existsSync(path.join(dir, 'meta.json'))) { console.log(`${world.name}: done before`); continue; }
    if (opt.deadline && Date.now() > +opt.deadline) { console.log(`deadline: ${world.name} and later worlds not started`); break; }
    const full = world.kind !== 'null';
    const ws = await Promise.all(workers.map((wk) => ask(wk, { type: 'world', world: wname })));
    const closes = [];
    ws.forEach((r, w) => { const [lo, hi] = chunks[w]; for (let i = lo; i < hi; i++) closes.push(r.closes.subarray((i - lo) * nd, (i - lo + 1) * nd)); });
    const planted = ws.flatMap((r) => r.planted || []);
    const pnl = new Float32Array(cfgs.length * nd), ent = new Uint16Array(cfgs.length * nd);
    const coin = full ? new Float32Array(cfgs.length * nc * PERIODS.length) : null;
    const summ = {};
    const idx = new Map(cfgs.map((c, i) => [c.id, i]));
    for (const ids of batches) {
      const parts = await Promise.all(workers.map((wk) => ask(wk, { type: 'batch', ids })));
      for (const id of ids) {
        let len = 0;
        for (const p of parts) len += p.rows[id].length;
        const flat = new Float64Array(len);
        let o = 0;
        for (const p of parts) { flat.set(p.rows[id], o); o += p.rows[id].length; }
        const a = account(flat, closes, meta, per, full, 1), i = idx.get(id);
        pnl.set(Float32Array.from(a.pnl), i * nd);
        ent.set(a.ent, i * nd);
        if (coin) coin.set(Float32Array.from(a.coin), i * nc * PERIODS.length);
        const s = full ? account(flat, closes, meta, per, false, 1.5).pt : null;
        summ[id] = { raw: a.raw, accepted: a.accepted, n: a.pt.n, net: a.pt.net.map((v) => +v.toFixed(1)), net_stress: s && s.net.map((v) => +v.toFixed(1)) };
      }
    }
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(path.join(dir, 'pnl.f32'), Buffer.from(pnl.buffer));
    fs.writeFileSync(path.join(dir, 'ent.u16'), Buffer.from(ent.buffer));
    if (coin) {
      fs.writeFileSync(path.join(dir, 'coin.f32'), Buffer.from(coin.buffer));
      const cl = new Float32Array(nc * nd);
      closes.forEach((c, i) => cl.set(c, i * nd));
      fs.writeFileSync(path.join(dir, 'closes.f32'), Buffer.from(cl.buffer));
    }
    const pl = planted.length ? { trades: planted.length, mean_net_bp: +(planted.reduce((a, b) => a + b, 0) / planted.length).toFixed(2) } : null;
    fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify({ world: world.name, kind: world.kind, bp: world.bp || 0, seed: world.seed || 0,
      configs: cfgs.map((c) => c.id), coins: nc, nd, day0: meta.day0, periods: meta.periods, summary: summ, planted: pl,
      seconds: Math.round((Date.now() - t0) / 1000) }));
    console.log(`${world.name}: ${cfgs.length} configurations × ${nc} coins in ${Math.round((Date.now() - t0) / 1000)} s${pl ? ` · planted ${pl.trades} trades, ${pl.mean_net_bp} bp net` : ''}`);
  }
  for (const wk of workers) wk.postMessage(null);
}

/* every accepted trade of the given configurations on the real world (control room details) */
async function detail(opt) {
  const P = readPanel(opt.panel, true), meta = P.meta, cfgs = L.gridConfigs(), nc = P.coins.length, nd = meta.nd;
  const ids = String(opt.detail).split(',').filter(Boolean), want = new Set(ids);
  const nw = Math.max(1, Math.min(opt.workers || os.cpus().length, nc)), chunks = [];
  for (let w = 0; w < nw; w++) chunks.push([Math.floor(w * nc / nw), Math.floor((w + 1) * nc / nw)]);
  const workers = chunks.map(([lo, hi]) => new Worker(__filename, { workerData: { s3: 'grid', panel: opt.panel, lo, hi } }));
  const ask = (wk, msg) => new Promise((res) => { wk.once('message', res); wk.postMessage(msg); });
  const ws = await Promise.all(workers.map((wk) => ask(wk, { type: 'world', world: 'real' })));
  const closes = [];
  ws.forEach((r, w) => { const [lo, hi] = chunks[w]; for (let i = lo; i < hi; i++) closes.push(r.closes.subarray((i - lo) * nd, (i - lo + 1) * nd)); });
  const parts = await Promise.all(workers.map((wk) => ask(wk, { type: 'batch', ids: [...want] })));
  const out = { created: new Date().toISOString(), pairs: P.coins.map((c) => c.pair), configs: {} };
  for (const id of ids) {
    const cfg = cfgs.find((c) => c.id === id);
    if (!cfg) continue;
    let len = 0;
    for (const p of parts) len += p.rows[id].length;
    const flat = new Float64Array(len);
    let o = 0;
    for (const p of parts) { flat.set(p.rows[id], o); o += p.rows[id].length; }
    const n = flat.length / ROW, rows = [];
    for (let i = 0; i < n; i++) { const q = i * ROW; rows.push([flat[q], flat[q + 1], flat[q + 2], flat[q + 8], q]); }
    const acc = L.portfolio(rows).sort((a, b) => rows[a][0] - rows[b][0]);
    out.configs[id] = { label: L.configLabel(cfg), trades: acc.map((i) => {
      const q = rows[i][4], tr = [flat[q], flat[q + 1], flat[q + 2], flat[q + 3], flat[q + 4], flat[q + 5], flat[q + 6]];
      const g = L.grossBp(tr), cost = L.costBp(tr[6]);
      // [entry ms, exit ms, coin index, side, entry, exit, gross bp, cost bp, funding bp, net bp, stopped]
      return [tr[0], tr[1], flat[q + 8], tr[2], +tr[3].toPrecision(8), +tr[4].toPrecision(8), +(g - tr[5]).toFixed(1), +cost.toFixed(1),
        +(-tr[5]).toFixed(1), +(g - cost).toFixed(1), flat[q + 7] === 1 || flat[q + 7] === 3];
    }) };
  }
  for (const wk of workers) wk.postMessage(null);
  fs.writeFileSync(opt.out, JSON.stringify(out));
  void closes;
}

function parseArgs() {
  const a = process.argv.slice(2), o = { workers: os.cpus().length };
  for (let i = 0; i < a.length; i += 2) { const k = a[i].replace(/^--/, '').replace(/-([a-z])/g, (_, c) => c.toUpperCase()); o[k] = isNaN(+a[i + 1]) ? a[i + 1] : +a[i + 1]; }
  return o;
}

if (isMainThread && require.main === module) {
  const opt = parseArgs();
  (opt.detail ? detail(opt) : runWorlds(opt)).catch((e) => { console.error(e); process.exit(1); });
}
module.exports = { readPanel, parseWorld, plantCoin, worldCoin, account, periodOf, PERIODS, ROW };

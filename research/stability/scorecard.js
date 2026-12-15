'use strict';
// Research only (owner, 13.12.2026): «в стратегии больше важен контекст и смысл, в каком режиме рынка и насколько стабильно
// она зарабатывает … общая доходность и стабильность + доходность и стабильность за последний год и последние 3 месяца,
// а также разбиение всей истории на промежутки по 3 месяца».
// Exact frozen recipes on native Bybit candles and funding, hourly execution (the pooled replay of research/top25-exam),
// every strategy alone at 1x with its whole wallet, and the live company portfolio (one wallet, 1/10 per entry, 7x).
// History is split into 3-month blocks counted back from the last complete UTC day, so the newest block is exactly
// «последние 3 месяца» and the newest four are «последний год». Each block carries the market regime (BTC and the
// coin's own move in that block) so the owner sees in which market a strategy earns.
const fs = require('fs'), path = require('path');
const E = require('../../screener/engine.js'), X = require('../../screener/external-models.js');
const H = 3600000, D = 24 * H;
// Pool mode (`--pool PAIR`): every archived recipe of one asset alone at 1x, compact result per recipe, no portfolio.
const argv = process.argv.slice(2), POOL = argv.includes('--pool') ? argv[argv.indexOf('--pool') + 1] : null;
const pos_ = argv.filter((a, i) => a !== '--pool' && argv[i - 1] !== '--pool');
const W = pos_[0] || 'work', OUT = pos_[1] || path.join(W, 'final');
const inv = JSON.parse(fs.readFileSync(path.join(W, 'inventory.json')));
const file = (p, k) => path.join(W, 'native', p.replace(/[/:]/g, '_') + '__' + k + '.json');
const read = (p, k) => JSON.parse(fs.readFileSync(file(p, k)));
const BENCH = inv.benchmark || 'BTC/USDT:USDT';

// ---------- data ----------
const data = [], errors = [], CACHE = new Map();
const cached = (p, k) => { const key = p + '|' + k; if (!CACHE.has(key)) CACHE.set(key, read(p, k)); return CACHE.get(key); };
for (const [pair, cs] of Object.entries(inv.pairs)) {
  if (POOL ? pair !== POOL : pair === BENCH) continue;
  for (const c of POOL ? cs : cs.slice(0, 1)) try {
    const meta = cached(pair, 'meta'), fund = cached(pair, 'funding'), d = cached(pair, c.timeframe), h = cached(pair, '1h');
    const iv = parseInt(c.timeframe) * H;
    if (!meta.coverage[c.timeframe]?.usable || !meta.coverage['1h']?.usable) throw Error('missing timeframe');
    if (!fund.t.length || fund.t[0] > meta.launch + 2 * D || fund.t.at(-1) < meta.end - D) throw Error('funding coverage');
    for (const a of [d, h]) if (a.t.some((_, i) => ![a.o[i], a.h[i], a.l[i], a.c[i], a.v[i]].every(Number.isFinite) || a.l[i] <= 0 ||
      a.h[i] < Math.max(a.o[i], a.c[i]) || a.l[i] > Math.min(a.o[i], a.c[i]))) throw Error('invalid price');
    const base = c.strategy === 'external_frozen' ? X.native : E.getBuiltin(c.strategy);
    if (!base) throw Error('unknown strategy ' + c.strategy);
    const p = E.paramsWithDefaults(base, c.params), sg = E.normalizeSignals(base.signals(d, p, E.ta), d.c.length);
    const atr = E.ta.atr(d.h, d.l, d.c, 14), f = E.prepare(h, fund.t, fund.r, '60').fundBar;
    const first = Math.ceil(Math.max(d.t[500] + iv, h.t[0], fund.t[0]) / D) * D;
    if (!Number.isFinite(first) || first >= meta.end) throw Error('warmup');
    const q = meta.qty || {};
    data.push({pair, c, meta, d, h, iv, sg, atr, f, first, levMax: Math.max(...meta.tiers.map((t) => t[2])),
      qtyStep: +q.qtyStep || 0, minQty: +q.minOrderQty || 0, minNotional: +q.minNotionalValue || 0});
  } catch (e) { errors.push({pair, id: c.id, role: c.role || 'active', error: String(e.message || e)}); }
}
if (!data.length) throw Error('no usable strategy ' + JSON.stringify(errors));
const END = Math.min(...data.map((x) => x.meta.end));
let bench = null;
try { bench = read(BENCH, '1h'); } catch (e) { errors.push({pair: BENCH, error: 'benchmark: ' + e.message}); }

// ---------- one wallet, hourly execution (same rules as research/top25-exam/top9-pooled-replay.js) ----------
// safe: the same position size as the live sizing (1/shares of the wallet × lev), but each entry's leverage lowered
// (margin raised) so the liquidation price lies beyond the stop: 1/lev ≥ 1.25 × stop distance + 1 % maintenance.
function simulate(list, {lev = 1, shares = 1, cm = 1, start, end = END, safe = false, capital = 1000}) {
  const fee = .00055 * cm, maker = .0002 * cm, slip = .0002 * cm;
  let wallet = capital, liqs = 0, cap = 0, skip = 0;
  const pos = new Map(), trades = [], hours = Math.round((end - start) / H);
  const eq = new Float64Array(hours + 1), worst = new Float64Array(hours + 1);
  eq[0] = worst[0] = wallet;
  const close = (x, p, raw, why, ts, isMaker = false) => {
    const px = why === 'liq' ? raw : raw * (1 - (isMaker ? 0 : p.dir * slip)), fx = why === 'liq' ? 0 : p.qty * px * (isMaker ? maker : fee);
    const gross = why === 'liq' ? -p.margin : p.dir * p.qty * (px - p.ep);
    wallet += gross - fx;
    const pnl = gross - fx - p.entryFee + p.fund;
    if (why === 'liq') liqs++;
    trades.push({coin: x.pair, entry: p.et, exit: ts, dir: p.dir, pnl, ret: 100 * pnl / p.base, reason: why, lev: p.lev, dist: p.dist});
    pos.delete(x);
  };
  for (let t = start, j = 0; t < end; t += H, j++) {
    for (const [x, p] of [...pos]) {
      const i = (t - x.h.t[0]) / H; if (i < 0 || i >= x.h.t.length) throw Error('missing active hour ' + x.pair);
      const cost = -p.dir * p.qty * x.h.o[i] * x.f[i]; wallet += cost; p.fund += cost;
      const k = (t - x.d.t[0]) / x.iv - 1;
      if (Number.isInteger(k) && k >= 0 && ((p.dir > 0 ? x.sg.longExit[k] : x.sg.shortExit[k]) ||
        (x.c.exits.hold > 0 && (t - p.et) >= x.c.exits.hold * x.iv))) close(x, p, x.h.o[i], 'signal/time', t, false);
    }
    const baseWallet = Math.max(0, wallet);
    for (const x of list) {
      if (t < x.first || pos.has(x) || wallet <= 0) continue;
      const k = (t - x.d.t[0]) / x.iv - 1, i = (t - x.h.t[0]) / H;
      if (!Number.isInteger(k) || k < 500 || k >= x.d.t.length || !Number.isInteger(i) || i < 0 || i >= x.h.t.length) continue;
      const l = x.sg.longEntry[k], s = x.sg.shortEntry[k]; if (!l === !s) continue;
      const dir = l ? 1 : -1, a = x.atr[k]; if (!(a > 0)) continue;
      const locked = [...pos.values()].reduce((z, p) => z + p.margin, 0);
      let lv = Math.min(lev, x.levMax);
      const avail = Math.max(0, wallet - locked), target = baseWallet / shares, want = target * lv;
      if (safe) {
        const mmrWant = ((x.meta.tiers.find((z) => z[0] >= want) || x.meta.tiers.at(-1))[1]) / 100;
        lv = Math.max(1, Math.min(lv, 1 / (1.25 * x.c.exits.sl * a / x.h.o[i] + mmrWant + .005)));
      }
      let m = Math.min(want / lv, avail / (1 + lv * fee));
      const tiers = x.meta.tiers.filter((z) => z[2] >= lv), maxNotional = Math.max(...tiers.map((z) => z[0]));
      if (!Number.isFinite(maxNotional) || maxNotional <= 0) throw Error('tier missing ' + x.pair);
      if (m * lv > maxNotional) { m = maxNotional / lv; cap++; }
      const raw = x.h.o[i], ep = raw * (1 + dir * slip);
      let qty = m * lv / ep; if (x.qtyStep > 0) qty = Math.floor(qty / x.qtyStep + 1e-9) * x.qtyStep;
      const notional = qty * ep;
      if (!(qty > 0) || qty < x.minQty || notional < x.minNotional) { skip++; continue; }
      m = notional / lv; const tier = tiers.find((z) => z[0] >= notional) || tiers.at(-1), mmr = tier[1] / 100, ef = notional * fee;
      wallet -= ef;
      const sl = ep - dir * x.c.exits.sl * a, tp = x.c.exits.tp > 0 ? ep + dir * x.c.exits.tp * x.c.exits.sl * a : null;
      pos.set(x, {dir, ep, qty, margin: m, base: baseWallet, lev: lv, mmr, entryFee: ef, fund: 0, et: t, sl, tp, dist: x.c.exits.sl * a / ep,
        trail: x.c.exits.tr > 0 ? ep - dir * x.c.exits.tr * a : null, hi: ep, lo: ep});
    }
    for (const [x, p] of [...pos]) {
      const i = (t - x.h.t[0]) / H, o = x.h.o[i], h = x.h.h[i], l = x.h.l[i];
      const stop = p.trail === null ? p.sl : (p.dir > 0 ? Math.max(p.sl, p.trail) : Math.min(p.sl, p.trail));
      const liq = p.ep - p.dir * (p.margin - p.mmr * p.qty * p.ep) / p.qty;
      const adverse = (price, level) => p.dir > 0 ? price <= level : price >= level;
      const favorable = (price, level) => p.dir > 0 ? price >= level : price <= level;
      const bad = p.dir > 0 ? l : h, good = p.dir > 0 ? h : l;
      if (adverse(o, liq)) { close(x, p, o, 'liq', t); continue; }
      if (adverse(o, stop)) { close(x, p, o, 'stop', t); continue; }
      if (p.tp !== null && favorable(o, p.tp)) { close(x, p, o, 'tp', t, true); continue; }
      if ((p.dir > 0 ? liq >= stop : liq <= stop) && adverse(bad, liq)) { close(x, p, liq, 'liq', t + H); continue; }
      if (adverse(bad, stop)) { close(x, p, stop, 'stop', t + H); continue; }
      if (adverse(bad, liq)) { close(x, p, liq, 'liq', t + H); continue; }
      if (p.tp !== null && favorable(good, p.tp)) { close(x, p, p.tp, 'tp', t + H, true); continue; }
      p.hi = Math.max(p.hi, h); p.lo = Math.min(p.lo, l);
      const k = (t + H - x.d.t[0]) / x.iv - 1;
      if (p.trail !== null && Number.isInteger(k) && k >= 0 && Number.isFinite(x.atr[k])) {
        const next = p.dir > 0 ? p.hi - x.c.exits.tr * x.atr[k] : p.lo + x.c.exits.tr * x.atr[k];
        p.trail = p.dir > 0 ? Math.max(p.trail, next) : Math.min(p.trail, next);
      }
    }
    // Mark to market at the hour's close (eq) and at its worst price (worst) for drawdown inside trades.
    let e = wallet, w = wallet;
    for (const [x, p] of pos) {
      const i = (t - x.h.t[0]) / H;
      e += p.dir * p.qty * (x.h.c[i] - p.ep); w += p.dir * p.qty * ((p.dir > 0 ? x.h.l[i] : x.h.h[i]) - p.ep);
    }
    eq[j + 1] = e; worst[j + 1] = Math.min(w, e);
  }
  for (const [x, p] of [...pos]) { const i = (end - H - x.h.t[0]) / H; close(x, p, x.h.c[i], 'end', end, false); }
  eq[hours] = wallet;
  return {start, end, eq, worst, trades, liqs, notionalCaps: cap, skipped: skip};
}

// ---------- windows, blocks, regimes ----------
const r2 = (v) => Math.round(v * 100) / 100;
function addMonths(ts, m) { const d = new Date(ts); d.setUTCMonth(d.getUTCMonth() + m); return d.getTime(); }
function window(sim, a, b) {
  a = Math.max(a, sim.start); b = Math.min(b, sim.end);
  if (b - a < D) return null;
  const ia = Math.round((a - sim.start) / H), ib = Math.round((b - sim.start) / H);
  let peak = sim.eq[ia], dd = 0;
  for (let i = ia; i <= ib; i++) {
    dd = Math.max(dd, peak > 0 ? 1 - sim.worst[i] / peak : 1);
    peak = Math.max(peak, sim.eq[i]);
  }
  const tr = sim.trades.filter((x) => x.exit > a && x.exit <= b);
  let gp = 0, gl = 0, win = 0;
  for (const x of tr) { if (x.pnl > 0) { gp += x.pnl; win++; } else gl -= x.pnl; }
  const ret = sim.eq[ia] > 0 ? 100 * (sim.eq[ib] / sim.eq[ia] - 1) : -100, days = (b - a) / D;
  return {from: new Date(a).toISOString().slice(0, 10), to: new Date(b).toISOString().slice(0, 10), days: r2(days), ret: r2(ret),
    dd: r2(100 * dd), n: tr.length, pf: gl > 0 ? r2(gp / gl) : (gp > 0 ? 99 : null), win: tr.length ? r2(100 * win / tr.length) : null,
    perMonth: r2(tr.length / (days / 30.44)), liqs: tr.filter((x) => x.reason === 'liq').length};
}
function priceRet(series, a, b) {
  if (!series) return null;
  const i = Math.round((a - series.t[0]) / H), j = Math.round((b - series.t[0]) / H) - 1;
  if (i < 0 || j >= series.t.length || j <= i) return null;
  return r2(100 * (series.c[j] / series.o[i] - 1));
}
const regimeOf = (btc) => btc === null ? 'нет данных' : btc > 10 ? 'рост' : btc < -10 ? 'падение' : 'боковик';
function blocks(sim, coin) {
  const out = [];
  for (let k = 0; ; k++) {
    const b = addMonths(END, -3 * k), a = addMonths(END, -3 * (k + 1));
    if (b <= sim.start) break;
    const cover = (b - Math.max(a, sim.start)) / (b - a);
    if (cover < 0.5) break;
    const w = window(sim, a, b); if (!w) break;
    const btc = priceRet(bench, Math.max(a, sim.start), b);
    out.push({...w, partial: cover < 0.999, btc, coin: coin ? priceRet(coin, Math.max(a, sim.start), b) : null, regime: regimeOf(btc)});
  }
  return out.reverse();
}
function tradeRegimes(sim) {
  // Market context of every entry: BTC over the 30 days before the entry.
  const out = {};
  for (const x of sim.trades) {
    const r = priceRet(bench, x.entry - 30 * D, x.entry);
    const k = r === null ? 'нет данных' : r > 5 ? 'рост' : r < -5 ? 'падение' : 'боковик';
    const a = out[k] || (out[k] = {n: 0, gp: 0, gl: 0, sum: 0});
    a.n++; a.sum += x.ret; if (x.pnl > 0) a.gp += x.pnl; else a.gl -= x.pnl;
  }
  for (const a of Object.values(out)) { a.pf = a.gl > 0 ? r2(a.gp / a.gl) : (a.gp > 0 ? 99 : null); a.avg = r2(a.sum / a.n); delete a.gp; delete a.gl; delete a.sum; }
  return out;
}
function curve(sim) {
  const out = [];
  for (let t = sim.start; t <= sim.end; t += D) out.push([t, r2(sim.eq[Math.round((t - sim.start) / H)])]);
  return out;
}
function summary(sim, coin) {
  const full = window(sim, sim.start, sim.end), year = window(sim, addMonths(END, -12), END), q = window(sim, addMonths(END, -3), END);
  const bl = blocks(sim, coin), whole = bl.filter((b) => !b.partial);
  const years = (sim.end - sim.start) / D / 365.25;
  full.cagr = r2(sim.eq.at(-1) > 0 ? 100 * (Math.pow(sim.eq.at(-1) / sim.eq[0], 1 / years) - 1) : -100);
  full.years = r2(years);
  full.calmar = full.dd > 0 ? r2(full.cagr / full.dd) : null;
  full.blocks = whole.length;
  full.positiveBlocks = whole.filter((b) => b.ret > 0).length;
  full.positiveShare = whole.length ? r2(100 * full.positiveBlocks / whole.length) : null;
  full.worstBlock = whole.length ? Math.min(...whole.map((b) => b.ret)) : null;
  full.medianBlock = whole.length ? (() => { const s = whole.map((b) => b.ret).sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; })() : null;
  // Straightness of the log equity curve over days (1 = a perfectly steady climb).
  const ys = [], step = D / H;
  for (let i = 0; i < sim.eq.length; i += step) if (sim.eq[i] > 0) ys.push(Math.log(sim.eq[i]));
  if (ys.length > 10) {
    const n = ys.length, mx = (n - 1) / 2, my = ys.reduce((a, b) => a + b, 0) / n;
    let sxy = 0, sxx = 0, syy = 0; ys.forEach((y, i) => { sxy += (i - mx) * (y - my); sxx += (i - mx) ** 2; syy += (y - my) ** 2; });
    full.r2 = syy > 0 ? r2(sxy * sxy / (sxx * syy) * (sxy > 0 ? 1 : -1)) : null;
  }
  return {full, year, q, blocks: bl};
}
// Plain verdict by the owner's three questions; thresholds fixed before the run (13.12.2026) and shown in the report.
// v2 (13.12, after the first run): green also needs a drawdown limit – DEXE was green with a −41 % quarter.
const RULE = {fullPF: 1.3, positiveShare: 70, yearPF: 1.2, minBlocks: 6, maxDD: 35, worstBlock: -15, version: 2};
function verdict(s) {
  const f = s.full, y = s.year, q = s.q, why = [];
  if (!(f.cagr > 0)) why.push('за всю историю в минусе');
  if (!(y && y.ret > 0)) why.push('последний год в минусе');
  if (f.positiveShare !== null && f.positiveShare < 50) why.push('меньше половины кварталов в плюсе');
  if (why.length) return {level: 'red', text: 'слабая', why};
  if (f.pf !== null && f.pf < RULE.fullPF) why.push('прибыль за всю историю всего в ' + f.pf + ' раза больше убытков');
  if (f.positiveShare !== null && f.positiveShare < RULE.positiveShare) why.push('в плюсе ' + f.positiveBlocks + ' из ' + f.blocks + ' кварталов');
  if (y.pf !== null && y.pf < RULE.yearPF) why.push('слабый последний год');
  if (q && q.ret < 0) why.push('последние 3 месяца в минусе');
  if (f.blocks < RULE.minBlocks) why.push('история короче 1,5 лет — мало кварталов для вывода');
  if (f.dd > RULE.maxDD) why.push('просадка за всю историю ' + f.dd + ' % (больше ' + RULE.maxDD + ' %)');
  if (f.worstBlock !== null && f.worstBlock < RULE.worstBlock) why.push('худший квартал ' + f.worstBlock + ' %');
  return why.length ? {level: 'yellow', text: 'под наблюдением', why} : {level: 'green', text: 'стабильная', why: []};
}

// ---------- run ----------
const role = (x) => x.c.role || 'active';
// 15.12.2026 «Контекст рынка» (research/context/PROTOCOL.md): every strategy's own trades alone at 1x – [entry ms, exit ms,
// direction, return %, reason] – for the context meta-filter test.
const TRADES = {};
const strategies = data.map((x) => {
  const sim = simulate([x], {lev: 1, shares: 1, start: x.first});
  TRADES[x.c.id] = {pair: x.pair, timeframe: x.c.timeframe, role: role(x), strategy: x.c.strategy,
    trades: sim.trades.map((t) => [t.entry, t.exit, t.dir, r2(t.ret), t.reason])};
  const s = summary(sim, x.h);
  const st = simulate([x], {lev: 1, shares: 1, cm: 2, start: x.first});
  return {pair: x.pair, coin: x.pair.split('/')[0], id: x.c.id, role: role(x), name: x.c.name || x.c.strategy, strategy: x.c.strategy,
    timeframe: x.c.timeframe, params: x.c.params, exits: x.c.exits, launch: new Date(x.meta.launch).toISOString().slice(0, 10),
    first: new Date(x.first).toISOString().slice(0, 10), ...s, stress2: {full: window(st, st.start, st.end), year: window(st, addMonths(END, -12), END)},
    regimes: tradeRegimes(sim), verdict: verdict(s), curve: curve(sim),
    // Share of entries whose stop lies beyond the 7x liquidation price (stop distance ≥ 1/7 − 1 % maintenance): at 7x such a
    // trade is liquidated instead of stopped.
    stopBeyondLiq7: sim.trades.length ? r2(100 * sim.trades.filter((t) => t.dist >= 1 / 7 - .01).length / sim.trades.length) : null,
    medianStop: sim.trades.length ? r2(100 * sim.trades.map((t) => t.dist).sort((a, b) => a - b)[Math.floor(sim.trades.length / 2)]) : null};
});
if (POOL) {
  // Compact per-recipe result for the archive ranking (research/stability/pool.py merges the shards).
  const slim = (w) => w && {ret: w.ret, dd: w.dd, n: w.n, pf: w.pf, days: w.days};
  const rows = strategies.map((s) => ({pair: s.pair, coin: s.coin, id: s.id, strategy: s.strategy, timeframe: s.timeframe, params: s.params, exits: s.exits,
    sources: (inv.pairs[s.pair].find((c) => c.id === s.id) || {}).sources?.slice(0, 3), first: s.first,
    full: {...slim(s.full), cagr: s.full.cagr, years: s.full.years, calmar: s.full.calmar, blocks: s.full.blocks, positiveBlocks: s.full.positiveBlocks,
      positiveShare: s.full.positiveShare, worstBlock: s.full.worstBlock, r2: s.full.r2},
    year: slim(s.year), q: slim(s.q), stress2: {full: slim(s.stress2.full), year: slim(s.stress2.year)},
    blocks: s.blocks.map((b) => [b.from, b.ret, b.dd, b.n, b.regime, b.partial ? 1 : 0]), regimes: s.regimes, verdict: s.verdict}));
  fs.mkdirSync(OUT, {recursive: true});
  fs.writeFileSync(path.join(OUT, POOL.split('/')[0] + '.json'), JSON.stringify({pair: POOL, end: new Date(END).toISOString().slice(0, 10), rows, errors}));
  console.log('POOL', POOL, rows.length, 'recipes', rows.filter((r) => r.verdict.level === 'green').length, 'green', errors.length, 'errors');
  process.exit(0);
}
const active = data.filter((x) => role(x) === 'active');
const CAPITAL = inv.portfolio?.capital || 50000;
const port = {};
if (active.length) {
  const first = Math.min(...active.map((x) => x.first));
  const shares = inv.portfolio?.shares || 10, lev = inv.portfolio?.leverage || 7;
  for (const [key, opt] of Object.entries({
    // Since 13.12.2026 (owner's word) the demo lowers an entry's leverage so the liquidation lies beyond the stop.
    live: {lev, shares, safe: true}, live_stress2: {lev, shares, cm: 2, safe: true}, live_1x: {lev: 1, shares},
    even_shares: {lev, shares: active.length, safe: true}, plain7x: {lev, shares}})) {
    const sim = simulate(active, {...opt, start: first, capital: CAPITAL});
    // Fresh replays from the demo deposit for the last year, the last 3 months and every 3-month block: what the owner
    // would have got starting the company with his deposit at that moment (no compounding from earlier years, which at
    // 7x would push positions into the exchange's largest risk tiers).
    const fresh = (a, b) => { const z = simulate(active, {...opt, start: Math.max(a, first), end: b, capital: CAPITAL}); return {...window(z, z.start, z.end), liqs: z.liqs}; };
    const freshBlocks = [];
    for (let k = 0; ; k++) {
      const b = addMonths(END, -3 * k), a = addMonths(END, -3 * (k + 1));
      if (b <= first || (b - Math.max(a, first)) / (b - a) < 0.5) break;
      const w = fresh(a, b), btc = priceRet(bench, Math.max(a, first), b);
      freshBlocks.push({...w, partial: a < first, btc, coin: null, regime: regimeOf(btc), live: active.filter((x) => x.first <= a).length});
    }
    freshBlocks.reverse();
    const whole = freshBlocks.filter((b) => !b.partial);
    const freshOut = {year: fresh(addMonths(END, -12), END), q: fresh(addMonths(END, -3), END), blocks: freshBlocks,
      positiveBlocks: whole.filter((b) => b.ret > 0).length, wholeBlocks: whole.length, worstBlock: whole.length ? Math.min(...whole.map((b) => b.ret)) : null,
      liqs: freshBlocks.reduce((t, b) => t + b.liqs, 0), capital: CAPITAL};
    port[key] = {leverage: opt.lev, shares: opt.shares, costs: opt.cm || 1, safe: !!opt.safe, fresh: freshOut, strategies: active.map((x) => x.pair.split('/')[0]),
      ...summary(sim, null), liqs: sim.liqs, notionalCaps: sim.notionalCaps, curve: key === 'live' || key === 'plain7x' ? curve(sim) : undefined,
      byCoin: Object.fromEntries(active.map((x) => { const tr = sim.trades.filter((t) => t.coin === x.pair);
        return [x.pair.split('/')[0], {n: tr.length, pnl: r2(tr.reduce((a, t) => a + t.pnl, 0)), liqs: tr.filter((t) => t.reason === 'liq').length}]; }))};
  }
}
// Atlas recipes of the roster (45m bars and Atlas' own engine – the hourly replay above cannot run them). They used to be
// left out silently, so the owner's card showed 10 of the 11 strategies that trade. Their whole-history exam
// (research/atlas/exam.json, atlas-exam.yml: Atlas fills, costs and funding, every 3-month block replayed on its own) is put
// next to the others in the same shape and judged by the same verdict; BTC and the regime are added to its blocks here.
// They are not in the portfolio replay above (its share stays unused there) – the card and the report say so.
function atlasRow(a, r, exam) {
  const day = (s) => Date.parse(s + 'T00:00:00Z');
  const bl = (r.blocks || []).map((b) => {
    const btc = priceRet(bench, day(b.from), day(b.to));
    return {from: b.from, to: b.to, ret: b.ret, dd: b.dd, n: b.n, pf: b.pf ?? null, win: b.win ?? null, partial: !!b.partial, btc,
      coin: b.coin ?? null, regime: regimeOf(btc)};
  });
  const whole = bl.filter((b) => !b.partial);
  const full = {...r.full, cagr: r.cagr, years: r2(r.years), blocks: whole.length, positiveBlocks: whole.filter((b) => b.ret > 0).length};
  full.positiveShare = whole.length ? r2(100 * full.positiveBlocks / whole.length) : null;
  full.worstBlock = whole.length ? Math.min(...whole.map((b) => b.ret)) : null;
  const s = {full, year: r.year || null, q: r.q || null, blocks: bl};
  return {pair: a.pair, coin: a.pair.split('/')[0], id: a.id, role: a.role || 'active', source: 'atlas', name: a.name || r.name,
    strategy: a.strategy || null, timeframe: a.frame || '45m', atlas_id: r.id, first: r.from, launch: r.from, ...s,
    stress2: {full: r.stress || null, year: null}, verdict: verdict(s), atlas_verdict: {level: r.verdict, why: r.reasons || []},
    exam_end: exam.end || null, engine: exam.engine || null, params: r.config || null};
}
const atlas = [];
if (!POOL && inv.atlas?.length) {
  let exam = null;
  try { exam = JSON.parse(fs.readFileSync(process.env.ATLAS_EXAM || path.join(__dirname, '..', 'atlas', 'exam.json'))); }
  catch (e) { for (const a of inv.atlas) errors.push({pair: a.pair, id: a.id, role: a.role || 'active', error: 'Atlas exam: ' + (e.message || e)}); }
  for (const a of exam ? inv.atlas : []) {
    const r = (exam.results || []).find((z) => z.id === a.atlas_id);
    if (!r) { errors.push({pair: a.pair, id: a.id, role: a.role || 'active', error: 'no Atlas exam result for ' + a.atlas_id}); continue; }
    atlas.push(atlasRow(a, r, exam));
  }
}
const order = {green: 0, yellow: 1, red: 2};
strategies.sort((a, b) => (a.role === b.role ? 0 : a.role === 'active' ? -1 : 1) || order[a.verdict.level] - order[b.verdict.level] || b.full.cagr - a.full.cagr);
const out = {generated: new Date().toISOString(), end: new Date(END).toISOString().slice(0, 10), rule: RULE,
  method: 'Exact frozen recipes, native Bybit candles and funding, hourly execution, fees 0.055 % taker / 0.02 % maker and 0.02 % slippage per side; every strategy alone at 1x with its whole wallet; the portfolio in one wallet with the live sizing. 3-month blocks counted back from the last complete UTC day; regime = BTC move in the block (> +10 % рост, < −10 % падение, otherwise боковик); trade context = BTC move over the 30 days before the entry.',
  source_revision: inv.source_revision || null, run_id: process.env.GITHUB_RUN_ID || null,
  btc: bench ? (() => { const out = []; for (let k = 0; k < 16; k++) { const b = addMonths(END, -3 * k), a = addMonths(END, -3 * (k + 1)); const r = priceRet(bench, a, b); if (r === null) break; out.push({from: new Date(a).toISOString().slice(0, 10), to: new Date(b).toISOString().slice(0, 10), ret: r, regime: regimeOf(r)}); } return out.reverse(); })() : [],
  strategies, atlas, portfolio: port, errors};
fs.mkdirSync(OUT, {recursive: true});
fs.writeFileSync(path.join(OUT, 'scorecard.json'), JSON.stringify(out));
fs.writeFileSync(path.join(OUT, 'trades.json'), JSON.stringify({end: out.end, generated: out.generated, strategies: TRADES}));
for (const s of strategies) console.log('STRATEGY', s.coin, s.role, s.timeframe, s.verdict.text, JSON.stringify({full: {cagr: s.full.cagr, dd: s.full.dd, pf: s.full.pf, pos: s.full.positiveBlocks + '/' + s.full.blocks}, year: s.year && {ret: s.year.ret, dd: s.year.dd, n: s.year.n}, q: s.q && {ret: s.q.ret, n: s.q.n}}));
for (const s of atlas) console.log('ATLAS', s.coin, s.role, s.timeframe, s.verdict.text, JSON.stringify({full: {cagr: s.full.cagr, dd: s.full.dd, pf: s.full.pf, pos: s.full.positiveBlocks + '/' + s.full.blocks}}));
for (const [k, p] of Object.entries(port)) console.log('PORTFOLIO', k, JSON.stringify({full: {ret: p.full.ret, cagr: p.full.cagr, dd: p.full.dd, liqs: p.liqs},
  fresh: {year: {ret: p.fresh.year.ret, dd: p.fresh.year.dd, liqs: p.fresh.year.liqs}, q: {ret: p.fresh.q.ret, dd: p.fresh.q.dd}, pos: p.fresh.positiveBlocks + '/' + p.fresh.wholeBlocks, worst: p.fresh.worstBlock, liqs: p.fresh.liqs}}));
if (errors.length) console.log('ERRORS', JSON.stringify(errors));

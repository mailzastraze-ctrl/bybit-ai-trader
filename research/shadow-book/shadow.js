'use strict';
// Research only – the shadow book (owner, 13.12.2026: «хотя бы лучшие 50 конфигураций стратегий … должны постоянно
// делаться виртуально»). Every frozen recipe of research/shadow-book/book.json trades virtually from its own freeze hour
// on native Bybit candles and funding with the hourly execution of research/stability/scorecard.js (copied verbatim
// below: the same fills, fees 0.055 % taker / 0.02 % maker, 0.02 % slippage, stops, targets, trails, funding):
// alone at 1x with its whole wallet, and each group as one wallet with equal shares at 1x. Open positions are valued at
// the last closed hour. Record now, judge later: nothing is selected or admitted here.
// 14.12.2026: every group carries BTC's price change over the same hours (`btc`, as the stability scorecard's blocks), and
// PF and the share of winners count closed trades only (an open position is in the return, not in PF: one open winner
// showed «PF 99» with no closed trade).
const fs = require('fs'), path = require('path');
const E = require('../../screener/engine.js'), X = require('../../screener/external-models.js');
const H = 3600000, D = 24 * H;
const argv = process.argv.slice(2), POOL = 'ALL';
const W = argv[0] || 'work', OUT = argv[1] || path.join(W, 'final');
const inv = JSON.parse(fs.readFileSync(path.join(W, 'inventory.json')));
const file = (p, k) => path.join(W, 'native', p.replace(/[/:]/g, '_') + '__' + k + '.json');
const read = (p, k) => JSON.parse(fs.readFileSync(file(p, k)));
const BENCH = inv.benchmark || 'BTC/USDT:USDT';

// ---------- data ----------
const data = [], errors = [], CACHE = new Map();
const cached = (p, k) => { const key = p + '|' + k; if (!CACHE.has(key)) CACHE.set(key, read(p, k)); return CACHE.get(key); };
for (const [pair, cs] of Object.entries(inv.pairs)) {
  for (const c of cs) try {
    if (c.strategy === 'benchmark') continue;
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
  } catch (e) { errors.push({pair, id: c.id, error: String(e.message || e)}); }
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

// ---------- forward record ----------
const r2 = (v) => Math.round(v * 100) / 100;
const hourOf = (iso) => Math.ceil(Date.parse(iso) / H) * H;
function stats(sim) {
  let peak = sim.eq[0], dd = 0;
  for (let i = 0; i < sim.eq.length; i++) { dd = Math.max(dd, peak > 0 ? 1 - sim.worst[i] / peak : 1); peak = Math.max(peak, sim.eq[i]); }
  const closed = sim.trades.filter((x) => x.reason !== 'end');
  let gp = 0, gl = 0, win = 0;
  for (const x of closed) { if (x.pnl > 0) { gp += x.pnl; win++; } else gl -= x.pnl; }
  return {ret: r2(100 * (sim.eq.at(-1) / sim.eq[0] - 1)), dd: r2(100 * dd), n: closed.length, open: sim.trades.length - closed.length,
    pf: gl > 0 ? r2(gp / gl) : (gp > 0 ? 99 : null), win: closed.length ? r2(100 * win / closed.length) : null,
    hours: sim.eq.length - 1};
}
// BTC's price change from the open of hour `a` to the close of the hour before `b` (research/stability/scorecard.js).
function priceRet(series, a, b) {
  if (!series) return null;
  const i = Math.round((a - series.t[0]) / H), j = Math.round((b - series.t[0]) / H) - 1;
  if (i < 0 || j >= series.t.length || j <= i) return null;
  return r2(100 * (series.c[j] / series.o[i] - 1));
}
function daily(sim) {
  const out = [];
  for (let t = sim.start; t <= sim.end; t += D) out.push([t, r2(100 * (sim.eq[Math.round((t - sim.start) / H)] / sim.eq[0] - 1))]);
  return out;
}
const byId = new Map(data.map((x) => [x.c.id + '|' + x.pair, x]));
const strategies = [], groups = {};
for (const [pair, cs] of Object.entries(inv.pairs)) for (const c of cs) {
  if (c.strategy === 'benchmark') continue;
  const x = byId.get(c.id + '|' + pair), start = hourOf(c.frozen);
  const row = {id: c.id, pair, coin: pair.split('/')[0], group: c.group, rank: c.rank, strategy: c.strategy, timeframe: c.timeframe,
    params: c.params, exits: c.exits, frozen: c.frozen, evidence: c.evidence || {}};
  if (!x) { row.error = (errors.find((e) => e.id === c.id && e.pair === pair) || {}).error || 'no data'; strategies.push(row); continue; }
  if (END <= start + H) { row.fwd = {ret: 0, dd: 0, n: 0, open: 0, pf: null, win: null, hours: 0}; strategies.push(row); continue; }
  const sim = simulate([{...x, first: Math.max(x.first, start)}], {start, end: END, capital: 1000});
  row.fwd = stats(sim);
  row.trades = sim.trades.slice(-12).map((t) => [t.entry, t.exit, t.dir, r2(t.ret), t.reason]);
  strategies.push(row);
}
for (const g of [...new Set(strategies.map((s) => s.group))].sort()) {
  const members = strategies.filter((s) => s.group === g);
  const list = members.map((s) => byId.get(s.id + '|' + s.pair)).filter(Boolean);
  const start = Math.max(...members.map((s) => hourOf(s.frozen)));
  const out = {members: members.length, usable: list.length, from: new Date(start).toISOString()};
  if (list.length && END > start + H) {
    const sim = simulate(list.map((x) => ({...x, first: Math.max(x.first, start)})), {start, end: END, shares: list.length, capital: 10000});
    Object.assign(out, stats(sim), {daily: daily(sim), btc: priceRet(bench, start, END)});
  }
  groups[g] = out;
}
const out = {generated: new Date().toISOString(), end: new Date(END).toISOString(), created: inv.created, benchmark: BENCH,
  method: 'Frozen recipes, native Bybit candles and funding, hourly execution of research/stability/scorecard.js; each alone at 1x from its freeze hour; each group one wallet, equal shares, 1x; open positions valued at the last closed hour.',
  groups, strategies, errors};
fs.mkdirSync(OUT, {recursive: true});
fs.writeFileSync(path.join(OUT, 'state.json'), JSON.stringify(out));
for (const [g, s] of Object.entries(groups)) console.log('GROUP', g, JSON.stringify({...s, daily: undefined}));
console.log('STRATEGIES', strategies.length, 'errors', errors.length);

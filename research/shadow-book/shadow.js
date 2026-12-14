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
// 15.12.2026 «Конвейер» (owner: «Сделай все эти доработки»; docs/PIPELINE.md): group D is the whole pool, frozen in
// batches (the queue). It is replayed coin by coin (only the A/B/C wallets keep their candles), summed up instead of one
// wallet (thousands of equal shares would fall under Bybit's minimum order), and every recipe gets a pipeline status by a
// rule fixed before the record (RULE): «в тени» → «выдвинут» / «отсеян»; recipes without a history rule are the control
// group. The self-check compares the classes month by month and the nominees with the control group after nomination.
const fs = require('fs'), path = require('path');
const E = require('../../screener/engine.js'), X = require('../../screener/external-models.js');
const H = 3600000, D = 24 * H;
const argv = process.argv.slice(2);
const W = argv[0] || 'work', OUT = argv[1] || path.join(W, 'final');
const inv = JSON.parse(fs.readFileSync(path.join(W, 'inventory.json')));
const file = (p, k) => path.join(W, 'native', p.replace(/[/:]/g, '_') + '__' + k + '.json');
const read = (p, k) => JSON.parse(fs.readFileSync(file(p, k)));
const BENCH = inv.benchmark || 'BTC/USDT:USDT';
const WALLET = new Set(['A', 'B', 'C']);   // groups that also trade as one wallet with equal shares
// The nomination rule, fixed 15.12.2026 before any record of group D (docs/PIPELINE.md). A recipe with a history rule is
// nominated once it has ≥ minTrades closed forward trades, a positive forward return, PF ≥ max(minPf, pfShare × its
// history PF), a forward drawdown ≤ ddMult × its history drawdown and steady trades: the mean closed trade ≥ minT of its
// standard error (15.12, measured on 1 650 random-walk recipes: without it 23 % of the judged ones passed, with 1.5 – 2 %).
// `inv.rule` exists for the tests only.
const RULE = Object.assign({minTrades: 10, minPf: 1.2, pfShare: 0.5, ddMult: 1.5, minT: 1.5, afterDays: 30}, inv.rule || {});

// ---------- data ----------
const errors = [], CACHE = new Map(), VALID = new Map();
const cached = (p, k) => { const key = p + '|' + k; if (!CACHE.has(key)) CACHE.set(key, read(p, k)); return CACHE.get(key); };
function checked(p, k) {
  const key = p + '|' + k;
  if (!VALID.has(key)) {
    const a = cached(p, k);
    VALID.set(key, !a.t.some((_, i) => ![a.o[i], a.h[i], a.l[i], a.c[i], a.v[i]].every(Number.isFinite) || a.l[i] <= 0 ||
      a.h[i] < Math.max(a.o[i], a.c[i]) || a.l[i] > Math.min(a.o[i], a.c[i])));
  }
  if (!VALID.get(key)) throw Error('invalid price');
  return cached(p, k);
}
function prep(pair, c) {
  const meta = cached(pair, 'meta'), fund = cached(pair, 'funding'), iv = parseInt(c.timeframe) * H;
  if (!meta.coverage[c.timeframe]?.usable || !meta.coverage['1h']?.usable) throw Error('missing timeframe');
  if (!fund.t.length || fund.t[0] > meta.launch + 2 * D || fund.t.at(-1) < meta.end - D) throw Error('funding coverage');
  const d = checked(pair, c.timeframe), h = checked(pair, '1h');
  const base = c.strategy === 'external_frozen' ? X.native : E.getBuiltin(c.strategy);
  if (!base) throw Error('unknown strategy ' + c.strategy);
  const p = E.paramsWithDefaults(base, c.params), sg = E.normalizeSignals(base.signals(d, p, E.ta), d.c.length);
  const atr = E.ta.atr(d.h, d.l, d.c, 14), f = E.prepare(h, fund.t, fund.r, '60').fundBar;
  const first = Math.ceil(Math.max(d.t[500] + iv, h.t[0], fund.t[0]) / D) * D;
  if (!Number.isFinite(first) || first >= meta.end) throw Error('warmup');
  const q = meta.qty || {};
  return {pair, c, meta, d, h, iv, sg, atr, f, first, levMax: Math.max(...meta.tiers.map((t) => t[2])),
    qtyStep: +q.qtyStep || 0, minQty: +q.minOrderQty || 0, minNotional: +q.minNotionalValue || 0};
}
// the record's end: the last complete hour every coin's data reaches (all shards download to the same UTC midnight)
let END = Infinity;
for (const [pair, cs] of Object.entries(inv.pairs)) {
  if (cs.every((c) => c.strategy === 'benchmark')) continue;
  try { END = Math.min(END, read(pair, 'meta').end); } catch (e) { /* named per recipe below */ }
}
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

// ---------- forward record: helpers ----------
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

// ---------- the pipeline (docs/PIPELINE.md) ----------
const ZERO = {ret: 0, dd: 0, n: 0, open: 0, pf: null, win: null, hours: 0};
const ruleOf = (row) => {
  const e = row.evidence || {};
  if (row.group === 'A') return 'вся история';
  if (row.group === 'B') return 'последний год';
  if (row.group !== 'D') return null;   // C trades on demo already: its status is «в составе»
  return e.candidate && e.blend ? 'критерии владельца + смесь' : e.candidate ? 'критерии владельца' : e.blend ? 'смесь' : null;
};
// Walk the closed trades in time: the first exit after which the rule holds is the nomination hour (deterministic – the
// same candles give the same hour on every run). The status is the rule on the whole record now.
function judge(row, sim) {
  const e = row.evidence || {}, f = row.fwd, rule = ruleOf(row);
  const needPf = Math.max(RULE.minPf, RULE.pfShare * (+e.pf || 0)), maxDd = e.dd > 0 ? RULE.ddMult * e.dd : null;
  const closed = sim.trades.filter((t) => t.reason !== 'end').sort((a, b) => a.exit - b.exit);
  let gp = 0, gl = 0, peak = sim.eq[0], dd = 0, j = 0, at = null, s1 = 0, s2 = 0, tNow = 0;
  const tOf = (n) => { if (n < 2) return 0; const m = s1 / n, v = (s2 - n * m * m) / (n - 1); return v > 0 ? m / Math.sqrt(v / n) : (m > 0 ? 99 : 0); };
  for (let k = 0; k < closed.length; k++) {
    const t = closed[k], upto = Math.min(sim.eq.length - 1, Math.max(0, Math.round((t.exit - sim.start) / H)));
    for (; j <= upto; j++) { dd = Math.max(dd, peak > 0 ? 1 - sim.worst[j] / peak : 1); peak = Math.max(peak, sim.eq[j]); }
    if (t.pnl > 0) gp += t.pnl; else gl -= t.pnl;
    s1 += t.ret; s2 += t.ret * t.ret; tNow = tOf(k + 1);
    const pf = gl > 0 ? gp / gl : (gp > 0 ? 99 : 0), ret = 100 * (sim.eq[upto] / sim.eq[0] - 1);
    if (at === null && k + 1 >= RULE.minTrades && ret > 0 && pf >= needPf && tNow >= RULE.minT &&
      (maxDd === null || 100 * dd <= maxDd)) at = t.exit;
  }
  const pass = f.n >= RULE.minTrades && f.ret > 0 && (f.pf ?? 0) >= needPf && tNow >= RULE.minT && (maxDd === null || f.dd <= maxDd);
  row.t = r2(tNow);
  row.rule = rule;
  row.need = {pf: r2(needPf), dd: maxDd === null ? null : r2(maxDd)};
  row.status = row.group === 'C' ? 'в составе' : !rule ? (pass ? 'контроль: прошёл бы по тени' : 'контроль')
    : f.n < RULE.minTrades ? 'в тени' : pass ? 'выдвинут' : 'отсеян';
  if (at !== null) row[rule ? 'nominated' : 'forward_only'] = new Date(at).toISOString();
  return {gp: closed.reduce((z, t) => z + Math.max(0, t.ret), 0), gl: closed.reduce((z, t) => z - Math.min(0, t.ret), 0),
    wins: closed.filter((t) => t.pnl > 0).length};
}
// the recipe's equity at every UTC midnight of its record (start = 1000)
function days(sim) {
  const d0 = Math.ceil(sim.start / D) * D, v = [];
  for (let t = d0; t <= sim.end; t += D) v.push(sim.eq[Math.round((t - sim.start) / H)]);
  return {d0, v: Float64Array.from(v), start: sim.start};
}
const eqAt = (s, t) => { const i = Math.round((t - s.d0) / D); return i >= 0 && i < s.v.length ? s.v[i] : null; };
const classOf = (row) => row.group === 'D' ? (row.rule ? 'D+' : 'D−') : row.group;
const CLASS = {A: 'A: вся история', B: 'B: последний год', C: 'C: состав демо', 'D+': 'D: кандидаты по истории', 'D−': 'D: контроль'};

// ---------- forward record, coin by coin ----------
const strategies = [], wallet = new Map(), series = new Map(), pooled = new Map();
let usable = 0;
for (const [pair, cs] of Object.entries(inv.pairs)) {
  for (const c of cs) {
    if (c.strategy === 'benchmark') continue;
    const start = hourOf(c.frozen), key = c.id + '|' + pair;
    const row = {id: c.id, pair, coin: pair.split('/')[0], group: c.group, rank: c.rank, strategy: c.strategy, timeframe: c.timeframe,
      params: c.params, exits: c.exits, frozen: c.frozen, evidence: c.evidence || {}};
    let x;
    try { x = prep(pair, c); } catch (e) {
      errors.push({pair, id: c.id, error: String(e.message || e)});
      row.error = String(e.message || e) || 'no data'; strategies.push(row); continue;
    }
    usable++;
    if (WALLET.has(c.group)) wallet.set(key, x);
    if (END <= start + H) { row.fwd = {...ZERO}; row.rule = ruleOf(row); row.status = row.group === 'C' ? 'в составе' : row.rule ? 'в тени' : 'контроль'; strategies.push(row); continue; }
    const sim = simulate([{...x, first: Math.max(x.first, start)}], {start, end: END, capital: 1000});
    row.fwd = stats(sim);
    row.trades = sim.trades.slice(c.group === 'D' ? -6 : -12).map((t) => [t.entry, t.exit, t.dir, r2(t.ret), t.reason]);
    pooled.set(key, judge(row, sim));
    series.set(key, days(sim));
    strategies.push(row);
  }
  // free this coin's candles: only the wallet groups' recipes keep references to theirs
  for (const k of [...CACHE.keys()]) if (k.startsWith(pair + '|')) CACHE.delete(k);
}
if (!usable) throw Error('no usable strategy ' + JSON.stringify(errors.slice(0, 20)));

// ---------- groups ----------
function sum(rows) {
  const live = rows.filter((r) => r.fwd && r.fwd.hours > 0), traded = live.filter((r) => r.fwd.n + r.fwd.open > 0);
  const rets = live.map((r) => r.fwd.ret).sort((a, b) => a - b);
  let gp = 0, gl = 0, wins = 0, n = 0, open = 0;
  for (const r of live) {
    const p = pooled.get(r.id + '|' + r.pair) || {gp: 0, gl: 0, wins: 0};
    gp += p.gp; gl += p.gl; wins += p.wins; n += r.fwd.n; open += r.fwd.open;
  }
  return {members: rows.length, usable: rows.filter((r) => !r.error).length, live: live.length, traded: traded.length,
    mean: rets.length ? r2(rets.reduce((a, b) => a + b, 0) / rets.length) : null, median: rets.length ? rets[rets.length >> 1] : null,
    positive: traded.length ? r2(100 * traded.filter((r) => r.fwd.ret > 0).length / traded.length) : null,
    n, open, pf: gl > 0 ? r2(gp / gl) : (gp > 0 ? 99 : null), win: n ? r2(100 * wins / n) : null};
}
// the equal-weight average of every member's return from its own freeze hour, at each midnight (the D tile's line)
function meanDaily(rows) {
  const ss = rows.map((r) => series.get(r.id + '|' + r.pair)).filter(Boolean);
  if (!ss.length) return [];
  const out = [];
  for (let t = Math.min(...ss.map((s) => s.d0)); t <= END; t += D) {
    const v = ss.map((s) => eqAt(s, t)).filter((x) => x !== null);
    if (v.length) out.push([t, r2(100 * (v.reduce((a, b) => a + b / 1000, 0) / v.length - 1))]);
  }
  return out;
}
const groups = {};
for (const g of [...new Set(strategies.map((s) => s.group))].sort()) {
  const members = strategies.filter((s) => s.group === g);
  if (WALLET.has(g)) {
    const list = members.map((s) => wallet.get(s.id + '|' + s.pair)).filter(Boolean);
    const start = Math.max(...members.map((s) => hourOf(s.frozen)));
    const out = {members: members.length, usable: list.length, from: new Date(start).toISOString()};
    if (list.length && END > start + H) {
      const sim = simulate(list.map((x) => ({...x, first: Math.max(x.first, start)})), {start, end: END, shares: list.length, capital: 10000});
      Object.assign(out, stats(sim), {daily: daily(sim), btc: priceRet(bench, start, END)});
    }
    groups[g] = out;
    continue;
  }
  const from = Math.min(...members.map((s) => hourOf(s.frozen)));
  const cand = members.filter((s) => s.rule), ctrl = members.filter((s) => !s.rule);
  groups[g] = {kind: 'pool', from: new Date(from).toISOString(), batches: new Set(members.map((s) => s.frozen)).size,
    ...sum(members), daily: meanDaily(members), btc: priceRet(bench, from, END),
    candidates: {...sum(cand), daily: meanDaily(cand)}, control: {...sum(ctrl), daily: meanDaily(ctrl)}};
}

// ---------- self-check (docs/PIPELINE.md): which rule earns forward, and do the nominees beat the control group ----------
const monthStart = (t) => { const d = new Date(t); return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1); };
const nextMonth = (t) => { const d = new Date(t); return Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1); };
const monthly = [];
const firstDay = Math.min(...[...series.values()].map((s) => s.d0));
if (Number.isFinite(firstDay)) for (let m = monthStart(firstDay); m < END; m = nextMonth(m)) {
  const a0 = m, b0 = Math.min(nextMonth(m), Math.floor(END / D) * D), cls = {};
  for (const r of strategies) {
    const s = series.get(r.id + '|' + r.pair);
    if (!s) continue;
    const a = Math.max(a0, s.d0), b = b0;
    if (b - a < 7 * D) continue;   // at least a week inside the month
    const ea = eqAt(s, a), eb = eqAt(s, b);
    if (ea === null || eb === null || !(ea > 0)) continue;
    const k = classOf(r), z = cls[k] || (cls[k] = {n: 0, sum: 0, pos: 0, traded: 0});
    const ret = 100 * (eb / ea - 1);
    z.n++; z.sum += ret; if (ret > 0) z.pos++; if (Math.abs(ret) > 1e-9) z.traded++;
  }
  const out = {};
  for (const [k, z] of Object.entries(cls)) out[k] = {n: z.n, mean: r2(z.sum / z.n), positive: z.traded ? r2(100 * z.pos / z.traded) : null, traded: z.traded};
  if (Object.keys(out).length) monthly.push({month: new Date(m).toISOString().slice(0, 7), from: new Date(Math.max(a0, firstDay)).toISOString(), to: new Date(b0).toISOString(), classes: out});
}
// after nomination: each nominee's next `afterDays` days against the control group over the very same days
function after(field) {
  const ctrl = strategies.filter((r) => r.group === 'D' && !r.rule).map((r) => series.get(r.id + '|' + r.pair)).filter(Boolean);
  const res = [];
  for (const r of strategies) {
    if (!r[field]) continue;
    const s = series.get(r.id + '|' + r.pair), a = Math.ceil(Date.parse(r[field]) / D) * D, b = a + RULE.afterDays * D;
    if (!s || b > END) continue;
    const ea = eqAt(s, a), eb = eqAt(s, b);
    if (ea === null || eb === null) continue;
    const base = ctrl.map((c) => [eqAt(c, a), eqAt(c, b)]).filter(([x, y]) => x > 0 && y !== null).map(([x, y]) => 100 * (y / x - 1));
    res.push({ret: 100 * (eb / ea - 1), base: base.length ? base.reduce((p, q) => p + q, 0) / base.length : null});
  }
  if (!res.length) return {n: 0};
  const withBase = res.filter((x) => x.base !== null);
  return {n: res.length, mean: r2(res.reduce((p, q) => p + q.ret, 0) / res.length), positive: r2(100 * res.filter((x) => x.ret > 0).length / res.length),
    control: withBase.length ? r2(withBase.reduce((p, q) => p + q.base, 0) / withBase.length) : null,
    beat: withBase.length ? r2(100 * withBase.filter((x) => x.ret > x.base).length / withBase.length) : null};
}
const count = {};
for (const r of strategies) if (r.status) count[r.status] = (count[r.status] || 0) + 1;
const pipeline = {rule: RULE, counts: count, classes: CLASS, monthly, after: after('nominated'), forward_only: after('forward_only'),
  nominated: strategies.filter((r) => r.status === 'выдвинут').sort((a, b) => Date.parse(a.nominated || 0) - Date.parse(b.nominated || 0))
    .map((r) => r.id + '|' + r.pair)};

const out = {generated: new Date().toISOString(), end: new Date(END).toISOString(), created: inv.created, benchmark: BENCH,
  method: 'Frozen recipes, native Bybit candles and funding, hourly execution of research/stability/scorecard.js; each alone at 1x from its freeze hour; groups A–C one wallet, equal shares, 1x; group D summed over its recipes; open positions valued at the last closed hour.',
  groups, pipeline, strategies, errors};
fs.mkdirSync(OUT, {recursive: true});
fs.writeFileSync(path.join(OUT, 'state.json'), JSON.stringify(out));
for (const [g, s] of Object.entries(groups)) console.log('GROUP', g, JSON.stringify({...s, daily: undefined, candidates: undefined, control: undefined}));
console.log('PIPELINE', JSON.stringify(count), 'after', JSON.stringify(pipeline.after));
console.log('STRATEGIES', strategies.length, 'errors', errors.length);

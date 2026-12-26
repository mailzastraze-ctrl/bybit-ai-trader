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
const {live} = require('./quality/screen');
const {ablate} = require('./quality/ablation');
const H = 3600000, D = 24 * H;
const interval = tf => /^\d+m$/.test(tf) ? parseInt(tf)*60000 : /^\d+h$/.test(tf) ? parseInt(tf)*H : /^\d+d$/.test(tf) ? parseInt(tf)*D : NaN;
const argv = process.argv.slice(2);
const W = argv[0] || 'work', OUT = argv[1] || path.join(W, 'final');
const inv = JSON.parse(fs.readFileSync(path.join(W, 'inventory.json')));
const file = (p, k) => path.join(W, 'native', p.replace(/[/:]/g, '_') + '__' + k + '.json');
const read = (p, k) => JSON.parse(fs.readFileSync(file(p, k)));
const BENCH = inv.benchmark || 'BTC/USDT:USDT';
const retirement = pair => {
  const d = inv.delistings?.[pair];
  return d && Number.isSafeInteger(d.end) && d.end <= inv.end ? d : null;
};
// Keep the last valid record when a data shard fails; never treat it as a current nomination.
// Frozen-entry identity must match publish.py (IDs may be shared across A/C).
const entryKey = (r, pair = r.pair) => JSON.stringify([r.id, pair, r.group, r.rank]);
const previous = new Map();
const archivePath = path.join(__dirname, 'archive.json');
const priorPath = fs.existsSync(archivePath) ? archivePath : path.join(__dirname, 'state.json');
if (fs.existsSync(priorPath)) {
  const prior = JSON.parse(fs.readFileSync(priorPath));
  for (const r of prior.strategies || []) previous.set(entryKey(r), {row:r, end:prior.end});
}
function retain(row, key) {
  const old = previous.get(key); if (!old) return;
  const r = old.row;
  if (r.last_good) row.last_good = r.last_good;
  else if (r.fwd) row.last_good = {end:r.through || old.end, fwd:r.fwd, trades:r.trades || [], trade_history:r.trade_history || [],
    equity_curve:r.equity_curve, status:r.status, nominated:r.nominated};
}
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
    const step = interval(k);
    VALID.set(key, Number.isFinite(step) && a.t.length > 0 && a.t[0] % step === 0 && ['o','h','l','c','v'].every(f => a[f]?.length === a.t.length) && !a.t.some((t, i) => !Number.isSafeInteger(t) || (i > 0 && t-a.t[i-1] !== step) || ![a.o[i], a.h[i], a.l[i], a.c[i], a.v[i]].every(Number.isFinite) || a.v[i] < 0 || a.l[i] <= 0 ||
      a.h[i] < Math.max(a.o[i], a.c[i]) || a.l[i] > Math.min(a.o[i], a.c[i])));
  }
  if (!VALID.get(key)) throw Error('invalid price');
  return cached(p, k);
}
function prep(pair, c, nativeSignals = null) {
  const meta = cached(pair, 'meta'), fund = cached(pair, 'funding'), iv = interval(c.timeframe);
  const atlas = c.strategy === 'atlas_frozen', step = atlas ? 900000 : H, executionTf = atlas ? '15m' : '1h';
  if (!Number.isFinite(iv) || !Number.isSafeInteger(meta.end) || meta.end % H !== 0) throw Error('invalid timeframe/end');
  const terminal = retirement(pair);
  const expected = terminal?.end ?? inv.end;
  if (expected !== undefined && meta.end !== expected) throw Error('stale data: endpoint differs from inventory');
  if (terminal && (meta.terminal?.end !== terminal.end || meta.terminal?.source !== terminal.source))
    throw Error('terminal archive metadata mismatch');
  if (!meta.coverage[c.timeframe]?.usable || !meta.coverage[executionTf]?.usable) throw Error('missing timeframe: ' + (meta.coverage[c.timeframe]?.error || meta.coverage[executionTf]?.error || c.timeframe));
  if (!fund.t.length || fund.t[0] > meta.launch + 2 * D || fund.t.at(-1) < meta.end - D) throw Error('funding coverage');
  const d = checked(pair, c.timeframe), h = checked(pair, executionTf);
  if (h.t.at(-1) + step !== meta.end || d.t.at(-1) + iv !== Math.floor(meta.end / iv)*iv) throw Error('incomplete candle endpoint');
  if (fund.r.length !== fund.t.length || fund.t.some((t,i) => !Number.isSafeInteger(t) || !Number.isFinite(fund.r[i]) || (i && (t <= fund.t[i-1] || t-fund.t[i-1] > D)))) throw Error('invalid funding series');
  let sg, atr;
  if (atlas) {
    const a = cached(pair, c.id + '-atlas');
    if (a.t.length !== d.t.length || a.sig.length !== d.t.length || a.atr.length !== d.t.length ||
        a.t.some((t,i) => t !== d.t[i]) || ![1,-1].includes(a.side)) throw Error('Atlas signal data mismatch');
    sg = {longEntry:a.sig.map(v=>v && a.side===1),shortEntry:a.sig.map(v=>v && a.side===-1),
      longExit:new Uint8Array(d.t.length),shortExit:new Uint8Array(d.t.length)};
    atr = a.atr.map(v => v === null ? NaN : v);
  } else if (nativeSignals) {
    sg = E.normalizeSignals(nativeSignals(d, iv), d.c.length);
    atr = E.ta.atr(d.h, d.l, d.c, 14);
  } else {
    const base = c.strategy === 'external_frozen' ? X.native : E.getBuiltin(c.strategy);
    if (!base) throw Error('unknown strategy ' + c.strategy);
    const p = E.paramsWithDefaults(base, c.params);
    sg = E.normalizeSignals(base.signals(d, p, E.ta), d.c.length);
    atr = E.ta.atr(d.h, d.l, d.c, 14);
  }
  const f = E.prepare(h, fund.t, fund.r, String(step/60000)).fundBar;
  const first = Math.ceil(Math.max(d.t[500] + iv, h.t[0], fund.t[0]) / step) * step;
  if (!Number.isFinite(first) || first >= meta.end) throw Error('warmup');
  const q = meta.qty || {};
  return {pair, c, meta, d, h, iv, sg, atr, f, first, step, levMax: Math.max(...meta.tiers.map((t) => t[2])),
    qtyStep: +q.qtyStep || 0, minQty: +q.minOrderQty || 0, minNotional: +q.minNotionalValue || 0};
}
// the latest available hour for summaries only; each recipe uses its own verified endpoint
let END = -Infinity;
for (const [pair, cs] of Object.entries(inv.pairs)) {
  if (cs.every((c) => c.strategy === 'benchmark') || retirement(pair)) continue;
  try { const end = read(pair, 'meta').end; if (Number.isSafeInteger(end) && end % H === 0) END = Math.max(END, end); } catch (e) { /* named per recipe below */ }
}
let bench = null;
try {
  const b = checked(BENCH, '1h');
  if (inv.end !== undefined && b.t.at(-1) + H !== inv.end) throw Error('stale benchmark endpoint');
  bench = b;
} catch (e) { errors.push({pair: BENCH, error: 'benchmark: ' + e.message}); }

// ---------- one wallet, hourly execution (same rules as research/top25-exam/top9-pooled-replay.js) ----------
// safe: the same position size as the live sizing (1/shares of the wallet × lev), but each entry's leverage lowered
// (margin raised) so the liquidation price lies beyond the stop: 1/lev ≥ 1.25 × stop distance + 1 % maintenance.
function simulate(list, {lev = 1, shares = 1, cm = 1, start, end = END, safe = false, capital = 1000, gate = null, exitMode = null, stopPolicy = {}}) {
  const step = list[0]?.step || H;
  if (list.some(x => (x.step || H) !== step)) throw Error("mixed execution intervals");
  const fee = .00055 * cm, maker = .0002 * cm, slip = .0002 * cm;
  const {emergency_r: emergencyR, arm_r: armR, lock_r: lockR} = stopPolicy;
  const waitForProfit = armR !== undefined && lockR === undefined;
  const breached = (p, price, level) => p.dir > 0 ? price <= level : price >= level;
  const liquidation = p => p.ep - p.dir * (p.margin - p.mmr * p.qty * p.ep) / p.qty;
  let wallet = capital, liqs = 0, cap = 0, skip = 0;
  const audit = {signalBars:0, ambiguous:0, blockedPosition:0, insufficientWallet:0, invalidAtr:0, sizeRejected:0, entries:0};
  const pos = new Map(), trades = [], hours = Math.round((end - start) / step);
  const eq = new Float64Array(hours + 1), worst = new Float64Array(hours + 1);
  eq[0] = worst[0] = wallet;
  const close = (x, p, raw, why, ts, isMaker = false, exitDetails = null) => {
    const px = why === 'liq' ? raw : raw * (1 - (isMaker ? 0 : p.dir * slip)), fx = why === 'liq' ? 0 : p.qty * px * (isMaker ? maker : fee);
    const gross = why === 'liq' ? -p.margin : p.dir * p.qty * (px - p.ep);
    wallet += gross - fx;
    const pnl = gross - fx - p.entryFee + p.fund;
    if (why === 'liq') liqs++;
    trades.push({coin: x.pair, entry: p.et, exit: ts, dir: p.dir, pnl, ret: 100 * pnl / p.base, reason: why, lev: p.lev, dist: p.dist,
      entryPrice:p.ep, exitPrice:px, qty:p.qty, gross, entryFee:p.entryFee, exitFee:fx, funding:p.fund,
      ...(exitDetails ? {exit_details:exitDetails} : {})});
    pos.delete(x);
  };
  for (let t = start, j = 0; t < end; t += step, j++) {
    for (const [x, p] of [...pos]) {
      const i = (t - x.h.t[0]) / step; if (i < 0 || i >= x.h.t.length) throw Error('missing active hour ' + x.pair);
      const cost = -p.dir * p.qty * x.h.o[i] * x.f[i]; wallet += cost; p.fund += cost;
      if (p.pendingStop !== undefined) {
        const open = x.h.o[i];
        const emergency = p.ep - p.dir * emergencyR * p.dist * p.ep;
        if (breached(p, open, liquidation(p))) close(x, p, open, 'liq', t);
        else if (breached(p, open, emergency)) close(x, p, open, 'stop', t, false, {reference:emergency, trigger:'emergency'});
        else close(x, p, open, 'stop', t, false, {reference:p.pendingStop, trigger:'confirmed_close'});
        continue;
      }
      const k = (t - x.d.t[0]) / x.iv - 1;
      if (Number.isInteger(k) && k >= 0) {
        const signal = p.dir > 0 ? x.sg.longExit[k] : x.sg.shortExit[k];
        const time = x.c.exits.hold > 0 && (t - p.et) >= x.c.exits.hold * x.iv;
        if (signal || time) close(x, p, x.h.o[i], 'signal/time', t, false, {trigger:signal?'signal':'time'});
      }
    }
    const baseWallet = Math.max(0, wallet);
    for (const x of list) {
      if (t < x.first) continue;
      const k = (t - x.d.t[0]) / x.iv - 1, i = (t - x.h.t[0]) / step;
      if (!Number.isInteger(k) || k < 500 || k >= x.d.t.length || !Number.isInteger(i) || i < 0 || i >= x.h.t.length) continue;
      const l = x.sg.longEntry[k], s = x.sg.shortEntry[k];
      if (!l && !s) continue;
      audit.signalBars++;
      if (pos.has(x)) { audit.blockedPosition++; continue; }
      if (wallet <= 0) { audit.insufficientWallet++; continue; }
      if (l && s) { audit.ambiguous++; continue; }
      const dir = l ? 1 : -1;
      if (gate && !gate(t, dir)) { audit.regimeBlocked = (audit.regimeBlocked || 0) + 1; continue; }
      const a = x.atr[k]; if (!(a > 0)) { audit.invalidAtr++; continue; }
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
      if (!(qty > 0) || qty < x.minQty || notional < x.minNotional) { skip++; audit.sizeRejected++; continue; }
      m = notional / lv; const tier = tiers.find((z) => z[0] >= notional) || tiers.at(-1), mmr = tier[1] / 100, ef = notional * fee;
      wallet -= ef; audit.entries++;
      const mode = exitMode ?? x.c.research_exit_mode ?? 1;
      const signalOnly = mode === 'signal/time';
      const sl = signalOnly ? (dir > 0 ? -Infinity : Infinity) : ep - dir * mode * x.c.exits.sl * a;
      const tp = !signalOnly && x.c.exits.tp > 0 ? ep + dir * x.c.exits.tp * x.c.exits.sl * a : null;
      pos.set(x, {dir, ep, qty, margin: m, base: baseWallet, lev: lv, mmr, entryFee: ef, fund: 0, et: t, sl, tp, dist: x.c.exits.sl * a / ep,
        trail: !signalOnly && x.c.exits.tr > 0 ? ep - dir * x.c.exits.tr * a : null, hi: ep, lo: ep});
    }
    for (const [x, p] of [...pos]) {
      const i = (t - x.h.t[0]) / step, o = x.h.o[i], h = x.h.h[i], l = x.h.l[i];
      const tighter = (a, b) => p.dir > 0 ? Math.max(a, b) : Math.min(a, b);
      const activeTrail = p.trail !== null && (!waitForProfit || p.trailArmed);
      let protective = activeTrail ? tighter(p.sl, p.trail) : p.sl;
      if (p.profitGuard !== undefined) protective = tighter(protective, p.profitGuard);
      const useEmergency = emergencyR !== undefined && Number.isFinite(p.sl);
      const stop = useEmergency ? p.ep - p.dir * emergencyR * p.dist * p.ep : protective;
      const stopDetails = useEmergency ? {reference:stop, trigger:'emergency'} : {reference:stop};
      const liq = liquidation(p);
      const adverse = (price, level) => breached(p, price, level);
      const favorable = (price, level) => p.dir > 0 ? price >= level : price <= level;
      const bad = p.dir > 0 ? l : h, good = p.dir > 0 ? h : l;
      if (adverse(o, liq)) { close(x, p, o, 'liq', t); continue; }
      if (adverse(o, stop)) { close(x, p, o, 'stop', t, false, stopDetails); continue; }
      if (p.tp !== null && favorable(o, p.tp)) { close(x, p, o, 'tp', t, true, {reference:p.tp}); continue; }
      if ((p.dir > 0 ? liq >= stop : liq <= stop) && adverse(bad, liq)) { close(x, p, liq, 'liq', t + step); continue; }
      if (adverse(bad, stop)) { close(x, p, stop, 'stop', t + step, false, stopDetails); continue; }
      if (adverse(bad, liq)) { close(x, p, liq, 'liq', t + step); continue; }
      if (p.tp !== null && favorable(good, p.tp)) { close(x, p, p.tp, 'tp', t + step, true, {reference:p.tp}); continue; }
      const candleClose = x.h.c[i];
      if (useEmergency && adverse(candleClose, protective)) p.pendingStop = protective;
      const earned = armR !== undefined && p.dir * (candleClose - p.ep) >= armR * p.dist * p.ep;
      if (earned && lockR !== undefined) p.profitGuard = p.ep + p.dir * lockR * p.dist * p.ep;
      if (waitForProfit && p.trail !== null && !p.trailArmed) {
        if (!earned) continue;
        p.trailArmed = true;
        p.hi = p.lo = candleClose;
      } else {
        p.hi = Math.max(p.hi, h); p.lo = Math.min(p.lo, l);
      }
      const k = (t + step - x.d.t[0]) / x.iv - 1;
      if (p.trail !== null && Number.isInteger(k) && k >= 0 && Number.isFinite(x.atr[k])) {
        const next = p.dir > 0 ? p.hi - x.c.exits.tr * x.atr[k] : p.lo + x.c.exits.tr * x.atr[k];
        p.trail = p.dir > 0 ? Math.max(p.trail, next) : Math.min(p.trail, next);
      }
    }
    // Mark to market at the hour's close (eq) and at its worst price (worst) for drawdown inside trades.
    let e = wallet, w = wallet;
    for (const [x, p] of pos) {
      const i = (t - x.h.t[0]) / step;
      e += p.dir * p.qty * (x.h.c[i] - p.ep); w += p.dir * p.qty * ((p.dir > 0 ? x.h.l[i] : x.h.h[i]) - p.ep);
    }
    eq[j + 1] = e; worst[j + 1] = Math.min(w, e);
  }
  for (const [x, p] of [...pos]) { const i = (end - step - x.h.t[0]) / step; close(x, p, x.h.c[i], 'end', end, false); }
  eq[hours] = wallet;
  return {start, end, step, eq, worst, trades, liqs, notionalCaps: cap, skipped: skip, audit};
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
    hours: (sim.eq.length - 1) * (sim.step ? sim.step / 3600000 : 1)};
}
// BTC's price change from the open of hour `a` to the close of the hour before `b` (research/stability/scorecard.js).
function priceRet(series, a, b) {
  if (!series) return null;
  const i = Math.round((a - series.t[0]) / H), j = Math.round((b - series.t[0]) / H) - 1;
  if (i < 0 || j >= series.t.length || j < i) return null;
  return r2(100 * (series.c[j] / series.o[i] - 1));
}
function daily(sim) {
  const out = [];
  for (let t = sim.start; t <= sim.end; t += D) out.push([t, r2(100 * (sim.eq[Math.round((t - sim.start) / (sim.step || H))] / sim.eq[0] - 1))]);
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
    const t = closed[k], upto = Math.min(sim.eq.length - 1, Math.max(0, Math.round((t.exit - sim.start) / (sim.step || H))));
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
  for (let t = d0; t <= sim.end; t += D) v.push(sim.eq[Math.round((t - sim.start) / (sim.step || H))]);
  return {d0, v: Float64Array.from(v), start: sim.start};
}
const eqAt = (s, t) => { const i = Math.round((t - s.d0) / D); return i >= 0 && i < s.v.length ? s.v[i] : null; };
const classOf = (row) => row.group === 'D' ? (row.rule ? 'D+' : 'D−') : row.group;
const CLASS = {A: 'A: вся история', B: 'B: последний год', C: 'C: состав демо', 'D+': 'D: кандидаты по истории', 'D−': 'D: контроль'};

// ---------- forward record, coin by coin ----------
// Registered before evaluation: baseline vs identical recipe with a simple BTC direction gate.
const SHORT_GATE_START = Date.parse('2026-12-26T00:00:00Z');
const REGIME_START = Date.parse('2026-12-22T00:00:00Z');
function btcRegime(t) {
  if (!bench) return 'unknown';
  const i = (Math.floor(t/H)*H - H - bench.t[0])/H;
  if (!Number.isInteger(i) || i < 168 || i >= bench.c.length) return 'unknown';
  for (let j=i-168; j<=i; j++) if (bench.t[j] !== bench.t[i]-(i-j)*H || !(bench.c[j]>0)) return 'unknown';
  const r24=bench.c[i]/bench.c[i-24]-1, r168=bench.c[i]/bench.c[i-168]-1;
  return r24>=.01 && r168>=.02 ? 'bull' : r24<=-.01 && r168<=-.02 ? 'bear' : 'mixed';
}
function tradeAnalysis(history) {
  const buckets = {};
  for (const t of history || []) {
    const reg = btcRegime(t.entry), side=t.dir>0?'long':'short';
    for (const key of ['all','side:'+side,'exit:'+t.reason,'regime:'+reg,'side_regime:'+side+':'+reg]) {
      const b=buckets[key] ||= {n:0,wins:0,losses:0,gp:0,gl:0,net:0,gross:0,fees:0,funding:0};
      b.n++; b.wins+=+(t.pnl>0); b.losses+=+(t.pnl<0); b.net+=t.pnl;
      b.gp+=Math.max(0,t.pnl); b.gl+=Math.max(0,-t.pnl);
      b.gross+=t.gross||0; b.fees+=(t.entryFee||0)+(t.exitFee||0); b.funding+=t.funding||0;
    }
  }
  for (const b of Object.values(buckets)) b.pf=b.gl>0?r2(b.gp/b.gl):null;
  return buckets;
}
module.exports = {inv, prep, simulate, btcRegime, retirement, interval, entryKey, releasePair, benchmark:bench};

function releasePair(pair) {
  for (const key of CACHE.keys()) if (key.startsWith(pair + '|')) {
    CACHE.delete(key);
    VALID.delete(key);
  }
}

if (require.main !== module) return;
const strategies = [], wallet = new Map(), series = new Map(), pooled = new Map();
let usable = 0;
for (const [pair, cs] of Object.entries(inv.pairs)) {
  for (const c of cs) {
    if (c.strategy === 'benchmark') continue;
    const start = hourOf(c.frozen), key = entryKey(c, pair);
    const row = {id: c.id, pair, coin: pair.split('/')[0], group: c.group, rank: c.rank, strategy: c.strategy, timeframe: c.timeframe,
      params: c.params, exits: c.exits, frozen: c.frozen, evidence: c.evidence || {}};
    const terminal = retirement(pair);
    if (terminal) row.terminal = {...terminal, complete:false};
    try {
      const x = prep(pair, c), end = x.meta.end;
      if (!Number.isFinite(start)) throw Error('invalid freeze');
      const old = previous.get(key);
      const oldEnd = Date.parse(old?.row.last_good?.end || old?.row.through || old?.end || '');
      if (Number.isFinite(oldEnd) && end < oldEnd) throw Error('data behind last valid record');
      if (end > start && x.first > start) throw Error('missing warmup at freeze');
      row.through = new Date(end).toISOString();
      if (end <= start) {
        row.fwd = {...ZERO}; row.rule = ruleOf(row); row.status = row.group === 'C' ? 'в составе' : row.rule ? 'в тени' : 'контроль';
        row.trades = []; row.trade_history = [];
      } else {
        const sim = simulate([{...x, first: Math.max(x.first, start)}], {start, end, capital: 1000});
        row.fwd = stats(sim);
        row.equity_curve = sim.trades.length ? daily(sim) : [[sim.start, 0]];
        if (row.equity_curve.at(-1)[0] !== sim.end) row.equity_curve.push([sim.end, row.fwd.ret]);
        row.trades = sim.trades.map((t) => [t.entry, t.exit, t.dir, r2(t.ret), t.reason]);
        row.trade_history = sim.trades.filter(t => t.reason !== 'end');
        row.open_position = sim.trades.find(t => t.reason === 'end') || null;
        row.execution = {skipped:sim.skipped, notionalCaps:sim.notionalCaps, liquidations:sim.liqs, ...sim.audit};
        const {signalBars, ...outcomes} = sim.audit;
        if (signalBars !== Object.values(outcomes).reduce((a,b) => a+b, 0) || sim.audit.entries !== row.fwd.n + row.fwd.open) throw Error('signal accounting mismatch');
        pooled.set(key, judge(row, sim));
        series.set(key, days(sim));
      }
      if (terminal) {
        // Keep the same priced ledger through the final complete interval.
        // The exchange settles open positions at its index-based price, not
        // this contract candle. Never count the mark as a closed trade.
        row.last_good = {end:row.through, fwd:row.fwd, trades:row.trades,
          trade_history:row.trade_history, equity_curve:row.equity_curve, open_position:row.open_position || null,
          status:'архив: делистинг'};
        row.terminal.complete = true;
        row.terminal.settlement_pending = Boolean(row.fwd.open);
        row.error = 'contract delisted; archived through final tradable interval';
        row.status = 'архив: делистинг';
        delete row.fwd; delete row.trades; delete row.trade_history;
        delete row.equity_curve;
        delete row.open_position; delete row.execution; delete row.nominated; delete row.forward_only;
        delete row.rule; delete row.judgement;
        pooled.delete(key); series.delete(key);
        row.quality = live(row);
        row.trade_analysis = tradeAnalysis(row.last_good.trade_history);
        strategies.push(row);
        continue;
      }
      row.quality = live(row);
      if (row.quality.status === 'live') {
        try {
          const tests = ablate(row, x, start, end, prep, simulate);
          row.ablation = {tests, retained:tests.filter(test=>test.confirmed).map(test=>test.condition)};
        } catch (error) {
          row.ablation = {error:error.message, retained:[]};
        }
      }
      usable++;
      const prospectiveStart = Math.max(start, REGIME_START);
      if (end > prospectiveStart && x.first <= prospectiveStart && btcRegime(prospectiveStart) !== 'unknown') {
        const baseline = simulate([x], {start:prospectiveStart,end});
        const filtered = simulate([x], {start:prospectiveStart,end,gate:(t,dir)=>{
          const reg=btcRegime(t); return !((reg==='bull' && dir<0)||(reg==='bear' && dir>0));
        }});
        row.regime_test = {policy:'btc-24h-168h-v1',from:new Date(prospectiveStart).toISOString(),
          baseline:stats(baseline),filtered:stats(filtered),blocked:filtered.audit.regimeBlocked||0,
          mode:'prospective_research_only'};
      }
      const sideStart = Math.max(start, SHORT_GATE_START);
      if (end > sideStart && btcRegime(sideStart) !== 'unknown') {
        const run = gate => {
          const sim = simulate([x], {start:sideStart,end,gate});
          return {...stats(sim), blocked:sim.audit.regimeBlocked || 0};
        };
        row.side_test = {from:new Date(sideStart).toISOString(), baseline:run(null),
          long_only:run((_, dir)=>dir>0), no_short_bull:run((t, dir)=>dir>0 || btcRegime(t)!=='bull')};
      }
      if (WALLET.has(c.group) && x.step === H) wallet.set(key, x);
    } catch (e) {
      let failure = null;
      try { failure = read(pair, 'error'); } catch (_) { /* optional download detail */ }
      row.error = failure?.error || String(e.message || e) || 'no data';
      if (terminal) row.error = 'terminal archive incomplete: ' + row.error;
      errors.push({pair, id: c.id, error:row.error});
      delete row.fwd; delete row.status; delete row.nominated;
      delete row.equity_curve;
      retain(row, key);
      if (terminal) row.status = 'архив: делистинг';
    }
    row.quality ??= live(row);
    row.trade_analysis = tradeAnalysis(row.trade_history || row.last_good?.trade_history || []);
    strategies.push(row);
  }
  // free this coin's candles: only the wallet groups' recipes keep references to theirs
  releasePair(pair);
}
if (!usable) throw Error('no usable strategy ' + JSON.stringify(errors.slice(0, 20)));

// ---------- groups ----------
function sum(rows) {
  const live = rows.filter((r) => r.fwd && r.fwd.hours > 0), traded = live.filter((r) => r.fwd.n + r.fwd.open > 0);
  const rets = live.map((r) => r.fwd.ret).sort((a, b) => a - b);
  let gp = 0, gl = 0, wins = 0, n = 0, open = 0;
  for (const r of live) {
    const p = pooled.get(entryKey(r)) || {gp: 0, gl: 0, wins: 0};
    gp += p.gp; gl += p.gl; wins += p.wins; n += r.fwd.n; open += r.fwd.open;
  }
  return {members: rows.length, usable: rows.filter((r) => !r.error).length, live: live.length, traded: traded.length,
    mean: rets.length ? r2(rets.reduce((a, b) => a + b, 0) / rets.length) : null, median: rets.length ? rets[rets.length >> 1] : null,
    positive: traded.length ? r2(100 * traded.filter((r) => r.fwd.ret > 0).length / traded.length) : null,
    n, open, pf: gl > 0 ? r2(gp / gl) : (gp > 0 ? 99 : null), win: n ? r2(100 * wins / n) : null};
}
// the equal-weight average of every member's return from its own freeze hour, at each midnight (the D tile's line)
function meanDaily(rows) {
  const ss = rows.map((r) => series.get(entryKey(r))).filter(Boolean);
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
    const list = members.map((s) => wallet.get(entryKey(s))).filter(Boolean);
    const hourlyMembers = members.filter(s => s.strategy !== 'atlas_frozen');
    const start = Math.max(...(hourlyMembers.length ? hourlyMembers : members).map((s) => hourOf(s.frozen)));
    const out = {members: members.length, usable: members.filter(s=>!s.error).length, pooled_members: list.length,
      standalone_15m: members.filter(s=>s.strategy==='atlas_frozen').length, from: new Date(start).toISOString()};
    const end = Math.min(...list.map(x => x.meta.end));
    if (list.length && end > start) {
      try {
        const sim = simulate(list.map((x) => ({...x, first: Math.max(x.first, start)})), {start, end, shares: list.length, capital: 10000});
        Object.assign(out, stats(sim), {daily: daily(sim), btc: priceRet(bench, start, end), through:new Date(end).toISOString()});
      } catch (e) { errors.push({group:g,error:'group comparison: '+String(e.message || e)}); }
    }
    groups[g] = out;
    continue;
  }
  const from = Math.min(...members.map((s) => hourOf(s.frozen)));
  const cand = members.filter((s) => ruleOf(s)), ctrl = members.filter((s) => !ruleOf(s));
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
    const s = series.get(entryKey(r));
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
  const ctrl = strategies.filter((r) => r.group === 'D' && !r.rule).map((r) => series.get(entryKey(r))).filter(Boolean);
  const res = [];
  for (const r of strategies) {
    if (!r[field]) continue;
    const s = series.get(entryKey(r)), a = Math.ceil(Date.parse(r[field]) / D) * D, b = a + RULE.afterDays * D;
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

// Aggregate the attribution of each frozen record. Cohorts count virtual trades, not
// statistically independent samples (the same underlying market may be represented many times).
const attribution = {current:{},retained:{},delisted:{}};
for (const r of strategies) {
  const target=attribution[r.terminal?'delisted':r.error?'retained':'current'];
  for (const [key,b] of Object.entries(r.trade_analysis)) {
    for (const name of [key,'group:'+r.group+':'+key,'strategy:'+r.strategy+':'+key,'coin:'+r.coin+':'+key]) {
      const agg=target[name] ||= {n:0,wins:0,losses:0,gp:0,gl:0,net:0,gross:0,fees:0,funding:0};
      for (const field of Object.keys(agg)) agg[field]+=b[field];
    }
  }
}
for (const target of Object.values(attribution)) for(const b of Object.values(target)) b.pf=b.gl>0?r2(b.gp/b.gl):null;
const experiments=strategies.filter(r=>r.regime_test && !r.error).map(r=>r.regime_test);
const regime_summary={recipes:experiments.length,baseline_closed:0,filtered_closed:0,blocked:0,
  mean_return_delta:null,improved:0,worsened:0};
let delta=0;
for(const e of experiments) {
  regime_summary.baseline_closed+=e.baseline.n; regime_summary.filtered_closed+=e.filtered.n;
  regime_summary.blocked+=e.blocked; delta+=e.filtered.ret-e.baseline.ret;
  regime_summary.improved+=+(e.filtered.ret>e.baseline.ret); regime_summary.worsened+=+(e.filtered.ret<e.baseline.ret);
}
if(experiments.length) regime_summary.mean_return_delta=r2(delta/experiments.length);
const coverage = {total:strategies.length,current:strategies.filter(r=>!r.error).length,
  stale:strategies.filter(r=>r.error && !r.terminal && r.last_good).length,
  never_covered:strategies.filter(r=>r.error && !r.terminal && !r.last_good).length,
  delisted:strategies.filter(r=>r.terminal).length,
  delisted_complete:strategies.filter(r=>r.terminal?.complete).length,
  delisted_settlement_pending:strategies.filter(r=>r.terminal?.settlement_pending).length,
  delisted_closed:strategies.reduce((n,r)=>n+(r.terminal?r.last_good?.fwd?.n||0:0),0),
  current_closed:strategies.reduce((n,r)=>n+(r.fwd?.n||0),0),
  retained_closed:strategies.reduce((n,r)=>n+(r.error&&!r.terminal?r.last_good?.fwd?.n||0:0),0)};
const out = {coverage, attribution, regime_summary, regime_policy:{id:'btc-24h-168h-v1',from:new Date(REGIME_START).toISOString(),mode:'research_only'},
  generated: new Date().toISOString(), end: new Date(END).toISOString(), created: inv.created, benchmark: BENCH,
  method: 'Frozen recipes, native Bybit candles and funding, hourly execution of research/stability/scorecard.js; each alone at 1x from its freeze hour; groups A–C one wallet, equal shares, 1x; group D summed over its recipes; open positions valued at the last closed hour.',
  groups, pipeline, strategies, errors};
fs.mkdirSync(OUT, {recursive: true});
fs.writeFileSync(path.join(OUT, 'state.json'), JSON.stringify(out));
for (const [g, s] of Object.entries(groups)) console.log('GROUP', g, JSON.stringify({...s, daily: undefined, candidates: undefined, control: undefined}));
console.log('PIPELINE', JSON.stringify(count), 'after', JSON.stringify(pipeline.after));
console.log('STRATEGIES', strategies.length, 'errors', errors.length);

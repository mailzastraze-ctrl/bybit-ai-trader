/* Independent recheck of the demo portfolio and of the MNT swap (owner, 07.12.2026, global patch «TRADING RELIABILITY &
 * PORTFOLIO VALIDATION»; protocol research/portfolio-audit/protocol.json, registered before the run).
 *
 * «Текущие 11 чемпионов (без BEL) + старая и новая MNT. Плечи 7× и 8×. Полная доступная история Bybit, старт $1000, общий
 * кошелёк, маржа 1/11, коллективное реинвестирование. Учитывать все издержки, ликвидность, ступени маржи, ликвидации,
 * внутрипозиционную просадку. … Monte Carlo, walk-forward, OOS, CPCV, DSR, поправка на множественный поиск, устойчивость
 * параметров, двойные издержки, стресс-тесты.»
 *
 * The one-wallet model is screener/pooled.js (the helpers below are its copies, so that the open PR #145 on that file is
 * not touched) with three additions:
 *   1. intra-position drawdown: the wallet is also marked at every strategy bar with each open position at the bar's
 *      adverse extreme (low for a long, high for a short; the exit bar at the exit price) – the worst equity of each day;
 *   2. calendar years inside one run, every year again from 1 000 USDT, and the gap stress (all open positions move
 *      x % against at once);
 *   3. stresses: costs × K, a lower liquidity cap, entries and exits one bar late, randomly missed entries (Monte Carlo).
 * Mode `family` runs the MNT MACD grid on Bybit's 2h candles for walk-forward, CPCV / PBO, the deflated Sharpe ratio and
 * decoy histories; mode `robust` runs each strategy's parameter neighbourhood (stability, DSR inputs).
 *
 *   node screener/portfolio_audit.js --mode pooled --approvals F --h1 DIR --bybit DIR --cache DIR --limits F --from D --to D
 *        --capital 1000 --lev 1,2,3,5,7,8 [--stress-lev 7,8] [--mc 300] --out F
 *   node screener/portfolio_audit.js --mode family --cache DIR --to D --out F
 *   node screener/portfolio_audit.js --mode robust --approvals F --h1 DIR --cache DIR --to D --out F
 */
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('./engine.js');
const S = require('./screen.js');
const P = require('./prehistory.js');

const WARM = 300;
const TFM = { '1h': 60, '2h': 120, '4h': 240, '6h': 360, '12h': 720 };
const DAY = 864e5, H = 36e5;
const NOTIONAL = 1e6;

function opts() {
  const a = process.argv.slice(2), o = {};
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = a[i + 1];
  return o;
}
function mulberry(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
const r2 = (x, k = 2) => (x == null || !Number.isFinite(x) ? null : +x.toFixed(k));

// ------------------------------------------------------------------ data (copies of screener/pooled.js)
function load(o, pair, tf) {
  const b = P.base(pair);
  for (const [dir, suffix, baseMin] of [[o.h1, 'all', 60], [o.bybit, 'recent', 120]]) {
    const f = dir && path.join(dir, `${b}__${suffix}.json`);
    if (!f || !fs.existsSync(f)) continue;
    const k = TFM[tf] / baseMin;
    if (!Number.isInteger(k) || k < 1) continue;
    const raw = JSON.parse(fs.readFileSync(f, 'utf8'));
    const d = P.aggregate(raw, k, baseMin * 60e3);
    const iv = String(TFM[tf]);
    if (raw.fund && raw.fund.t && raw.fund.t.length) d._fund = E.prepare(d, raw.fund.t, raw.fund.r, iv).fundBar;
    return { d, iv, source: suffix === 'all' ? 'binance-1h' : 'bybit-2h' };
  }
  return null;
}
function loadBybit(o, pair, tf) {
  const b = P.base(pair);
  const f = path.join(o.cache, `${b}__${tf}.json`);
  if (!fs.existsSync(f)) return null;
  const raw = JSON.parse(fs.readFileSync(f, 'utf8'));
  const K = ['t', 'o', 'h', 'l', 'c', 'v'];
  const by = Object.fromEntries(K.map((k) => [k, raw[k].map(Number)]));
  const pre = Object.fromEntries(K.map((k) => [k, []]));
  let fund = null;
  const fa = o.h1 && path.join(o.h1, `${b}__all.json`);
  if (fa && fs.existsSync(fa)) {
    const all = JSON.parse(fs.readFileSync(fa, 'utf8'));
    const k = TFM[tf] / 60;
    if (Number.isInteger(k)) {
      const agg = P.aggregate(all, k, 60 * 60e3);
      for (let i = 0; i < agg.t.length && agg.t[i] < by.t[0]; i++) for (const key of K) pre[key].push(+agg[key][i]);
    }
    if (all.fund && all.fund.t && all.fund.t.length) fund = all.fund;
  }
  if (!fund) {
    const ff = path.join(o.cache, `${b}__funding.json`);
    if (fs.existsSync(ff)) { const x = JSON.parse(fs.readFileSync(ff, 'utf8')); if (x.t && x.t.length) fund = { t: x.t.map(Number), r: x.r.map(Number) }; }
  }
  const d = Object.fromEntries(K.map((k) => [k, pre[k].concat(by[k])]));
  const iv = String(TFM[tf]);
  if (fund) d._fund = E.prepare(d, fund.t, fund.r, iv).fundBar;
  return { d, iv, source: `bybit-${tf}` + (pre.t.length ? '+warmup' : ''), bybitFrom: by.t[0] };
}
function market(o, pair) {
  const f = path.join(o.cache, `${P.base(pair)}__2h.json`);
  if (!fs.existsSync(f)) return null;
  const d = JSON.parse(fs.readFileSync(f, 'utf8'));
  const turn = d.t.map((_, i) => (+d.v[i] || 0) * (+d.c[i] || 0));
  const days = new Map();
  for (let i = 0; i < d.t.length; i++) { const k = Math.floor(d.t[i] / DAY); const x = days.get(k) || { turn: 0, close: 0 }; x.turn += turn[i]; x.close = +d.c[i]; days.set(k, x); }
  const dayKeys = [...days.keys()].sort((a, b) => a - b);
  const vol = new Map(), dturn = new Map();
  for (let j = 0; j < dayKeys.length; j++) {
    const lo = Math.max(1, j - 29), rets = [];
    let tsum = 0, tn = 0;
    for (let q = lo; q <= j; q++) {
      const a = days.get(dayKeys[q - 1]).close, b = days.get(dayKeys[q]).close;
      if (a > 0 && b > 0) rets.push(Math.log(b / a));
      tsum += days.get(dayKeys[q]).turn; tn++;
    }
    const m = rets.reduce((s, x) => s + x, 0) / Math.max(1, rets.length);
    vol.set(dayKeys[j], Math.sqrt(rets.reduce((s, x) => s + (x - m) ** 2, 0) / Math.max(1, rets.length - 1)));
    dturn.set(dayKeys[j], tsum / Math.max(1, tn));
  }
  return {
    hourTurnover(t) {
      let lo = 0, hi = d.t.length - 1, k = -1;
      while (lo <= hi) { const mid = (lo + hi) >> 1; if (d.t[mid] + 2 * H <= t) { k = mid; lo = mid + 1; } else hi = mid - 1; }
      return k < 0 ? null : turn[k] / 2;
    },
    day(t) { const k = Math.floor(t / DAY) - 1; return { vol: vol.get(k), turn: dturn.get(k) }; },
  };
}
function maxNotional(tiers, L) {
  if (!tiers || !tiers.length) return Infinity;
  let best = 0;
  for (const [limit, , maxLev] of tiers) if (maxLev >= L && limit > best) best = limit;
  return best;
}
function tierMmr(tiers, notional, fallback) {
  if (!tiers || !tiers.length) return fallback;
  const sorted = tiers.slice().sort((a, b) => a[0] - b[0]);
  for (const [limit, mmr] of sorted) if (notional <= limit) return +mmr;
  return +sorted[sorted.length - 1][1];
}

// ------------------------------------------------------------------ strategies
function strategyOf(c, delay) {
  const base = E.STRATEGIES.find((x) => x.id === c.strategy);
  if (!base) throw Error('unknown strategy ' + c.strategy);
  if (!delay) return base;
  return { ...base, signals(d, p, ta) {   // every signal acted on `delay` bars late (latency stress)
    const s = E.normalizeSignals(base.signals(d, p, ta), d.c.length), out = {};
    for (const k of ['longEntry', 'shortEntry', 'longExit', 'shortExit']) {
      const a = s[k], b = new Uint8Array(a.length);
      for (let i = delay; i < a.length; i++) b[i] = a[i - delay];
      out[k] = b;
    }
    return out;
  } };
}
function trades(c, data, L, mmr, start, cm, delay) {
  const { d, iv } = data;
  let from = WARM;
  while (from < d.t.length - 1 && d.t[from] < start) from++;
  const st = { ...S.settings(c.exits, d), leverage: L, liquidation: true, mmr, marginMode: 'isolated',
    sizing: 'fixed', sizeValue: NOTIONAL, capital: 1e15 };
  if (cm && cm !== 1) for (const k of ['takerFee', 'makerFee', 'slippage']) st[k] = st[k] * cm;
  const r = E.run(d, strategyOf(c, delay), S.symmetric(c.strategy, { ...c.params }), st, { from, to: d.t.length - 1, iv, fundBar: d._fund });
  const list = r.bt.trades.map((t) => ({ et: t.et, xt: t.xt, ei: t.ei, xi: t.xi, dir: t.dir, ep: t.ep, xp: t.xp, r: t.pnl / t.notional,
    liq: t.reason === 'liq', sd: t.sd, why: t.reason }));
  list.fromT = d.t[from];
  return list;
}

function loadStrategies(o, appr, levs, cm, delay, start) {
  const limits = o.limits && fs.existsSync(o.limits) ? JSON.parse(fs.readFileSync(o.limits, 'utf8')) : {};
  const out = [], missing = [];
  for (const [pair, sid] of Object.entries(appr.approved || {})) {
    const c = (appr.coins[pair] || []).find((x) => x.id === sid);
    const data = c && (loadBybit(o, pair, c.timeframe) || load(o, pair, c.timeframe));
    if (!data) { missing.push(pair); continue; }
    const lim = limits[pair] || {};
    const mmr = lim.mmr_pct != null ? +lim.mmr_pct : 2;
    const s = { pair, id: sid, cfg: c, strategy: c.strategy, timeframe: c.timeframe, source: data.source, mmr, tiers: lim.tiers || null,
      market: market(o, pair), data, by: {}, from: start, to: data.d.t[data.d.t.length - 1], tf: TFM[c.timeframe] * 60e3 };
    s.close = new Map();
    for (let i = 0; i < data.d.t.length; i++) s.close.set(Math.floor(data.d.t[i] / DAY), data.d.c[i]);
    for (const L of levs) {
      const base = trades(c, data, L, mmr, start, cm, delay);
      const memo = new Map();
      s.by[L] = { base, at(m) {
        const key = m.toFixed(4);
        if (!memo.has(key)) memo.set(key, new Map(trades(c, data, L, m, start, cm, delay).map((x) => [x.et, x])));
        return memo.get(key);
      } };
    }
    s.from = Math.max(start, s.by[levs[0]].base.fromT || start);
    out.push(s);
  }
  return { strats: out, missing };
}

// ------------------------------------------------------------------ one wallet
function simulate(strats, L, x) {
  const N = Math.max(x.capitalSlots ?? strats.length, strats.length), cm = x.cm || 1, liqShare = x.liqShare;
  const toMs = x.toMs, rnd = x.skip ? mulberry(x.seed || 1) : null;
  const ev = [];
  strats.forEach((s, i) => s.by[L].base.forEach((t) => { if (t.et < toMs && t.et >= x.fromMs) ev.push([t.et, i, t]); }));
  ev.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  let W = x.capital;
  const open = new Map(), done = [];
  const st = { entries: 0, skipped_busy: 0, skipped_no_margin: 0, skipped_mc: 0, capped_exchange: 0, capped_liquidity: 0, liquidations: 0,
    stop_beyond_liq: 0, higher_tier: 0, unmatched: 0 };
  const per = strats.map(() => ({ entries: 0, pnl: 0, liq: 0, capped_liquidity: 0, stop_beyond_liq: 0, win: 0, loss: 0 }));
  const start = Math.max(x.fromMs, ...strats.map((s) => s.from)), end = Math.min(toMs - 1, ...strats.map((s) => s.to));
  const d0 = Math.floor(start / DAY) + 1, d1 = Math.floor(end / DAY);
  const series = [];
  const book = (i, p) => {
    open.delete(i);
    const pnl = p.tr.r * p.notional - p.cost;
    W += pnl; per[i].pnl += pnl;
    if (pnl > 0) per[i].win += pnl; else per[i].loss -= pnl;
    if (p.tr.liq) { st.liquidations++; per[i].liq++; }
    done.push({ ...p, i, pnl });
  };
  const closeDue = (t) => {
    const due = [...open.entries()].filter(([, p]) => p.xt < t || (p.xt === t && p.et < t)).sort((a, b) => a[1].xt - b[1].xt);
    for (const [i, p] of due) book(i, p);
  };
  let e = 0;
  for (let day = d0; day <= d1; day++) {
    const dayEnd = (day + 1) * DAY;
    while (e < ev.length && ev[e][0] < dayEnd) {
      const [t, i, base] = ev[e++];
      closeDue(t);
      const s = strats[i];
      if (t < start || open.has(i) || W <= 0) { st.skipped_busy++; continue; }
      if (rnd && rnd() < x.skip) { st.skipped_mc++; continue; }
      const used = [...open.values()].reduce((a, p) => a + p.margin, 0);
      let margin = Math.min(W / N, W - used);
      if (!(margin > 1)) { st.skipped_no_margin++; continue; }
      let notional = margin * L;
      const capX = maxNotional(s.tiers, L);
      if (notional > capX) { notional = capX; st.capped_exchange++; }
      const hour = s.market && s.market.hourTurnover(t);
      if (hour != null && liqShare > 0 && notional > liqShare * hour) { notional = Math.max(0, liqShare * hour); st.capped_liquidity++; per[i].capped_liquidity++; }
      if (!(notional > 1)) { st.skipped_no_margin++; continue; }
      margin = notional / L;
      const mmr = tierMmr(s.tiers, notional, s.mmr);
      let tr = base;
      if (mmr > s.mmr + 1e-12) {
        st.higher_tier++;
        const alt = s.by[L].at(mmr).get(t);
        if (alt) tr = alt; else st.unmatched++;
      }
      if (tr.sd != null && tr.sd >= 100 / L - mmr) { st.stop_beyond_liq++; per[i].stop_beyond_liq++; }
      const dm = s.market && s.market.day(t);
      const impact = dm && dm.vol > 0 && dm.turn > 0 ? dm.vol * Math.sqrt(notional / dm.turn) * cm : 0;
      open.set(i, { margin, notional, ep: tr.ep, dir: tr.dir, cost: notional * impact * 2, xt: tr.xt, et: t, ei: tr.ei, xi: tr.xi, xp: tr.xp, tr });
      st.entries++; per[i].entries++;
    }
    closeDue(Math.min(dayEnd, end + 1));
    let eq = W;
    for (const [i, p] of open) {
      const c = strats[i].close.get(day);
      if (c > 0 && p.ep > 0) eq += Math.max(-p.margin, p.notional * p.dir * (c / p.ep - 1));
    }
    series.push({ day, v: eq });
  }
  for (const [i, p] of [...open.entries()]) done.push({ ...p, i, pnl: null, open_at_end: true });
  return { series, st, per, done, W, start, end };
}

// the worst equity of each day: every bar start of every strategy, open positions at the bar's adverse extreme
function intraday(strats, sim, capital) {
  const pos = sim.done.slice().sort((a, b) => a.et - b.et);
  const times = new Set();
  for (const s of strats) for (const t of s.data.d.t) if (t >= sim.start && t <= sim.end) times.add(t);
  const T = [...times].sort((a, b) => a - b);
  const closed = sim.done.filter((p) => p.pnl != null).sort((a, b) => a.xt - b.xt);
  let ci = 0, W = capital, pi = 0;
  const active = new Set();
  const worst = new Map();
  let maxOpen = 0, maxMarginShare = 0;
  const gaps = { 10: 0, 15: 0, 20: 0 };
  for (const t of T) {
    while (ci < closed.length && closed[ci].xt <= t) { W += closed[ci].pnl; active.delete(closed[ci]); ci++; }
    while (pi < pos.length && pos[pi].et <= t) { if (pos[pi].pnl == null || pos[pi].xt > t) active.add(pos[pi]); pi++; }
    let u = 0, k = 0, margins = 0;
    const gl = { 10: 0, 15: 0, 20: 0 };
    for (const p of active) {
      if (p.pnl != null && p.xt <= t) continue;
      const s = strats[p.i], d = s.data.d;
      // the position's bar containing t
      let j = p.ei + Math.floor((t - d.t[p.ei]) / s.tf);
      if (j < p.ei) j = p.ei;
      if (j > d.t.length - 1) j = d.t.length - 1;
      while (j > p.ei && d.t[j] > t) j--;
      const adv = p.dir > 0 ? d.l[j] : d.h[j];
      u += Math.max(-p.margin, p.notional * p.dir * (adv / p.ep - 1)) - p.cost;
      k++; margins += p.margin;
      for (const g of [10, 15, 20]) gl[g] += Math.max(-p.margin, -p.notional * g / 100);
    }
    const eq = W + u, day = Math.floor(t / DAY);
    if (!worst.has(day) || eq < worst.get(day)) worst.set(day, eq);
    if (k > maxOpen) maxOpen = k;
    if (W > 0) {
      maxMarginShare = Math.max(maxMarginShare, margins / W);
      for (const g of [10, 15, 20]) gaps[g] = Math.max(gaps[g], -gl[g] / W);
    }
  }
  return { worst, maxOpen, maxMarginShare, gaps };
}

function ddOf(series, worstMap) {
  let peak = -Infinity, dd = 0, ddi = 0, peakDay = null, trough = null;
  for (const x of series) {
    if (x.v > peak) { peak = x.v; peakDay = x.day; }
    const w = worstMap ? Math.min(x.v, worstMap.get(x.day) ?? x.v) : x.v;
    if (peak > 0) {
      dd = Math.max(dd, 1 - x.v / peak);
      const di = 1 - w / peak;
      if (di > ddi) { ddi = di; trough = { day: x.day, peakDay }; }
    }
  }
  return { dd: dd * 100, ddi: ddi * 100, trough };
}

function stats(series, worst, done, capital) {
  const { dd, ddi, trough } = ddOf(series, worst);
  const years = (series[series.length - 1].day - series[0].day) / 365.25;
  const final = series[series.length - 1].v / capital;
  const months = new Map();
  for (const x of series) months.set(new Date(x.day * DAY).toISOString().slice(0, 7), x.v);
  let prev = capital;
  const mret = [];
  for (const v of months.values()) { mret.push(prev > 0 ? v / prev - 1 : -1); prev = v; }
  const daily = [];
  for (let i = 1; i < series.length; i++) if (series[i - 1].v > 0) daily.push(series[i].v / series[i - 1].v - 1);
  const mu = daily.reduce((a, b) => a + b, 0) / Math.max(1, daily.length);
  const sd = Math.sqrt(daily.reduce((a, b) => a + (b - mu) ** 2, 0) / Math.max(1, daily.length - 1));
  const cl = done.filter((p) => p.pnl != null);
  const gw = cl.reduce((a, p) => a + Math.max(0, p.pnl), 0), gl = cl.reduce((a, p) => a + Math.max(0, -p.pnl), 0);
  const cagr = years > 0 && final > 0 ? (Math.pow(final, 1 / years) - 1) * 100 : -100;
  return { final_usdt: Math.round(series[series.length - 1].v), multiple: r2(final, 3), cagr: r2(cagr), maxdd: r2(dd), maxdd_intra: r2(ddi),
    dd_trough: trough && { peak: new Date(trough.peakDay * DAY).toISOString().slice(0, 10), low: new Date(trough.day * DAY).toISOString().slice(0, 10) },
    sharpe: sd > 0 ? r2(mu / sd * Math.sqrt(365)) : null, worst_month: r2(Math.min(...mret) * 100), neg_months: mret.filter((r) => r < 0).length,
    months: mret.length, trades: cl.length, profit_factor: gl > 0 ? r2(gw / gl, 3) : null, win_rate: cl.length ? r2(cl.filter((p) => p.pnl > 0).length / cl.length * 100, 1) : null,
    liquidations: cl.filter((p) => p.tr.liq).length, years: r2(years) };
}

function byYear(series, worst, done, capital) {
  const out = [];
  const ys = [...new Set(series.map((x) => new Date(x.day * DAY).getUTCFullYear()))];
  let prevEnd = capital;
  for (const y of ys) {
    const s = series.filter((x) => new Date(x.day * DAY).getUTCFullYear() === y);
    const startV = prevEnd ?? s[0].v;
    const w = new Map(s.map((x) => [x.day, worst.get(x.day) ?? x.v]));
    const { dd, ddi } = ddOf([{ day: s[0].day - 1, v: startV }, ...s], w);
    const y0 = Date.UTC(y, 0, 1), y1 = Date.UTC(y + 1, 0, 1);
    const cl = done.filter((p) => p.pnl != null && p.xt >= y0 && p.xt < y1);
    const gw = cl.reduce((a, p) => a + Math.max(0, p.pnl), 0), gl = cl.reduce((a, p) => a + Math.max(0, -p.pnl), 0);
    out.push({ year: y, from: new Date(s[0].day * DAY).toISOString().slice(0, 10), to: new Date(s[s.length - 1].day * DAY).toISOString().slice(0, 10),
      start_usdt: Math.round(startV), end_usdt: Math.round(s[s.length - 1].v), ret: r2((s[s.length - 1].v / startV - 1) * 100, 1), maxdd: r2(dd), maxdd_intra: r2(ddi),
      trades: cl.length, profit_factor: gl > 0 ? r2(gw / gl, 3) : null, liquidations: cl.filter((p) => p.tr.liq).length });
    prevEnd = s[s.length - 1].v;
  }
  return out;
}

const EVENTS = [['2024-08-05', 'обвал 05.08.2024'], ['2025-04-07', 'тарифный обвал 07.04.2025'], ['2025-10-10', 'каскад ликвидаций 10–11.10.2025']];
function events(series, worst) {
  return EVENTS.map(([d, label]) => {
    const k = Math.floor(Date.parse(d + 'T00:00:00Z') / DAY);
    const s = series.filter((x) => x.day >= k - 3 && x.day <= k + 3);
    if (s.length < 2) return { label, date: d, covered: false };
    const before = series.find((x) => x.day === k - 4) || s[0];
    const lo = Math.min(...s.map((x) => Math.min(x.v, worst.get(x.day) ?? x.v)));
    return { label, date: d, covered: true, ret: r2((s[s.length - 1].v / before.v - 1) * 100, 1), worst: r2((lo / before.v - 1) * 100, 1) };
  });
}

function run(strats, L, x, capital, label) {
  const sim = simulate(strats, L, { ...x, capital });
  if (sim.series.length < 2) return null;
  const it = intraday(strats, sim, capital);
  const out = { label, ...stats(sim.series, it.worst, sim.done, capital), ...sim.st, max_open: it.maxOpen,
    max_margin_share: r2(it.maxMarginShare * 100, 1), gap_loss: Object.fromEntries(Object.entries(it.gaps).map(([k, v]) => [k, r2(v * 100, 1)])),
    years_in_run: byYear(sim.series, it.worst, sim.done, capital), events: events(sim.series, it.worst),
    per: strats.map((s, i) => ({ pair: s.pair, id: s.id, entries: sim.per[i].entries, pnl: Math.round(sim.per[i].pnl), liquidations: sim.per[i].liq,
      capped_liquidity: sim.per[i].capped_liquidity, stop_beyond_liq: sim.per[i].stop_beyond_liq,
      profit_factor: sim.per[i].loss > 0 ? r2(sim.per[i].win / sim.per[i].loss, 3) : null })),
    curve: sim.series.map((p) => [p.day, Math.round(p.v), Math.round(Math.min(p.v, it.worst.get(p.day) ?? p.v))]) };
  return out;
}

function pooledMode(o) {
  const appr = JSON.parse(fs.readFileSync(o.approvals, 'utf8'));
  const levs = String(o.lev || '7,8').split(',').map(Number);
  const stressLev = String(o['stress-lev'] || '7,8').split(',').map(Number);
  const fromMs = Date.parse(o.from + 'T00:00:00Z'), toMs = o.to ? Date.parse(o.to + 'T00:00:00Z') : Infinity;
  const capital = +(o.capital || 1000), mcN = +(o.mc || 0);
  const base = { fromMs, toMs, liqShare: 0.05, cm: 1 };
  const res = { created: new Date().toISOString(), approvals: o.approvals, capital, from: o.from, to: o.to || null, by: {}, stress: {}, scratch: {}, mc: {} };
  const { strats, missing } = loadStrategies(o, appr, levs, 1, 0, fromMs);
  res.missing = missing; res.n = strats.length;
  res.strategies = strats.map((s) => ({ pair: s.pair, id: s.id, strategy: s.strategy, timeframe: s.timeframe, source: s.source, mmr_pct: s.mmr,
    tiers: !!s.tiers, market: !!s.market, data_to: new Date(s.to).toISOString().slice(0, 10) }));
  for (const L of levs) {
    res.by[L] = run(strats, L, base, capital, `${L}x`);
    const b = res.by[L];
    console.log(`${o.approvals} ${L}x: x${b.multiple} cagr ${b.cagr} dd ${b.maxdd}/${b.maxdd_intra} pf ${b.profit_factor} liq ${b.liquidations}`);
  }
  // every year again from the same capital
  for (const L of stressLev) {
    res.scratch[L] = [];
    const y0 = new Date(fromMs).getUTCFullYear(), y1 = new Date(Math.min(toMs, Date.now()) - 1).getUTCFullYear();
    for (let y = y0 + 1; y <= y1; y++) {
      const f = Date.UTC(y, 0, 1), t = Math.min(toMs, Date.UTC(y + 1, 0, 1));
      const r = run(strats, L, { ...base, fromMs: f, toMs: t }, capital, `${y}`);
      if (!r) continue;
      delete r.curve; delete r.years_in_run; delete r.per;
      res.scratch[L].push({ year: y, ...r });
    }
  }
  // stresses at the trading leverages
  const variants = [['costs_x2', { cm: 2 }, 2, 0], ['costs_x2_liq2_5', { cm: 2, liqShare: 0.025 }, 2, 0], ['late_1bar', {}, 1, 1]];
  for (const [name, over, cm, delay] of variants) {
    const ss = cm === 1 && !delay ? strats : loadStrategies(o, appr, stressLev, cm, delay, fromMs).strats;
    res.stress[name] = {};
    for (const L of stressLev) {
      const r = run(ss, L, { ...base, ...over }, capital, name);
      delete r.curve;
      res.stress[name][L] = r;
      console.log(`${name} ${L}x: x${r.multiple} dd ${r.maxdd}/${r.maxdd_intra} liq ${r.liquidations}`);
    }
  }
  // Monte Carlo: every entry missed with probability 10 % (lost signals, outages), mcN wallets
  for (const L of stressLev) {
    if (!mcN) break;
    const fin = [], dd = [], ddi = [], liq = [];
    for (let k = 0; k < mcN; k++) {
      const sim = simulate(strats, L, { ...base, capital, skip: 0.1, seed: 1000 + k });
      const it = intraday(strats, sim, capital);
      const d = ddOf(sim.series, it.worst);
      fin.push(sim.series[sim.series.length - 1].v / capital); dd.push(d.dd); ddi.push(d.ddi); liq.push(sim.st.liquidations);
    }
    const q = (a, p) => { const s = a.slice().sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.floor(p * s.length))]; };
    res.mc[L] = { sims: mcN, skip: 0.1, final_q05: r2(q(fin, 0.05), 2), final_q50: r2(q(fin, 0.5), 2), final_q95: r2(q(fin, 0.95), 2),
      dd_intra_q50: r2(q(ddi, 0.5)), dd_intra_q95: r2(q(ddi, 0.95)), dd_intra_max: r2(Math.max(...ddi)), p_loss: r2(fin.filter((x) => x < 1).length / mcN * 100, 1),
      liq_q50: q(liq, 0.5), liq_max: Math.max(...liq) };
  }
  return res;
}

// ------------------------------------------------------------------ MNT family: grid, walk-forward, CPCV / PBO, DSR, decoys
function normInv(p) {   // Acklam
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
function normCdf(x) { const t = 1 / (1 + 0.2316419 * Math.abs(x)); const y = 1 - 0.3989422804014327 * Math.exp(-x * x / 2) * t * (0.319381530 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429)))); return x >= 0 ? y : 1 - y; }
function moments(r) {
  const n = r.length, mu = r.reduce((a, b) => a + b, 0) / n;
  let m2 = 0, m3 = 0, m4 = 0;
  for (const x of r) { const d = x - mu; m2 += d * d; m3 += d * d * d; m4 += d * d * d * d; }
  m2 /= n; m3 /= n; m4 /= n;
  const sd = Math.sqrt(m2);
  return { n, mu, sd, sr: sd > 0 ? mu / sd : 0, skew: sd > 0 ? m3 / sd ** 3 : 0, kurt: sd > 0 ? m4 / sd ** 4 : 3 };
}
// Deflated Sharpe ratio (Bailey & López de Prado 2014): the chance that the true Sharpe is above the best of N trials by luck
function dsr(r, srVar, N) {
  const m = moments(r), g = 0.5772156649;
  const sr0 = N > 1 ? Math.sqrt(srVar) * ((1 - g) * normInv(1 - 1 / N) + g * normInv(1 - 1 / (N * Math.E))) : 0;
  const den = Math.sqrt(Math.max(1e-12, 1 - m.skew * m.sr + (m.kurt - 1) / 4 * m.sr * m.sr));
  return { dsr: r2(normCdf((m.sr - sr0) * Math.sqrt(m.n - 1) / den), 4), sr_ann: r2(m.sr * Math.sqrt(365), 2), sr0_ann: r2(sr0 * Math.sqrt(365), 2),
    skew: r2(m.skew, 2), kurt: r2(m.kurt, 2), days: m.n, trials: N };
}

function runOne(d, iv, strat, params, exits, from, to, cm) {
  const st = { ...S.settings(exits, d), sizing: 'fixed', sizeValue: 1e4, capital: 1e4 };
  if (cm && cm !== 1) for (const k of ['takerFee', 'makerFee', 'slippage']) st[k] = st[k] * cm;
  return E.run(d, strat, params, st, { from, to, iv, fundBar: d._fund });
}

function familyMode(o) {
  const pair = o.pair || 'MNT/USDT:USDT';
  const data = loadBybit(o, pair, '2h');
  if (!data) throw Error('no Bybit 2h candles for ' + pair);
  const toMs = o.to ? Date.parse(o.to + 'T00:00:00Z') : Infinity;
  const d0 = data.d;
  let n = d0.t.length; while (n > 0 && d0.t[n - 1] >= toMs) n--;
  const d = Object.fromEntries(['t', 'o', 'h', 'l', 'c', 'v'].map((k) => [k, d0[k].slice(0, n)]));
  if (d0._fund) d._fund = d0._fund.slice(0, n);
  const from = WARM, to = n - 1, iv = data.iv;
  const ext = E.STRATEGIES.find((x) => x.id === 'external_frozen');
  const grid = [];
  for (const fast of [8, 10, 12, 14, 16, 18, 20, 24]) for (const slow of [26, 30, 34, 40, 48, 56, 64]) for (const signal of [6, 9, 12, 15])
    for (const adx of [0, 15, 20, 25, 30]) for (const ex of [[2, 2, 3], [2.5, 3, 3]])
      grid.push({ fast, slow, signal, adx, exits: { sl: ex[0], tp: ex[1], tr: ex[2], hold: 500 } });
  const key = (g) => `${g.fast}/${g.slow}/${g.signal} adx${g.adx} ${g.exits.sl}/${g.exits.tp}/${g.exits.tr}`;
  const NEW = '14/34/9 adx20 2/2/3', OLD = '18/48/9 adx0 2.5/3/3';
  const days = [];
  for (let i = from; i <= to; i++) { const k = Math.floor(d.t[i] / DAY); if (days[days.length - 1] !== k) days.push(k); }
  const dayIx = new Map(days.map((k, j) => [k, j]));
  const R = [], meta = [];
  const T0 = Date.now();
  for (const g of grid) {
    const params = g.adx ? { model: 'macd_adx', fast: g.fast, slow: g.slow, signal: g.signal, zero: 1, adx: g.adx } : { model: 'macd', fast: g.fast, slow: g.slow, signal: g.signal, zero: 1 };
    const r = runOne(d, iv, ext, params, g.exits, from, to, 1);
    const ret = new Float64Array(days.length);
    let prev = r.bt.eq[0];
    for (let k = 1; k < r.bt.eq.length; k++) {
      const i = from + k, j = dayIx.get(Math.floor(d.t[i] / DAY));
      if (j != null) ret[j] += (r.bt.eq[k] - prev) / 1e4;
      prev = r.bt.eq[k];
    }
    R.push(ret);
    const tr = r.bt.trades;
    const gw = tr.reduce((a, t) => a + Math.max(0, t.pnl), 0), gl = tr.reduce((a, t) => a + Math.max(0, -t.pnl), 0);
    meta.push({ key: key(g), ...g, trades: tr.length, net: r2(tr.reduce((a, t) => a + t.pnl, 0) / 1e4 * 100, 1), pf: gl > 0 ? r2(gw / gl, 3) : null,
      dd: r2(r.m.maxDD, 2), tr: tr.map((t) => [t.xt, t.pnl / 1e4]) });
  }
  console.log(`family: ${grid.length} configurations on ${days.length} days, ${(Date.now() - T0) / 1000} s`);
  const iNew = meta.findIndex((m) => m.key === NEW), iOld = meta.findIndex((m) => m.key === OLD);
  const M = grid.length, D = days.length;
  const srOf = (r, js) => { let s = 0, s2 = 0, c = 0; for (const j of js) { s += r[j]; s2 += r[j] * r[j]; c++; } const mu = s / c, v = s2 / c - mu * mu; return v > 0 ? mu / Math.sqrt(v) : 0; };
  // ---- parameter stability around the new configuration (±1 grid step in each entry parameter, its own exits)
  const axes = { fast: [8, 10, 12, 14, 16, 18, 20, 24], slow: [26, 30, 34, 40, 48, 56, 64], signal: [6, 9, 12, 15], adx: [0, 15, 20, 25, 30] };
  const neighbours = (c) => meta.filter((m) => m.exits.sl === c.exits.sl && m.exits.tp === c.exits.tp && m.exits.tr === c.exits.tr && m.key !== c.key
    && Object.keys(axes).every((a) => Math.abs(axes[a].indexOf(m[a]) - axes[a].indexOf(c[a])) <= 1));
  const stab = (c) => { const nb = neighbours(c); const ok = nb.filter((m) => m.net > 0 && (m.pf || 0) >= 1.3); return { n: nb.length, ok: ok.length, share: r2(ok.length / Math.max(1, nb.length), 3), median_pf: r2(nb.map((m) => m.pf || 0).sort((a, b) => a - b)[Math.floor(nb.length / 2)], 3) }; };
  // ADX threshold sweep with the new configuration's MACD and exits
  const adxSweep = [0, 10, 15, 18, 20, 22, 25, 30, 35].map((a) => {
    const params = a ? { model: 'macd_adx', fast: 14, slow: 34, signal: 9, zero: 1, adx: a } : { model: 'macd', fast: 14, slow: 34, signal: 9, zero: 1 };
    const r = runOne(d, iv, ext, params, { sl: 2, tp: 2, tr: 3, hold: 500 }, from, to, 1);
    const tr = r.bt.trades, gw = tr.reduce((x, t) => x + Math.max(0, t.pnl), 0), gl = tr.reduce((x, t) => x + Math.max(0, -t.pnl), 0);
    return { adx: a, trades: tr.length, net: r2(tr.reduce((x, t) => x + t.pnl, 0) / 1e4 * 100, 1), pf: gl > 0 ? r2(gw / gl, 3) : null, dd: r2(r.m.maxDD, 2) };
  });
  const exitSweep = [];
  for (const sl of [1.5, 2, 2.5, 3]) for (const tp of [1.5, 2, 3, 4]) for (const trl of [0, 2, 3, 4]) {
    const r = runOne(d, iv, ext, { model: 'macd_adx', fast: 14, slow: 34, signal: 9, zero: 1, adx: 20 }, { sl, tp, tr: trl, hold: 500 }, from, to, 1);
    const tr = r.bt.trades, gw = tr.reduce((x, t) => x + Math.max(0, t.pnl), 0), gl = tr.reduce((x, t) => x + Math.max(0, -t.pnl), 0);
    exitSweep.push({ sl, tp, tr: trl, trades: tr.length, net: r2(tr.reduce((x, t) => x + t.pnl, 0) / 1e4 * 100, 1), pf: gl > 0 ? r2(gw / gl, 3) : null });
  }
  // ---- per calendar year and costs × 2, both MNT configurations alone (1x, fixed position)
  const single = {};
  for (const [name, i] of [['new', iNew], ['old', iOld]]) {
    const g = grid[i];
    const params = g.adx ? { model: 'macd_adx', fast: g.fast, slow: g.slow, signal: g.signal, zero: 1, adx: g.adx } : { model: 'macd', fast: g.fast, slow: g.slow, signal: g.signal, zero: 1 };
    const one = (cm, dly) => {
      const r = runOne(d, iv, strategyOf({ strategy: 'external_frozen' }, dly), params, g.exits, from, to, cm);
      const tr = r.bt.trades, gw = tr.reduce((x, t) => x + Math.max(0, t.pnl), 0), gl = tr.reduce((x, t) => x + Math.max(0, -t.pnl), 0);
      // drawdown inside the positions: each bar of a trade marked at its adverse extreme (the exit bar at the exit price),
      // against the peak of the equity marked at the closes
      const worstEq = Float64Array.from(r.bt.eq);
      let cashBefore = 1e4;
      for (const t of tr) {
        for (let i = t.ei; i < t.xi; i++) {
          const adv = t.dir > 0 ? d.l[i] : d.h[i];
          const w = cashBefore + t.notional * t.dir * (adv / t.ep - 1);
          if (i - from >= 0 && i - from < worstEq.length) worstEq[i - from] = Math.min(worstEq[i - from], w);
        }
        cashBefore += t.pnl;
      }
      let peak = -Infinity, ddi = 0;
      for (let k = 0; k < worstEq.length; k++) { peak = Math.max(peak, r.bt.eq[k]); if (peak > 0) ddi = Math.max(ddi, 1 - worstEq[k] / peak); }
      const years = {};
      for (const t of tr) { const y = new Date(t.xt).getUTCFullYear(); const z = years[y] || (years[y] = { trades: 0, net: 0, gw: 0, gl: 0 }); z.trades++; z.net += t.pnl / 1e4 * 100; z.gw += Math.max(0, t.pnl); z.gl += Math.max(0, -t.pnl); }
      return { trades: tr.length, net: r2(tr.reduce((x, t) => x + t.pnl, 0) / 1e4 * 100, 1), pf: gl > 0 ? r2(gw / gl, 3) : null, dd_close: r2(r.m.maxDD, 2), dd_intra: r2(ddi * 100, 2),
        win: r2(tr.filter((t) => t.pnl > 0).length / Math.max(1, tr.length) * 100, 1),
        years: Object.fromEntries(Object.entries(years).map(([y, z]) => [y, { trades: z.trades, net: r2(z.net, 1), pf: z.gl > 0 ? r2(z.gw / z.gl, 3) : null }])) };
    };
    single[name] = { key: meta[i].key, base: one(1, 0), costs_x2: one(2, 0), late_1bar: one(1, 1), stability: stab(meta[i]) };
  }
  // ---- deflated Sharpe: variance of the Sharpe ratio across the grid; trials: this grid and ChatGPT's mass search
  const allJ = Array.from({ length: D }, (_, j) => j);
  const srs = R.map((r) => srOf(r, allJ));
  const mu = srs.reduce((a, b) => a + b, 0) / M, srVar = srs.reduce((a, b) => a + (b - mu) ** 2, 0) / (M - 1);
  const DSR = {};
  for (const [name, i] of [['new', iNew], ['old', iOld]]) DSR[name] = { grid: dsr(Array.from(R[i]), srVar, M), chatgpt: dsr(Array.from(R[i]), srVar, 791200) };
  const rankAll = (i) => 1 + srs.filter((s) => s > srs[i]).length;
  // ---- CPCV / PBO (combinatorially symmetric cross-validation, Bailey et al. 2016): 16 blocks, 8 in-sample, 2 days purged at
  // each block edge; the best in-sample configuration's out-of-sample rank among all; the new vs the old configuration
  const NB = 16, purge = 2, blocks = [];
  for (let b = 0; b < NB; b++) { const a = Math.floor(b * D / NB) + purge, z = Math.floor((b + 1) * D / NB) - purge; blocks.push([a, z]); }
  const agg = R.map((r) => blocks.map(([a, z]) => { let s = 0, s2 = 0; for (let j = a; j < z; j++) { s += r[j]; s2 += r[j] * r[j]; } return [s, s2, z - a]; }));
  const combos = [];
  (function rec(start, pick) { if (pick.length === NB / 2) { combos.push(pick.slice()); return; } for (let b = start; b < NB; b++) { pick.push(b); rec(b + 1, pick); pick.pop(); } })(0, []);
  let below = 0, newBeatsOld = 0, newPos = 0, oldPos = 0;
  const logits = [], newRanks = [];
  const sr = (i, set) => { let s = 0, s2 = 0, c = 0; for (const b of set) { const x = agg[i][b]; s += x[0]; s2 += x[1]; c += x[2]; } const m = s / c, v = s2 / c - m * m; return v > 0 ? m / Math.sqrt(v) : 0; };
  for (const isSet of combos) {
    const oos = []; for (let b = 0; b < NB; b++) if (!isSet.includes(b)) oos.push(b);
    let best = 0, bestV = -Infinity;
    const oosSr = new Float64Array(M);
    for (let i = 0; i < M; i++) { const v = sr(i, isSet); if (v > bestV) { bestV = v; best = i; } oosSr[i] = sr(i, oos); }
    let worse = 0; for (let i = 0; i < M; i++) if (oosSr[i] < oosSr[best]) worse++;
    const w = (worse + 0.5) / (M + 1);
    const lam = Math.log(w / (1 - w));
    logits.push(lam); if (lam <= 0) below++;
    if (oosSr[iNew] > oosSr[iOld]) newBeatsOld++;
    if (oosSr[iNew] > 0) newPos++; if (oosSr[iOld] > 0) oldPos++;
    let wn = 0; for (let i = 0; i < M; i++) if (oosSr[i] < oosSr[iNew]) wn++;
    newRanks.push(wn / (M - 1));
  }
  const cpcv = { blocks: NB, in_sample: NB / 2, purge_days: purge, splits: combos.length, pbo: r2(below / combos.length, 3),
    p_new_beats_old_oos: r2(newBeatsOld / combos.length, 3), p_new_oos_positive: r2(newPos / combos.length, 3), p_old_oos_positive: r2(oldPos / combos.length, 3),
    new_oos_percentile_median: r2(newRanks.slice().sort((a, b) => a - b)[Math.floor(newRanks.length / 2)], 3) };
  // ---- walk-forward of the choice: every quarter, the configuration with the best Sharpe on the past 12 months, traded the next quarter
  const qStart = [];
  for (let y = 2024; y <= 2026; y++) for (const m of [0, 3, 6, 9]) { const t = Date.UTC(y, m, 1); if (t >= d.t[from] + 365 * DAY && t < d.t[to]) qStart.push(t); }
  const wf = [];
  const stitch = { chosen: [], fresh: [], new: [], old: [] };
  for (const q of qStart) {
    const q1 = Math.min(Date.UTC(new Date(q).getUTCFullYear(), new Date(q).getUTCMonth() + 3, 1), d.t[to]);
    const trainJ = [], testJ = [];
    for (let j = 0; j < D; j++) { const t = days[j] * DAY; if (t >= q - 365 * DAY && t < q) trainJ.push(j); else if (t >= q && t < q1) testJ.push(j); }
    if (!testJ.length) continue;
    let best = 0, bestV = -Infinity;
    for (let i = 0; i < M; i++) { const nTr = meta[i].tr.filter(([xt]) => xt >= q - 365 * DAY && xt < q).length; if (nTr < 10) continue; const v = srOf(R[i], trainJ); if (v > bestV) { bestV = v; best = i; } }
    const sum = (i) => testJ.reduce((a, j) => a + R[i][j], 0) * 100;
    const med = (() => { const xs = R.map((r) => testJ.reduce((a, j) => a + r[j], 0) * 100).sort((a, b) => a - b); return xs[Math.floor(xs.length / 2)]; })();
    wf.push({ quarter: new Date(q).toISOString().slice(0, 7), chosen: meta[best].key, chosen_adx: grid[best].adx, chosen_ret: r2(sum(best), 1),
      new_ret: r2(sum(iNew), 1), old_ret: r2(sum(iOld), 1), grid_median_ret: r2(med, 1), new_train_rank: (() => { let k = 1; for (let i = 0; i < M; i++) if (srOf(R[i], trainJ) > srOf(R[iNew], trainJ)) k++; return k; })() });
    for (const j of testJ) { stitch.chosen.push(R[best][j]); stitch.new.push(R[iNew][j]); stitch.old.push(R[iOld][j]); }
  }
  const wfSum = (a) => ({ ret: r2(a.reduce((x, y) => x + y, 0) * 100, 1), sharpe: r2(moments(a).sr * Math.sqrt(365), 2) });
  // ---- decoy histories: the two configurations on 1 000 block-shuffled copies of MNT's own 2h history (the company's luck test)
  const K = +(o.decoys || 1000), dec = { new: 0, old: 0 };
  const realSr = { new: srs[iNew], old: srs[iOld] };
  const block = 24 * 7 / 2 | 0;   // one week of 2h bars
  for (let k = 0; k < K; k++) {
    const m = Math.floor(n / block), dd = S.decoySeries(d, S.permutation(m, 7000 + k), block);
    if (d._fund) dd._fund = d._fund;
    for (const [name, i] of [['new', iNew], ['old', iOld]]) {
      const g = grid[i];
      const params = g.adx ? { model: 'macd_adx', fast: g.fast, slow: g.slow, signal: g.signal, zero: 1, adx: g.adx } : { model: 'macd', fast: g.fast, slow: g.slow, signal: g.signal, zero: 1 };
      const r = runOne(dd, iv, ext, params, g.exits, from, to, 1);
      const ret = new Float64Array(D); let prev = r.bt.eq[0];
      for (let q = 1; q < r.bt.eq.length; q++) { const j = dayIx.get(Math.floor(d.t[from + q] / DAY)); if (j != null) ret[j] += (r.bt.eq[q] - prev) / 1e4; prev = r.bt.eq[q]; }
      if (srOf(ret, allJ) >= realSr[name]) dec[name]++;
    }
  }
  const decoys = { histories: K, block_bars: block, p_new: r2((1 + dec.new) / (1 + K), 4), p_old: r2((1 + dec.old) / (1 + K), 4),
    holm_new_grid: r2(Math.min(1, (1 + dec.new) / (1 + K) * M), 3), bonferroni_new_chatgpt: r2(Math.min(1, (1 + dec.new) / (1 + K) * 791200), 3) };
  return { created: new Date().toISOString(), pair, from: new Date(d.t[from]).toISOString().slice(0, 10), to: new Date(d.t[to]).toISOString().slice(0, 10),
    configurations: M, days: D, new: meta[iNew].key, old: meta[iOld].key, rank_of_new_by_sharpe: rankAll(iNew), rank_of_old_by_sharpe: rankAll(iOld),
    single, adx_sweep: adxSweep, exit_sweep: exitSweep, dsr: DSR, sr_var_daily: srVar, cpcv, walk_forward: { quarters: wf, chosen: wfSum(stitch.chosen), new: wfSum(stitch.new), old: wfSum(stitch.old),
      new_positive_quarters: wf.filter((w) => w.new_ret > 0).length, chosen_with_adx: wf.filter((w) => w.chosen_adx > 0).length },
    decoys, top: meta.slice().sort((a, b) => (b.pf || 0) - (a.pf || 0)).slice(0, 15).map(({ tr, ...m }) => m),
    heat: meta.filter((m) => m.signal === 9 && m.exits.sl === 2 && m.exits.tp === 2).map(({ tr, exits, ...m }) => m) };
}

// ------------------------------------------------------------------ every strategy's parameter neighbourhood (1x, Bybit candles)
function robustMode(o) {
  const appr = JSON.parse(fs.readFileSync(o.approvals, 'utf8'));
  const toMs = o.to ? Date.parse(o.to + 'T00:00:00Z') : Infinity;
  const out = [];
  for (const [pair, sid] of Object.entries(appr.approved || {})) {
    const c = (appr.coins[pair] || []).find((x) => x.id === sid);
    const data = c && (loadBybit(o, pair, c.timeframe) || load(o, pair, c.timeframe));
    if (!data) { out.push({ pair, id: sid, missing: true }); continue; }
    const d = data.d; let n = d.t.length; while (n > 0 && d.t[n - 1] >= toMs) n--;
    let from = WARM; const by = data.bybitFrom || d.t[0]; while (from < n - 1 && d.t[from] < by) from++;
    const strat = E.STRATEGIES.find((x) => x.id === c.strategy);
    const numeric = Object.entries(c.params).filter(([k, v]) => typeof v === 'number' && !['zero', 'upper', 'exitS'].includes(k));
    const variants = [{ p: { ...c.params }, x: { ...c.exits } }];
    for (const [k, v] of numeric) for (const f of [0.8, 0.9, 1.1, 1.2]) {
      let w = v * f; w = Number.isInteger(v) ? Math.round(w) : +w.toFixed(2);
      if (w === v || w <= 0) continue;
      variants.push({ p: { ...c.params, [k]: w }, x: { ...c.exits }, axis: k });
    }
    for (const k of ['sl', 'tp', 'tr']) for (const f of [0.8, 1.2]) if (c.exits[k] > 0) variants.push({ p: { ...c.params }, x: { ...c.exits, [k]: +(c.exits[k] * f).toFixed(2) }, axis: k });
    const res = variants.map((v) => {
      const p = S.symmetric(c.strategy, { ...v.p });
      if (strat.valid && !strat.valid(p)) return null;
      const st = { ...S.settings(v.x, d), sizing: 'fixed', sizeValue: 1e4, capital: 1e4 };
      const r = E.run(d, strat, p, st, { from, to: n - 1, iv: data.iv, fundBar: d._fund });
      const tr = r.bt.trades, gw = tr.reduce((a, t) => a + Math.max(0, t.pnl), 0), gl = tr.reduce((a, t) => a + Math.max(0, -t.pnl), 0);
      const daily = new Map();
      for (let q = 1; q < r.bt.eq.length; q++) { const k = Math.floor(d.t[from + q] / DAY); daily.set(k, (daily.get(k) || 0) + (r.bt.eq[q] - r.bt.eq[q - 1]) / 1e4); }
      return { axis: v.axis || null, trades: tr.length, net: tr.reduce((a, t) => a + t.pnl, 0) / 1e4 * 100, pf: gl > 0 ? gw / gl : null, daily: [...daily.values()] };
    }).filter(Boolean);
    const self = res[0], nb = res.slice(1);
    const srs = res.map((r) => moments(r.daily).sr);
    const m = srs.reduce((a, b) => a + b, 0) / srs.length, v = srs.reduce((a, b) => a + (b - m) ** 2, 0) / Math.max(1, srs.length - 1);
    // trials of the search that found it: ChatGPT's mass search (MNT, SUI; Market Lab's count for the new MNT is unknown – the same
    // upper bound), our single-asset searches (research/single-pooled.json: 2 056 checks 2h–12h, 535 on 1h)
    const ext = c.strategy === 'external_frozen' || String(c.source_id || '').startsWith('gpt-') || /ChatGPT/.test(c.verdict || '');
    const trials = ext ? 791200 : c.timeframe === '1h' ? 535 : 2056;
    out.push({ pair, id: sid, timeframe: c.timeframe, from: new Date(d.t[from]).toISOString().slice(0, 10), trades: self.trades, net: r2(self.net, 1), pf: r2(self.pf, 3),
      neighbours: nb.length, share_ok: r2(nb.filter((r) => r.net > 0 && (r.pf || 0) >= 1.3).length / Math.max(1, nb.length), 3),
      share_profitable: r2(nb.filter((r) => r.net > 0).length / Math.max(1, nb.length), 3), worst_pf: r2(Math.min(...nb.map((r) => r.pf || 0)), 3),
      dsr: dsr(self.daily, Math.max(v, 1e-8), trials), dsr_note: 'Sharpe variance from the neighbourhood (a lower bound of the search variance)' });
    console.log(`robust ${pair}: pf ${r2(self.pf, 2)} ok ${out[out.length - 1].share_ok} dsr ${out[out.length - 1].dsr.dsr}`);
  }
  return { created: new Date().toISOString(), approvals: o.approvals, strategies: out };
}

function main() {
  const o = opts();
  const mode = o.mode || 'pooled';
  const res = mode === 'family' ? familyMode(o) : mode === 'robust' ? robustMode(o) : pooledMode(o);
  fs.mkdirSync(path.dirname(o.out), { recursive: true });
  fs.writeFileSync(o.out, JSON.stringify(res));
}

if (require.main === module) main();
module.exports = { simulate, intraday, ddOf, dsr, moments, normInv, normCdf, maxNotional, tierMmr };

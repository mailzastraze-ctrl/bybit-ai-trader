/* One portfolio for all the demo's strategies – a common wallet («единая портфельная модель»;
 * research/portfolio-pooled/protocol.json).
 *
 * Owner, 07.12.2026: «Реализуй единую портфельную модель для всех 12 стратегий: общий депозит, маржа на новый вход — 1/N
 * текущего реализованного капитала. Прибыль и убытки каждой стратегии пропорционально распределяются между всеми через общий
 * кошелёк. После убытка или ликвидации стратегия при следующем входе снова получает 1/N капитала … Учитывай доступную маржу,
 * ликвидность, комиссии, фандинг и биржевые лимиты. Пересчитай всю историю … перебрав плечи 1–7x с шагом 0,5x.»
 *
 * 1. Each strategy's trades at leverage L come from the engine of every exam with a fixed position (isolated margin, the
 *    symbol's tier-1 maintenance margin, liquidation on the bar's extreme, fees, slippage, funding) – the trades and their
 *    return on the position do not depend on the wallet, only on L (liquidations).
 * 2. One wallet replays them in time order: a new entry gets margin = realized wallet / N (no unrealized profit or loss),
 *    never more than the free margin (wallet − margins of the open positions); position = margin × L, capped by Bybit's
 *    risk-limit tiers (the largest position its tiers allow at L) and by liquidity (share of the previous hour's Bybit
 *    turnover); a square-root market impact (daily volatility × √(position ÷ daily turnover), each side) is charged.
 *    A close or liquidation books its result into the wallet; the strategy's next entry gets 1/N of the new wallet.
 * 3. Daily equity = wallet + the open positions' value at the day's close.
 *
 *   node screener/pooled.js --approvals F --h1 DIR --bybit DIR --cache DIR --limits F --from YYYY-MM-DD
 *        --capital 57744 --lev 1,1.5,…,7 [--liq-share 0.05] [--exclude MNT] --out F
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
const NOTIONAL = 1e6;   // the engine's fixed position (returns are taken per unit of position)

function opts() {
  const a = process.argv.slice(2), o = {};
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = a[i + 1];
  return o;
}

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

// Bybit's 2h candles of the screen's cache: hourly turnover (USDT), daily turnover and daily volatility before a time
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
    hourTurnover(t) {   // the last complete 2h candle before t, per hour
      let lo = 0, hi = d.t.length - 1, k = -1;
      while (lo <= hi) { const mid = (lo + hi) >> 1; if (d.t[mid] + 2 * H <= t) { k = mid; lo = mid + 1; } else hi = mid - 1; }
      return k >= 0 ? turn[k] / 2 : null;
    },
    day(t) { const k = Math.floor(t / DAY) - 1; return { vol: vol.get(k), turn: dturn.get(k) }; },
  };
}

function maxNotional(tiers, L) {   // the largest position Bybit's risk-limit tiers allow at leverage L
  if (!tiers || !tiers.length) return Infinity;
  let best = 0;
  for (const [limit, , maxLev] of tiers) if (maxLev >= L && limit > best) best = limit;
  return best;
}

function trades(c, data, L, mmr, start) {
  const { d, iv } = data;
  let from = WARM;
  while (from < d.t.length - 1 && d.t[from] < start) from++;
  const strat = E.STRATEGIES.find((x) => x.id === c.strategy);
  const st = { ...S.settings(c.exits, d), leverage: L, liquidation: true, mmr, marginMode: 'isolated',
    sizing: 'fixed', sizeValue: NOTIONAL, capital: 1e15 };
  const r = E.run(d, strat, S.symmetric(c.strategy, { ...c.params }), st, { from, to: d.t.length - 1, iv, fundBar: d._fund });
  const list = r.bt.trades.map((t) => ({ et: t.et, xt: t.xt, dir: t.dir, ep: t.ep, r: t.pnl / t.notional, liq: t.reason === 'liq' }));
  list.fromT = d.t[from];
  return list;
}

function closes(d) {   // day → last close of the strategy's own series
  const m = new Map();
  for (let i = 0; i < d.t.length; i++) m.set(Math.floor(d.t[i] / DAY), d.c[i]);
  return m;
}

function simulate(strats, L, o, capital, liqShare) {
  const N = strats.length;
  const ev = [];
  // at one timestamp: closes first, then opens, then the closes of trades opened and closed in that same bar
  strats.forEach((s, i) => s.by[L].forEach((t, k) => { ev.push([t.et, 1, i, k]); ev.push([t.xt, t.xt <= t.et ? 2 : 0, i, k]); }));
  ev.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  let W = capital;
  const open = new Map();   // strategy → {margin, notional, ep, dir, cost, k}
  const st = { entries: 0, skipped_busy: 0, skipped_no_margin: 0, capped_exchange: 0, capped_liquidity: 0, liquidations: 0, impact: 0, fees_funding: 0 };
  const per = strats.map(() => ({ entries: 0, capped_liquidity: 0, capped_exchange: 0, hour: [], used: [], pnl: 0 }));
  const start = Math.max(...strats.map((s) => s.from)), end = Math.min(...strats.map((s) => s.to));
  const d0 = Math.floor(start / DAY) + 1, d1 = Math.floor(end / DAY);
  const series = [];
  let e = 0;
  for (let day = d0; day <= d1; day++) {
    const dayEnd = (day + 1) * DAY;
    while (e < ev.length && ev[e][0] < dayEnd) {
      const [t, kind, i, k] = ev[e++];
      const isOpen = kind === 1;
      const s = strats[i], tr = s.by[L][k];
      if (!isOpen) {
        const p = open.get(i);
        if (!p || p.k !== k) continue;
        open.delete(i);
        const pnl = tr.r * p.notional - p.cost;
        W += pnl;
        per[i].pnl += pnl;
        st.impact += p.cost;
        if (tr.liq) st.liquidations++;
        continue;
      }
      if (t < start || open.has(i) || W <= 0) { st.skipped_busy++; continue; }
      const used = [...open.values()].reduce((a, p) => a + p.margin, 0);
      let margin = Math.min(W / N, W - used);
      if (!(margin > 1)) { st.skipped_no_margin++; continue; }
      let notional = margin * L;
      const capX = maxNotional(s.tiers, L);
      if (notional > capX) { notional = capX; st.capped_exchange++; per[i].capped_exchange++; }
      const m = s.market;
      const hour = m && m.hourTurnover(t);
      const want = notional;
      if (hour != null) per[i].hour.push(hour);
      if (hour != null && liqShare > 0 && notional > liqShare * hour) { notional = Math.max(0, liqShare * hour); st.capped_liquidity++; per[i].capped_liquidity++; }
      if (!(notional > 1)) { st.skipped_no_margin++; continue; }
      margin = notional / L;
      const dm = m && m.day(t);
      const impact = dm && dm.vol > 0 && dm.turn > 0 ? dm.vol * Math.sqrt(notional / dm.turn) : 0;
      open.set(i, { margin, notional, ep: tr.ep, dir: tr.dir, cost: notional * impact * 2, k });
      st.entries++; per[i].entries++; per[i].used.push(want > 0 ? notional / want : 1);
    }
    let eq = W;
    for (const [i, p] of open) {
      const c = strats[i].close.get(day);
      if (c > 0 && p.ep > 0) eq += Math.max(-p.margin, p.notional * p.dir * (c / p.ep - 1));
    }
    series.push({ day, v: eq });
  }
  const med = (a) => { if (!a.length) return null; const s = a.slice().sort((x, y) => x - y); return s[Math.floor(s.length / 2)]; };
  st.per = strats.map((s, i) => ({ pair: s.pair, entries: per[i].entries, capped_liquidity: per[i].capped_liquidity, capped_exchange: per[i].capped_exchange,
    median_hour_turnover: Math.round(med(per[i].hour) || 0), median_size_used: +(med(per[i].used) || 0).toFixed(3), pnl: Math.round(per[i].pnl) }));
  return { series, st, final_wallet: W };
}

function stats(series) {
  let peak = series[0].v, dd = 0;
  for (const x of series) { if (x.v > peak) peak = x.v; if (peak > 0) dd = Math.max(dd, 1 - x.v / peak); }
  const years = (series[series.length - 1].day - series[0].day) / 365.25;
  const final = series[0].v > 0 ? Math.max(0, series[series.length - 1].v / series[0].v) : 0;
  const months = new Map();
  for (const x of series) months.set(new Date(x.day * DAY).toISOString().slice(0, 7), x.v);
  let prev = series[0].v;
  const mret = [];
  for (const v of months.values()) { mret.push(prev > 0 ? v / prev - 1 : -1); prev = v; }
  const daily = [];
  for (let i = 1; i < series.length; i++) if (series[i - 1].v > 0) daily.push(series[i].v / series[i - 1].v - 1);
  const mu = daily.reduce((a, b) => a + b, 0) / Math.max(1, daily.length);
  const sd = Math.sqrt(daily.reduce((a, b) => a + (b - mu) ** 2, 0) / Math.max(1, daily.length - 1));
  const cagr = years > 0 && final > 0 ? (Math.pow(final, 1 / years) - 1) * 100 : -100;
  return { final: +final.toFixed(4), cagr: +cagr.toFixed(2), maxdd: +(dd * 100).toFixed(2), calmar: dd > 0 ? +(cagr / (dd * 100)).toFixed(3) : null,
    sharpe: sd > 0 ? +(mu / sd * Math.sqrt(365)).toFixed(2) : null, worst_month: +(Math.min(...mret) * 100).toFixed(2),
    neg_months: mret.filter((r) => r < 0).length, months: mret.length, years: +years.toFixed(2) };
}

function main() {
  const o = opts();
  const appr = JSON.parse(fs.readFileSync(o.approvals, 'utf8'));
  const limits = o.limits && fs.existsSync(o.limits) ? JSON.parse(fs.readFileSync(o.limits, 'utf8')) : {};
  const levs = String(o.lev || '1,2').split(',').map(Number);
  const start = Date.parse(o.from + 'T00:00:00Z');
  const capital = +(o.capital || 57744), liqShare = o['liq-share'] != null ? +o['liq-share'] : 0.05;
  const exclude = new Set(String(o.exclude || '').split(',').filter(Boolean));
  const strats = [], missing = [];
  for (const [pair, sid] of Object.entries(appr.approved || {})) {
    if (exclude.has(pair.split('/')[0])) continue;
    const c = (appr.coins[pair] || []).find((x) => x.id === sid);
    const data = c && load(o, pair, c.timeframe);
    if (!data) { missing.push(pair); continue; }
    const lim = limits[pair] || {};
    const mmr = lim.mmr_pct != null ? +lim.mmr_pct : 2;
    const s = { pair, id: sid, strategy: c.strategy, timeframe: c.timeframe, source: data.source, mmr, tiers: lim.tiers || null,
      market: market(o, pair), close: closes(data.d), by: {}, from: start, to: data.d.t[data.d.t.length - 1] };
    for (const L of levs) s.by[L] = trades(c, data, L, mmr, start);
    s.from = Math.max(start, s.by[levs[0]].fromT || start);
    strats.push(s);
  }
  const out = { created: new Date().toISOString(), capital, liq_share: liqShare, from: o.from, missing, n: strats.length, by: {},
    strategies: strats.map((s) => ({ pair: s.pair, id: s.id, strategy: s.strategy, timeframe: s.timeframe, source: s.source, mmr_pct: s.mmr,
      tiers: !!s.tiers, market: !!s.market, trades: Object.fromEntries(levs.map((L) => [L, s.by[L].length])) })) };
  for (const L of levs) {
    const sim = simulate(strats, L, o, capital, liqShare);
    out.by[L] = { ...stats(sim.series), ...sim.st, impact: Math.round(sim.st.impact), final_usdt: Math.round(sim.series[sim.series.length - 1].v),
      from_day: new Date(sim.series[0].day * DAY).toISOString().slice(0, 10), to_day: new Date(sim.series[sim.series.length - 1].day * DAY).toISOString().slice(0, 10),
      curve: sim.series.filter((_, i) => i % 7 === 0 || i === sim.series.length - 1).map((x) => [x.day, Math.round(x.v)]) };
    const b = out.by[L];
    console.log(`${L}x: x${b.final} cagr ${b.cagr} % maxdd ${b.maxdd} % calmar ${b.calmar} liq ${b.liquidations} entries ${b.entries} ` +
      `no-margin ${b.skipped_no_margin} cap-exch ${b.capped_exchange} cap-liq ${b.capped_liquidity}`);
  }
  fs.mkdirSync(path.dirname(o.out), { recursive: true });
  fs.writeFileSync(o.out, JSON.stringify(out));
}

if (require.main === module) main();

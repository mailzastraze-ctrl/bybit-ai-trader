/* The demo's strategies at higher leverage on history («плечо 7x»; research/leverage7/protocol.json).
 *
 * Owner, 07.12.2026: «Протестируй систему из 12 стратегий при 7 плече на истории, если всё в норме ставь 7 плечо.»
 * Every approved strategy (config/demo-approvals.json) runs on its own timeframe with 1/N of the capital as isolated
 * margin at leverage L – the bot's equal-margin mode – with the engine of every exam: fees, slippage, funding, and
 * liquidation when the bar's extreme reaches the liquidation price at the symbol's tier-1 maintenance margin (the bar's
 * last-price extreme is harsher than Bybit's mark price). The sleeves compound on their own; a liquidated sleeve stays
 * dead (harsher than the bot's pooled wallet). The portfolio is their mean, day by day, on the common window.
 *
 *   node screener/leverage.js --approvals config/demo-approvals.json --h1 DIR --bybit DIR --mmr FILE --from YYYY-MM-DD
 *        --lev 1,2,5,7 --out FILE
 *   --h1:    PAIR__all.json, 1h candles of the same asset (Binance; Bybit funding in the Bybit window)
 *   --bybit: PAIR__recent.json, Bybit's own 2h candles and funding (assets without a Binance market)
 *   --to YYYY-MM-DD: the window ends before it (a calendar year); --exclude MNT,SUI: leave these assets out
 */
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('./engine.js');
const S = require('./screen.js');
const P = require('./prehistory.js');

const WARM = 300;
const TFM = { '1h': 60, '2h': 120, '4h': 240, '6h': 360, '12h': 720 };
const DAY = 864e5;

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

function daily(d, eq, from) {   // day index → equity at the day's last bar
  const out = new Map();
  for (let i = 0; i < eq.length; i++) out.set(Math.floor(d.t[from + i] / DAY), eq[i]);
  return out;
}

function stats(series) {   // [{day, v}] → final, cagr, maxdd, months
  let peak = series[0].v, dd = 0;
  for (const x of series) { if (x.v > peak) peak = x.v; if (peak > 0) dd = Math.max(dd, 1 - x.v / peak); }
  const years = (series[series.length - 1].day - series[0].day) / 365.25;
  const final = series[0].v > 0 ? Math.max(0, series[series.length - 1].v / series[0].v) : 0;
  const months = new Map();
  for (const x of series) { const m = new Date(x.day * DAY).toISOString().slice(0, 7); if (!months.has(m)) months.set(m, [x.v, x.v]); months.get(m)[1] = x.v; }
  const mret = [...months.entries()].map(([m, [a, b]]) => [m, a > 0 ? b / a - 1 : -1]);
  // a month's return from the previous month's last value
  let prev = series[0].v;
  for (const row of mret) { const end = months.get(row[0])[1]; row[1] = prev > 0 ? end / prev - 1 : -1; prev = end; }
  return { final: +final.toFixed(4), cagr: years > 0 && final > 0 ? +((Math.pow(final, 1 / years) - 1) * 100).toFixed(2) : -100,
    maxdd: +(dd * 100).toFixed(2), months: mret.length, neg_months: mret.filter(([, r]) => r < 0).length,
    worst_month: +(Math.min(...mret.map(([, r]) => r)) * 100).toFixed(2), years: +years.toFixed(2) };
}

function main() {
  const o = opts();
  const appr = JSON.parse(fs.readFileSync(o.approvals, 'utf8'));
  const mmr = o.mmr && fs.existsSync(o.mmr) ? JSON.parse(fs.readFileSync(o.mmr, 'utf8')) : {};
  const levs = String(o.lev || '1,2,5,7').split(',').map(Number);
  const start = Date.parse(o.from + 'T00:00:00Z');
  const end = o.to ? Date.parse(o.to + 'T00:00:00Z') : Infinity;
  const exclude = new Set(String(o.exclude || '').split(',').filter(Boolean));
  const rows = [];
  for (const [pair, sid] of Object.entries(appr.approved || {})) {
    if (exclude.has(pair.split('/')[0])) continue;
    const c = (appr.coins[pair] || []).find((x) => x.id === sid);
    const data = c && load(o, pair, c.timeframe);
    if (!data) { rows.push({ pair, id: sid, missing: true }); continue; }
    const { d, iv, source } = data;
    let from = WARM;
    while (from < d.t.length - 1 && d.t[from] < start) from++;
    let to = d.t.length - 1;
    while (to > from && d.t[to] >= end) to--;
    const strat = E.STRATEGIES.find((x) => x.id === c.strategy);
    const params = S.symmetric(c.strategy, { ...c.params });
    const atr = E.ta.atr(d.h, d.l, d.c, 14);
    const m = mmr[pair] != null ? +mmr[pair] : 2;
    const res = { pair, id: sid, strategy: c.strategy, timeframe: c.timeframe, source, mmr_pct: m, from: d.t[from], to: d.t[to], by: {} };
    for (const L of levs) {
      const st = { ...S.settings(c.exits, d), leverage: L, liquidation: true, mmr: m, marginMode: 'isolated' };
      const r = E.run(d, strat, params, st, { from, to, iv, fundBar: d._fund });
      const trades = r.bt.trades;
      const liqDist = Math.max(0, 1 / L - m / 100);
      let beyond = 0;
      for (const t of trades) {
        const a = atr[Math.max(0, t.ei - 1)];
        if (Number.isFinite(a) && t.ep > 0 && (c.exits.sl * a) / t.ep > liqDist) beyond++;
      }
      const eq = r.bt.eq;
      res.by[L] = { trades: trades.length, liq: trades.filter((t) => t.reason === 'liq').length, stop_beyond_liq: beyond,
        final: +(r.bt.final / 10000).toFixed(4), maxdd: +r.m.maxDD.toFixed(2), cagr: +r.m.cagr.toFixed(2), pf: +Math.min(r.m.pf, 99).toFixed(3),
        ruined: !!r.bt.ruined, _daily: daily(d, eq, from) };
    }
    rows.push(res);
  }
  const ok = rows.filter((r) => !r.missing);
  const out = { created: new Date().toISOString(), window_from: o.from, strategies: [], portfolio: {}, missing: rows.filter((r) => r.missing).map((r) => r.pair) };
  if (ok.length) {
    const d0 = Math.max(...ok.map((r) => Math.floor(r.from / DAY) + 1));
    const d1 = Math.min(...ok.map((r) => Math.floor(r.to / DAY)));
    for (const L of levs) {
      const series = [];
      const last = ok.map(() => null);
      for (let day = d0; day <= d1; day++) {
        let sum = 0;
        ok.forEach((r, i) => {
          const v = r.by[L]._daily.get(day);
          if (v != null) last[i] = v;
          const base = r.by[L]._base ?? (r.by[L]._base = (() => { for (let k = d0; k <= d1; k++) { const x = r.by[L]._daily.get(k); if (x != null) return x; } return 10000; })());
          const v2 = (last[i] ?? base) / base;
          sum += Number.isFinite(v2) && v2 > 0 ? v2 : 0;   // a wiped sleeve (equity ≤ 0) counts as 0
        });
        series.push({ day, v: sum / ok.length });
      }
      out.portfolio[L] = { ...stats(series), from_day: new Date(d0 * DAY).toISOString().slice(0, 10), to_day: new Date(d1 * DAY).toISOString().slice(0, 10),
        liquidations: ok.reduce((s, r) => s + r.by[L].liq, 0), sleeves_wiped: ok.filter((r) => r.by[L].maxdd >= 90 || r.by[L].ruined).map((r) => r.pair),
        curve: series.filter((_, i) => i % 7 === 0 || i === series.length - 1).map((x) => [x.day, +x.v.toFixed(4)]) };
    }
  }
  for (const r of rows) {
    const x = { ...r, by: {} };
    for (const [L, v] of Object.entries(r.by || {})) { const { _daily, _base, ...keep } = v; x.by[L] = keep; }
    out.strategies.push(x);
  }
  fs.mkdirSync(path.dirname(o.out), { recursive: true });
  fs.writeFileSync(o.out, JSON.stringify(out));
  for (const L of levs) {
    const p = out.portfolio[L];
    if (p) console.log(`${L}x: x${p.final} cagr ${p.cagr} % maxdd ${p.maxdd} % liq ${p.liquidations} wiped ${p.sleeves_wiped.join(',') || '-'}`);
  }
}

if (require.main === module) main();

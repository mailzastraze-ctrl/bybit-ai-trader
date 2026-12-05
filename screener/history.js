/* Backtest history of every universe configuration (owner, 29.11.2026: "proper charts and trade
 * histories of every strategy on the backtest").
 *
 * For every configuration of research/universe/best.json whose candles are in --data (one shard of
 * the universe screen's candle cache), re-run the owner's engine exactly as the screen judged it –
 * the same rule, parameters, exits, fees, slippage and funding, 100 % of capital at 1x – over the
 * screen's whole record (bar 300 → the last closed candle) and keep every trade and the equity curve.
 * The figures in «Монеты» (PF, return a year, drawdown) come from this same engine run, so the trade
 * list adds up to them. Trades after the screen's date were not seen by it (out of sample).
 *
 * Read-only: it changes no desk, no screen and no trade.
 *
 *   node history.js --best research/universe/best.json --data work/uni/candles --out FILE
 */
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('./engine.js');
const S = require('./screen.js');

const WARM = 300;          // as screen.js: indicators warm up on the first 300 bars
const CURVE_POINTS = 600;  // equity curve points kept per configuration

function seriesFile(pair, tf) { // as aitrader.research.universe.series_file
  let b = pair;
  for (const ch of ['/', ' ', '.', '@', '$', '+', ':']) b = b.split(ch).join('_');
  return `${b}__${tf}.json`;
}

const r6 = (v) => (Number.isFinite(v) ? +v.toPrecision(8) : null);
const r2 = (v) => (Number.isFinite(v) ? +v.toFixed(2) : null);
const r3 = (v) => (Number.isFinite(v) ? +v.toFixed(3) : null);

/** One configuration on its series → compact trades, equity curve and the engine's metrics. */
function backtestOne(d, cfg, capital) {
  const tfMin = (S.SWING_TF[cfg.timeframe] || (cfg.timeframe === '1h' ? 60 : 0));
  const strat = E.STRATEGIES.find((x) => x.id === cfg.strategy);
  if (!tfMin || !strat) return { ok: false, error: `unknown ${cfg.strategy} ${cfg.timeframe}` };
  const n = d.c.length;
  if (n <= WARM + 10) return { ok: false, error: 'not enough candles' };
  const iv = String(tfMin);
  const settings = {...S.settings(cfg.exits, d), timeExitAtOpen: cfg.exits.hold_at_open === true};
  const options = {from: WARM, to: n - 1, iv, fundBar: d._fund};
  const r = E.run(d, strat, cfg.params, settings, options);
  const cap = capital || 10000;
  // [entry ms, exit ms, short, entry px, exit px, return % of capital, reason, fees %, funding %, bars]
  // fees and funding as a share of the position (≈ of capital: the engine trades 100 % of it)
  const trades = r.bt.trades.map((t) => [t.et, t.xt, t.dir < 0 ? 1 : 0, r6(t.ep), r6(t.xp), r3(t.pct), t.reason,
    r3(t.notional > 0 ? t.fees / t.notional * 100 : 0), r3(t.notional > 0 ? t.fund / t.notional * 100 : 0), t.bars]);
  const eq = r.bt.eq, step = Math.max(1, Math.ceil(eq.length / CURVE_POINTS)), curve = [];
  for (let i = 0; i < eq.length; i += step) curve.push([d.t[WARM + i], r3((eq[i] / cap - 1) * 100)]);
  curve.push([d.t[n - 1], r3((eq[eq.length - 1] / cap - 1) * 100)]);
  const m = r.m;
  let recent;
  if (cfg.id?.startsWith('owner-')) {
    const cutoff = d.t[n - 1] + tfMin * 60_000 - 90 * 86_400_000;
    const from = Math.max(WARM, d.t.findIndex(t => t >= cutoff));
    const last = E.run(d, strat, cfg.params, settings, {...options, from}).m;
    recent = {trades: last.trades, pf: r3(last.pf)};
  }
  return {
    ok: true, from: d.t[WARM], to: d.t[n - 1], bars: n - WARM, trades, curve, recent,
    metrics: { trades: m.trades, pf: r3(m.pf), net: r2(m.netPct), cagr: r2(m.cagr), dd: r2(m.maxDD), win: r2(m.winRate),
      sharpe: r3(m.sharpe), tpm: r2(m.tradesPerMonth), days: r2(m.days), avg: r3(m.expectancyPct), best: r2(m.best),
      worst: r2(m.worst), long_n: m.longN, short_n: m.shortN, fees: r2(m.fees / cap * 100),
      funding: r2(m.funding / cap * 100), bh: r2(m.bhPct), max_cons_loss: m.maxConsL, hold_h: r2(m.avgHoldH) },
  };
}

function history(best, dataDir) {
  const out = [];
  const created = Date.parse(best.created || '') || null;
  for (const pair of Object.keys(best.coins || {}).sort()) {
    for (const cfg of best.coins[pair] || []) {
      const screenAt = typeof cfg.screen_at === 'number' ? cfg.screen_at : (Date.parse(cfg.screen_at || '') || created);
      const file = path.join(dataDir, seriesFile(pair, cfg.timeframe));
      if (!fs.existsSync(file)) continue;   // another shard's coin
      const tfMin = (S.SWING_TF[cfg.timeframe] || (cfg.timeframe === '1h' ? 60 : 0));
      const base = { id: cfg.id, pair, timeframe: cfg.timeframe, strategy: cfg.strategy, name: cfg.name,
        params: cfg.params, exits: cfg.exits, holdout_from: cfg.holdout_from || null, screen_at: Number.isFinite(screenAt) ? screenAt : null, run_id: best.run_id || null };
      try {
        const d = tfMin ? S.withFunding(JSON.parse(fs.readFileSync(file, 'utf8')), file, String(tfMin)) : null;
        out.push({ ...base, ...(d ? backtestOne(d, cfg) : { ok: false, error: `timeframe ${cfg.timeframe}` }) });
      } catch (e) {
        out.push({ ...base, ok: false, error: String(e && e.message || e).slice(0, 200) });
      }
    }
  }
  return out;
}

function main() {
  const a = process.argv.slice(2), o = {};
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = a[i + 1];
  const best = JSON.parse(fs.readFileSync(o.best, 'utf8'));
  const res = history(best, o.data || '.');
  fs.mkdirSync(path.dirname(o.out), { recursive: true });
  fs.writeFileSync(o.out, JSON.stringify({ created: new Date().toISOString(), best_created: best.created, results: res }));
  const ok = res.filter((r) => r.ok);
  console.log(`backtest history: ${ok.length} configurations, ${ok.reduce((s, r) => s + r.trades.length, 0)} trades, ` +
    `${res.length - ok.length} failed`);
}

if (require.main === module) main();
module.exports = { backtestOne, history, seriesFile, WARM };

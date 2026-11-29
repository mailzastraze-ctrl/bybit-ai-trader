/* Desk diagnostic (patch 29.11.2026): what does each experiment-2 desk earn on?
 *
 * For every configuration of research/universe/best.json whose candles are in --data, re-run the
 * owner's engine on the window of the screen's full record (bar 300 → last bar) and split the
 * profit on the bar path into the coin's drift and the strategy's timing:
 *
 *     Σ e·r  =  n·ē·r̄  +  Σ (e − ē)(r − r̄)        e = position (−1, 0, +1), r = bar return
 *              drift      timing
 *
 * The decoys of the screen (daily blocks shuffled in time) keep a coin's drift and destroy its
 * timing, so a desk that lives on drift passes them as easily as the real history. Read-only: it
 * changes no desk, no screen and no trade.
 *
 *   node diagnose.js --best research/universe/best.json --data work/uni/candles --out FILE
 */
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('./engine.js');
const S = require('./screen.js');

const WARM = 300;

function seriesFile(pair, tf) { // as aitrader.research.universe.series_file
  let b = pair;
  for (const ch of ['/', ' ', '.', '@', '$', '+', ':']) b = b.split(ch).join('_');
  return `${b}__${tf}.json`;
}

function median(a) {
  const x = a.filter((v) => Number.isFinite(v)).sort((p, q) => p - q);
  if (!x.length) return null;
  const m = Math.floor(x.length / 2);
  return x.length % 2 ? x[m] : (x[m - 1] + x[m]) / 2;
}

/** Drift/timing split of one configuration on one series (exported for the tests). */
function decompose(d, trades, from) {
  const n = d.c.length, e = new Float64Array(n);
  for (const tr of trades) for (let i = tr.ei + 1; i <= tr.xi && i < n; i++) e[i] = tr.dir > 0 ? 1 : -1;
  let m = 0, se = 0, sr = 0, ser = 0, nl = 0, ns = 0;
  for (let i = Math.max(1, from + 1); i < n; i++) {
    const r = d.c[i] / d.c[i - 1] - 1;
    if (!Number.isFinite(r)) continue;
    m++; se += e[i]; sr += r; ser += e[i] * r;
    if (e[i] > 0) nl++; else if (e[i] < 0) ns++;
  }
  if (!m) return null;
  const drift = m * (se / m) * (sr / m);
  return { bars: m, total: ser, drift, timing: ser - drift, timeLong: nl / m, timeShort: ns / m };
}

function turnoverPerDay(d, tfMin, days) { // median quote turnover per day over the last `days`
  const perDay = Math.round(1440 / tfMin), n = d.c.length, sums = [];
  for (let k = 0; k < days; k++) {
    const hi = n - k * perDay, lo = hi - perDay;
    if (lo < 0) break;
    let s = 0;
    for (let i = lo; i < hi; i++) s += d.c[i] * d.v[i];
    sums.push(s);
  }
  return median(sums);
}

function diagnose(best, dataDir) {
  const rows = [];
  for (const pair of best.order || []) {
    (best.coins[pair] || []).forEach((cfg, rank) => {
      const file = path.join(dataDir, seriesFile(pair, cfg.timeframe));
      const tfMin = S.SWING_TF[cfg.timeframe];
      const strat = E.STRATEGIES.find((x) => x.id === cfg.strategy);
      if (!tfMin || !strat || !fs.existsSync(file)) return;
      const iv = String(tfMin);
      const d = S.withFunding(JSON.parse(fs.readFileSync(file, 'utf8')), file, iv);
      if (d.c.length <= WARM + 10) return;
      const r = E.run(d, strat, cfg.params, S.settings(cfg.exits, d), { from: WARM, to: d.c.length - 1, iv, fundBar: d._fund });
      const parts = decompose(d, r.bt.trades, WARM);
      if (!parts) return;
      let pl = 0, ps = 0, nl = 0, ns = 0;
      for (const t of r.bt.trades) { if (t.dir > 0) { pl += t.pnl; nl++; } else { ps += t.pnl; ns++; } }
      const cap = 10000;
      rows.push({
        pair, rank, id: cfg.id, strategy: cfg.strategy, timeframe: cfg.timeframe, beats_luck: !!cfg.beats_luck,
        trades: r.m.trades, engine_net_pct: +r.m.netPct.toFixed(2), hold_pct: +((d.c[d.c.length - 1] / d.c[WARM] - 1) * 100).toFixed(2),
        path_total: +parts.total.toFixed(4), drift: +parts.drift.toFixed(4), timing: +parts.timing.toFixed(4),
        drift_share: parts.total > 0 ? +(parts.drift / parts.total).toFixed(3) : null,
        time_long: +parts.timeLong.toFixed(3), time_short: +parts.timeShort.toFixed(3),
        long_trades: nl, short_trades: ns, pnl_long_pct: +(pl / cap * 100).toFixed(2), pnl_short_pct: +(ps / cap * 100).toFixed(2),
        turnover_usd_day: Math.round(turnoverPerDay(d, tfMin, 90) || 0),
      });
    });
  }
  return rows;
}

if (require.main === module) {
  const a = process.argv.slice(2), opt = {};
  for (let i = 0; i < a.length; i += 2) opt[a[i].replace(/^--/, '')] = a[i + 1];
  const best = JSON.parse(fs.readFileSync(opt.best, 'utf8'));
  const rows = fs.existsSync(opt.data) ? diagnose(best, opt.data) : [];
  fs.writeFileSync(opt.out, JSON.stringify({ screen_run: best.run_id || '', created: new Date().toISOString(), rows }));
  console.log(`desk diagnostic: ${rows.length} configurations (${rows.filter((x) => x.rank === 0).length} desks)`);
}

module.exports = { decompose, diagnose, seriesFile, turnoverPerDay };

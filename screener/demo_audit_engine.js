/* Demo audit, engine side (owner, 07.12.2026: «Проверить точное соответствие реальных входов/выходов оригинальной логике
 * всех 11 стратегий. Отсутствие пропущенных, ложных и повторных сигналов.»). For every audited configuration: its entry
 * and exit signals and the engine's own trades on Bybit's final candles of its timeframe since --from (the research
 * engine = the strategy's original logic). scripts/demo_audit.py compares them with the bot's trades and its Python
 * signals. Read-only.
 *
 *   node screener/demo_audit_engine.js --rows F --cache DIR --from YYYY-MM-DDTHH:MM --out F
 *   F (rows): [{id, pair, strategy, timeframe, params, exits}, …]
 */
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('./engine.js');
const S = require('./screen.js');
const P = require('./prehistory.js');

const TFM = { '15m': 15, '1h': 60, '2h': 120, '4h': 240, '6h': 360, '12h': 720 };

function opts() {
  const a = process.argv.slice(2), o = {};
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = a[i + 1];
  return o;
}

function main() {
  const o = opts();
  const rows = JSON.parse(fs.readFileSync(o.rows, 'utf8'));
  const from = Date.parse(o.from.length > 10 ? o.from + ':00Z' : o.from + 'T00:00:00Z');
  const out = [];
  for (const c of rows) {
    const f = path.join(o.cache, `${P.base(c.pair)}__${c.timeframe}.json`);
    if (!fs.existsSync(f)) { out.push({ id: c.id, pair: c.pair, missing: true }); continue; }
    const raw = JSON.parse(fs.readFileSync(f, 'utf8'));
    const d = Object.fromEntries(['t', 'o', 'h', 'l', 'c', 'v'].map((k) => [k, raw[k].map(Number)]));
    const ff = path.join(o.cache, `${P.base(c.pair)}__funding.json`);
    if (fs.existsSync(ff)) { const x = JSON.parse(fs.readFileSync(ff, 'utf8')); if (x.t && x.t.length) d._fund = E.prepare(d, x.t.map(Number), x.r.map(Number), String(TFM[c.timeframe])).fundBar; }
    const strat = E.STRATEGIES.find((x) => x.id === c.strategy);
    const p = S.symmetric(c.strategy, { ...c.params });
    const tf = TFM[c.timeframe] * 60e3;
    // start the engine ~600 candles before the window (indicators warmed up, a position open at the start is seen)
    let i0 = 0; while (i0 < d.t.length - 1 && d.t[i0] < from - 600 * tf) i0++;
    const st = { ...S.settings(c.exits, d), sizing: 'fixed', sizeValue: 1e4, capital: 1e4 };
    const r = E.run(d, strat, p, st, { from: Math.max(300, i0), to: d.t.length - 1, iv: String(TFM[c.timeframe]), fundBar: d._fund });
    const sg = r.signals, sig = [];
    for (let i = 0; i < d.t.length; i++) {
      const close = d.t[i] + tf;
      if (close < from) continue;
      if (sg.longEntry[i]) sig.push([close, 1, 'entry']);
      if (sg.shortEntry[i]) sig.push([close, -1, 'entry']);
      if (sg.longExit[i]) sig.push([close, 1, 'exit']);
      if (sg.shortExit[i]) sig.push([close, -1, 'exit']);
    }
    // ATR(14) of every candle (the bot's stop uses the signal candle's ATR)
    const atr = E.ta.atr(d.h, d.l, d.c, 14);
    out.push({ id: c.id, pair: c.pair, timeframe: c.timeframe, last_candle: d.t[d.t.length - 1], signals: sig,
      trades: r.bt.trades.filter((t) => t.xt + tf >= from || t.et >= from).map((t) => ({ et: t.et, ep: t.ep, xt: t.xt, xp: t.xp, dir: t.dir, reason: t.reason,
        atr: atr[t.ei - 1], sd: t.sd })),
      atr: Object.fromEntries(d.t.map((t, i) => [t, atr[i]]).filter(([t]) => t >= from - 3 * tf)) });
  }
  fs.writeFileSync(o.out, JSON.stringify(out));
}

if (require.main === module) main();

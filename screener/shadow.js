/* Shadow of MACD 12h on the top-80 («тень MACD 12h»; research/shadow/protocol.json).
 *
 * Owner, 06.12.2026: «пусть пока торгует то что у меня торговало. Но новые результаты нужно придумать как использовать
 * во благо развития компании» → the shadow: the MACD 12h rules that held on other coins' early history and recent Bybit
 * years, frozen, recorded forward on every screened coin without trading. The same engine run as the backtests, on the
 * daily screen's own Bybit candles (each rule's timeframe, with Bybit funding); only trades entered at or after the protocol's start
 * count, a trade still open at the last candle is marked at its close.
 *
 *   node screener/shadow.js --protocol research/shadow/protocol.json --data work/uni/candles --out FILE
 */
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('./engine.js');
const S = require('./screen.js');

const WARM = 300;

function main() {
  const a = process.argv.slice(2), o = {};
  for (let i = 0; i < a.length; i += 2) o[a[i].replace(/^--/, '')] = a[i + 1];
  const proto = JSON.parse(fs.readFileSync(o.protocol, 'utf8'));
  const start = Date.parse(proto.start.slice(0, 20));
  const out = { created: new Date().toISOString(), start, pairs: {} };
  const TF = { '2h': 120, '4h': 240, '6h': 360, '12h': 720 };
  const bases = fs.readdirSync(o.data).filter((f) => f.endsWith('__12h.json')).map((f) => f.replace(/__12h\.json$/, ''));
  for (const b of bases) {
    const series = {};   // timeframe → candles with funding (each rule runs on its own timeframe)
    const load = (tf) => {
      if (series[tf] !== undefined) return series[tf];
      const file = path.join(o.data, `${b}__${tf}.json`);
      let d = null;
      try { d = JSON.parse(fs.readFileSync(file, 'utf8')); S.withFunding(d, file, String(TF[tf])); } catch (e) { d = null; }
      series[tf] = d && d.c.length > WARM + 2 ? d : null;
      return series[tf];
    };
    const d12 = load('12h');
    if (!d12) continue;
    const f2 = path.join(o.data, `${b}__2h.json`);
    let turnover = null;
    if (fs.existsSync(f2)) {   // USDT a day over the last 30 days (as scripts/prehistory_data.py)
      const h = JSON.parse(fs.readFileSync(f2, 'utf8')), k = Math.max(0, h.c.length - 360);
      turnover = 0;
      for (let i = k; i < h.c.length; i++) turnover += (+h.c[i]) * (+h.v[i]);
      turnover = Math.round(turnover / 30);
    }
    const n12 = d12.c.length;
    const row = { turnover, last: d12.t[n12 - 1], last_close: d12.c[n12 - 1], variants: {} };
    for (const v of proto.variants) {
      const d = load(v.timeframe);
      if (!d) continue;
      const n = d.c.length, strat = E.STRATEGIES.find((x) => x.id === v.strategy);
      const params = S.FAMILY[strat.id] ? S.symmetric(strat.id, { ...v.params }) : { ...v.params };
      const r = E.run(d, strat, params, S.settings(v.exits, d), { from: WARM, to: n - 1, iv: String(TF[v.timeframe]), fundBar: d._fund });
      // [entry ms, exit ms, short, entry px, exit px, result % of the coin's capital, reason ('end' = still open)]
      row.variants[v.id] = r.bt.trades.filter((t) => t.et >= start)
        .map((t) => [t.et, t.xt, t.dir < 0 ? 1 : 0, +t.ep.toPrecision(8), +t.xp.toPrecision(8), +t.pct.toFixed(3), t.reason]);
    }
    out.pairs[b] = row;
  }
  fs.mkdirSync(path.dirname(o.out), { recursive: true });
  fs.writeFileSync(o.out, JSON.stringify(out));
  console.log(`shadow: ${Object.keys(out.pairs).length} coins, start ${new Date(start).toISOString()}`);
}

if (require.main === module) main();

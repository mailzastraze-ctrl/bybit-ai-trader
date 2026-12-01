// «Классика»: long hourly history from Dukascopy (free, gold since 2003) – the same source as the
// owner's StrategyQuant test. Needs `npm i dukascopy-node` in the working directory.
//   node classic/duka.js --out work/classic/series [--only xauusd]
'use strict';
const fs = require('fs');
const path = require('path');

// id → [name, from, Bybit symbol whose funding stands in for the cost of holding]
const DUKA = {
  xauusd: ['Золото (XAU/USD)', '2003-05-05', 'XAUUSDT'],
  xagusd: ['Серебро (XAG/USD)', '2003-08-01', 'XAGUSDT'],
  usa500idxusd: ['S&P 500', '2012-01-01', 'SPYUSDT'],
  usatechidxusd: ['Nasdaq 100', '2012-01-01', 'QQQUSDT'],
  ussc2000idxusd: ['Малые акции США (Russell 2000)', '2012-01-01', 'IWMUSDT'],
  nvdaususd: ['NVIDIA', '2015-01-01', 'NVDAUSDT'],
  tslaususd: ['Tesla', '2015-01-01', 'TSLAUSDT'],
  aaplususd: ['Apple', '2015-01-01', 'AAPLUSDT'],
  msftususd: ['Microsoft', '2015-01-01', 'MSFTUSDT'],
  amznususd: ['Amazon', '2015-01-01', 'AMZNUSDT'],
  btcusd: ['Биткоин (с 2017, Dukascopy)', '2017-05-01', 'BTCUSDT'],
  ethusd: ['Эфир (с 2017, Dukascopy)', '2017-12-01', 'ETHUSDT'],
};

async function one(lib, id, from, to) {
  const rows = [];
  // year by year: a failed year is retried once and never costs the others
  for (let y = new Date(from).getUTCFullYear(); y <= to.getUTCFullYear(); y++) {
    const a = new Date(Math.max(Date.UTC(y, 0, 1), Date.parse(from))), z = new Date(Math.min(Date.UTC(y + 1, 0, 1), to.getTime()));
    if (a >= z) continue;
    for (let k = 0; k < 2; k++) {
      try {
        const r = await lib.getHistoricalRates({ instrument: id, dates: { from: a, to: z }, timeframe: 'h1', priceType: 'bid',
          format: 'json', volumes: true, ignoreFlats: true, batchSize: 15, pauseBetweenBatchesMs: 300 });
        rows.push(...r);
        break;
      } catch (e) { if (k) console.log(`${id} ${y}: ${String(e.message || e).slice(0, 160)}`); }
    }
  }
  rows.sort((p, q) => p.timestamp - q.timestamp);
  const out = { t: [], o: [], h: [], l: [], c: [], v: [] };
  let last = -1;
  for (const r of rows) {
    if (r.timestamp <= last || !(r.high > 0)) continue;
    last = r.timestamp;
    out.t.push(r.timestamp); out.o.push(r.open); out.h.push(r.high); out.l.push(r.low); out.c.push(r.close); out.v.push(r.volume || 0);
  }
  return out;
}

async function main() {
  const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
  const dir = arg('--out'), only = arg('--only', '');
  const lib = require(path.resolve('node_modules/dukascopy-node'));
  fs.mkdirSync(dir, { recursive: true });
  const to = new Date(Math.floor(Date.now() / 3600e3) * 3600e3 - 3600e3);
  const assets = [];
  for (const [id, [name, from, bybit]] of Object.entries(DUKA)) {
    if (only && !only.split(',').includes(id)) continue;
    const t0 = Date.now();
    const file = `duka_${id}.json`, fpath = path.join(dir, file);
    const old = fs.existsSync(fpath) ? JSON.parse(fs.readFileSync(fpath, 'utf8')) : null;   // cached: only the new hours
    const since = old && old.t.length ? new Date(old.t[old.t.length - 1] + 3600e3).toISOString() : from;
    let s;
    try { s = await one(lib, id, since, to); } catch (e) { console.log(`${id}: ${e.message}`); s = { t: [], o: [], h: [], l: [], c: [], v: [] }; }
    if (old) for (const k of ['t', 'o', 'h', 'l', 'c', 'v']) s[k] = old[k].concat(s[k]);
    if (!s.t.length) { console.log(`${id}: no candles`); continue; }
    fs.writeFileSync(fpath, JSON.stringify(s));
    assets.push({ id: id.toUpperCase(), name, source: 'Dukascopy', file, funding: bybit });
    console.log(`${id}: ${s.t.length} hours ${new Date(s.t[0]).toISOString().slice(0, 10)} → ${new Date(s.t[s.t.length - 1]).toISOString().slice(0, 10)} (${((Date.now() - t0) / 1000).toFixed(0)} s)`);
  }
  fs.writeFileSync(path.join(dir, 'assets_duka.json'), JSON.stringify(assets, null, 1));
}

main().catch((e) => { console.error(e); process.exit(1); });

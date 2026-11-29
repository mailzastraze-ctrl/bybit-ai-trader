// Parity helper for tests: the engine's own entry/exit signals for one rule on given candles,
// optionally with entry filters (screener/combo.js).
// Usage: node screener/parity.js <candles.json> <strategy id> '<params json>' ['<filters json>']
const fs = require('fs');
const E = require('./engine.js');
const C = require('./combo.js');
const [file, id, pjson, fjson] = process.argv.slice(2);
const d = JSON.parse(fs.readFileSync(file, 'utf8'));
const base = E.getBuiltin(id);
const strat = fjson ? C.wrap(base, JSON.parse(fjson), d.btc ? { btc: d.btc } : null) : base;
const p = E.paramsWithDefaults ? E.paramsWithDefaults(base, JSON.parse(pjson)) : JSON.parse(pjson);
const sg = E.normalizeSignals(strat.signals(d, p, E.ta), d.c.length);
const bits = (a) => Array.from(a, (v) => (v ? 1 : 0));
process.stdout.write(JSON.stringify({ le: bits(sg.longEntry), se: bits(sg.shortEntry), lx: bits(sg.longExit), sx: bits(sg.shortExit) }));

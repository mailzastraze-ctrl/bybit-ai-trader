'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [baseline, fixtures, output] = process.argv.slice(2).map(p => path.resolve(p));
const current = path.resolve(__dirname, '../..');
const from = (root, name) => require(path.join(root, 'screener', 'auto', name));
const fixture = require(path.join(fixtures, 'ETHUSDT-103-continuation.json'));
const D = from(current, 'data'), G = from(current, 'genome'), L = from(current, 'lib');
const random = L.mulberry32(20261223);
const genome = Array.from({length: 192}, () => G.random(random, {pair: 'ETHUSDT', tf: '1h', kind: 'combo'}));
const signals = [baseline, current].map(root => from(root, 'evalr').signalsOf);
const series = signals.map(() => D.series({d: fixture}, '1h'));
const fields = ['longEntry', 'longExit', 'shortEntry', 'shortExit'];
let compared = 0;
for (const g of genome) {
  const a = signals[0](series[0], g), b = signals[1](series[1], g);
  for (const key of fields) {
    assert.deepEqual(a[key], b[key], key);
    compared += a[key].length;
  }
}
function loop(arm, passes) {
  let probe = 0;
  for (let i = 0; i < passes; i++) {
    for (const g of genome) {
      const mask = signals[arm](series[arm], g);
      probe += mask.longEntry[1000] + mask.shortExit[3000];
    }
  }
  return probe;
}

for (const arm of [0, 1]) loop(arm, 4);
const runs = [];
for (let pair = 0; pair < 7; pair++) {
  const row = {};
  for (const arm of pair % 2 ? [1, 0] : [0, 1]) {
    global.gc?.();
    const start = process.cpuUsage();
    const probe = loop(arm, 8);
    const cpu = process.cpuUsage(start);
    row[arm ? 'new' : 'old'] = (cpu.user + cpu.system) / 8000;
    row[arm ? 'newProbe' : 'oldProbe'] = probe;
  }
  assert.equal(row.oldProbe, row.newProbe);
  runs.push(row);
}
fs.writeFileSync(output, JSON.stringify({genomes: genome.length, compared, node: process.version, runs}, null, 2) + '\n');

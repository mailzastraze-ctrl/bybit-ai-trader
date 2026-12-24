'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { gunzipSync } = require('node:zlib');
const { canonicalFamily } = require('../../../screener/auto/shard');

const REVISION = '984ec325fb5a938c0422d6c9b9852939b7e2076b';
const PAIRS = ['BTC', 'ETH', 'SOL'].map(symbol => symbol + '/USDT:USDT');

function capture(root) {
  const hashes = {};
  const read = file => {
    const data = fs.readFileSync(path.join(root, file));
    hashes[file] = createHash('sha256').update(data).digest('hex');
    return data;
  };
  const ledger = JSON.parse(read('ledger.json'));
  const examined = JSON.parse(read('holdout.json'));
  const last = ledger.cycles.at(-1);
  assert.equal(ledger.looks, examined.length);
  const markets = Object.fromEntries(PAIRS.map(pair => [pair, {
    records: 0, r0: 0, training: ledger.assets[pair]?.trials ?? { n: 0, s: 0, s2: 0 },
    neighbors: ledger.assets[pair]?.neighbor_trials ?? 0,
  }]));
  const files = fs.readdirSync(path.join(root, 'memory')).filter(file => /^c\d+\.jsonl\.gz$/.test(file)).sort();
  assert.equal(files.length, ledger.cycles.length, 'incomplete archived cycles');
  let records = 0;
  for (const file of files) {
    for (const line of gunzipSync(read('memory/' + file)).toString().split('\n')) {
      if (!line) continue;
      const row = JSON.parse(line);
      records++;
      if (!markets[row.p]) continue;
      markets[row.p].records++;
      if (row.r0) markets[row.p].r0++;
    }
  }
  const families = Object.fromEntries(Object.entries(ledger.families)
    .map(([key, cycle]) => [canonicalFamily(key), cycle]).filter(([key]) => PAIRS.some(p => key.startsWith(p + '|'))));
  return { revision: REVISION, last: { cycle: last.cycle, at: last.at, run: last.run },
    records, looks: ledger.looks, families, markets, source_sha256: hashes };
}

if (require.main === module) {
  if (process.argv.length !== 3) throw new Error('Usage: node historical-ledger.cjs <archived-autolab-state-dir>');
  process.stdout.write(JSON.stringify(capture(process.argv[2]), null, 2) + '\n');
}

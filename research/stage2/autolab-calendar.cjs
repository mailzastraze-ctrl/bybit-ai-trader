'use strict';
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { performance } = require('node:perf_hooks');
const [mode, arg] = process.argv.slice(2);

if (mode === 'sample') {
  const { sessionMask, weekdayMask } = require(path.join(arg, 'screener/combo.js'));
  const start = Date.UTC(2025, 2, 1), hour = 3_600_000;
  const t = Array.from({ length: (Date.UTC(2025, 11, 1) - start) / hour }, (_, i) => start + i * hour);
  const a = performance.now();
  const masks = [1, 2, 3, 4].map(session => sessionMask(t, session));
  masks.push(weekdayMask(t));
  const ms = performance.now() - a;
  const digest = crypto.createHash('sha256');
  for (const mask of masks) digest.update(mask);
  console.log(JSON.stringify({ ms, digest: digest.digest('hex'), flags: t.length * masks.length }));
} else {
  const roots = { old: path.resolve(mode), new: path.resolve(__dirname, '../..') };
  const runs = [];
  for (let pair = 0; pair < 5; pair++) {
    const row = {};
    for (const arm of pair % 2 ? ['new', 'old'] : ['old', 'new']) {
      row[arm] = JSON.parse(execFileSync(process.execPath, [__filename, 'sample', roots[arm]], {encoding: 'utf8'}));
    }
    assert.equal(row.old.digest, row.new.digest);
    runs.push(row);
  }
  fs.writeFileSync(arg, JSON.stringify({node: process.version, runs}, null, 2) + '\n');
}

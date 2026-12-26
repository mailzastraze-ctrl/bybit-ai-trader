'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {test} = require('node:test');
const H = 3600000;
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'wallet-replay-'));
let delayedSignals;
try {
  fs.writeFileSync(path.join(work, 'inventory.json'), JSON.stringify({pairs:{}}));
  process.argv[2] = work;
  ({delayedSignals} = require('./replay'));
} finally {
  fs.rmSync(work, {recursive:true,force:true});
}

test('an inherited position is skipped and a reversal takes the next open after the lag', () => {
  const d = {t:Array.from({length:10}, (_, i) => i * H)};
  const s = delayedSignals(d, [[H / 2, 'BTC',1,false], [H + 1,'BTC',-1,true], [4*H,'BTC',0,true]], 1);
  assert.equal(s.longEntry.some(Boolean), false);
  assert.deepEqual(Array.from(s.shortEntry).flatMap((v,i) => v ? [i] : []), [2]);
  assert.deepEqual(Array.from(s.shortExit).flatMap((v,i) => v ? [i] : []), [4]);
});

test('opposite fills between eligible openings are netted without fictional round trips', () => {
  const d = {t:Array.from({length:5}, (_, i) => i * H)};
  const s = delayedSignals(d, [[1,'BTC',1,true], [2,'BTC',-1,true], [3,'BTC',0,true]], 1);
  assert.equal(s.longEntry.some(Boolean) || s.shortEntry.some(Boolean), false);
});

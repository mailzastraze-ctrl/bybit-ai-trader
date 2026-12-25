const {test} = require('node:test');
const assert = require('node:assert/strict');
const {mkdtempSync, writeFileSync, rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');

const H = 3600000;
const work = mkdtempSync(join(tmpdir(), 'shadow-exits-test-'));
let simulate;
try {
  writeFileSync(join(work, 'inventory.json'), JSON.stringify({pairs: {}, end: 3 * H}));
  process.argv[2] = work;
  ({simulate} = require('../shadow-book/shadow'));
} finally {
  rmSync(work, {recursive: true, force: true});
}
const {select} = require('../portfolio-shadow/portfolio');

function fixture(dir = 1) {
  return {
    pair:'TEST/USDT:USDT', c:{exits:{sl:1,tp:2,tr:0,hold:0}}, iv:H, step:H, first:H,
    d:{t:Array.from({length:503}, (_, i)=>(i-500)*H)}, atr:Array(503).fill(10),
    h:{t:[H,2*H,3*H], o:[100,100,100], h:[105,125,100], l:[85,95,95], c:[100,120,100]},
    f:[0,0,0], levMax:1, meta:{tiers:[[1e9,.5,1]]},
    sg:{longEntry:{500:dir===1}, shortEntry:{500:dir===-1}, longExit:{502:true}, shortExit:{}},
  };
}
const options = {start:H,end:4*H};

test('wider stop keeps the original take-profit and signal-only disables both', () => {
  const x = fixture();
  const base = simulate([x], options).trades[0];
  const wide = simulate([x], {...options, exitMode:2}).trades[0];
  const timed = simulate([x], {...options, exitMode:'signal/time'}).trades[0];
  assert.equal(base.reason, 'stop');
  assert.equal(wide.reason, 'tp');
  assert.ok(Math.abs(wide.exitPrice - 120.02) < 1e-9);
  assert.equal(timed.reason, 'signal/time');
  assert.equal(timed.exit, 3*H);
});

test('signal-only preserves liquidation on a short gap', () => {
  const x = fixture(-1);
  x.h.o[1] = 205;
  x.h.h[1] = 208;
  const sim = simulate([x], {...options, exitMode:'signal/time'});
  assert.equal(sim.liqs, 1);
  assert.equal(sim.trades[0].reason, 'liq');
});

test('portfolio removes same markets and highly correlated sleeves', () => {
  const candidate = (pair, returns) => ({recipe:{pair}, returns});
  const first = candidate('A', [1, 0, -1, 0]);
  const same = candidate('A', [0, 1, 0, -1]);
  const correlated = candidate('B', [-1, 0, 1, 0]);
  const independent = candidate('C', [0, 1, 0, -1]);
  assert.deepEqual(select([first,same,correlated,independent]), [first,independent]);
});

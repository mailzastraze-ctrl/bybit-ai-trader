'use strict';
// Usage: node research/stage2/bench-accel.js /path/to/extracted/shadow-native-6
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const {performance} = require('node:perf_hooks');
const {accelBase, accelMasks} = require('../../screener/auto/accel');
function reference(c, p) {
  const L = new Uint8Array(c.length), S = new Uint8Array(c.length);
  for (let i = 2 * p.k; i < L.length; i++) {
    const now = Math.log(c[i] / c[i - p.k]), prev = Math.log(c[i - p.k] / c[i - 2 * p.k]);
    const delta = (now - prev) * (p.mode === 1 ? 10000 : -10000);
    L[i] = now > 0 && prev > 0 && delta >= p.bps; S[i] = now < 0 && prev < 0 && -delta >= p.bps;
  }
  return { L, S };
}
const dir = process.argv[2], cut = Date.parse('2025-05-25T00:00:00Z');
const data = fs.readdirSync(dir).filter(f => f.endsWith('__1h.json')).sort().map(f => {
  const a = JSON.parse(fs.readFileSync(path.join(dir, f)));
  return a.c.filter((_, i) => a.t[i] < cut);
}).filter(c => c.length);
if (!data.length) throw Error('No discovery candles');
const cases = [];
for (let k=2;k<=16;k+=2) for(let mode=1;mode<=2;mode++) for(let bps=5;bps<=40;bps+=5) cases.push({k,mode,bps});
let checked=0;
for(const c of data) {
  const b=new Map();
  for(const p of cases) {
    if(!b.has(p.k)) b.set(p.k,accelBase(c,p.k));
    assert.deepEqual(accelMasks(b.get(p.k),p.mode,p.bps),reference(c,p));
    checked+=c.length*2;
  }
}
function run(fast) {
  let count=0;const start=performance.now();
  for(const c of data) {
    const b=new Map();
    for(const p of cases) {
      let m;
      if(fast) {
        if(!b.has(p.k)) b.set(p.k,accelBase(c,p.k));
        m=accelMasks(b.get(p.k),p.mode,p.bps);
      } else m=reference(c,p);
      for(let i=0;i<m.L.length;i++) count+=m.L[i]+m.S[i];
    }
  }
  return {ms:performance.now()-start,count};
}
run(false);run(true);
const old=[],next=[];
for(let i=0;i<5;i++) {
  let a,b;
  if(i%2){b=run(true);a=run(false);}else{a=run(false);b=run(true);}
  assert.equal(a.count,b.count);old.push(a.ms);next.push(b.ms);
}
const median=a=>[...a].sort((a,b)=>a-b)[2];
console.log(JSON.stringify({assets:data.length,candles:data.reduce((s,c)=>s+c.length,0),cases:cases.length,checked,old,next,oldMedian:median(old),newMedian:median(next),speedup:median(old)/median(next),node:process.version}));

/* Autolab – checks run by tests/test_autolab.py (each prints one JSON line).
 *
 *   node screener/auto/selftest.js lookahead            every condition and random genomes: no look-ahead
 *   node screener/auto/selftest.js synth DIR N [edge]   synthetic 1h assets in single1h_data.py's format
 *   node screener/auto/selftest.js blind                the learner ignores holdout and forward fields
 */
'use strict';
const fs = require('fs');
const path = require('path');
const G = require('./genome.js');
const PR = require('./prims.js');
const L = require('./lib.js');
const D = require('./data.js');
const LR = require('./learner.js');

function walk(n, seed, step = 36e5, t0 = Date.parse('2019-01-01T00:00:00Z')) {
  const r = L.mulberry32(seed), d = { t: [], o: [], h: [], l: [], c: [], v: [] };
  let p = 10, vol = 0.008;
  for (let i = 0; i < n; i++) {
    vol = Math.max(0.003, Math.min(0.03, vol * (1 + 0.05 * L.gauss(r))));
    const o = p; p *= Math.exp(vol * L.gauss(r));
    d.t.push(t0 + i * step); d.o.push(o); d.c.push(p); d.h.push(Math.max(o, p) * (1 + Math.abs(L.gauss(r)) * vol * 0.3));
    d.l.push(Math.min(o, p) * (1 - Math.abs(L.gauss(r)) * vol * 0.3)); d.v.push(1000 * (1 + r()));
  }
  return d;
}
const prefix = (d, k) => { const o = {}; for (const x of ['t', 'o', 'h', 'l', 'c', 'v']) o[x] = d[x].slice(0, k); o._step = d._step; if (d._fund) o._fund = d._fund.slice(0, k); return o; };

function lookahead() {
  const n = 3000, bad = [];
  const d = walk(n, 3);
  d._step = 36e5;
  d._fund = new Float64Array(n);
  for (let i = 0; i < n; i += 8) d._fund[i] = 0.0001 * Math.sin(i / 50);
  let checked = 0;
  const cuts = [700, 1500, 2400];
  // every condition, three parameter settings each
  for (const p of G.PRIMS) {
    const def = PR.PRIMS[p];
    for (const q of [0.1, 0.5, 0.9]) {
      const e = { p };
      for (const x of def.params) { const k = Math.round((x.max - x.min) / x.step); e[x.key] = +(x.min + Math.round(k * q) * x.step).toFixed(6); }
      if (def.valid && !def.valid(e, 1)) continue;
      const full = def.make(d, e);
      for (const k of cuts) {
        const part = def.make(prefix(d, k), e);
        for (let i = 0; i < k; i++) if (full.L[i] !== part.L[i] || full.S[i] !== part.S[i]) { bad.push(`${p} ${JSON.stringify(e)} at ${i} (cut ${k})`); break; }
        checked++;
      }
    }
  }
  // random genomes (both kinds, all filters, all exits): the compiled signals
  const rnd = L.mulberry32(9);
  for (let j = 0; j < 120; j++) {
    const g = G.random(rnd, { pair: 'X', tf: '1h', hasFund: true });
    const c = G.compile(g);
    const E = require('../engine.js');
    const sig = (dd) => E.normalizeSignals(c.strat.signals(dd, E.paramsWithDefaults(c.strat, c.params), E.ta), dd.c.length);
    const full = sig(d);
    for (const k of cuts) {
      const part = sig(prefix(d, k));
      for (const key of ['longEntry', 'longExit', 'shortEntry', 'shortExit']) {
        let off = -1;
        for (let i = 0; i < k; i++) if (full[key][i] !== part[key][i]) { off = i; break; }
        if (off >= 0) { bad.push(`${G.describe(g)} ${key} at ${off} (cut ${k})`); break; }
      }
      checked++;
    }
  }
  // negative control: a condition that peeks one candle ahead must be caught by the same comparison
  const leaky = (dd) => { const m = dd.c.length, Lk = new Uint8Array(m); for (let i = 0; i < m; i++) Lk[i] = dd.c[i + 3] > dd.c[i] ? 1 : 0; return Lk; };
  const lf = leaky(d);
  let caught = false;
  for (const k of cuts) { const lp = leaky(prefix(d, k)); for (let i = 0; i < k; i++) if (lf[i] !== lp[i]) { caught = true; break; } }
  return { checked, bad: bad.slice(0, 10), n_bad: bad.length, control_caught: caught };
}

/* synthetic assets: random walks; `edge` plants a bounce after 3 down closes in asset 0 (all epochs) */
function synth(dir, n, edge) {
  fs.mkdirSync(dir, { recursive: true });
  const start = Date.parse('2021-06-01T00:00:00Z'), end = Date.parse('2026-12-01T00:00:00Z'), H = 36e5, cut = Date.parse('2024-01-01T00:00:00Z');
  const cov = [];
  for (let a = 0; a < n; a++) {
    const pair = (a === 0 && edge ? 'EDGE' : 'NUL' + a) + '/USDT:USDT', r = L.mulberry32(500 + a);
    const d = { t: [], o: [], h: [], l: [], c: [], v: [] };
    let p = 10, vol = 0.008, streak = 0;
    for (let t = start; t < end; t += H) {
      vol = Math.max(0.003, Math.min(0.03, vol * (1 + 0.05 * L.gauss(r))));
      let ret = vol * L.gauss(r);
      if (a === 0 && edge && streak >= 3) ret += 0.6 * vol;
      const o = p; p *= Math.exp(ret);
      streak = p < o ? streak + 1 : 0;
      d.t.push(t); d.o.push(o); d.c.push(p); d.h.push(Math.max(o, p) * (1 + Math.abs(L.gauss(r)) * vol * 0.3)); d.l.push(Math.min(o, p) * (1 - Math.abs(L.gauss(r)) * vol * 0.3)); d.v.push(1000 * (1 + r()));
    }
    const part = (f) => { const idx = []; d.t.forEach((t, i) => { if (f(t)) idx.push(i); }); const o = {}; for (const x of ['t', 'o', 'h', 'l', 'c', 'v']) o[x] = idx.map((i) => d[x][i]); return o; };
    for (const [key, f] of [['pre', (t) => t < cut], ['recent', (t) => t >= cut]]) fs.writeFileSync(path.join(dir, D.seriesFile(pair, key)), JSON.stringify({ ...part(f), cutoff: cut, pair, base_minutes: 60 }));
    cov.push({ pair, ok: true });
  }
  fs.writeFileSync(path.join(dir, 'coverage-0.json'), JSON.stringify(cov));
  return { assets: n };
}

/* the learner reads discovery results only: records with holdout / forward fields leave the same state as without */
function blind() {
  const proto = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'research', 'auto', 'protocol.json'), 'utf8'));
  const rnd = L.mulberry32(1);
  const recs = [];
  for (let i = 0; i < 200; i++) { const g = G.random(rnd, { pair: 'A' + (i % 3), hasFund: false }); recs.push({ k: G.key(g), g, op: 'random', grp: i % 4 ? 'explore' : 'control', stage: i % 7 === 0 ? 2 : i % 3 === 0 ? 1 : 0, r1: { sharpe: 1, tpm: 5 } }); }
  const a = LR.fresh(proto), b = LR.fresh(proto);
  LR.update(a, proto, recs, [], [], {}, 1);
  LR.update(b, proto, recs.map((r, i) => ({ ...r, holdout: { p_null: i % 2 ? 0.001 : 0.9, h: { net: 99 } }, exam: { level: 'very_strong' }, forward: { f: { net: -50 } } })), [], [], {}, 1);
  return { same: JSON.stringify(a) === JSON.stringify(b) };
}

if (require.main === module) {
  const [cmd, ...rest] = process.argv.slice(2);
  let out;
  if (cmd === 'lookahead') out = lookahead();
  else if (cmd === 'synth') out = synth(rest[0], +rest[1] || 3, rest[2] === 'edge');
  else if (cmd === 'blind') out = blind();
  else { console.error('usage'); process.exit(2); }
  console.log(JSON.stringify(out));
}

module.exports = { walk, lookahead, synth, blind };

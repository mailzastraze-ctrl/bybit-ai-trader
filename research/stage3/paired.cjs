// Run the same OHLC histories through both Autolab versions. Does not read production exam data.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { synth } = require('../../screener/auto/selftest.js');
const oldRoot = path.resolve(process.argv[2]);
const out = path.resolve(process.argv[3]);
const newRoot = path.resolve(__dirname, '../..');
fs.mkdirSync(out, { recursive: true });

const results = {};
for (const scenario of ['null', 'edge']) {
  const data = path.join(out, scenario, 'data');
  synth(data, 4, scenario === 'edge');
  results[scenario] = {};
  for (const [version, root] of [['old', oldRoot], ['new', newRoot]]) {
    const dest = path.join(out, scenario, version);
    const state = path.join(dest, 'state');
    assert.ok(!fs.existsSync(state), 'Provide a fresh output directory');
    const start = performance.now();
    execFileSync(process.execPath, ['screener/auto/cycle.js', 'local',
      '--state', state, '--data', data, '--report', path.join(dest, 'report'),
      '--budget', '200', '--cycles', '4', '--workers', '2', '--nullsFirst', '100', '--nullsMore', '300',
      '--as-of', '2026-12-23T08:00:00Z'], { cwd: root, stdio: 'inherit' });
    const ledger = JSON.parse(fs.readFileSync(path.join(state, 'ledger.json')));
    const exams = JSON.parse(fs.readFileSync(path.join(state, 'holdout.json')));
    results[scenario][version] = {
      cycles: ledger.cycles.map(c => ({ evaluated: c.evaluated, r1: c.r1, r2: c.r2, holdout: c.holdout, cpu_s: c.cpu_s })),
      looks: ledger.looks,
      seconds: +((performance.now() - start) / 1000).toFixed(2),
      exams: exams.map(x => ({ k: x.k, pair: x.pair, level: x.verdict.level, h: x.h,
        p_null: x.p_null, dsr: x.dsr, risk: x.ruin?.x1_blocks, look: x.look })),
    };
  }
}
fs.writeFileSync(path.join(out, 'paired.json'), JSON.stringify(results, null, 2) + '\n');

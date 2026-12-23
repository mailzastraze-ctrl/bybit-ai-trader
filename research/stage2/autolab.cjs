'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { performance } = require('node:perf_hooks');
const [root, input, output] = process.argv.slice(2);
const lab = name => require(path.join(root, 'screener', 'auto', name));
const D = lab('data'), G = lab('genome'), V = lab('evalr'), LR = lab('learner');
const proto = require(path.join(root, 'research/auto/protocol.json'));
const cases = require(path.join(input, 'cases.json'));
const budget = 192;

function scan(c) {
  const raw = require(path.join(input, c.key + '.json'));
  const candidates = LR.plan(LR.fresh(proto), proto, [{ pair: c.symbol, discOk: true }], budget,
    c.seed, new Set(), {});
  if (candidates.length !== budget) throw Error('Autolab budget mismatch');
  const byFrame = new Map(), discoveries = [], families = new Set();
  const hash = crypto.createHash('sha256');
  const started = performance.now();
  for (const { g } of candidates) {
    if (!byFrame.has(g.tf)) {
      const d = D.series({ d: raw }, g.tf);
      const w = D.windows(d, proto.epochs);
      // Synthetic evaluation holds the original rung thresholds fixed. Allow
      // the same 576-day input at every timeframe after its own bar warmup.
      if (!w.V) {
        const custom = { ...proto.epochs, min_disc_days: 0 };
        Object.assign(w, D.windows(d, custom));
      }
      if (!w.V || w.H) throw Error('Unexpected discovery window');
      byFrame.set(g.tf, { d, w, proto });
    }
    const rec = V.discover(g, byFrame.get(g.tf));
    if (rec.why.startsWith('error:')) throw Error(rec.why);
    hash.update(JSON.stringify(rec));
    families.add(G.family(g));
    const gate = proto.rungs.R2;
    if (rec.stage === 2 && rec.v.trades >= gate.trades && rec.v.pf >= gate.pf && rec.v.net > gate.net_gt) {
      discoveries.push({ id: rec.k, pf: rec.v.pf, trades: rec.v.trades, net: rec.v.net });
    }
  }
  return { key: c.key, tested: candidates.length, families: families.size, discoveries,
    digest: hash.digest('hex'), ms: performance.now() - started };
}

scan(cases[0]);
const results = cases.map(scan);
fs.writeFileSync(output, JSON.stringify(results) + '\n');

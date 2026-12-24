/* Autolab – one shard of a cycle: the plan's genomes of this shard's assets through the rungs, the error analysis with
 * its corrective A/B experiments, ablations, the asset's PBO, the sealed holdout exam (budgeted), the forward record,
 * the champions' holdout curves and the pattern miner (docs/AUTOLAB.md §Цикл).
 *
 * Checkpoint: every finished asset is appended to OUT.partial.jsonl at once; a restarted shard skips the assets
 * already there, so a crash or a time-out loses at most the asset in progress and repeats nothing.
 * Resources: worker threads (one asset each), a deadline after which no new asset starts, a memory cap per worker.
 */
'use strict';
const fs = require('fs');
const os = require('os');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');
const D = require('./data.js');
const G = require('./genome.js');
const V = require('./evalr.js');
const ST = require('./stats.js');
const PR = require('./prims.js');
const L = require('./lib.js');

const famKey = G.family;
function canonicalFamily(key) {
  const [pair, tf, kind, logic] = key.split('|');
  if (kind !== 'combo' || !logic) return key;
  return [pair, tf, kind, logic.split(/[+<]/).sort().join('+')].join('|');
}

/* conditional moves after each condition on T: the asset's statistical regularities (hints for the learner) */
function mine(asset, proto) {
  const out = [], hints = {};
  const until = Date.parse(proto.epochs.disc_end + 'T00:00:00Z');
  for (const tf of ['1h', '4h']) {
    const d = D.series(asset, tf, until), w = D.windows(d, proto.epochs);
    if (!w.T) continue;
    const horizons = [1, 6, 12], drift = {};
    for (const h of horizons) {
      let sum = 0, n = 0;
      for (let i = w.T[0]; i + h <= w.T[1]; i++) { sum += Math.log(d.c[i + h] / d.o[i + 1]); n++; }
      drift[h] = n ? sum / n : 0;
    }
    for (const p of G.PRIMS) {
      const def = PR.PRIMS[p];
      if (!G.available(p, { hasFund: !!d._fundEvents, hasOI: !!d._oiEvents })) continue;
      const grid = def.params.map((q) => { const k = Math.round((q.max - q.min) / q.step); return [q.min + Math.round(k * 0.25) * q.step, q.min + Math.round(k * 0.5) * q.step, q.min + Math.round(k * 0.75) * q.step]; });
      for (let v = 0; v < 3; v++) {
        const e = { p };
        def.params.forEach((q, j) => { e[q.key] = +grid[j][v].toFixed(6); });
        if (def.valid && !def.valid(e, D.TF_MIN[tf] / 60)) continue;
        const m = PR.masks(d, e);
        for (const h of horizons) for (const [side, mask, sign] of [[1, m.L, 1], [2, m.S, -1]]) {
          const x = [];
          for (let i = Math.max(1, w.T[0]); i + h <= w.T[1]; i++) if (mask[i] && !mask[i - 1]) {
            x.push(sign * (Math.log(d.c[i + h] / d.o[i + 1]) - drift[h]));
            i += h - 1; // non-overlapping outcome windows within this hypothesis
          }
          if (x.length < 30) continue;
          const sd = L.sd(x), t = sd > 0 ? L.mean(x) / sd * Math.sqrt(x.length) : 0;
          if (t >= 3) {
            out.push({ tf, cond: e, side, horizon: h, events: x.length, move_pct: L.r3(L.mean(x) * 100), t: L.r2(t) });
            hints[p] = Math.max(hints[p] || 0, Math.min(3, Math.round(t - 2)));
          }
        }
      }
    }
  }
  return { patterns: out.sort((a, b) => Math.abs(b.t) - Math.abs(a.t)).slice(0, 12), hints };
}

/* priority for the holdout queue: Pareto rank over the protocol's objectives, then the 15–30+ trades a month bonus */
function pareto(recs) {
  const obj = (r) => [r.tv.net, r.tv.pf, -r.tv.dd, r.v.sharpe / Math.max(0.1, Math.abs(r.r1.sharpe)), require('./learner.js').frequency(r.v.tpm), r.stress.net];
  const o = recs.map(obj), rank = new Array(recs.length).fill(0);
  for (let i = 0; i < recs.length; i++) for (let j = 0; j < recs.length; j++) {
    if (i === j) continue;
    const a = o[j], b = o[i];
    if (a.every((x, k) => x >= b[k]) && a.some((x, k) => x > b[k])) rank[i]++;
  }
  return rank;
}

function processAsset(job, ctx) {
  const start = process.threadCpuUsage?.(), wallStart = Date.now();
  const { proto, plan } = ctx;
  const R = require('../recheck.js');
  const res = { pair: job.pair, recs: [], ab: [], abl: [], holdout: [], forward: [], champions: [], patterns: null, pbo: null };
  const until = Date.parse(proto.epochs.disc_end + 'T00:00:00Z');
  const data = job.native ? ctx.nativeData : ctx.data;
  if (!data) throw new Error('Native data directory was not supplied');
  const asset = D.loadAsset(data, job.pair, until);
  // Keep quality/coverage decisions for discovery independent of everything at and after its cutoff.
  const needsExam = job.holdout?.length || job.champions?.length;
  const examAsset = needsExam ? D.loadAsset(data, job.pair, Date.parse(proto.epochs.h_end)) : null;
  for (const c of job.champions || []) res.champions.push({ id: c.id, genome: G.key(c.g),
    TV: asset?.quality.ok ? V.dailyOn(asset, c.g, proto, 'TV') : null,
    H: examAsset?.quality.ok ? V.dailyOn(examAsset, c.g, proto, 'H') : null });
  if (job.forward?.length) {
    const forwardAsset = D.loadAsset(data, job.pair);
    if (forwardAsset?.quality.ok) for (const f of job.forward) res.forward.push({ k: f.k, ...V.forward(forwardAsset, f.g, proto, f.freeze) });
  }
  if (job.holdout?.length) {
    const ex = examAsset?.quality.ok ? V.holdoutMany(examAsset, job.holdout.map(x => x.g), proto, ctx.nulls || {}) : [];
    job.holdout.forEach((x, j) => res.holdout.push({ k: x.k, family: x.family, rec: x.rec, audit: x.audit, exam: ex[j] || { status: 'missing or failed data quality' } }));
  }
  if (!asset) { res.missing = true; return res; }
  res.version = asset.version; res.quality = asset.quality;
  res.span = [L.iso(asset.from), L.iso(asset.to)];
  if (!asset.quality.ok) return res;
  const S = {};
  const ser = (tf) => S[tf] || (S[tf] = (() => { const d = D.series(asset, tf, until); return { d, w: D.windows(d, proto.epochs), proto }; })());
  res.disc_days = ser('1h').w.disc_days;
  res.hasFund = !!ser('1h').d._fundEvents; res.hasOI = !!ser('1h').d._oiEvents;
  const NT = {};   // null histories of the discovery window, built once per timeframe when an R2 candidate needs them
  const nullsTV = (tf) => NT[tf] || (NT[tf] = (() => { const cutD = D.cut(asset.d, until), out = [];
    for (let s = 1; s <= proto.rungs.R2.null_tv.nulls; s++) out.push(D.series({ ...asset, d: R.nullHistory(cutD, 9100 + s) }, tf));
    return out; })());
  res.discOk = !!ser('1h').w.T;
  if (job.mine || !job.profiled) res.profile = D.profile(ser('1h').d, until);
  const seen = new Set(job.items.map((x) => x.k));
  const deadline = ctx.deadline || Infinity;
  // R0 for every planned genome
  const live = [];
  for (const it of job.items) {
    if (Date.now() > deadline) { res.cut = true; break; }
    const c = ser(it.g.tf);
    if (!c.w.T) { res.recs.push({ ...meta(it), stage: 0, why: 'short discovery' }); continue; }
    const r = V.discover(it.g, c, { r0Only: true });
    const rec = { ...meta(it), ...r };
    res.recs.push(rec);
    if (rec.stage >= 1) live.push(rec);
  }
  // successive halving: only the better half of the R0 passers pays for the full T
  live.sort((a, b) => b.r0.sharpe - a.r0.sharpe);
  const keep = Math.max(1, Math.ceil(live.length * proto.rungs.R0.keep_share));
  live.slice(keep).forEach((r) => { r.why = 'R0 halved'; });
  const full = (rec) => { const r = V.discover(rec.g, ser(rec.g.tf), { passedR0: rec.r0 }); Object.assign(rec, r, { k: rec.k }); return rec; };
  for (const rec of live.slice(0, keep)) { if (Date.now() > deadline) { res.cut = true; break; } full(rec); }
  // error analysis → corrective experiments; the fix was found on T, its effect is judged on V against the parent
  // Structural v1 runs the full rungs and exam without spawning additional discovery experiments.
  const corrBudget = Math.round(job.items.length * proto.search.corrective_share_max);
  const withDiag = res.recs.filter((r) => r.diag && r.r1 && r.r1.trades >= 40 && !G.isStructural(r.g)).sort((a, b) => b.r1.sharpe - a.r1.sharpe);
  let made = 0;
  for (const p of withDiag) {
    if (made >= corrBudget || Date.now() > deadline) break;
    const dx = p.diag.slice().sort((a, b) => (plan.diagWeights[b.type] || 0.5) - (plan.diagWeights[a.type] || 0.5))[0];
    const child = V.applyFix(p.g, dx.fix);
    if (!child) continue;
    const k = G.key(child);
    if (seen.has(k) || ctx.known.has(k)) continue;
    seen.add(k);
    const c = ser(child.tf);
    const rec = { k, g: child, op: 'corrective:' + dx.type, grp: 'corrective', parent: p.k, pair: child.pair, tf: child.tf, kind: child.kind, diagnosis: dx };
    Object.assign(rec, V.discover(child, c));
    rec.k = k;
    res.recs.push(rec);
    made++;
    const pv = V.bt(c.d, V.signalsOf(c.d, p.g), p.g, c.w.V).m, cv = V.bt(c.d, V.signalsOf(c.d, child), child, c.w.V).m;
    res.ab.push({ type: dx.type, parent: p.k, child: k, t: dx.t, note: dx.note, pv: L.r2(pv.netPct), cv: L.r2(cv.netPct), helped: cv.netPct > pv.netPct });
  }
  const r1 = res.recs.filter((r) => r.stage >= 2 && r._tv);
  const p = ST.alignedPbo(r1);
  res.pbo = p.pbo;
  res.pbo_k = p.k;
  res.pbo_days = p.days;
  // Preserve the training Sharpe moments. Count the whole archived search, including R0 rejects.
  // Reserve the maximum number of downstream checks before the first R2 verdict.
  const tr = job.trials || { n: 0, s: 0, s2: 0 };
  let n = tr.n, s = tr.s, s2 = tr.s2;
  for (const r of res.recs) if (r.r1) { const x = r.r1.sharpe / Math.sqrt(365); n++; s += x; s2 += x * x; }
  const srVar = n > 1 ? Math.max(1e-8, (s2 - s * s / n) / (n - 1)) : 1 / 365;
  res.trials = { n: n - tr.n, s: s - tr.s, s2: s2 - tr.s2 };
  res.neighbor_trials = 0;
  const reserve = r1.reduce((sum, r) => sum + 8 + (G.isStructural(r.g) ? 0 : 9 * G.ablations(r.g).length), 0);
  const trialCount = Math.max(tr.n, job.trialCount || 0) + (job.neighborTrials || 0) +
    res.recs.filter(r => r.r0).length + reserve + (job.otherArmReserve || 0);
  const confirm = (r, c) => {
    const neighborLog = job.auditTrials ? (r.neighborLog = []) : undefined;
    V.confirm(r.g, r, { ...c, pbo: res.pbo, pboUnavailable: p.k >= 4 && p.pbo == null, nullsTV, neighborLog },
      { n: Math.max(n, trialCount), srVar, legacyN: n });
    if (job.auditTrials && r.stage >= 3) r.dsrInputs = { aligned: [...r._tv], legacy: [...r._tvLegacy], srVar };
    res.neighbor_trials += r.neighbors.n;
  };
  for (const rec of r1) { if (Date.now() > deadline) break; confirm(rec, ser(rec.g.tf)); }
  // ablation of every R2 passer: which component carries the edge
  for (const p of res.recs.filter((r) => r.stage >= 3 && r.op !== 'ablate' && !G.isStructural(r.g))) {
    for (const a of G.ablations(p.g)) {
      if (Date.now() > deadline) break;
      const k = G.key(a.g);
      if (seen.has(k) || ctx.known.has(k)) continue;
      seen.add(k);
      const c = ser(a.g.tf);
      const rec = { k, g: a.g, op: 'ablate', grp: 'ablate', parent: p.k, pair: a.g.pair, tf: a.g.tf, kind: a.g.kind, part: a.part };
      Object.assign(rec, V.discover(a.g, c));
      rec.k = k;
      if (rec.stage >= 2) confirm(rec, c);
      res.recs.push(rec);
      const useful = rec.stage < 2 || (rec.tv && p.tv && rec.tv.sharpe < p.tv.sharpe);
      res.abl.push({ part: a.part.split(':')[0] + ':' + a.part.split(':')[1], parent: p.k, child: k, useful, parent_sharpe: p.tv.sharpe, child_sharpe: rec.tv ? rec.tv.sharpe : null });
    }
  }
  if (job.mine) res.patterns = mine(asset, proto);
  for (const k of Object.keys(NT)) delete NT[k];
  for (const r of res.recs) { delete r._tv; delete r._tvDays; delete r._tvLegacy; }
  const cpu = start && process.threadCpuUsage(start);
  res.cpu_s = cpu ? (cpu.user + cpu.system) / 1e6 : (Date.now() - wallStart) / 1000;
  return res;
}

function meta(it) { return { k: it.k, g: it.g, op: it.op, grp: it.grp, parent: it.parent, similarity: it.similarity, pair: it.g.pair, tf: it.g.tf, kind: it.g.kind }; }

/* ------------------------------------------------------------------ the shard: assets → workers, checkpoint per asset */
function runShard(opt) {
  const plan = JSON.parse(fs.readFileSync(opt.plan, 'utf8'));
  const proto = plan.proto;
  const jobs = (plan.shards[String(opt.shard)] || []).slice();
  fs.mkdirSync(require('path').dirname(opt.out), { recursive: true });
  const partial = opt.out + '.partial.jsonl';
  const done = new Map();
  if (fs.existsSync(partial)) {
    for (const line of fs.readFileSync(partial, 'utf8').split('\n')) {
      if (!line.trim()) continue;
      try { const r = JSON.parse(line); if (r.cycle === plan.cycle) done.set(r.pair, r); } catch { /* a torn last line is ignored */ }
    }
  }
  const todo = jobs.filter((j) => !done.has(j.pair));
  const started = Date.now();
  const deadline = started + (+opt['deadline-min'] || 150) * 60e3;
  const workers = Math.max(1, Math.min(+opt.workers || os.cpus().length, todo.length || 1));
  const memCap = Math.max(64, Math.floor(os.totalmem() / 1048576 / (workers + 1) / 3)) * 1048576;
  const out = { cycle: plan.cycle, shard: opt.shard, run: opt.run || null, resumed: done.size, assets: [...done.values()] };
  return new Promise((resolve) => {
    const finish = () => {
      out.wall_s = Math.round((Date.now() - started) / 1000);
      out.cpu_s = +out.assets.reduce((s, a) => s + (a.cpu_s || 0), 0).toFixed(1);
      out.not_done = jobs.filter((j) => !out.assets.some((a) => a.pair === j.pair)).map((j) => j.pair);
      fs.writeFileSync(opt.out, JSON.stringify(out));
      console.log(`autolab shard ${opt.shard}: ${out.assets.length}/${jobs.length} assets (${done.size} from checkpoint), ` +
        `${out.assets.reduce((s, a) => s + a.recs.length, 0)} experiments, ${out.wall_s} s`);
      const st = { ok: 0, missing: 0, bad: 0, short: 0, error: 0 }, why = {};
      for (const a of out.assets) {
        const k = a.error ? 'error' : a.missing ? 'missing' : a.quality && !a.quality.ok ? 'bad' : a.discOk === false ? 'short' : 'ok';
        st[k]++;
        const w = a.error ? a.error.split('\n')[0] : a.quality && !a.quality.ok ? a.quality.why.join('; ') : null;
        if (w) why[w] = (why[w] || 0) + 1;
      }
      console.log(`  assets: ${JSON.stringify(st)}; problems: ${JSON.stringify(why).slice(0, 600)}`);
      resolve(out);
    };
    if (!todo.length) return finish();
    let next = 0, alive = workers;
    const known = plan.known_in_shard ? plan.known_in_shard[String(opt.shard)] || [] : [];
    for (let w = 0; w < workers; w++) {
      const wk = new Worker(__filename, { workerData: { autolab: 'shard', s3: 'autolab', data: opt.data,
        nativeData: opt['native-data'], plan: opt.plan, deadline: deadline - 5 * 60e3, memCap, known, nulls: opt.nulls } });
      const feed = () => {
        if (next < todo.length && Date.now() < deadline - Math.min(10 * 60e3, (deadline - started) / 4)) wk.postMessage(todo[next++]);
        else wk.postMessage(null);
      };
      wk.on('message', (r) => {
        r.cycle = plan.cycle;
        fs.appendFileSync(partial, JSON.stringify(r) + '\n');   // the checkpoint
        out.assets.push(r);
        feed();
      });
      wk.on('error', (e) => console.error('worker error', e));
      wk.on('exit', () => { if (--alive === 0) finish(); });
      feed();
    }
  });
}

if (!isMainThread && workerData && workerData.autolab === 'shard') {
  PR.setCap(workerData.memCap);
  const plan = JSON.parse(fs.readFileSync(workerData.plan, 'utf8'));
  const ctx = { proto: plan.proto, plan, data: workerData.data, nativeData: workerData.nativeData,
    deadline: workerData.deadline, known: new Set(workerData.known), nulls: workerData.nulls };
  parentPort.on('message', (job) => {
    if (!job) process.exit(0);
    let r;
    try { r = processAsset(job, ctx); } catch (e) { r = { pair: job.pair, error: String(e.stack || e).slice(0, 400), recs: [], ab: [], abl: [], holdout: [], forward: [], champions: [] }; }
    parentPort.postMessage(r);
  });
}

module.exports = { runShard, processAsset, mine, pareto, famKey, canonicalFamily };

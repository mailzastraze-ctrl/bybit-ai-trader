/* Compare full Autolab revisions. Each arm runs on one thread with an identical hard budget of unique discovery genomes.
 * A shared, independent scorer consumes each exam's saved daily PnL. It never reopens the sealed exam. */
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync, spawnSync } = require('node:child_process');
const D = require('./data');
const L = require('./lib');
const PF = require('./portfolio');
const V = require('./evalr');
const CY = require('./cycle');
const { nullHistory } = require('../recheck');
const ROOT = path.resolve(__dirname, '../..');
const proto = require('../../research/auto/protocol.json');
const read = file => JSON.parse(fs.readFileSync(file));
const write = (file, x) => fs.writeFileSync(file, JSON.stringify(x));
const strong = v => ['strong', 'very_strong'].includes(v);

function checkout(rev, root) {
  if (!/^[0-9a-f]{40}$/.test(rev)) throw Error('Pass a complete baseline commit SHA');
  if (spawnSync('git', ['cat-file', '-e', rev], { cwd: ROOT }).status !== 0) execFileSync('git', ['fetch', '--depth=1', 'origin', rev], { cwd: ROOT });
  fs.mkdirSync(root, { recursive: true });
  const archive = execFileSync('git', ['archive', rev, 'screener', 'research/auto/protocol.json'], { cwd: ROOT, maxBuffer: 128e6 });
  execFileSync('tar', ['-xf', '-', '-C', root], { input: archive });
  // Both arms compare against the same currently approved roster.
  fs.symlinkSync(path.join(ROOT, 'config'), path.join(root, 'config'), 'dir');
  if (L.canon(read(path.join(root, 'research/auto/protocol.json'))) !== L.canon(proto)) throw Error('Protocol differs between arms');
}

function nullData(dir, out, pairs) {
  fs.mkdirSync(out);
  for (const pair of pairs) {
    const a = D.loadAsset(dir, pair), d = nullHistory(a.d, L.seedOf('null', pair) % 100000 + 1);
    write(path.join(out, D.seriesFile(pair, 'recent')), { ...d, pair, base_minutes: 60, fund: a.fund, oi: a.oi });
  }
}

function summarize(rows, count, seconds) {
  const keys = f => new Set(rows.filter(f).map(r => r.k)).size;
  const n = keys(r => strong(r.level));
  const target = keys(r => r.h?.pf >= 1.3 && r.h.tpm >= 15 && r.h.tpm <= 40);
  return { tests: count, cpu_s: L.r3(seconds), looks: rows.length, strong: n, veryStrong: keys(r => r.level === 'very_strong'),
    portfolioStrong: keys(r => strong(r.level) && r.portfolio === 'qualified'), candidates: keys(r => r.level === 'candidate'),
    target, targetPerTest: count ? target / count : null, targetPerLook: rows.length ? target / rows.length : null,
    strongPer1000: count ? 1000 * n / count : null, strongPerCpuHour: seconds ? 3600 * n / seconds : null };
}

function arm(root, dir, work, pairs, per, cycles) {
  const engine = require(path.join(root, 'screener/auto/cycle.js'));
  const shard = require(path.join(root, 'screener/auto/shard.js'));
  const state = path.join(work, 'state'), results = path.join(work, 'results'), planFile = path.join(work, 'plan.json');
  fs.mkdirSync(results, { recursive: true });
  const curves = {}, roster = CY.champions();
  for (const c of roster) {
    const a = D.loadAsset(dir, c.pair);
    if (a && c.g && a.quality.ok) curves[c.id] = { genome: L.keyOf(c.g), H: V.dailyOn(a, c.g, proto) };
  }
  const ref = PF.reference(roster, curves, 'H');
  const rows = [], traces = [], known = new Set();
  const cap = per * pairs.length, cpu0 = process.cpuUsage();
  let r1 = 0, r2 = 0, planned = 0, queue = 0, drain = 0;
  const elapsed = () => { const t = process.cpuUsage(cpu0); return (t.user + t.system) / 1e6; };
  for (let cycle = 1; cycle <= cycles + proto.holdout.mature_cycles + 1; cycle++) {
    const remaining = cap - known.size, last = cycle === cycles, draining = cycle > cycles;
    const max = draining ? 0 : last ? remaining : Math.floor(remaining / (cycles - cycle + 1));
    // Reserve admission space for corrective/ablation experiments during adaptive cycles. The last cycle spends
    // precisely the remaining budget on initial proposals, leaving all subsequent exams and null checks intact.
    const requested = last ? max : Math.floor(max * 0.93);
    const opts = { state, out: planFile, shards: 1, 'plan-data': dir, pairs: pairs.join(','), budget: Math.max(1, requested),
      seed: L.seedOf('autolab', cycle), 'as-of': '2026-12-11T00:00:00Z' };
    const plan = engine.makePlan(opts);
    const jobs = plan.shards['0'] || [];
    if (draining) jobs.forEach(j => { j.items = []; });
    const primary = new Set(jobs.flatMap(j => j.items.map(it => it.k)));
    if (last) { // v1 underfills early guided/transfer slots; refill using its own planner on the same pre-cycle state
      for (let retry = 0; primary.size < requested && retry < 15; retry++) {
        const extra = engine.makePlan({ ...opts, seed: L.seedOf(plan.seed, 'refill', retry), budget: requested - primary.size });
        for (const other of extra.shards['0'] || []) {
          let j = jobs.find(j => j.pair === other.pair);
          if (!j) { j = { ...other, items: [], holdout: [], forward: [], champions: [] }; jobs.push(j); }
          for (const it of other.items) if (primary.size < requested && !primary.has(it.k) && !known.has(it.k)) { j.items.push(it); primary.add(it.k); }
        }
      }
      if (primary.size !== requested) throw Error('Could not fill paired budget');
    }
    write(planFile, plan);
    planned += primary.size;
    let slots = last ? 0 : max - primary.size;
    const admission = { has(k) { if (known.has(k) || primary.has(k) || slots <= 0) return true; slots--; return false; } };
    const assets = [], opened = new Map();
    for (const job of jobs.sort((a, b) => a.pair.localeCompare(b.pair))) {
      const a = shard.processAsset(job, { data: dir, proto, plan, known: admission });
      if (!a.quality?.ok || a.error) throw Error('Incomplete bench asset: ' + a.pair);
      for (const rec of a.recs) {
        if (known.has(rec.k)) throw Error('Duplicate experiment ' + rec.k);
        known.add(rec.k);
        if (rec.stage >= 2) r1++;
        if (rec.stage >= 3) r2++;
      }
      for (const e of a.holdout) {
        const d = e.exam._daily;
        const oldDays = e.exam.curve?.map(x => x[0]) || [];
        const keep = oldDays.map((v, i) => i > 0 && v === oldDays[i - 1] + 1);
        const s = d?.days ? d : d ? { days: oldDays.filter((_, i) => keep[i]), r: d.r.filter((_, i) => keep[i]) } : null;
        opened.set(e.k, PF.compare(s, ref).status);
      }
      assets.push(a);
    }
    write(path.join(results, 'shard.json'), { cycle, assets });
    const learned = engine.learn({ ...opts, plan: planFile, results });
    queue = learned.cycleRow.queue;
    for (const h of read(path.join(state, 'holdout.json')).filter(h => h.cycle === cycle)) {
      rows.push({ k: h.k, pair: h.pair, level: h.verdict.level, h: h.h, p_null: h.p_null, portfolio: opened.get(h.k) });
    }
    traces.push(summarize(rows, known.size, elapsed()));
    if (draining) drain++;
    if (draining && !queue) break;
  }
  if (known.size !== cap) throw Error('Unequal actual experiment budgets ' + known.size + '/' + cap);
  return { ...summarize(rows, known.size, elapsed()), planned, r1, r2, drain, queue, traces, rows };
}

function paired(o) {
  const dir = path.resolve(o.data), out = path.resolve(o.out), per = Number(o.per || 600), cycles = Number(o.cycles || 6);
  if (!Number.isInteger(per) || per < 1 || !Number.isInteger(cycles) || cycles < 1) throw Error('Invalid paired budget');
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'autolab-paired-'));
  try {
    const baseline = path.join(tmp, 'baseline'); checkout(String(o.baseline), baseline);
    const cut = Date.parse(proto.epochs.disc_end);
    const pairs = D.listPairs(dir).filter(p => { const a = D.loadAsset(dir, p, cut); return a?.quality.ok && D.windows(D.series(a, '1h'), proto.epochs).TV; });
    if (!pairs.length) throw Error('No eligible input histories');
    const hashes = Object.fromEntries(pairs.map(p => [p, D.loadAsset(dir, p).version]));
    const code = fs.readdirSync(__dirname).filter(f => f.endsWith('.js')).sort().map(f => [f, L.sha(fs.readFileSync(path.join(__dirname, f)))]);
    const report = { baseline: o.baseline, code: L.keyOf(code), node: process.version, pairs, versions: hashes, per, cycles, markets: {} };
    for (const kind of o.null === 'both' ? ['real', 'null'] : [+o.null ? 'null' : 'real']) {
      const data = kind === 'null' ? path.join(tmp, 'null') : dir;
      if (kind === 'null') nullData(dir, data, pairs);
      const arms = {};
      for (const [name, root] of [['old', baseline], ['new', ROOT]]) {
        const worker = [__filename, 'arm', root, data, path.join(tmp, kind + name), JSON.stringify(pairs), String(per), String(cycles)];
        execFileSync(process.execPath, worker, { stdio: 'inherit' });
        arms[name] = read(path.join(tmp, kind + name, 'arm.json'));
      }
      const horizon = Math.min(arms.old.cpu_s, arms.new.cpu_s);
      const matched = x => x.traces.filter(t => t.cpu_s <= horizon).at(-1) || summarize([], 0, 0);
      report.markets[kind] = { ...arms, equalCpu: { seconds: horizon, old: matched(arms.old), new: matched(arms.new) } };
      fs.mkdirSync(path.dirname(out), { recursive: true }); write(out, report);
    }
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
}
if (require.main === module && process.argv[2] === 'arm') {
  const [root, dir, work, pairs, per, cycles] = process.argv.slice(3);
  write(path.join(work, 'arm.json'), arm(root, dir, work, JSON.parse(pairs), +per, +cycles));
}
module.exports = { paired };

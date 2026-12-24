/* Autolab – the learner: what the search has learnt, and how that steers the next cycle (docs/AUTOLAB.md §Учитель).
 *
 * What it learns from: discovery results only (R0–R2 on T and V). Holdout and forward results never come in – the
 * update function reads `stage`, `r1`, `v` and the A/B outcomes and nothing else (tests/test_autolab.py checks it).
 *
 *   genes       for every gene value (timeframe 2h, condition «ложный пробой», stop 2.5 ATR, asset SKL, «4h × MACD» …)
 *               a Beta posterior of «this gene's genomes get through the rungs» (bounded discovery reward including validation/stress/portfolio quality)
 *   operators   the same for each way of making a genome (random, each mutation, crossover, transfer, corrective)
 *   diagnoses   for each kind of error analysis (side, volatility, trend, session, weekend, give-back, hold): how often
 *               its fix improved the parent on V – the causal test, since the fix was found on T
 *   components  ablation: how often removing a component made the genome worse on T and V (it was useful)
 *   patterns    statistical regularities of the asset (conditional moves after a condition on T) as prior hints
 *   elites      the best genomes so far: parents for mutation, crossover and transfer
 *   control     a blind group drawn exactly like the first random search; the learner's weight follows whether its own
 *               genomes do better than the control's – if not, it loses influence (no self-deception)
 */
'use strict';
const L = require('./lib.js');
const G = require('./genome.js');
const { correlation } = require('./portfolio.js');

const GRADE = [0, 0.04, 0.16, 0.50];
const OPS = ['random', 'mutate:param', 'mutate:risk', 'mutate:tf', 'mutate:filter', 'mutate:add', 'mutate:drop', 'mutate:swap', 'mutate:exit',
  'mutate:side', 'crossover', 'transfer', 'pattern'];
const DIAGS = ['side', 'vol', 'trend', 'session', 'weekend', 'giveback', 'hold'];

function fresh(proto) {
  return { v: 2, cycle: 0, weight: proto.search.learner_weight.start, genes: {}, ops: {}, diags: {}, comps: {}, patterns: {}, elites: [],
    yields: [], evals: 0, history: [] };
}

// Old posteriors used a different reward. Keep their relative evidence as a weak prior and preserve all trial counts.
function migrate(state) {
  if (state.v >= 2) return state;
  for (const p of [...Object.values(state.genes).flatMap(Object.values), ...Object.values(state.ops)]) {
    const mean = p[0] / (p[0] + p[1]), n = Math.min(8, p[2]);
    p[0] = 1 + n * mean; p[1] = 1 + n * (1 - mean);
  }
  state.yields = [];
  for (const e of state.elites) e.score = GRADE[Math.min(3, e.stage)] || 0;
  state.v = 2;
  return state;
}

function frequency(tpm) {
  if (!(tpm > 0)) return 0;
  return Math.min(1, tpm / 15, 40 / tpm);
}

function score(r) {
  const stage = Math.min(3, r.stage || 0);
  if (stage < 2) return GRADE[stage];
  const v = r.v || {}, stress = r.stress || {}, p = r.portfolioV;
  const robust = stress.net > 0 ? Math.min(1, Math.max(0, (stress.pf - 1) / 0.3)) : 0;
  const decorrelated = p && p.status !== 'unavailable' ? Math.max(0, 1 - Math.max(0, p.maxCorr)) : 0;
  const contribution = p?.qualified ? (p.deltaNet > 0 ? 1 : 0.5) : 0;
  const quality = (v.net > 0 && v.pf >= 1.2 ? frequency(v.tpm) : 0) * 0.4 +
    0.25 * robust + 0.15 * decorrelated + 0.20 * contribution;
  return GRADE[stage] + (stage === 3 ? 0.5 : 0.2) * quality;
}

function post(tab, gene, value) {
  const g = tab[gene] || (tab[gene] = {});
  const k = String(value);
  return g[k] || (g[k] = [1, 1, 0]);   // [alpha, beta, n] – Beta(1,1)
}
function credit(tab, gene, value, s) { const p = post(tab, gene, value); p[0] += s; p[1] += 1 - Math.min(1, s); p[2]++; }

/* genes for the learner: the genome's own plus joint ones (timeframe × rule/condition, asset × rule/condition) */
function learnGenes(g) {
  const out = G.genes(g);
  if (g.kind === 'rule') out.push(['tf×logic', `${g.tf}|${g.rule}`], ['pair×logic', `${g.pair}|${g.rule}`]);
  else for (const e of g.entry) out.push(['tf×logic', `${g.tf}|${e.p}`], ['pair×logic', `${g.pair}|${e.p}`]);
  return out;
}

/* tempered Thompson draw: the posterior mean is kept, its confidence capped at CAP pseudo-observations – the market
   changes and a sharp posterior would draw the same genome again and again (the plan needs new ones) */
const CAP = 60;
function draw(rnd, a, b) {
  const k = Math.min(1, CAP / Math.max(1e-9, a + b));
  return L.betaS(rnd, 1 + (a - 1) * k, 1 + (b - 1) * k);
}

/* the learner's chooser: Thompson sampling over the posteriors of the options (joint genes shrink to the marginal) */
function chooser(state, rnd, ctx = {}) {
  return (gene, options) => {
    let best = options[0], bestV = -1;
    for (const o of options) {
      const p = (state.genes[gene] || {})[String(o)] || [1, 1, 0];
      let v = draw(rnd, p[0], p[1]);
      const lg = gene === 'rule' || gene === 'prim' ? String(o) : null;
      if (lg && ctx.tf) { const j = (state.genes['tf×logic'] || {})[`${ctx.tf}|${lg}`]; if (j) v = Math.sqrt(v * draw(rnd, j[0], j[1])); }
      if (lg && ctx.pair) {
        const j = (state.genes['pair×logic'] || {})[`${ctx.pair}|${lg}`];
        const hint = (state.patterns[ctx.pair] || {})[lg] || 0;
        if (j || hint) v = Math.sqrt(v * draw(rnd, (j ? j[0] : 1) + hint, j ? j[1] : 1));
      }
      if (v > bestV) { bestV = v; best = o; }
    }
    if (gene === 'tf') ctx.tf = best;
    return best;
  };
}

function thompsonPick(rnd, tab, names) {
  let best = names[0], bv = -1;
  for (const n of names) { const p = tab[n] || [1, 1, 0]; const v = draw(rnd, p[0], p[1]); if (v > bv) { bv = v; best = n; } }
  return best;
}

/* ------------------------------------------------------------------ the plan of one cycle */
/* assets: [{ pair, shard, hasFund, discOk }]; known: Set of keys already evaluated; returns items [{ g, op, grp, parent }] */
/* a statistical regularity of the asset (shard.js mine) turned into a testable genome: the condition as the entry, an
   exit that fits a short edge, a stop */
function fromPattern(rnd, pat, pair, choose) {
  const x = pat.horizon ? 'none' : L.pick(rnd, ['cond_off', 'flip', 'none', 'none']);
  const g = { v: 1, kind: 'combo', pair, tf: pat.tf, entry: [{ ...pat.cond }], filters: { htf: 0, vol: 0, session: 0, weekend: 0, adx: 0, side: pat.side || 0 },
    exit: { x, len: 0 }, risk: { sl: choose('risk.sl', G.RISK.sl), tp: choose('risk.tp', G.RISK.tp), tr: 0, hold: pat.horizon || (x === 'none' ? L.pick(rnd, [6, 12, 24]) : choose('risk.hold', G.RISK.hold)) } };
  return G.validGenome(G.norm(g)) ? g : null;
}

function similarity(a, b) {
  if (!a || !b) return null;
  const x = [], y = [], fa = [], fb = [];
  for (let i = 0; i < a.r.length; i++) {
    const j = a.d0 + i - b.d0;
    if (!Number.isFinite(a.r[i]) || !Number.isFinite(b.r[j])) continue;
    x.push(a.r[i]); y.push(b.r[j]);
    if (Number.isFinite(a.fund[i]) && Number.isFinite(b.fund[j])) { fa.push(a.fund[i]); fb.push(b.fund[j]); }
  }
  const corr = x.length >= 60 ? correlation(x, y) : null;
  if (corr == null) return null;
  const vol = Math.min(L.sd(x), L.sd(y)) / Math.max(L.sd(x), L.sd(y));
  let funding = null;
  if (fa.length >= 30) {
    const distance = Math.abs(L.mean(fa) - L.mean(fb)) + Math.abs(L.sd(fa) - L.sd(fb));
    funding = 1 / (1 + distance / Math.max(0.0001, L.sd(fa) + L.sd(fb)));
  }
  const score = 0.60 * (1 + corr) / 2 + 0.25 * vol + 0.15 * (funding ?? 0);
  return { score: L.r4(score), corr: L.r4(corr), volatility: L.r4(vol), funding: L.r4(funding), days: x.length };
}

function region(g) {
  return [g.pair, g.tf, g.kind, G.entryShape(g)].join('|');
}

// Discovery records only. Old low-rung rows lack a genome and contribute only to their broader cell.
function observeRegion(index, m) {
  if (m.w === 'short discovery' || m.w?.startsWith('error:')) return;
  const keys = [`${m.p}|${m.tf}|${m.kd}`];
  const fine = m.region || (m.g && region(m.g));
  if (fine) keys.push(fine);
  for (const key of keys) {
    const cell = index.get(key) || [0, 0, 0];
    cell[0]++; if (m.s >= 2) cell[1]++; if (m.s >= 3) cell[2]++;
    index.set(key, cell);
  }
}

function cold(index, g) {
  const dead = c => c && ((c[0] >= 60 && !c[1]) || (c[0] >= 240 && !c[2] && c[1] / c[0] < 0.02));
  const fine = index.get(region(g));
  if (fine) return dead(fine);
  // Historical coarse failures must not rule out newly introduced primitives and temporal entries.
  return g.kind === 'rule' && dead(index.get(`${g.pair}|${g.tf}|${g.kind}`));
}

function structuralSlots(proto, budget) {
  const share = Math.max(0, Math.min(0.15, proto.search.structural_share || 0));
  return Math.floor(budget * share);
}

function plan(state, proto, assets, budget, seed, known, patterns, regions = new Map(), examined = new Set(), replay = [], audit = {}, trace) {
  const rnd = L.mulberry32(seed);
  const S = proto.search;
  const pool = assets.filter((a) => a.discOk);
  if (!pool.length) return [];
  const items = [], seen = new Set(), cnt = { control: 0, explore: 0, transfer: 0, guided: 0, structural: 0 };
  const plannedByFamily = new Map();
  const familyBudget = Math.max(8, Math.ceil(budget * 0.02));
  const push = (g, op, grp, parent) => {
    const tally = audit[op === 'replay' ? 'replay' : grp] ||= {};
    const count = outcome => {
      tally[outcome] = (tally[outcome] || 0) + 1;
      if (trace) trace.push({ g, grp, op, parent, outcome });
      return outcome === 'accepted';
    };
    if (!g || !G.validGenome(g)) return count('invalid');
    if (G.isStructural(g) && grp !== 'structural') return count('outside_structural_share');
    if (!G.supported(g, byPair.get(g.pair))) return count('unsupported');
    const k = G.key(g);
    if (known.has(k)) return count('known');
    if (seen.has(k)) return count('duplicate');
    if (grp === 'guided' || grp === 'transfer' || grp === 'structural') {
      const family = G.family(g), n = plannedByFamily.get(family) || 0;
      if (examined.has(family)) return count('examined');
      if (n >= familyBudget) return count('family_budget');
      if (op !== 'replay' && cold(regions, g) && L.seedOf(seed, k, 'probe') % 10 !== 0) return count('cold');
      plannedByFamily.set(family, n + 1);
    }
    seen.add(k);
    items.push({ g, k, op, grp: op === 'replay' ? 'replay' : grp, parent: parent || null });
    cnt[grp]++;
    return count('accepted');
  };
  const nControl = Math.round(budget * S.control_share);
  const nGuided = Math.round((budget - nControl) * state.weight);
  const nExplore = Math.max(Math.round(budget * S.explore_share_min) - nControl, budget - nControl - nGuided);
  const nTransfer = Math.min(Math.round(budget * S.transfer_share_max), Math.round(nGuided * 0.25));
  const byPair = new Map(pool.map((a) => [a.pair, a]));
  // control: exactly the blind random search (asset, timeframe, kind and every gene uniform)
  for (let t = 0; t < nControl * 5 && cnt.control < nControl; t++) {
    const a = L.pick(rnd, pool);
    push(G.random(rnd, { ...a }, G.uniform(rnd)), 'random', 'control');
  }
  // explore: uniform genes, assets weighted towards the least searched
  const tried = (p) => ((state.genes.pair || {})[p] || [1, 1, 0])[2];
  for (let t = 0; t < nExplore * 5 && cnt.explore < nExplore; t++) {
    const a = L.weightedPick(rnd, pool, pool.map((x) => 1 / Math.sqrt(1 + tried(x.pair))));
    push(G.random(rnd, { ...a }, G.uniform(rnd)), 'random', 'explore');
  }
  // Transfer a frozen discovery parent unchanged; rank other assets on common pre-cutoff observations.
  const elites = diverseElites(state.elites.filter(e => !G.isStructural(e.g)));
  const best = elites.filter(e => e.stage >= 3);
  const parents = best.slice(0, 60).map(e => ({ g: e.g, k: e.k }));
  for (const [pair, list] of Object.entries(patterns || {})) {
    for (const pat of list.filter(p => p.t >= 3).slice(0, 2)) {
      const g = fromPattern(rnd, pat, pair, chooser(state, rnd, { pair, tf: pat.tf }));
      if (g) parents.push({ g, k: G.key(g) });
    }
  }
  const neighbors = new Map();
  for (const parent of L.shuffle(rnd, parents)) {
    if (cnt.transfer >= nTransfer) break;
    const source = byPair.get(parent.g.pair);
    if (!source?.profile) continue;
    if (!neighbors.has(source.pair)) {
      const sorted = pool.filter(a => a.pair !== source.pair).map(a => ({ a, sim: similarity(source.profile, a.profile) }))
        .filter(x => x.sim).sort((a, b) => b.sim.score - a.sim.score || a.a.pair.localeCompare(b.a.pair));
      neighbors.set(source.pair, sorted);
    }
    const targets = neighbors.get(source.pair).filter(x => G.supported(parent.g, x.a)).slice(0, 3);
    for (const { a, sim } of targets) {
      const g = { ...G.clone(parent.g), pair: a.pair };
      if (push(g, 'transfer', 'transfer', parent.k)) {
        items[items.length - 1].similarity = { source: source.pair, ...sim };
        break;
      }
    }
  }
  const nG = budget - cnt.control - cnt.explore - cnt.transfer;
  for (const { g, parent } of replay) {
    if (cnt.guided >= nG) break;
    if (byPair.has(g.pair)) push(g, 'replay', 'guided', parent);
  }
  const nStructural = Math.min(structuralSlots(proto, budget), Math.floor((nG - cnt.guided) / 2));
  const nLegacyGuided = nG - nStructural;
  const pats = {};
  for (const [p, list] of Object.entries(patterns || {})) { const pos = list.filter((x) => x.t > 0); if (pos.length && byPair.has(p)) pats[p] = pos; }
  const leads = Object.entries(pats).flatMap(([pair, list]) => list.map(pat => ({ pair, pat })))
    .sort((a, b) => b.pat.t - a.pat.t || a.pair.localeCompare(b.pair));
  for (const { pair, pat } of leads.slice(0, Math.ceil(nLegacyGuided / 8))) {
    if (cnt.guided >= nLegacyGuided) break;
    push(fromPattern(rnd, pat, pair, chooser(state, rnd, { pair, tf: pat.tf })), 'pattern', 'guided');
  }
  const guidedRandom = () => {
    const a = byPair.get(thompsonPick(rnd, state.genes.pair || {}, pool.map((x) => x.pair))) || L.pick(rnd, pool);
    return push(G.random(rnd, { ...a }, chooser(state, rnd, { pair: a.pair })), 'random', 'guided');
  };
  for (let t = 0; t < nLegacyGuided * 6 && cnt.guided < nLegacyGuided; t++) {
    const avail = OPS.filter((o) => o !== 'transfer' && (o !== 'pattern' || Object.keys(pats).length) && (elites.length || o === 'random' || o === 'pattern'));
    const op = thompsonPick(rnd, state.ops, avail);
    let ok = false;
    if (op === 'pattern') {
      const pair = L.pick(rnd, Object.keys(pats));
      const pt = L.pick(rnd, pats[pair]);
      ok = push(fromPattern(rnd, pt, pair, chooser(state, rnd, { pair, tf: pt.tf })), 'pattern', 'guided');
    } else if (op === 'crossover') {
      const a = L.pick(rnd, elites.slice(0, 60)), same = elites.filter((e) => e.k !== a.k && (e.g.pair === a.g.pair || e.g.tf === a.g.tf));
      if (same.length && byPair.has(a.g.pair)) ok = push(G.crossover(rnd, a.g, L.pick(rnd, same).g), op, 'guided', a.k);
    } else if (op !== 'random') {
      const e = elites[Math.min(elites.length - 1, Math.floor(Math.abs(L.gauss(rnd)) * 40))];
      const a = byPair.get(e.g.pair);
      if (a) ok = push(G.mutate(rnd, e.g, op.split(':')[1], a, chooser(state, rnd, { pair: a.pair, tf: e.g.tf })), op, 'guided', e.k);
    }
    if (!ok) guidedRandom();
  }
  // Use the existing guided allocation and keep at least half of its remaining places for legacy proposals.
  const structuralRng = L.mulberry32(L.seedOf(seed, 'structural-v1'));
  for (let t = 0; t < nStructural * 5 && cnt.structural < nStructural; t++) {
    const a = L.pick(structuralRng, pool);
    const choose = t % 2 ? chooser(state, structuralRng, { pair: a.pair }) : G.uniform(structuralRng);
    push(G.randomStructural(structuralRng, a, choose), 'structural', 'structural');
  }
  // Do not leave unused transfer or exhausted guided slots idle. The blind control allocation stays independent.
  for (let i = 0; items.length < budget && i < budget * 8; i++) {
    const a = L.pick(rnd, pool);
    push(G.random(rnd, a), 'random', 'explore');
  }
  return items;
}

/* what the shards get from the learner besides genomes: which error analyses to trust */
function diagWeights(state, rnd) {
  const out = {};
  for (const d of DIAGS) { const p = state.diags[d] || [1, 1, 0]; out[d] = +L.betaS(rnd, p[0], p[1]).toFixed(4); }
  return out;
}

/* ------------------------------------------------------------------ learning from one cycle's discovery results */
/* recs: [{ k, g, op, grp, parent, stage, r1?, v?, score? }], ab: corrective A/B outcomes, abl: ablation outcomes */
function update(state, proto, recs, ab, abl, patterns, cycle) {
  migrate(state);
  const grp = {};
  for (const r of recs) {
    if (!r.g) continue;
    const s = score(r);
    for (const [gene, value] of learnGenes(r.g)) credit(state.genes, gene, value, s);
    const op = r.op && r.op.startsWith('corrective') ? 'corrective' : r.op;
    if (op) { const p = state.ops[op] || (state.ops[op] = [1, 1, 0]); p[0] += s; p[1] += 1 - s; p[2]++; }
    const G2 = grp[r.grp] || (grp[r.grp] = { n: 0, s: 0, r1: 0, r2: 0 });
    G2.n++; G2.s += s; if (r.stage >= 2) G2.r1++; if (r.stage >= 3) G2.r2++;
    state.evals++;
    if (r.stage >= 2) addElite(state, r);
  }
  for (const x of ab || []) { const p = state.diags[x.type] || (state.diags[x.type] = [1, 1, 0]); p[2]++; if (x.helped) p[0]++; else p[1]++; }
  for (const x of abl || []) { const p = state.comps[x.part] || (state.comps[x.part] = [1, 1, 0]); p[2]++; if (x.useful) p[0]++; else p[1]++; }
  for (const [pair, hints] of Object.entries(patterns || {})) state.patterns[pair] = hints;
  // the learner's weight: guided vs blind control on the same data (window of cycles)
  state.yields.push({ cycle, guided: grp.guided || { n: 0, s: 0, r1: 0, r2: 0 }, control: grp.control || { n: 0, s: 0, r1: 0, r2: 0 },
    explore: grp.explore || { n: 0, s: 0, r1: 0, r2: 0 } });
  const W = proto.search.learner_weight;
  state.yields = state.yields.slice(-50);
  const win = state.yields.slice(-W.window_cycles);
  const sum = (k) => win.reduce((a, y) => ({ n: a.n + y[k].n, s: a.s + y[k].s }), { n: 0, s: 0 });
  const gS = sum('guided'), cS = sum('control');
  const lift = gS.n && cS.n ? (gS.s / gS.n) / Math.max(1e-9, cS.s / cS.n) : null;
  let decision = 'keep';
  if (gS.n >= 200 && cS.n >= 100) {
    // per-eval grade: compare means with a normal approximation (grades lie in [0,1])
    const z = zDiff(win, 'guided', 'control');
    const passes = (grp, rung) => win.reduce((n, y) => n + y[grp][rung], 0) / (grp === 'guided' ? gS.n : cS.n);
    if (z > 1.5 && passes('guided', 'r1') > passes('control', 'r1') && passes('guided', 'r2') > passes('control', 'r2')) { state.weight = Math.min(W.max, state.weight + W.step); decision = 'up'; }
    else if (z < -0.5) { state.weight = Math.max(W.min, state.weight - W.step); decision = 'down'; }
  }
  state.cycle = cycle;
  state.history.push({ cycle, weight: +state.weight.toFixed(3), lift: lift == null ? null : +lift.toFixed(3), decision });
  state.history = state.history.slice(-200);
  return { lift, decision, weight: state.weight };
}

function zDiff(win, a, b) {
  // treat each group's mean grade per cycle as a sample; Welch-like z on cycles weighted by n
  const ma = [], mb = [];
  for (const y of win) { if (y[a].n) ma.push(y[a].s / y[a].n); if (y[b].n) mb.push(y[b].s / y[b].n); }
  if (ma.length < 2 || mb.length < 2) {
    const A = win.reduce((s, y) => s + y[a].s, 0) / Math.max(1, win.reduce((s, y) => s + y[a].n, 0));
    const B = win.reduce((s, y) => s + y[b].s, 0) / Math.max(1, win.reduce((s, y) => s + y[b].n, 0));
    const nb = win.reduce((s, y) => s + y[b].n, 0), na = win.reduce((s, y) => s + y[a].n, 0);
    const v = (A * (1 - A)) / Math.max(1, na) + (B * (1 - B)) / Math.max(1, nb);
    return v > 0 ? (A - B) / Math.sqrt(v) : 0;
  }
  const se = Math.sqrt(L.sd(ma) ** 2 / ma.length + L.sd(mb) ** 2 / mb.length);
  return se > 0 ? (L.mean(ma) - L.mean(mb)) / se : 0;
}

function diverseElites(elites) {
  const count = new Map();
  return elites.filter(e => {
    const key = G.family(e.g), n = (count.get(key) || 0) + 1;
    count.set(key, n);
    return n <= 8;
  }).slice(0, 300);
}

function addElite(state, r) {
  if (state.elites.some((e) => e.k === r.k)) return;
  state.elites.push({ k: r.k, g: r.g, score: +score(r).toFixed(4), stage: r.stage, cycle: state.cycle + 1 });
  state.elites.sort((a, b) => b.score - a.score || a.k.localeCompare(b.k));
  state.elites = diverseElites(state.elites);
}

module.exports = { OPS, DIAGS, GRADE, fresh, migrate, frequency, similarity, region, observeRegion, cold, structuralSlots, plan, chooser, update, diagWeights, learnGenes, score, thompsonPick };

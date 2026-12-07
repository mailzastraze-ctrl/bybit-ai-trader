/* Autolab – the learner: what the search has learnt, and how that steers the next cycle (docs/AUTOLAB.md §Учитель).
 *
 * What it learns from: discovery results only (R0–R2 on T and V). Holdout and forward results never come in – the
 * update function reads `stage`, `r1`, `v` and the A/B outcomes and nothing else (tests/test_autolab.py checks it).
 *
 *   genes       for every gene value (timeframe 2h, condition «ложный пробой», stop 2.5 ATR, asset SKL, «4h × MACD» …)
 *               a Beta posterior of «this gene's genomes get through the rungs» (graded: R0 0.15, R1 1, R2 1 + bonus)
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

const GRADE = [0, 0.15, 1, 1];
const R2_BONUS = 2;
const OPS = ['random', 'mutate:param', 'mutate:risk', 'mutate:tf', 'mutate:filter', 'mutate:add', 'mutate:drop', 'mutate:swap', 'mutate:exit',
  'mutate:side', 'crossover', 'transfer', 'pattern'];
const DIAGS = ['side', 'vol', 'trend', 'session', 'weekend', 'giveback', 'hold'];

function fresh(proto) {
  return { v: 1, cycle: 0, weight: proto.search.learner_weight.start, genes: {}, ops: {}, diags: {}, comps: {}, patterns: {}, elites: [],
    yields: [], evals: 0, history: [] };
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
  const x = L.pick(rnd, ['cond_off', 'flip', 'none', 'none']);
  const g = { v: 1, kind: 'combo', pair, tf: pat.tf, entry: [{ ...pat.cond }], filters: { htf: 0, vol: 0, session: 0, weekend: 0, adx: 0, side: 0 },
    exit: { x, len: 0 }, risk: { sl: choose('risk.sl', G.RISK.sl), tp: choose('risk.tp', G.RISK.tp), tr: 0, hold: x === 'none' ? L.pick(rnd, [6, 12, 24]) : choose('risk.hold', G.RISK.hold) } };
  return G.validGenome(G.norm(g)) ? g : null;
}

function plan(state, proto, assets, budget, seed, known, patterns) {
  const rnd = L.mulberry32(seed);
  const S = proto.search;
  const pool = assets.filter((a) => a.discOk);
  if (!pool.length) return [];
  const items = [], seen = new Set(), cnt = { control: 0, explore: 0, transfer: 0, guided: 0 };
  const push = (g, op, grp, parent) => {
    if (!g) return false;
    const k = G.key(g);
    if (known.has(k) || seen.has(k)) return false;
    seen.add(k);
    items.push({ g, k, op, grp, parent: parent || null });
    cnt[grp]++;
    return true;
  };
  const nControl = Math.round(budget * S.control_share);
  const nGuided = Math.round((budget - nControl) * state.weight);
  const nExplore = Math.max(Math.round(budget * S.explore_share_min) - nControl, budget - nControl - nGuided);
  const nTransfer = Math.min(Math.round(budget * S.transfer_share_max), Math.round(nGuided * 0.25));
  const byPair = new Map(pool.map((a) => [a.pair, a]));
  // control: exactly the blind random search (asset, timeframe, kind and every gene uniform)
  for (let t = 0; t < nControl * 5 && cnt.control < nControl; t++) {
    const a = L.pick(rnd, pool);
    push(G.random(rnd, { pair: a.pair, hasFund: a.hasFund }, G.uniform(rnd)), 'random', 'control');
  }
  // explore: uniform genes, assets weighted towards the least searched
  const tried = (p) => ((state.genes.pair || {})[p] || [1, 1, 0])[2];
  for (let t = 0; t < nExplore * 5 && cnt.explore < nExplore; t++) {
    const a = L.weightedPick(rnd, pool, pool.map((x) => 1 / Math.sqrt(1 + tried(x.pair))));
    push(G.random(rnd, { pair: a.pair, hasFund: a.hasFund }, G.uniform(rnd)), 'random', 'explore');
  }
  // transfer: an elite's genome on another asset
  const elites = state.elites;
  for (let t = 0; t < nTransfer * 5 && elites.length && cnt.transfer < nTransfer; t++) {
    const e = L.pick(rnd, elites.slice(0, 40));
    const a = L.pick(rnd, pool);
    if (a.pair === e.g.pair) continue;
    const c = G.clone(e.g); c.pair = a.pair;
    if (c.kind === 'combo' && c.entry.some((x) => x.p === 'fund') && !a.hasFund) continue;
    push(G.norm(c), 'transfer', 'transfer', e.k);
  }
  // guided: the operator bandit decides between new genomes from the posteriors and evolution of the elites; an operator
  // that cannot make a new genome this time (no elite of a pair, a duplicate) falls back to a guided random genome
  const nG = nGuided - nTransfer;
  const pats = {};
  for (const [p, list] of Object.entries(patterns || {})) { const pos = list.filter((x) => x.t > 0); if (pos.length && byPair.has(p)) pats[p] = pos; }
  const guidedRandom = () => {
    const a = byPair.get(thompsonPick(rnd, state.genes.pair || {}, pool.map((x) => x.pair))) || L.pick(rnd, pool);
    return push(G.random(rnd, { pair: a.pair, hasFund: a.hasFund }, chooser(state, rnd, { pair: a.pair })), 'random', 'guided');
  };
  for (let t = 0; t < nG * 6 && cnt.guided < nG; t++) {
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
      if (a) ok = push(G.mutate(rnd, e.g, op.split(':')[1], { hasFund: a.hasFund }, chooser(state, rnd, { pair: a.pair, tf: e.g.tf })), op, 'guided', e.k);
    }
    if (!ok) guidedRandom();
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
  const grp = {};
  for (const r of recs) {
    if (!r.g) continue;
    const s = GRADE[Math.min(3, r.stage || 0)];
    for (const [gene, value] of learnGenes(r.g)) credit(state.genes, gene, value, s);
    if (r.stage >= 3) for (const [gene, value] of learnGenes(r.g)) { const p = post(state.genes, gene, value); p[0] += R2_BONUS; }
    const op = r.op && r.op.startsWith('corrective') ? 'corrective' : r.op;
    if (op) { const p = state.ops[op] || (state.ops[op] = [1, 1, 0]); p[0] += s + (r.stage >= 3 ? R2_BONUS : 0); p[1] += 1 - s; p[2]++; }
    const G2 = grp[r.grp] || (grp[r.grp] = { n: 0, s: 0, r1: 0, r2: 0 });
    G2.n++; G2.s += s + (r.stage >= 3 ? R2_BONUS : 0); if (r.stage >= 2) G2.r1++; if (r.stage >= 3) G2.r2++;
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
    // per-eval grade: compare means with a normal approximation (grades are 0 / 0.15 / 1 / 3)
    const z = zDiff(win, 'guided', 'control');
    if (z > 1.5) { state.weight = Math.min(W.max, state.weight + W.step); decision = 'up'; }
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
    const v = (A * (3 - A)) / Math.max(1, na) + (B * (3 - B)) / Math.max(1, nb);
    return v > 0 ? (A - B) / Math.sqrt(v) : 0;
  }
  const se = Math.sqrt(L.sd(ma) ** 2 / ma.length + L.sd(mb) ** 2 / mb.length);
  return se > 0 ? (L.mean(ma) - L.mean(mb)) / se : 0;
}

function score(r) {   // the elite order: Sharpe on T+V when known, else on T; trade frequency 15–30+/month gets a mild bonus
  const base = r.tv ? r.tv.sharpe : r.r1 ? r.r1.sharpe : 0;
  const tpm = r.r1 ? r.r1.tpm : 0;
  return base * (1 + 0.15 * Math.min(1, tpm / 15)) + (r.stage >= 3 ? 1 : 0);
}
function addElite(state, r) {
  if (state.elites.some((e) => e.k === r.k)) return;
  state.elites.push({ k: r.k, g: r.g, score: +score(r).toFixed(4), stage: r.stage, cycle: state.cycle + 1 });
  state.elites.sort((a, b) => b.score - a.score);
  state.elites = state.elites.slice(0, 300);
}

module.exports = { OPS, DIAGS, GRADE, fresh, plan, chooser, update, diagWeights, learnGenes, score, thompsonPick };

/* Autolab – a strategy as a genome: what it trades, how it enters, filters and exits (docs/AUTOLAB.md §Геном).
 *
 *   kind 'rule'   one of the screen's ten rules (screen.js FAMILY) with its parameters, the bot-twin filters of combo.js
 *                 and the screen's exits – a strategy of this kind can be traded by the bot as it is.
 *   kind 'combo'  research entries on the first bar of an AND, a temporal setup or a bounded OR, with the same filters
 *                 and exits. An OR can require a common market regime.
 *
 * Every random choice goes through `choose(gene, options)`, so the same code draws blind (uniform) or guided by the
 * learner (learner.js), and every genome lists its genes for the learner's credit.
 */
'use strict';
const E = require('../engine.js');
const S = require('../screen.js');
const C = require('../combo.js');
const PR = require('./prims.js');
const L = require('./lib.js');

const TFS = ['1h', '2h', '4h', '6h', '12h'];
const TF_H = { '1h': 1, '2h': 2, '4h': 4, '6h': 6, '12h': 12 };
const RULES = Object.keys(S.FAMILY);
const PRIMS = Object.keys(PR.PRIMS);
const RISK = { sl: [1.5, 2, 2.5, 3, 4], tp: [0, 1.5, 2, 3, 4], tr: [0, 2, 3], hold: [0, 6, 12, 24, 48, 96, 168] };
const FILTERS = { htf: [0, 50, 100, 200], vol: [0, 1, 2], session: [0, 1, 2, 3, 4], weekend: [0, 1], adx: [0, 1, 2], side: [0, 1, 2] };
const EXITS = ['none', 'flip', 'ma_cross', 'ma_touch', 'cond_off'];
const MA_LEN = [10, 20, 30, 50, 80, 100];
const NCOND = [1, 2, 3];
const KINDS = ['rule', 'combo'];

const uniform = (rnd) => (gene, options) => L.pick(rnd, options);

function gridOf(q) { const k = Math.round((q.max - q.min) / q.step); const out = []; for (let i = 0; i <= k; i++) out.push(+(q.min + i * q.step).toFixed(6)); return out; }

function drawParams(rnd, defs, choose, prefix) {
  const p = {};
  for (const q of defs) p[q.key] = choose(`${prefix}.${q.key}`, gridOf(q));
  return p;
}

/* filters: first how many (0–2), then which and their setting – a genome with every filter on would rarely trade */
const NFILT = [0, 1, 2];
function filtersFor(tf, choose) {
  const f = { ...C.OFF };
  const n = choose('nfilt', NFILT);
  const keys = Object.keys(FILTERS).filter((k) => !(k === 'session' && TF_H[tf] > 2));   // sessions only on 1h–2h candles
  for (let k = 0; k < n; k++) {
    const left = keys.filter((x) => !f[x]);
    if (!left.length) break;
    const which = choose('filter', left);
    f[which] = choose('f.' + which, FILTERS[which].filter((v) => v));
  }
  return f;
}

const AFTER_BARS = [1, 2, 3, 6];
const REGIMES = PRIMS.filter(p => PR.PRIMS[p].regime);
const DIRECTIONAL = PRIMS.filter(p => !PR.PRIMS[p].both && !PR.PRIMS[p].regime);
const OR_EXITS = EXITS.filter(x => x !== 'cond_off');
const isStructural = g => g.kind === 'combo' && g.join === 'or';
const atoms = g => g.after ? [...g.entry, g.after.event] : g.regime ? [...g.entry, g.regime] : g.entry;

function available(p, ctx) {
  const def = PR.PRIMS[p];
  return (!def.fund || !!ctx?.hasFund) && (!def.oi || !!ctx?.hasOI);
}
function supported(g, ctx) {
  return g.kind === 'rule' || atoms(g).every(e => available(e.p, ctx));
}
function condFor(rnd, choose, tf, ctx, avoid, choices = PRIMS, gene = 'prim') {
  const pool = choices.filter(p => available(p, ctx) && !avoid?.has(p));
  if (!pool.length) return null;
  const p = choose(gene, pool), def = PR.PRIMS[p];
  const e = { p };
  for (const q of def.params) {
    let grid = gridOf(q);
    if (def.valid && q.key === 'hrs') grid = grid.filter(hrs => def.valid({ hrs }, TF_H[tf]));
    if (!grid.length) return null;
    e[q.key] = choose(`${p}.${q.key}`, grid);
  }
  return e;
}

function riskFor(choose) {
  return { sl: choose('risk.sl', RISK.sl), tp: choose('risk.tp', RISK.tp), tr: choose('risk.tr', RISK.tr), hold: choose('risk.hold', RISK.hold) };
}

function exitFor(choose, exits) {
  const x = choose('exit', exits);
  return { x, len: x === 'ma_cross' || x === 'ma_touch' ? choose('exit.len', MA_LEN) : 0 };
}

/* a new genome; ctx = { pair, tf?, kind?, hasFund } */
function random(rnd, ctx, choose) {
  choose = choose || uniform(rnd);
  const tf = ctx.tf || choose('tf', TFS);
  const kind = ctx.kind || choose('kind', KINDS);
  const risk = riskFor(choose);
  const filters = filtersFor(tf, choose);
  if (kind === 'rule') {
    for (let tries = 0; tries < 30; tries++) {
      const rule = choose('rule', RULES);
      const st = E.STRATEGIES.find((x) => x.id === rule);
      const params = S.symmetric(rule, drawParams(rnd, st.params, (g, o) => choose(`${rule}.${g.split('.').pop()}`, o), rule));
      if (st.valid && !st.valid(params)) continue;
      return norm({ v: 1, kind, pair: ctx.pair, tf, rule, params, filters, risk });
    }
  }
  const n = choose('ncond', NCOND), entry = [], used = new Set();
  // Temporal logic is optional so historical, simultaneous genomes keep their original identity.
  const timed = choose('temporal', [0, 0, 0, 1]);
  let after;
  for (let k = 0; k < n; k++) {
    const e = condFor(rnd, choose, tf, ctx, used, timed && k === 0 ? REGIMES : PRIMS);
    if (e) { used.add(e.p); entry.push(e); }
  }
  if (timed) {
    const event = condFor(rnd, choose, tf, ctx, used, PRIMS.filter(p => !REGIMES.includes(p)), 'event');
    if (event) after = { event, bars: choose('after.bars', AFTER_BARS) };
  }
  const exit = exitFor(choose, EXITS);
  return norm({ v: 1, kind: 'combo', pair: ctx.pair, tf, entry, ...(after ? { after } : {}), filters, exit, risk });
}

function randomStructural(rnd, ctx, choose = uniform(rnd)) {
  const tf = ctx.tf || choose('tf', TFS);
  const regime = choose('or.gated', [0, 1]) ? condFor(rnd, choose, tf, ctx, null, REGIMES, 'or.regime') : null;
  const n = regime ? 2 : choose('or.ncond', [2, 3]);
  const entry = [], used = new Set();
  for (let k = 0; k < n; k++) {
    const e = condFor(rnd, choose, tf, ctx, used, DIRECTIONAL);
    if (!e) return null;
    entry.push(e);
    used.add(e.p);
  }
  return norm({ v: 1, kind: 'combo', pair: ctx.pair, tf, join: 'or', entry, ...(regime ? { regime } : {}),
    filters: filtersFor(tf, choose), exit: exitFor(choose, OR_EXITS), risk: riskFor(choose) });
}

/* canonical order: conditions sorted, so the same logic is one key */
function norm(g) {
  if (g.entry) {
    if (isStructural(g)) {
      g.entry = [...new Map(g.entry.map(e => [L.canon(e), e])).values()];
      if (g.entry.length === 1 && !g.after && OR_EXITS.includes(g.exit?.x) &&
          (!g.regime || REGIMES.includes(g.regime.p))) {
        if (g.regime) g.entry.push(g.regime);
        delete g.regime;
        delete g.join;
      }
    }
    g.entry = g.entry.slice().sort((a, b) => L.canon(a) < L.canon(b) ? -1 : 1);
  }
  if (g.filters) for (const k of Object.keys(C.OFF)) g.filters[k] = +g.filters[k] || 0;
  return g;
}
const key = g => L.keyOf(isStructural(g) ? norm({ ...g, filters: { ...g.filters } }) : g);

function entryShape(g) {
  if (g.kind === 'rule') return g.rule;
  const ps = g.entry.map(e => e.p).sort();
  if (isStructural(g)) return '(' + ps.join(' OR ') + ')' + (g.regime ? ' AND ' + g.regime.p : '');
  return ps.join('+') + (g.after ? '<' + g.after.event.p : '');
}

// The registered family shares one holdout look across parameters and logical forms using the same primitives.
function family(g) {
  const logic = g.kind === 'rule' ? g.rule : atoms(g).map(e => e.p).sort().join('+');
  return [g.pair, g.tf, g.kind, logic].join('|');
}

/* the genes a genome is made of – the learner credits each of them with the genome's result */
function genes(g) {
  const out = [['tf', g.tf], ['kind', g.kind], ['pair', g.pair], ['risk.sl', g.risk.sl], ['risk.tp', g.risk.tp], ['risk.tr', g.risk.tr],
    ['risk.hold', g.risk.hold]];
  const act = Object.entries(g.filters || {}).filter(([, v]) => v);
  out.push(['nfilt', Math.min(2, act.length)]);
  for (const [k, v] of act) out.push(['filter', k], ['f.' + k, v]);
  if (g.kind === 'rule') {
    out.push(['rule', g.rule]);
    for (const [k, v] of Object.entries(g.params)) out.push([`${g.rule}.${k}`, v]);
  } else {
    if (isStructural(g)) {
      out.push(['or.gated', g.regime ? 1 : 0]);
      if (g.regime) {
        out.push(['or.regime', g.regime.p]);
        for (const [k, v] of Object.entries(g.regime)) if (k !== 'p') out.push([`${g.regime.p}.${k}`, v]);
      } else out.push(['or.ncond', g.entry.length]);
      out.push(['exit', g.exit.x]);
    } else out.push(['ncond', g.entry.length], ['exit', g.exit.x], ['temporal', g.after ? 1 : 0]);
    if (g.after) {
      out.push(['event', g.after.event.p], ['after.bars', g.after.bars]);
      for (const [k, v] of Object.entries(g.after.event)) if (k !== 'p') out.push([`${g.after.event.p}.${k}`, v]);
    }
    if (g.exit.len) out.push(['exit.len', g.exit.len]);
    for (const e of g.entry) { out.push(['prim', e.p]); for (const [k, v] of Object.entries(e)) if (k !== 'p') out.push([`${e.p}.${k}`, v]); }
  }
  return out;
}

/* ---------------------------------------------------------------- compile to an engine rule */
function compile(g) {
  if (g.kind === 'rule') {
    const st = E.STRATEGIES.find((x) => x.id === g.rule);
    return { strat: C.wrap(st, g.filters), params: S.symmetric(g.rule, { ...g.params }) };
  }
  const strat = {
    id: 'auto_combo', name: 'Autolab combo', params: [],
    signals(d) {
      const n = d.c.length;
      const conditions = isStructural(g) ? [PR.alternativeMasks(d, g.entry, g.regime)] : g.entry.map(e => PR.masks(d, e));
      if (g.after) conditions.push(PR.afterMasks(d, g.after));
      const f = PR.filterMasks(d, g.filters);
      const r = E.ta.signals(n), x = g.exit.x, flip = x === 'flip';
      let lastLong = false, lastShort = false, lastCoreLong = false, lastCoreShort = false;
      for (let i = 0; i < n; i++) {
        let coreLong = true, coreShort = true;
        for (const mask of conditions) {
          coreLong = coreLong && !!mask.L[i];
          coreShort = coreShort && !!mask.S[i];
        }
        const long = coreLong && !!f.long[i], short = coreShort && !!f.short[i];
        if (i > 0) {
          if (long && !lastLong) r.longEntry[i] = 1;
          if (short && !lastShort) r.shortEntry[i] = 1;
          if (flip && coreShort && !lastCoreShort) r.longExit[i] = 1;
          if (flip && coreLong && !lastCoreLong) r.shortExit[i] = 1;
        }
        lastLong = long;
        lastShort = short;
        lastCoreLong = coreLong;
        lastCoreShort = coreShort;
      }
      if (x === 'ma_cross' || x === 'ma_touch') {
        const e = PR.cache(d, 'ema' + g.exit.len, () => E.ta.ema(d.c, g.exit.len));
        for (let i = 0; i < n; i++) {
          if (!Number.isFinite(e[i])) continue;
          if (x === 'ma_cross') { r.longExit[i] = d.c[i] < e[i] ? 1 : 0; r.shortExit[i] = d.c[i] > e[i] ? 1 : 0; }
          else { r.longExit[i] = d.c[i] >= e[i] ? 1 : 0; r.shortExit[i] = d.c[i] <= e[i] ? 1 : 0; }
        }
      } else if (x === 'cond_off') {
        const m = conditions[0];
        for (let i = 0; i < n; i++) { r.longExit[i] = m.L[i] ? 0 : 1; r.shortExit[i] = m.S[i] ? 0 : 1; }
      }
      return r;
    },
  };
  return { strat, params: {} };
}

function settings(g, d, stress) {
  const s = S.settings({ sl: g.risk.sl, tp: g.risk.tp, tr: g.risk.tr, hold: g.risk.hold }, d);
  if (stress) { s.takerFee *= stress.fee || 1; s.makerFee *= stress.fee || 1; s.slippage *= stress.slip || 1; }
  return s;
}

/* ---------------------------------------------------------------- operators */
function numericSlots(g) {   // [path, grid] of every parameter that can move by one step
  const out = [];
  if (g.kind === 'rule') {
    const st = E.STRATEGIES.find((x) => x.id === g.rule);
    for (const q of st.params) {
      if (g.rule === 'rsi_revert' && (q.key === 'upper' || q.key === 'exitS')) continue;   // symmetric twins
      if (g.rule === 'stoch' && q.key === 'hi') continue;
      out.push([['params', q.key], gridOf(q)]);
    }
  } else {
    g.entry.forEach((e, k) => { for (const q of PR.PRIMS[e.p].params) out.push([['entry', k, q.key], gridOf(q)]); });
    if (g.regime) for (const q of PR.PRIMS[g.regime.p].params) out.push([['regime', q.key], gridOf(q)]);
    if (g.after) {
      out.push([['after', 'bars'], AFTER_BARS]);
      for (const q of PR.PRIMS[g.after.event.p].params) out.push([['after', 'event', q.key], gridOf(q)]);
    }
    if (g.exit.len) out.push([['exit', 'len'], MA_LEN]);
  }
  for (const k of Object.keys(RISK)) out.push([['risk', k], RISK[k]]);
  return out;
}
const getAt = (o, path) => path.reduce((x, k) => x[k], o);
function setAt(o, path, v) { const last = path[path.length - 1]; path.slice(0, -1).reduce((x, k) => x[k], o)[last] = v; }
const clone = (g) => JSON.parse(JSON.stringify(g));

function validGenome(g) {
  if (g.kind === 'rule') { const st = E.STRATEGIES.find((x) => x.id === g.rule); return !st.valid || st.valid(S.symmetric(g.rule, { ...g.params })); }
  if (isStructural(g)) {
    if (g.after || !OR_EXITS.includes(g.exit?.x) || g.entry.length < 2 || atoms(g).length > 3 ||
        g.entry.some(e => !DIRECTIONAL.includes(e.p)) || (g.regime && !REGIMES.includes(g.regime.p))) return false;
  } else if (g.join != null || g.regime) return false;
  if (g.after && (!AFTER_BARS.includes(g.after.bars) || !g.entry.some(e => REGIMES.includes(e.p)) ||
    !g.after.event || g.entry.some(e => e.p === g.after.event.p))) return false;
  for (const e of atoms(g)) { const def = PR.PRIMS[e.p]; if (!def) return false; if (def.valid && !def.valid(e, TF_H[g.tf])) return false; }
  return g.entry.length >= 1 && g.entry.length <= 3 && new Set(g.entry.map((e) => e.p)).size === g.entry.length;
}

function stepParam(rnd, g, maxSteps = 2) {
  const c = clone(g), slots = numericSlots(c);
  const [path, grid] = L.pick(rnd, slots);
  const cur = getAt(c, path);
  let i = grid.findIndex((v) => Math.abs(v - cur) < 1e-9);
  if (i < 0) i = 0;
  const step = (1 + Math.floor(rnd() * maxSteps)) * (rnd() < 0.5 ? -1 : 1);
  setAt(c, path, grid[Math.max(0, Math.min(grid.length - 1, i + step))]);
  if (c.kind === 'rule') c.params = S.symmetric(c.rule, c.params);
  return norm(c);
}

/* one mutation; op chosen by the caller (learner's operator bandit) */
function mutate(rnd, g, op, ctx, choose) {
  choose = choose || uniform(rnd);
  let c = clone(g);
  if (op === 'param') c = stepParam(rnd, g);
  else if (op === 'risk') { const k = L.pick(rnd, Object.keys(RISK)); c.risk[k] = choose('risk.' + k, RISK[k]); }
  else if (op === 'tf') { const i = TFS.indexOf(g.tf); c.tf = TFS[Math.max(0, Math.min(TFS.length - 1, i + (rnd() < 0.5 ? -1 : 1)))]; if (TF_H[c.tf] > 2) c.filters.session = 0; }
  else if (op === 'filter') { const k = L.pick(rnd, Object.keys(FILTERS)); c.filters[k] = choose('f.' + k, k === 'session' && TF_H[c.tf] > 2 ? [0] : FILTERS[k]); }
  else if (op === 'side') c.filters.side = choose('f.side', [0, 1, 2].filter((v) => v !== g.filters.side));
  else if (op === 'add' && c.kind === 'combo' && c.entry.length < 3) c.entry.push(condFor(rnd, choose, c.tf, ctx, new Set([...c.entry.map((e) => e.p), c.after?.event.p])));
  else if (op === 'drop' && c.kind === 'combo' && c.entry.length > 1) c.entry.splice(Math.floor(rnd() * c.entry.length), 1);
  else if (op === 'swap' && c.kind === 'combo') {
    const k = Math.floor(rnd() * c.entry.length), cat = PR.PRIMS[c.entry[k].p].cat;
    const same = PRIMS.filter((p) => PR.PRIMS[p].cat === cat && p !== c.entry[k].p && !c.entry.some((e) => e.p === p) && available(p, ctx));
    const pool = same.length ? same : PRIMS.filter((p) => !c.entry.some((e) => e.p === p) && available(p, ctx));
    const p = L.pick(rnd, pool), def = PR.PRIMS[p];
    const e = { p, ...drawParams(rnd, def.params, (gg, o) => choose(`${p}.${gg.split('.').pop()}`, o), p) };
    if (!def.valid || def.valid(e, TF_H[c.tf])) c.entry[k] = e;
  } else if (op === 'exit' && c.kind === 'combo') { const x = choose('exit', EXITS); c.exit = { x, len: x === 'ma_cross' || x === 'ma_touch' ? choose('exit.len', MA_LEN) : 0 }; }
  else c = stepParam(rnd, g);
  norm(c);
  return validGenome(c) ? c : null;
}

/* crossover: the entry of one parent with the exits and filters of the other (same asset or same timeframe) */
function crossover(rnd, a, b) {
  const c = clone(a);
  c.risk = { ...b.risk };
  if (rnd() < 0.5) c.filters = { ...b.filters };
  if (a.kind === 'combo' && b.kind === 'combo' && rnd() < 0.5) {
    const pool = [...a.entry, ...b.entry.filter((e) => !a.entry.some((x) => x.p === e.p))];
    const n = Math.min(3, Math.max(1, Math.round((a.entry.length + b.entry.length) / 2)));
    c.entry = L.shuffle(rnd, pool.slice()).slice(0, n);
    c.exit = rnd() < 0.5 ? { ...a.exit } : { ...b.exit };
  }
  if (TF_H[c.tf] > 2) c.filters.session = 0;
  norm(c);
  return validGenome(c) ? c : null;
}

/* ablation: every child with one component removed (a condition, a filter, the take profit, the trail, the time exit) */
function ablations(g) {
  const out = [];
  if (g.after) { const c = clone(g); delete c.after; out.push({ part: 'after:' + g.after.event.p, g: norm(c) }); }
  if (g.kind === 'combo' && g.entry.length > 1) g.entry.forEach((e, k) => { const c = clone(g); c.entry.splice(k, 1); out.push({ part: 'cond:' + e.p, g: norm(c) }); });
  for (const k of Object.keys(g.filters)) if (g.filters[k]) { const c = clone(g); c.filters[k] = 0; out.push({ part: 'filter:' + k, g: norm(c) }); }
  for (const k of ['tp', 'tr', 'hold']) if (g.risk[k]) { const c = clone(g); c.risk[k] = 0; out.push({ part: 'risk:' + k, g: norm(c) }); }
  if (g.kind === 'combo' && g.exit.x !== 'none') { const c = clone(g); c.exit = { x: 'none', len: 0 }; out.push({ part: 'exit:' + g.exit.x, g: norm(c) }); }
  return out.filter((x) => validGenome(x.g));
}

/* neighbours: every numeric parameter one grid step down and up (the robustness check) */
function neighbors(g, max = 10) {
  const out = [];
  for (const [path, grid] of numericSlots(g)) {
    if (path[0] === 'risk') continue;
    const cur = getAt(g, path);
    const i = grid.findIndex((v) => Math.abs(v - cur) < 1e-9);
    for (const j of [i - 1, i + 1]) {
      if (i < 0 || j < 0 || j >= grid.length) continue;
      const c = clone(g); setAt(c, path, grid[j]);
      if (c.kind === 'rule') c.params = S.symmetric(c.rule, c.params);
      norm(c);
      if (validGenome(c)) out.push(c);
    }
  }
  // deterministic spread when there are many
  if (out.length <= max) return out;
  const k = out.length / max;
  return Array.from({ length: max }, (_, i) => out[Math.floor(i * k)]);
}

function describe(g) {
  const risk = `стоп ${g.risk.sl} ATR` + (g.risk.tp ? `, цель ${g.risk.tp}R` : '') + (g.risk.tr ? `, трейл ${g.risk.tr} ATR` : '') + (g.risk.hold ? `, не дольше ${g.risk.hold} свечей` : '');
  const f = C.label(g.filters);
  if (g.kind === 'rule') {
    const st = E.STRATEGIES.find((x) => x.id === g.rule);
    return `${st.name} ${Object.values(g.params).join('/')}` + (f ? ` + ${f}` : '') + `; ${risk}`;
  }
  const labels = g.entry.map(e => PR.PRIMS[e.p].label(e));
  const ent = isStructural(g) ? `(${labels.join(' ИЛИ ')})` + (g.regime ? ` И ${PR.PRIMS[g.regime.p].label(g.regime)}` : '') : labels.join(' И ');
  const ex = { none: '', flip: '; выход по обратному сигналу', ma_cross: `; выход при пересечении EMA ${g.exit.len}`,
    ma_touch: `; выход при возврате к EMA ${g.exit.len}`, cond_off: '; выход, когда первое условие пропало' }[g.exit.x];
  const timing = g.after ? `после события «${PR.PRIMS[g.after.event.p].label(g.after.event)}» в предыдущие ${g.after.bars} свечи, ` : '';
  return `Вход: ${timing}${ent}` + (f ? ` + ${f}` : '') + ex + `; ${risk}`;
}

const tradable = (g) => g.kind === 'rule' && !C.needsBot(g.filters);

module.exports = { TFS, TF_H, RULES, PRIMS, RISK, FILTERS, EXITS, KINDS, random, randomStructural, isStructural, entryShape, norm, key, family, genes, compile, settings, mutate, crossover,
  ablations, neighbors, describe, validGenome, supported, available, uniform, tradable, clone };

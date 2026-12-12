/* Monthly rolling walk-forward for fixed Bybit perpetual strategy families.
 * Both the live review and the historical replay use the same split and gates. */
'use strict';
const fs = require('node:fs');
const E = require('./engine.js');
const S = require('./screen.js');
const L = require('./auto/lib.js');
const Portfolio = require('./portfolio_audit.js');

const {DAY} = L;
const WARM = 500;
const CONFIRM_MONTHS = 3;
const WARM_GAP = 7 * DAY;
const ALPHA = 0.05 / (12 * 5);
const MONTHS = [6, 12, 24];

function shiftMonth(t, n) {
  const d = new Date(t);
  return Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + n, 1);
}

function lower(t, x) {
  let lo = 0, hi = t.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (t[mid] < x) lo = mid + 1; else hi = mid;
  }
  return lo;
}

function key(recipe) {
  return L.canon(recipe.params);
}

function alphaP(r, label) {
  if (r.length < 60 || L.mean(r) <= 0) return 1;
  return Math.max(...[7, 14].map(block => {
    const random = L.mulberry32(L.seedOf(label, block));
    const reps = 5999, n = r.length, observed = L.mean(r);
    // Resample overlapping circular blocks from the centered paired daily differences.
    const sums = [0];
    for (let i = 0; i < n + block; i++) sums.push(sums[i] + r[i % n] - observed);
    let extreme = 0;
    for (let i = 0; i < reps; i++) {
      let draw = 0;
      for (let j = 0; j < n; j += block) {
        const start = Math.floor(random() * n);
        draw += sums[start + Math.min(block, n - j)] - sums[start];
      }
      if (draw / n >= observed) extreme++;
    }
    return (extreme + 1) / (reps + 1);
  }));
}

function dailyLiquidity(d) {
  const totals = new Map();
  for (let i = 0; i < d.t.length; i++) {
    const day = Math.floor(d.t[i] / DAY);
    const previous = totals.get(day);
    totals.set(day, {turn: (previous?.turn || 0) + d.c[i] * d.v[i], close: d.c[i]});
  }
  const cache = new Map();
  return {
    hourTurnover: () => null,  // The current Demo's equal-margin sizing has no turnover cap.
    day(t) {
      const end = Math.floor(t / DAY) - 1;
      if (cache.has(end)) return cache.get(end);
      const turn = [], ret = [];
      for (let day = end - 29; day <= end; day++) {
        const a = totals.get(day - 1), b = totals.get(day);
        if (a && b) {
          turn.push(b.turn);
          ret.push(Math.log(b.close / a.close));
        }
      }
      const summary = {turn: L.mean(turn), vol: L.sd(ret)};
      cache.set(end, summary);
      return summary;
    },
  };
}

function makeReplay(root, market, costs) {
  const d = market.candles[root.timeframe], mins = E.intervalMinutes(String(
    root.timeframe.endsWith('h') ? 60 * parseInt(root.timeframe, 10) : parseInt(root.timeframe, 10)));
  const step = mins * 60_000;
  const strat = E.getBuiltin(root.strategy);
  if (!d?.t?.length || !strat) throw Error(root.pair + ': no exact replay adapter or candles');
  const fund = E.prepare(d, market.funding.t, market.funding.r, String(mins)).fundBar;
  const gaps = d.t.flatMap((t, i) => i && t - d.t[i - 1] !== step ? [t] : []);
  const signals = new Map();
  function forRecipe(recipe) {
    const k = key(recipe);
    if (!signals.has(k)) {
      const p = E.paramsWithDefaults(strat, S.symmetric(root.strategy, {...recipe.params}));
      if (strat.valid && !strat.valid(p)) throw Error('invalid recipe ' + k);
      const sig = E.normalizeSignals(strat.signals(d, p, E.ta), d.t.length);
      signals.set(k, {longEntry: sig.longEntry, shortEntry: sig.shortEntry,
        longExit: sig.longExit, shortExit: sig.shortExit});
    }
    return signals.get(k);
  }
  function replay(recipe, begin, end, {stress = 1, leverage = 1, changes = [], path = false, maintenance = 100 * market.maintenance} = {}) {
    const from = lower(d.t, begin), to = lower(d.t, end) - 1;
    if (from < WARM || to <= from || d.t[from] !== begin || d.t[to] + step !== end ||
        gaps.some(t => t > d.t[from - WARM] && t <= end) ||
        !fund || market.funding.t[0] > begin || end - market.funding.t.at(-1) > 8.02 * L.HOUR ||
        (market.funding.gaps || []).some(t => t > begin && t <= end)) return null;
    const base = forRecipe(recipe);
    let signalsAt;
    if (changes.length) {
      const indices = changes.map(x => lower(d.t, x.at));
      const versions = changes.map(x => forRecipe(x.recipe));
      // Until the position closes, the engine evaluates its entry version's exits.
      const byBar = new Uint16Array(to + 2);
      for (let i = 0; i < indices.length; i++) byBar.fill(i + 1, indices[i]);
      signalsAt = i => byBar[i] ? versions[byBar[i] - 1] : base;
    }
    const settings = {...S.settings(root.exits, d), leverage, funding: true, liquidation: true,
      maxBars: root.exits.hold ?? 500, timeExitAtOpen: !!root.exits.hold_at_open,
      direction: root.sides?.length === 1 ? root.sides[0] : 'both',
      // Taker charged at both ends and 5 bp or the calibrated fill haircut per side.
      takerFee: 100 * costs.fee * stress, makerFee: 100 * costs.fee * stress, tpMaker: false,
      slippage: 100 * costs.slip * stress, mmr: maintenance,
      qtyStep: market.qty_step, minQty: market.min_qty};
    if (path) Object.assign(settings, {capital: 1e9, sizing: 'fixed', sizeValue: 1e5});
    const bt = E.backtest(d, base, settings, {from, to, fundBar: fund, equity: true, markEnd: !path, slippageOnTakeProfit: true, signalsAt});
    if (path) {
      const trades = bt.trades.map(t => ({et: t.et, xt: t.reason === 'end' ? end : t.xt, ei: t.ei, xi: t.xi,
        dir: t.dir, ep: t.ep, xp: t.xp, r: t.pnl / t.notional, liq: t.reason === 'liq', sd: t.sd}));
      const close = new Map();
      for (let i = from; i <= to; i++) close.set(Math.floor(d.t[i] / DAY), d.c[i]);
      return {pair: root.pair, data: {d}, close, tf: step, mmr: maintenance, market: dailyLiquidity(d),
        tiers: market.tiers, from: begin, to: end - 1, by: {[leverage]: {base: trades}}};
    }
    const m = E.computeMetrics(bt, d, settings, String(mins));
    const daily = L.dailyReturns(bt.eq, d.t, from);
    daily.r[0] = (1 + daily.r[0]) * bt.eq[0] / settings.capital - 1;
    return {n: m.trades, pf: m.grossLoss > 0 ? m.pf : null, net: m.netPct, dd: m.maxDD,
      rate: m.tradesPerMonth, liq: m.liq, best: m.best, worst: m.worst, fees: m.fees,
      funding: m.funding, daily};
  }
  const possibleStart = Math.max(d.t[WARM] || Infinity, gaps.at(-1) ? gaps.at(-1) + WARM * step : 0,
    market.funding.t[0] || Infinity, (market.funding.gaps || []).at(-1) || 0);
  function signalAt(recipe, begin) {
    const k = lower(d.t, begin), flags = forRecipe(recipe);
    return Object.fromEntries(Object.keys(flags).map(name => [name, Array.from(flags[name].slice(k), v => +v)]));
  }
  return {replay, signalAt, start: Math.ceil(possibleStart / DAY) * DAY, first: d.t[0]};
}

const metrics = x => x && Object.fromEntries(Object.entries(x).filter(([k]) => k !== 'daily'));
const clean = (x, n, pf) => x && x.n >= n && (x.pf ?? 0) >= pf && x.net > 0 && !x.liq;
const dailySharpe = x => L.sd(x.daily.r) > 0 ? Math.sqrt(365) * L.mean(x.daily.r) / L.sd(x.daily.r) : 0;

function select(replay, root, current, variants, freezeAt, window) {
  const start = shiftMonth(freezeAt, CONFIRM_MONTHS - window);
  const end = freezeAt - WARM_GAP;
  const split = start + Math.floor((end - start) / DAY * 2 / 3) * DAY;
  const results = new Map();
  for (const recipe of [current, ...variants]) {
    const k = key(recipe);
    if (results.has(k)) continue;
    const a = replay(recipe, start, split - WARM_GAP);
    const b = replay(recipe, split, end);
    if (!a || !b) continue;
    const eligible = clean(a, 12, 1.2) && clean(b, 6, 1.2);
    const rank = Math.min(dailySharpe(a), dailySharpe(b)) + 0.15 * Math.log1p(Math.min(a.rate, b.rate))
      - 0.02 * Math.max(a.dd, b.dd);
    results.set(k, {recipe, a, b, rank, eligible});
  }
  const baseline = results.get(key(current));
  const fields = Object.keys(root.params).filter(k => !['upper', 'exitS', 'hi'].includes(k));
  function robust(x) {
    const near = [...results.values()].filter(y => fields.filter(k => x.recipe.params[k] !== y.recipe.params[k]).length === 1);
    return near.length >= 4 && near.filter(y => y.eligible).length >= Math.ceil(near.length / 2);
  }
  const best = [...results.values()].filter(x => x.eligible && key(x.recipe) !== key(current) &&
    baseline && x.rank > baseline.rank && robust(x))
    .sort((a, b) => b.rank - a.rank || key(a.recipe).localeCompare(key(b.recipe)))[0];
  return {tested: results.size, fit: [start, split - WARM_GAP], selection: [split, end],
    candidate: best ? best.recipe : null, candidateFit: best && [metrics(best.a), metrics(best.b)],
    baselineFit: baseline && [metrics(baseline.a), metrics(baseline.b)]};
}

function confirm(replay, current, candidate, begin, end, leverage, label) {
  const baseline = replay(current, begin, end);
  const challenger = replay(candidate, begin, end);
  const report = {begin, end, baseline: metrics(baseline), challenger: metrics(challenger)};
  if (!baseline || !challenger) return {...report, pass: false, reason: 'coverage'};
  if (baseline.n < 20 || !clean(challenger, 20, 1.2) || challenger.net <= baseline.net ||
      (challenger.pf ?? 0) < (baseline.pf ?? 0) || challenger.dd > baseline.dd)
    return {...report, pass: false, reason: 'sample_or_net_risk'};
  const b2 = replay(current, begin, end, {stress: 2});
  const c2 = replay(candidate, begin, end, {stress: 2});
  const bl = replay(current, begin, end, {leverage, stress: 2});
  const cl = replay(candidate, begin, end, {leverage, stress: 2});
  Object.assign(report, {stressBaseline: metrics(b2), stressChallenger: metrics(c2),
    leveredBaseline: metrics(bl), leveredChallenger: metrics(cl)});
  if (!b2 || !c2 || !bl || !cl || !clean(c2, 20, 1.1) || c2.net <= b2.net ||
      c2.dd > b2.dd || cl.dd > bl.dd || cl.liq || cl.net <= bl.net)
    return {...report, pass: false, reason: 'cost_or_liquidation_stress'};
  const p = alphaP(c2.daily.r.map((r, i) => r - b2.daily.r[i]), label);
  return {...report, p, alpha: ALPHA, pass: p <= ALPHA, reason: p <= ALPHA ? 'confirmed' : 'statistical'};
}

function recentMetrics(replay, root, start, cutoff) {
  return [0, 12, 3].map(n => {
    const a = n ? (() => {
      const t = new Date(cutoff);
      return Date.UTC(t.getUTCFullYear(), t.getUTCMonth() - n, t.getUTCDate());
    })() : start;
    const m = a < start ? null : replay(root, a, cutoff);
    const stress = m ? replay(root, a, cutoff, {stress: 2}) : null;
    return {months: n, begin: a, base: metrics(m), stress: metrics(stress)};
  });
}

function retrospective(row, market, costs, cutoff, leverage, begin, evaluationMonths) {
  const {root, variants} = row;
  const {replay, first, start} = makeReplay(root, market, costs);
  const recent = recentMetrics(replay, root, start, cutoff);
  const common = Math.max(begin || 0, shiftMonth(start, 25));
  const policies = {};
  if (common >= cutoff) return {root, first, start, recent, policies};
  for (const window of [0, ...MONTHS]) {
    let current = root;
    const proposals = new Map(), changes = [], decisions = [];
    if (window) for (let m = shiftMonth(common, -CONFIRM_MONTHS); m < cutoff; m = shiftMonth(m, 1)) {
      const earlier = proposals.get(m);
      if (m >= common && earlier?.candidate && key(current) === earlier.incumbent) {
        const checked = confirm(replay, current, earlier.candidate,
          shiftMonth(m, -CONFIRM_MONTHS) + DAY, m, leverage, root.id + m);
        decisions.push({m, ...checked});
        if (checked.pass) {
          current = earlier.candidate;
          changes.push({at: m, recipe: current});
        }
      }
      proposals.set(shiftMonth(m, CONFIRM_MONTHS), {
        ...select(replay, root, current, variants, m, window), incumbent: key(current)});
    }
    const evaluate = (a, b, opts) => {
      const base = [...changes].reverse().find(x => x.at < a)?.recipe || root;
      return replay(base, a, b, {...opts, changes: changes.filter(x => x.at >= a && x.at < b)});
    };
    const whole = replay(root, common, cutoff, {changes, leverage});
    const holdout = shiftMonth(cutoff, -evaluationMonths);
    const train = holdout > common ? evaluate(common, holdout, {leverage, stress: 2}) : null;
    const independent = holdout >= common ? evaluate(holdout, cutoff, {leverage, stress: 2}) : null;
    policies[window] = {reviews: [...proposals.values()].filter(p => p.tested).length,
      proposals: [...proposals.values()].filter(p => p.candidate).length, decisions, changes,
      metric: metrics(whole), selection: train, evaluation: independent};
  }
  return {root, first, start, recent, common, policies};
}

function sharedWallet(items, begin, end, leverage, capital, stress, tierAware = false, capitalSlots) {
  const paths = items.map(({row, market, costs}) => {
    const {replay} = makeReplay(row.root, market, costs);
    const settings = {leverage, stress, path: true, changes: row.changes || []};
    const recipe = row.current || row.root;
    if (!tierAware || !market.tiers?.length) return replay(recipe, begin, end, settings);
    const base = replay(recipe, begin, end, {...settings, maintenance: market.tiers[0][1]});
    if (base) {
      const reruns = new Map();
      base.by[leverage].at = maintenance => {
        if (!reruns.has(maintenance)) {
          const alternative = replay(recipe, begin, end, {...settings, maintenance});
          reruns.set(maintenance, new Map(alternative.by[leverage].base.map(t => [t.et, t])));
        }
        return reruns.get(maintenance);
      };
    }
    return base;
  });
  if (paths.some(x => !x)) return null;
  const sim = Portfolio.simulate(paths, leverage, {fromMs: begin, toMs: end, capital, cm: stress, capitalSlots});
  if (!sim.series.length) return null;
  const adverse = Portfolio.intraday(paths, sim, capital);
  const daily = [];
  let prev = capital;
  for (const v of sim.series) {
    daily.push(prev > 0 ? v.v / prev - 1 : 0);
    prev = v.v;
  }
  const closed = sim.done.filter(d => d.pnl !== null);
  const pf = closed.filter(t => t.pnl < 0).reduce((sum, x) => sum - x.pnl, 0);
  return {...Portfolio.ddOf([{day: Math.floor(begin / DAY), v: capital}, ...sim.series], adverse.worst),
    final: sim.series.at(-1).v / capital,
    pf: pf ? closed.filter(t => t.pnl > 0).reduce((sum, x) => sum + x.pnl, 0) / pf : null,
    n: closed.length, entries: sim.st.entries, liq: sim.st.liquidations, stopBeyondLiq: sim.st.stop_beyond_liq,
    mismatchedTiers: sim.st.unmatched, daily};
}

function run(input) {
  const {mode, row, market, costs, leverage, cutoff} = input;
  if (mode === 'wallet') return sharedWallet(input.items, input.begin, cutoff, leverage, input.capital,
    input.stress, input.tierAware, input.capitalSlots);
  if (mode === 'screen') return input.rows.map(root => {
    try {
      const {replay, first, start} = makeReplay(root, market, costs);
      return {id: root.id, pair: root.pair, first, start, recent: recentMetrics(replay, root, start, cutoff)};
    } catch (err) { return {id: root.id, pair: root.pair, error: err.message}; }
  });
  if (mode === 'report')
    return retrospective(row, market, costs, cutoff, leverage, input.begin, input.evaluationMonths || 12);
  const {replay} = makeReplay(row.root, market, costs);
  if (mode === 'select') return select(replay, row.root, row.current, row.variants, cutoff, input.window);
  if (mode === 'confirm') return confirm(replay, row.current, row.candidate, input.begin, cutoff, leverage,
    row.root.id + cutoff);
  if (mode === 'signal') {
    const r = makeReplay(row.root, market, costs);
    return r.signalAt(row.current, input.begin);
  }
  throw Error('unsupported mode');
}

if (require.main === module) process.stdout.write(JSON.stringify(run(JSON.parse(fs.readFileSync(0, 'utf8')))));
module.exports = {shiftMonth, makeReplay, select, confirm, retrospective, alphaP, sharedWallet, run};

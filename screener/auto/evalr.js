/* Autolab – evaluation of one genome: the rungs of successive halving, the error analysis, the holdout exam and the
 * forward record (docs/AUTOLAB.md §Ступени).
 *
 * Signals are computed once per genome and series; every window (T3, T, V, the stress run) is a backtest of the same
 * signals, so a rung costs only its backtest.
 */
'use strict';
const E = require('../engine.js');
const R = require('../recheck.js');
const D = require('./data.js');
const G = require('./genome.js');
const PR = require('./prims.js');
const ST = require('./stats.js');
const L = require('./lib.js');

const STRESS = { fee: 2, slip: 3 };

function signalsOf(d, g) {
  const c = G.compile(g);
  return E.normalizeSignals(c.strat.signals(d, E.paramsWithDefaults(c.strat, c.params), E.ta), d.c.length);
}

function bt(d, sg, g, w, opt = {}) {
  const st = G.settings(g, d, opt.stress);
  const b = E.backtest(d, sg, st, { from: w[0], to: w[1], fundBar: d._fund, equity: !!opt.equity });
  const m = E.computeMetrics(b, d, st, String(D.TF_MIN[g.tf]));
  return { m, trades: b.trades, eq: opt.equity ? b.eq : null, from: w[0] };
}

const brief = (m) => ({ trades: m.trades, net: L.r2(m.netPct), pf: L.r3(Math.min(m.pf, 99)), dd: L.r2(m.maxDD), sharpe: L.r3(m.sharpe),
  tpm: L.r2(m.tradesPerMonth), win: L.r2(m.winRate), cagr: L.r2(m.cagr) });

function sumIn(trades, d, w) { let s = 0; for (const t of trades) if (t.ei >= w[0] && t.ei <= w[1]) s += t.pct; return s; }

/* daily returns of a backtest with equity */
function daily(d, r) { return L.dailyReturns(r.eq, d.t, r.from); }

/* ------------------------------------------------------------------ discovery rungs (R0 → R1 → R2) */
/* ctx: { d (discovery series of g.tf), w (windows), proto, pbo? } – returns the record that goes to memory */
function discover(g, ctx, opt = {}) {
  const P = ctx.proto.rungs, d = ctx.d, w = ctx.w;
  const rec = { k: G.key(g), stage: 0, why: '' };
  let sg;
  try { sg = signalsOf(d, g); } catch (e) { rec.why = 'error:' + String(e.message || e).slice(0, 80); return rec; }
  // R0: the last third of T
  if (opt.passedR0) rec.r0 = opt.passedR0;
  else {
    const { m } = bt(d, sg, g, w.T3);
    rec.r0 = brief(m);
    if (m.trades < P.R0.trades) { rec.why = 'R0 trades'; return rec; }
    if (!(m.netPct > P.R0.net_gt) || m.pf < P.R0.pf) { rec.why = 'R0 profit'; return rec; }
  }
  rec.stage = 1;
  if (opt.r0Only) return rec;
  // R1: all of T, each block positive
  const r1 = bt(d, sg, g, w.T);
  rec.r1 = brief(r1.m);
  rec.r1.blocks = [w.T1, w.T2, w.T3].map((b) => L.r2(sumIn(r1.trades, d, b)));
  rec.diag = diagnose(d, g, r1.trades);
  if (r1.m.trades < P.R1.trades) { rec.why = 'R1 trades'; return rec; }
  if (!(r1.m.netPct > P.R1.net_gt) || r1.m.pf < P.R1.pf) { rec.why = 'R1 profit'; return rec; }
  if (r1.m.maxDD > P.R1.dd) { rec.why = 'R1 drawdown'; return rec; }
  if (rec.r1.blocks.filter((x) => x > 0).length < P.R1.blocks_positive) { rec.why = 'R1 unstable'; return rec; }
  rec.stage = 2;
  // V (validation) and the TV curve for DSR / PBO
  const v = bt(d, sg, g, w.V, { equity: true });
  rec._validationDaily = calendar(d, v);
  rec.v = brief(v.m);
  const tv = bt(d, sg, g, w.TV, { equity: true });
  const dr = daily(d, tv);
  rec._tv = Float32Array.from(dr.r);
  rec._tvDays = dr.days;
  rec.tv = brief(tv.m);
  return rec;
}

/* R2 for a genome that passed R1: validation, cost stress, neighbours, deflated Sharpe on T+V */
function confirm(g, rec, ctx, trials) {
  const P = ctx.proto.rungs.R2, d = ctx.d, w = ctx.w;
  const fails = [];
  if (rec.v.trades < P.trades) fails.push('V trades');
  if (!(rec.v.net > P.net_gt) || rec.v.pf < P.pf) fails.push('V profit');
  const sg = signalsOf(d, g);
  const s = bt(d, sg, g, w.TV, { stress: STRESS });
  rec.stress = brief(s.m);
  if (!(s.m.netPct > P.stress_net_gt)) fails.push('cost stress');
  const nb = G.neighbors(g, 8);
  let pos = 0;
  for (const c of nb) { const m = bt(d, signalsOf(d, c), c, w.T).m; if (m.netPct > 0) pos++; }
  rec.neighbors = { n: nb.length, positive: pos };
  if (nb.length && pos / nb.length < P.neighbors_positive_share) fails.push('neighbours');
  const ds = ST.dsr(Array.from(rec._tv), Math.max(1, trials.n), trials.srVar);
  rec.dsr = { p: L.r4(ds.dsr), sr: L.r4(ds.sr), sr0: L.r4(ds.sr0), trials: trials.n };
  if (ds.dsr < P.dsr_tv) fails.push('deflated Sharpe');
  if (ctx.pbo != null && ctx.pbo > P.pbo_max) fails.push('PBO of this asset\'s selection');
  if (P.null_tv && !ctx.nullsTV) fails.push('missing null histories on T+V');
  if (P.null_tv && ctx.nullsTV && !fails.length) {   // only for those that passed everything else (it is the costly check)
    const real = bt(d, sg, g, w.TV).m.sharpe, ns = ctx.nullsTV(g.tf);
    let better = 0;
    for (const nd of ns) if (bt(nd, signalsOf(nd, g), g, w.TV).m.sharpe >= real) better++;
    rec.null_tv = { nulls: ns.length, p: +((1 + better) / (1 + ns.length)).toFixed(4) };
    if (ns.length < P.null_tv.nulls || rec.null_tv.p > P.null_tv.p_max) fails.push('null histories on T+V');
  }
  rec.r2fails = fails;
  if (!fails.length) rec.stage = 3;
  else rec.why = 'R2 ' + fails[0];
  return rec;
}

/* ------------------------------------------------------------------ error analysis → corrective hypotheses */
function welch(a, b) {
  if (a.length < 10 || b.length < 10) return 0;
  const se = Math.sqrt(L.sd(a) ** 2 / a.length + L.sd(b) ** 2 / b.length);
  return se > 0 ? (L.mean(a) - L.mean(b)) / se : 0;
}

/* what separates the losing trades from the winning ones on T; each finding is a hypothesis, never a conclusion:
   it becomes a child genome that must prove itself on V (the A/B the learner keeps score of) */
function diagnose(d, g, trades) {
  if (trades.length < 40) return null;
  const out = [];
  const atr = PR.cache(d, 'atr14', () => E.ta.atr(d.h, d.l, d.c, 14));
  const ema200 = PR.cache(d, 'ema200', () => E.ta.ema(d.c, 200));
  const volPct = (i) => atr[i] / d.c[i];
  const vols = trades.map((t) => volPct(t.ei - 1)).filter(Number.isFinite).sort((a, b) => a - b);
  const vmed = vols[Math.floor(vols.length / 2)];
  const grp = (f) => { const a = [], b = []; for (const t of trades) { const v = f(t); if (v === 1) a.push(t.pct); else if (v === 0) b.push(t.pct); } return [a, b]; };
  const add = (type, t, fix, note) => { if (Math.abs(t) >= 2) out.push({ type, t: L.r2(t), fix, note }); };
  { const [a, b] = grp((t) => t.dir > 0 ? 1 : 0); const t = welch(a, b); if (!g.filters.side) add('side', t, { 'filters.side': t > 0 ? 1 : 2 }, t > 0 ? 'шорты хуже лонгов' : 'лонги хуже шортов'); }
  { const [a, b] = grp((t) => { const v = volPct(t.ei - 1); return Number.isFinite(v) ? (v > vmed ? 1 : 0) : -1; }); const t = welch(a, b);
    if (!g.filters.vol) add('vol', t, { 'filters.vol': t > 0 ? 1 : 2 }, t > 0 ? 'в спокойном рынке убытки' : 'в бурном рынке убытки'); }
  { const [a, b] = grp((t) => { const e = ema200[t.ei - 1]; if (!Number.isFinite(e)) return -1; return (d.c[t.ei - 1] > e) === (t.dir > 0) ? 1 : 0; }); const t = welch(a, b);
    if (!g.filters.htf && t > 0) add('trend', t, { 'filters.htf': 200 }, 'сделки против тренда убыточнее'); }
  if (D.TF_MIN[g.tf] <= 120 && !g.filters.session) {
    const sess = (t) => { const h = new Date(d.t[t.ei]).getUTCHours(); return h < 7 ? 1 : h < 13 ? 2 : h < 21 ? 3 : 0; };
    let best = null;
    for (const s of [1, 2, 3]) { const [a, b] = grp((t) => sess(t) === s ? 1 : 0); const t = welch(a, b); if (t >= 2 && (!best || t > best.t)) best = { s, t }; }
    if (best) add('session', best.t, { 'filters.session': best.s }, 'сделки другой торговой сессии убыточнее');
  }
  if (!g.filters.weekend) { const [a, b] = grp((t) => { const wd = new Date(d.t[t.ei]).getUTCDay(); return wd === 0 || wd === 6 ? 1 : 0; }); const t = welch(b, a);
    if (t > 0) add('weekend', t, { 'filters.weekend': 1 }, 'сделки выходных убыточнее'); }
  const losers = trades.filter((t) => t.pct <= 0 && t.sd > 0);
  if (losers.length >= 15 && !g.risk.tr) {
    const gave = losers.filter((t) => t.mfe >= t.sd).length / losers.length;
    if (gave >= 0.35) out.push({ type: 'giveback', t: L.r2(gave * 10), fix: { 'risk.tr': 2 }, note: `${Math.round(gave * 100)} % убыточных сделок были в плюсе на размер стопа` });
  }
  const timed = trades.filter((t) => t.reason === 'time');
  if (timed.length >= trades.length * 0.4 && g.risk.hold) {
    const m = L.mean(timed.map((t) => t.pct));
    if (Math.abs(m) < 0.3) out.push({ type: 'hold', t: 2, fix: { 'risk.hold': Math.min(168, g.risk.hold * 2) }, note: 'выход по времени без результата' });
  }
  return out.length ? out : null;
}

function applyFix(g, fix) {
  const c = G.clone(g);
  for (const [p, v] of Object.entries(fix)) { const [a, b] = p.split('.'); c[a][b] = v; }
  G.norm(c);
  return G.validGenome(c) ? c : null;
}

/* ------------------------------------------------------------------ holdout exam (sealed window) */
/* All genomes of one asset at once: each null history is built once and every genome runs on it.
   Nulls: recheck.js nullHistory of the 1h candles (each candle's move mirrored around the average move with a random
   sign) – volatility, tails, drift and costs stay, any predictability goes. */
function holdoutMany(asset, gs, proto, opt = {}) {
  const H = proto.holdout;
  asset = { ...asset, d: D.cut(asset.d, Date.parse(proto.epochs.h_end + 'T00:00:00Z')) };
  const byTf = {};
  const recs = gs.map((g) => {
    if (!byTf[g.tf]) { const d = D.series(asset, g.tf); byTf[g.tf] = { d, w: D.windows(d, proto.epochs) }; }
    const { d, w } = byTf[g.tf];
    if (!w.H) return { status: 'short' };
    const sg = signalsOf(d, g);
    const r = bt(d, sg, g, w.H, { equity: true });
    const dr = daily(d, r);
    const rec = { status: 'ok', window: [L.iso(d.t[w.H[0]]), L.iso(d.t[w.H[1]])], h: brief(r.m), _sharpe: r.m.sharpe, _nulls: 0, _better: 0, _ser: [] };
    const pcts = r.trades.map((t) => t.pct);
    rec.p_trades = L.r4(L.pMeanPositive(pcts));
    rec.stress = brief(bt(d, sg, g, w.H, { stress: STRESS }).m);
    const bc = ST.bootCI(dr.r, { seed: L.seedOf(G.key(g), 'boot') });
    rec.boot = { lo: L.r4(bc.lo * 365 * 100), hi: L.r4(bc.hi * 365 * 100), mean: L.r4(bc.mean * 365 * 100), unit: '% a year (mean daily × 365)' };
    const perYear = r.m.days > 0 ? r.trades.length / r.m.days * 365 : r.trades.length;
    rec.ruin = {};
    for (const lev of [1, 3, 7]) { const x = ST.ruin(pcts, { perYear, lev, seed: L.seedOf(G.key(g), 'ruin' + lev) }); rec.ruin['x' + lev] = { p: x.p, dd_median: L.r3(x.dd_median), dd_p95: L.r3(x.dd_p95) }; }
    const months = {}, years = {};
    for (const t of r.trades) { const dt = new Date(t.xt), ym = dt.toISOString().slice(0, 7), y = dt.getUTCFullYear(); months[ym] = (months[ym] || 0) + t.pct; years[y] = (years[y] || 0) + t.pct; }
    rec.months = Object.fromEntries(Object.entries(months).map(([k, v]) => [k, L.r2(v)]));
    rec.years = Object.fromEntries(Object.entries(years).map(([k, v]) => [k, L.r2(v)]));
    rec.curve = equityDaily(d, r);
    rec.trades = r.trades.map((t) => ({ d: t.dir, et: t.et, xt: t.xt, ep: +t.ep.toPrecision(6), xp: +t.xp.toPrecision(6), pct: L.r2(t.pct), why: t.reason }));
    rec._daily = calendar(d, r);
    rec._eligible = r.m.trades >= H.candidate.trades && r.m.netPct > 0;
    return rec;
  });
  const live = () => recs.map((r, i) => i).filter((i) => recs[i]._eligible && (recs[i]._phase || 0) < 2);
  const runNulls = (from, to, idx) => {
    for (let s2 = from; s2 <= to && idx.length; s2++) {
      const raw = R.nullHistory(asset.d, 7001 + s2);
      const nulls = {};
      for (const i of idx) {
        const g = gs[i];
        if (!nulls[g.tf]) nulls[g.tf] = D.series({ ...asset, d: raw }, g.tf);
        const nd = nulls[g.tf], w = byTf[g.tf].w;
        const m = bt(nd, signalsOf(nd, g), g, w.H).m;
        const rec = recs[i];
        rec._nulls++; rec._ser.push(m.sharpe);
        if (m.sharpe >= rec._sharpe) rec._better++;
      }
    }
  };
  const first = opt.nullsFirst || H.nulls_first, more = opt.nullsMore || H.nulls_more;
  runNulls(1, first, live());
  const ext = live().filter((i) => (1 + recs[i]._better) / (1 + recs[i]._nulls) <= H.extend_if_p_below);
  runNulls(first + 1, more, ext);
  for (const rec of recs) {
    if (rec.status !== 'ok') continue;
    rec.nulls = rec._nulls;
    rec.p_null = rec._nulls ? +((1 + rec._better) / (1 + rec._nulls)).toFixed(6) : null;
    const ser = rec._ser.sort((a, b) => a - b);
    rec.null_median_sharpe = ser.length ? L.r3(ser[Math.floor(ser.length / 2)]) : null;
    for (const k of ['_sharpe', '_nulls', '_better', '_ser', '_eligible', '_phase']) delete rec[k];
  }
  return recs;
}

function equityDaily(d, r) {
  const out = [], day = (t) => Math.floor(t / L.DAY);
  let last = -1;
  for (let i = 0; i < r.eq.length; i++) { const k = day(d.t[r.from + i]); if (k !== last) { out.push([k, +(r.eq[i] / 10000).toFixed(4)]); last = k; } else out[out.length - 1][1] = +(r.eq[i] / 10000).toFixed(4); }
  return out;
}

/* verdict of a holdout exam: thresholds from the protocol, `looks` = every holdout look ever made (Bonferroni) */
function verdict(rec, disc, proto, looks) {
  const H = proto.holdout, s = H.strong, c = H.candidate, h = rec.h || {};
  const why = [];
  const strong = h.trades >= s.trades && h.net > s.net_gt && h.pf >= s.pf && h.dd <= s.dd && rec.p_null != null && rec.p_null <= s.p_null &&
    disc.dsr && disc.dsr.p >= s.dsr_tv && rec.boot.lo > s.boot_lo_gt && rec.stress.net > s.stress_net_gt && rec.ruin.x1.p != null && rec.ruin.x1.p <= s.ruin_1x;
  if (!(h.trades >= s.trades)) why.push(`сделок ${h.trades} < ${s.trades}`);
  if (!(h.net > 0)) why.push('в минусе');
  if (!(h.pf >= s.pf)) why.push(`PF ${h.pf} < ${s.pf}`);
  if (!(h.dd <= s.dd)) why.push(`просадка ${h.dd} %`);
  if (!(rec.p_null != null && rec.p_null <= s.p_null)) why.push(`шанс везения ${rec.p_null}`);
  if (!(disc.dsr && disc.dsr.p >= s.dsr_tv)) why.push('поправка на число попыток (DSR)');
  if (!(rec.boot.lo > 0)) why.push('нижняя граница доходности ≤ 0');
  if (!(rec.stress.net > 0)) why.push('не выдерживает издержки ×2');
  if (!(rec.ruin.x1.p != null && rec.ruin.x1.p <= s.ruin_1x)) why.push('риск разорения');
  const bonf = 0.05 / Math.max(1, looks);
  if (strong && rec.p_null <= bonf) return { level: 'very_strong', label: '✓✓ очень сильная', why: [], bonferroni: bonf };
  if (strong) return { level: 'strong', label: '✓ сильная', why: [`не проходит поправку на все ${looks} проверок хвоста (нужно ≤ ${bonf.toExponential(1)})`], bonferroni: bonf };
  if (h.trades >= c.trades && h.net > c.net_gt && h.pf >= c.pf && rec.p_null != null && rec.p_null <= c.p_null) return { level: 'candidate', label: 'кандидат', why, bonferroni: bonf };
  return { level: 'fail', label: 'не прошла', why, bonferroni: bonf };
}

/* forward record of a frozen genome (candles after its freeze) */
function forward(asset, g, proto, freeze) {
  const d = D.series(asset, g.tf), w = D.windows(d, proto.epochs, freeze);
  if (!w.F) return { status: 'no data yet', bars: 0 };
  const r = bt(d, signalsOf(d, g), g, w.F);
  const gate = proto.forward.validated;
  const closed = r.trades.filter(t => t.reason !== 'end');
  const gain = closed.reduce((sum, t) => sum + Math.max(0, t.pnl), 0);
  const loss = closed.reduce((sum, t) => sum + Math.max(0, -t.pnl), 0);
  const realized = { trades: closed.length, net: 100 * (gain - loss) / G.settings(g, d).capital, pf: loss ? gain / loss : gain > 0 ? 99 : 0 };
  const pMean = L.pMeanPositive(closed.map(t => t.pct)), allP = L.pMeanPositive(r.trades.map(t => t.pct));
  const validated = r.m.trades >= gate.trades && r.m.netPct > gate.net_gt && r.m.pf >= gate.pf && allP <= gate.p_mean &&
    realized.trades >= gate.trades && realized.net > gate.net_gt && realized.pf >= gate.pf && pMean <= gate.p_mean;
  return { status: 'ok', validated, from: L.iso(d.t[w.F[0]]), to: L.iso(d.t[w.F[1]]), f: brief(r.m),
    closed: { trades: realized.trades, net: L.r2(realized.net), pf: L.r3(Math.min(realized.pf, 99)) }, p_mean: L.r4(pMean) };
}

// A daily return spanning a data gap cannot be paired with a one-day return on another asset.
function calendar(d, run) {
  const { r, days } = daily(d, run);
  const ends = new Set();
  for (let i = 0; i < run.eq.length; i++) {
    const t = d.t[run.from + i];
    if ((t + d._step) % L.DAY === 0) ends.add(Math.floor(t / L.DAY));
  }
  const keep = days.map((day, i) => i > 0 && day === days[i - 1] + 1 &&
    ends.has(day - 1) && ends.has(day) && Number.isFinite(r[i]));
  return { days: days.filter((_, i) => keep[i]), r: r.filter((_, i) => keep[i]) };
}

function dailyOn(asset, g, proto, field = 'H') {
  const until = Date.parse((field === 'H' ? proto.epochs.h_end : proto.epochs.disc_end) + 'T00:00:00Z');
  const d = D.series(asset, g.tf, until), w = D.windows(d, proto.epochs)[field];
  if (!w) return null;
  const r = bt(d, signalsOf(d, g), g, w, { equity: true });
  return { ...calendar(d, r), h: brief(r.m) };
}

module.exports = { STRESS, signalsOf, bt, brief, discover, confirm, diagnose, applyFix, holdoutMany, verdict, forward, dailyOn, equityDaily };

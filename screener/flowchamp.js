/* «Поток и стакан» – the four champions with the new information (owner, 30.11.2026: «запустить проверку с новыми мозгами
 * трейдера на первых 4 стратегиях чемпионах наших»; docs/FLOW.md). Research only: nothing here trades.
 *
 * Each champion runs unchanged on its own coin (the universe screen's configuration, rebuilt from Bybit's trade archive:
 * 15-minute bars → 2h / 4h), then the same strategy with ONE new entry condition at the signal bar:
 *   vol    the bar's quote volume ≥ the usual volume at that time of day (20 days)
 *   vol15  … ≥ 1.5 × usual
 *   cvd    taker flow of the last 4 bars in the trade's direction (Σ buy − sell > 0 for a long)
 *   big    large taker trades of the last 4 bars on the trade's side
 *   book   order-book imbalance (best 50 levels, the bar's mean) on the trade's side   – only where the book archive exists
 *   oi     open interest up over the last 24 h (new positions)                         – only where hourly OI exists
 *   fund   funding not crowded on the trade's side (long only if the last rate ≤ +0.01 %, short only if ≥ −0.01 %)
 *   mix    at least 3 of vol / cvd / big / book / oi agree (exploratory)
 * Two numbers per condition: the strategy re-run with the condition (path-dependent, as the bot would trade it), and the
 * champion's own trades split into kept / dropped by the condition (Welch t of their net bp: does it separate good from
 * bad trades, or only trade less?). Costs: 5.5 bp taker per side + slippage by the entry day's liquidity bucket, funding.
 * Periods by entry: P1 01.12.2024–30.11.2025 (no book), P2 01.12.2025 → the last complete day.
 *
 *   node screener/flowchamp.js --cache DIR --funding DIR --out DIR
 */
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('./engine.js');
const S = require('./screen.js');
const L = require('./s3lib.js');
const FL = require('./flowlib.js');

const CHAMPIONS = [
  { sym: 'MNTUSDT', pair: 'MNT/USDT:USDT', rule: 'macd', tf: '2h', params: { fast: 18, slow: 60, signal: 14, zero: 1 }, exits: { sl: 3, tp: 2, tr: 3 } },
  { sym: 'UMAUSDT', pair: 'UMA/USDT:USDT', rule: 'bb_revert', tf: '4h', params: { len: 10, mult: 2.5 }, exits: { sl: 2.5, tp: 4, tr: 2 } },
  { sym: 'ARBUSDT', pair: 'ARB/USDT:USDT', rule: 'ema_cross', tf: '4h', params: { fast: 47, slow: 80, trend: 0 }, exits: { sl: 1.5, tp: 4, tr: 3 } },
  { sym: 'MEWUSDT', pair: 'MEW/USDT:USDT', rule: 'rsi_revert', tf: '2h', params: { len: 31, lower: 30, upper: 70, exitL: 45, exitS: 55, trend: 0 }, exits: { sl: 2.5, tp: 1.5, tr: 2 } },
];
const TF = { '2h': { k: 8, perDay: 12, ms: 72e5 }, '4h': { k: 16, perDay: 6, ms: 144e5 } };
const P1 = Date.parse('2024-12-01T00:00:00Z'), P2 = Date.parse('2025-12-01T00:00:00Z');
const VARIANTS = ['vol', 'vol15', 'cvd', 'big', 'book', 'oi', 'fund', 'mix'];
const NAMES = { base: 'Как есть', vol: 'Объём выше нормы', vol15: 'Объём ≥ 1,5× нормы', cvd: 'Поток рыночных сделок (CVD) по сделке',
  big: 'Крупные сделки по сделке', book: 'Перекос стакана по сделке', oi: 'Открытый интерес растёт', fund: 'Фандинг не перегрет', mix: '≥ 3 из 5 признаков согласны' };

/* condition value at bar i for direction dir: 1 allowed, 0 not, NaN unknown (no data) */
function conditions(d, step, oi, fund) {
  const rv = FL.relVolume(d, 86400000 / step), cvd = FL.flowShare(d, 4), big = FL.bigShare(d, 4), imb = FL.bookImbalance(d, 50);
  const oi24 = FL.oiChange(d, step, oi, 24), fr = FL.asOf(d, step, fund && fund.t, fund && fund.r);
  const sgn = (x, dir) => (Number.isFinite(x) ? (dir * x > 0 ? 1 : 0) : NaN);
  const f = {
    vol: (i) => (Number.isFinite(rv[i]) ? +(rv[i] >= 1) : NaN),
    vol15: (i) => (Number.isFinite(rv[i]) ? +(rv[i] >= 1.5) : NaN),
    cvd: (i, dir) => sgn(cvd[i], dir),
    big: (i, dir) => (Number.isFinite(big[i]) ? (big[i] === 0 ? 0 : sgn(big[i], dir)) : NaN),
    book: (i, dir) => sgn(imb[i], dir),
    oi: (i) => (Number.isFinite(oi24[i]) ? +(oi24[i] > 0) : NaN),
    fund: (i, dir) => (Number.isFinite(fr[i]) ? +(dir > 0 ? fr[i] <= 0.0001 : fr[i] >= -0.0001) : NaN),
  };
  f.mix = (i, dir) => {
    let yes = 0, known = 0;
    for (const k of ['vol', 'cvd', 'big', 'book', 'oi']) { const v = f[k](i, dir); if (Number.isFinite(v)) { known++; yes += v; } }
    return known >= 4 ? +(yes >= 3) : NaN;
  };
  return { f, raw: { rv, cvd, big, imb, oi24, fr } };
}

function metrics(rows) {
  const net = rows.map((r) => r.net), n = net.length;
  if (!n) return { n: 0 };
  const mean = net.reduce((a, b) => a + b, 0) / n, sd = n > 1 ? Math.sqrt(net.reduce((a, b) => a + (b - mean) ** 2, 0) / (n - 1)) : 0;
  let cum = 0, peak = 0, dd = 0, pos = 0, neg = 0;
  for (const x of net) { cum += x; peak = Math.max(peak, cum); dd = Math.max(dd, peak - cum); if (x > 0) pos += x; else neg -= x; }
  return { n, mean: +mean.toFixed(1), t: sd > 0 ? +(mean / sd * Math.sqrt(n)).toFixed(2) : 0, win: +(100 * net.filter((x) => x > 0).length / n).toFixed(1),
    total: +(cum / 100).toFixed(2), dd: +(dd / 100).toFixed(2), pf: neg > 0 ? +(pos / neg).toFixed(2) : null, cost: +(rows.reduce((a, r) => a + r.cost, 0) / n).toFixed(1) };
}
function welch(a, b) {
  if (a.length < 3 || b.length < 3) return null;
  const m = (x) => x.reduce((s, y) => s + y, 0) / x.length, v = (x, mu) => x.reduce((s, y) => s + (y - mu) ** 2, 0) / (x.length - 1);
  const ma = m(a), mb = m(b), se = Math.sqrt(v(a, ma) / a.length + v(b, mb) / b.length);
  return se > 0 ? +((ma - mb) / se).toFixed(2) : null;
}

/* Execution with limit orders (maker 2 bp, no slippage) instead of market orders, judged on the trade archive's 15-minute
   bars: a limit at the entry bar's open (long: buy at the open) is filled only if the price trades THROUGH it within the
   first 15 minutes (long: the 15-minute low < the open) – a touch is not enough (the queue). Not filled → skipped
   ("maker_skip") or bought at market at that 15-minute close ("maker_fallback"). Exits: a target is a resting limit (maker);
   stops, trails, rule and time exits are market orders (taker + slippage). The missed trades' own result under market
   execution shows the adverse selection (fills come more often on the trades that go against you). */
const MAKER_BP = 2;
function execution(trades, a15) {
  const out = { taker: [], maker_skip: [], maker_fallback: [], missed: [] };
  for (const r of trades) {
    const k = FL.costBp(r.bucket) / 2, slip = k - FL.FEE_BP;               // taker side cost, its slippage part
    const exitCost = r.why === 2 ? MAKER_BP : k;
    const move = (ep) => r.dir * (r.xp / ep - 1) * 1e4 + r.fundBp;
    out.taker.push({ ...r, net: move(r.ep) - 2 * k, cost: 2 * k });
    const j = L.lowerBound(a15.t, r.et);
    const ok = j < a15.t.length && a15.t[j] === r.et;
    const filled = ok && (r.dir > 0 ? a15.l[j] < r.ep : a15.h[j] > r.ep);
    if (filled) {
      const x = { ...r, net: move(r.ep) - MAKER_BP - exitCost, cost: MAKER_BP + exitCost };
      out.maker_skip.push(x); out.maker_fallback.push(x);
    } else {
      out.missed.push({ ...r, net: move(r.ep) - 2 * k, cost: 2 * k });
      if (ok && r.xt > a15.t[j] + FL.M15) {
        const ep2 = a15.c[j];
        out.maker_fallback.push({ ...r, net: move(ep2) - (FL.FEE_BP + slip) - exitCost, cost: FL.FEE_BP + slip + exitCost });
      }
    }
  }
  return out;
}

function runChampion(ch, cache, fundDir) {
  const a15 = FL.loadAsset(cache, ch.sym);
  if (!a15) return { sym: ch.sym, error: 'no trade archive in the cache' };
  const tf = TF[ch.tf], d = FL.aggregate(a15, tf.k), n = d.t.length;
  const fund = FL.readJson(path.join(fundDir, FL.seriesFile(ch.pair, 'funding')));
  const oi = FL.readJson(path.join(fundDir, FL.seriesFile(ch.pair, 'oi1h')));
  L.withFund(d, fund, ch.tf);
  const daily = FL.dailyBuckets(a15), st = E.STRATEGIES.find((s) => s.id === ch.rule), p = S.symmetric(ch.rule, E.paramsWithDefaults(st, ch.params));
  const sg = E.normalizeSignals(st.signals(d, p, E.ta), n);
  const { f, raw } = conditions(d, tf.ms, oi, fund);
  const run = (sig) => L.trades(d, sig, ch.exits, 0, n - 1, daily, daily.day0, -Infinity, Infinity).map((r) => {
    const i = L.lowerBound(d.t, r[0]) - 1, cost = FL.costBp(r[6]);
    return { et: r[0], xt: r[1], dir: r[2], ep: r[3], xp: r[4], fundBp: r[5], bucket: r[6], i, gross: L.grossBp(r), cost, net: L.grossBp(r) - cost, why: r[7] };
  }).filter((r) => r.et >= P1 && r.why !== 4);
  const base = run(sg);
  const per = (rows, lo, hi) => rows.filter((r) => r.et >= lo && r.et < hi);
  const end = d.t[n - 1] + tf.ms;
  const out = { sym: ch.sym, rule: ch.rule, tf: ch.tf, params: ch.params, exits: ch.exits, label: `${st.name} ${ch.tf}`,
    data: { from: new Date(a15.t[0]).toISOString().slice(0, 10), to: new Date(end - 1).toISOString().slice(0, 10), trade_days: a15.haveTrades, book_days: a15.haveBook,
      oi_points: oi && oi.t ? oi.t.length : 0, funding_points: fund && fund.t ? fund.t.length : 0 },
    periods: {} };
  for (const [pname, lo, hi] of [['P1', P1, P2], ['P2', P2, end]]) {
    const b = per(base, lo, hi), res = { base: metrics(b), variants: {} };
    for (const v of VARIANTS) {
      const m = { longEntry: new Uint8Array(n), shortEntry: new Uint8Array(n) };
      let known = 0, bars = 0;
      for (let i = 0; i < n; i++) {
        if (d.t[i] < lo || d.t[i] >= hi) continue;
        bars++;
        const L1 = f[v](i, 1), S1 = f[v](i, -1);
        if (Number.isFinite(L1)) known++;
        m.longEntry[i] = L1 === 1 ? 1 : 0; m.shortEntry[i] = S1 === 1 ? 1 : 0;
      }
      if (known < 0.5 * bars) { res.variants[v] = { available: false, coverage: bars ? +(known / bars).toFixed(2) : 0 }; continue; }
      const rerun = per(run(L.maskedSignals(sg, n, [{ long: m.longEntry, short: m.shortEntry }])), lo, hi);
      const kept = [], dropped = [];
      let unknown = 0;
      for (const r of b) { const c = f[v](r.i, r.dir); if (!Number.isFinite(c)) unknown++; else (c ? kept : dropped).push(r); }
      res.variants[v] = { available: true, coverage: +(known / bars).toFixed(2), rerun: metrics(rerun), kept: metrics(kept), dropped: metrics(dropped),
        unknown, separation_t: welch(kept.map((r) => r.net), dropped.map((r) => r.net)) };
    }
    const ex = execution(b, a15);
    res.execution = { taker: metrics(ex.taker), maker_skip: metrics(ex.maker_skip), maker_fallback: metrics(ex.maker_fallback), missed: metrics(ex.missed),
      fill_rate: b.length ? +(ex.maker_skip.length / b.length).toFixed(2) : null };
    out.periods[pname] = res;
  }
  out.trades = base.map((r) => [r.et, r.xt, r.dir, +r.ep.toPrecision(7), +r.xp.toPrecision(7), +r.net.toFixed(1), +r.cost.toFixed(1),
    ...VARIANTS.map((v) => { const c = f[v](r.i, r.dir); return Number.isFinite(c) ? c : null; })]);
  out.trade_fields = ['et', 'xt', 'dir', 'ep', 'xp', 'net_bp', 'cost_bp', ...VARIANTS];
  const sample = base.length ? base[base.length - 1].i : n - 1;
  out.last_bar = { t: d.t[n - 1], rv: raw.rv[n - 1], cvd: raw.cvd[n - 1], big: raw.big[n - 1], imb: raw.imb[n - 1], oi24: raw.oi24[n - 1], fr: raw.fr[n - 1], sample };
  return out;
}

function fmt(m) { return m && m.n ? `${m.n} · ${m.mean >= 0 ? '+' : ''}${m.mean} bp · t ${m.t} · ${m.total >= 0 ? '+' : ''}${m.total} % · DD ${m.dd} %` : '—'; }

function report(rows) {
  const L2 = ['# Четыре чемпиона с новыми данными (поток сделок, стакан, OI, фандинг)', '',
    'Каждая стратегия — та же, что выбрал отбор, на своей монете, по свечам из архива сделок Bybit. «С условием» — стратегия заново',
    'с одним новым условием входа. «Оставил / выкинул» — сделки самой стратегии, разделённые условием; t разделения — насколько',
    'оставленные сделки лучше выкинутых (Welch). Издержки: 5,5 bp комиссия на сторону + проскальзывание по ликвидности дня, фандинг.',
    'Строк много (8 условий × 4 стратегии × 2 периода): по случайности |t| > 2 ожидается примерно в 3 из 64.', ''];
  for (const r of rows) {
    if (r.error) { L2.push(`## ${r.sym}: ${r.error}`, ''); continue; }
    L2.push(`## ${r.sym.replace('USDT', '')} — ${r.label}`, '', `Данные: ${r.data.from} → ${r.data.to}, дней сделок ${r.data.trade_days}, дней стакана ${r.data.book_days}, точек OI ${r.data.oi_points}.`, '');
    for (const pn of ['P1', 'P2']) {
      const p = r.periods[pn];
      L2.push(`**${pn === 'P1' ? 'Год до 01.12.2025' : 'Последний год (01.12.2025 →)'}** — как есть: ${fmt(p.base)}`, '',
        '| Условие | С условием (заново) | Оставил | Выкинул | t разделения |', '|---|---|---|---|---|');
      for (const v of VARIANTS) {
        const x = p.variants[v];
        if (!x || !x.available) { L2.push(`| ${NAMES[v]} | нет данных | | | |`); continue; }
        L2.push(`| ${NAMES[v]} | ${fmt(x.rerun)} | ${fmt(x.kept)} | ${fmt(x.dropped)} | ${x.separation_t ?? '—'} |`);
      }
      const x = p.execution;
      if (x) L2.push(`Исполнение лимитными ордерами (вход по цене открытия, только если цена прошла сквозь неё за 15 минут; цель — лимит, стоп — рынок): ` +
        `исполнилось ${Math.round(100 * (x.fill_rate || 0))} % входов. Рынок: ${fmt(x.taker)} · лимит, пропуская неисполненные: ${fmt(x.maker_skip)} · ` +
        `лимит, иначе по рынку через 15 минут: ${fmt(x.maker_fallback)} · сами пропущенные сделки (по рынку): ${fmt(x.missed)}.`, '');
      L2.push('');
    }
  }
  return L2.join('\n');
}

function main() {
  const a = {}; const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 2) a[argv[i].replace(/^--/, '')] = argv[i + 1];
  const only = a.only ? new Set(a.only.split(',')) : null;
  const rows = CHAMPIONS.filter((c) => !only || only.has(c.sym)).map((c) => { const t0 = Date.now(); const r = runChampion(c, a.cache, a.funding); r.seconds = (Date.now() - t0) / 1000; return r; });
  fs.mkdirSync(a.out, { recursive: true });
  const doc = { created: Date.now(), periods: { P1: [P1, P2], P2: [P2, null] }, variants: VARIANTS, names: NAMES, champions: rows };
  fs.writeFileSync(path.join(a.out, 'champions.json'), JSON.stringify(doc));
  fs.writeFileSync(path.join(a.out, 'CHAMPIONS.md'), report(rows) + '\n');
  for (const r of rows) console.log(r.sym, r.error || `${r.periods.P1.base.n}/${r.periods.P2.base.n} trades, ${r.seconds}s`);
}

if (require.main === module) main();
module.exports = { CHAMPIONS, conditions, metrics, welch, runChampion };

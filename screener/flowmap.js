/* «Карта перевеса» – where does the expected move rise above the cost of a trade? (owner, 01.12.2026: «я не верю что мы не
 * можем найти … выигрышную стратегию … дисбалансы и реальные моменты существуют, где шансы высокого мат ожидания растут»;
 * docs/FLOW.md). Research only: nothing here trades.
 *
 * On the 20 most liquid crypto perpetuals, from Bybit's trade archive at one-minute resolution (and the ob200 book sampled at
 * every minute's end), each event below is detected at a minute's close with only that minute and earlier data, and the
 * price move after it is measured at 1, 5, 15, 60 and 240 minutes, signed by the event's direction (positive = the move
 * continues, negative = it reverses):
 *   flow    taker flow of the last 5 minutes Σ(buy − sell)/Σ volume beyond its 99th percentile (direction: its sign)
 *   big     large taker trades of the last 5 minutes, net, beyond the 99th percentile
 *   shock   5-minute volume ≥ its 99.5th percentile and |5-minute return| ≥ its 95th (direction: the move)
 *   dump    15-minute return beyond the 99.5th percentile of |return| on ≥ 3× usual volume (liquidation-like; the move)
 *   book    book imbalance in the best 50 levels beyond its 99th percentile (direction: the heavier side)
 *   thin    book depth (best 50 levels) below its 1st percentile while |5-minute return| ≥ its 95th (the move)
 *   oi      hourly open interest change beyond its 99th percentile (direction: the hour's price move)
 *   fund    at a funding settlement, the rate beyond its 95th / 5th percentile (direction: the crowd's side)
 * Percentiles per asset, from the SEARCH half only; then the same thresholds on the CHECK half (out of sample). After an
 * event the same type waits 15 minutes on that asset (no overlapping duplicates). Statistics per type × horizon: events,
 * the mean signed move in bp, a day-clustered t, for the search and the check half; the trade direction is fixed by the
 * search half's sign, the check half says whether it holds. Costs to beat: limit orders both ways ≈ 4 bp, market orders
 * on a liquid coin ≈ 15 bp (5.5 bp fee + 2 bp slippage per side).
 *
 *   node screener/flowmap.js --cache DIR --funding DIR --symbols A,B,… --out DIR
 */
'use strict';
const fs = require('fs');
const path = require('path');
const FD = require('./flowdata.js');
const FL = require('./flowlib.js');

const MIN = 6e4, DAY = 864e5;
const H = [1, 5, 15, 60, 240];
const TYPES = ['flow', 'big', 'shock', 'dump', 'book', 'thin', 'oi', 'fund'];
const NAMES = { flow: 'Всплеск рыночных покупок/продаж (5 мин)', big: 'Серия крупных сделок (5 мин)', shock: 'Шок объёма с движением (5 мин)',
  dump: 'Обвал/взлёт на тройном объёме (15 мин, след ликвидаций)', book: 'Экстремальный перекос стакана', thin: 'Тонкий стакан + движение',
  oi: 'Рывок открытого интереса (1 ч)', fund: 'Перегретый фандинг на расчёте' };
const COOL = 15, MAKER_RT = 4, TAKER_RT = 15;

function months(dir) { try { return fs.readdirSync(dir).filter((f) => f.endsWith('.json.gz')).sort(); } catch { return []; } }

function loadMinutes(cache, sym) {
  const tr = new Map(), bk = new Map();
  for (const f of months(path.join(cache, 'trades1m', sym))) for (const [d, x] of Object.entries(FD.readMonth(path.join(cache, 'trades1m', sym, f)).days || {})) if (x && x.m) tr.set(d, x.m);
  for (const f of months(path.join(cache, 'book1m', sym))) for (const [d, x] of Object.entries(FD.readMonth(path.join(cache, 'book1m', sym, f)).days || {})) if (x && x.m) bk.set(d, x.m);
  if (!tr.size) return null;
  const ds = [...tr.keys()].sort(), d0 = FD.dayMs(ds[0]), nd = Math.round((FD.dayMs(ds[ds.length - 1]) - d0) / DAY) + 1, n = nd * 1440;
  const M = FD.M1_TR.length, K = FD.M1_BK.length;
  const a = { t0: d0, n, c: new Float64Array(n).fill(NaN), qv: new Float32Array(n), bq: new Float32Array(n), lb: new Float32Array(n), ls: new Float32Array(n),
    b50: new Float32Array(n).fill(NaN), a50: new Float32Array(n).fill(NaN), bookFrom: Infinity };
  let last = NaN;
  for (let di = 0; di < nd; di++) {
    const date = FD.iso(d0 + di * DAY), m = tr.get(date), b = bk.get(date);
    if (b && a.bookFrom === Infinity) a.bookFrom = d0 + di * DAY;
    for (let k = 0; k < 1440; k++) {
      const i = di * 1440 + k;
      if (m && m[k * M] != null) { last = m[k * M]; a.qv[i] = m[k * M + 3]; a.bq[i] = m[k * M + 4]; a.lb[i] = m[k * M + 5]; a.ls[i] = m[k * M + 6]; }
      a.c[i] = last;
      if (b && b[k * K + 3] != null) { a.b50[i] = b[k * K + 3]; a.a50[i] = b[k * K + 4]; }
    }
  }
  return a;
}

function rollSum(x, k) { const n = x.length, o = new Float64Array(n); let s = 0; for (let i = 0; i < n; i++) { s += x[i]; if (i >= k) s -= x[i - k]; o[i] = s; } return o; }
function quantile(vals, q) { if (!vals.length) return NaN; const a = Float64Array.from(vals).sort(); return a[Math.min(a.length - 1, Math.floor(q * a.length))]; }

/* the event signals of one asset: Int8Array per type (+1 / −1 / 0) at each minute, thresholds from the search half */
function events(a, split, fund, oi) {
  const n = a.n, q5 = rollSum(a.qv, 5), b5 = rollSum(Float64Array.from(a.bq), 5), lbs = rollSum(Float64Array.from(a.lb, (x, i) => x - a.ls[i]), 5);
  const q15 = rollSum(a.qv, 15), med = new Float64Array(n).fill(NaN);
  const ret = (i, k) => (i >= k && a.c[i - k] > 0 ? a.c[i] / a.c[i - k] - 1 : NaN);
  { // usual 15-minute volume: the mean of the previous 24 h of 15-minute sums (sampled every 15 minutes)
    let s = 0, c = 0; const W = 1440;
    for (let i = 0; i < n; i++) { if (i >= 15 && i % 15 === 0) { s += q15[i - 1]; c++; } if (i - W >= 15 && (i - W) % 15 === 0) { s -= q15[i - W - 1]; c--; } if (c >= 48) med[i] = s / c; }
  }
  const searchEnd = Math.min(n, Math.max(0, Math.floor((split - a.t0) / MIN)));
  const sample = (fn, from, to, step = 7) => { const v = []; for (let i = from; i < to; i += step) { const x = fn(i); if (Number.isFinite(x)) v.push(x); } return v; };
  const flow = (i) => (q5[i] > 0 ? (2 * b5[i] - q5[i]) / q5[i] : NaN), big = (i) => (q5[i] > 0 ? lbs[i] / q5[i] : NaN);
  const imb = (i) => { const x = a.b50[i], y = a.a50[i]; return x + y > 0 ? (x - y) / (x + y) : NaN; }, depth = (i) => a.b50[i] + a.a50[i];
  const bookLo = Math.max(0, Math.floor((a.bookFrom - a.t0) / MIN)), bookMid = Math.floor((bookLo + n) / 2);
  const T = {
    flow: quantile(sample((i) => Math.abs(flow(i)), 1440, searchEnd), 0.99), big: quantile(sample((i) => Math.abs(big(i)), 1440, searchEnd), 0.99),
    vol5: quantile(sample((i) => q5[i], 1440, searchEnd), 0.995), r5: quantile(sample((i) => Math.abs(ret(i, 5)), 1440, searchEnd), 0.95),
    r15: quantile(sample((i) => Math.abs(ret(i, 15)), 1440, searchEnd), 0.995),
    imb: quantile(sample((i) => Math.abs(imb(i)), bookLo, bookMid), 0.99), thin: quantile(sample(depth, bookLo, bookMid), 0.01),
  };
  const out = {}; for (const k of TYPES) out[k] = new Int8Array(n);
  const sgn = (x) => (x > 0 ? 1 : x < 0 ? -1 : 0);
  for (let i = 1440; i < n; i++) {
    const f = flow(i); if (Math.abs(f) >= T.flow && q5[i] > 0) out.flow[i] = sgn(f);
    const g = big(i); if (Math.abs(g) >= T.big && g !== 0) out.big[i] = sgn(g);
    const r5 = ret(i, 5); if (q5[i] >= T.vol5 && Math.abs(r5) >= T.r5) out.shock[i] = sgn(r5);
    const r15 = ret(i, 15); if (Math.abs(r15) >= T.r15 && med[i] > 0 && q15[i] >= 3 * med[i]) out.dump[i] = sgn(r15);
    if (i >= bookLo) {
      const x = imb(i); if (Math.abs(x) >= T.imb) out.book[i] = sgn(x);
      const dp = depth(i); if (dp > 0 && dp <= T.thin && Math.abs(r5) >= T.r5) out.thin[i] = sgn(r5);
    }
  }
  // hourly OI jumps (at the snapshot minute) and funding settlements
  if (oi && oi.t && oi.t.length > 48) {
    const ch = [];
    for (let k = 1; k < oi.t.length; k++) if (oi.oi[k - 1] > 0 && oi.t[k] < split) ch.push(Math.abs(oi.oi[k] / oi.oi[k - 1] - 1));
    const th = quantile(ch, 0.99);
    for (let k = 1; k < oi.t.length; k++) {
      const i = Math.floor((oi.t[k] - a.t0) / MIN);
      if (i < 60 || i >= n || !(oi.oi[k - 1] > 0) || Math.abs(oi.oi[k] / oi.oi[k - 1] - 1) < th) continue;
      out.oi[i] = sgn(ret(i, 60)) || 0;
    }
  }
  if (fund && fund.t && fund.t.length > 30) {
    const past = fund.r.filter((_, k) => fund.t[k] < split), hi = quantile(past, 0.95), lo = quantile(past, 0.05);
    for (let k = 0; k < fund.t.length; k++) {
      const i = Math.floor((fund.t[k] - a.t0) / MIN);
      if (i < 0 || i >= n) continue;
      if (fund.r[k] >= hi && hi > 0) out.fund[i] = 1; else if (fund.r[k] <= lo && lo < 0) out.fund[i] = -1;
    }
  }
  return { ev: out, thresholds: T };
}

/* per type × horizon × half: events, mean signed move (bp), day-clustered t */
function measure(a, ev, split) {
  const res = {};
  for (const k of TYPES) {
    res[k] = {};
    for (const h of H) {
      const halves = [new Map(), new Map()];
      let cool = -Infinity;
      for (let i = 0; i < a.n - h; i++) {
        const d = ev[k][i];
        if (!d || i < cool) continue;
        cool = i + COOL;
        const p0 = a.c[i], p1 = a.c[i + h];
        if (!(p0 > 0 && p1 > 0)) continue;
        const x = d * (p1 / p0 - 1) * 1e4, t = a.t0 + i * MIN, half = t < split ? 0 : 1, day = Math.floor(t / DAY);
        const m = halves[half], cur = m.get(day) || [0, 0];
        cur[0] += x; cur[1] += 1; m.set(day, cur);
      }
      res[k][h] = halves.map((m) => m);
    }
  }
  return res;
}

function summarize(dayMaps) {   // [Map(day → [sum, n])] → {n, mean, t}
  let n = 0, s = 0;
  const daily = [];
  for (const m of dayMaps) for (const [, [sum, c]] of m) { n += c; s += sum; daily.push([sum, c]); }
  if (!n) return { n: 0, mean: null, t: null };
  const mean = s / n;
  // day-clustered standard error of the mean
  let v = 0;
  for (const [sum, c] of daily) v += (sum - c * mean) ** 2;
  const se = Math.sqrt(v) / n;
  return { n, mean: +mean.toFixed(2), t: se > 0 ? +(mean / se).toFixed(2) : null };
}

function main() {
  const a = {}, argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 2) a[argv[i].replace(/^--/, '')] = argv[i + 1];
  const syms = a.symbols.split(',').filter(Boolean), t0 = Date.now();
  const per = {}, info = [];
  for (const sym of syms) {
    const m = loadMinutes(a.cache, sym);
    if (!m) { info.push({ sym, missing: true }); continue; }
    const pair = sym.slice(0, -4) + '/USDT:USDT';
    const fund = FL.readJson(path.join(a.funding, FL.seriesFile(pair, 'funding'))), oi = FL.readJson(path.join(a.funding, FL.seriesFile(pair, 'oi1h')));
    const end = m.t0 + m.n * MIN, split = m.t0 + Math.floor((end - m.t0) / 2 / DAY) * DAY;
    const { ev, thresholds } = events(m, split, fund, oi);
    per[sym] = measure(m, ev, split);
    info.push({ sym, from: FD.iso(m.t0), to: FD.iso(end - 1), split: FD.iso(split), book_from: Number.isFinite(m.bookFrom) ? FD.iso(m.bookFrom) : null,
      thresholds: Object.fromEntries(Object.entries(thresholds).map(([k, v]) => [k, Number.isFinite(v) ? +v.toPrecision(4) : null])),
      events: Object.fromEntries(TYPES.map((k) => [k, ev[k].reduce((s, x) => s + (x !== 0), 0)])) });
    console.log(sym, 'done', ((Date.now() - t0) / 1000).toFixed(0) + 's');
  }
  // pooled over all assets and for the three largest
  const rows = [];
  const groups = { all: Object.keys(per), BTC: ['BTCUSDT'], ETH: ['ETHUSDT'], SOL: ['SOLUSDT'] };
  for (const [g, list] of Object.entries(groups)) {
    const have = list.filter((s) => per[s]);
    if (!have.length) continue;
    for (const k of TYPES) for (const h of H) {
      const search = summarize(have.map((s) => per[s][k][h][0])), check = summarize(have.map((s) => per[s][k][h][1]));
      const dir = search.mean == null ? 0 : Math.sign(search.mean);
      const oos = check.mean == null ? null : +(dir * check.mean).toFixed(2);
      rows.push({ group: g, type: k, h, search, check, direction: dir > 0 ? 'continue' : dir < 0 ? 'reverse' : null, oos_bp: oos,
        oos_t: check.t == null ? null : +(dir * check.t).toFixed(2), net_maker: oos == null ? null : +(oos - MAKER_RT).toFixed(2), net_taker: oos == null ? null : +(oos - TAKER_RT).toFixed(2) });
    }
  }
  fs.mkdirSync(a.out, { recursive: true });
  const doc = { created: Date.now(), horizons: H, types: TYPES, names: NAMES, costs: { maker_rt: MAKER_RT, taker_rt: TAKER_RT }, assets: info, rows };
  fs.writeFileSync(path.join(a.out, 'edgemap.json'), JSON.stringify(doc));
  fs.writeFileSync(path.join(a.out, 'EDGEMAP.md'), report(doc));
  console.log('edge map done', ((Date.now() - t0) / 1000).toFixed(0) + 's');
}

function report(doc) {
  const L = ['# Карта перевеса — где ожидаемый ход больше стоимости сделки', '',
    `Активы: ${doc.assets.filter((x) => !x.missing).map((x) => x.sym.replace('USDT', '')).join(', ')}. Минутные данные из архива сделок Bybit (стакан — минутные снимки).`,
    'Каждое событие определено на закрытии минуты по данным до неё; ход цены после него — с учётом направления события (плюс = движение продолжается, минус = разворот).',
    'Пороги — по первой половине истории (поиск), направление сделки — по её знаку; вторая половина (проверка) — вне выборки. После события тот же тип на активе ждёт 15 минут.',
    `Стоимость сделки: лимитные ордера ≈ ${doc.costs.maker_rt} bp туда-обратно, рыночные ≈ ${doc.costs.taker_rt} bp. t — по дням.`, ''];
  for (const g of ['all', 'BTC', 'ETH', 'SOL']) {
    const rows = doc.rows.filter((r) => r.group === g);
    if (!rows.length) continue;
    L.push(`## ${g === 'all' ? 'Все активы вместе' : g}`, '', '| Событие | Горизонт | Поиск: событий · ход bp · t | Направление | Проверка: событий · ход bp в этом направлении · t | Минус лимитные 4 bp | Минус рыночные 15 bp |',
      '|---|---|---|---|---|---|---|');
    for (const r of rows) {
      const s = r.search, c = r.check;
      L.push(`| ${doc.names[r.type]} | ${r.h} мин | ${s.n} · ${s.mean ?? '—'} · ${s.t ?? '—'} | ${r.direction === 'continue' ? 'продолжение' : r.direction === 'reverse' ? 'разворот' : '—'} | ` +
        `${c.n} · ${r.oos_bp ?? '—'} · ${r.oos_t ?? '—'} | ${r.net_maker ?? '—'} | ${r.net_taker ?? '—'} |`);
    }
    L.push('');
  }
  L.push('Как читать: интересна строка, где ход на проверке в том же направлении, что на поиске, с t ≥ 2 и больше стоимости сделки. Строк много (8 событий × 5 горизонтов × 4 группы): по случайности |t| ≥ 2 бывает примерно в 5 % строк.');
  return L.join('\n') + '\n';
}

if (require.main === module) main();
module.exports = { events, measure, summarize, loadMinutes, TYPES, H };

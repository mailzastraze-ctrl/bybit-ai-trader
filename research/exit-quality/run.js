/* Usage: node research/exit-quality/run.js WORK REPORT_ROOT [BUDGET]
   WORK contains the shadow inventory and native-input files. */
const fs = require('node:fs');
const path = require('node:path');
const {inv, prep, simulate, btcRegime, retirement, entryKey, releasePair} = require('../shadow-book/shadow');
const {variants} = require('../local-mutate/variants');
const {select, hourlyReturns} = require('../portfolio-shadow/portfolio');

const H = 3600000;
const D = 24 * H;
const out = process.argv[3];
const budget = Number(process.argv[4] ?? 500);
if (!out || !Number.isInteger(budget) || budget < 500 || budget > 2000) {
  throw Error('Usage: node run.js WORK REPORT_ROOT [500..2000]');
}
const modes = [1, 1.5, 2, 'signal/time'];
const end = inv.end;
const split = end - 4 * D;
const from45 = end - 45 * D;
const state = require('../shadow-book/state.json');
if (Date.parse(state.end) !== end) throw Error('inventory and published shadow endpoints must match');
const ledger = new Map(state.strategies.map(row => [entryKey(row), row]));

function metrics(sim) {
  const trades = sim.trades.filter(t => t.reason !== 'end');
  let grossProfit = 0, grossLoss = 0, peak = sim.eq[0], dd = 0;
  for (const t of trades) {
    grossProfit += Math.max(0, t.pnl);
    grossLoss += Math.max(0, -t.pnl);
  }
  for (let i = 0; i < sim.eq.length; i++) {
    dd = Math.max(dd, 1 - sim.worst[i] / peak);
    peak = Math.max(peak, sim.eq[i]);
  }
  const ret = sim.eq.at(-1) / sim.eq[0] - 1;
  const annual = ret > -1 ? Math.expm1(Math.log1p(ret) * 365 * D / (sim.end - sim.start)) : -1;
  const values = trades.map(t => t.ret);
  const mean = values.reduce((a, b) => a + b, 0) / values.length;
  const se = Math.sqrt(values.reduce((a, b) => a + (b - mean) ** 2, 0) / (values.length * (values.length - 1)));
  return {n: trades.length, open: sim.trades.length - trades.length, grossProfit, grossLoss,
    pf: grossLoss > 0 ? grossProfit / grossLoss : null, ret, dd,
    calmar: dd > 0 && Number.isFinite(annual) ? annual / dd : null,
    t: se > 0 ? mean / se : null, liquidations: sim.liqs, blocked: sim.audit.regimeBlocked ?? 0};
}

function pool(rows) {
  const total = {n: 0, grossProfit: 0, grossLoss: 0, blocked: 0, liquidations: 0};
  for (const m of rows) for (const key of Object.keys(total)) total[key] += m[key];
  return {...total, pf: total.grossLoss > 0 ? total.grossProfit / total.grossLoss : null};
}

function compare(a, b) {
  return (b.pf ?? -1) - (a.pf ?? -1) || b.n - a.n || b.ret - a.ret;
}
const iso = ts => new Date(ts).toISOString();
const fmt = (n, digits = 2) => Number.isFinite(n) ? n.toFixed(digits) : '—';
const pct = n => Number.isFinite(n) ? fmt(n * 100) + '%' : '—';
const atHour = date => Math.ceil(Date.parse(date) / H) * H;
const results = [], exclusions = [], regimes = [], calibration = [];
const errorText = error => error.code === 'ENOENT' && error.path
  ? 'missing archive input: ' + path.basename(error.path) : error.message;
const regimeGate = (t, dir) => dir > 0 || btcRegime(t) !== 'bull';
let parity = 0, checked = 0;
for (const [pair, recipes] of Object.entries(inv.pairs)) {
  for (const recipe of recipes) {
    if (recipe.strategy === 'benchmark') continue;
    try {
      if (retirement(pair)) throw Error('delisting archive');
      const x = prep(pair, recipe);
      const start = atHour(recipe.frozen);
      if (!Number.isFinite(start) || start < x.first || start >= end) throw Error('missing frozen-window coverage');
      const arms = modes.map(mode => ({mode, ...metrics(simulate([x], {start, end, exitMode: mode}))}));
      const reference = ledger.get(entryKey(recipe))?.fwd;
      if (reference) {
        checked++;
        const baseline = arms[0];
        if (baseline.n === reference.n && baseline.open === reference.open &&
            Math.abs(100 * baseline.ret - reference.ret) <= .00501) parity++;
      }
      const best = arms.filter(m => m.n >= 10 && m.pf !== null).sort(compare)[0];
      results.push({id: recipe.id, pair, group: recipe.group, rank: recipe.rank, frozen: recipe.frozen, arms,
        exitAdjustedPf: best?.pf ?? null, preferredMode: best?.mode ?? null});
      if (x.first <= from45 && btcRegime(from45) !== 'unknown') {
        const runs = [
          metrics(simulate([x], {start: from45, end})),
          metrics(simulate([x], {start: from45, end, gate: (_, dir) => dir > 0})),
          metrics(simulate([x], {start: from45, end, gate: regimeGate})),
        ];
        regimes.push({id: recipe.id, pair, group: recipe.group, rank: recipe.rank, runs});
      }
      const calibrationStart = end - 45 * D;
      const calibrationEnd = end - 15 * D;
      if (x.step === H && x.first <= calibrationStart) {
        const evaluated = modes.map(mode => {
          const sim = simulate([x], {start: calibrationStart, end: calibrationEnd, exitMode: mode});
          return {mode, ...metrics(sim), returns: hourlyReturns(sim)};
        });
        const best = evaluated.filter(m => m.n >= 10 && m.pf >= 1.2 && m.ret > 0).sort(compare)[0];
        if (best) calibration.push({...best, recipe});
      }
    } catch (error) {
      exclusions.push({id: recipe.id, pair, group: recipe.group, rank: recipe.rank, error: errorText(error)});
    }
  }
  releasePair(pair);
}
results.sort((a, b) => (b.exitAdjustedPf ?? -1) - (a.exitAdjustedPf ?? -1));

const parents = state.strategies.filter(row => !row.error && row.trade_history?.length)
  .map(row => {
    const closed = row.trade_history.filter(t => t.exit <= split);
    return {row, closed: closed.length, pnl: closed.reduce((sum, t) => sum + t.pnl, 0)};
  })
  .filter(row => row.pnl > 0 && row.closed > 0)
  .sort((a, b) => b.pnl - a.pnl || b.closed - a.closed)
  .filter(({row}, index, all) => all.findIndex(other => other.row.id === row.id && other.row.pair === row.pair) === index)
  .slice(0, 30);
const pending = new Map();
const neighborhoods = parents.map(({row}) => variants(row));
const depth = Math.max(0, ...neighborhoods.map(rows => rows.length));
for (let index = 0; index < depth; index++) {
  for (const rows of neighborhoods) {
    const mutant = rows[index];
    if (mutant && !pending.has(mutant.id)) pending.set(mutant.id, mutant);
  }
}
const mutations = [], mutationErrors = [];
for (const mutant of [...pending.values()].slice(0, budget)) {
  try {
    const x = prep(mutant.pair, mutant);
    if (x.first > split) throw Error('missing warm-up before validation');
    const m = metrics(simulate([x], {start: split, end}));
    const stressed = metrics(simulate([x], {start: split, end, cm: 2}));
    // This screen admits research-only controls. Existing nomination and demo gates then apply independently.
    const pass = m.n >= 10 && m.ret > 0 && m.pf >= 1.2 && m.t >= 1.5 &&
      m.dd <= .10 && !m.liquidations && stressed.ret > 0;
    mutations.push({recipe: {id: mutant.id, pair: mutant.pair, strategy: mutant.strategy, timeframe: mutant.timeframe,
      params: mutant.params, exits: mutant.exits, parent: mutant.parent, change: mutant.change}, normal: m, doubledCosts: stressed, pass});
  } catch (error) {
    mutationErrors.push({id: mutant.id, pair: mutant.pair, error: errorText(error)});
  }
  releasePair(mutant.pair);
}
mutations.sort((a, b) => compare(a.normal, b.normal));
const accepted = mutations.filter(r => r.pass).map(({recipe}) => ({
  id: recipe.id, pair: recipe.pair, strategy: recipe.strategy, timeframe: recipe.timeframe,
  params: recipe.params, exits: recipe.exits, parent: recipe.parent,
}));

const selected = select(calibration.sort(compare));
const portfolioStart = end - 15 * D;
const ranked = selected.map(({recipe, mode, pf}) => ({id: recipe.id, pair: recipe.pair, mode, calibrationPf: pf}));
function replayPortfolio(useSelectedExits) {
  if (selected.length < 15) return null;
  const list = selected.map(({recipe, mode}) => prep(recipe.pair, {
    ...recipe, research_exit_mode: useSelectedExits ? mode : 1,
  }));
  return metrics(simulate(list, {start: portfolioStart, end, shares: selected.length}));
}
const portfolio = replayPortfolio(true);
const portfolioBaseline = replayPortfolio(false);

function write(folder, data, report) {
  const target = path.resolve(out, folder);
  fs.mkdirSync(target, {recursive: true});
  for (const [name, contents] of [['result.json', JSON.stringify(data)], ['RESULT.md', report]]) {
    const temp = path.join(target, name + '.tmp');
    fs.writeFileSync(temp, contents + '\n');
    fs.renameSync(temp, path.join(target, name));
  }
}
const armSummary = modes.map((mode, i) => ({mode, ...pool(results.map(r => r.arms[i]))}));
const regimeSummary = ['Контроль', 'Long-only', 'Без шортов в bull BTC'].map((name, i) =>
  ({name, ...pool(regimes.map(r => r.runs[i]))}));
const headline = `Срез ${iso(end)}. Источник свечей ${inv.source ?? 'архив shadow-book'}.`;
const table = (rows, label) => ['| Вариант | Сделок | PF | Заблокировано входов | Ликвидаций |',
  '|---|---:|---:|---:|---:|',
  ...rows.map(r => `| ${r[label]} | ${r.n} | ${fmt(r.pf)} | ${r.blocked} | ${r.liquidations} |`)].join('\n');

write('exit-quality', {end: iso(end), source: inv.source, parity, checked, armSummary,
  regimes: {start: iso(from45), recipes: regimes.length, summary: regimeSummary},
  results: results.map(row => ({...row, arms: row.arms.map(({mode, n, open, pf, ret, dd, liquidations}) =>
    ({mode, n, open, pf, ret, dd, liquidations}))})), exclusions},
`# Проверка выходов в тени

${headline} Пересчитано ${results.length} рецептов, исключено ${exclusions.length}.
Текущий выход совпал с опубликованным числом закрытых и открытых сделок и итоговой доходностью у ${parity} из ${checked} рецептов с эталоном. Закрытые сделки суммируются по отдельным виртуальным счетам.
Первоначальные цели и трейлинг сохранены в вариантах расширения стопа. В signal/time тейк и трейлинг сняты, ликвидация сохраняется. PF исключает условное закрытие открытых позиций; просадка включает их рыночную оценку.

${table(armSummary, 'mode')}

Лучший PF по рецепту определяется среди вариантов с ≥10 закрытыми сделками и ненулевой суммой убытков. Критерий числа сделок и конечного PF выполнен у ${results.filter(r => r.exitAdjustedPf !== null).length} рецептов. Рейтинг описательный, выбран по тому же отрезку.

| Рецепт | Рынок | Лучший вариант | PF |
|---|---|---|---:|
${results.filter(r => r.exitAdjustedPf !== null).slice(0, 25).map(r =>
  `| ${r.id} | ${r.pair} | ${r.preferredMode} | ${fmt(r.exitAdjustedPf)} |`).join('\n') || '| — | — | — | — |'}

## Сторона и режим BTC

${iso(from45)} — ${iso(end)}, ${regimes.length} сопоставимых рецептов.
Ретроспективный прогон с пустой позицией на старте. Режим bull требует роста BTC ≥1% за 24 ч и ≥2% за 168 ч по закрытым часовым свечам. Состав рецептов известен задним числом.

${table(regimeSummary, 'name')}`);

write('local-mutate', {end: iso(end), split: iso(split), budget, planned: pending.size, parents: parents.map(({row, closed, pnl}) => ({id: row.id, pair: row.pair, closed, pnl})),
  mutations, errors: mutationErrors, accepted},
`# Локальные мутации

${headline} Родителей ${parents.length}, уникальных мутаций ${pending.size}, бюджет ${budget}, рассчитано ${mutations.length}, ошибок данных ${mutationErrors.length}, прошло ${accepted.length}.
Родители ранжируются по закрытому P&L до ${iso(split)} среди рецептов с положительной суммой закрытых сделок на этом срезе. Проверка вариантов начинается с пустой позиции после границы и содержит четыре дня. Порог допуска в исследовательскую тень описан в протоколе. Выдвижение на демо остаётся отдельным этапом.`);

write('portfolio-shadow', {end: iso(end), start: iso(portfolioStart), selected: ranked, portfolio, portfolioBaseline},
`# Портфель из теневых рецептов

${headline} Порог абсолютной корреляции часовых доходностей 0,65, один рецепт на рынок, максимум 25. Отобрано ${ranked.length} из ${calibration.length}.
Выходы и состав выбраны на первых 30 днях, следующие 15 дней посчитаны общим кошельком при 1x и равных целевых долях. Список доступных рецептов известен задним числом.

${portfolio ? `Сделок ${portfolio.n}, PF ${fmt(portfolio.pf)}, доходность ${pct(portfolio.ret)}, просадка ${pct(portfolio.dd)}, Calmar ${fmt(portfolio.calmar)}. Тот же состав с текущими выходами: PF ${fmt(portfolioBaseline.pf)}, просадка ${pct(portfolioBaseline.dd)}. Годовая экстраполяция Calmar по 15 дням чувствительна к одной серии сделок.`
  : 'Для портфеля нужно минимум 15 рецептов. Портфельные метрики отсутствуют.'}

${ranked.map(r => `- ${r.pair} · ${r.id} · выход ${r.mode} · PF отбора ${fmt(r.calibrationPf)}`).join('\n')}`);
console.log(JSON.stringify({recipes: results.length, exclusions: exclusions.length, parity, checked,
  armSummary, regimeSummary, parents: parents.length, planned: pending.size, mutations: mutations.length,
  mutationErrors: mutationErrors.length, accepted: accepted.length, selected: ranked.length, portfolio, portfolioBaseline}, null, 2));

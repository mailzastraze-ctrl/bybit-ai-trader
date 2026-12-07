/* Autolab – what the owner and the control room see: REPORT.md, summary.json and an evidence package for every
 * candidate that passed something on the sealed holdout (docs/AUTOLAB.md §Пакет доказательств). Plain units only:
 * percent, trades, months – no «bp», no «t».
 */
'use strict';
const fs = require('fs');
const path = require('path');
const G = require('./genome.js');
const L = require('./lib.js');

const pm = (p) => (p ? p[0] / (p[0] + p[1]) : 0);
const pct = (v) => (v == null || !Number.isFinite(+v) ? '—' : (v > 0 ? '+' : '') + (+v).toFixed(1) + ' %');
const num = (v, d = 2) => (v == null || !Number.isFinite(+v) ? '—' : (+v).toFixed(d));

function topGenes(learner) {
  const cats = ['tf', 'kind', 'rule', 'prim', 'exit', 'ncond', 'nfilt', 'filter', 'risk.sl', 'risk.tp', 'risk.tr', 'risk.hold'];
  const out = {};
  for (const c of cats) {
    const tab = learner.genes[c] || {};
    out[c] = Object.entries(tab).map(([v, p]) => ({ v, mean: +pm(p).toFixed(4), n: p[2] })).sort((a, b) => b.mean - a.mean);
  }
  return out;
}

function align(a, b) {   // two daily series {d0, r} → aligned arrays on common days
  if (!a || !b || !a.r || !b.r) return null;
  const s = Math.max(a.d0, b.d0), e = Math.min(a.d0 + a.r.length, b.d0 + b.r.length);
  if (e - s < 30) return null;
  return [a.r.slice(s - a.d0, e - a.d0), b.r.slice(s - b.d0, e - b.d0)];
}
function corr(x, y) { const mx = L.mean(x), my = L.mean(y); let a = 0, b = 0, c = 0; for (let i = 0; i < x.length; i++) { a += (x[i] - mx) * (y[i] - my); b += (x[i] - mx) ** 2; c += (y[i] - my) ** 2; } return b > 0 && c > 0 ? a / Math.sqrt(b * c) : 0; }
function portfolio(series) {   // equal weights, daily rebalanced: annualised Sharpe and worst drawdown
  const s = Math.max(...series.map((x) => x.d0)), e = Math.min(...series.map((x) => x.d0 + x.r.length));
  if (e - s < 30) return null;
  const r = [];
  for (let d = s; d < e; d++) r.push(L.mean(series.map((x) => x.r[d - x.d0])));
  let eq = 1, peak = 1, dd = 0;
  for (const v of r) { eq *= 1 + v; peak = Math.max(peak, eq); dd = Math.max(dd, 1 - eq / peak); }
  const sd = L.sd(r);
  return { days: r.length, sharpe: sd > 0 ? +(L.mean(r) / sd * Math.sqrt(365)).toFixed(3) : 0, dd: +(dd * 100).toFixed(2), net: +((eq - 1) * 100).toFixed(2) };
}

function lineage(k, mem) {
  const by = new Map(mem.map((r) => [r.k, r]));
  const out = [];
  let cur = by.get(k), guard = 0;
  while (cur && guard++ < 20) { out.push({ k: cur.k, cycle: cur.c, op: cur.op, group: cur.g2, stage: cur.s, why: cur.w || null, r1: cur.r1, v: cur.v }); cur = cur.pa ? by.get(cur.pa) : null; }
  return out;
}

function gates(exam, rec, vd, proto) {
  const s = proto.holdout.strong, h = exam.h;
  const row = (gate, value, need, ok) => ({ gate, value, need, pass: !!ok });
  return [
    row('R1: сделок на T', rec.r1 && rec.r1.trades, `≥ ${proto.rungs.R1.trades}`, rec.r1 && rec.r1.trades >= proto.rungs.R1.trades),
    row('R1: все три части T в плюсе', rec.r1 && rec.r1.blocks.join(' / '), 'все > 0', rec.r1 && rec.r1.blocks.every((x) => x > 0)),
    row('R2: V в плюсе, PF', rec.v && `${pct(rec.v.net)}, PF ${num(rec.v.pf)}`, `> 0, ≥ ${proto.rungs.R2.pf}`, rec.v && rec.v.net > 0 && rec.v.pf >= proto.rungs.R2.pf),
    row('R2: соседние параметры в плюсе', rec.neighbors && `${rec.neighbors.positive} из ${rec.neighbors.n}`, `≥ ${proto.rungs.R2.neighbors_positive_share * 100} %`, rec.neighbors && (!rec.neighbors.n || rec.neighbors.positive / rec.neighbors.n >= proto.rungs.R2.neighbors_positive_share)),
    row('Поправка на число попыток (DSR, T+V)', rec.dsr && `${num(rec.dsr.p, 3)} (попыток ${rec.dsr.trials})`, `≥ ${s.dsr_tv}`, rec.dsr && rec.dsr.p >= s.dsr_tv),
    row('Хвост: сделок', h.trades, `≥ ${s.trades}`, h.trades >= s.trades),
    row('Хвост: доход после издержек', pct(h.net), '> 0', h.net > 0),
    row('Хвост: прибыль ÷ убытки (PF)', num(h.pf), `≥ ${s.pf}`, h.pf >= s.pf),
    row('Хвост: худшая просадка', pct(h.dd), `≤ ${s.dd} %`, h.dd <= s.dd),
    row('Хвост: шанс везения («пустые» истории)', exam.p_null, `≤ ${s.p_null}`, exam.p_null != null && exam.p_null <= s.p_null),
    row('Поправка на все взгляды на хвост', exam.p_null, `≤ ${vd.bonferroni && vd.bonferroni.toExponential(1)}`, exam.p_null != null && exam.p_null <= vd.bonferroni),
    row('Нижняя граница доходности (бутстрэп 95 %)', `${num(exam.boot.lo, 1)} % в год`, '> 0', exam.boot.lo > 0),
    row('Издержки ×2, проскальзывание ×3', pct(exam.stress.net), '> 0', exam.stress.net > 0),
    row('Риск просадки 50 % за год при 1x', exam.ruin.x1.p, `≤ ${s.ruin_1x}`, exam.ruin.x1.p != null && exam.ruin.x1.p <= s.ruin_1x),
  ];
}

function evidence(dir, { e, vd }, ctx) {
  const { proto, st, mem } = ctx;
  const rec = e.rec, exam = e.exam, g = rec.g;
  const champs = [];
  const mine = exam._daily ? { d0: exam._daily.d0, r: exam._daily.r } : null;
  const series = [];
  for (const c of ctx.champions) {
    const x = st.ledger.champions[c.id];
    if (!x) continue;
    series.push(x);
    const al = align(mine, x);
    champs.push({ id: c.id, name: c.name, holdout: x.h, corr: al ? +corr(al[0], al[1]).toFixed(3) : null });
  }
  const before = series.length ? portfolio(series) : null, after = series.length && mine ? portfolio([...series, mine]) : null;
  const la = st.ledger.assets[g.pair] || {};
  const pkg = {
    key: e.k, created: new Date().toISOString(), verdict: vd, description: G.describe(g), genome: g, tradable_now: G.tradable(g),
    note: G.tradable(g) ? 'правило с двойником в боте: можно торговать после решения владельца' : 'новая логика или фильтр без двойника в боте: для торговли нужен код в боте и решение владельца',
    hypothesis: { op: rec.op, group: rec.grp, parent: rec.parent, diagnosis: rec.diagnosis || null, lineage: lineage(e.k, mem) },
    data: { pair: g.pair, version: la.version, span: la.span, quality: la.quality, epochs: proto.epochs, engine: 'screener/engine.js', lab: 'screener/auto ' + (process.env.GITHUB_SHA || 'local') },
    discovery: { r0: rec.r0, r1: rec.r1, v: rec.v, tv: rec.tv, stress: rec.stress, neighbors: rec.neighbors, dsr: rec.dsr, pbo: la.pbo || null },
    holdout: { window: exam.window, metrics: exam.h, p_null: exam.p_null, nulls: exam.nulls, null_median_sharpe: exam.null_median_sharpe, p_trades: exam.p_trades,
      boot: exam.boot, stress: exam.stress, ruin: exam.ruin, months: exam.months, years: exam.years, curve: exam.curve, trades: exam.trades },
    champions: { each: champs, portfolio_before: before, portfolio_with_candidate: after },
    gates: gates(exam, rec, vd, proto),
    looks_total: st.ledger.looks,
  };
  fs.mkdirSync(path.join(dir, 'evidence'), { recursive: true });
  fs.writeFileSync(path.join(dir, 'evidence', `${e.k}.json`), JSON.stringify(pkg));
  const md = [`# ${vd.label}: ${g.pair.split('/')[0]} ${g.tf}`, '', `**Правила:** ${G.describe(g)}`, '',
    `Ключ \`${e.k}\`, цикл ${rec.cycle}, способ: ${rec.op} (${rec.grp})${rec.parent ? `, родитель \`${rec.parent}\`` : ''}. ${pkg.note}.`, '',
    `## Хвост истории (${exam.window[0]} – ${exam.window[1]}, поиск его не видел)`, '',
    `Сделок ${exam.h.trades} (${num(exam.h.tpm, 1)} в месяц), доход ${pct(exam.h.net)}, PF ${num(exam.h.pf)}, худшая просадка ${pct(exam.h.dd)}, ` +
    `шанс везения ${exam.p_null} на ${exam.nulls} «пустых» историях, доходность в год ${num(exam.boot.mean, 1)} % (95 %: ${num(exam.boot.lo, 1)} … ${num(exam.boot.hi, 1)} %).`, '',
    `По годам: ${Object.entries(exam.years).map(([y, v]) => `${y} ${pct(v)}`).join(', ')}.`, '',
    `С издержками ×2 и проскальзыванием ×3: ${pct(exam.stress.net)}. Шанс просадки 50 % за год: 1x ${exam.ruin.x1.p}, 3x ${exam.ruin.x3.p}, 7x ${exam.ruin.x7.p}.`, '',
    '## Проверки', '', '| Проверка | Значение | Нужно | |', '|---|---|---|---|',
    ...pkg.gates.map((x) => `| ${x.gate} | ${x.value ?? '—'} | ${x.need} | ${x.pass ? '✓' : '✗'} |`), '',
    '## Поиск (T и V)', '', `T: сделок ${rec.r1.trades}, доход ${pct(rec.r1.net)}, PF ${num(rec.r1.pf)}, просадка ${pct(rec.r1.dd)}; V: сделок ${rec.v.trades}, доход ${pct(rec.v.net)}, PF ${num(rec.v.pf)}.`, '',
    '## Рядом с чемпионами демо', '', champs.length ? '| Стратегия | Хвост: доход | PF | Корреляция по дням |\n|---|---|---|---|\n' +
      champs.map((c) => `| ${c.name} | ${pct(c.holdout && c.holdout.net)} | ${num(c.holdout && c.holdout.pf)} | ${num(c.corr)} |`).join('\n') : '_нет данных чемпионов_', '',
    before && after ? `Портфель чемпионов поровну: Шарп ${before.sharpe}, просадка ${before.dd} %; с кандидатом: Шарп ${after.sharpe}, просадка ${after.dd} %.` : '', ''];
  fs.writeFileSync(path.join(dir, 'evidence', `${e.k}.md`), md.join('\n'));
  return pkg;
}

function write(dir, ctx) {
  const { proto, st, cycleRow } = ctx;
  fs.mkdirSync(dir, { recursive: true });
  const pkgs = ctx.newEvidence.map((x) => evidence(dir, x, ctx));
  const cyc = st.ledger.cycles;
  const tot = cyc.reduce((a, c) => ({ evals: a.evals + c.evaluated, r1: a.r1 + c.r1, r2: a.r2 + c.r2, hold: a.hold + c.holdout, pass: a.pass + c.holdout_pass, cpu: a.cpu + c.cpu_s }), { evals: 0, r1: 0, r2: 0, hold: 0, pass: 0, cpu: 0 });
  const eff = { per1000: { r1: +(tot.r1 / Math.max(1, tot.evals) * 1000).toFixed(2), r2: +(tot.r2 / Math.max(1, tot.evals) * 1000).toFixed(3), holdout_pass: +(tot.pass / Math.max(1, tot.evals) * 1000).toFixed(4) },
    perCpuHour: { evals: Math.round(tot.evals / Math.max(1e-9, tot.cpu / 3600)), r2: +(tot.r2 / Math.max(1e-9, tot.cpu / 3600)).toFixed(2) } };
  const assets = Object.entries(st.ledger.assets);
  const levels = { very_strong: 0, strong: 0, candidate: 0, fail: 0 };
  for (const h of st.holdout) levels[h.verdict.level] = (levels[h.verdict.level] || 0) + 1;
  const summary = {
    updated: new Date().toISOString(), cycle: st.learner.cycle, protocol: 'research/auto/protocol.json',
    totals: { ...tot, cycles: cyc.length, assets_ok: assets.filter(([, a]) => a.quality_ok && a.discOk).length, assets_bad: assets.filter(([, a]) => a.quality_ok === false || a.missing).length,
      looks: st.ledger.looks, bonferroni_now: 0.05 / Math.max(1, st.ledger.looks + 1), levels },
    efficiency: eff,
    learner: { weight: st.learner.weight, history: st.learner.history.slice(-60), genes: topGenes(st.learner),
      ops: Object.entries(st.learner.ops).map(([op, p]) => ({ op, mean: +pm(p).toFixed(4), n: p[2] })).sort((a, b) => b.mean - a.mean),
      diags: Object.entries(st.learner.diags).map(([d, p]) => ({ d, helped: +pm(p).toFixed(3), n: p[2] })),
      comps: Object.entries(st.learner.comps).map(([c, p]) => ({ c, useful: +pm(p).toFixed(3), n: p[2] })).sort((a, b) => b.n - a.n).slice(0, 30),
      yields: st.learner.yields.slice(-30) },
    cycles: cyc.slice(-60),
    holdout: st.holdout.slice().sort((a, b) => ['very_strong', 'strong', 'candidate', 'fail'].indexOf(a.verdict.level) - ['very_strong', 'strong', 'candidate', 'fail'].indexOf(b.verdict.level) || b.cycle - a.cycle)
      .slice(0, 200).map((h) => ({ k: h.k, pair: h.pair, tf: h.g.tf, kind: h.g.kind, desc: G.describe(h.g), level: h.verdict.level, label: h.verdict.label, why: h.verdict.why, cycle: h.cycle,
        trades: h.h && h.h.trades, net: h.h && h.h.net, pf: h.h && h.h.pf, dd: h.h && h.h.dd, tpm: h.h && h.h.tpm, p_null: h.p_null, evidence: h.verdict.level !== 'fail' ? `research/auto/evidence/${h.k}.json` : null })),
    forward: st.forward.map((f) => ({ k: f.k, pair: f.g.pair, tf: f.g.tf, desc: G.describe(f.g), level: f.level, freeze: new Date(f.freeze).toISOString().slice(0, 10), last: f.last || null })),
    patterns: assets.flatMap(([pair, a]) => (a.patterns || []).slice(0, 3).map((p) => ({ pair, ...p }))).sort((a, b) => Math.abs(b.t) - Math.abs(a.t)).slice(0, 30),
    data: assets.map(([pair, a]) => ({ pair, ok: !!a.quality_ok, disc_days: a.disc_days, why: a.quality && a.quality.why, missing: !!a.missing, trials: a.trials ? a.trials.n : 0, pbo: a.pbo ? a.pbo.pbo : null })).sort((a, b) => b.trials - a.trials),
  };
  fs.writeFileSync(path.join(dir, 'summary.json'), JSON.stringify(summary));
  const tg = summary.learner.genes;
  const best = (c, n = 4) => (tg[c] || []).filter((x) => x.n >= 20).slice(0, n).map((x) => `${x.v} (${(x.mean * 100).toFixed(1)} %, ${x.n})`).join(', ') || '—';
  const md = [
    '# Автолаб — автономная исследовательская лаборатория', '',
    `_Обновлено ${summary.updated.slice(0, 16).replace('T', ' ')} UTC, цикл ${summary.cycle}. Протокол: \`research/auto/protocol.json\`. Только исследование: ничего отсюда не торгует без решения владельца._`, '',
    '## Итог', '',
    `- Циклов ${summary.totals.cycles}, экспериментов ${tot.evals}, прошли T (R1) ${tot.r1}, прошли V (R2) ${tot.r2}.`,
    `- Проверок на запечатанном хвосте ${st.ledger.looks}; сейчас для «очень сильной» нужен шанс везения ≤ ${summary.totals.bonferroni_now.toExponential(1)}.`,
    `- Вердикты хвоста: очень сильных ${levels.very_strong}, сильных ${levels.strong}, кандидатов ${levels.candidate}, не прошли ${levels.fail}.`,
    `- Вперёд (после заморозки) ведётся ${st.forward.length} стратегий; «подтверждена» — только по сделкам после заморозки.`,
    `- На 1000 экспериментов: R1 ${eff.per1000.r1}, R2 ${eff.per1000.r2}, хвост пройден ${eff.per1000.holdout_pass}. На час процессора: ${eff.perCpuHour.evals} экспериментов, R2 ${eff.perCpuHour.r2}.`, '',
    '## Этот цикл', '',
    `Запланировано ${cycleRow.planned}, проверено ${cycleRow.evaluated} (активов ${cycleRow.assets} из ${cycleRow.assets_planned}), R1 ${cycleRow.r1}, R2 ${cycleRow.r2}, на хвосте ${cycleRow.holdout}. ` +
    `Процессор ${Math.round(cycleRow.cpu_s / 60)} мин.`, '',
    '| Группа | Экспериментов | Прошли T | Прошли V |', '|---|---|---|---|',
    ...Object.entries(cycleRow.groups).filter(([, x]) => x.n).map(([k, x]) => `| ${{ control: 'контроль (слепой поиск)', explore: 'свободный поиск', guided: 'по учителю', transfer: 'перенос на другие активы', corrective: 'исправление ошибок', ablate: 'удаление частей' }[k]} | ${x.n} | ${x.r1} | ${x.r2} |`), '',
    `**Учитель:** вес ${num(cycleRow.learner.weight)}, его эксперименты лучше слепого контроля в ${cycleRow.learner.lift == null ? '—' : num(cycleRow.learner.lift)} раза (окно ${proto.search.learner_weight.window_cycles} циклов), решение: ${{ up: 'вес увеличен', down: 'вес уменьшен', keep: 'вес без изменений' }[cycleRow.learner.decision]}.`, '',
    '## Чему научился', '',
    `- Таймфреймы: ${best('tf')}.`, `- Правила: ${best('rule')}.`, `- Условия новых логик: ${best('prim', 6)}.`, `- Выходы: ${best('exit')}; стоп: ${best('risk.sl')}; цель: ${best('risk.tp')}.`,
    `- Способы поиска: ${summary.learner.ops.filter((x) => x.n >= 20).slice(0, 6).map((x) => `${x.op} ${(x.mean * 100).toFixed(1)} %`).join(', ') || '—'}.`,
    `- Разбор ошибок → исправление помогло на V: ${summary.learner.diags.filter((x) => x.n).map((x) => `${x.d} ${Math.round(x.helped * 100)} % (${x.n})`).join(', ') || '—'}.`, '',
    '## Хвост истории: последние вердикты', '',
    summary.holdout.length ? '| Актив | ТФ | Логика | Вердикт | Сделок | Доход | PF | Просадка | Шанс везения |\n|---|---|---|---|---|---|---|---|---|\n' +
      summary.holdout.slice(0, 25).map((h) => `| ${h.pair.split('/')[0]} | ${h.tf} | ${h.desc.slice(0, 90)} | ${h.label} | ${h.trades ?? '—'} | ${pct(h.net)} | ${num(h.pf)} | ${pct(h.dd)} | ${h.p_null ?? '—'} |`).join('\n') : '_пока ни одна стратегия не дошла до хвоста_', '',
    '## Закономерности активов (подсказки учителю, найдены на T)', '',
    summary.patterns.length ? summary.patterns.slice(0, 10).map((p) => `- ${p.pair.split('/')[0]} ${p.tf}: ${p.cond.p} — средний ход за 12 свечей ${pct(p.move_pct)}, событий ${p.events}`).join('\n') : '—', '',
    pkgs.length ? `Новые пакеты доказательств: ${pkgs.map((p) => `\`evidence/${p.key}.md\``).join(', ')}.` : '', '',
  ];
  fs.writeFileSync(path.join(dir, 'REPORT.md'), md.join('\n'));
}

module.exports = { write, evidence, topGenes, portfolio, corr, align };

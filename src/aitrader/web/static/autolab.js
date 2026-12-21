"use strict";
// «Автолаб» в пульте (владелец, 07.12.2026, патч «AUTONOMOUS RESEARCH & SELF-LEARNING ENGINE»; docs/AUTOLAB.md).
// Отчёты GitHub Actions обновляются после каждого цикла без перезапуска бота.
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/";
  const X = {sum: null, bench: null, replay: null, err: "", at: 0, sig: ""};
  const p1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), 1) + " %";
  const coin = (pair) => String(pair || "").split("/")[0];
  const LV = {very_strong: ["✓✓ очень сильная", "good"], strong: ["✓ сильная", "good"], candidate: ["кандидат", "warn"], fail: ["не прошла", ""]};
  const PORTFOLIO = {qualified: ["Вклад подтверждён", "good"], correlated: ["Высокая корреляция", "warn"],
    weak_contribution: ["Слабый вклад", "warn"], unavailable: ["Мало данных", ""]};
  const GRP = {control: "контроль (слепой поиск)", explore: "свободный поиск", guided: "по учителю", transfer: "перенос на другие активы",
    replay: "повторный экзамен", corrective: "исправление ошибок", ablate: "удаление частей"};

  async function get(path) {
    const r = await fetch(RAW + path + "?t=" + Math.floor(Date.now() / 300000), {cache: "no-store"});
    if (!r.ok) throw new Error(`${path} → ${r.status}`);
    return r.json();
  }
  async function load() {
    if (!(onTab("lab") || onTab("overview") || onTab("home"))) return;
    if (Date.now() - X.at < (X.err ? 30 * 1000 : 5 * 60e3)) return;
    X.at = Date.now();
    const [s, b, r] = await Promise.allSettled([
      get("research/auto/summary.json"), X.bench || get("screener/auto/bench-results.json"),
      X.replay || get("research/auto/replay-2026-12-11/summary.json"),
    ]);
    if (s.status === "fulfilled" && s.value?.totals && s.value?.learner && Number.isFinite(Date.parse(s.value.updated))) { X.sum = s.value; X.err = ""; } else X.err = s.status === "rejected" ? s.reason.message : "Неполный отчёт Автолаба";
    if (b.status === "fulfilled" && b.value?.markets && Array.isArray(b.value?.pairs)) X.bench = b.value;
    if (r.status === "fulfilled") X.replay = r.value;
    X.sig = "";
    render();
    safe(renderHeader);
  }

  function badge() {
    if (!X.sum) return X.err ? ["warn", "Автолаб: отчёт недоступен"] : ["", "Автолаб"];
    const late = Date.now() - Date.parse(X.sum.updated) > 3 * 3600e3;
    return [late || X.err ? "warn" : "good", late ? "Автолаб: отчёт задержан" : `Автолаб · цикл ${X.sum.cycle}`];
  }

  function overview(d) {
    const t = d.totals, lv = t.levels || {};
    const blind = d.blindAudit;
    const forward = d.forward || [];
    return `<div class="kv2">
      <div><span>Циклы и гипотезы</span><b class="num">${t.cycles} / ${nf(t.evals, 0)}</b><span class="num">Последний цикл ${d.cycle} · ${new Date(d.updated).toLocaleString("ru-RU", {timeZone: "Europe/Oslo"})}</span></div>
      <div><span>Запечатанный хвост</span><b class="num">${lv.strong || 0} сильных · ${lv.very_strong || 0} очень сильных</b><span class="num">${t.looks} экзаменов · с вкладом в портфель ${d.portfolioQualifiedStrong ?? "—"}</span></div>
      <div><span>Форвард</span><b class="num">${forward.filter((f) => f.last?.validated).length} подтверждено</b><span class="num">${forward.length} стратегий после заморозки</span></div>
      <div><span>Учитель против слепого поиска на хвосте</span><b>${blind?.proven ? "Преимущество подтверждено" : "Преимущество пока не доказано"}</b><span class="num">Парных экзаменов ${blind?.pairs ?? "—"}</span></div>
    </div>${X.err ? '<p class="dim">Показан последний доступный отчёт</p>' : ""}`;
  }

  function holdoutRows(list) {
    return list.map((h) => `<tr class="click" data-k="${esc(h.k)}" data-ev="${h.evidence ? 1 : 0}">
      <td><b>${esc(coin(h.pair))}</b> <span class="dim">${esc(h.tf)}</span></td><td>${esc(h.desc)}</td>
      <td>${pill(...(LV[h.level] || [h.level, ""]))}</td><td class="r num">${h.trades ?? "—"}</td><td class="r num">${h.tpm == null ? "—" : nf(h.tpm, 1)}</td>
      <td class="r num ${cls(h.net)}"><b>${p1(h.net)}</b></td><td class="r num">${nf(h.pf, 2)}</td><td class="r num">${nf(h.dd, 1)} %</td>
      <td class="r num">${h.p_null ?? "—"}</td><td>${h.portfolio ? pill(...(PORTFOLIO[h.portfolio] || ["—", ""])) : "—"}</td><td class="dim">${esc((h.why || []).slice(0, 2).join(", "))}</td></tr>`).join("");
  }

  function lab(d) {
    const last = (d.cycles || []).slice(-1)[0] || {groups: {}};
    const g = d.learner.genes || {};
    const best = (c, n) => (g[c] || []).filter((x) => x.n >= 20).slice(0, n).map((x) => `${esc(x.v)} <span class="dim">${nf(x.mean * 100, 1)} % · ${x.n}</span>`).join(", ") || "—";
    const bench = X.bench?.markets?.real ? (() => {
      const {real: r, null: n} = X.bench.markets;
      const strong = (v) => v.strong + v.veryStrong;
      const row = (name, a, b) => `<tr><td>${name}</td><td class="r num">${a}</td><td class="r num">${b}</td></tr>`;
      return `<details class="more"><summary>Сравнение версий · ${X.bench.pairs.length} рынков Bybit</summary>
        <div class="scroll"><table><thead><tr><th>Показатель</th><th class="r">Старая</th><th class="r">Новая</th></tr></thead><tbody>
        ${row("Экспериментов", nf(r.old.tests, 0), nf(r.new.tests, 0))}
        ${row("Время CPU, с", nf(r.old.cpu_s), nf(r.new.cpu_s))}
        ${row("Экзаменов хвоста", r.old.looks, r.new.looks)}
        ${row("Сильных и очень сильных", strong(r.old), strong(r.new))}
        ${row("Сильных на 1000 экспериментов", r.old.strongPer1000, r.new.strongPer1000)}
        ${row("Сильных на час CPU", r.old.strongPerCpuHour, r.new.strongPerCpuHour)}
        ${row("На хвосте с PF ≥ 1,3 и 15–40 сделками в месяц", r.old.target, r.new.target)}
        ${n ? row("Ложных сильных на случайных историях", strong(n.old), strong(n.new)) : ""}
        </tbody></table></div></details>`;
    })() : "";
    const replay = X.replay;
    const experiment = replay ? `<section class="box" style="margin:16px 0">
      <h3>Повторный экзамен чемпионов</h3>
      <p>${replay.reserves} резервных и ${replay.incumbents} действующих конфигураций. ${replay.evaluated} проверенных правил и вариантов.</p>
      <p><b>${esc(replay.winner.name)}</b> · PF ${nf(replay.winner.parentPF)} → ${nf(replay.winner.pf)} · просадка ${nf(replay.winner.parentDD, 1)}% → ${nf(replay.winner.dd, 1)}% · ${nf(replay.winner.tpm, 1)} сделки в месяц на валидации.</p>
    </section>` : "";
    return `${overview(d)}
      <h2 style="margin:14px 0 4px">Последний цикл <span class="sub">${nf(last.evaluated ?? 0, 0)} проверено · ${last.r2 ?? 0} прошли валидацию · ${last.holdout ?? 0} экзаменов хвоста</span></h2>
      ${experiment}
      <details class="more"><summary>Разбивка поиска и обучение</summary>
      <table><thead><tr><th>Группа</th><th class="r">Экспериментов</th><th class="r">Прошли поиск</th><th class="r">Прошли проверку</th></tr></thead><tbody>
      ${Object.entries(last.groups || {}).filter(([, x]) => x.n).map(([k, x]) => `<tr><td>${GRP[k] || k}</td><td class="r num">${x.n}</td><td class="r num">${x.r1}</td><td class="r num">${x.r2}</td></tr>`).join("")}</tbody></table>
      <h2 style="margin:14px 0 4px">Чему научился <span class="sub">доля прошедших ступени · сколько проверено</span></h2>
      <div class="dim" style="line-height:1.7">Таймфреймы: ${best("tf", 5)}<br>Правила: ${best("rule", 5)}<br>Условия новых логик: ${best("prim", 6)}<br>
        Выходы: ${best("exit", 4)}<br>Стоп: ${best("risk.sl", 3)} · Цель: ${best("risk.tp", 3)}<br>
        Способы поиска: ${(d.learner.ops || []).filter((x) => x.n >= 20).slice(0, 6).map((x) => `${esc(x.op)} <span class="dim">${nf(x.mean * 100, 1)} %</span>`).join(", ") || "—"}<br>
        Исправления ошибок, помогли на проверке: ${(d.learner.diags || []).filter((x) => x.n).map((x) => `${esc(x.d)} ${Math.round(x.helped * 100)} % (${x.n})`).join(", ") || "—"}</div></details>
      <details class="more"><summary>Вердикты запечатанного хвоста · ${d.totals.looks}</summary>
      <div class="scroll" style="max-height:520px"><table><thead><tr><th>Актив</th><th>Логика</th><th>Вердикт</th><th class="r">Сделок</th><th class="r">В месяц</th>
        <th class="r">Доход</th><th class="r">PF</th><th class="r">Просадка</th><th class="r">Шанс везения</th><th>Портфель</th><th>Почему нет</th></tr></thead>
        <tbody>${holdoutRows(d.holdout || []) || `<tr><td colspan="11" class="empty">Пока ни одна стратегия не дошла до хвоста</td></tr>`}</tbody></table></div></details>
      ${(d.forward || []).length ? `<h2 style="margin:14px 0 4px">Вперёд после заморозки <span class="sub">единственная окончательная проверка</span></h2>
        <table><tbody>${d.forward.map((f) => `<tr><td><b>${esc(coin(f.pair))}</b> ${esc(f.tf)}</td><td>${esc(f.desc)}</td><td class="num">с ${esc(f.freeze)}</td>
        <td class="num">${f.last && f.last.f ? `${f.last.f.trades} сделок, ${p1(f.last.f.net)}` : "ждёт свечей"}</td></tr>`).join("")}</tbody></table>` : ""}
      ${bench}`;
  }

  function render() {
    const ov = $("#alOverview"), lb = $("#alLab");
    if (!ov && !lb) return;
    const d = X.sum;
    const sig = JSON.stringify([d?.updated, X.err, X.bench?.code, X.replay?.id]);
    if (sig === X.sig) return;
    X.sig = sig;
    if (!d) { const m = `<div class="empty">${X.err ? "Автолаб ещё не опубликовал отчёт" : "Загрузка…"}</div>`; if (ov) ov.innerHTML = m; if (lb) lb.innerHTML = m; return; }
    if (ov) ov.innerHTML = overview(d);
    if (lb) {
      lb.innerHTML = lab(d);
      lb.querySelectorAll("tr[data-k]").forEach((tr) => tr.onclick = () => tr.dataset.ev === "1" && openEvidence(tr.dataset.k));
    }
  }

  async function openEvidence(k) {
    closeDrawer();
    $("#dbody").innerHTML = `<div class="empty">Загружаю…</div>`;
    $("#drawer").classList.add("open", "wide"); $("#drawer").scrollTop = 0;
    let e;
    try { e = await get(`research/auto/evidence/${k}.json`); } catch (er) { $("#dbody").innerHTML = `<div class="neg">Ошибка: ${esc(er.message)}</div>`; return; }
    const h = e.holdout, m = h.metrics, c = e.champions || {};
    $("#dbody").innerHTML = `<h3>${esc(coin(e.genome.pair))} ${esc(e.genome.tf)} · ${pill(LV[e.verdict.level][0], LV[e.verdict.level][1])}</h3>
      <div style="margin:4px 0 10px">${esc(e.description)}</div><div class="dim">${esc(e.note)}. Ключ ${esc(e.key)}; способ: ${esc(e.hypothesis.op)}.</div>
      <div class="kv2" style="margin-top:10px">
        <div><span>Хвост ${esc(h.window[0])} → ${esc(h.window[1])}</span><b class="num ${cls(m.net)}">${p1(m.net)}</b><span class="num">сделок ${m.trades} (${nf(m.tpm, 1)} в месяц), PF ${nf(m.pf, 2)}</span></div>
        <div><span>Худшая просадка</span><b class="num">${nf(m.dd, 1)} %</b><span class="num">шанс просадки 50 % за год: 1x ${h.ruin.x1.p}, 7x ${h.ruin.x7.p}</span></div>
        <div><span>Шанс везения</span><b class="num">${h.p_null}</b><span class="num">на ${h.nulls} «пустых» историях</span></div>
        <div><span>Доходность в год (95 %)</span><b class="num">${nf(h.boot.mean, 1)} %</b><span class="num">${nf(h.boot.lo, 1)} … ${nf(h.boot.hi, 1)} %</span></div>
      </div>
      <h2 style="margin:12px 0 4px">Проверки</h2><table><tbody>${e.gates.map((g) => `<tr><td>${esc(g.gate)}</td><td class="num">${esc(String(g.value ?? "—"))}</td><td class="dim">${esc(g.need)}</td><td>${g.pass ? pill("✓", "good") : pill("✗", "crit")}</td></tr>`).join("")}</tbody></table>
      <h2 style="margin:12px 0 4px">По годам и месяцам</h2><div class="dim">${Object.entries(h.years).map(([y, v]) => `${y}: <span class="${cls(v)}">${p1(v)}</span>`).join(" · ")}<br>
        ${Object.entries(h.months).map(([y, v]) => `${y} <span class="${cls(v)}">${p1(v)}</span>`).join(" · ")}</div>
      <h2 style="margin:12px 0 4px">Счёт по дням <span class="sub">старт 1</span></h2><div id="alCurve" style="height:220px"></div>
      ${(c.each || []).length ? `<h2 style="margin:12px 0 4px">Рядом с чемпионами демо <span class="sub">тот же хвост</span></h2><table><thead><tr><th>Стратегия</th><th class="r">Доход</th><th class="r">PF</th><th class="r">Связь по дням</th></tr></thead><tbody>
        ${c.each.map((x) => `<tr><td>${esc(x.name)}</td><td class="r num ${cls(x.holdout && x.holdout.net)}">${p1(x.holdout && x.holdout.net)}</td><td class="r num">${nf(x.holdout && x.holdout.pf, 2)}</td><td class="r num">${nf(x.corr, 2)}</td></tr>`).join("")}</tbody></table>
        ${c.portfolio_before && c.portfolio_with_candidate ? `<div class="dim" style="margin-top:6px">Дневной PF ${nf(c.portfolio_before.pf)} → ${nf(c.portfolio_with_candidate.pf)} · просадка ${nf(c.portfolio_before.dd, 1)}% → ${nf(c.portfolio_with_candidate.dd, 1)}%</div>` : ""}` : ""}
      <h2 style="margin:12px 0 4px">Сделки хвоста <span class="sub">${h.trades.length}</span></h2><div class="scroll" style="max-height:360px"><table><tbody>
        ${h.trades.slice().reverse().map((t) => `<tr><td class="num">${new Date(t.et).toLocaleString("ru-RU")}</td><td>${pill(t.d > 0 ? "покупка" : "продажа", t.d > 0 ? "good" : "crit")}</td><td class="r num">${t.ep} → ${t.xp}</td><td class="dim">${esc(t.why)}</td><td class="r num ${cls(t.pct)}"><b>${p1(t.pct)}</b></td></tr>`).join("")}</tbody></table></div>`;
    const el = $("#alCurve"), pts = h.curve || [];
    if (el && pts.length) {
      const W = el.clientWidth || 700, H = 220, Lm = 48, T = 8, B = 20, ys = pts.map((p) => p[1]), lo = Math.min(...ys, 1), hi = Math.max(...ys, 1), sp = (hi - lo) || 1;
      const Xp = (i) => Lm + i / Math.max(1, pts.length - 1) * (W - Lm - 8), Yp = (y) => T + (hi - y) / sp * (H - T - B);
      el.innerHTML = `<svg width="${W}" height="${H}"><line x1="${Lm}" x2="${W - 8}" y1="${Yp(1)}" y2="${Yp(1)}" stroke="#383835"/>
        ${[lo, hi].map((y) => `<text x="${Lm - 6}" y="${Yp(y) + 4}" text-anchor="end">${nf(y, 2)}</text>`).join("")}
        <path d="${pts.map((p, i) => `${i ? "L" : "M"}${Xp(i).toFixed(1)},${Yp(p[1]).toFixed(1)}`).join("")}" fill="none" stroke="#3987e5" stroke-width="1.7"/></svg>`;
    }
  }

  window.Autolab = {load, render, badge};
  load();
})();

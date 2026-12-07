"use strict";
// «Автолаб» в пульте (владелец, 07.12.2026, патч «AUTONOMOUS RESEARCH & SELF-LEARNING ENGINE»; docs/AUTOLAB.md).
// Только просмотр: ничего здесь не торгует. Данные — отчёты лаборатории прямо из репозитория, обновляются каждым циклом
// без перезапуска бота: research/auto/summary.json, research/auto/evidence/<ключ>.json, research/auto/bench/result.json.
// Подключается из classic.js и сама встаёт рядом с «Классикой» (control.html/control.js не трогаются: они в открытом PR ChatGPT).
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/";
  const X = {sum: null, bench: null, err: "", at: 0, sig: ""};
  const p1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), 1) + " %";
  const coin = (pair) => String(pair || "").split("/")[0];
  const LV = {very_strong: ["✓✓ очень сильная", "good"], strong: ["✓ сильная", "good"], candidate: ["кандидат", "warn"], fail: ["не прошла", ""]};
  const GRP = {control: "контроль (слепой поиск)", explore: "свободный поиск", guided: "по учителю", transfer: "перенос на другие активы",
    corrective: "исправление ошибок", ablate: "удаление частей"};

  async function get(path) {
    const r = await fetch(RAW + path + "?t=" + Math.floor(Date.now() / 300000), {cache: "no-store"});
    if (!r.ok) throw new Error(`${path} → ${r.status}`);
    return r.json();
  }
  async function load(force) {
    if (!force && !["lab", "overview"].includes(S.tab)) return;
    if (!force && Date.now() - X.at < 5 * 60e3 && X.sum) return render();
    X.at = Date.now();
    const [s, b] = await Promise.allSettled([get("research/auto/summary.json"), get("research/auto/bench/result.json")]);
    if (s.status === "fulfilled") { X.sum = s.value; X.err = ""; } else X.err = s.reason.message;
    if (b.status === "fulfilled") X.bench = b.value;
    X.sig = "";
    render();
  }

  function overview(d) {
    const t = d.totals, lv = t.levels || {};
    const last = (d.cycles || []).slice(-1)[0] || {};
    return `<div class="kv2">
      <div><span>Циклов / экспериментов</span><b class="num">${t.cycles} / ${nf(t.evals, 0)}</b><span class="num">последний цикл ${d.cycle}, ${new Date(d.updated).toLocaleString("ru-RU")}</span></div>
      <div><span>Прошли поиск (T) / проверку (V)</span><b class="num">${nf(t.r1, 0)} / ${nf(t.r2, 0)}</b><span class="num">на 1000 экспериментов: ${d.efficiency.per1000.r1} / ${d.efficiency.per1000.r2}</span></div>
      <div><span>Хвост истории (поиск его не видел)</span><b class="num">${lv.very_strong || 0} ✓✓ · ${lv.strong || 0} ✓ · ${lv.candidate || 0} канд.</b><span class="num">взглядов ${t.looks}, следующий нужен шанс везения ≤ ${(t.bonferroni_now || 0).toExponential(1)}</span></div>
      <div><span>Учитель</span><b class="num">вес ${nf(d.learner.weight, 2)}</b><span class="num">лучше слепого контроля в ${last.learner && last.learner.lift != null ? nf(last.learner.lift, 2) : "—"} раза</span></div>
    </div>`;
  }

  function holdoutRows(list) {
    return list.map((h) => `<tr class="click" data-k="${esc(h.k)}" data-ev="${h.evidence ? 1 : 0}">
      <td><b>${esc(coin(h.pair))}</b> <span class="dim">${esc(h.tf)}</span></td><td>${esc(h.desc)}</td>
      <td>${pill(LV[h.level][0], LV[h.level][1])}</td><td class="r num">${h.trades ?? "—"}</td><td class="r num">${nf(h.tpm, 1)}</td>
      <td class="r num ${cls(h.net)}"><b>${p1(h.net)}</b></td><td class="r num">${nf(h.pf, 2)}</td><td class="r num">${nf(h.dd, 1)} %</td>
      <td class="r num">${h.p_null ?? "—"}</td><td class="dim">${esc((h.why || []).slice(0, 2).join("; "))}</td></tr>`).join("");
  }

  function lab(d) {
    const last = (d.cycles || []).slice(-1)[0] || {groups: {}};
    const g = d.learner.genes || {};
    const best = (c, n) => (g[c] || []).filter((x) => x.n >= 20).slice(0, n).map((x) => `${esc(x.v)} <span class="dim">${nf(x.mean * 100, 1)} % · ${x.n}</span>`).join(", ") || "—";
    const bench = X.bench && X.bench.real ? (() => {
      const r = X.bench.real, n = X.bench.null;
      const row = (name, a, b) => `<tr><td>${name}</td><td class="r num">${a}</td><td class="r num">${b}</td></tr>`;
      return `<h2 style="margin:16px 0 4px">Старая и новая лаборатория <span class="sub">одни свечи, один бюджет, один экзамен хвоста</span></h2>
        <table><thead><tr><th></th><th class="r">Старая</th><th class="r">Автолаб</th></tr></thead><tbody>
        ${row("Экспериментов", nf(r.old.tests, 0), nf(r.new.tests, 0))}
        ${row("Сильных (✓ и ✓✓)", r.old.levels.strong + r.old.levels.very_strong, r.new.levels.strong + r.new.levels.very_strong)}
        ${row("Сильных на 1000 экспериментов", r.old.rates.strong_per_1000_tests, r.new.rates.strong_per_1000_tests)}
        ${row("Сильных на час процессора", r.old.rates.strong_per_cpu_hour, r.new.rates.strong_per_cpu_hour)}
        ${n ? row("«Сильных» на пустых историях (ложные)", n.old.levels.strong + n.old.levels.very_strong, n.new.levels.strong + n.new.levels.very_strong) : ""}
        </tbody></table>`;
    })() : "";
    return `<div class="dim" style="font-size:12.5px;line-height:1.55;margin-bottom:10px">
      Лаборатория сама решает, что искать: какие активы, таймфреймы, правила и новые сочетания условий. Каждый цикл идёт так:
      поиск на свечах до 25.05.2025 → проверка на отложенной части → разбор убыточных сделок и проверка исправлений →
      запечатанный хвост 01.06.2025–30.11.2026 (поиск и учитель его не видят, каждый взгляд считается) → вперёд после заморозки.
      Учитель учится только на поиске. 15 % каждого цикла ищутся вслепую для сравнения: если учитель не лучше, его вес падает.
      Подробно: docs/AUTOLAB.md. Ничего отсюда не торгует без решения владельца.</div>
      ${overview(d)}
      <h2 style="margin:14px 0 4px">Последний цикл <span class="sub">кто что нашёл</span></h2>
      <table><thead><tr><th>Группа</th><th class="r">Экспериментов</th><th class="r">Прошли поиск</th><th class="r">Прошли проверку</th></tr></thead><tbody>
      ${Object.entries(last.groups || {}).filter(([, x]) => x.n).map(([k, x]) => `<tr><td>${GRP[k] || k}</td><td class="r num">${x.n}</td><td class="r num">${x.r1}</td><td class="r num">${x.r2}</td></tr>`).join("")}</tbody></table>
      <h2 style="margin:14px 0 4px">Чему научился <span class="sub">доля прошедших ступени · сколько проверено</span></h2>
      <div class="dim" style="line-height:1.7">Таймфреймы: ${best("tf", 5)}<br>Правила: ${best("rule", 5)}<br>Условия новых логик: ${best("prim", 6)}<br>
        Выходы: ${best("exit", 4)}<br>Стоп: ${best("risk.sl", 3)} · Цель: ${best("risk.tp", 3)}<br>
        Способы поиска: ${(d.learner.ops || []).filter((x) => x.n >= 20).slice(0, 6).map((x) => `${esc(x.op)} <span class="dim">${nf(x.mean * 100, 1)} %</span>`).join(", ") || "—"}<br>
        Исправления ошибок, помогли на проверке: ${(d.learner.diags || []).filter((x) => x.n).map((x) => `${esc(x.d)} ${Math.round(x.helped * 100)} % (${x.n})`).join(", ") || "—"}</div>
      <h2 style="margin:14px 0 4px">Хвост истории <span class="sub">все вердикты; клик — пакет доказательств</span></h2>
      <div class="scroll" style="max-height:520px"><table><thead><tr><th>Актив</th><th>Логика</th><th>Вердикт</th><th class="r">Сделок</th><th class="r">В месяц</th>
        <th class="r">Доход</th><th class="r">PF</th><th class="r">Просадка</th><th class="r">Шанс везения</th><th>Почему нет</th></tr></thead>
        <tbody>${holdoutRows(d.holdout || []) || `<tr><td colspan="10" class="empty">Пока ни одна стратегия не дошла до хвоста</td></tr>`}</tbody></table></div>
      ${(d.forward || []).length ? `<h2 style="margin:14px 0 4px">Вперёд после заморозки <span class="sub">единственная окончательная проверка</span></h2>
        <table><tbody>${d.forward.map((f) => `<tr><td><b>${esc(coin(f.pair))}</b> ${esc(f.tf)}</td><td>${esc(f.desc)}</td><td class="num">с ${esc(f.freeze)}</td>
        <td class="num">${f.last && f.last.f ? `${f.last.f.trades} сделок, ${p1(f.last.f.net)}` : "ждёт свечей"}</td></tr>`).join("")}</tbody></table>` : ""}
      ${bench}
      ${(d.patterns || []).length ? `<h2 style="margin:14px 0 4px">Закономерности активов <span class="sub">подсказки учителю, найдены только на поиске</span></h2>
        <div class="dim" style="line-height:1.6">${d.patterns.slice(0, 10).map((p) => `${esc(coin(p.pair))} ${esc(p.tf)}: ${esc(p.cond.p)} — ход за 12 свечей ${p1(p.move_pct)}, событий ${p.events}`).join("<br>")}</div>` : ""}`;
  }

  function render() {
    const ov = $("#alOverview"), lb = $("#alLab");
    if (!ov && !lb) return;
    const d = X.sum;
    const sig = JSON.stringify([d && d.updated, X.err, X.bench && X.bench.run]);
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
        ${c.portfolio_before && c.portfolio_with_candidate ? `<div class="dim" style="margin-top:6px">Портфель чемпионов поровну: Шарп ${c.portfolio_before.sharpe}, просадка ${c.portfolio_before.dd} %; с кандидатом: Шарп ${c.portfolio_with_candidate.sharpe}, просадка ${c.portfolio_with_candidate.dd} %.</div>` : ""}` : ""}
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

  function mount() {
    const ov = $("#clOverview")?.closest("section"), lb = $("#clLab")?.closest("section");
    if (ov && !$("#alOverview")) ov.insertAdjacentHTML("beforebegin", `<section class="card c12" data-tab="overview">
      <h2>Автолаб · автономный поиск <span class="sub">сам ищет, учится и проверяет; ничего не торгует без решения владельца</span></h2>
      <div id="alOverview"><div class="empty">Загрузка…</div></div></section>`);
    if (lb && !$("#alLab")) lb.insertAdjacentHTML("beforebegin", `<section class="card c12" data-tab="lab">
      <h2>Автолаб · автономная лаборатория <span class="sub">цикл каждые 2 часа: поиск → проверка → разбор ошибок → запечатанный хвост → вперёд</span></h2>
      <div id="alLab"><div class="empty">Загрузка…</div></div></section>`);
    const C = window.Classic;
    if (C && !C.__autolab) {
      const Ld = C.load, Rd = C.render;
      C.load = async function (force) { const r = await Ld(force); load(force).catch(() => {}); return r; };
      C.render = function () { Rd(); try { render(); } catch (e) { console.warn("Autolab", e); } };
      C.__autolab = true;
    }
    if (["lab", "overview"].includes(S.tab)) load(true).catch(() => {});
  }

  window.Autolab = {load, render, openEvidence};
  mount();
})();

"use strict";
// «Поиск v3» в пульте (владелец, 30.11.2026: «Делай весь патч и сразу деплой»; всё новое — видно в пульте, с подробностями).
// Данные: /api/search3 (статус, экзамен отбора, весь рынок, калибровка, прогон вперёд) и /api/search3/detail (кривая,
// монеты, сделки). Только просмотр: ничего здесь не торгует.
(() => {
  const X = {data: null, sig: "", grp: "all", tf: "all", onlyOk: false, q: "", sort: "t"};
  const GATES = {
    G1: ["Не везение", "Лучший результат поиска выше, чем у 95% таких же поисков в 200 мирах без закономерностей"],
    G2: ["Проверка", "120 дней, которых поиск не видел: t ≥ 2, плюс на сделку, плюс и при издержках ×1,5"],
    G3: ["SPA", "Тест Hansen SPA по всем 2 000 конфигурациям: p ≤ 0,05"],
    G4: ["Deflated Sharpe", "Sharpe с поправкой на 2 000 попыток ≥ 0,95"],
    G5: ["Широта", "≥ 20 монет, ни одна > 25% прибыли; плюс без лучшей группы монет и без лучшего месяца"],
    G6: ["Запечатано", "Последние 120 дней — плюс, и без лучшей группы монет, и без лучшего месяца"],
    G7: ["Старая история", "До 01.08.2023 (ни один поиск её не видел): ≥ 60 сделок и плюс"],
  };
  const STAGE = {open: "Открытые окна (23 × 21 день)", sealed: "Закрытые окна (последние 3)", forward: "Прогон вперёд (с 01.12.2026)"};
  const GRP = {all: "все", main: "правило × фильтр × выход × окно", single: "одиночный фильтр", regime: "режим (ADX/BTC)", trend: "трендовый вход"};
  const RUN = {list: "список монет", fetch: "загружаю историю", panel: "собираю рынок", exam: "экзамен отбора", grid: "весь рынок", merge: "свожу отчёт", done: "готово"};
  const t2 = (v) => v == null || isNaN(v) ? "—" : nf(v, 2);
  const sgn = (v, d = 1) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), d);
  const pct = (bpCap) => bpCap == null ? "—" : sgn(bpCap / 100, 2) + "%";
  const day = (ms) => ms ? new Date(ms).toLocaleDateString("ru-RU", {day: "numeric", month: "short", year: "2-digit"}) : "—";
  const when = (ms) => new Date(ms).toLocaleString("ru-RU", {day: "2-digit", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit"});

  async function load(force) {
    if (!force && !["lab", "overview"].includes(S.tab)) return;
    try { X.data = await api("/api/search3"); } catch (e) { X.err = e.message; }
    render();
  }

  function statusLine(st, rep) {
    if (!st.run_id && !rep.created) return `<span class="dim">Первый прогон ещё не прислал данные.</span>`;
    const parts = [];
    const done = Object.keys(st.shards || {}).length;
    if (st.stage && st.stage !== "done") parts.push(`<b>Сейчас:</b> ${esc(RUN[st.stage] || st.stage)}${st.stage === "fetch" ? ` · частей истории ${done} из 16` : ""}${st.message ? " · " + esc(st.message) : ""}`);
    if ((st.listing || {}).coins) parts.push(`монет ${st.listing.coins} (снятых с торгов ${st.listing.closed || 0})`);
    if (st.updated) parts.push(`обновлено ${ago(st.updated)}`);
    if (rep.created) parts.push(`последний отчёт ${ago(rep.created)}`);
    return parts.join(" · ");
  }

  const gateCell = (g) => `<span class="checks">${Object.entries(GATES).map(([k, [n, why]]) => {
    const v = g ? g[k] : undefined;
    return `<span class="pill ${v === true ? "good" : v === false ? "crit" : ""}" title="${esc(k + " · " + n + ": " + why)}">${v === true ? "✓" : v === false ? "✗" : "·"} ${esc(n)}</span>`;
  }).join("")}</span>`;

  function verdictText(v) {
    if (!v) return `<span class="dim">считается</span>`;
    if (v.can_select === true) return `<b class="pos">умеет выбирать</b>`;
    if (v.can_select === false) return `<b class="neg">не умеет выбирать</b>`;
    return v.open ? `<b class="pos">прошёл открытые окна</b>, ждёт закрытых` : `<b class="neg">не прошёл открытые окна</b>`;
  }

  function render() {
    const d = X.data || {}, st = d.status || {}, rep = d.report || {};
    const sig = [rep.created, st.updated, X.grp, X.tf, X.onlyOk, X.q, X.sort, S.tab].join("|");
    if (sig === X.sig) return;
    X.sig = sig;
    const ex = rep.exam || {}, g = rep.grid || {}, ch = g.chosen || {}, vd = ex.verdict || {}, cal = g.calibration || {};
    const ov = $("#s3Overview");
    if (ov) {
      ov.innerHTML = rep.created ? `<div class="mission"><p>Текущий отбор «лучшая стратегия на монете» (S0): ${verdictText(vd.S0)}${(ex.stages || {}).open ? ` — на открытых окнах t ${t2(((ex.stages.open.S0 || {}).vs_base || {}).t)} против случайного выбора` : ""}.
        Весь рынок: ${ch.id || ch.chosen ? (g.confirmed ? `<b class="pos">найдена конфигурация, прошедшая все 7 проверок</b>` : `лучшая из 2 000 <b>не прошла</b> все проверки (t ${t2(ch.chosen_t)} при пороге везения ${t2((g.null || {}).q95_best_t)})`) : "считается"}.
        ${statusLine(st, rep)}</p><button class="btn" onclick="setTab('lab');scrollTo(0,0)">Открыть «Поиск v3» →</button></div>`
        : `<div class="box">${statusLine(st, rep)}<br>Экзамен отбора и поиск по всему рынку идут на GitHub; результат появится здесь сам.</div>`;
    }
    const el = $("#s3Lab");
    if (!el || S.tab !== "lab") return;
    if (!rep.created) {
      el.innerHTML = `<div class="box">${statusLine(st, rep)}<br>Сначала загружается история всех монет Bybit с даты запуска (включая снятые с торгов), затем
        экзамен отбора (сегодняшний отбор, повторённый каждые 21 день за ~1,5 года) и 2 000 конфигураций на всём рынке с 200 мирами без закономерностей. Всё придёт сюда.</div>`;
      return;
    }
    const cal20 = cal["20"] || cal[Object.keys(cal)[0]] || {};
    el.innerHTML = `
      <div class="dim" style="margin:-4px 0 10px">${statusLine(st, rep)} · протокол записан до первого прогона (<span class="mono">research/search3/protocol.json</span>)</div>
      <div class="kv2">
        <div title="Сегодняшний отбор, повторённый в прошлом"><span>S0 — текущий отбор</span><b>${verdictText(vd.S0)}</b></div>
        <div><span>S3 — одна конфигурация на группу монет</span><b>${verdictText(vd.S3)}</b></div>
        <div><span>Весь рынок: лучшая из 2 000</span><b class="${g.confirmed ? "pos" : ""}">${ch.chosen ? (g.confirmed ? "подтверждена" : "не подтверждена") : "считается"}</b></div>
        <div title="95% поисков в мирах без закономерностей дают t ниже этого"><span>Порог везения t / лучший t</span><b class="num">${t2((g.null || {}).q95_best_t)} / ${t2(ch.chosen_t)}</b></div>
        <div title="Доля миров с вживлённым преимуществом 20 bp на сделку, где вся цепочка проверок его подтвердила"><span>Мощность при +20 bp</span><b class="num">${cal20.power == null ? "—" : Math.round(cal20.power * 100) + "%"}</b></div>
      </div>
      <h2 style="margin:14px 0 6px">1 · Экзамен отбора <span class="sub">сегодняшний отбор, повторённый каждые 21 день: выбор на свечах до даты, торговля следующие 21 день · портфель как в боте</span></h2>
      ${examTable(ex)}
      <div id="s3Curve" style="height:230px;margin-top:10px"></div>
      <div class="conote">Кривые — накопленный результат портфеля в % капитала (каждая позиция 1/80 капитала, ≤ 80 позиций, одна на монету, издержки по ликвидности).
        «База» — случайная прошедшая проверки конфигурация на каждой монете (среднее 100 прогонов): если S0 не лучше базы, выбор «лучшей» ничего не добавляет.</div>
      <div class="toolbar" style="margin-top:8px"><button class="btn" data-det="s3-exam-S0">Сделки S0 →</button><button class="btn" data-det="s3-exam-S3">Сделки S3 →</button>
        ${(rep.details_ids || rep.detail_ids || []).includes("s3-fwd-S0") ? `<button class="btn" data-det="s3-fwd-S0">Прогон вперёд: сделки S0 →</button>` : ""}</div>
      <details class="more"><summary>Все даты экзамена (${(ex.windows || []).length})</summary>${windowsTable(ex)}</details>
      <h2 style="margin:18px 0 6px">2 · Весь рынок <span class="sub">2 000 конфигураций, каждая сразу на всех монетах · 200 миров без закономерностей · 7 проверок</span></h2>
      ${chosenBlock(g)}
      ${calTable(cal)}
      <h2 style="margin:14px 0 6px">Все 2 000 конфигураций <span class="sub">поиск — 08.2023 → −240 дней; проверка — 120 дней · клик по строке с «▸» — сделки на графиках</span></h2>
      <div class="toolbar">
        <span class="seg" id="s3G">${Object.keys(GRP).map((k) => `<button data-g="${k}" class="${X.grp === k ? "on" : ""}">${k === "all" ? "Все" : esc(GRP[k])}</button>`).join("")}</span>
        <span class="seg" id="s3T">${["all", "2h", "4h", "6h", "12h"].map((k) => `<button data-t="${k}" class="${X.tf === k ? "on" : ""}">${k === "all" ? "Все ТФ" : k}</button>`).join("")}</span>
        <label class="dim"><input type="checkbox" id="s3Ok" ${X.onlyOk ? "checked" : ""}> только ≥ 60 сделок и плюс</label>
        <input id="s3Q" class="search" placeholder="Поиск: правило, фильтр…" value="${esc(X.q)}" autocomplete="off">
      </div>
      <div class="scroll" style="max-height:520px"><table id="s3All"><thead><tr><th>Конфигурация</th><th class="r">Поиск: сделок</th><th class="r">в день</th><th class="r">bp/сделку</th><th class="r">t</th>
        <th class="r">Проверка: сделок</th><th class="r">bp/сделку</th><th class="r">t</th><th class="r">×1,5</th></tr></thead><tbody>${configRows(g, rep)}</tbody></table></div>
      ${forwardBlock(rep.forward || {})}
      <details class="more"><summary>Шаг 0 — какие данные есть на каждую дату</summary>${invTable(rep.inventory || [])}</details>
      <details class="more"><summary>Как читать «Поиск v3»</summary><div class="howto">
        <b>Экзамен отбора</b> отвечает на вопрос «умеет ли наш отбор выбирать прибыльное». Сегодняшняя процедура (10 правил, 2h–12h, 500 случайных наборов, семь проверок)
        повторена на прошлом: на каждую дату она видит только свечи до неё, выбирает лучшую на монете (S0) — и смотрим следующие 21 день. Сравнение — со случайной
        конфигурацией из прошедших те же проверки и с «не торговать». Последние 3 окна были закрыты до записи протокола. <b>Весь рынок</b>: одна конфигурация сразу на
        всех монетах даёт тысячи сделок вместо десятков, поэтому проверка на везение имеет силу. Весь поиск повторён в 200 мирах, где у цены нет закономерностей; калибровка
        показывает, какое преимущество проверка вообще способна увидеть. Ничего отсюда не торгует без решения владельца.</div></details>`;
    el.querySelectorAll("[data-det]").forEach((b) => b.onclick = () => openDetail(b.dataset.det, b.dataset.tf));
    el.querySelectorAll("#s3All tr[data-det]").forEach((tr) => tr.onclick = () => openDetail(tr.dataset.det, tr.dataset.tf));
    el.querySelectorAll("#s3G button").forEach((b) => b.onclick = () => { X.grp = b.dataset.g; render(); });
    el.querySelectorAll("#s3T button").forEach((b) => b.onclick = () => { X.tf = b.dataset.t; render(); });
    $("#s3Ok").onchange = (e) => { X.onlyOk = e.target.checked; render(); };
    const q = $("#s3Q");
    q.oninput = () => { X.q = q.value; clearTimeout(X.qt); X.qt = setTimeout(() => { render(); const n = $("#s3Q"); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }, 250); };
    curve($("#s3Curve"), ex.curve || {});
  }

  function examTable(ex) {
    const st = ex.stages || {};
    if (!Object.keys(st).length) return `<div class="box">Экзамен ещё считается.</div>`;
    const rows = [];
    for (const [k, o] of Object.entries(st)) {
      if (!o.opened) { rows.push(`<tr><td>${esc(STAGE[k] || k)}</td><td colspan="10" class="dim">${o.complete ? "закрыты до записи выбора — откроются при следующем прогоне" : "закрыты, пока последнее окно не закончится (01.12.2026)"}</td></tr>`); continue; }
      for (const r of ["S0", "S3"]) {
        const x = o[r] || {}, ci = x.bp_per_trade || [];
        rows.push(`<tr><td>${r === "S0" ? `<b>${esc(STAGE[k] || k)}</b><div class="dim">${o.n_days} дн.</div>` : ""}</td><td><b>${r}</b></td>
          <td class="r num ${cls(x.pnl_bp)}">${pct(x.pnl_bp)}</td><td class="r num ${cls(x.base_bp)}">${pct(x.base_bp)}</td>
          <td class="r num ${(x.vs_base || {}).t >= 2 ? "pos" : ""}">${t2((x.vs_base || {}).t)}</td><td class="r num ${(x.vs_cash || {}).t >= 2 ? "pos" : ""}">${t2((x.vs_cash || {}).t)}</td>
          <td class="r num ${cls(ci[0])}">${sgn(ci[0])} <span class="dim">(${sgn(ci[1])} … ${sgn(ci[2])})</span></td><td class="r num ${cls(x.bp_per_trade_stress)}">${sgn(x.bp_per_trade_stress)}</td>
          <td class="r num">${x.trades ?? "—"}</td><td class="r num">${x.entries_per_day ?? "—"}</td><td class="r num">${x.empty_days == null ? "—" : Math.round(x.empty_days * 100) + "%"}</td>
          <td class="r num" title="Минимальный эффект, который этот этап способен увидеть (80% мощности)">${x.mde_bp_trade == null ? "—" : "±" + nf(x.mde_bp_trade, 0)}</td></tr>`);
      }
    }
    return `<table><thead><tr><th>Этап</th><th>Отбор</th><th class="r">Итог, % капитала</th><th class="r">База</th><th class="r" title="Newey–West, разность дневных результатов">t против базы</th>
      <th class="r">t против «не торговать»</th><th class="r">bp на сделку (95%)</th><th class="r">×1,5 издержек</th><th class="r">Сделок</th><th class="r">Входов в день</th><th class="r">Дней без входов</th><th class="r">Видит от, bp</th></tr></thead>
      <tbody>${rows.join("")}</tbody></table>`;
  }

  function windowsTable(ex) {
    const ws = (ex.windows || []).slice().reverse();
    return `<div class="scroll" style="max-height:380px"><table><thead><tr><th>Дата отбора</th><th>Этап</th><th class="r">Монет допущено</th><th class="r">С выбором</th><th class="r">Прошли 7 проверок</th>
      <th class="r">S0, %</th><th class="r">База, %</th><th class="r">S3, %</th><th class="r">Входов S0</th><th>S3: выбранная конфигурация</th></tr></thead><tbody>${ws.map((w) => `<tr>
      <td class="num">${day(w.anchor)} → ${day(w.end)}${w.complete === false ? ` <span class="dim">идёт</span>` : ""}</td><td>${esc({open: "открытое", sealed: "закрытое", forward: "вперёд"}[w.stage] || w.stage)}</td>
      <td class="r num">${w.eligible}</td><td class="r num">${w.with_pick}</td><td class="r num">${w.passers}</td>
      <td class="r num ${cls(w.S0)}">${pct(w.S0)}</td><td class="r num ${cls(w.base)}">${pct(w.base)}</td><td class="r num ${cls(w.S3)}">${pct(w.S3)}</td><td class="r num">${w.entries ?? "—"}</td>
      <td class="dim" style="white-space:normal">${w.s3 ? esc(`${w.s3.strategy} ${w.s3.timeframe} · t ${t2(w.s3.t)} · монет ${w.s3_coins}`) : "—"}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function chosenBlock(g) {
    const c = g.chosen || {};
    if (!c.chosen) return `<div class="box">Сетка ещё считается (2 000 конфигураций × все монеты × 491 мир).</div>`;
    const v = c.validation || {}, s = c.search || {}, f = c.sealed || {}, e = c.external || {};
    return `<table><thead><tr><th>Выбрана на поиске</th><th class="r">Поиск</th><th class="r">Проверка</th><th class="r">Запечатано</th><th class="r">Старая история</th><th class="nosort">7 проверок</th><th>Итог</th></tr></thead>
      <tbody><tr class="${(g.detail_ids || []).includes(c.chosen) ? "click" : ""}" data-det="s3-${esc(c.chosen)}" data-tf="${esc(((g.configs || []).find((r) => r.id === c.chosen) || {}).tf || "4h")}">
        <td style="white-space:normal;max-width:320px"><b>${esc(c.label || c.chosen)}</b><div class="dim mono">${esc(c.chosen)} · SPA p ${t2((c.spa || {}).p)} · DSR ${t2(c.dsr)}</div></td>
        <td class="r num">${s.trades} сд. · <b class="${cls(s.bp_per_trade)}">${sgn(s.bp_per_trade)}</b> bp · t ${t2(s.t)}</td>
        <td class="r num">${v.trades} сд. · <b class="${cls(v.bp_per_trade)}">${sgn(v.bp_per_trade)}</b> bp · t ${t2(v.t)}<div class="dim">×1,5: ${sgn(v.bp_per_trade_stress)}</div></td>
        <td class="r num">${f.trades} сд. · <b class="${cls(f.pnl_bp)}">${pct(f.pnl_bp)}</b></td><td class="r num">${e.trades} сд. · <b class="${cls(e.pnl_bp)}">${pct(e.pnl_bp)}</b></td>
        <td>${gateCell(c.gates)}</td><td>${g.confirmed ? pill("подтверждена", "good") : pill("не подтверждена", "")}</td></tr></tbody></table>
      <div class="conote">bp — средний результат одной сделки после комиссий 5,5 bp × 2, проскальзывания по ликвидности и фандинга (1 bp = 0,01%). Входов в день на поиске: ${t2((c.entries_per_day || {}).search)}.</div>`;
  }

  function calTable(cal) {
    const ks = Object.keys(cal);
    if (!ks.length) return "";
    return `<h2 style="margin:14px 0 6px">Калибровка — что проверка способна увидеть <span class="sub">в мирах без закономерностей вживлено преимущество EMA 12/26 4h; доля миров, где вся цепочка проверок его подтвердила</span></h2>
      <table><thead><tr><th>Вживлено, bp чистыми</th><th class="r">Миров</th><th class="r">Подтверждено</th><th class="r">Мощность (95%)</th><th class="r">Прошли «не везение»</th><th class="r">Выбрана именно она</th><th class="r">Стратегия реально получила, bp</th></tr></thead>
      <tbody>${ks.map((k) => { const r = cal[k]; return `<tr><td><b>+${esc(k)}</b></td><td class="r num">${r.worlds}</td><td class="r num">${r.confirmed}</td>
        <td class="r num">${r.power == null ? "—" : Math.round(r.power * 100) + "%"} <span class="dim">(${Math.round((r.ci95 || [0])[0] * 100)}–${Math.round((r.ci95 || [0, 0])[1] * 100)}%)</span></td>
        <td class="r num">${r.g1 == null ? "—" : Math.round(r.g1 * 100) + "%"}</td><td class="r num">${r.chosen_is_planted == null ? "—" : Math.round(r.chosen_is_planted * 100) + "%"}</td>
        <td class="r num ${cls(r.realized_net_bp)}">${sgn(r.realized_net_bp)}</td></tr>`; }).join("")}</tbody></table>`;
  }

  function configRows(g, rep) {
    const det = new Set((g.detail_ids || []).map((x) => "s3-" + x));
    const q = X.q.trim().toLowerCase();
    const rows = (g.configs || []).filter((r) => (X.grp === "all" || r.group === X.grp) && (X.tf === "all" || r.tf === X.tf) && (!X.onlyOk || r.eligible) &&
      (!q || (r.label + " " + r.id).toLowerCase().includes(q)));
    rows.sort((a, b) => (b.search.t - a.search.t) || (b.search.bp - a.search.bp));
    if (!rows.length) return `<tr><td colspan="9" class="empty">Нет конфигураций под фильтр.</td></tr>`;
    void rep;
    return rows.slice(0, 600).map((r) => {
      const s = r.search || {}, v = r.validation || {}, has = det.has("s3-" + r.id);
      return `<tr class="${has ? "click" : ""}" ${has ? `data-det="s3-${esc(r.id)}" data-tf="${esc(r.tf)}"` : ""}>
        <td style="white-space:normal">${r.id === (g.chosen || {}).chosen ? pill("выбрана", "blue") + " " : ""}${r.id === g.planted_id ? pill("калибровка", "") + " " : ""}${esc(r.label)}${has ? ` <span class="dim">▸ сделки</span>` : ""}</td>
        <td class="r num">${s.n}</td><td class="r num">${t2(s.per_day)}</td><td class="r num ${cls(s.bp)}">${s.n ? sgn(s.bp) : "—"}</td><td class="r num">${s.n ? t2(s.t) : "—"}</td>
        <td class="r num">${v.n}</td><td class="r num ${cls(v.bp)}">${v.n ? sgn(v.bp) : "—"}</td><td class="r num">${v.n ? t2(v.t) : "—"}</td><td class="r num ${cls(v.stress_bp)}">${v.n ? sgn(v.stress_bp) : "—"}</td></tr>`;
    }).join("") + ((g.configs || []).length > 600 && rows.length > 600 ? `<tr><td colspan="9" class="dim">Показаны первые 600 из ${rows.length} — уточните фильтр.</td></tr>` : "");
  }

  function forwardBlock(fw) {
    const st = ((fw.exam || {}).stages || {}).forward, gr = fw.grid;
    return `<h2 style="margin:18px 0 6px">3 · Прогон вперёд <span class="sub">с ${day(fw.start)} · итог ${day(fw.evaluation)} · выборы каждой даты замораживаются и больше не пересчитываются</span></h2>
      <div class="kv2"><div><span>Замороженных дат</span><b class="num">${(fw.frozen || []).length}</b></div>
        <div><span>S0 вперёд</span><b class="num ${cls(st && st.S0 && st.S0.pnl_bp)}">${st && st.S0 ? pct(st.S0.pnl_bp) : "—"}</b><span class="num">${st && st.S0 ? `t против базы ${t2(st.S0.vs_base.t)} · ${st.S0.trades} сд.` : "ещё нет данных"}</span></div>
        <div><span>S3 вперёд</span><b class="num ${cls(st && st.S3 && st.S3.pnl_bp)}">${st && st.S3 ? pct(st.S3.pnl_bp) : "—"}</b></div>
        <div><span>Победитель сетки вперёд</span><b class="num ${cls(gr && gr.pnl_bp)}">${gr ? pct(gr.pnl_bp) : "—"}</b><span class="num">${gr ? `t ${t2(gr.t)} · ${gr.days} дн.` : "начнётся с первой даты после выбора"}</span></div></div>
      ${fw.verdict_text ? `<div class="box">${esc(fw.verdict_text)}</div>` : `<div class="conote">Вердикт по трём гипотезам (S0, S3, победитель сетки) с поправкой Холма — ${day(fw.evaluation)}.</div>`}`;
  }

  function invTable(inv) {
    if (!inv.length) return `<div class="empty">Нет данных.</div>`;
    return `<div class="scroll" style="max-height:300px"><table><thead><tr><th>Дата</th><th class="r">Монет с ≥ 900 днями свечей</th><th class="r">с ≥ 180 днями</th></tr></thead><tbody>
      ${inv.slice().reverse().map((r) => `<tr><td class="num">${day(r.date)}</td><td class="r num">${r.coins_900d}</td><td class="r num">${r.coins_180d}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function curve(el, cv, legend = true) {
    if (!el) return;
    const series = [["S0", "#3987e5"], ["base", "#9a9a95"], ["S3", "#c98500"]].filter(([k]) => (cv[k] || []).length);
    if (!series.length) { el.innerHTML = `<div class="empty">Кривая появится после экзамена.</div>`; return; }
    const W = el.clientWidth || 700, H = el.clientHeight || 230, L = 56, R = 10, T = 10, B = 24;
    const all = series.flatMap(([k]) => cv[k]);
    const x0 = Math.min(...all.map((p) => p[0])), x1 = Math.max(...all.map((p) => p[0]));
    const ys = all.map((p) => p[1] / 100), ymin = Math.min(0, ...ys), ymax = Math.max(0, ...ys), span = (ymax - ymin) || 1;
    const Xp = (x) => L + (x - x0) / Math.max(1, x1 - x0) * (W - L - R), Yp = (y) => T + (ymax - y) / span * (H - T - B);
    el.innerHTML = `<svg width="${W}" height="${H}"><line x1="${L}" x2="${W - R}" y1="${Yp(0)}" y2="${Yp(0)}" stroke="#383835"/>
      ${[ymin, (ymin + ymax) / 2, ymax].map((y) => `<text x="${L - 6}" y="${Yp(y) + 4}" text-anchor="end">${sgn(y, 1)}%</text>`).join("")}
      ${series.map(([k, col]) => `<path d="${cv[k].map((p, i) => `${i ? "L" : "M"}${Xp(p[0]).toFixed(1)},${Yp(p[1] / 100).toFixed(1)}`).join("")}" fill="none" stroke="${col}" stroke-width="${k === "base" ? 1.2 : 1.7}"/>`).join("")}
      ${legend ? series.map(([k, col], i) => `<text x="${L + 8 + i * 90}" y="${T + 12}" fill="${col}">${k === "base" ? "база" : k}</text>`).join("") : ""}
      <text x="${L}" y="${H - 6}">${day(x0)}</text><text x="${W - R}" y="${H - 6}" text-anchor="end">${day(x1)}</text></svg>`;
  }

  // ------------------------------------------------------------------------ подробности
  async function openDetail(id, tf) {
    closeDrawer();
    $("#dbody").innerHTML = `<div class="empty">Загружаю…</div>`;
    $("#drawer").classList.add("open", "wide"); $("#drawer").scrollTop = 0;
    let v;
    try { v = await api(`/api/search3/detail?id=${encodeURIComponent(id)}`); } catch (e) { $("#dbody").innerHTML = `<div class="neg">Ошибка: ${esc(e.message)}</div>`; return; }
    const d = v.detail || {}, m = v.meta || {};
    const title = m.label || {"s3-exam-S0": "Экзамен отбора · S0 — сделки портфеля", "s3-exam-S3": "Экзамен отбора · S3 — сделки портфеля", "s3-fwd-S0": "Прогон вперёд · S0"}[id] || id;
    X.cur = {id, title, d, tf: tf || m.tf || "4h"};
    $("#dbody").innerHTML = `<h3>${esc(title)}</h3>
      ${m.search ? `<div class="kv2"><div><span>Поиск</span><b class="num ${cls(m.search.bp)}">${sgn(m.search.bp)} bp</b><span class="num">${m.search.n} сделок · t ${t2(m.search.t)}</span></div>
        <div><span>Проверка</span><b class="num ${cls(m.validation.bp)}">${sgn(m.validation.bp)} bp</b><span class="num">${m.validation.n} сделок · t ${t2(m.validation.t)} · ×1,5: ${sgn(m.validation.stress_bp)}</span></div></div>` : ""}
      ${(d.curve || []).length ? `<h2 style="margin:12px 0 4px">Накопленный результат <span class="sub">% капитала, позиция 1/80</span></h2><div id="s3DCurve" style="height:220px"></div>` : ""}
      ${(d.coins || []).length ? `<h2 style="margin:16px 0 4px">По монетам <span class="sub">${d.coins.length} монет · нажмите — свечной график со сделками</span></h2>
        <div class="scroll" style="max-height:300px"><table id="s3Coins"><thead><tr><th>Монета</th><th class="r">Сделок</th><th class="r">Средний итог bp</th><th class="r">Сумма bp</th><th class="r">Прибыльных</th><th class="r" title="Притянута к среднему всех монет">Оценка со сжатием bp</th></tr></thead>
        <tbody>${d.coins.map((c) => `<tr class="click" data-pair="${esc(c[0])}"><td><b>${esc(pair(c[0]))}</b></td><td class="r num">${c[1]}</td><td class="r num ${cls(c[2])}">${sgn(c[2])}</td>
          <td class="r num ${cls(c[3])}">${sgn(c[3], 0)}</td><td class="r num">${Math.round(c[4] * 100)}%</td><td class="r num ${cls(c[5])}">${sgn(c[5])}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${(d.trades || []).length ? `<h2 style="margin:16px 0 4px">Сделки <span class="sub">${d.shown < d.n_trades ? `последние ${d.shown} из ${d.n_trades}` : `все ${d.n_trades}`} · нажмите — сделка на графике</span></h2>
        <input id="s3Tq" class="search" placeholder="Монета…" autocomplete="off"><div class="scroll" style="max-height:420px" id="s3TrWrap"></div>` : `<div class="box">Сделок нет.</div>`}`;
    if ((d.curve || []).length) curve($("#s3DCurve"), {S0: d.curve}, false);
    $("#dbody").querySelectorAll("#s3Coins tr[data-pair]").forEach((tr) => tr.onclick = () => chartOf(tr.dataset.pair));
    if ((d.trades || []).length) {
      const draw = (q) => {
        const rows = [];
        for (let i = d.trades.length - 1; i >= 0 && rows.length < 400; i--) {
          const t = d.trades[i], p = pair(d.pairs[t[2]]);
          if (q && !p.includes(q)) continue;
          rows.push(`<tr class="click" data-i="${i}"><td class="num">${when(t[0])}</td><td><b>${esc(p)}</b> ${pill(t[3] > 0 ? "лонг" : "шорт", t[3] > 0 ? "good" : "crit")}</td>
            <td class="r num">${t[4]} → ${t[5]}</td><td class="num">${when(t[1])}</td><td class="r num ${cls(t[6])}">${sgn(t[6])}</td><td class="r num">${sgn(-t[7])}</td><td class="r num ${cls(-t[8])}">${sgn(-t[8])}</td>
            <td class="r num ${cls(t[9])}"><b>${sgn(t[9])}</b></td></tr>`);
        }
        $("#s3TrWrap").innerHTML = `<table><thead><tr><th>Вход</th><th>Монета</th><th class="r">Цена входа → выхода</th><th>Выход</th><th class="r">До издержек bp</th><th class="r">Издержки bp</th><th class="r">Фандинг bp</th><th class="r">Итог bp</th></tr></thead><tbody>${rows.join("")}</tbody></table>`;
        $("#s3TrWrap").querySelectorAll("tr[data-i]").forEach((tr) => tr.onclick = () => { const t = d.trades[+tr.dataset.i]; chartOf(d.pairs[t[2]], t); });
      };
      $("#s3Tq").oninput = (e) => draw(e.target.value.trim().toUpperCase());
      draw("");
    }
  }

  function chartOf(pairName, t) {
    const c = X.cur;
    openChart(pairName, {tf: c.tf, sid: c.id, noBt: true, title: c.title, focus: t ? {t0: t[0], t1: t[1]} : null,
      sub: t ? `Сделка ${t[3] > 0 ? "лонг" : "шорт"} ${when(t[0])} → ${when(t[1])} · итог ${sgn(t[9])} bp` : "Все сделки на этой монете (без обводки — сделки на истории)",
      below: `<div style="margin-top:12px"><button class="btn" id="s3Back">← назад</button></div>`});
    const b = $("#s3Back"); if (b) b.onclick = () => openDetail(c.id, c.tf);
  }

  window.Search3 = {load, render, openDetail};
})();

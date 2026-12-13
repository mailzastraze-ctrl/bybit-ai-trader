"use strict";
// «Лаборатория паттернов» на вкладке «Автолаб» (владелец, 13.12.2026: «интегрировать в нашу лабораторию этот движок»,
// docs/PATTERNLAB.md). Только просмотр: ничего здесь не торгует. Данные — research/patternlab/leaders.json (прогоны
// pattern-lab.yml) и research/patternlab/owner-pc/summary.json (выгрузка с ПК владельца) прямо из репозитория.
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/patternlab/";
  const X = {d: null, pc: null, err: "", at: 0, sig: "", open: new Set(), pcOpen: false};
  const f1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 1, minimumFractionDigits: 1}) + " %";
  const n2 = (v, d = 2) => v == null || isNaN(v) ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: d});
  const int = (v) => v == null ? "—" : Math.round(v).toLocaleString("ru-RU");
  const sg = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";
  const day = (ms) => ms ? new Date(ms).toISOString().slice(0, 10).split("-").reverse().join(".") : "—";
  const TIER = {STRICT: ["строгий", "good"], TARGET: ["цель", "blue"], RESEARCH: ["поиск", "off"],
    CONFIRMED: ["подтверждён", "good"], CANDIDATE: ["кандидат", "blue"]};
  const REG = (r) => Object.entries(r || {}).map(([k, v]) => `${esc(k)}: ${v.positive} из ${v.blocks} кв. в плюсе, рост ${f1(100 * (Math.exp(v.log_growth) - 1))}`).join(" · ");

  async function load(force) {
    if (!force && S.tab !== "lab") return;
    if (!force && Date.now() - X.at < 10 * 60e3 && (X.d || X.pc)) return render();
    X.at = Date.now();
    const t = "?t=" + Math.floor(Date.now() / 600000);
    const get = (f) => fetch(RAW + f + t, {cache: "no-store"}).then((r) => r.ok ? r.json() : null).catch(() => null);
    [X.d, X.pc] = await Promise.all([get("leaders.json"), get("owner-pc/summary.json")]);
    X.err = X.d || X.pc ? "" : "нет данных";
    X.sig = "";
    render();
  }

  function strip(blocks) {
    const max = Math.max(5, ...blocks.map((b) => Math.abs(b.ret || 0)));
    return `<div class="pl-strip">${blocks.map((b) => {
      const a = Math.min(1, Math.abs(b.ret || 0) / max), bg = b.ret > 0 ? `rgba(10,172,35,${.18 + .6 * a})` : b.ret < 0 ? `rgba(220,60,61,${.18 + .6 * a})` : "var(--surface-3)";
      return `<i style="background:${bg}" title="${esc(`${day(b.start)}–${day(b.end)}${b.partial ? " (неполный)" : ""}: ${f1(b.ret)}, просадка ${n2(b.dd, 1)} %, сделок ${b.n}`)}"></i>`;
    }).join("")}</div>`;
  }
  function row(x) {
    const k = x.symbol + x.interval + x.k, s = x.selection || {}, h = x.holdout || {}, o = x.owner || {}, t = TIER[x.tier] || TIER.RESEARCH;
    const open = X.open.has(k);
    return `<tr class="pl-row" data-k="${esc(k)}"><td><b>${esc(x.symbol.replace("USDT", ""))}</b> <span class="dim">${esc(x.interval)}m</span> ${pill(t[0], t[1])}</td>
      <td class="pl-rule">${esc(x.direction === "LONG" ? "лонг" : "шорт")}: ${(x.conditions || []).map((c) => esc(`${c.feature} ${c.op} ${n2(c.threshold, 4)}`)).join(" и ")}
        <span class="dim">· ${x.horizon_bars} св., стоп ${n2(x.stop_atr)} ATR, тейк ${n2(x.take_atr)} ATR${x.trail_atr ? ", трейл " + n2(x.trail_atr) + " ATR" : ""}</span></td>
      <td class="r num">${n2(s.trades_month, 1)}<br><span class="dim">${x.objective ? `${n2((s.positive_share || 0) * 100, 0)} % кв. в плюсе · ` : ""}PF ${n2(s.worst_block_pf)}</span></td>
      <td class="r num"><b class="${sg(h.growth)}">${f1(h.growth)}</b><br><span class="dim">${h.trades ?? 0} сд. · PF ${n2(h.pf)}</span></td>
      <td class="r num ${sg(o.year?.ret)}">${f1(o.year?.ret)}</td><td class="r num ${sg(o.q?.ret)}">${f1(o.q?.ret)}</td>
      <td>${strip(o.blocks || [])}<span class="dim">в плюсе ${o.positive_blocks ?? 0} из ${o.whole_blocks ?? 0}</span></td></tr>
      ${open && x.objective ? `<tr class="pl-det"><td colspan="7"><div class="dim">Правило движка: ${esc(x.rule)}</div>
        <div class="dim">До проверки: ${s.blocks} кварталов, в плюсе ${n2((s.positive_share || 0) * 100, 0)} %, худший ${f1((s.worst_block || 0) * 100)},
        в год ${f1((s.cagr || 0) * 100)}, просадка ${n2((s.dd || 0) * 100, 1)} %, прибыль/убыток ${n2(s.worst_block_pf)}, сделок ${s.trades};
        последний год ${f1((s.year?.growth || 0) * 100)} (${s.year?.positive ?? 0} из 4 кв. в плюсе, PF ${n2(s.year?.pf)})${s.stress2 ? `; издержки ×2: в год ${f1(s.stress2.cagr * 100)}` : ""}${s.neighbours != null ? `; соседние параметры устойчивы в ${n2(s.neighbours * 100, 0)} %` : ""}</div>
        <div class="dim">По режимам рынка (BTC за квартал): ${REG(s.regimes) || "—"}</div>
        <div class="dim">${(s.reasons || []).length ? "Не прошло: " + s.reasons.map(esc).join("; ") : "Все условия кандидата выполнены"}</div>
        <div class="dim">Закрытые 3 месяца с ${day(h.from)}: ${h.trades} сделок, PF ${n2(h.pf)}, доходность ${f1(h.growth)}, просадка ${n2(h.dd, 1)} %; издержки ×2: ${f1(h.stress2_growth)}</div></td></tr>`
        : open ? `<tr class="pl-det"><td colspan="7"><div class="dim">Правило движка: ${esc(x.rule)}</div>
        <div class="dim">Отбор: сделок ${n2(s.trades, 0)}, выигрышных ${n2((s.win_rate || 0) * 100, 1)} %, худший PF блока ${n2(s.worst_block_pf)}, просадка ${n2((s.worst_block_dd || 0) * 100, 1)} %,
        обучение PF ${n2(s.train_pf)} · ${(s.reasons || []).map(esc).join("; ") || "все пороги пройдены"}</div>
        <div class="dim">Holdout с ${day(h.from)}: ${h.trades} сделок (${n2(h.per_month, 1)} в месяц), PF ${n2(h.pf)}, доходность ${f1(h.growth)}, просадка ${n2(h.dd, 1)} %,
        ликвидаций ${h.liquidations}; издержки ×2: PF ${n2(h.stress2_pf)}, доходность ${f1(h.stress2_growth)}</div>
        <div class="dim">Вся история (1x, закрытые сделки): ${f1(o.full?.ret)}, просадка ${n2(o.full?.dd, 1)} %, сделок ${o.full?.n ?? 0}, PF ${n2(o.full?.pf)}</div></td></tr>` : ""}`;
  }
  function body() {
    const d = X.d, pc = X.pc;
    let html = `<div class="dim pl-note">Движок владельца Pattern Engine 6.0 в нашей лаборатории: история качается один раз и только продлевается, поиск идёт на снимке
      месяца, проверенное правило не считается второй раз. Порядок — по отбору (первые 80 % истории); holdout и кварталы показаны после отбора, для проверки. Нажмите на строку — подробности.</div>`;
    if (d) {
      const k = d.kernel || {};
      html += `<div class="kv2"><div><span>Пар монета × таймфрейм</span><b>${d.jobs.length}</b><span class="num">ошибок ${d.errors.length}</span></div>
        <div><span>Проверено правил</span><b>${int(d.trials)}</b><span class="num">за прогон ${int(d.added)}</span></div>
        <div><span>Память проверенных правил</span><b>${n2(d.state_bytes / 1e6, 1)} МБ</b><span class="num">8 байт на правило</span></div>
        <div><span>Быстрое ядро</span><b>${k.speedup ? "×" + n2(k.speedup, 1) : "—"}</b><span class="num">${k.checks ? (k.identical ? "результаты совпадают с движком" : "РАСХОЖДЕНИЕ с движком") : ""}</span></div>
        <div><span>Строгих правил</span><b>${d.strict}</b><span class="num">прогон ${esc(d.generated.slice(0, 16).replace("T", " "))} UTC</span></div></div>
        ${d.objective === "owner-v1" ? `<div class="dim pl-note">Цель поиска — ваши критерии: каждый квартал истории (≥ 75 % в плюсе, ни один хуже −12 %), сильный последний год,
          просадка, частота, издержки ×2, соседние параметры. Последние 3 месяца закрыты от поиска и проверяют лидеров: «подтверждён» — кандидат, прошедший и их.
          Кандидатов ${d.candidates}, подтверждено ${d.confirmed}.</div>` : ""}
        <div class="scroll pl-wrap" id="plTable"><table><thead><tr><th>Пара</th><th>Правило</th><th class="r">До проверки: сд./мес</th><th class="r">Проверка</th><th class="r">Год</th><th class="r">3 мес.</th><th>Кварталы</th></tr></thead>
        <tbody>${d.best_per_job.map(row).join("")}</tbody></table></div>
        ${d.errors.length ? `<div class="dim pl-note">Ошибки: ${d.errors.map((e) => esc(`${e.symbol} ${e.interval}: ${e.error}`)).join("; ")}</div>` : ""}`;
    } else {
      html += `<div class="empty">Первый прогон лаборатории ещё идёт — результаты появятся здесь сами.</div>`;
    }
    if (pc) {
      html += `<button type="button" class="btn" id="plPc">${X.pcOpen ? "Скрыть" : "Показать"} результаты с вашего ПК (${int(pc.trials)} правил)</button>
        ${X.pcOpen ? `<div class="dim pl-note">Выгрузка 13.12: ${pc.jobs} пар, ${int(pc.trials)} проверенных правил, в рейтинге ${pc.ranked_rows}; уровня «Цель» и «Строгий» — ${pc.strict_or_target}.
          Записей об ошибке загрузки истории ${pc.errors}${pc.error_pairs?.length ? " (" + pc.error_pairs.map(esc).join(", ") + ")" : ""}.</div>
        <div class="scroll pl-wrap"><table><thead><tr><th>Пара</th><th class="r">Сд./мес</th><th class="r">Выигрышных</th><th class="r">Худший PF блока</th><th class="r">Просадка</th><th class="r">Сделок</th><th>Правило</th></tr></thead><tbody>
        ${pc.top.slice(0, 25).map((r) => `<tr><td><b>${esc(r.symbol.replace("USDT", ""))}</b> <span class="dim">${esc(r.interval)}m</span></td><td class="r num">${n2(r.trades_month, 1)}</td>
          <td class="r num">${n2(r.win_rate * 100, 1)} %</td><td class="r num">${n2(r.worst_block_pf)}</td><td class="r num">${n2(r.worst_block_dd * 100, 1)} %</td><td class="r num">${r.trades}</td>
          <td class="dim pl-rule">${esc(r.rule)}</td></tr>`).join("")}</tbody></table></div>` : ""}`;
    }
    return html;
  }
  function render() {
    const el = $("#plLab");
    if (!el) return;
    const sig = JSON.stringify([X.d && X.d.generated, !!X.pc, X.err, [...X.open], X.pcOpen]);
    if (sig === X.sig) return;
    X.sig = sig;
    el.innerHTML = X.d || X.pc ? body() : `<div class="empty">${X.err ? "Лаборатория паттернов ещё не опубликовала результаты" : "Загрузка…"}</div>`;
  }
  function mount() {
    if ($("#plLab")) return;
    const after = $("#alLab")?.closest("section");
    if (!after) return;
    after.insertAdjacentHTML("afterend", `<section class="card c12" data-tab="lab">
      <h2>Лаборатория паттернов <span class="sub">Pattern Engine 6.0 владельца · только исследование</span></h2>
      <div id="plLab"><div class="empty">Загрузка…</div></div></section>`);
    const css = document.createElement("style");
    css.textContent = `.pl-strip{display:flex;gap:2px;margin:3px 0 1px;min-width:120px}.pl-strip i{flex:1 1 0;min-width:7px;height:12px;border-radius:3px}
      .pl-wrap{max-height:none}.pl-wrap td{vertical-align:top}.pl-row{cursor:pointer}.pl-rule{font-size:12px;line-height:1.45;max-width:440px}
      .pl-det td{background:var(--surface-2);font-size:12.5px;line-height:1.5}.pl-note{font-size:12px;line-height:1.5;margin:6px 0}`;
    document.head.appendChild(css);
    document.addEventListener("click", (e) => {
      if (e.target.closest("#plPc")) { X.pcOpen = !X.pcOpen; X.sig = ""; render(); return; }
      const tr = e.target.closest(".pl-row");
      if (!tr || !tr.closest("#plLab")) return;
      const k = tr.dataset.k; X.open.has(k) ? X.open.delete(k) : X.open.add(k); X.sig = ""; render();
    });
    load(true).catch(() => {});
  }
  setInterval(() => { mount(); load(false).catch(() => {}); }, 3000);
})();

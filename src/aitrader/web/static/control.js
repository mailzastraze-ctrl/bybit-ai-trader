"use strict";
// Пульт управления: вся компания на одном экране, только реальные данные.
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const api = async (p) => { const r = await fetch(p, {cache: "no-store"}); if (!r.ok) throw new Error(`${p} → ${r.status}`); return r.json(); };
const S = {eqHours: 168, filter: "all", tab: "overview"};
const FAM = {trend_ema: "EMA-тренд + откат", meanrev_bb: "Боллинджер (с фильтрами)", donchian_breakout: "Пробой канала",
  squeeze_momentum: "Сжатие → импульс", tsmom: "Импульс за дни", funding_reversal: "Перекос фандинга",
  zscore_revert: "Z-score: возврат", supertrend: "SuperTrend", macd_cross: "MACD", adx_di: "ADX + DI",
  hull_turn: "Разворот Hull MA", rsi_revert: "RSI: возврат", stoch_cross: "Стохастик", ema_cross: "Пересечение EMA",
  bb_revert: "Боллинджер: возврат", turtle: "Черепахи (Дончиан)", rel_strength: "Сила против BTC", oi_flow: "Открытый интерес"};
const famName = (f) => FAM[f] || f || "—";
const pair = (p) => String(p || "").replace("/USDT:USDT", "");
const nf = (v, d = 2) => (+v).toLocaleString("ru-RU", {minimumFractionDigits: d, maximumFractionDigits: d});
const usd = (v, d = 2) => (v == null || isNaN(v)) ? "—" : (v < 0 ? "−" : "") + nf(Math.abs(v), d) + " $";
const sgnUsd = (v) => (v > 0 ? "+" : "") + usd(v);
const pct = (v, d = 2) => (v == null || isNaN(v)) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v * 100), d) + "%";
const cls = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";
const ago = (ts) => {
  if (!ts) return "—"; const s = (Date.now() - new Date(ts).getTime()) / 1000;
  if (s < 60) return "только что"; if (s < 3600) return `${Math.round(s / 60)} мин назад`;
  if (s < 86400) return `${nf(s / 3600, 1)} ч назад`; return `${nf(s / 86400, 1)} дн назад`;
};
const dur = (ts) => { if (!ts) return "—"; const m = (Date.now() - new Date(ts).getTime()) / 60000; return m < 60 ? `${Math.round(m)} мин` : m < 1440 ? `${Math.floor(m / 60)} ч ${Math.round(m % 60)} мин` : `${nf(m / 1440, 1)} дн`; };
const tip = $("#tip");
function showTip(e, html) { tip.innerHTML = html; tip.style.display = "block"; const x = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8); tip.style.left = x + "px"; tip.style.top = (e.clientY + 14) + "px"; }
const hideTip = () => { tip.style.display = "none"; };
function chip(id, state, text) { const c = $(id); c.className = "chip " + (state || ""); c.querySelector("span").textContent = text; }
const pill = (t, k = "") => `<span class="pill ${k}">${esc(t)}</span>`;
const STAGE = {production: ["основная", "good"], eligible: ["доказала себя", "good"], incubation: ["испытание", "blue"], exploration: ["разведка", "warn"],
  exploratory: ["кандидат", "warn"], validated: ["прошла проверки", "blue"], closing: ["закрывает", ""], rejected: ["отсеяна", "crit"], retired: ["снята", ""]};
const stagePill = (st) => pill(...(STAGE[st] || [st, ""]));
const labActive = () => { const lab = S.rs?.lab || {}; return lab.status && lab.status !== "end" && Date.now() - new Date(lab.ts || 0).getTime() < 4 * 3600e3; };

// ---------------------------------------------------------------------------- вкладки
function setTab(t) {
  S.tab = t; document.body.className = "t-" + t;
  const fr = $("#officeFrame");  // the 3D office loads only when its tab is opened (GPU/CPU heavy)
  if (t === "office" && !fr.src) fr.src = "/hq";
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.t === t));
  try { history.replaceState(null, "", "#" + t); } catch (e) { /* ignore */ }
  if (t === "strategies") api("/api/desks").then((d) => { S.desks = d; safe(renderDesks); }).catch(() => {});
  if (t === "lab") {
    window.EventLab?.load(true);
    window.Search3?.load(true);
    window.Flow?.load(true);
    window.Classic?.load(true);
  }
  window.Autolab?.load();
  renderAll();
}
document.querySelectorAll("#tabs button").forEach((b) => b.onclick = () => setTab(b.dataset.t));
$("#openLab")?.addEventListener("click", () => { setTab("lab"); window.scrollTo(0, 0); });

// ---------------------------------------------------------------------------- шапка + KPI
function renderHeader() {
  const ov = S.ov || {}, rs = S.rs || {};
  if (S.err) chip("#chBot", "warn", "Данные бота недоступны");
  else if (!S.ov) chip("#chBot", "", "Проверка связи с ботом");
  else chip("#chBot", ov.bot_up ? "good live" : "crit", ov.bot_up ? "Бот онлайн · Bybit Demo" : "Бот не отвечает");
  const running = (rs.experiments || []).filter((e) => e.status === "running" && e.progress?.stage !== "evaluated").length;
  chip("#chLab", labActive() ? "good live" : rs.paused ? "warn" : "", labActive() ? `Лаборатория: ${running} ${plural(running, "опыт идёт", "опыта идут", "опытов идут")}` : rs.paused ? "Лаборатория на паузе" : "Лаборатория между прогонами");
  const ks = ov.kill_switch, paused = ov.entries_paused;
  chip("#chRisk", ks ? "crit" : paused ? "warn" : "good", ks ? "Аварийный стоп" : paused ? "Входы на паузе" : "Риск в норме");
  if (S.updated) $("#updClock").textContent = `обновлено ${S.updated.toLocaleTimeString("ru-RU", {timeZone: "Europe/Oslo"})}`;
}
function kpi(label, value, sub, k = "") { return `<div class="kpi"><div class="l">${esc(label)}</div><div class="v num ${k}">${value}</div><div class="s">${sub}</div></div>`; }
function renderKpis() {
  if (!S.ov) return;
  const ov = S.ov || {}, eq = (ov.equity || []).filter((r) => r.equity > 0), G = S.goals || {};
  const now = eq.at(-1)?.equity, dayAgo = eq.find((r) => new Date(r.ts).getTime() >= Date.now() - 864e5)?.equity;
  const ch = now && dayAgo ? now / dayAgo - 1 : null;
  const open = ov.open_trades || [], upnl = open.reduce((a, t) => a + (+t.profit_abs || 0), 0);
  const fw = S.fw || {}, rd = S.ready || {}, rsg = (G.goals || []).find((g) => g.id === "research");
  const nTrading = ov.demo_book?.strategies ?? 0;
  const fwLabel = {works: "Работает", not_working: "Не работает", inconclusive: "Неясно", early_positive: "Скорее +", early_negative: "Скорее −", too_early: "Сбор данных"}[fw.verdict] || "Сбор данных";
  const coins = ov.demo_book?.pairs ?? 0;
  const tr = S.trades?.closed || [], wins = tr.filter((t) => +t.profit_abs > 0).length;
  const sy = ov.system;
  const dShort = (iso) => new Date(iso).toLocaleString("ru-RU", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
  $("#kpis").innerHTML = [
    sy ? kpi("Результат системы", `<span class="${cls(sy.total)}">${sgnUsd(sy.total)}</span>${sy.pct != null ? ` <span class="dim" style="font-size:.6em">${pct(sy.pct, 2)}</span>` : ""}`,
             `${sy.closed} ${plural(sy.closed, "сделка", "сделки", "сделок")} с ${dShort(sy.since)} · ${sy.win_rate != null ? Math.round(sy.win_rate * 100) + "% в плюс · " : ""}PF ${sy.pf ?? "—"}` +
             `${sy.open ? ` · открыто ${sy.open} (${sgnUsd(sy.open_pnl)})` : ""}` +
             `${sy.manual?.n ? `<br>вне статистики: закрыто вручную ${sy.manual.n} (${sgnUsd(sy.manual.pnl)})` : ""}` +
             `${sy.manual?.pending?.length ? ` · найдено вручную закрытых позиций, ещё не сверено: ${sy.manual.pending.length}` : ""}` +
             `<br><span class="dim">Системные сделки за указанный период</span>`)
       : kpi("Торговый капитал", usd(now, 0), ch == null ? "копим снимки" : `<span class="${cls(ch)}">${pct(ch)}</span> за 24ч`),
    sy ? kpi("Демо-счёт целиком", usd(now, 0), "Баланс счёта с учётом других проектов") : "",
    sy ? "" : ov.experiment?.since
      ? kpi("Эксперимент «монеты»", `<span class="${cls(ov.experiment.closed_pnl)}">${sgnUsd(ov.experiment.closed_pnl)}</span>`,
            `${ov.experiment.closed_count} закрытых сделок с ${new Date(ov.experiment.since).toLocaleString("ru-RU", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"})} · за всё время ${sgnUsd(ov.closed_pnl)}`)
      : kpi("Результат на демо", `<span class="${cls(ov.closed_pnl)}">${sgnUsd(ov.closed_pnl)}</span>`, `${ov.closed_count ?? 0} закрытых сделок${tr.length ? ` · ${Math.round(wins / tr.length * 100)}% в плюс` : ""}`),
    kpi("Сейчас в рынке", ov.demo_book?.open_positions == null ? "—" : `${ov.demo_book.open_positions} ${plural(ov.demo_book.open_positions, "позиция", "позиции", "позиций")}`,
      (ov.demo_book?.open_positions == null ? "Данные о позициях недоступны" : `<span class="${cls(upnl)}">${sgnUsd(upnl)}</span>`) + ` · ${nTrading} стратегий на ${coins} монетах`),
  ].filter(Boolean).join("");
  const gs = G.goals || [];
  if ($("#mission")) $("#mission").textContent = `Миссия: найти, доказать и масштабировать реальные торговые преимущества на Bybit Demo — без подгонки и без выдуманных результатов.${gs.length ? ` Целей достигнуто: ${gs.filter((g) => g.progress >= 1).length} из ${gs.length}.` : ""}`;
}
const plural = (n, a, b, c) => { const m = Math.abs(n) % 100, k = m % 10; return m > 10 && m < 20 ? c : k === 1 ? a : k >= 2 && k <= 4 ? b : c; };
const span = (ms) => { const m = Math.max(0, Math.round(ms / 60000)); if (m < 60) return `${m} мин`; const h = Math.floor(m / 60); if (h < 24) return `${h} ч ${m % 60 ? (m % 60) + " мин" : ""}`.trim(); return `${Math.floor(h / 24)} дн ${h % 24 ? (h % 24) + " ч" : ""}`.trim(); };
const whenRu = (iso) => new Date(iso).toLocaleString("ru-RU", {weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});

// ---------------------------------------------------------------------------- компания в целом
const BOOK_STATUS = {ready: ["✓ Вход разрешён", "good"], paused: ["Входы на паузе", "warn"],
  syncing: ["Бот загружает список", "warn"], offline: ["Бот не отвечает", "crit"], closing: ["Только выход", "warn"]};
function demoPosition(pos) {
  if (!pos) return "—";
  if (!pos.is_filled) return pill("Ордер ждёт исполнения", "warn");
  const short = pos.side === "short";
  return `${pill(short ? "Шорт" : "Лонг", short ? "crit" : "good")}${pos.leverage != null ? ` ${nf(pos.leverage, 1)}×` : ""}` +
    (pos.profit_abs != null ? ` <span class="${cls(pos.profit_abs)}">${sgnUsd(+pos.profit_abs)}</span>` : "");
}
function renderDemoNow() {
  const el = $("#demoNow");
  if (!el || !["overview", "strategies"].includes(S.tab)) return;
  const book = S.ov?.demo_book || S.desks?.demo_book;
  if (!book) { el.innerHTML = `<div class="empty">${S.err ? "Данные недоступны" : "Загрузка…"}</div>`; return; }
  $("#demoNowSub").textContent = `${book.strategies} ${plural(book.strategies, "стратегия", "стратегии", "стратегий")} · ` +
    `${book.pairs} ${plural(book.pairs, "монета", "монеты", "монет")} с допуском · ` +
    (book.open_positions == null ? "позиции недоступны" : `открыто позиций ${book.open_positions}`) +
    (S.err ? " · последний снимок" : "");
  const {rows = []} = book;
  const occupied = new Set(rows.filter((r) => r.position).map((r) => r.pair));
  const sizing = book.funding_mode === "equal_margin" && book.pairs > 0
    ? `<div class="conote">На новый вход 1/${book.pairs} капитала (${nf(100 * book.margin_fraction, 1)}%) в марже при плече до ${nf(book.target_leverage, 1)}×` +
      (book.target_margin == null ? "" : ` · маржа около ${usd(book.target_margin, 0)} · номинал до ${usd(book.target_notional, 0)}`) +
      `.</div>` : "";
  el.innerHTML = rows.length ? `<div class="scroll"><table class="demo-roster"><thead><tr><th>Монета</th><th>Стратегия</th><th>Новые входы</th><th>Позиция</th></tr></thead><tbody>` +
    rows.map((r, i) => {
      const status = r.admits_entry && S.err ? ["Статус не обновился", "warn"] : BOOK_STATUS[r.status] || ["Нет допуска", ""];
      const position = r.position ? demoPosition(r.position) : book.open_positions == null ? "Нет данных" :
        occupied.has(r.pair) ? "У другой стратегии" : "—";
      const method = r.id ? `<a href="/explorer#${encodeURIComponent(r.id)}">${esc(r.method)}</a>` : esc(r.method);
      return `<tr><td><b>${esc(r.coin)}</b><button type="button" class="btn demo-chart" data-roster-chart="${i}" aria-label="График ${esc(r.coin)}">График</button></td>` +
        `<td>${method} <span class="dim">${esc(r.timeframe || "")}</span></td><td>${pill(...status)}</td><td>${position}</td></tr>`;
    }).join("") + `</tbody></table></div>${sizing}` :
    `<div class="empty">${book.state === "offline" ? "Бот не отвечает" : "В списке демо пока нет стратегий"}.</div>`;
  el.querySelectorAll("[data-roster-chart]").forEach((button) => button.onclick = () => {
    const row = rows[Number(button.dataset.rosterChart)];
    openChart(row.pair, {sid: row.id, tf: row.timeframe || "1h", title: row.method});
  });
}

function renderCompany() {
  const panel = $("#company");
  if (!panel || !["overview", "strategies"].includes(S.tab)) return;
  const report = S.ov?.company;
  if (!report) {
    panel.innerHTML = `<div class="empty">${S.ov ? "Данные недоступны" : "Загрузка…"}</div>`;
    return;
  }
  const {demo, rows, tested, roster_confirmed: confirmed} = report;
  const num = (value, digits = 2) => value == null ? "—" : nf(value, digits);
  const usdt = (value, signed = true) => value == null ? "—" :
    `${value < 0 ? "−" : signed && value > 0 ? "+" : ""}${nf(Math.abs(value), 2)} USDT`;
  const stat = (label, value, hint = "", style = "") =>
    `<div class="result-stat"><dt>${label}</dt><dd class="${style}">${value}${hint ? `<span class="result-hint">${hint}</span>` : ""}</dd></div>`;
  const period = demo?.since ? new Date(demo.since).toLocaleString("ru-RU", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  }) : null;
  $("#coSub").textContent = period ? `С ${period}` : "";
  const summary = !demo ? '<div class="empty">Результаты сделок недоступны</div>' :
    `<dl class="result-grid">
      ${stat("Реализованный P&L", usdt(demo.closed_pnl), "По закрытым сделкам", cls(demo.closed_pnl))}
      ${stat("Открытый P&L", usdt(demo.open_pnl), demo.open_positions == null ? "Данные позиций недоступны" :
        `${demo.open_positions} ${plural(demo.open_positions, "позиция", "позиции", "позиций")}`, cls(demo.open_pnl))}
      ${stat("Закрыто сделок", num(demo.closed, 0), demo.closed ? `${demo.wins} в плюс` : "")}
      ${stat("Профит-фактор", num(demo.pf), demo.pf == null && demo.closed ? "Нет убыточных сделок" : "")}
      ${stat("Доля прибыльных", demo.win_rate == null ? "—" : `${num(demo.win_rate * 100, 1)}%`)}
      ${stat("Просадка по закрытиям", usdt(demo.closed_drawdown, false))}
    </dl>
    ${demo.outside_count ? `<p class="result-outside">Сделки с внешним вмешательством · ${demo.outside_count} · ${usdt(demo.outside_pnl)}</p>` : ""}`;
  const expanded = panel.querySelector("details")?.open ?? false;
  let history = '<p class="result-outside">Состав портфеля ожидает подтверждения от бота.</p>';
  if (confirmed) {
    history = rows.length ? `<details class="result-history"${expanded ? " open" : ""}>
      <summary>Бэктесты текущих стратегий<span class="result-coverage">${tested} из ${rows.length} с данными</span></summary>
      <div class="scroll"><table>
        <thead><tr><th scope="col">Монета · стратегия</th><th scope="col">ТФ</th>
          <th scope="col">Сделок/мес.</th><th scope="col">PF</th><th scope="col">Просадка</th>
          <th scope="col">Сделок за 90 дней</th><th scope="col">PF за 90 дней</th></tr></thead>
        <tbody>${rows.map((row) => {
          const test = row.test;
          return `<tr><td><strong>${esc(row.coin)}</strong><span class="result-method">${esc(row.method)}</span></td>
            <td>${esc(row.timeframe || "—")}</td>
            <td>${num(test?.trades_month, 1)}</td><td>${num(test?.pf)}</td>
            <td>${test?.drawdown_pct == null ? "—" : `${num(test.drawdown_pct, 1)}%`}</td>
            <td>${num(test?.recent_trades, 0)}</td><td>${num(test?.recent_pf)}</td></tr>`;
        }).join("")}</tbody></table></div>
    </details>` : '<p class="result-outside">У бота пока нет допущенных стратегий.</p>';
  }
  panel.innerHTML = summary + history;
}

// ---------------------------------------------------------------------------- сводка + внимание
function renderBrief() {
  if (!S.ov && !S.err) return;
  if (S.tab !== "overview") return;
  const ov = S.ov || {}, rs = S.rs || {}, fw = S.fw || {}, sc = S.scr || {}, ctx = S.ctx || {};
  const open = ov.open_trades || [], upnl = open.reduce((a, t) => a + (+t.profit_abs || 0), 0);
  const sl = (ov.manifest?.sleeves || []).filter((s) => s.stage !== "closing");
  const coins = new Set(sl.flatMap((s) => s.pairs)).size;
  const att = [];
  if (S.err) att.push(["crit", `Пульт не получает данные с сервера (${esc(S.err)}). Торговля на сервере от этого не зависит.`]);
  if (!ov.bot_up && S.ov) att.push(["crit", "Бот не отвечает. Менеджер перезапустит его сам; если это длится больше 10 минут — напишите мне."]);
  if (ov.kill_switch) att.push(["crit", `Сработал аварийный стоп: ${esc(ov.kill_switch.reason || "просадка счёта")}. Новые входы закрыты до остывания.`]);
  else if (ov.entries_paused) att.push(["warn", "Новые входы на паузе (риск-контроль). Открытые позиции защищены стопами."]);
  const dk = ov.disk || {};
  if (dk.free_pct != null && dk.free_pct < 0.2) att.push([dk.free_pct < 0.08 ? "crit" : "warn", `Диск сервера почти заполнен: свободно ${dk.free_mb} МБ из ${dk.total_mb}. Система сама чистит старые данные исследований; если предупреждение держится сутки — напишите мне.`]);
  const par = ov.parity || {};
  if (par.alarm && par.ts && Date.now() - new Date(par.ts).getTime() < 2 * 86400e3)
    att.push([par.like_for_like ? "crit" : "warn", par.like_for_like
      ? `Бот не повторяет стратегии автопоиска на их собственной монете: ${par.broken} из ${par.checked} (сигналы расходятся: ${par.signals_broken || 0}, прибыль: ${par.profit_gaps || 0}) за то же время, что и движок Strategy Lab. Нужна проверка исполнения — напишите мне.`
      : `Сверка бота с движком Strategy Lab: ${par.broken} из ${par.checked} не совпадают (старый способ сравнения, по всем монетам сразу — до 22.11 он завышал расхождения). Ждём следующий прогон лаборатории.`]);
  const imp = rs.lab?.last_import ? Date.now() - new Date(rs.lab.last_import).getTime() : null;
  if (imp != null && imp > 10 * 3600e3) att.push(["warn", `Лаборатория не присылала результаты ${span(imp)}. Прогоны перезапускаются сами по расписанию.`]);
  for (const d of ctx.delistings || []) att.push(["warn", `Bybit объявил делистинг ${esc(pair(d.pair))} — новые входы по этой монете закрыты автоматически.`]);
  const soon = (ctx.events || []).find((e) => { const dt = new Date(e.ts).getTime() - Date.now(); return dt > -3600e3 && dt < 24 * 3600e3; });
  if (soon) att.push(["", `${esc(soon.name)} — ${new Date(soon.ts) > new Date() ? "через " + span(new Date(soon.ts) - Date.now()) : "только что"}. Возможны резкие движения.`]);
  if (S.ready?.ready) att.push(["good", "Все проверки готовности к реальному счёту пройдены. Решение — только за вами."]);
  const status = att.some((a) => a[0] === "crit") ? "crit" : att.some((a) => a[0] === "warn") ? "warn" : "";
  const head = status === "crit" ? "Нужно ваше внимание" : status === "warn" ? "Работает, есть замечания" : "Всё работает";
  const labLine = labActive() ? `идёт прогон лаборатории (${(rs.experiments || []).filter((e) => e.status === "running").length} опытов одновременно)` : "лаборатория между прогонами, следующий запустится сам";
  const auto = sc.swing_tested != null ? ` Автопоиск: принято ${sc.swing_survivors ?? 0} стратегий на ${sc.swing_coins_covered ?? 0} монетах.` : "";
  $("#brief").innerHTML = `<div class="head"><span class="dot ${status}"></span>${head}</div>
    <p>На <b>Bybit Demo</b> в списке допуска ${ov.demo_book?.strategies ?? sl.length} стратегий на ${ov.demo_book?.pairs ?? coins} монетах.
      ${ov.demo_book?.open_positions == null ? "Данные об открытых позициях недоступны." : `Открыто позиций ${ov.demo_book.open_positions}${open.length ? ` (<span class="${cls(upnl)}">${sgnUsd(upnl)}</span>)` : ""}.`}</p>
    <p>Исследования: ${labLine}; за 7 дней — ${(S.goals?.goals || []).find((g) => g.id === "research")?.value ?? 0} строгих проверок.${auto}</p>
    <p>Главный вопрос «может ли система зарабатывать»: ${fw.verdict === "works" ? "<b class=pos>да, форвард-тест подтвердил</b>" : fw.verdict === "not_working" ? "<b class=neg>пока нет</b>" : `копим данные — ${fw.top?.trades || 0} из ${fw.rules?.final_trades ?? 200} сделок форвард-теста`}.</p>
    <div class="upd">обновлено ${S.updated ? S.updated.toLocaleTimeString("ru-RU", {timeZone: "Europe/Oslo"}) : "—"}</div>`;
  $("#attention").innerHTML = `<div class="t">Требует внимания</div>` + (att.length
    ? att.map(([k, t]) => `<div class="it ${k}">${t}</div>`).join("")
    : `<div class="it good">Ничего — компания работает сама. Можно просто заглядывать.</div>`);
}

// ---------------------------------------------------------------------------- мир сейчас
function renderWorld() {
  if (S.tab !== "overview") return;
  const c = S.ctx;
  const now = new Date();
  $("#worldNow").textContent = now.toLocaleString("ru-RU", {weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit"});
  if (!c) { $("#world").innerHTML = `<div class="empty">Загрузка…</div>`; return; }
  const mk = (c.markets || []).map((m) => {
    const left = new Date(m.next) - now;
    return `<div class="mk"><i class="${m.open ? "on" : ""}"></i><span>${esc(m.name)} <span class="dim">${esc(m.local)}</span></span><span class="r">${m.open ? `открыта · закроется через ${span(left)}` : `закрыта · откроется через ${span(left)}`}</span></div>`;
  }).join("");
  const ev = (c.events || []).slice(0, 4).map((e) => {
    const left = new Date(e.ts) - now, soon = left < 24 * 3600e3;
    return `<div class="ev ${soon ? "soon" : ""}"><span>${esc(e.name)}</span><span class="when">${left > 0 ? `${whenRu(e.ts)} · через ${span(left)}` : "только что"}</span></div>`;
  }).join("") || `<div class="dim" style="font-size:12px">В ближайшие 3 недели крупных публикаций США нет.</div>`;
  const fg = c.fear_greed, dv = c.dvol, ls = c.long_short || {};
  const FG = {"Extreme Fear": "сильный страх", Fear: "страх", Neutral: "нейтрально", Greed: "жадность", "Extreme Greed": "сильная жадность"};
  const mood = [
    fg ? [`Страх и жадность`, `<b>${fg.value}</b> · ${FG[fg.label] || esc(fg.label || "")}${fg.week_ago != null ? ` <span class="dim">(неделю назад ${fg.week_ago})</span>` : ""}`] : null,
    dv ? [`Нервность опционов BTC (DVOL)`, `<b>${nf(dv.value, 0)}</b> <span class="dim">· ${dv.pct30 >= 80 ? "высокая" : dv.pct30 <= 20 ? "низкая" : "обычная"} для месяца</span>`] : null,
    ls.BTC != null ? [`Толпа на Bybit (BTC)`, `<b>${nf(ls.BTC, 0)}%</b> <span class="dim">счетов в лонге</span>`] : null,
  ].filter(Boolean).map(([k, v]) => `<div class="mood"><span>${k}</span><span>${v}</span></div>`).join("") || `<div class="dim" style="font-size:12px">Данные настроения появятся после первого обновления сервера.</div>`;
  $("#world").innerHTML = `${mk}<h3>Важные события (время ваше)</h3>${ev}<h3>Настроение рынка</h3>${mood}
    <div class="note">Это контекст, а не сигналы. Часы торгов, выходные и макро-события лаборатория проверяет как условия стратегий — в торговлю попадает только то, что прошло проверку. Делистинг на Bybit сразу закрывает новые входы по монете.</div>`;
}
function renderPipeline() {
  const sc = S.scr || {}, rs = S.rs || {}, st = S.strats?.strategies || [], fw = S.fw || {};
  const c = (s) => st.filter((x) => x.stage === s).length;
  const steps = [
    ["1", "Скринер", sc.evaluated ? `${nf(sc.evaluated, 0)} вариантов → выжило ${sc.n_survivors}` : "первый запуск с ближайшим прогоном"],
    ["2", "Строгая проверка", `${rs.counts?.done || 0} проверено · ${c("exploratory") + c("validated")} кандидатов`],
    ["3", "Форвард-тест", `${fw.book_size ?? 0} стратегий · ${fw.top?.trades || 0} сделок`],
    ["4", "Демо-торговля", S.desks?.summary ? `${S.desks.summary.coins} монет, на каждой своя стратегия` : `${(S.ov?.manifest?.sleeves || []).filter((s) => s.stage !== "closing").length} стратегий торгуют`],
    ["5", "Реальный счёт", `${S.ready?.passed ?? 0}/${S.ready?.total ?? 10} проверок · решаете вы`],
  ];
  $("#pipeline").innerHTML = steps.map(([n, t, d]) => `<div class="fstep"><span>шаг ${n}</span><b style="font-size:15px">${t}</b><span>${esc(d)}</span></div>`).join("");
}

// ---------------------------------------------------------------------------- графики
function lineChart(el, pts, fmtV, fmtT, label) {
  if (pts.length < 2) { el.innerHTML = `<div class="empty">${esc(label)}</div>`; return; }
  const W = el.clientWidth || 700, H = el.clientHeight || 260, L = 70, R = 12, T = 10, B = 26;
  let lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v));
  const pad = Math.max((hi - lo) * 0.15, Math.abs(hi) * 0.0005 || 0.001); lo -= pad; hi += pad;
  const t0 = pts[0].t, t1 = pts.at(-1).t;
  const X = (t) => L + (t - t0) / Math.max(t1 - t0, 1) * (W - L - R), Y = (v) => T + (hi - v) / (hi - lo) * (H - T - B);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join("");
  const area = `${line}L${X(t1).toFixed(1)},${H - B}L${X(t0).toFixed(1)},${H - B}Z`;
  const col = "#3987e5", gid = "g" + Math.random().toString(36).slice(2, 7);
  const ticks = [0, 1, 2, 3].map((k) => lo + (hi - lo) * (k + 0.5) / 4);
  const xt = [0, 0.25, 0.5, 0.75, 1].map((f) => t0 + (t1 - t0) * f);
  el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(label)}">
    <defs><linearGradient id="${gid}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".28"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>
    ${ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#2c2c2a"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end" class="num">${fmtV(v)}</text>`).join("")}
    ${xt.map((t, i) => `<text x="${X(t)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === 4 ? "end" : "middle"}">${fmtT(t, t1 - t0)}</text>`).join("")}
    <path d="${area}" fill="url(#${gid})"/><path d="${line}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"/>
    <line class="vx" y1="${T}" y2="${H - B}" stroke="#8f8e86" stroke-dasharray="3 3" visibility="hidden"/>
    <circle class="dot" r="4.5" fill="${col}" stroke="#1a1a19" stroke-width="2" visibility="hidden"/>
    <rect x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent" class="hit"/></svg>`;
  const svg = el.querySelector("svg"), vx = svg.querySelector(".vx"), dot = svg.querySelector(".dot"), hit = svg.querySelector(".hit");
  hit.addEventListener("mousemove", (e) => {
    const t = t0 + (e.clientX - svg.getBoundingClientRect().left - L) / (W - L - R) * (t1 - t0);
    let best = pts[0]; for (const p of pts) if (Math.abs(p.t - t) < Math.abs(best.t - t)) best = p;
    vx.setAttribute("x1", X(best.t)); vx.setAttribute("x2", X(best.t)); vx.setAttribute("visibility", "visible");
    dot.setAttribute("cx", X(best.t)); dot.setAttribute("cy", Y(best.v)); dot.setAttribute("visibility", "visible");
    showTip(e, `<b class="num">${fmtV(best.v)}</b><br><span class="dim">${new Date(best.t).toLocaleString("ru-RU")}</span>`);
  });
  hit.addEventListener("mouseleave", () => { hideTip(); vx.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); });
}
const fmtDate = (t, span) => { const d = new Date(t); return span > 2 * 864e5 ? d.toLocaleDateString("ru-RU", {day: "numeric", month: "short"}) : d.toLocaleTimeString("ru-RU", {hour: "2-digit", minute: "2-digit"}); };
function renderEquity() {
  if (S.tab !== "overview") return;
  // the system's own result marked to market every hour, with its drawdown (static/equity.js, /api/system/curve)
  if (window.EquityChart) { EquityChart.mount($("#eqChart")); return; }
  const sy = S.ov?.system;
  if (sy?.curve?.length) lineChart($("#eqChart"), sy.curve.map(([t, v]) => ({t: new Date(t).getTime(), v: +v})), (v) => sgnUsd(v), fmtDate, "Сделок системы пока нет.");
}

// ---------------------------------------------------------------------------- позиции
function sleeveOf(tag) { return (S.ov?.manifest?.sleeves || []).find((s) => s.id === tag) || (S.strats?.strategies || []).find((s) => s.id === tag); }
function renderPositions() {
  if (S.tab !== "overview" && S.tab !== "trades") return;
  if (S.err || S.ov?.demo_book?.open_positions == null) {
    $("#posSub").textContent = "";
    $("#positions").innerHTML = `<div class="empty">${S.err || S.ov ? "Данные о позициях недоступны" : "Загрузка…"}</div>`;
    return;
  }
  const open = S.ov?.open_trades || [];
  const ex = S.ov?.exposure || {};
  const bets = open.length && ex.eff_bets != null ? ` · ≈${ex.eff_bets.toLocaleString("ru-RU", {maximumFractionDigits: 1})} независимых ставок` +
    (ex.one_side_share != null ? `, ${Math.round(ex.one_side_share * 100)}% риска в одну сторону` : "") : "";
  const filled = S.ov.demo_book.open_positions;
  $("#posSub").textContent = open.length ? `${filled} открыто${open.length > filled ? ` · ждут исполнения ${open.length - filled}` : ""}${bets}` : "";
  const sg = S.ov?.signals, MR = {pair_busy: "монета занята другой стратегией", same_candle: "два сигнала на одной свече", paused: "пауза",
    side_count: "лимит позиций в одну сторону", explore_count: "лимит позиций разведки", open_risk: "лимит общего риска",
    side_risk: "лимит риска на сторону", explore_risk: "лимит риска разведки", not_entered: "не вошёл (лимит бота/размер)"};
  if ($("#sigLine")) $("#sigLine").textContent = sg && sg.signals ? `Сигналы за 7 дней: ${sg.signals}, исполнено ${sg.executed} (${Math.round(100 * sg.executed / sg.signals)}%)` +
    (Object.keys(sg.missed || {}).length ? ". Пропущены: " + Object.entries(sg.missed).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${MR[k] || k} — ${v}`).join(", ") : "") + "."
    : (S.ov?.signals_since ? "" : "Журнал сигналов начат — первые цифры появятся с первыми сигналами стратегий.");
  const pm = S.ov?.postmortem;
  if ($("#pmLine")) {
    const parts = [], usd = (v) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 0})} $`;
    if (pm?.stop?.n) parts.push(`стоп сработал ${pm.stop.n} раз, после этого цена развернулась к цели ${pm.stop.reversed}, стоп был прав ${pm.stop.confirmed}` +
      (pm.stop.open ? `, ещё неясно ${pm.stop.open}` : "") + (pm.stop.slipped ? `; исполнено хуже стопа ${pm.stop.slipped} раз (${usd(-pm.stop.slip_usd)})` : ""));
    for (const [k, name] of [["protective", "защитные выходы (стоп сдвинут в безубыток/прибыль)"], ["rule", "выходы по сигналу/времени"]]) {
      const b = pm?.[k];
      if (b?.n) parts.push(`${name} ${b.n}: ` + (b.done ? `против «держать до стопа или тейка» ${usd(b.saved_usd)} (лучше ${b.better}, хуже ${b.worse})` : "ещё неясно"));
    }
    if (pm?.take_profit?.n && pm.take_profit.avg_further_r != null) parts.push(`после тейка цена уходила дальше в среднем на ${pm.take_profit.avg_further_r.toLocaleString("ru-RU")}R`);
    $("#pmLine").textContent = parts.length ? `Работа над ошибками (30 дней): ${parts.join("; ")}. Выводы — от 30 случаев.` : "";
  }
  if (!open.length) { $("#positions").innerHTML = '<div class="empty">Открытых позиций нет.</div>'; return; }
  $("#positions").innerHTML = `<table><thead><tr><th>Монета</th><th>Стратегия</th><th class="r">P&L</th><th>Защита</th><th class="r">В сделке</th></tr></thead><tbody>${open.map((t) => {
    const sl = sleeveOf(t.enter_tag), short = !!t.is_short, entry = +t.open_rate, stop = +t.stop_loss_abs, amt = +t.amount || 0;
    const locked = stop && (short ? stop <= entry : stop >= entry);
    const atStop = stop ? (short ? entry - stop : stop - entry) * amt : null;
    const prot = !stop ? pill("нет данных о стопе", "warn") : locked ? pill(`прибыль зафиксирована ${sgnUsd(atStop)}`, "good") : pill(`риск до стопа ${usd(Math.abs(atStop))}`, "");
    const pr = +(t.profit_ratio ?? 0);
    return `<tr class="click" data-chart="${esc(t.pair)}" data-sid="${esc(t.enter_tag || "")}" data-tf="${esc(sl?.timeframe || "1h")}" data-t0="${new Date(t.open_date || 0).getTime() || ""}"><td><b>${esc(pair(t.pair))}</b> ${pill(short ? "шорт" : "лонг", short ? "crit" : "good")}<div class="dim mono">вход ${entry}</div></td>
      <td data-v="${esc(UI.code(t.enter_tag) || UI.method(t.enter_tag))}">${esc(UI.method(t.enter_tag, famName(sl?.family)))}<div class="dim mono">${UI.code(t.enter_tag) ? "#" + esc(UI.code(t.enter_tag)) : esc(t.enter_tag || "")}</div></td>
      <td class="r num"><span class="${cls(t.profit_abs)}">${sgnUsd(+t.profit_abs)}</span><div class="dim">${pct(pr)}</div></td>
      <td>${prot}<div class="dim mono">стоп ${stop || "—"}</div></td><td class="r num" data-v="${new Date(t.open_date || 0).getTime() ? (Date.now() - new Date(t.open_date).getTime()) / 6e4 : ""}">${dur(t.open_date)}</td></tr>`;
  }).join("")}</tbody></table>`;
  bindCharts("#positions");
}

// ---------------------------------------------------------------------------- стратегии (карточки)
const KIND = {trading: "Торгуют на демо", candidate: "Кандидаты", screen: "Автопоиск"};
const CHECK_SHORT = ["3 года", "соседи", "walk-fwd", "3 мес.", "Монте-Карло", "монеты", "не случайность"];
const curvePts = (curve) => (curve || []).map(([t, v]) => ({t: typeof t === "number" ? t : new Date(t).getTime(), v: +v})).filter((p) => isFinite(p.t) && isFinite(p.v));
function spark(curve) {
  const pts = curvePts(curve);
  if (pts.length < 2) return `<div class="spark dim" style="display:grid;place-items:center;font-size:11.5px">график появится после строгой проверки</div>`;
  const W = 300, H = 46, lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v)), t0 = pts[0].t, t1 = pts.at(-1).t;
  const X = (t) => (t - t0) / Math.max(t1 - t0, 1) * W, Y = (v) => 3 + (hi - v) / Math.max(hi - lo, 1e-9) * (H - 6);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join("");
  const col = pts.at(-1).v >= pts[0].v ? "#3fc23f" : "#e66767";
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" width="100%"><path d="${d}" fill="none" stroke="${col}" stroke-width="1.8" vector-effect="non-scaling-stroke"/></svg>`;
}
const met = (l, v, k = "") => `<div><span>${l}</span><b class="num ${k}">${v}</b></div>`;
function renderAutopilot() {
  const a = S.cards?.autopilot || {}, n = S.cards?.counts || {};
  const off = n.rejected ? ` Отсеяно строгой проверкой и не показано: ${n.rejected}.` : "";
  $("#autopilot").innerHTML = a.swing_tested == null
    ? `<b>Автопоиск Strategy Lab</b> запустится со следующим прогоном лаборатории: топ-15 монет, таймфреймы 2h–12h, ~3 года + последние 3 месяца. Сюда попадут только стратегии, прошедшие все проверки.${off}`
    : `<b>Автопоиск Strategy Lab</b> · ${ago(a.created)}: перебрано <b class="num">${nf(a.evaluated || 0, 0)}</b> вариантов на топ-монетах (2h–12h). ` +
      `Все 7 проверок прошли <b class="num">${a.swing_passed_checks ?? 0}</b>; для сравнения, на перемешанной истории (где закономерностей нет) тот же поиск «находит» <b class="num">${a.swing_decoy_survivors ?? 0}</b>. ` +
      `Принято (лучше случайности): <b class="num">${a.swing_survivors ?? 0}</b>, они покрывают <b class="num">${a.swing_coins_covered ?? 0}</b> монет. ` +
      `Принятые идут в строгую проверку с реальными издержками, затем торгуют на демо по всем монетам, где прошли.${off}`;
}
function renderCards() {
  if (S.tab !== "strategies" || !$("#cards")) return;  // the strategy base lives at /explorer
  renderAutopilot();
  const cs = S.cards?.cards || [], counts = S.cards?.counts || {};
  $("#filters").innerHTML = [["all", `Все · ${cs.length}`], ...Object.entries(KIND).map(([k, l]) => [k, `${l} · ${counts[k] || 0}`])]
    .map(([k, l]) => `<button data-f="${k}" class="${S.filter === k ? "on" : ""}">${esc(l)}</button>`).join("");
  document.querySelectorAll("#filters button").forEach((b) => b.onclick = () => { S.filter = b.dataset.f; renderCards(); });
  const list = cs.filter((c) => S.filter === "all" || c.kind === S.filter);
  if (!list.length) { $("#cards").innerHTML = `<div class="card empty">${S.filter === "screen" ? "Скринер запустится с ближайшим прогоном лаборатории и покажет здесь выживших." : "Пока пусто."}</div>`; return; }
  $("#cards").innerHTML = list.map((c) => {
    const o = c.oos || {};
    const ap = c.autopilot;
    if (ap) return `<div class="scard auto" data-i="${cs.indexOf(c)}">
      <div class="top"><div><div class="nm">${esc(c.title)}</div><div class="sub">${esc(c.pairs.slice(0, 5).map(pair).join(", "))}${c.pairs.length > 5 ? " +" + (c.pairs.length - 5) : ""} · ${esc(c.timeframe)}</div></div>${pill("автопоиск", "good")}</div>
      ${spark(c.curve)}
      <div class="mets">${met("Сделок/мес", ap.tpm ?? "—")}${met("PF 3 года", o.profit_factor ?? "—", (o.profit_factor || 0) >= 1 ? "pos" : "neg")}${met("За 3 года", o.total_return != null ? pct(o.total_return, 0) : "—", cls(o.total_return))}${met("3 мес.", o.last90_return != null ? pct(o.last90_return, 1) : "—", cls(o.last90_return))}</div>
      <div class="checks">${CHECK_SHORT.map((k) => pill("✓ " + k, "good")).join("")}</div>
      <div class="sub">${esc(c.status)}</div>
    </div>`;
    return `<div class="scard" data-i="${cs.indexOf(c)}">
      <div class="top"><div><div class="nm">${esc(c.title)}</div><div class="sub">${esc(c.pairs.slice(0, 4).map(pair).join(", "))}${c.pairs.length > 4 ? " +" + (c.pairs.length - 4) : ""} · ${esc(c.timeframe)}${c.external ? " · ваша" : ""}</div></div>${stagePill(c.kind === "screen" ? "exploratory" : c.stage)}</div>
      <div class="idea">${esc(c.idea)}</div>
      ${spark(c.curve)}
      <div class="mets">${met("Сделок", o.trades ?? "—")}${met("PF", o.profit_factor ?? "—", (o.profit_factor || 0) >= 1 ? "pos" : "neg")}${met("Доходность", o.total_return != null ? pct(o.total_return, 1) : "—", cls(o.total_return))}${met("Ровность", o.curve_r2 != null ? nf(o.curve_r2, 2) : "—")}</div>
      <div class="sub">${c.kind === "trading" ? `на демо: ${c.live?.trades ?? 0} сделок · ${c.live?.pnl != null ? sgnUsd(c.live.pnl) : "—"}` : c.why_not?.length ? "не прошла: " + esc(c.why_not.slice(0, 2).join("; ")) : esc(c.status)}</div>
    </div>`;
  }).join("");
  document.querySelectorAll(".scard").forEach((el) => el.onclick = () => openCard(cs[+el.dataset.i]));
}
function openAutopilot(c) {
  const ap = c.autopilot, o = c.oos || {};
  $("#dbody").innerHTML = `<h3>${esc(c.title)}</h3><div class="dim">${esc(c.pairs.map(pair).join(", "))} · ${esc(c.timeframe)} · ${pill("автопоиск", "good")} ${esc(c.status)}</div>
    <div class="box"><b>Суть стратегии.</b> ${esc(c.idea)}<br><b>Выходы и риск:</b> ${esc(c.exits)}; без плеча, на демо — малый риск на сделку.</div>
    <h2 style="margin:14px 0 6px">Капитал: ~3 года + последние 3 месяца</h2><div id="dChart" style="height:240px"></div>
    <div class="dim" style="font-size:12px;margin-top:4px">Серым — последний год (walk-forward) и последние 3 месяца: их подбор параметров не видел.</div>
    <h2 style="margin:14px 0 6px">Все проверки пройдены</h2>${ap.checks.map(([k, v]) => `<div class="chk"><i>✓</i><b>${esc(k)}</b><span>${esc(v)}</span></div>`).join("")}
    <h2 style="margin:14px 0 6px">Параметры входа</h2><div class="kv2">${Object.entries(c.params || {}).map(([k, v]) => `<div><span>${esc(k)}</span><b class="num">${esc(v)}</b></div>`).join("")}</div>
    <p class="howto">Что дальше: стратегия проходит строгую проверку во freqtrade (реальные комиссии и фандинг, 4 невиданных окна по 90 дней), затем торгует на демо по всем монетам из списка и проходит форвард-тест. Реальные деньги — только по вашему решению после всех проверок готовности.</p>`;
  $("#drawer").classList.add("open");
  lineChart($("#dChart"), curvePts(c.curve), (v) => pct(v - 1, 0), fmtDate, "Нет данных графика.");
  const svg = $("#dChart svg");
  if (svg && ap.wf_from) {  // shade the periods no search had seen
    const pts = curvePts(c.curve), t0 = pts[0].t, t1 = pts.at(-1).t, W = +svg.getAttribute("width"), H = +svg.getAttribute("height");
    const X = (t) => 70 + (t - t0) / Math.max(t1 - t0, 1) * (W - 82);
    const mk = (a, op) => `<rect x="${X(a)}" y="10" width="${Math.max(0, X(t1) - X(a))}" height="${H - 36}" fill="#8f8e86" opacity="${op}" pointer-events="none"/>`;
    svg.insertAdjacentHTML("afterbegin", mk(ap.wf_from, 0.08) + mk(ap.holdout_from, 0.12));
  }
}
function openCard(c) {
  if (c.autopilot) return openAutopilot(c);
  const o = c.oos || {}, cl = c.claimed;
  $("#dbody").innerHTML = `<h3>${esc(c.title)}</h3><div class="dim">${esc(c.pairs.map(pair).join(", "))} · ${esc(c.timeframe)} · ${stagePill(c.kind === "screen" ? "exploratory" : c.stage)} ${esc(c.status)}</div>
    <div class="box"><b>Суть стратегии.</b> ${esc(c.idea)}<br><b>Выходы и риск:</b> ${esc(c.exits)}; без плеча, риск на сделку на демо 0,1% капитала.</div>
    <h2 style="margin:14px 0 6px">Капитал на данных, которых подбор не видел</h2><div id="dChart" style="height:240px"></div>
    <div class="kv2">${[["Сделок", o.trades ?? "—"], ["Profit factor", o.profit_factor ?? "—"], ["Доходность", o.total_return != null ? pct(o.total_return, 1) : "—"],
      ["Макс. просадка", o.max_drawdown != null ? nf(o.max_drawdown * 100, 1) + "%" : "—"], ["Прибыльных сделок", o.win_rate != null ? nf(o.win_rate * 100, 0) + "%" : "—"],
      ["Шарп", o.sharpe ?? "—"], ["Ровность кривой (R²)", o.curve_r2 ?? "—"], ["Последние 3 мес.", o.last90_return != null ? pct(o.last90_return, 1) : "—"]]
      .map(([k, v]) => `<div><span>${k}</span><b class="num">${v}</b></div>`).join("")}</div>
    ${c.folds?.length ? `<h2 style="margin:14px 0 6px">Окна проверки (по 90 дней)</h2><div>${c.folds.map((f) => `<span class="pill ${f.ret > 0 ? "good" : "crit"}" style="margin:0 6px 6px 0">${esc(f.test || "")}: ${pct(f.ret, 1)} · ${f.trades ?? 0} сд.</span>`).join("")}</div>` : ""}
    ${c.why_not?.length ? `<div class="box" style="border-left-color:var(--crit)"><b>Почему не допущена к капиталу:</b> ${esc(c.why_not.join("; "))}.</div>` : ""}
    ${c.kind === "trading" ? `<div class="box" style="border-left-color:var(--good)"><b>На демо-счёте:</b> ${c.live?.trades ?? 0} сделок, P&L ${c.live?.pnl != null ? sgnUsd(c.live.pnl) : "—"}, PF ${c.live?.profit_factor ?? "—"}.</div>` : ""}
    ${cl ? `<div class="box" style="border-left-color:var(--warn)"><b>Ваш анализатор показывал:</b> ${pct(cl.total_return, 0)} за ${esc(cl.period)}, PF ${cl.profit_factor}, ${cl.trades} сделок, просадка ${nf(cl.max_drawdown * 100, 1)}% (плечо ${cl.leverage}×). Здесь — честная проверка той же логики без плеча.</div>` : ""}
    <h2 style="margin:14px 0 6px">Параметры входа</h2><div class="kv2">${Object.entries(c.params || {}).map(([k, v]) => `<div><span>${esc(k)}</span><b class="num">${esc(v)}</b></div>`).join("")}</div>
    <p class="howto">Как читать: «доходность» и «PF» — только по периоду, который подбор параметров не видел, после комиссий Bybit. Ровность 1,0 — идеально ровная линия вверх. На демо стратегия торгует, если прошла строгую проверку; на реальный счёт — только после форвард-теста и всех проверок готовности, и только по вашему решению.</p>`;
  $("#drawer").classList.add("open");
  lineChart($("#dChart"), curvePts(c.curve), (v) => pct(v - 1, 1), fmtDate, "График появится после строгой проверки этой стратегии.");
}
function closeDrawer() { $("#drawer").classList.remove("open", "wide"); if (S.chart) { S.chart.destroy(); S.chart = null; } if (S.bt) { S.bt.destroy(); S.bt = null; } }
$("#dx").onclick = closeDrawer;
if ($("#shade")) $("#shade").onclick = closeDrawer;
addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });
// one candle chart for a coin: demo trades + each strategy's backtest on history (static/chart.js)
function bindCharts(root) {  // rows with data-chart open the coin's chart focused on that trade
  document.querySelectorAll(`${root} tr[data-chart]`).forEach((tr) => tr.onclick = (e) => {
    if (e.target.closest("a,button")) return;
    const d = tr.dataset, focus = d.t0 ? {t0: +d.t0, t1: d.t1 ? +d.t1 : null} : null;
    openChart(d.chart, {tf: d.tf || "1h", sid: d.sid || null, focus, title: d.sid ? `${UI.code(d.sid) ? "#" + UI.code(d.sid) + " " : ""}${UI.method(d.sid, "")}` : ""});
  });
}
function openChart(pairName, o = {}) {
  if (S.chart) { S.chart.destroy(); S.chart = null; }
  if (S.bt) { S.bt.destroy(); S.bt = null; }
  $("#dbody").innerHTML = `<h3>${esc(pair(pairName))}${o.title ? ` · ${esc(o.title)}` : ""}</h3><div class="dim" style="margin:2px 0 10px">${o.sub || ""}</div><div id="coinChart"></div>` +
    (o.sid && !o.noBt ? `<h2 style="margin:18px 0 0">Бэктест стратегии на ${esc(pair(pairName))}</h2><div id="coinBt"></div>` : "") + (o.below || "");
  $("#drawer").classList.add("open", "wide");
  $("#drawer").scrollTop = 0;
  S.chart = TChart.mount($("#coinChart"), {pair: pairName, tf: o.tf || "1h", sid: o.sid, focus: o.focus, height: Math.max(340, Math.min(520, innerHeight - 300))});
  // every trade of the strategy's backtest under the chart; a click on one shows it on the chart (static/backtest.js)
  if (o.sid && !o.noBt && window.TBacktest) S.bt = TBacktest.mount($("#coinBt"), {sid: o.sid, pair: pairName, onTrade: (t) => S.chart && S.chart.goto(t)});
}

// ---------------------------------------------------------------------------- лаборатория
const STEPS = ["download", "hyperopt fold 1", "oos fold 1", "hyperopt fold 2", "oos fold 2", "hyperopt fold 3", "oos fold 3", "hyperopt fold 4", "oos fold 4", "robustness", "evaluated"];
function stepIndex(stage) { stage = String(stage || ""); const i = STEPS.findIndex((s) => stage.startsWith(s)); return i < 0 ? 0 : i; }
function stageText(p) {
  const st = String(p.stage || "");
  if (st.startsWith("hyperopt")) return `Подбор параметров на прошлом (окно ${st.replace("hyperopt fold ", "")})${p.epoch ? ` · эпоха ${p.epoch}/${p.epochs || "?"}` : ""}`;
  if (st.startsWith("oos")) return `Проверка на невиданных месяцах (окно ${st.replace("oos fold ", "")})`;
  return {download: "Загрузка истории Bybit", robustness: "Стресс-тест и устойчивость", evaluated: "Готово · ждёт сводки", failed: "Ошибка"}[st] || st;
}
function renderLab() {
  if (S.tab !== "lab") return;
  safe(renderAutopilot);
  const rs = S.rs || {}, lab = rs.lab || {}, exps = rs.experiments || [];
  const run = exps.filter((e) => e.status === "running" && e.progress?.remote && (!lab.run_id || e.progress.run_id == lab.run_id));
  const byJob = {}; for (const e of run) { const j = e.progress?.job ?? 0; if (!byJob[j] || e.created > byJob[j].created) byJob[j] = e; }
  const doneRun = run.filter((e) => e.progress?.stage === "evaluated").length;
  $("#labSub").textContent = labActive() ? `прогон ${lab.run_id || ""} · начат ${ago(lab.started)} · готово опытов: ${doneRun} · бюджет ${lab.budget_min || "?"} мин на вычислитель`
    : `последний прогон ${ago(lab.ts)} · всего прогонов ${lab.runs || 0} · опытов ${lab.experiments_total || 0}`;
  $("#lanes").innerHTML = [0, 1, 2, 3].map((j) => {
    const e = byJob[j];
    if (!e || !labActive()) return `<div class="lane idle"><div>Вычислитель ${j + 1}</div><div class="dim">${labActive() ? "запускается…" : "ждёт прогона"}</div></div>`;
    const p = e.progress || {}, k = stepIndex(p.stage), info = e.info || {};
    const why = info.screen ? "выживший из скринера" : info.external ? "ваша стратегия" : info.revalidates ? `перепроверка ${info.revalidates}` : info.refines ? `доработка ${info.refines}` : "новый поиск";
    return `<div class="lane"><div class="hd"><span>Вычислитель ${j + 1}</span><span class="mono">${esc(e.id)}</span></div>
      <div class="fam">${esc(famName(e.family))}</div><div class="meta">${e.pairs} монет · ${esc(why)}</div>
      <div class="steps">${STEPS.map((_, i) => `<i class="${i < k ? "d" : i === k ? "c" : ""}"></i>`).join("")}</div>
      <div class="stage">${esc(stageText(p))}</div>
      ${p.epochs && String(p.stage).startsWith("hyperopt") ? `<div class="bar"><i style="width:${Math.min(100, (p.epoch || 0) / p.epochs * 100)}%"></i></div>` : ""}
      <div class="best">${p.best_trades ? `лучший пока: ${p.best_trades} сделок, ${pct(p.best_profit)} на обучении` : ""}${p.budget_left_min != null ? ` · осталось ${Math.round(p.budget_left_min)} мин` : ""}</div></div>`;
  }).join("");
  [renderScreen, renderResults, renderFamilies, renderReadiness, renderLearn].forEach(safe);
}
function renderScreen() {
  const sc = S.scr || {}, top = sc.top || [];
  const tested = new Map((S.rs?.experiments || []).filter((e) => e.info?.screen).map((e) => [e.info.screen, e]));
  $("#scrSub").textContent = sc.evaluated ? `${nf(sc.evaluated, 0)} вариантов на ${sc.series} рядах «монета × таймфрейм» · выжило ${sc.n_survivors}${sc.expected_false != null ? ` (из них случайных ожидается ≈ ${nf(sc.expected_false, 1)})` : ""} · ${ago(sc.ts || sc.created)}` : "ваш движок Strategy Lab · первый запуск с ближайшим прогоном";
  if (!top.length) { $("#screen").innerHTML = `<div class="empty">${sc.evaluated ? "Ни один вариант не удержал прибыль с ровной кривой на невиданных данных." : "Скринер ещё не запускался. Он переберёт тысячи вариантов 10 стратегий вашего анализатора сразу на всех монетах (15m и 1h) и покажет здесь выживших."}</div>`; return; }
  const ex = (x) => `стоп ${x.sl}×ATR · ${x.tp ? "тейк " + x.tp + "R" : "без тейка"} · ${x.tr ? "трейлинг " + x.tr + "×ATR" : "без трейлинга"}`;
  $("#screen").innerHTML = `<table><thead><tr><th>Стратегия</th><th>Монета · ТФ</th><th class="r">Сделок</th><th class="r">PF</th><th class="r">Доходн.</th><th class="r">Просадка</th><th class="r">Ровность</th><th class="r">3 мес.</th><th>Строгая проверка</th></tr></thead><tbody>${top.map((x) => {
    const e = tested.get(x.id), v = e?.summary?.verdict;
    const wf = !e ? pill("в очереди", "") : e.status === "running" ? pill("идёт", "blue") : pill(`${{validated: "прошла", exploratory: "кандидат", rejected: "отсеяна"}[v] || v} · PF ${e.oos?.profit_factor ?? "—"}`, {validated: "good", exploratory: "warn", rejected: "crit"}[v] || "");
    return `<tr><td>${esc(x.name || famName(x.family))}<div class="dim mono">${esc(JSON.stringify(x.params))} · ${esc(ex(x.exits || {}))}</div></td>
      <td>${x.pairs?.length > 1 ? `${x.B?.coins ?? x.pairs.length} монет (лучшие: ${esc(x.pairs.slice(0, 3).map(pair).join(", "))})` : esc(pair(x.pair))} · ${esc(x.timeframe)}</td><td class="r num">${x.B?.trades ?? "—"}</td><td class="r num pos">${x.B?.pf ?? "—"}</td>
      <td class="r num ${cls(x.B?.net)}">${x.B?.net != null ? (x.B.net > 0 ? "+" : "") + nf(x.B.net, 1) + "%" : "—"}</td><td class="r num">${x.B?.dd != null ? nf(x.B.dd, 1) + "%" : "—"}</td>
      <td class="r num">${x.r2}</td><td class="r num ${cls(x.last90)}">${x.last90 > 0 ? "+" : ""}${x.last90}%</td><td>${wf}</td></tr>`;
  }).join("")}</tbody></table>
  <p class="dim" style="margin:8px 0 0;font-size:12px">Цифры скринера — бэктест вашего движка без плеча на всю сумму, с комиссиями и проскальзыванием, только на невиданных 40% истории. Потом каждую проверяют строже: 4 окна по 90 дней, двойные комиссии, поправка на число попыток; затем форвард-тест и демо.</p>`;
}
function renderResults() {
  const done = (S.rs?.experiments || []).filter((e) => e.status === "done").slice(0, 14);
  if (!done.length) { $("#results").innerHTML = `<div class="empty">Готовых проверок пока нет.</div>`; return; }
  const vp = (v) => pill({validated: "прошла", exploratory: "кандидат", rejected: "отсеяна"}[v] || v, {validated: "good", exploratory: "warn", rejected: ""}[v] || "");
  $("#results").innerHTML = `<table><thead><tr><th>Стратегия</th><th class="r">Сделок</th><th class="r">PF</th><th class="r">Шарп</th><th class="r">Просадка</th><th class="r">Ровность</th><th>Окна</th><th>Итог</th></tr></thead><tbody>${done.map((e) => {
    const o = e.oos || {}, f = e.folds || [];
    return `<tr><td>${esc(famName(e.family))}<div class="dim">${e.pairs} монет · ${esc(e.timeframe || "1h")} · ${ago(e.finished)}</div></td>
      <td class="r num">${o.trades ?? "—"}</td><td class="r num ${(o.profit_factor || 0) >= 1 ? "pos" : "neg"}">${o.profit_factor ?? "—"}</td>
      <td class="r num">${o.sharpe ?? "—"}</td><td class="r num">${o.max_drawdown != null ? nf(o.max_drawdown * 100, 1) + "%" : "—"}</td>
      <td class="r num">${o.curve_r2 != null ? nf(o.curve_r2, 2) : "—"}</td>
      <td title="каждый квадрат — одно окно 90 дней">${f.map((x) => `<span class="fold ${x.ret > 0 ? "p" : x.ret < 0 ? "n" : ""}" title="${esc(x.test)}: ${pct(x.ret)}, ${x.trades ?? 0} сделок"></span>`).join("")}</td>
      <td>${vp(e.summary?.verdict || "—")}</td></tr>`;
  }).join("")}</tbody></table>`;
}
const GN = {deflated_sharpe: "может быть удачей перебора", fold_consistency: "прибыльна не во всех окнах", trades: "мало сделок", profit_factor: "низкий PF", sharpe: "низкий Шарп", max_drawdown: "большая просадка", stress_pf: "не держит двойные комиссии", wfe: "хуже на новых данных", robustness: "неустойчивые параметры", monte_carlo: "Монте-Карло"};
function renderFamilies() {
  const fs = S.rs?.family_stats || {}, rows = Object.entries(fs);
  const m = Math.max(0.05, ...rows.map(([, v]) => Math.abs(v[1])));
  $("#families").innerHTML = rows.sort((a, b) => b[1][1] - a[1][1]).map(([f, [n, mean]]) => {
    const w = Math.abs(mean) / m * 50, left = mean >= 0 ? 50 : 50 - w;
    return `<div class="famrow"><span class="nm">${esc(famName(f))}</span><div class="dv"><i style="left:${left}%;width:${w}%;background:${mean >= 0 ? "var(--blue)" : "var(--crit)"}"></i></div><span class="val num">${nf(mean, 2)} · ${n}</span></div>`;
  }).join("");
  const gf = Object.entries(S.rs?.gate_failures || {}).sort((a, b) => b[1] - a[1]).slice(0, 5), gm = Math.max(1, ...gf.map((x) => x[1]));
  $("#gates").innerHTML = gf.map(([g, n]) => `<div class="famrow"><span class="nm">${esc(GN[g] || g)}</span><div class="bar"><i style="width:${n / gm * 100}%;background:#c3c2b7"></i></div><span class="val num">${n}</span></div>`).join("") || `<div class="empty">—</div>`;
}
function renderReadiness() {
  const r = S.ready || {};
  $("#rdSub").textContent = `${r.passed ?? 0}/${r.total ?? 10} · только рекомендация`;
  const RU = {forward_days: "Форвард после повышения", trades: "Закрытых сделок", diversified: "Независимых стратегий", t_stat: "Значимость по сделкам", t_daily: "Значимость по дням (с поправкой на связанность)", alpha: "Альфа сверх рынка (BTC)", profit_factor: "PF после поправки", drawdown: "Макс. просадка", stability: "Прибыльные трети периода", consistency: "Демо совпадает с проверкой"};
  $("#readiness").innerHTML = (r.checks || []).map((c) => `<div class="check"><span class="ic ${c.pass ? "ok" : "no"}">${c.pass ? "✓" : "·"}</span><span>${esc(RU[c.id] || c.title)}<div class="need">нужно ${esc(c.need)}</div></span><b class="num">${esc(c.value)}</b></div>`).join("")
    + `<p class="dim" style="margin:8px 0 0;font-size:11.5px">Система никогда не переключится на реальный счёт сама — только по вашему решению.</p>`;
}
function renderForward() {
  if (S.tab !== "lab") return;
  const f = S.fw || {}, t = f.top || {}, rest = f.rest || {}, p = f.persistence || {};
  const v = {works: ["Работает", "good"], not_working: ["Не работает", "crit"], inconclusive: ["Неясно", "warn"], early_positive: ["Ранний сигнал: скорее плюс", "blue"], early_negative: ["Ранний сигнал: скорее минус", "warn"], too_early: ["Копим данные", ""]}[f.verdict] || ["Копим данные", ""];
  const n = t.trades || 0, need = f.rules?.final_trades ?? 200;
  const row = (l, g) => `<tr><td>${l}</td><td class="r num">${g.strategies ?? 0}</td><td class="r num">${g.trades ?? 0}</td><td class="r num ${cls(g.pnl_pct)}">${g.pnl_pct != null ? (g.pnl_pct > 0 ? "+" : "") + nf(g.pnl_pct, 2) + "%" : "—"}</td><td class="r num">${g.pf ?? "—"}</td><td class="r num">${g.t_daily ?? "—"}</td></tr>`;
  const pers = p.experiments ? `Проверка на истории (${p.experiments} опытов): если первая половина невиданного периода была в плюсе, вторая была в плюсе в <b>${p.p_second_pos_if_first_pos != null ? Math.round(p.p_second_pos_if_first_pos * 100) + "%" : "—"}</b> случаев (после минусовой — в ${p.p_second_pos_if_first_neg != null ? Math.round(p.p_second_pos_if_first_neg * 100) + "%" : "—"}).` : "";
  $("#forward").innerHTML = `<div style="display:flex;gap:14px;align-items:center;margin-bottom:10px;flex-wrap:wrap">${pill(v[0], v[1])}<span>${n < 100 ? `Решение примем на ${need} сделках лучших стратегий (сейчас ${n}). Первая оценка — на 100 сделках и 7 днях.` : esc(f.text || "")}</span></div>
    <div class="bar" style="margin-bottom:12px"><i style="width:${Math.min(100, n / need * 100)}%"></i></div>
    <table><thead><tr><th>Группа (по оценке на истории)</th><th class="r">Стратегий</th><th class="r">Сделок на новых данных</th><th class="r">Доходность</th><th class="r">PF</th><th class="r">t по дням</th></tr></thead>
    <tbody>${row("Лучшая четверть — те, что лаборатория считает лучшими", t)}${row("Все остальные (контрольная группа)", rest)}${f.benchmark ? row("Эталон: простой тренд (TSMOM), параметры зафиксированы заранее", f.benchmark) : ""}${f.hypotheses && f.hypotheses.H1 ? row("Гипотеза H1: тренд 12 / 30 / 84 дня вместе (только в тени, не торгует)", f.hypotheses.H1) : ""}</tbody></table>
    ${f.vs_benchmark ? `<p style="margin:8px 0 0;font-size:12.5px">Лучшая четверть против эталона за ${f.vs_benchmark.days} дн.: ${nf(f.vs_benchmark.top_pct, 2)}% против ${nf(f.vs_benchmark.bench_pct, 2)}%, вероятность, что исследования лучше эталона, — <b class="num">${Math.round(f.vs_benchmark.p_top_better * 100)}%</b>. Это направление, а не вердикт: устойчивым считается значение выше 90% несколько недель подряд.</p>` : ""}
    ${t.alpha_t != null ? `<p class="dim" style="margin:8px 0 0;font-size:12px">Без учёта движения рынка: бета к BTC <b class="num">${t.beta}</b>, альфа <b class="num">${t.alpha_bp} bp/день</b> (t ${t.alpha_t}). Прибыль, которую объясняет рынок, — не заслуга стратегии.</p>` : ""}
    <p class="dim" style="margin:10px 0 0;font-size:12px">${f.book_size ?? 0} замороженных стратегий каждый прогон проверяются на свечах Bybit только после момента заморозки, с комиссиями и проскальзыванием. Правило решения записано заранее: «работает» = у лучшей четверти ≥ ${need} сделок за ≥ ${f.rules?.final_days ?? 90} дней, PF ≥ ${f.rules?.pf_works ?? 1.15} и t по дням ≥ ${f.t_needed ?? f.rules?.t_works ?? 2} (порог учитывает, что результат проверяется после каждого прогона: без этого «работает» выпадало бы случайно). ${pers}</p>`;
}
function renderGoals() {
  if (S.tab !== "overview") return;
  const RU = {forward: "Форвард-тест: лучшие стратегии в плюсе на новых данных", readiness: "Готовность к реальному счёту (все проверки)", validated: "Найти стратегию, прошедшую все строгие проверки",
    evidence: "Набрать сделки на демо", research: "Исследования: строгих проверок за 7 дней", pf: "Profit factor на демо ≥ 1,3 (≥ 30 сделок)", production: "Стратегий в основной торговле", return: "Капитал демо +10% (просадка < 15%)"};
  const U = (u) => u === "%" ? "%" : u === "trades" ? " сделок" : "";
  $("#goals").innerHTML = (S.goals?.goals || []).map((g) => `<div class="goal"><span class="t">${esc(RU[g.id] || g.title)}</span><b class="num">${esc(String(g.value).replace(" trades", ""))}<span class="dim"> / ${esc(String(g.target).replace(" trades", ""))}${String(g.target).includes("trades") ? " сделок" : U(g.unit)}</span></b>
    <div class="bar"><i style="width:${Math.round(Math.max(0, Math.min(1, g.progress)) * 100)}%;background:${g.progress >= 1 ? "var(--good)" : g.warning ? "var(--crit)" : "var(--blue)"}"></i></div></div>`).join("");
}
// журнал: сервер пишет по-английски (для отладки), пульт показывает по-русски
const famRe = (f) => famName(f.trim());
const RU_EVENTS = [
  [/^lab: experiment (\S+) started — (\S+) on (\d+) pairs \((.+)\)$/, (m) => `опыт ${m[1]} начат — ${famRe(m[2])} на ${m[3]} монетах (${m[4].replace("new search", "новый поиск").replace("refines", "доработка").replace("revalidates", "перепроверка")})`],
  [/^lab: experiment (\S+) failed: (.*)$/, (m) => `опыт ${m[1]} — ошибка: ${m[2]}`],
  [/^lab: GitHub research run (\S+) started \((\d+) CPUs, budget (\S+) min\)$/, (m) => `запущен прогон лаборатории ${m[1]} (${m[2]} ядер, бюджет ${m[3]} мин)`],
  [/^lab: universe refreshed on (\S+) — (\d+) pairs$/, (m) => `список монет обновлён (${m[1]}) — ${m[2]} монет`],
  [/^lab: batch (\S+) imported — (\d+) experiments, (\d+) new candidates.*$/, (m) => `сводка прогона ${m[1]}: ${m[2]} опытов, новых кандидатов: ${m[3]}`],
  [/^lab: forward test of (\d+) frozen strategies on unseen Bybit data — (\d+) forward trades$/, (m) => `форвард-тест: ${m[1]} стратегий проверено на новых данных — ${m[2]} сделок`],
  [/^autopilot: (\d+) configurations passed all seven checks, (\d+) beat the shuffled-history decoys \(decoys alone pass ([\d.]+)\), covering (\d+) coins.*$/, (m) => `автопоиск: ${m[1]} стратегий прошли 7 проверок, ${m[2]} оказались лучше случайности (на перемешанной истории проходит ${m[3]}), покрывают ${m[4]} монет → строгая проверка`],
  [/^screener: ([\d,]+) strategy combinations tested on (\d+) .* — (\d+) stayed.*$/, (m) => `скринер: проверено ${m[1].replace(/,/g, " ")} вариантов на ${m[2]} рядах — выжило ${m[3]} → строгая проверка`],
  [/^manifest v(\d+): (\d+) sleeves.*?(\d+) pairs.*$/, (m) => `торговый план v${m[1]}: ${m[2]} стратегий, ${m[3]} монет`],
  [/^(\S+) (long|short): stop moved to (\S+) — profit locked \+?\$?(\S+)$/, (m) => `${m[1]} ${m[2] === "long" ? "лонг" : "шорт"}: стоп перенесён на ${m[3]} — зафиксировано +${m[4]} $`],
  [/^synced (\d+) new closed demo trades$/, (m) => `учтено новых закрытых сделок: ${m[1]}`],
  [/^new learning \[(.+?)\] (.*)$/, (m) => `новый вывод [${m[1]}]: ${m[2]}`],
  [/^universe refreshed: (\d+) pairs \((.+)\)$/, (m) => `список монет обновлён: ${m[1]} (${m[2]})`],
  [/^real-money readiness (\d+)\/(\d+) checks.*$/, (m) => `готовность к реальному счёту: ${m[1]}/${m[2]} проверок`],
  [/^(\S+): (validated|exploratory|rejected) — OOS trades (\d+), PF (\S+).*$/, (m) => `${m[1]}: ${{validated: "прошла проверки", exploratory: "кандидат", rejected: "отсеяна"}[m[2]]} — ${m[3]} сделок, PF ${m[4]}`],
  [/^forward test: (.*)$/, (m) => `форвард-тест: ${m[1]}`],
  [/^manager started$/, () => "менеджер запущен"],
  [/^research mode: remote.*$/, () => "исследования идут в лаборатории на GitHub — сервер только торгует"],
  [/^started: (.*)$/, (m) => `система запущена: ${m[1]}`],
  [/^self-test PASSED.*$/, () => "самопроверка пройдена"],
  [/^execution test PASSED.*$/, () => "проверка исполнения пройдена: вход, стоп на бирже, выход"],
  [/^control action: (.*)$/, (m) => `действие с пульта: ${m[1]}`],
];
const ruEvent = (msg) => { for (const [re, f] of RU_EVENTS) { const m = re.exec(msg); if (m) return f(m); } return msg; };

// long internal ids in messages → the strategy's code ("#1047")
const withCodes = (msg) => String(msg).replace(/\b(?:b\d{8}-\d+-[a-z_]+-\d+|fw-[\w-]+|x[0-9a-f]{10}x?\d?)\b/g, (id) => UI.code(id) ? "#" + UI.code(id) : id);
function renderLog() {
  if (S.tab !== "overview" && S.tab !== "lab") return;
  const ev = S.ev?.events || S.ov?.events || [];
  const SRC = {research: "исследования", lifecycle: "отбор", strategy: "стратегия", manager: "менеджер", supervisor: "система", scanner: "рынок", risk: "риск", web: "пульт", learner: "обучение"};
  $("#log").innerHTML = ev.slice(0, 60).map((e) => `<div class="${esc(e.level)}"><time class="num">${esc((e.ts || "").slice(11, 16))}</time><span class="src">${esc(SRC[e.source] || e.source)}</span><span class="msg">${esc(withCodes(ruEvent(e.message)))}</span></div>`).join("") || `<div class="empty">тихо</div>`;
}
function renderLearn() {
  const ln = (S.ln?.learnings || []).filter((l) => l.active).slice(0, 25);
  $("#learn").innerHTML = ln.map((l) => `<div><time class="num">${esc((l.ts || "").slice(5, 10))}</time><span class="src">${esc(l.scope)}</span><span class="msg">${esc(l.insight)}</span></div>`).join("") || `<div class="empty">Пока нет выводов — они появляются из завершённых проверок и закрытых сделок.</div>`;
}


// ---------------------------------------------------------------------------- монеты: на каждой своя стратегия
const BUCKET = {active: ["активная", "good"], medium: ["средняя", ""], rare: ["редкая, точная", "warn"]};
const bucketPill = (b) => pill(...(BUCKET[b] || [b || "—", ""]));
const pfTxt = (v) => v == null ? "—" : v >= 99 ? "∞" : nf(v, 2);
function renderDesks() {
  if (S.tab !== "strategies" || !$("#desks")) return;
  const d = S.desks;
  if (!d) { $("#desks").innerHTML = `<div class="empty">Загрузка…</div>`; return; }
  const all = d.desks || [];
  const passed = (p) => p.luck || !!p.passed_at;
  const nLuck = all.filter((k) => (k.picks || []).some(passed)).length;
  $("#deskSub").textContent = `${all.length} монет в базе · ${nLuck} проходили экзамен · ${d.demo_book?.pairs ?? 0} с допуском на демо`;
  if ($("#addCoin")) $("#addCoin").hidden = !!d.passed_only;
  const q = (S.deskQ || "").trim().toUpperCase(), f = S.deskF || "all";
  safe(() => renderTradfi(d.tradfi || [], q, f));
  const keep = (k) => (!q || k.coin.toUpperCase().includes(q)) && (f === "all" || (f === "pos" && k.position) ||
    (f === "luck" && (k.picks || []).some(passed)) ||
    (f === "demo" && (k.picks || []).some((p) => p.demo_active)) ||
    (f === "closed" && (k.picks || []).some((p) => p.demo?.trades)));
  const rows = [];
  for (const k of all.filter(keep)) {
    const picks = k.picks.filter((p) => (f !== "demo" || p.demo_active) && (f !== "pos" || p.demo_position) &&
      (f !== "closed" || p.demo?.trades) && (f !== "luck" || passed(p)));
    (picks.length ? picks : [null]).forEach((p) => rows.push({k, p}));
  }
  if (!rows.length) { $("#desks").innerHTML = `<div class="empty">${all.length ? "Ничего не найдено." : "Столы ещё не назначены."}</div>`; return; }
  const code = (x) => x.code != null ? `#${esc(x.code)}` : "";
  const demoTxt = (dm) => dm && dm.trades ? `${dm.trades} · <span class="${cls(dm.pnl)}">${sgnUsd(dm.pnl)}</span>` : `<span class="dim">0</span>`;
  const luckTxt = (p) => {
    if (p.experimental) return pill("Экзамен не пройден", "warn");
    if (p.luck) return `<span class="luck">✓ прошла последний экзамен</span>`;
    if (p.passed_at) {
      const date = new Date(p.passed_at).toLocaleDateString("ru-RU", {timeZone: "Europe/Oslo"});
      return `<span class="luck" title="В последнем прогоне отметки нет">✓ проходила ${esc(date)}</span>`;
    }
    if (p.source === "engine" && p.manual) return `<span class="dim">допуск по выбору</span>`;
    if (p.source === "screen") return `<span class="dim" title="≈ ${p.luck_x ?? "—"} совпадений на перемешанной истории">без отметки</span>`;
    return `<span class="dim">прежняя база</span>`;
  };
  $("#desks").innerHTML = `<table><thead><tr><th>Монета</th><th>Стратегия</th>
    <th class="r">PF<br><span class="dim">история</span></th><th class="r">Доход в год<br><span class="dim">история</span></th>
    <th class="r">Прибыльных<br><span class="dim">история</span></th><th class="r">Просадка<br><span class="dim">история</span></th>
    <th class="r">Сделок в месяц<br><span class="dim">на монете</span></th><th>Проверка<br><span class="dim">на везение</span></th>
    <th class="r">Демо<br><span class="dim">сделок · P&L</span></th><th>Сейчас</th><th class="nosort"></th></tr></thead><tbody>${rows.map(({k, p}) => {
      const pos = p?.demo_position || (!p && k.position ? {...k.position, is_filled: true} : null);
      const now = (p?.demo_status ? pill(...(BOOK_STATUS[p.demo_status] || ["Нет допуска", ""])) : `<span class="dim">Нет допуска</span>`) +
        (pos ? ` ${demoPosition(pos)}` : "");
      const choose = d.passed_only ? "" : `<button class="btn" data-pick="${esc(k.pair)}">Выбрать</button>`;
      const tf = p?.timeframe || "1h";
      if (!p) return `<tr class="click" data-chart="${esc(k.pair)}" data-tf="1h"><td><b>${esc(k.coin)}</b></td><td class="dim">не торгует (выбрано: ничего)</td><td class="r">—</td><td class="r">—</td><td class="r">—</td><td class="r">—</td><td class="r">—</td><td>—</td><td class="r">—</td><td>${now}</td>
        <td>${choose}</td></tr>`;
      return `<tr class="click" data-chart="${esc(k.pair)}" data-tf="${esc(tf)}" data-sid="${esc(p.id)}"><td data-v="${esc(k.coin)}"><b>${esc(k.coin)}</b>${p.manual ? ` ${pill("ваш выбор", "good")}` : p.previous_choice ? ` ${pill("прежний выбор")}` : ""}</td>
        <td data-v="${esc(p.code ?? "")}"><a class="mono" href="/explorer#${esc(p.id)}">${code(p) || "—"}</a> ${esc(p.method)}${d.passed_only && !p.demo_active && p.luck && (k.picks || []).some(x => x.demo_active) ? ` ${pill("резерв")}` : ""}</td>
        <td class="r num ${p.pf != null && p.pf >= 1 ? "" : "neg"}" data-v="${p.pf ?? -1}">${p.pf != null ? nf(p.pf, 2) : "—"}</td>
        <td class="r num ${cls(p.ret_year)}" data-v="${p.ret_year ?? -1e9}">${p.ret_year != null ? (p.ret_year > 0 ? "+" : "") + nf(p.ret_year, 1) + "%" : "—"}</td>
        <td class="r num" data-v="${p.win ?? -1}">${p.win != null ? Math.round(p.win) + "%" : "—"}</td>
        <td class="r num" data-v="${p.max_dd ?? 9}">${p.max_dd != null ? nf(p.max_dd * 100, 1) + "%" : "—"}</td>
        <td class="r num" data-v="${p.per_month ?? -1}">${p.per_month != null ? nf(p.per_month, 1) : "—"}</td>
        <td data-v="${p.luck ? 2 : p.passed_at ? 1 : 0}">${luckTxt(p)}</td>
        <td class="r num" data-v="${p.demo?.pnl ?? 0}">${demoTxt(p.demo)}</td><td>${now}</td>
        <td>${choose}</td></tr>`;
    }).join("")}</tbody></table>`;
  document.querySelectorAll("#desks [data-pick]").forEach((b) => b.onclick = (e) => { e.stopPropagation(); openDeskChooser(b.dataset.pick); });
  document.querySelectorAll("#desks a").forEach((a) => a.onclick = (e) => e.stopPropagation());
  document.querySelectorAll("#desks tr[data-chart]").forEach((tr) => tr.onclick = () => {
    const k = all.find((x) => x.pair === tr.dataset.chart), p = (k?.picks || []).find((x) => x.id === tr.dataset.sid);
    openChart(tr.dataset.chart, {tf: tr.dataset.tf, sid: tr.dataset.sid || null, title: p ? `${p.code != null ? "#" + p.code + " " : ""}${p.method}` : "",
      sub: p ? `На этой монете по истории: PF ${p.pf != null ? nf(p.pf, 2) : "—"}, ${p.ret_year != null ? nf(p.ret_year, 1) + "% в год" : "—"}, ${p.per_month != null ? nf(p.per_month, 1) : "—"} сделок в месяц, просадка ${p.max_dd != null ? nf(p.max_dd * 100, 1) + "%" : "—"}.` : ""});
  });
}
// the TradFi lane: one row per instrument, its strategy's backtest year and demo record there
function renderTradfi(all, q, f) {
  const el = $("#tradfiDesks"); if (!el) return;
  const keep = (r) => (!q || r.coin.toUpperCase().includes(q) || String(r.name || "").toUpperCase().includes(q)) &&
    (f === "all" || (f === "pos" && r.position) || f === "demo" || (f === "closed" && r.demo?.trades));
  const rows = all.filter(keep);
  $("#tradfiH").style.display = all.length ? "" : "none";
  if (!rows.length) { el.innerHTML = all.length ? `<div class="empty">Ничего не найдено.</div>` : ""; return; }
  const kind = {stock: "акция / ETF", metal: "металл", energy: "нефть / газ"};
  el.innerHTML = `<div class="scroll"><table id="tradfiTable"><thead><tr><th>Инструмент</th><th>Стратегия</th>
    <th class="r">Сделок<br><span class="dim">бэктест</span></th><th class="r">PF<br><span class="dim">бэктест</span></th>
    <th class="r">Прибыльных<br><span class="dim">бэктест</span></th><th class="r">Доходность<br><span class="dim">бэктест</span></th>
    <th class="r">Просадка<br><span class="dim">бэктест</span></th><th class="r">Демо<br><span class="dim">сделок · P&L</span></th><th>Сейчас</th></tr></thead><tbody>${rows.map((r) => {
      const b = r.bt, dm = r.demo || {};
      const now = r.position ? `${pill(r.position.side === "short" ? "шорт" : "лонг", r.position.side === "short" ? "crit" : "good")} <span class="${cls(r.position.profit_abs)}">${sgnUsd(+r.position.profit_abs || 0)}</span>` : `<span class="dim">ждёт вход</span>`;
      return `<tr class="click" data-chart="${esc(r.pair)}" data-tf="${esc(r.timeframe || "4h")}" data-sid="${esc(r.id)}" data-t="${esc((r.code != null ? "#" + r.code + " " : "") + r.method)}">
        <td data-v="${esc(r.coin)}"><b>${esc(r.coin)}</b> <span class="dim">${esc(r.name && r.name !== r.coin ? r.name : "")}${r.kind ? " · " + esc(kind[r.kind] || r.kind) : ""}</span></td>
        <td>${r.code != null ? `<span class="mono">#${esc(r.code)}</span> ` : ""}${esc(r.method)}</td>
        <td class="r num">${b ? b.trades : `<span class="dim" title="Лаборатория посчитает бэктест в ближайших прогонах">ждёт</span>`}</td>
        <td class="r num">${b && b.pf != null ? nf(b.pf, 2) : "—"}</td><td class="r num">${b && b.trades ? Math.round(b.win) + "%" : "—"}</td>
        <td class="r num ${cls(b?.net)}">${b && b.trades ? (b.net > 0 ? "+" : "") + nf(b.net, 1) + "%" : "—"}</td>
        <td class="r num">${b && b.trades ? nf(b.dd, 1) + "%" : "—"}</td>
        <td class="r num" data-v="${dm.pnl ?? 0}">${dm.trades ? `${dm.trades} · <span class="${cls(dm.pnl)}">${sgnUsd(dm.pnl)}</span>` : `<span class="dim">0</span>`}</td><td>${now}</td></tr>`;
    }).join("")}</tbody></table></div>`;
  el.querySelectorAll("tr[data-chart]").forEach((tr) => tr.onclick = () =>
    openChart(tr.dataset.chart, {tf: tr.dataset.tf, sid: tr.dataset.sid, title: tr.dataset.t}));
}
if ($("#deskQ")) $("#deskQ").oninput = (e) => { S.deskQ = e.target.value; safe(renderDesks); };
document.querySelectorAll("#deskF button").forEach((b) => b.onclick = () => {
  document.querySelectorAll("#deskF button").forEach((x) => x.classList.toggle("on", x === b)); S.deskF = b.dataset.f; safe(renderDesks);
});
async function openDeskChooser(pairName) {
  $("#dbody").innerHTML = `<h3>${esc(pair(pairName))}: выбор стратегий</h3><div class="dim">Загрузка списка лучших стратегий для этой монеты…</div>`;
  $("#drawer").classList.add("open", "wide");
  let o;
  try { o = await api(`/api/desks/options?pair=${encodeURIComponent(pairName)}`); } catch (e) { $("#dbody").innerHTML += `<div class="neg">Ошибка: ${esc(e.message)}</div>`; return; }
  const opts = o.options || [];
  $("#dbody").innerHTML = `<h3>${esc(o.coin)}: лучшие стратегии на этой монете</h3>
    <div class="dim" style="margin:4px 0 10px;line-height:1.5">Все прошли проверки на истории. Все цифры — на ${esc(o.coin)}. Порядок — прибыль в месяц с поправкой на просадку.
      Отметьте любые (можно несколько: первая, давшая сигнал, займёт монету; можно ни одной — монета перестанет входить). Бот подхватит выбор в течение ~2 минут.
      Сортировка — по клику на заголовок.</div>
    ${opts.length ? `<div class="scroll" id="optTable"><table><thead><tr><th class="nosort">✓</th><th class="r">Место</th><th>Код</th><th>Метод</th><th class="r">Сделок в месяц</th>
      <th class="r">Прибыль в месяц</th><th class="r">Просадка</th><th class="r">Сделок в проверке</th><th>Где сейчас</th><th class="nosort"></th></tr></thead><tbody>${opts.map((x) => `<tr class="opt">
        <td><input type="checkbox" data-id="${esc(x.id)}" ${x.chosen ? "checked" : ""}></td><td class="r num">${x.rank}</td><td class="mono">#${esc(x.code ?? "—")}</td><td>${esc(x.method)}</td>
        <td class="r num">${nf(x.per_month, 1)}</td><td class="r num">${usd(x.pnl_month, 0)}</td><td class="r num">${nf(x.max_dd * 100, 1)}%</td>
        <td class="r num">${x.oos_trades}</td><td>${x.chosen ? pill("на этой монете", "good") : x.elsewhere ? esc("на " + x.elsewhere) : "—"}</td>
        <td><button class="btn" data-bt="${esc(x.id)}" data-tf="${esc(x.timeframe || "1h")}" data-t="${esc((x.code != null ? "#" + x.code + " " : "") + (x.method || ""))}">Бэктест</button></td></tr>`).join("")}</tbody></table></div>
      <div style="display:flex;gap:8px;margin-top:12px;align-items:center"><button class="btn on" id="optSave">Сохранить выбор</button><span class="dim" id="optMsg"></span></div>`
    : `<div class="empty">Для этой монеты нет стратегий, прошедших проверки (нужно ≥ 3 сделок на ней и прибыль на истории).</div>`}`;
  if (!opts.length) return;
  document.querySelectorAll("#optTable [data-bt]").forEach((b) => b.onclick = (e) => {
    e.preventDefault(); e.stopPropagation();
    openChart(pairName, {sid: b.dataset.bt, tf: b.dataset.tf, title: b.dataset.t,
      below: `<div style="margin-top:14px"><button class="btn" id="btBack">← к выбору стратегий ${esc(o.coin)}</button></div>`});
    $("#btBack").onclick = () => openDeskChooser(pairName);
  });
  $("#optSave").onclick = async () => {
    const ids = [...document.querySelectorAll("#optTable input:checked")].map((i) => i.dataset.id);
    if (!ids.length && !confirm(`Ни одной стратегии — ${o.coin} перестанет входить в сделки. Продолжить?`)) return;
    $("#optMsg").textContent = "Сохраняю…";
    try {
      const r = await fetch("/api/desks/set", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({pair: pairName, strategies: ids})});
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
      $("#optMsg").textContent = "Сохранено. Бот подхватит в течение ~2 минут.";
      S.desks = await api("/api/desks"); renderDesks();
    } catch (e) { $("#optMsg").textContent = "Ошибка: " + e.message; }
  };
}
async function openAddCoin() {
  $("#dbody").innerHTML = `<h3>Добавить монету</h3><div class="dim">Загрузка…</div>`;
  $("#drawer").classList.add("open", "wide");
  let c;
  try { c = (await api("/api/desks/coins")).coins || []; } catch (e) { $("#dbody").innerHTML += `<div class="neg">Ошибка: ${esc(e.message)}</div>`; return; }
  $("#dbody").innerHTML = `<h3>Монеты, для которых есть проверенные стратегии</h3><div class="dim" style="margin:4px 0 10px">Нажмите на монету, чтобы выбрать для неё стратегии.</div>
    <div class="scroll" id="coinTable"><table><thead><tr><th>Монета</th><th class="r">Стратегий в списке</th><th class="r">Лучшая прибыль/мес</th><th>Статус</th></tr></thead><tbody>${c.map((x) =>
      `<tr style="cursor:pointer" data-coin="${esc(x.pair)}"><td><b>${esc(x.coin)}</b></td><td class="r num">${x.options}</td><td class="r num">${usd(x.best_score, 0)}</td><td>${x.desk ? pill("уже торгует", "good") : "—"}</td></tr>`).join("")}</tbody></table></div>`;
  document.querySelectorAll("#coinTable [data-coin]").forEach((tr) => tr.onclick = () => openDeskChooser(tr.dataset.coin));
}
if ($("#addCoin")) $("#addCoin").onclick = openAddCoin;

// ---------------------------------------------------------------------------- сделки
function renderTrades() {
  if (S.tab !== "trades") return;
  const sl = (S.ov?.manifest?.sleeves || []).filter((s) => s.stage !== "closing");
  const byId = Object.fromEntries((S.strats?.strategies || []).map((x) => [x.id, x]));
  $("#slvSub").textContent = `${sl.length} стратегий в торговом манифесте`;
  $("#sleeves").innerHTML = sl.length ? `<table><thead><tr><th>Стратегия</th><th>Монеты</th><th class="r">Сделок на демо</th><th class="r">P&L</th></tr></thead><tbody>${sl.map((s) => {
    const lv = byId[s.id]?.live || {};
    return `<tr><td data-v="${esc(UI.code(s.id) || s.id)}"><span class="mono">${UI.code(s.id) ? "#" + esc(UI.code(s.id)) : esc(s.id)}</span> ${esc(UI.method(s.id, famName(s.family)))}</td>
      <td class="dim">${s.pairs.map(pair).join(", ")}</td><td class="r num">${lv.trades ?? 0}</td><td class="r num ${cls(lv.pnl)}">${lv.pnl != null ? sgnUsd(lv.pnl) : "—"}</td></tr>`;
  }).join("")}</tbody></table>` : `<div class="empty">Стратегии не развёрнуты.</div>`;
  const tr = S.trades?.closed || [];
  const tot = tr.reduce((a, t) => a + (+t.profit_abs || 0), 0), wins = tr.filter((t) => +t.profit_abs > 0).length;
  const RS = {stop_loss: "стоп", stoploss_on_exchange: "стоп на бирже", managed_stop: "защитный стоп", take_profit: "тейк", exit_signal: "сигнал выхода", time_exit: "по времени", custom_exit: "фиксация прибыли", force_exit: "вручную через бота", sold_on_exchange: "вручную на Bybit"};
  const hid = S.trades?.hidden || 0;
  const man = S.ov?.system?.manual || {}, mt = man.trades || [], mp = man.pending || [];
  $("#closedSub").textContent = (tr.length ? `${tr.length} сделок системы · ${Math.round(wins / tr.length * 100)}% прибыльных · ${sgnUsd(tot)}` : "") +
    (hid ? ` · скрыто ${hid} (до первой сделки текущей конфигурации ${S.trades?.system_since ? new Date(S.trades.system_since).toLocaleString("ru-RU", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}) : ""}, тесты, 2 сделки ошибки${mt.length ? `, ${mt.length} закрыты вручную` : ""})` : "");
  $("#closed").innerHTML = tr.length ? `<table><thead><tr><th>Закрыта</th><th>Монета</th><th>Стратегия</th><th class="r nosort">Вход → выход</th><th>Причина</th><th class="r">P&L</th><th class="r">%</th></tr></thead><tbody>${tr.slice(0, 60).map((t) => {
    const s = sleeveOf(t.sleeve_id);
    return `<tr class="click" data-chart="${esc(t.pair)}" data-sid="${esc(t.sleeve_id || "")}" data-tf="${esc(s?.timeframe || "1h")}" data-t0="${new Date(t.open_date || 0).getTime() || ""}" data-t1="${new Date(t.close_date || 0).getTime() || ""}"><td class="num" data-v="${esc(t.close_date || "")}">${esc((t.close_date || "").slice(5, 16).replace("T", " "))}</td><td><b>${esc(pair(t.pair))}</b> ${pill(t.is_short ? "шорт" : "лонг", t.is_short ? "crit" : "good")}</td>
      <td data-v="${esc(UI.code(t.sleeve_id) || t.sleeve_id)}">${esc(UI.method(t.sleeve_id, famName(s?.family)))}<div class="dim mono">${UI.code(t.sleeve_id) ? "#" + esc(UI.code(t.sleeve_id)) : esc(t.sleeve_id)}</div></td><td class="r num">${t.open_rate} → ${t.close_rate}</td><td>${esc(RS[t.exit_reason] || t.exit_reason)}</td>
      <td class="r num ${cls(t.profit_abs)}">${sgnUsd(+t.profit_abs)}</td><td class="r num ${cls(t.profit_ratio)}">${pct(+t.profit_ratio)}</td></tr>`;
  }).join("")}</tbody></table>` : `<div class="empty">Закрытых сделок пока нет.</div>`;
  // Owner, 30.11: positions closed by hand are told apart and never counted – listed here, apart
  if (mt.length || mp.length) $("#closed").innerHTML += `<h3 style="margin:14px 0 6px">Закрыты вручную — не входят ни в какую статистику <span class="sub">${mt.length} · ${sgnUsd(+man.pnl || 0)}</span></h3>` +
    (mp.length ? `<div class="dim" style="margin-bottom:6px">Найдено на Bybit, сверяется с ботом: ${mp.map((p) => `${esc(pair(p.pair))} ${p.side === "short" ? "шорт" : "лонг"} (${p.kind === "gone" ? "позиция закрыта" : "позиция уменьшена"})`).join(", ")}</div>` : "") +
    (mt.length ? `<table><thead><tr><th>Закрыта</th><th>Монета</th><th>Стратегия</th><th class="r nosort">Вход → выход</th><th>Как</th><th class="r">P&L</th><th class="r">%</th></tr></thead><tbody>${mt.map((t) => {
      const sid = t.strategy || "", s = sleeveOf(sid);
      return `<tr class="click" data-chart="${esc(t.pair)}" data-sid="${esc(sid)}" data-tf="${esc(s?.timeframe || "1h")}" data-t0="${new Date(t.open_date || 0).getTime() || ""}" data-t1="${new Date(t.close_date || 0).getTime() || ""}"><td class="num" data-v="${esc(t.close_date || "")}">${esc((t.close_date || "").slice(5, 16).replace("T", " "))}</td><td><b>${esc(pair(t.pair))}</b> ${pill(t.is_short ? "шорт" : "лонг", t.is_short ? "crit" : "good")}</td>
        <td data-v="${esc(UI.code(sid) || sid)}">${esc(UI.method(sid, famName(s?.family)))}<div class="dim mono">${UI.code(sid) ? "#" + esc(UI.code(sid)) : esc(sid)}</div></td><td class="r num">${t.open_rate} → ${t.close_rate}</td><td>${esc(RS[t.exit_reason] || "вручную")}</td>
        <td class="r num ${cls(t.profit_abs)}">${sgnUsd(+t.profit_abs)}</td><td class="r num ${cls(t.profit_ratio)}">${pct(+t.profit_ratio)}</td></tr>`;
    }).join("")}</tbody></table>` : "");
  bindCharts("#closed");
}

// ---------------------------------------------------------------------------- опрос данных
function safe(fn) { try { fn(); } catch (e) { console.warn(fn.name, e); } }
function renderEventLab() { if (window.EventLab) EventLab.render(); }
function renderSearch3() { if (window.Search3) Search3.render(); }
function renderFlow() { if (window.Flow) Flow.render(); }
function renderClassic() { if (window.Classic) Classic.render(); }
function renderAll() { [renderHeader, renderKpis, renderDemoNow, renderCompany, renderBrief, renderPipeline, renderEquity, renderPositions, renderForward, renderLog, renderCards, renderDesks, renderLab, renderEventLab, renderSearch3, renderFlow, renderClassic, renderTrades].forEach(safe); }
async function fast() {
  const [overview, research, desks] = await Promise.allSettled([api("/api/overview"), api("/api/research"),
    S.tab === "strategies" ? api("/api/desks") : null]);
  if (overview.status === "fulfilled") {
    Object.assign(S, {ov: overview.value, err: null, updated: new Date()});
  } else S.err = overview.reason.message;
  if (research.status === "fulfilled") S.rs = research.value;
  if (desks.status === "fulfilled" && desks.value) S.desks = desks.value;
  renderAll();
}
let lastSlow = 0;
async function slow() {
  if (Date.now() - lastSlow < 50000) return; lastSlow = Date.now();
  const get = (p) => api(p).catch(() => null);
  await UI.loadNames();  // code + method of every strategy for every table
  const [goals, ready, strats, trades, ln, fw, ev, scr, cards, ctx] = await Promise.all([get("/api/goals"), get("/api/readiness"), get("/api/strategies"), get("/api/trades?limit=200"),
    get("/api/learnings"), get("/api/forward"), get("/api/events?limit=60"), get("/api/screen"), get("/api/cards"), get("/api/context")]);
  Object.assign(S, Object.fromEntries(Object.entries({goals, ready, strats, trades, ln, fw, ev, scr, cards, ctx}).filter(([, v]) => v)));
  window.Autolab?.load();
  if (S.tab === "lab") await Promise.all([window.EventLab?.load(), window.Search3?.load(), window.Flow?.load(), window.Classic?.load()]);
  renderAll();
}
// a hidden tab (another tab in front, minimised window, phone screen off) does not poll:
// Railway bills every byte sent, and nobody is looking. Back in front → refresh at once.
async function tick() { if (document.hidden && window.__ready) return; await fast(); await slow(); window.__ready = true; }
document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
const startTab = (location.hash || "").slice(1);
if (["overview", "strategies", "lab", "trades", "office"].includes(startTab)) setTab(startTab);
tick(); setInterval(tick, 10000);
addEventListener("resize", () => safe(renderEquity));

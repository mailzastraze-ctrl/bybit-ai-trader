"use strict";
// Пульт управления: вся компания на одном экране, только реальные данные.
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const api = async (path) => {
  const r = await fetch(path, {cache: "no-store", signal: AbortSignal.timeout(16000)});
  if (!r.ok) throw new Error(r.status === 401 ? "Требуется вход" : "HTTP " + r.status);
  return r.json();
};
const S = {eqHours: 168, tab: "overview", period: "all", tradeAll: 0, tradeOffset: 0};
const tradePageSize = 50;
const timeZone = "Europe/Oslo";
const dateOf = (v) => {
  if (typeof v !== "string") return new Date(v ?? NaN);
  const iso = v.replace(" ", "T");
  return new Date(/[zZ]|[+-][0-9]{2}:[0-9]{2}$/.test(iso) ? iso : iso + (iso.length <= 10 ? "T00:00:00Z" : "Z"));
};
const timeOf = (v) => v == null ? "—" : dateOf(v).toLocaleTimeString("ru-RU", {timeZone, hour: "2-digit", minute: "2-digit"});
const dateTime = (v) => v == null ? "—" : dateOf(v).toLocaleString("ru-RU", {timeZone, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"});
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
const tip = $("#tip");
function showTip(e, html) { tip.innerHTML = html; tip.style.display = "block"; const x = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8); tip.style.left = x + "px"; tip.style.top = (e.clientY + 14) + "px"; }
const hideTip = () => { tip.style.display = "none"; };
function chip(id, state, text) { const c = $(id); c.className = "chip " + (state || ""); c.querySelector("span").textContent = text; }
const pill = (t, k = "") => `<span class="pill ${k}">${esc(t)}</span>`;
const labActive = () => { const lab = S.rs?.lab || {}; return lab.status && lab.status !== "end" && Date.now() - new Date(lab.ts || 0).getTime() < 4 * 3600e3; };

// ---------------------------------------------------------------------------- вкладки
function markSelection(selector, button) {
  document.querySelectorAll(selector + " button").forEach((b) => {
    b.classList.toggle("on", b === button);
    b.setAttribute("aria-pressed", String(b === button));
  });
}
function setTab(t) {
  S.tab = t;
  document.body.className = "t-" + t;
  const fr = $("#officeFrame");
  if (t === "office" && !fr.getAttribute("src")) fr.src = "/hq";
  document.querySelectorAll("#tabs button").forEach((b) => {
    const active = b.dataset.t === t;
    b.classList.toggle("on", active);
    if (active) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  try { history.replaceState(null, "", "#" + t); } catch (e) { /* ignore */ }
  window.scrollTo(0, 0);
  renderAll();
  tick();
}
document.querySelectorAll("#tabs button").forEach((b) => b.onclick = () => setTab(b.dataset.t));
document.querySelectorAll("[data-lab-target]").forEach((b) => b.onclick = () =>
  document.getElementById(b.dataset.labTarget)?.scrollIntoView({block: "start"}));

function renderHeader() {
  const ov = S.ov;
  chip("#chBot", S.err ? "warn" : ov?.bot_up ? "good" : ov ? "crit" : "",
    S.err ? "Данные недоступны" : ov?.bot_up ? "Бот онлайн" : ov ? "Бот не отвечает" : "Подключение");
  const rs = S.rs;
  const running = (rs?.experiments || []).filter((e) => e.status === "running" && e.progress?.stage !== "evaluated").length;
  $("#chLab").hidden = S.tab !== "lab";
  if (S.tab === "lab") chip("#chLab", labActive() ? "good" : rs?.paused ? "warn" : "",
    rs?.paused ? "Исследования на паузе" : labActive() ? "Опытов в работе: " + running : "Исследования");
  const paused = ov?.entries_paused, syncing = ov?.demo_book?.state === "syncing";
  $("#chRisk").hidden = !ov || !ov.bot_up || S.tab === "lab" || S.tab === "office";
  chip("#chRisk", ov?.kill_switch ? "crit" : paused || syncing ? "warn" : "good",
    ov?.kill_switch ? "Аварийная пауза" : paused ? "Входы на паузе" : syncing ? "Сверка списка" : "Входы разрешены");
}
const ageMs = (ts) => ts ? Math.max(0, Date.now() - dateOf(ts).getTime()) : Infinity;
const stale = (ts, minutes) => !(ageMs(ts) <= minutes * 60000);
const quote = (v, digits = 2) => v == null || !Number.isFinite(+v) ? "—" : nf(+v, digits) + " USDT";
const pnl = (v, digits = 2) => v == null || !Number.isFinite(+v) ? "—" :
  (v > 0 ? "+" : v < 0 ? "−" : "") + quote(Math.abs(v), digits);
const valueText = (n, d = 2) => n == null ? "—" : nf(n, d);
const percent = (v) => v == null ? "—" : nf(v * 100, 1) + "%";
function kpi(label, value, sub, tone = "") {
  return '<article class="kpi"><div class="l">' + esc(label) + '</div><div class="v num ' + tone + '">' +
    value + '</div><div class="s">' + esc(sub) + '</div></article>';
}
function renderKpis() {
  if (S.tab !== "overview") return;
  const o = S.ov, d = o?.company?.demo, b = o?.balance;
  const bd = b?.ts ? (stale(b.ts, 5) ? "Снимок устарел · " : "Снимок в ") + timeOf(b.ts) : "Ожидаем снимок от менеджера";
  const sync = o?.history_sync;
  $("#kpis").innerHTML = [
    kpi("Реализованный P&L", pnl(d?.closed_pnl), d ? d.closed + " " + plural(d.closed, "сделка", "сделки", "сделок") +
      " · с " + dateTime(d.since) : "Загрузка истории", cls(d?.closed_pnl)),
    kpi("Открытый P&L", pnl(S.err ? null : d?.open_pnl), d?.open_positions == null || S.err ? "Позиции недоступны" :
      d.open_positions + " " + plural(d.open_positions, "позиция", "позиции", "позиций") + " системы", cls(S.err ? null : d?.open_pnl)),
    kpi("Оценка демо-счёта", quote(b?.account_equity, 0), bd),
    kpi("Свободно в USDT", quote(b?.free, 0), sync?.ok === false ? "Синхронизация истории задержана" : bd),
  ].join("");
}
const plural = (n, a, b, c) => { const m = Math.abs(n) % 100, k = m % 10; return m > 10 && m < 20 ? c : k === 1 ? a : k >= 2 && k <= 4 ? b : c; };

// ---------------------------------------------------------------------------- компания в целом
const BOOK_STATUS = {ready: ["Допущена", "good"], paused: ["Пауза", "warn"], syncing: ["Сверка списка", "warn"],
  offline: ["Связь потеряна", "crit"], closing: ["Только выход", "warn"]};
const SIGNAL_REASON = {
  emitted: "Сигнал сформирован", accepted: "Допущен к отправке", pair_busy: "Актив занят", same_candle: "Конкурирующий сигнал",
  paused: "Входы на паузе", side_count: "Лимит на сторону", explore_count: "Лимит разведки", open_risk: "Лимит риска",
  side_risk: "Лимит риска на сторону", explore_risk: "Лимит риска разведки", inactive_pair: "Вход запрещён",
  not_entered: "Вход не подтверждён",
};
const EXIT_REASON = {
  stop_loss: "Стоп", stoploss_on_exchange: "Биржевой стоп", trailing_stop_loss: "Трейлинг-стоп",
  managed_stop: "Защитный стоп", take_profit: "Тейк-профит", exit_signal: "Сигнал выхода",
  time_exit: "Выход по времени", force_exit: "Вручную через бота", sold_on_exchange: "Закрытие на Bybit",
  emergency_exit: "Аварийное закрытие", liquidation: "Ликвидация", roi: "Выход по ROI",
};
function demoPosition(pos) {
  if (!pos) return "—";
  if (!pos.is_filled) return pill("Заявка в работе", "warn");
  const short = pos.side === "short";
  return `${pill(short ? "Шорт" : "Лонг", short ? "blue" : "good")} ${pos.leverage != null ? valueText(pos.leverage, 1) + "×" : ""}`;
}
function renderDemoNow() {
  if (!["overview", "strategies"].includes(S.tab)) return;
  const el = $("#demoNow"), book = S.ov?.demo_book;
  $("#demoNowSub").textContent = book ? `${book.strategies} с допуском · ${book.pairs} ${plural(book.pairs, "актив", "актива", "активов")}` : "";
  if (!book) { el.innerHTML = '<div class="empty">Загрузка…</div>'; return; }
  if (!book.rows.length) el.innerHTML = '<div class="empty">В списке нет стратегий с допуском или открытых позиций.</div>';
  else el.innerHTML = `<table><thead><tr><th>Актив · правило</th><th>Состояние</th><th>Последний сигнал</th>
    <th class="r">Сделок</th><th class="r">PnL</th><th class="r">PF</th><th class="r">Win Rate</th>
    <th class="r">Просадка</th><th class="r">Сделок/мес.</th></tr></thead><tbody>${book.rows.map((r) => {
      const v = r.periods[S.period] || {}, s = r.signal;
      const signal = s ? `<strong>${s.d === "short" ? "Шорт" : "Лонг"} · ${dateTime(s.ts)}</strong><div class="dim">${esc(SIGNAL_REASON[s.o] || s.o)}</div>` : '<span class="dim">—</span>';
      const scope = r.sides?.length ? r.sides.map((x) => x === "short" ? "шорт" : "лонг").join(" / ") : "";
      const rState = S.err ? "offline" : r.status;
      return `<tr><td><button class="link-button" data-pair="${esc(r.pair)}" data-sid="${esc(r.id)}" data-tf="${esc(r.timeframe)}"><strong>${esc(r.coin)}</strong></button>
        <div class="dim">${r.id ? `<a href="/explorer#${encodeURIComponent(r.id)}">${esc(r.method)}</a>` : esc(r.method)}
        ${scope ? " · " + esc(scope) : ""}</div></td>
        <td>${pill(...(BOOK_STATUS[rState] || ["Неизвестно", ""]))}${r.position && !S.err ? `<div class="table-note">${demoPosition(r.position)}</div>` : ""}</td>
        <td>${signal}</td><td class="r num">${v.closed ?? 0}</td><td class="r num ${cls(v.pnl)}">${pnl(v.pnl ?? 0)}</td>
        <td class="r num">${v.no_losses ? "∞" : valueText(v.pf)}</td><td class="r num">${percent(v.win_rate)}</td>
        <td class="r num">${quote(v.drawdown)}</td><td class="r num">${valueText(v.trades_month, 1)}</td></tr>`;
    }).join("")}</tbody></table>`;
  el.querySelectorAll("button[data-pair]").forEach((b) => b.onclick = () =>
    openChart(b.dataset.pair, {sid: b.dataset.sid || null, tf: b.dataset.tf || "1h"}));
  $("#strategyNote").textContent = "Показатели рассчитаны по закрытым сделкам системы. Просадка в USDT." +
    (S.ov.signal_ts ? " Журнал входов · " + dateTime(S.ov.signal_ts) : "");
}
document.querySelectorAll("#strategyPeriod button").forEach((button) => button.onclick = () => {
  S.period = button.dataset.period;
  markSelection("#strategyPeriod", button);
  renderDemoNow();
});

function renderCompany() {
  const report = S.ov?.company, d = report?.demo, b = S.ov?.demo_book;
  if (S.tab === "overview") {
    const stat = (label, value) => `<div><dt>${label}</dt><dd class="num">${value}</dd></div>`;
    if (d && b) $("#company").innerHTML = `<dl class="history-summary">
      ${stat("Profit Factor", d.pf == null && d.wins ? "∞" : valueText(d.pf))}
      ${stat("Win Rate", percent(d.win_rate))}
      ${stat("Просадка по закрытиям", quote(d.closed_drawdown))}
      ${stat("Выделение на вход", b.margin_fraction ? `1/${b.pairs} · до ${valueText(b.target_leverage, 1)}×` : "—")}
      ${stat("Расчётная маржа", quote(b.target_margin, 0))}
      ${stat("Расчётный номинал", quote(b.target_notional, 0))}
    </dl><p class="table-note">${b.sizing_ts ? "База — капитал из кошелька бота · " + timeOf(b.sizing_ts) : "Ожидаем снимок капитала для расчёта маржи."}</p>`;
  }
  const el = $("#strategyTests");
  if (S.tab !== "strategies") { el.innerHTML = ""; return; }
  if (!report?.roster_confirmed || !report.rows.length) {
    el.innerHTML = '<p class="table-note">Бэктесты появятся после подтверждения списка стратегий ботом.</p>';
    return;
  }
  const opened = el.querySelector("details")?.open;
  el.innerHTML = `<details class="result-history"${opened ? " open" : ""}><summary>Бэктесты допущенных стратегий <span class="dim">${report.tested} из ${report.rows.length}</span></summary>
    <div class="scroll"><table><thead><tr><th>Стратегия</th><th>ТФ</th><th>Сделок/мес.</th><th>PF</th><th>Просадка</th><th>Сделок за 90 дней</th><th>PF за 90 дней</th></tr></thead>
    <tbody>${report.rows.map((row) => `<tr><td><b>${esc(row.coin)}</b><span class="result-method">${esc(row.method)}</span></td>
      <td>${esc(row.timeframe || "—")}</td><td>${valueText(row.test?.trades_month, 1)}</td><td>${valueText(row.test?.pf)}</td>
      <td>${row.test?.drawdown_pct == null ? "—" : valueText(row.test.drawdown_pct, 1) + "%"}</td>
      <td>${valueText(row.test?.recent_trades, 0)}</td><td>${valueText(row.test?.recent_pf)}</td></tr>`).join("")}</tbody></table></div></details>`;
}

function renderBrief() {
  if (S.tab !== "overview") return;
  const o = S.ov, a = $("#attention");
  $("#freshness").textContent = o?.ts ? `Снимок в ${timeOf(o.ts)} · Осло${S.err ? " · связь потеряна" : ""}` : "Загрузка данных…";
  const notes = [];
  if (S.err) notes.push(S.err);
  if (o && !o.positions_available) notes.push("Freqtrade не вернул позиции. Состояние позиций неизвестно.");
  if (o?.history_sync?.ok === false || (o?.history_sync?.ts && stale(o.history_sync.ts, 5))) notes.push("История закрытых сделок ожидает сверки.");
  if (o?.reconciliation?.stale || o?.reconciliation_flags?.length) notes.push("Есть замечания к сверке с Bybit. Проверьте данные позиций.");
  const unprotected = (o?.open_trades || []).filter((t) => t.is_filled && t.exchange_stop === false);
  if (!S.err && unprotected.length) notes.push("Freqtrade не видит биржевые стопы: " + unprotected.map((t) => pair(t.pair)).join(", ") + ".");
  if (o?.parity?.alarm) notes.push("Лаборатория зафиксировала расхождения между движком и исполнителем.");
  a.innerHTML = notes.map((t) => '<div class="it warn">' + esc(t) + '</div>').join("");
  a.hidden = !notes.length;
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
function lineChart(el, pts, fmtV, fmtT, label, step = false) {
  if (pts.length < 2) { el.innerHTML = `<div class="empty">${esc(label)}</div>`; return; }
  const W = el.clientWidth || 700, H = el.clientHeight || 260, L = 70, R = 12, T = 10, B = 26;
  let lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v));
  const pad = Math.max((hi - lo) * 0.15, Math.abs(hi) * 0.0005 || 0.001); lo -= pad; hi += pad;
  const t0 = pts[0].t, t1 = pts.at(-1).t;
  const X = (t) => L + (t - t0) / Math.max(t1 - t0, 1) * (W - L - R), Y = (v) => T + (hi - v) / (hi - lo) * (H - T - B);
  const line = pts.map((p, i) => {
    const x = X(p.t).toFixed(1), y = Y(p.v).toFixed(1);
    return i ? (step ? `H${x}V${y}` : `L${x},${y}`) : `M${x},${y}`;
  }).join("");
  const area = `${line}L${X(t1).toFixed(1)},${H - B}L${X(t0).toFixed(1)},${H - B}Z`;
  const col = "#65d4ba", gid = "g" + Math.random().toString(36).slice(2, 7);
  const ticks = [0, 1, 2, 3].map((k) => lo + (hi - lo) * (k + 0.5) / 4);
  const xt = (W < 500 ? [0, 0.5, 1] : [0, .25, .5, .75, 1]).map((f) => t0 + (t1 - t0) * f);
  el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(label)}">
    <defs><linearGradient id="${gid}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".28"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>
    ${ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end" class="num">${fmtV(v)}</text>`).join("")}
    ${xt.map((t, i) => `<text x="${X(t)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === xt.length - 1 ? "end" : "middle"}">${fmtT(t, t1 - t0)}</text>`).join("")}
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
    showTip(e, `<b class="num">${fmtV(best.v)}</b><br><span class="dim">${dateTime(best.t)}</span>`);
  });
  hit.addEventListener("mouseleave", () => { hideTip(); vx.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); });
}
const fmtDate = (t, range) => range > 2 * 864e5
  ? new Date(t).toLocaleDateString("ru-RU", {timeZone, day: "numeric", month: "short"}) : timeOf(t);
function renderEquity() {
  if (S.tab !== "overview") return;
  const sy = S.ov?.system, now = dateOf(S.ov?.ts).getTime() || Date.now();
  const start = dateOf(sy?.since).getTime();
  const cutoff = S.eqHours ? Math.max(start, now - S.eqHours * 3600e3) : start;
  const pts = curvePts(sy?.open && sy.open_pnl != null && sy.curve?.length ? sy.curve.slice(0, -1) : sy?.curve);
  const selected = pts.filter((p) => p.t > cutoff && p.t <= now);
  const base = pts.findLast((p) => p.t <= cutoff)?.v ?? 0;
  const hasHistory = sy?.closed > 0 && Number.isFinite(cutoff) && now > cutoff;
  const points = hasHistory ? [{t: cutoff, v: base}, ...selected, {t: now, v: selected.at(-1)?.v ?? base}] : [];
  lineChart($("#eqChart"), points, (v) => nf(v, 2), fmtDate,
    S.ov ? "Закрытых сделок на текущем этапе пока нет." : "Загрузка истории…", true);
  $("#eqSub").textContent = hasHistory ? "Реализованный P&L, USDT · с " + dateTime(sy.since) : "";
}
document.querySelectorAll("#eqRange button").forEach((b) => b.onclick = () => {
  markSelection("#eqRange", b);
  S.eqHours = +b.dataset.h;
  renderEquity();
});

function sleeveOf(tag) { return (S.ov?.manifest?.sleeves || []).find((s) => s.id === tag); }
function renderPositions() {
  if (!["overview", "trades"].includes(S.tab)) return;
  const o = S.ov, open = o?.open_trades || [], available = o?.positions_available && !S.err;
  const positions = open.filter((t) => t.is_filled).length;
  const pending = open.length - positions;
  $("#posSub").textContent = available ? `${positions} ${plural(positions, "позиция", "позиции", "позиций")} · ` +
    `${pending} ${plural(pending, "заявка", "заявки", "заявок")} в работе` : "";
  const check = o?.sigcheck, sig = $("#sigLine");
  sig.hidden = !check?.ts;
  if (check?.ts) {
    const covered = check.requested_coins == null ? String(check.coins) : check.coins + "/" + check.requested_coins;
    sig.textContent = `Сверка сигналов за 24 ч · ${covered} активов · исполнено ${check.taken} · занято ${check.busy} · отклонено ${check.blocked ?? 0} · ждут ${check.pending ?? 0} · пропущено ${check.missed} · ${dateTime(check.ts)}`;
  }
  if (!available || !open.length) {
    $("#positions").innerHTML = '<div class="empty">' + (available ? "Открытых позиций и заявок нет." :
      (o ? "Текущие позиции недоступны." : "Загрузка позиций…")) + '</div>';
    return;
  }
  $("#positions").innerHTML = `<table><thead><tr><th>Актив · сторона</th><th>Стратегия · время</th><th class="r">Плечо · маржа</th>
    <th class="r">Цена входа</th><th>Стоп</th><th>Ордер выхода</th><th class="r">Открытый P&L</th></tr></thead><tbody>${open.map((t) => {
    const sl = sleeveOf(t.enter_tag), short = !!t.is_short;
    const when = dateOf(t.open_date).getTime();
    const order = t.exit_order_price != null
      ? `${esc(EXIT_REASON[t.exit_order_reason] || t.exit_order_reason || "Заявка")} <div class="dim num">${esc(t.exit_order_price)}</div>` : "—";
    const stop = !t.is_filled ? "—" : t.exchange_stop ? pill("На бирже", "good") : pill("Не подтверждён", "warn");
    const mark = t.is_filled ? pnl(t.profit_abs) : "—";
    return `<tr class="click" data-chart="${esc(t.pair)}" data-sid="${esc(t.enter_tag)}" data-tf="${esc(sl?.timeframe || "1h")}" data-t0="${when || ""}">
      <td><b>${esc(pair(t.pair))}</b> ${pill(short ? "Шорт" : "Лонг", short ? "blue" : "good")}
        ${t.is_filled ? "" : `<div class="dim">Заявка в работе</div>`}</td>
      <td>${esc(UI.method(t.enter_tag, famName(sl?.family)))}<div class="dim">${dateTime(t.open_date)}${t.external_intervention ? " · внешнее изменение" : ""}</div></td>
      <td class="r num">${t.leverage == null ? "—" : valueText(t.leverage, 1) + "×"}<div class="dim">${quote(t.stake_amount)}</div></td>
      <td class="r num">${esc(t.open_rate ?? "—")}</td><td>${stop}${t.is_filled && t.stop_loss_abs > 0 ? `<div class="dim num">${esc(t.stop_loss_abs)}</div>` : ""}</td>
      <td>${order}</td><td class="r num ${cls(t.profit_abs)}">${mark}<div class="dim">${t.is_filled ? pct(t.profit_ratio) : ""}</div></td></tr>`;
  }).join("")}</tbody></table>`;
  bindCharts("#positions");
}

// ---------------------------------------------------------------------------- стратегии (карточки)
const curvePts = (curve) => (curve || []).map(([t, v]) => ({t: typeof t === "number" ? t : new Date(t).getTime(), v: +v})).filter((p) => isFinite(p.t) && isFinite(p.v));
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
function closeDrawer() { $("#drawer").classList.remove("open", "wide"); if (S.chart) { S.chart.destroy(); S.chart = null; } if (S.bt) { S.bt.destroy(); S.bt = null; } }
$("#dx").onclick = closeDrawer;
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
  const nLuck = all.filter((k) => (k.picks || []).some((p) => p.luck)).length;
  $("#deskSub").textContent = `${all.length} монет в базе · ${nLuck} с отметкой экзамена · ${d.demo_book?.pairs ?? 0} с допуском на демо`;
  if ($("#addCoin")) $("#addCoin").hidden = !!d.passed_only;
  const q = (S.deskQ || "").trim().toUpperCase(), f = S.deskF || "all";
  safe(() => renderTradfi(d.tradfi || [], q, f));
  const keep = (k) => (!q || k.coin.toUpperCase().includes(q)) && (f === "all" || (f === "pos" && k.position) ||
    (f === "luck" && (k.picks || []).some((p) => p.luck)) ||
    (f === "demo" && ((k.picks || []).some((p) => p.demo_active || p.demo_position) || k.position)) ||
    (f === "closed" && (k.picks || []).some((p) => p.demo?.trades)));
  const rows = [];
  for (const k of all.filter(keep)) {
    const picks = k.picks.filter((p) => (f !== "demo" || p.demo_active || p.demo_position) && (f !== "closed" || p.demo?.trades));
    (picks.length ? picks : [null]).forEach((p) => rows.push({k, p}));
  }
  if (!rows.length) { $("#desks").innerHTML = `<div class="empty">${all.length ? "Ничего не найдено." : "Столы ещё не назначены."}</div>`; return; }
  const code = (x) => x.code != null ? `#${esc(x.code)}` : "";
  const demoTxt = (dm) => dm && dm.trades ? `${dm.trades} · <span class="${cls(dm.pnl)}">${sgnUsd(dm.pnl)}</span>` : `<span class="dim">0</span>`;
  const luckTxt = (p) => p.luck ? `<span class="luck" title="Результат на истории лучше, чем у стратегий, найденных на перемешанной истории (≤ 20% везения)">✓ прошла</span>`
    : p.source === "screen" ? `<span class="dim" title="Такой же результат находится и на перемешанной истории (≈ ${p.luck_x ?? "—"} совпадений на копию)">не лучше случая</span>` : `<span class="dim" title="Стратегия из прежней базы (проверка вперёд по году)">прежняя база</span>`;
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
      return `<tr class="click" data-chart="${esc(k.pair)}" data-tf="${esc(tf)}" data-sid="${esc(p.id)}"><td data-v="${esc(k.coin)}"><b>${esc(k.coin)}</b>${p.manual ? ` ${pill("ваш выбор", "good")}` : ""}</td>
        <td data-v="${esc(p.code ?? "")}"><a class="mono" href="/explorer#${esc(p.id)}">${code(p) || "—"}</a> ${esc(p.method)}${d.passed_only && !p.demo_active && p.luck && (k.picks || []).some(x => x.demo_active) ? ` ${pill("резерв")}` : ""}</td>
        <td class="r num ${p.pf != null && p.pf >= 1 ? "" : "neg"}" data-v="${p.pf ?? -1}">${p.pf != null ? nf(p.pf, 2) : "—"}</td>
        <td class="r num ${cls(p.ret_year)}" data-v="${p.ret_year ?? -1e9}">${p.ret_year != null ? (p.ret_year > 0 ? "+" : "") + nf(p.ret_year, 1) + "%" : "—"}</td>
        <td class="r num" data-v="${p.win ?? -1}">${p.win != null ? Math.round(p.win) + "%" : "—"}</td>
        <td class="r num" data-v="${p.max_dd ?? 9}">${p.max_dd != null ? nf(p.max_dd * 100, 1) + "%" : "—"}</td>
        <td class="r num" data-v="${p.per_month ?? -1}">${p.per_month != null ? nf(p.per_month, 1) : "—"}</td>
        <td data-v="${p.luck ? 1 : 0}">${luckTxt(p)}</td>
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
function executionCosts(t) {
  const c = t.costs || {};
  const amount = (v, currency) => v == null ? null : valueText(v, 4) + (currency ? " " + esc(currency) : "");
  const fees = [amount(c.fee_open_cost, c.fee_open_currency), amount(c.fee_close_cost, c.fee_close_currency)];
  const parts = [];
  if (fees.some(Boolean)) parts.push("Комиссии " + (fees[0] || "—") + " / " + (fees[1] || "—"));
  if (c.funding_fees != null) parts.push("Funding " + pnl(c.funding_fees, 4));
  const deviation = (fill, requested, buy) => {
    if (!(fill > 0 && requested > 0)) return "—";
    const bps = (fill / requested - 1) * 10000 * (buy ? 1 : -1);
    return (bps > 0 ? "+" : "") + valueText(bps, 1);
  };
  if (c.open_rate_requested > 0 || c.close_rate_requested > 0) parts.push(`Откл. от заявки ${deviation(t.open_rate, c.open_rate_requested, !t.is_short)} / ${deviation(t.close_rate, c.close_rate_requested, t.is_short)} б.п.`);
  return parts.length ? parts.join("<br>") : "—";
}
function tradeTable(rows, mode) {
  if (!rows.length) return '<div class="empty">Сделок в этой выборке пока нет.</div>';
  return `<table><thead><tr><th>Закрыта · Осло</th><th>Актив</th><th>Стратегия</th>
    <th class="r nosort">Цена входа → выхода</th><th>Причина закрытия</th><th class="r">Чистый P&L</th>
    ${mode === "costs" ? '<th class="nosort">Издержки · вход / выход</th>' : ""}</tr></thead><tbody>${rows.map((t) => {
    const sid = t.strategy || t.sleeve_id || "", sl = sleeveOf(sid);
    const closed = dateOf(t.close_date).getTime();
    const opened = dateOf(t.open_date).getTime();
    const method = UI.method(sid, sl ? famName(sl.family) : sid);
    return `<tr class="click" data-chart="${esc(t.pair)}" data-sid="${esc(sid)}" data-tf="${esc(sl?.timeframe || UI.names[sid]?.tf || "1h")}"
      data-t0="${opened || ""}" data-t1="${closed || ""}"><td class="num" data-v="${closed || ""}">${dateTime(t.close_date)}</td>
      <td><b>${esc(pair(t.pair))}</b> ${pill(t.is_short ? "Шорт" : "Лонг", t.is_short ? "blue" : "good")}</td>
      <td>${esc(method)}${t.leverage != null ? `<div class="dim">${valueText(t.leverage, 1)}×</div>` : ""}</td>
      <td class="r num price">${esc(t.open_rate ?? "—")} → ${esc(t.close_rate ?? "—")}</td>
      <td>${esc(EXIT_REASON[t.exit_reason] || t.exit_reason || "—")}</td>
      <td class="r num ${cls(t.profit_abs)}">${pnl(t.profit_abs)}<div class="dim">${pct(t.profit_ratio)}</div></td>
      ${mode === "costs" ? `<td class="dim num">${executionCosts(t)}</td>` : ""}</tr>`;
  }).join("")}</tbody></table>`;
}
function renderTrades() {
  if (S.tab !== "trades") return;
  const t = S.trades, ready = t && +t.all === S.tradeAll && t.offset === S.tradeOffset;
  $("#closedSub").textContent = ready ? `${t.total} сделок${t.all ? "" : " · с " + dateTime(t.system_since)}` : "";
  $("#closed").innerHTML = S.tradesErr ? '<div class="empty">Не удалось обновить историю.</div>' :
    ready ? tradeTable(t.closed, "costs") : '<div class="empty">Загрузка истории…</div>';
  $("#tradePrev").disabled = !ready || S.tradeOffset === 0;
  $("#tradeNext").disabled = !ready || S.tradeOffset + tradePageSize >= t.total;
  $("#tradeRange").textContent = ready && t.total ? `${S.tradeOffset + 1}–${Math.min(S.tradeOffset + tradePageSize, t.total)} из ${t.total}` : "";
  bindCharts("#closed");
  const m = S.ov?.system?.manual, pending = S.ov?.reconciliation?.pending || {};
  const waiting = Object.values(pending).filter((v) => v.kind === "gone" || v.kind === "smaller");
  const manual = $("#manualTrades");
  manual.innerHTML = !S.tradeAll && (m?.n || waiting.length) ? '<h3>Внешние вмешательства</h3>' +
    (waiting.length ? `<p class="table-note">Сверяются с Bybit · ${waiting.map((v) => esc(pair(v.pair))).join(", ")}</p>` : "") +
    (m?.n ? tradeTable(m.trades, "manual") : "") : "";
  bindCharts("#manualTrades");
}
document.querySelectorAll("#tradeScope button").forEach((b) => b.onclick = () => {
  markSelection("#tradeScope", b);
  S.tradeAll = +b.dataset.all;
  S.tradeOffset = 0;
  S.tradesErr = null;
  renderTrades();
  tick();
});
$("#tradePrev").onclick = () => { S.tradeOffset = Math.max(0, S.tradeOffset - tradePageSize); renderTrades(); tick(); };
$("#tradeNext").onclick = () => { S.tradeOffset += tradePageSize; renderTrades(); tick(); };

function safe(fn) { try { fn(); } catch (e) { console.warn(fn.name, e); } }
function renderAll() {
  safe(renderHeader);
  const panels = {
    overview: [renderKpis, renderBrief, renderCompany, renderEquity, renderPositions, renderDemoNow],
    strategies: [renderDemoNow, renderCompany, renderDesks],
    trades: [renderPositions, renderTrades],
    lab: [renderLab, renderPipeline, renderForward, renderLog],
  };
  (panels[S.tab] || []).forEach(safe);
}
const requests = new Map();
function poll(key, interval, load, accept, fail) {
  const prev = requests.get(key);
  if (prev?.inFlight || (prev?.ts && Date.now() - prev.ts < interval)) return;
  const task = {inFlight: true};
  requests.set(key, task);
  load().then((data) => {
    task.data = data;
    accept(data);
  }).catch((err) => {
    task.failed = true;
    if (fail) fail(err);
  }).finally(() => {
    task.inFlight = false;
    task.ts = task.failed ? Date.now() - Math.max(0, interval - 15000) : Date.now();
  });
}
function tick() {
  if (document.hidden || S.tab === "office") return;
  const update = (key, path, wait) => poll(key, wait, () => api(path), (data) => { S[key] = data; renderAll(); });
  if (S.tab === "lab") {
    update("rs", "/api/research", 30000);
    for (const [key, path] of Object.entries({ready: "/api/readiness", fw: "/api/forward",
      ev: "/api/events?limit=60", ln: "/api/learnings", scr: "/api/screen", cards: "/api/cards"})) {
      update(key, path, 120000);
    }
    poll("labs", 120000, () => Promise.allSettled([EventLab, Search3, Flow, Classic].map((lab) => lab.load(true))), () => {});
    return;
  }
  poll("overview", 15000, () => api("/api/overview?compact=true"),
    (data) => { S.ov = data; S.err = null; renderAll(); },
    (err) => { S.err = "Связь с сервером · " + err.message; renderAll(); });
  if (S.tab === "strategies") update("desks", "/api/desks", 60000);
  if (S.tab === "trades") {
    const all = S.tradeAll, offset = S.tradeOffset;
    poll("names", 300000, () => UI.loadNames(), renderTrades);
    const current = () => all === S.tradeAll && offset === S.tradeOffset;
    const key = "trades:" + all + ":" + offset;
    const cached = requests.get(key)?.data;
    if (cached && cached !== S.trades && !S.tradesErr) { S.trades = cached; renderTrades(); }
    poll(key, 15000, () =>
      api(`/api/trades?limit=${tradePageSize}&offset=${offset}&all=${all}&include_open=false&costs=true`),
    (data) => { if (current()) { S.trades = data; S.tradesErr = null; renderTrades(); } },
    (err) => { if (current()) { S.tradesErr = err; renderTrades(); } });
  }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
const startTab = (location.hash || "").slice(1);
window.addEventListener("load", () => {
  setTab(["overview", "strategies", "lab", "trades", "office"].includes(startTab) ? startTab : "overview");
  setInterval(tick, 5000);
}, {once: true});
addEventListener("resize", () => safe(renderEquity));

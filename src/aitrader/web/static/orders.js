"use strict";
// «Порядки преимущества» на вкладке «Демо» (владелец, 15.12.2026: «Усиль математическую составляющую … не дублируя уже
// реализованные механизмы … испытывай параллельно … внедряй только при подтверждённой пользе»). Протокол записан до прогона:
// research/orders/PROTOCOL.md; данные — research/orders/result.json (orders.yml, раз в неделю). Только просмотр, ничего не торгует.
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/orders/";
  const REPO = "https://github.com/mailzastraze-ctrl/bybit-ai-trader/blob/main/research/orders/";
  const X = {r: null, at: 0, sig: ""};
  const pp = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 1, minimumFractionDigits: 1});
  const num = (v) => v == null || isNaN(v) ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: 1});
  const pc = (v) => v == null || isNaN(v) ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: 1}) + " %";
  const n2 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 2});
  const sg = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";

  async function load(force) {
    if (!force && S.tab !== "overview") return;
    if (!force && Date.now() - X.at < 30 * 60e3 && X.r) return render();
    X.at = Date.now();
    const t = "?t=" + Math.floor(Date.now() / 600000);
    X.r = await fetch(RAW + "result.json" + t, {cache: "no-store"}).then((r) => r.ok ? r.json() : null).catch(() => null);
    X.sig = "";
    render();
  }
  function body() {
    const r = X.r;
    let h = `<div class="dim od-note">Прогон ${esc(r.generated)}, архив до ${esc(r.end)}. Проверки записаны до прогона
      (<a href="${REPO}PROTOCOL.md" target="_blank" rel="noopener">протокол</a>, <a href="${REPO}REPORT.md" target="_blank" rel="noopener">полный отчёт</a>).
      Что уже было в проекте и здесь не повторяется: проверка вперёд с порогом на любое число просмотров, поправка на рынок, проверки
      лабораторий на множественность, Автолаб с контрольной группой, стрессы портфеля.</div>`;
    h += `<div class="od-wrap"><table><thead><tr><th>Вопрос</th><th>Вывод</th><th>Цифры</th></tr></thead><tbody>${(r.summary || []).map((s) =>
      `<tr><td><b>${esc(s.part)}</b></td><td>${pill(s.verdict, s.tone)}</td><td class="od-text">${esc(s.text)}</td></tr>`).join("")}</tbody></table></div>`;
    const d = r.dynamics || {};
    if ((d.states || []).length) {
      h += `<h3 class="od-h">Судьба преимущества: насколько чаще следующий квартал в плюсе, чем у всех на той же границе</h3>
        <div class="od-wrap"><table><thead><tr><th>Состояние рецепта</th><th>Разница, п.</th><th>Границ лучше</th><th>Случаев</th></tr></thead><tbody>
        ${[...d.states, ...d.streaks].map((x) => `<tr><td>${esc(x.state)}</td><td class="num ${sg(x.lift)}">${pp(x.lift)}</td>
          <td class="num">${x.better} из ${x.boundaries}</td><td class="num">${(x.cases || 0).toLocaleString("ru-RU")}</td></tr>`).join("")}</tbody></table></div>
        <div class="dim od-note">«Держится» — последний квартал и год в плюсе; «слабеет» — квартал в минусе, год в плюсе; «возвращается» — квартал в
        плюсе, год в минусе; «потеряно» — оба в минусе. Архив найден поисками, видевшими эту историю, поэтому важны разницы, а не уровни.</div>`;
    }
    const s = r.sequential || {};
    const t40 = (s.table || []).filter((x) => x.trades === 40);
    if (t40.length) {
      h += `<h3 class="od-h">Правило выдвижения при проверке после каждой сделки (Монте-Карло, к 40 сделкам)</h3>
        <div class="od-wrap"><table><thead><tr><th>Мир</th><th>В момент проверки</th><th>Хоть раз</th><th>Строгий список, хоть раз</th></tr></thead><tbody>
        ${t40.map((x) => `<tr><td>${esc(x.world)}</td><td class="num">${pc(x.end)}</td><td class="num">${pc(x.ever)}</td><td class="num">${pc(x.list_ever)}</td></tr>`).join("")}
        </tbody></table></div>`;
      const sn = s.strict_now || {};
      h += `<div class="dim od-note">Строгий список — параллельно с правилом конвейера (оно не меняется): порог, верный при любом числе проверок.
        Сейчас: ${esc(sn.status || "—")}${sn.nominated ? `, из ${sn.nominated} выдвинутых прошли ${sn.strict}` : ""}${(sn.list || []).length ?
        ": " + sn.list.map((x) => `${esc(x.coin)} ${esc(x.tf)}`).join(", ") : ""}.</div>`;
    }
    const p = r.portfolio || {};
    if (p.status === "есть") {
      h += `<h3 class="od-h">Состав демо как портфель (каждая стратегия одна, 1x, ${p.days} дней)</h3>
        <div class="od-tiles">${tile("Независимых ставок", `${num(p.enb)} из ${p.strategies.length}`)}${tile("Общая часть", pc(p.pc1))}
        ${tile("Связь по дням", n2(p.mean_corr))}${tile("Связь, когда обе в рынке", n2(p.both && p.both.mean))}
        ${tile("Недель «половина в минусе»", `${pc(p.weeks.observed)} <span class="dim">ждали ${pc(p.weeks.expected)}</span>`)}</div>
        <div class="dim od-note">Стратегия в рынке в среднем ${pc(p.in_market)} дней — поэтому средняя связь мала. Пары, которые сильнее всего
        ходят вместе, когда обе в рынке: ${(p.both && p.both.top || []).map((x) => `${esc(x.a)} — ${esc(x.b)} ${n2(x.corr)} (${x.days} дн.)`).join("; ")}.</div>`;
    }
    const nb = r.neighbours || {};
    if ((nb.families || []).length) {
      const up = nb.families.filter((f) => f.tone === "усиливается").slice(0, 6), dn = nb.families.filter((f) => f.tone === "слабеет").slice(0, 6);
      h += `<div class="dim od-note"><b>Семейства в последнем квартале</b> (доля рецептов в плюсе, было → стало; описание, не сигнал — предсказательная
        сила не доказана): усиливаются ${up.map((f) => `${esc(f.name)} ${f.breadth_prev}→${f.breadth} %`).join(", ") || "—"}; слабеют
        ${dn.map((f) => `${esc(f.name)} ${f.breadth_prev}→${f.breadth} %`).join(", ") || "—"}.</div>`;
    }
    const f = r.forward || {};
    h += `<div class="od-note"><b>Решающая проверка вперёд:</b> прогноз заморожен ${esc((f.frozen || "").slice(0, 10))} для ${f.recipes ?? "—"} рецептов тени —
      ${esc(f.status || "—")}${f.ic != null ? `; связь с доходностью вперёд ${n2(f.ic)} (95 %: ${n2(f.ci[0])}…${n2(f.ci[1])})` : ""}.</div>`;
    return h;
  }
  const tile = (k, v) => `<div class="od-t"><span class="dim">${esc(k)}</span><b>${v}</b></div>`;
  function render() {
    const el = $("#orders");
    if (!el) return;
    const sig = X.r ? X.r.generated : "";
    if (sig === X.sig && el.dataset.ok) return;
    X.sig = sig;
    el.innerHTML = X.r ? body() : `<div class="empty">Нет данных: исследование ещё не опубликовано.</div>`;
    el.dataset.ok = X.r ? "1" : "";
  }
  function mount() {
    if ($("#orders")) return;
    const after = $("#sbook")?.closest("section");
    if (!after) return;
    after.insertAdjacentHTML("afterend", `<section class="card c12" data-tab="overview">
      <h2>Порядки преимущества <span class="sub">судьба преимущества · семейства · повторные проверки · состав как портфель · только исследование</span></h2>
      <div id="orders"><div class="empty">Загрузка…</div></div></section>`);
    const css = document.createElement("style");
    css.textContent = `.od-note{font-size:12px;line-height:1.5;margin:6px 0 8px}.od-text{font-size:12.5px;max-width:640px}.od-h{font-size:14px;margin:14px 0 6px}.od-wrap{overflow-x:auto}
      .od-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:8px;margin:4px 0}.od-t{border:1px solid var(--border);border-radius:8px;
      padding:8px;display:flex;flex-direction:column;gap:3px;font-size:12px}.od-t b{font-size:16px}`;
    document.head.appendChild(css);
    load(true).catch(() => {});
  }
  setInterval(() => { mount(); load(false).catch(() => {}); }, 3000);
})();

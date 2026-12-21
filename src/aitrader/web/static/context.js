"use strict";
// «Контекст рынка» (владелец, 15.12.2026: «давай запаримся и реально дадим системе все возможные данные которые могут быть
// полезны»). Две карточки из research/context/result.json (context.yml, раз в сутки): «Контекст рынка сейчас» в «Торговле» —
// фандинг, толпа, открытый интерес, волатильность по монетам состава, индекс страха, DVOL; «Мета-фильтр по контексту» в
// «Экспериментах» — проверка по протоколу, записанному до прогона. Только просмотр, ничего не торгует.
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/context/";
  const REPO = "https://github.com/mailzastraze-ctrl/bybit-ai-trader/blob/main/research/context/";
  const X = {r: null, at: 0, sig: ""};
  const n = (v, d = 2) => {
    if (v == null || isNaN(v)) return "—";
    const t = Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: d});
    return (/^0([,.]0*)?$/.test(t) ? "" : v > 0 ? "+" : v < 0 ? "−" : "") + t;   // never «−0»
  };
  const u = (v, d = 1) => v == null || isNaN(v) ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: d});
  const sg = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";

  async function load(force) {
    if (!force && !(onTab("overview") || onTab("exp"))) return;
    if (!force && Date.now() - X.at < 30 * 60e3 && X.r) return render();
    X.at = Date.now();
    X.r = await fetch(RAW + "result.json?t=" + Math.floor(Date.now() / 600000), {cache: "no-store"}).then((r) => r.ok ? r.json() : null).catch(() => null);
    X.sig = "";
    render();
  }
  function nowCard() {
    const c = X.r?.now;
    if (!c || !Array.isArray(c.coins)) return `<div class="empty">Данные ещё собираются (первый прогон context.yml).</div>`;
    const tile = (k, v, s) => `<div class="od-t"><span class="dim">${k}</span><b>${v}</b>${s ? `<span class="dim">${s}</span>` : ""}</div>`;
    return `<div class="od-tiles">${tile("Индекс страха и жадности", u(c.fng, 0), esc(c.fng_note || ""))}
      ${tile("DVOL BTC (ожидаемая волатильность)", u(c.dvol), c.dvol_z != null ? `к своим 90 дням: ${n(c.dvol_z)}` : "")}
      ${tile("Обновлено", esc(X.r.generated || "—"), "раз в сутки")}</div>
      <div class="od-wrap"><table><thead><tr><th>Монета</th><th class="r">Фандинг, %</th><th>Кто платит</th><th class="r">Счетов в лонгах, %</th>
        <th>Толпа</th><th class="r">OI за сутки, %</th><th class="r">OI за неделю, %</th><th class="r">Цена за неделю, %</th><th class="r">Волатильность сутки/30 дн.</th></tr></thead>
      <tbody>${c.coins.map((r) => `<tr><td><b>${esc(r.coin)}</b></td><td class="r num ${sg(r.funding)}">${n(r.funding, 4)}</td><td class="dim">${esc(r.funding_note || "—")}</td>
        <td class="r num">${u(r.long_share)}</td><td>${r.crowd ? pill(r.crowd, r.crowd === "ровно" ? "off" : "warn") : "—"}</td>
        <td class="r num ${sg(r.oi_1d)}">${n(r.oi_1d, 1)}</td><td class="r num ${sg(r.oi_7d)}">${n(r.oi_7d, 1)}</td>
        <td class="r num ${sg(r.mom_7d)}">${n(r.mom_7d, 1)}</td><td class="r num">${u(r.vol_ratio, 2)}</td></tr>`).join("")}</tbody></table></div>
      <div class="dim od-note">Фандинг &gt; 0 — лонги платят шортам (толпа в лонгах дорожает). Волатильность больше 1 — последние сутки
        беспокойнее обычного. Это наблюдение: торговля по-прежнему идёт строго по правилам стратегий.</div>`;
  }
  function testCard() {
    const r = X.r;
    if (!r) return `<div class="empty">Данные ещё собираются (первый прогон context.yml).</div>`;
    const t = r.test || {}, d = r.data || {};
    let h = `<div class="dim od-note">Прогон ${esc(r.generated)} · <a href="${REPO}PROTOCOL.md" target="_blank" rel="noopener">протокол</a> ·
      <a href="${REPO}REPORT.md" target="_blank" rel="noopener">отчёт</a> · монет ${d.coins ?? "—"}, сделок ${d.trades ?? "—"}, индекс страха ${d.fng ?? 0} дн.,
      DVOL ${d.dvol ?? 0} точек${(d.errors || []).length ? ` · ошибки данных: ${esc(d.errors.slice(0, 3).join("; "))}` : ""}</div>
      <p>${pill(r.verdict || "—", r.passed ? "good" : t.status === "есть" ? "off" : "warn")}</p>`;
    if (t.status === "есть") {
      const c = t.criteria || {};
      h += `<div class="od-wrap"><table><thead><tr><th></th><th class="r">Все</th><th class="r">Оставленные</th><th class="r">Пропущенные</th></tr></thead><tbody>
        <tr><td>Сделок вне выборки</td><td class="r num">${t.judged}</td><td class="r num">${t.kept}</td><td class="r num">${t.skipped}</td></tr>
        <tr><td>Средняя сделка, %</td><td class="r num ${sg(t.mean_all)}">${n(t.mean_all, 3)}</td><td class="r num ${sg(t.mean_kept)}">${n(t.mean_kept, 3)}</td><td class="r num ${sg(t.mean_skipped)}">${n(t.mean_skipped, 3)}</td></tr>
        <tr><td>Прибыль / убыток</td><td class="r num">${u(t.pf_all, 2)}</td><td class="r num">${u(t.pf_kept, 2)}</td><td class="r num">${u(t.pf_skipped, 2)}</td></tr>
        </tbody></table></div>
        <div class="dim od-note">Условия протокола: разница оставленных и пропущенных ${n(t.diff_ci?.[0], 3)}…${n(t.diff_ci?.[1], 3)} ${c.a ? "✓" : "✗"} ·
          прибыль/убыток ×1,1 ${c.b ? "✓" : "✗"} · лучше на ${t.better_quarters} из ${t.quarters} кварталов ${c.c ? "✓" : "✗"} ·
          активные и снятые стратегии ${c.d ? "✓" : "✗"}</div>`;
    }
    if ((r.features || []).length) {
      h += `<h3 class="od-h">Каждый признак отдельно — средняя сделка по пятым частям признака (описание, не решение)</h3>
        <div class="od-wrap"><table><thead><tr><th>Признак</th><th class="r">Сделок</th><th class="nosort">Низ → верх, %</th><th class="r">Верх − низ</th><th class="r">Кварталов + / −</th></tr></thead><tbody>
        ${r.features.map((f) => `<tr><td>${esc(f.label)}</td><td class="r num">${f.n}</td>
          <td class="num">${(f.fifths || []).map((v) => `<span class="${sg(v)}">${n(v, 2)}</span>`).join(" · ") || "—"}</td>
          <td class="r num ${sg(f.spread)}">${n(f.spread, 2)}</td><td class="r num">${f.quarters_pos ?? "—"} / ${f.quarters_neg ?? "—"}</td></tr>`).join("")}</tbody></table></div>`;
    }
    return h;
  }
  function render() {
    const a = $("#ctxNow"), b = $("#ctxLab");
    const sig = X.r ? X.r.generated : "none";
    if (sig === X.sig && a?.dataset.ok && b?.dataset.ok) return;
    X.sig = sig;
    if (a) { a.innerHTML = nowCard(); a.dataset.ok = "1"; }
    if (b) { b.innerHTML = testCard(); b.dataset.ok = "1"; }
  }
  function mount() {
    const main = document.querySelector("main");
    if (!main) return;
    if (!$("#ctxNow")) main.insertAdjacentHTML("beforeend", `<section class="card c12" data-tab="overview">
      <h2>Контекст рынка сейчас <span class="sub">фандинг · толпа · открытый интерес · волатильность · страх</span></h2>
      <div id="ctxNow"><div class="empty">Загрузка…</div></div></section>`);
    if (!$("#ctxLab")) main.insertAdjacentHTML("beforeend", `<section class="card c12" data-tab="exp">
      <h2>Мета-фильтр по контексту рынка <span class="sub">брать ли сигнал чемпиона · протокол до прогона · только исследование</span></h2>
      <div id="ctxLab"><div class="empty">Загрузка…</div></div></section>`);
  }
  setInterval(() => { mount(); load(false).catch(() => {}); }, 3000);
  mount();
  load(true).catch(() => {});
})();

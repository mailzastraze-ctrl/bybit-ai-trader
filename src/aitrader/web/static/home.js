"use strict";
// «Обзор» — первая страница пульта (владелец, 15.12.2026: «этапы работы, смысл работы, подытоживание результатов … очень
// кратко математическими терминами + простыми выводами»). Данные: /api/overview (S.ov, уже загружается пультом) и маленькая
// сводка research/orders/result.json (порядки преимущества + счётчики пула и тени). Только просмотр, ничего не торгует.
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/orders/result.json";
  const CTX = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/context/result.json";
  const H = {r: null, c: null, at: 0, sig: ""};
  const nfx = (v, d = 0) => v == null || isNaN(v) ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: d, minimumFractionDigits: d});
  const usd = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nfx(Math.abs(v), 0) + " $";
  const sg = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";
  const day = (s) => s ? new Date(s).toLocaleDateString("ru-RU", {day: "numeric", month: "short"}) : "—";

  async function load(force) {
    if (!force && !onTab("home")) return;
    if (!force && Date.now() - H.at < 10 * 60e3 && H.r) return render();
    H.at = Date.now();
    const t = "?t=" + Math.floor(Date.now() / 600000), get = (u) => fetch(u + t, {cache: "no-store"}).then((r) => r.ok ? r.json() : null).catch(() => null);
    [H.r, H.c] = await Promise.all([get(RAW), get(CTX)]);
    H.sig = "";
    render();
  }

  function shadowSummary() {
    const current = window.ShadowCompact?.state?.();
    return current ? {...current, recipes: current.coverage?.current} : {};
  }
  function hero() {
    const d = S.ov?.company?.demo || {}, book = S.ov?.demo_book || {}, sh = shadowSummary(), c = sh.counts || {};
    const total = d.closed_pnl == null || d.open_pnl == null ? null : d.closed_pnl + d.open_pnl;
    const kpi = (k, v, small, cls = "") => `<div class="hm-kpi"><span>${k}</span><b class="${cls}">${v}</b>${small ? `<small>${small}</small>` : ""}</div>`;
    return `<div class="hm-hero">
      <div class="hm-kicker">AI Trader · исследовательская торговая компания · Bybit Demo</div>
      <h1>Ищем устойчивое преимущество на рынке —<br>и доказываем его, прежде чем доверить ему деньги</h1>
      <p>Лаборатории перебирают миллионы правил на истории Bybit. Экзамен отсеивает подгонку и везение. Тень торгует тысячи рецептов
        вперёд без денег. Лучшие торгуют на демо. Реальные деньги — только после ворот с порогами, записанными заранее.</p>
      <div class="hm-formula">преимущество: E[r − издержки | правило] &gt; 0 · доказательство: вне выборки → вперёд по времени → с поправкой на число проверок</div>
      <div class="hm-kpis">
        ${kpi("Результат демо", usd(total), d.since ? `с ${day(d.since)} · закрытые ${usd(d.closed_pnl)}` : "", sg(total))}
        ${kpi("Закрыто сделок", nfx(d.closed), d.closed ? `${d.wins} в плюс · доля ${nfx((d.win_rate || 0) * 100, 0)} %` : "")}
        ${kpi("Профит-фактор", d.pf == null ? "—" : nfx(d.pf, 2), "прибыль / убыток")}
        ${kpi("Стратегий в торговле", nfx(book.strategies), book.open_positions != null ? `открыто позиций: ${book.open_positions}` : "")}
        ${kpi("Рецептов в тени", nfx(sh.recipes), sh.generated ? `запись вперёд · ${day(sh.end)}` : "ждёт данных")}
        ${kpi("Выдвинуто тенью", nfx(sh.generated ? (c["выдвинут"] || 0) : null), `в тени ${nfx(c["в тени"])} · контроль ${nfx(c["контроль"])}`)}
      </div></div>`;
  }

  function stages() {
    const d = S.ov?.company?.demo || {}, book = S.ov?.demo_book || {}, r = H.r || {}, pool = r.pool || {}, sh = shadowSummary();
    const c = sh.counts || {}, seq = r.sequential || {}, null40 = (seq.table || []).find((x) => x.world === "без преимущества, с издержками" && x.trades === 40);
    const al = window.Autolab?.badge?.() || ["", "Автолаб"];
    const st = (i, tone, title, big, math, plain, tab, go) => `<div class="hm-stage ${tone}" data-go="${tab}">
      <div class="n"><i>${i}</i>${esc(go)}</div><h3>${title}</h3><div class="big">${big}</div>
      <div class="math">${math}</div><div class="plain">${plain}</div></div>`;
    return `<div class="hm-h">Как работает компания <span>семь ступеней от идеи до реальных денег · нажмите на ступень, чтобы открыть раздел</span></div>
      <div class="hm-flow">
      ${st(1, "done", "Поиск гипотез", esc(al[1] || "Автолаб"), "θ ∈ Θ: правила × параметры × монеты × таймфреймы; учитель — апостериорные Beta-оценки генов",
        "Автолаб, Atlas и лаборатории перебирают варианты. Миллионы проверок дают единицы кандидатов.", "lab", "Лаборатория")}
      ${st(2, "done", "Экзамен", `${nfx(pool.recipes)}<small>рецептов в пуле · ${nfx(pool.coins)} монет</small>`,
        "вне выборки (60/40), DSR, Holm/BH, «пустые» истории, издержки ×2",
        "Отсеивает подгонку под прошлое. Пороги только ужесточаются.", "lab", "Лаборатория")}
      ${st(3, "done", "Карта стабильности", `${nfx(pool.candidate)}<small>по критериям · «смесь» ${nfx(pool.blend)}</small>`,
        "3-месячные блоки: доля в плюсе, PF, просадка; правило «смесь»",
        "Один плохой квартал после хорошего года — шум; три минусовых подряд — угасание.", "exp", "Эксперименты")}
      ${st(4, "", "Тень", `${nfx(sh.recipes)}<small>актуальных рецептов</small>`,
        "запись с часа заморозки · 1x · свечи и фандинг Bybit · контрольная группа",
        "Проспективная проверка без денег; зависимые рецепты не считаются независимыми испытаниями.", "overview", "Торговля")}
      ${st(5, (c["выдвинут"] || 0) ? "" : "wait", "Выдвижение", `${nfx(sh.generated ? (c["выдвинут"] || 0) : null)}<small>выдвинуто · строгий список рядом</small>`,
        "≥ 10 сделок, PF ≥ max(1,2; ½·PF), t ≥ 1,5 · строго: t ≥ b(n), Роббинс",
        null40 ? `Без преимущества «хоть раз» выдвигается ${nfx(null40.ever, 1)} %, строгий список — ${nfx(null40.list_ever, 1)} %.` : "Проверка правила на случайных рецептах.",
        "overview", "Торговля")}
      ${st(6, "", "Демо", `${nfx(book.strategies)} · до 7×<small>${nfx(d.closed)} сделок · PF ${d.pf == null ? "—" : nfx(d.pf, 2)}</small>`,
        "лимит маржи ≤ 1/N кошелька · целевое плечо до 7× · проверка риска и стопов",
        "Расхождения с бэктестом проверяются: реальные издержки и ошибки исполнения анализируются отдельно.", "overview", "Торговля")}
      ${st(7, "idle", "Реальные деньги", "закрыто<small>ворота пилота ниже</small>",
        "≥ 120 сделок · PF ≥ 1,3 после поправки · просадка ≤ 10 % при 1x · 8 недель без изменений",
        "Решение — по порогам, записанным заранее, а не по удачной неделе.", "archive", "Архив")}
      </div>`;
  }

  function findings() {
    const r = H.r;
    const icon = {good: ["✓", "good"], bad: ["!", "bad"], off: ["≈", "info"]};
    const items = (r?.summary || []).map((s) => {
      const [g, k] = icon[s.tone] || ["i", "info"];
      return `<div><div class="ic ${k}">${g}</div><div><b>${esc(s.part)}: ${esc(s.verdict)}</b><p>${esc(s.text)}</p>
        <div class="src">Порядки преимущества · ${esc(r.generated || "")}</div></div></div>`;
    });
    if (H.c?.verdict) items.unshift(`<div><div class="ic ${H.c.passed ? "good" : "info"}">${H.c.passed ? "✓" : "≈"}</div><div><b>Контекст рынка: ${esc(H.c.verdict)}</b>
      <p>${H.c.test?.status === "есть" ? `Вне выборки: оставленные сделки ${H.c.test.mean_kept} % в среднем, пропущенные ${H.c.test.mean_skipped} %, все ${H.c.test.mean_all} %.` : "Данные собираются; проверка — по протоколу, записанному до прогона."}
      Индекс страха сейчас ${H.c.now?.fng ?? "—"} (${esc(H.c.now?.fng_note || "—")}).</p><div class="src">Контекст рынка · ${esc(H.c.generated || "")}</div></div></div>`);
    items.unshift(`<div><div class="ic warn">→</div><div><b>Узкое место — доказательства, а не поиск</b><p>Автолаб провёл более миллиона
      проверок и не нашёл ни одной «сильной» стратегии; Atlas по одному году выбирает хуже случайного. Растить нужно число честных
      сделок вперёд: тень, демо без изменений, точный учёт.</p><div class="src">План к реальным деньгам · 14.12</div></div></div>`);
    return `<div class="hm-card"><h2>Главные выводы сейчас</h2><div class="hm-find">${items.join("") || '<div class="empty">Загрузка…</div>'}</div></div>`;
  }

  function gates() {
    const d = S.ov?.company?.demo || {};
    const weeks = d.since ? (Date.now() - new Date(d.since).getTime()) / 6048e5 : 0;
    const g = (name, val, need, frac, ok) => `<div class="hm-gate"><div>${name}</div><span>${val} из ${need}</span>
      <div class="bar"><i class="${ok ? "ok" : ""}" style="width:${Math.max(2, Math.min(100, 100 * frac)).toFixed(0)}%"></i></div></div>`;
    const pf = d.pf ?? 0;
    return `<div class="hm-card"><h2>Путь к реальным деньгам <span class="sub">ворота пилота (план 14.12, нужны все)</span></h2>
      <div class="hm-gates">
        ${g("Недель записи текущей конфигурации", nfx(weeks, 1), "8", weeks / 8, weeks >= 8)}
        ${g("Закрытых живых сделок", nfx(d.closed), "120", (d.closed || 0) / 120, (d.closed || 0) >= 120)}
        ${g("Профит-фактор (нужен ≥ 1,3)", nfx(pf, 2), "1,3", pf / 1.3, pf >= 1.3 && (d.closed || 0) >= 120)}
        ${g("Просадка книги 1x (нужна ≤ 10 %)", "считается", "10 %", 0, false)}
        ${g("Совпадение сделок с бэктестом", "сверка", "90 %", 0, false)}
      </div>
      <div class="hm-cal">
        <div><b>ежедневно</b>тень обновляется по целевому графику ежечасно; «Порядки» проверяют правило выдвижения</div>
        <div><b>по вс</b>новые рецепты лабораторий → пул → очередь тени</div>
        <div><b>≈ 14.01.2027</b>первый взгляд на замороженный прогноз «Порядков» (30 дней тени)</div>
        <div><b>≈ 23.02.2027</b>форвард v3: 90 дней записи замороженной книги</div>
        <div><b>≈ 15.03.2027</b>решение по прогнозу «Порядков» (90 дней)</div>
      </div></div>`;
  }

  function now() {
    const ev = (S.ov?.events || []).slice(0, 6);
    if (!ev.length) return "";
    const t = (s) => s ? new Date(s).toLocaleString("ru-RU", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"}) : "";
    return `<div class="hm-card"><h2>Что происходит сейчас <span class="sub">последние события бота и менеджера</span></h2>
      <div class="feed">${ev.map((e) => `<div class="feed-row" style="grid-template-columns:96px 90px 1fr"><span class="when">${t(e.ts)}</span>
        <span class="src ${e.level === "warning" || e.level === "error" ? "shadow" : "demo"}">${esc(e.source || "")}</span>
        <span class="what" title="${esc(e.message)}">${esc(e.message)}</span></div>`).join("")}</div></div>`;
  }

  function render() {
    const el = $("#homeRoot");
    if (!el || !onTab("home")) return;
    const sig = JSON.stringify([S.ov?.company?.demo, S.ov?.demo_book?.strategies, S.ov?.events?.[0]?.id, H.r?.generated, H.c?.generated, window.ShadowCompact?.state?.()?.generated, window.Autolab?.badge?.()]);
    if (sig === H.sig) return;
    H.sig = sig;
    el.innerHTML = hero() + stages() + `<div class="hm-two">${findings()}<div style="display:grid;gap:14px;align-content:start">${gates()}${now()}</div></div>`;
  }

  document.addEventListener("click", (e) => {
    const s = e.target.closest(".hm-stage[data-go]");
    if (s && typeof setTab === "function") { setTab(s.dataset.go); window.scrollTo({top: 0, behavior: "smooth"}); }
  });
  window.Home = {load, render};
  setInterval(() => { load(false).catch(() => {}); render(); }, 3000);
  load(true).catch(() => {});
})();

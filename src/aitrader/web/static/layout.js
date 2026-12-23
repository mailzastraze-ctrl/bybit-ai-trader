"use strict";
// Раскладка пульта (владелец, 15.12.2026: «сортировки, все графики чтобы открывались по желанию … очень кратко математическими
// терминами + простыми выводами … всё должно быть логически упорядочено … этапы работы, смысл работы, подытоживание»).
// Ничего не перерисовывает в чужих карточках: только порядок (CSS order), раздел, короткое описание «метод · вывод»,
// сворачивание по заголовку и графики по кнопке. Выбор человека запоминается в браузере (localStorage).
(() => {
  // ------------------------------------------------------------------ вступления разделов
  const INTRO = {
    overview: {title: "Торговля", lead: "Деньги демо-счёта и виртуальные сделки тени в одном месте. Демо: каждая стратегия получает 1/N " +
      "кошелька × 7x, входит и выходит строго по своим правилам, стоп всегда на бирже. Тень: тысячи рецептов торгуют вперёд без денег, при 1x.",
      steps: ["Результат", "Капитал", "Состав", "Контекст рынка", "Позиции", "Лента сделок", "Тень", "Все сделки"]},
    lab: {title: "Лаборатория", lead: "Вычислительный цех: машины ищут правила. Автолаб учится на своих ошибках, Atlas перебирает огромные " +
      "сетки вариантов, лаборатория паттернов ищет повторяющиеся рисунки цены. Всё — исследование: ничего отсюда не торгует без слова владельца.",
      steps: ["Автолаб", "Atlas", "Паттерны", "Конвейер", "Вычислители", "Ступень 1", "Ступень 2", "Семейства"]},
    exp: {title: "Эксперименты", lead: "Проверка идей. Каждый эксперимент записывает правила до прогона и сравнивается с контрольной группой. " +
      "«Работает» — только если держится вне выборки, вперёд по времени и после поправки на число проверок.",
      steps: ["Порядки преимущества", "Мета-фильтр по контексту", "Стабильность состава", "Классика", "Поток и стакан", "Поиск v3", "События"]},
    archive: {title: "Архив", lead: "Диагностика, готовность к реальному счёту, чему научилась компания и журнал всех событий.",
      steps: ["Диагностика", "Готовность", "Обучение", "Путь стратегии", "Журнал"]},
    strategies: {title: "Стратегии", lead: "База стратегий по монетам: экзамен, прибыль/убыток, просадка, частота. Состав демо меняется " +
      "только словом владельца.", steps: ["С допуском", "Резерв", "В позиции"]},
  };
  // ------------------------------------------------------------------ карточки: раздел, порядок, метод, вывод, свёрнута ли
  const CARDS = [
    // Торговля
    {sel: "#company", order: 10, math: "PnL = Σ закрытых + переоценка открытых · PF = Σприбыль / Σубыток · просадка по закрытиям",
      plain: "Итог системы с первой сделки текущей конфигурации. Ручные закрытия сюда не входят."},
    {sel: "#eqChart", order: 20, math: "equity(t) по часам: закрытые сделки + открытые позиции по рынку",
      plain: "Кривая капитала — откройте график, когда нужно."},
    {sel: "#demoNow", order: 30, math: "лимит маржи ≤ 1/N кошелька · целевое плечо до 7× · дополнительные ограничения риска и количества",
      plain: "Кто торгует сейчас и где открыты позиции."},
    {sel: "#ctxNow", order: 35, math: "фандинг (знак = кто платит) · доля счетов в лонгах · ΔOI сутки/неделя · σ(сутки)/σ(30 дн.) · индекс страха · DVOL",
      plain: "В каком рынке сейчас торгуют наши монеты: перегрета ли толпа, растут ли позиции. Наблюдение, торговля — строго по правилам."},
    {sel: "#positions", order: 40, math: "нереализованный PnL · стоп на бирже · время в позиции",
      plain: "Защитный стоп проверяется; отсутствие подтверждения — повод для проверки."},
    {sel: "#feed", order: 45, math: "события «вход / выход»: демо (деньги, 7x) и тень (1x, без денег)",
      plain: "Всё, что происходило, — одним списком, новые сверху."},
    {sel: "#shadowCompact", order: 46},
    {sel: "#signalAudit", order: 46.5},
    {sel: "#tradeAudit", order: 47},
    {sel: "#sbook", order: 50, math: "запись вперёд с часа заморозки · выдвижение: n ≥ 10, PF ≥ max(1,2; ½·PF), t ≥ 1,5",
      plain: "Весь пул торгует виртуально; контрольная группа показывает, добавляет ли история что-то к удаче.", fold: true},
    {sel: "#sleeves", order: 60, math: "n сделок и Σ PnL по стратегии", plain: "Вклад каждой стратегии.", fold: true},
    {sel: "#closed", order: 70, math: "вход → выход · причина · PnL в $ и % от маржи", plain: "Полный список; нажмите строку — сделка на графике.", fold: true},
    // Стратегии
    {sel: "#desks", order: 10, math: "экзамен вне выборки · PF · просадка · сделок в месяц", plain: "Сортировка — по клику на заголовок столбца."},
    // Обзор
    {sel: "#alOverview", order: 60, math: "поиск → R0–R2 на T и V → запечатанная проверка", plain: "Коротко о том, чем сейчас занят Автолаб."},
    // Лаборатория
    {sel: "#alLab", order: 10, math: "эволюция «генов»: мутации, скрещивание, перенос · учитель: Beta(α, β) по генам · слепая контрольная группа",
      plain: "Самообучающийся поиск. Пока ни одна стратегия не прошла запечатанную проверку — это честный результат."},
    {sel: "#atLab", order: 20, math: "полный перебор сетки · экзамен Q4 · повтор по 3-месячным блокам всей истории",
      plain: "Движок владельца. Выбор по одному последнему году оказался хуже случайного — сейчас на паузе.", fold: true},
    {sel: "#plLab", order: 30, math: "точное ядро ~3 500 правил/с на пару · 30/60/120 мин · без повторных вычислений",
      plain: "Ищет рисунки цены, которые повторяются постоянно, а не 1–10 раз в месяц.", fold: true},
    {sel: "#autopilot", order: 40},
    {sel: "#lanes", order: 50, math: "GitHub Actions: расписание и состояние прогонов", plain: "Какие вычисления идут прямо сейчас."},
    {sel: "#screen", order: 60, math: "поиск на первых 60 % истории → проверка на невиданных 40 %", plain: "Массовый скринер: широкая воронка.", fold: true},
    {sel: "#results", order: 70, math: "4 окна по 90 дней вне подбора, после комиссий", plain: "Строгая проверка лучших из скринера.", fold: true},
    {sel: "#families", order: 80, math: "средняя оценка по семейству · частота каждой причины отсева", plain: "Какие типы правил чаще выживают и почему отсеиваются.", fold: true},
    // Эксперименты
    {sel: "#orders", order: 10, math: "переходы квартал → квартал · логит-модель вне выборки · Монте-Карло правила · связи состава",
      plain: "Что сохраняет преимущество, сколько выдвижений случайны и насколько независим состав."},
    {sel: "#ctxLab", order: 15, math: "логит P(сделка в плюсе | 10 признаков контекста) · вне выборки по кварталам · пропуск 30 % худших оценок",
      plain: "Можно ли по контексту рынка отсеивать худшие сигналы чемпионов, не ища новых стратегий."},
    {sel: "#stab", order: 20, math: "3-месячные блоки: PF ≥ 1,3, ≥ 70 % кварталов в плюсе, просадка ≤ 35 % · рыночный режим",
      plain: "Стабильность текущего состава по критериям владельца."},
    {sel: "#clLab", order: 30, math: "известные правила · самая длинная история · вне выборки, в простых единицах",
      plain: "Работают ли учебниковые правила на долгой истории.", fold: true},
    {sel: "#flLab", order: 40, math: "стакан, объёмы, ликвидации · недельный экзамен · поправка Холма",
      plain: "Дают ли данные потока что-то сверх цены.", fold: true},
    {sel: "#s3Lab", order: 50, math: "экзамен отбора + сетка 2h–12h по рынку · калибровка · тень вперёд",
      plain: "Можно ли отбирать надёжнее, чем «лучшие за год».", fold: true},
    {sel: "#evLab", order: 60, math: "событийные гипотезы · все варианты · поправка на множественность",
      plain: "Надёжные сигналы по всему рынку после редких событий.", fold: true},
    {sel: "#auditLab", tab: "exp", order: 70, math: "протокол до прогона · паритет бот = движок · CPCV · walk-forward · DSR · стрессы",
      plain: "Перепроверка портфеля и замены MNT (07.12).", fold: true},
    {sel: "#ptLab", tab: "exp", order: 80, math: "общий кошелёк · 1/N маржи · реинвестирование · ликвидации и ступени маржи Bybit",
      plain: "Портфельный тест состава при плече (07.12).", fold: true},
    {sel: "#msLab", tab: "exp", order: 90, math: "одно правило на всём рынке · ранняя история → проверка на поздней",
      plain: "Массовый поиск (06.12): что держится на всём рынке.", fold: true},
    // Архив
    {sel: "#brief", order: 10, math: "сводка состояния и внимания", plain: "Что требует внимания сейчас."},
    {sel: "#readiness", order: 30, math: "90 дней · ≥ 250 сделок · PF ≥ 1,3 после поправки · t по дням (Ньюи–Уэст) · альфа к BTC",
      plain: "Ворота к реальным деньгам в коде; решает только владелец."},
    {sel: "#learn", order: 40, math: "правила обучения на живых сделках (монета, семейство, выходы)", plain: "Чему научилась компания; монеты состава правило не закрывает."},
    {sel: "#pipeline", order: 50, math: "путь стратегии: разведка → испытание → основная", plain: "Как стратегия доходит до реального счёта.", fold: true},
    {sel: "#log", order: 60, math: "события бота, менеджера и лабораторий", plain: "Журнал компании.", fold: true},
  ];
  const KEY = "pult.v1.";
  const store = {get: (k) => { try { return localStorage.getItem(KEY + k); } catch (e) { return null; } },
    set: (k, v) => { try { localStorage.setItem(KEY + k, v); } catch (e) { /* без памяти */ } }};
  const cardOf = (sel) => document.querySelector(sel)?.closest("section");
  const keyOfCard = (sec) => sec.dataset.lkey || (sec.querySelector(":scope > h2")?.firstChild?.textContent || "").trim().slice(0, 60);

  // ------------------------------------------------------------------ вступления
  function intros() {
    for (const [tab, x] of Object.entries(INTRO)) {
      if (document.getElementById("intro-" + tab)) continue;
      const main = document.querySelector("main");
      if (!main) return;
      main.insertAdjacentHTML("afterbegin", `<section class="view-intro c12" data-tab="${tab}" id="intro-${tab}" style="order:1">
        <h1>${x.title}</h1><p class="lead">${x.lead}</p>
        <div class="steps">${x.steps.map((s, i) => `<span><b>${i + 1}</b>${s}</span>`).join("")}</div>
        <div class="view-tools">${tab === "exp" ? '<a class="btn" href="/control-lab">Стратегии и фандинг</a> <a class="btn" href="/control-lab#search-validation">Проверка лабораторий</a> <a class="btn" href="/control-lab#exam-validation">Экзаменатор</a> <a class="btn" href="/control-lab#shadow-validation">Тень и адаптация</a>' : ""}
          <button class="btn" data-fold="all">Свернуть всё</button><button class="btn" data-fold="none">Развернуть всё</button></div>
      </section>`);
    }
    // старая шапка «Bybit Demo» в Торговле: её строка состава уходит во вступление
    const old = document.querySelector(".page-intro[data-tab='overview']");
    if (old) { old.style.order = "2"; old.querySelector("h1")?.remove(); }
  }

  // ------------------------------------------------------------------ карточки
  function cards() {
    for (const c of CARDS) {
      const sec = cardOf(c.sel);
      if (!sec) continue;
      sec.style.order = String(c.order);
      if (c.tab && sec.dataset.tab !== c.tab) sec.dataset.tab = c.tab;
      if (!sec.dataset.lkey) sec.dataset.lkey = c.sel;
      const h2 = sec.querySelector(":scope > h2");
      if (c.math && h2 && !sec.querySelector(":scope > .card-about")) {
        h2.insertAdjacentHTML("afterend", `<dl class="card-about"><dt>метод</dt><dd class="math">${c.math}</dd><dt>вывод</dt><dd>${c.plain}</dd></dl>`);
      }
      if (sec.classList.contains("card") && sec.dataset.fold === undefined) {
        const saved = store.get("fold:" + sec.dataset.lkey);
        sec.dataset.fold = "1";
        sec.classList.toggle("folded", saved === null ? !!c.fold : saved === "1");
      }
    }
    // заголовки групп и полоса показателей архива — на своих местах
    const TITLES = [["Конвейер стратегий", 39], ["Лаборатории-исследования", 25]];
    document.querySelectorAll("main > .group-title").forEach((g) => {
      const t = TITLES.find(([s]) => g.textContent.trim().startsWith(s));
      if (t) g.style.order = String(t[1]);
    });
    const k = document.getElementById("kpis");
    if (k) k.style.order = "20";
    // карточки без описания тоже сворачиваются по заголовку (состояние — по тексту заголовка)
    document.querySelectorAll("main section.card").forEach((sec) => {
      if (sec.dataset.fold !== undefined) return;
      const k = keyOfCard(sec);
      if (!k) return;
      sec.dataset.lkey = k; sec.dataset.fold = "1";
      sec.classList.toggle("folded", store.get("fold:" + k) === "1");
    });
  }

  // ------------------------------------------------------------------ графики по кнопке
  function charts() {
    const found = [];
    const eq = document.getElementById("eqChart");
    if (eq) found.push([eq, "Кривая капитала системы"]);
    document.querySelectorAll("main section.card svg[height]").forEach((svg) => {
      if (+svg.getAttribute("height") >= 120 && svg.parentElement && !svg.closest(".chart-hidden, .hm-hero")) found.push([svg.parentElement, null]);
    });
    for (const [box, title] of found) {
      if (box.dataset.chartTgl) { sync(box); continue; }
      const sec = box.closest("section");
      if (!sec) continue;
      const all = [...sec.querySelectorAll("[data-chart-tgl]")];
      const k = (sec.dataset.lkey || keyOfCard(sec)) + "#" + all.length;
      box.dataset.chartTgl = k;
      const name = title || box.closest("section")?.querySelector(":scope > h2")?.firstChild?.textContent?.trim() || "график";
      box.insertAdjacentHTML("beforebegin", `<button type="button" class="chart-toggle" data-chart-for="${k}"><i>▸</i><span>Показать график · ${esc(name)}</span></button>`);
      sync(box);
    }
  }
  function sync(box) {
    const k = box.dataset.chartTgl, open = store.get("chart:" + k) === "1";
    box.classList.toggle("chart-hidden", !open);
    let b = box.previousElementSibling;
    if (!b || !b.classList.contains("chart-toggle")) {   // содержимое перерисовали – кнопку вернуть
      box.insertAdjacentHTML("beforebegin", `<button type="button" class="chart-toggle" data-chart-for="${k}"><i>▸</i><span>Показать график</span></button>`);
      b = box.previousElementSibling;
    }
    const ic = b.querySelector("i"), sp = b.querySelector("span"), want = open ? "▾" : "▸";
    if (ic.textContent !== want) ic.textContent = want;   // only real changes: the observer must not loop on our own writes
    const txt = sp.textContent.replace(/^(Показать|Скрыть)/, open ? "Скрыть" : "Показать");
    if (txt !== sp.textContent) sp.textContent = txt;
  }

  // ------------------------------------------------------------------ лента сделок: демо и тень
  function feedMount() {
    if (document.getElementById("feed")) return;
    const after = document.getElementById("positions")?.closest("section");
    if (!after) return;
    after.insertAdjacentHTML("afterend", `<section class="card c12" data-tab="overview">
      <h2>Лента сделок · демо и тень <span class="sub" id="feedSub"></span></h2>
      <div class="feed-tools"><span class="seg" id="feedF"><button data-f="all" class="on">Все</button><button data-f="demo">Демо</button>
        <button data-f="shadow">Тень</button><button data-f="open">Открытые</button></span></div>
      <div id="feed"><div class="empty">Загрузка…</div></div></section>`);
  }
  const F = {f: "all", sig: ""};
  function feedRender() {
    const el = document.getElementById("feed");
    if (!el || !onTab("overview")) return;
    const rows = [];
    const coin = (p) => String(p || "").split("/")[0];
    for (const t of S.ov?.open_trades || []) rows.push({t: Date.parse(t.open_date), src: "demo", open: true,
      what: `${coin(t.pair)} · ${t.is_short ? "шорт" : "лонг"} · ${UI.method(t.enter_tag, t.enter_tag || "")}`, res: t.profit_abs==null?null:+t.profit_abs, unit: "$"});
    for (const t of S.trades?.closed || []) rows.push({t: Date.parse(t.close_date), src: "demo", open: false,
      what: `${coin(t.pair)} · ${t.is_short ? "шорт" : "лонг"} · ${UI.method(t.sleeve_id, t.sleeve_id || "")}`, res: t.profit_abs==null?null:+t.profit_abs, unit: "$"});
    const st = window.ShadowBook?.state?.();
    for (const r of st?.strategies || []) for (const x of r.trades || []) {
      const open = x[4] === "end";
      rows.push({t: open ? x[0] : x[1], src: "shadow", open,
        what: `${r.coin || coin(r.pair)} ${r.timeframe || ""} · ${x[2] > 0 ? "лонг" : "шорт"} · ${r.strategy || ""} ${JSON.stringify(r.params || {}).replace(/["{}]/g, "").replace(/,/g, " ").slice(0, 40)} · группа ${r.group}`,
        res: +x[3], unit: "%"});
    }
    const sig = JSON.stringify([F.f, rows.length, S.ov?.open_trades?.map(t=>[t.trade_id,t.profit_abs]), S.trades?.closed?.[0]?.close_date, st?.generated]);
    if (sig === F.sig) return;
    F.sig = sig;
    const show = rows.filter((r) => isFinite(r.t) && (F.f === "all" || (F.f === "open" ? r.open : r.src === F.f)))
      .sort((a, b) => b.t - a.t).slice(0, 60);
    const nd = rows.filter((r) => r.src === "demo").length, ns = rows.filter((r) => r.src === "shadow").length;
    const sub = document.getElementById("feedSub");
    if (sub) sub.textContent = `демо ${nd} · тень ${ns}${st?.generated ? ` · тень обновлена ${new Date(st.generated).toLocaleString("ru-RU", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"})}` : ""}`;
    const when = (t) => new Date(t).toLocaleString("ru-RU", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
    const val = (r) => r.res==null||!Number.isFinite(r.res) ? "—" : r.unit === "$" ? (r.res > 0 ? "+" : r.res < 0 ? "−" : "") + Math.abs(r.res).toLocaleString("ru-RU", {maximumFractionDigits: 0}) + " $"
      : (r.res > 0 ? "+" : r.res < 0 ? "−" : "") + Math.abs(r.res).toLocaleString("ru-RU", {maximumFractionDigits: 2}) + " %";
    el.innerHTML = show.length ? `<div class="feed">${show.map((r) => `<div class="feed-row"><span class="when">${when(r.t)}</span>
      <span class="src ${r.src}">${r.src === "demo" ? "демо" : "тень"}</span><span class="what" title="${esc(r.what)}">${esc(r.what)}</span>
      <span class="dim">${r.open ? "открыта" : "закрыта"}</span><span class="res ${r.res > 0 ? "pos" : r.res < 0 ? "neg" : ""}">${val(r)}</span></div>`).join("")}</div>`
      : `<div class="empty">${st || S.trades ? "Сделок в этом фильтре пока нет." : "Загрузка…"}</div>`;
  }

  // ------------------------------------------------------------------ клики
  document.addEventListener("click", (e) => {
    const tg = e.target.closest(".chart-toggle");
    if (tg) {
      const k = tg.dataset.chartFor, box = document.querySelector(`[data-chart-tgl="${CSS.escape(k)}"]`);
      store.set("chart:" + k, store.get("chart:" + k) === "1" ? "0" : "1");
      if (box) sync(box);
      dispatchEvent(new Event("resize"));
      window.EquityChart?.render?.();
      return;
    }
    const ff = e.target.closest("#feedF button");
    if (ff) { F.f = ff.dataset.f; F.sig = ""; document.querySelectorAll("#feedF button").forEach((b) => b.classList.toggle("on", b === ff)); feedRender(); return; }
    const fa = e.target.closest(".view-intro [data-fold]");
    if (fa) {
      const fold = fa.dataset.fold === "all";
      document.querySelectorAll("main section.card").forEach((sec) => {
        if (sec.offsetParent === null || !sec.dataset.lkey) return;
        sec.classList.toggle("folded", fold); store.set("fold:" + sec.dataset.lkey, fold ? "1" : "0");
      });
      return;
    }
    const h2 = e.target.closest("main section.card > h2:first-of-type");
    if (h2 && !e.target.closest("button, a, input, select, label, .seg, .sub button")) {
      const sec = h2.parentElement;
      if (!sec.dataset.lkey) return;
      sec.classList.toggle("folded");
      store.set("fold:" + sec.dataset.lkey, sec.classList.contains("folded") ? "1" : "0");
      if (!sec.classList.contains("folded")) { dispatchEvent(new Event("resize")); window.EquityChart?.render?.(); }
    }
  });

  let queued = false;
  function apply() { queued = false; try { intros(); feedMount(); cards(); charts(); feedRender(); } catch (e) { console.warn("layout", e); } }
  new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(apply); } })
    .observe(document.querySelector("main") || document.body, {childList: true, subtree: true});
  setInterval(apply, 3000);
  apply();
})();

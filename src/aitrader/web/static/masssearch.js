"use strict";
// «Массовый поиск · ранняя история» в пульте (владелец, 06.12.2026: «Занимайся массовым поиском прибыльных алгоритмов,
// новых чемпионов»; всё новое — в пульте, понятные единицы). Только просмотр: ничего здесь не торгует.
// Подключается из classic.js и сама встаёт рядом с «Классикой» (control.html/control.js не трогаются: они в открытом PR ChatGPT).
// Данные — отчёты лаборатории прямо из репозитория (обновляются с каждым прогоном, без перезапуска бота):
//   research/prehistory/report.json         стратегии на ранней истории (Binance до Bybit) и на других монетах
//   research/prehistory/recent/report.json  те же правила на последних ~3,3 годах Bybit других монет
//   research/deep/best.json                 массовый поиск (3000 вариантов на правило и монету)
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/";
  const X = {early: null, recent: null, deep: null, err: "", sig: "", sort: "recent", at: 0};
  const p1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), 1) + " %";
  const pc = (v) => v == null || isNaN(v) ? "—" : nf(v * 100, 1) + " %";
  const day = (ms) => new Date(ms).toLocaleDateString("ru-RU", {month: "short", year: "numeric"});
  const coin = (pair) => String(pair || "").split("/")[0];
  const params = (p) => Object.entries(p || {}).filter(([k]) => k !== "model").map(([, v]) => v).join("/");

  async function get(path) {
    const r = await fetch(RAW + path + "?t=" + Math.floor(Date.now() / 300000), {cache: "no-store"});
    if (!r.ok) throw new Error(`${path} → ${r.status}`);
    return r.json();
  }

  async function load(force) {
    if (!force && !["lab", "overview"].includes(S.tab)) return;
    if (!force && Date.now() - X.at < 5 * 60e3 && X.early) return render();
    X.at = Date.now();
    const [e, r, d] = await Promise.allSettled([get("research/prehistory/report.json"),
      get("research/prehistory/recent/report.json"), get("research/deep/best.json")]);
    X.early = e.status === "fulfilled" ? e.value : X.early;
    X.recent = r.status === "fulfilled" ? r.value : X.recent;
    X.deep = d.status === "fulfilled" ? d.value : X.deep;
    X.err = e.status === "rejected" ? e.reason.message : "";
    X.sig = "";
    render();
  }

  // one row per rule taken to other coins: early history and recent Bybit, as a portfolio of the top-80
  function families() {
    const rec = new Map(((X.recent || {}).families || []).map((f) => [f.origin, f]));
    return ((X.early || {}).families || []).map((f) => ({e: f, r: rec.get(f.origin) || {}}))
      .filter((x) => x.e.portfolio_top || (x.r || {}).portfolio_top);
  }

  function famRows(list) {
    const k = X.sort;
    const val = (x) => k === "early" ? (x.e.portfolio_top || {}).cagr : k === "trades" ? (x.r.portfolio_top || {}).trades_day : (x.r.portfolio_top || {}).cagr;
    return list.slice().sort((a, b) => (val(b) ?? -1e9) - (val(a) ?? -1e9)).map((x) => {
      const e = x.e.portfolio_top || {}, r = x.r.portfolio_top || {};
      const ok = (e.cagr > 0) && (r.cagr > 0);
      return `<tr class="click" data-o="${esc(x.e.origin)}">
        <td><b>${esc(x.e.name || x.e.strategy)} ${esc(x.e.timeframe || "")}</b><div class="dim">${esc(params(x.e.params))} · найдено на ${esc(coin(x.e.pair))}</div></td>
        <td class="r num ${cls(e.cagr)}"><b>${p1(e.cagr)}</b><div class="dim">просадка ${nf(e.dd || 0, 1)} %</div></td>
        <td class="r num ${cls(r.cagr)}"><b>${p1(r.cagr)}</b><div class="dim">просадка ${nf(r.dd || 0, 1)} %</div></td>
        <td class="r num">${r.trades_day != null ? nf(r.trades_day, 1) : "—"}</td>
        <td class="r num">${x.e.coins ? `${x.e.profitable} из ${x.e.coins}` : "—"}<div class="dim">${x.r.coins ? `${x.r.profitable} из ${x.r.coins}` : ""}</div></td>
        <td style="min-width:150px">${spark(r.curve || [])}</td>
        <td>${ok ? pill("держится в оба периода", "good") : pill("не держится", "crit")}</td></tr>`;
    }).join("");
  }

  const FHEAD = `<thead><tr><th>Правило (без изменений на всех монетах)</th>
    <th class="r sortable" data-s="early">2018–2023, ранняя история<br><span class="dim">% в год · топ-80</span></th>
    <th class="r sortable" data-s="recent">2024–2026, Bybit<br><span class="dim">% в год · топ-80</span></th>
    <th class="r sortable" data-s="trades">Сделок в день<br><span class="dim">все 80 монет</span></th>
    <th class="r">Монет в плюсе<br><span class="dim">ранняя / Bybit</span></th><th>Счёт 2024–2026</th><th>Итог</th></tr></thead>`;

  function ownRows(rows) {
    return rows.map((x) => {
      const r = x.prehistory || {}, pre = r.pre || {};
      return `<tr><td><b>${esc(coin(x.pair))}</b></td><td>${esc(x.name || x.strategy)} ${esc(x.timeframe || "")}<div class="dim">${esc(params(x.params))}</div></td>
        <td class="r num ${cls(x.cagr)}">${p1(x.cagr)}</td>
        <td class="num dim">${r.judged_from ? day(r.judged_from) + " → " + day(r.to) : "—"}</td>
        <td class="r num">${pre.trades ?? "—"}</td><td class="r num ${cls(pre.cagr)}"><b>${p1(pre.cagr)}</b></td>
        <td class="r num">${pre.dd != null ? nf(pre.dd, 1) + " %" : "—"}</td>
        <td class="r num">${pc(r.p_null)}</td>
        <td>${x.verdict.startsWith("✓") ? pill(x.verdict, "good") : x.verdict.startsWith("~") ? pill(x.verdict, "warn") : x.verdict.startsWith("✗") ? pill(x.verdict, "crit") : `<span class="dim">${esc(x.verdict)}</span>`}</td></tr>`;
    }).join("");
  }
  const OHEAD = `<thead><tr><th>Монета</th><th>Стратегия</th><th class="r">На Bybit<br><span class="dim">% в год</span></th><th>Ранняя история</th>
    <th class="r">Сделок</th><th class="r">% в год</th><th class="r">Худшая просадка</th><th class="r">Шанс, что это везение</th><th>Итог</th></tr></thead>`;

  function deepHtml() {
    const d = X.deep;
    if (!d || !d.stats) return `<div class="dim">Массовый поиск (3000 вариантов на правило и монету, 10 случайных копий) ещё считается — итог появится здесь сам.</div>`;
    const st = d.stats;
    return `<div class="dim" style="line-height:1.55">Массовый поиск, ${esc(String(d.created || "").slice(0, 16).replace("T", " "))} UTC: ${nf(st.evaluated || 0, 0)} бэктестов на ${st.crypto_screened} монетах.
      Семь проверок прошли <b>${st.passed_seven}</b>; на случайной копии истории (без закономерностей) тот же поиск «находит» <b>${st.decoy_survivors_per_copy}</b> на копию.
      Галочку получили ${st.accepted} на ${st.coins_beating_luck} монетах. Все его находки прогоняются через раннюю историю — они в таблицах ниже с пометкой «массовый поиск».</div>`;
  }

  function render() {
    const ov = $("#msOverview"), lab = $("#msLab");
    if (!ov && !lab) return;
    const sig = JSON.stringify([(X.early || {}).created, (X.recent || {}).created, (X.deep || {}).created, X.sort, S.tab, X.err]);
    if (sig === X.sig) return;
    X.sig = sig;
    if (!X.early) {
      const msg = `<div class="empty">${X.err ? "Ошибка: " + esc(X.err) : "Загрузка…"}</div>`;
      if (ov) ov.innerHTML = msg; if (lab) lab.innerHTML = msg;
      return;
    }
    const fam = families(), st = X.early.stats || {};
    const table = (list) => `<div class="scroll"><table>${FHEAD}<tbody>${famRows(list)}</tbody></table></div>`;
    const good = fam.filter((x) => (x.e.portfolio_top || {}).cagr > 0 && (x.r.portfolio_top || {}).cagr > 0);
    if (ov) {
      ov.innerHTML = `<div class="dim" style="margin-bottom:8px">Правило, которое держится и на годах до Bybit (их не видел ни один поиск), и на последних годах Bybit — на 80 самых
        оборотных монетах сразу, каждой 1/80 депозита, плечо 1. Нажмите на строку — подробности по годам.</div>` +
        (good.length ? table(good.slice(0, 6)) : `<div class="empty">Пока ни одно правило не держится в оба периода.</div>`);
    }
    if (lab) {
      const rows = X.early.rows || [];
      const champs = rows.filter((x) => (x.sources || []).some((s) => s === "champion" || s === "owner"));
      const conf = rows.filter((x) => x.verdict === "✓ подтверждена").sort((a, b) => a.prehistory.p_null - b.prehistory.p_null);
      lab.innerHTML = `<div class="dim" style="font-size:12.5px;line-height:1.55;margin-bottom:10px">
        Все поиски проекта видят только последние ~3,3 года Bybit. Многие монеты годами торговались на Binance раньше — эти свечи не видел ни один поиск,
        поэтому это самая честная проверка: та же стратегия, те же параметры и выходы, ничего не подбирается заново. Мерило — та же стратегия на
        ${esc(X.early.nulls)} «пустых» копиях той же истории (те же размахи, тот же рост или падение монеты, те же комиссии, но без закономерностей).
        <b>«Шанс, что это везение»</b> — доля пустых копий, где стратегия заработала не меньше. Если бы поиск находил одно везение, около 10 % его стратегий
        показали бы шанс везения ≤ 10 %; у ежедневного отбора таких ${st.p10} из ${st.judged} — почти везение. Зато правила ниже держатся на десятках монет сразу.</div>
        ${deepHtml()}
        <h2 style="margin:14px 0 4px">Одно правило на всём рынке <span class="sub">нажмите на заголовок — сортировка, на строку — по годам</span></h2>${table(fam)}
        <h2 style="margin:18px 0 4px">Чемпионы демо и твои стратегии на ранней истории</h2>
        <div class="scroll"><table>${OHEAD}<tbody>${ownRows(champs)}</tbody></table></div>
        <h2 style="margin:18px 0 4px">Подтверждены ранней историей своей монеты <span class="sub">в плюсе, прибыль ÷ убытки ≥ 1,2, шанс везения ≤ 5 %</span></h2>
        <div class="scroll" style="max-height:420px"><table>${OHEAD}<tbody>${ownRows(conf) || `<tr><td colspan="9" class="empty">Нет</td></tr>`}</tbody></table></div>
        <div class="dim" style="margin-top:8px">Прогоны: ранняя история ${esc(X.early.run_id)} (${esc(String(X.early.created || "").slice(0, 16).replace("T", " "))} UTC)${X.recent ? `, Bybit ${esc(X.recent.run_id)}` : ""}.
          Отчёты: research/prehistory/REPORT.md и research/prehistory/recent/REPORT.md. На демо ничего отсюда не попадает без решения владельца.</div>`;
    }
    [ov, lab].forEach((el) => {
      if (!el) return;
      el.querySelectorAll("tr[data-o]").forEach((tr) => tr.onclick = () => openFamily(tr.dataset.o));
      el.querySelectorAll("th[data-s]").forEach((th) => th.onclick = () => { X.sort = th.dataset.s; X.sig = ""; render(); });
    });
  }

  function years(pf) {
    return Object.entries((pf || {}).years || {}).map(([y, v]) => `<span class="${cls(v)}">${y}: ${p1(v)}</span>`).join(" · ") || "—";
  }

  function openFamily(origin) {
    const x = families().find((f) => f.e.origin === origin);
    if (!x) return;
    closeDrawer();
    const e = x.e, r = x.r;
    const block = (title, f, note) => {
      const top = f.portfolio_top || {}, all = f.portfolio_all || {};
      const best = (f.best || []).filter((b) => b.p <= 0.1).slice(0, 8).map((b) => `${esc(coin(b.pair))} (${pc(b.p)})`).join(", ") || "—";
      return `<h2 style="margin:14px 0 4px">${title} <span class="sub">${note}</span></h2>
        <div class="kv2">
          <div><span>Топ-80, % в год</span><b class="num ${cls(top.cagr)}">${p1(top.cagr)}</b><span class="num">худшая просадка ${nf(top.dd || 0, 1)} % · ${top.coins || 0} монет</span></div>
          <div><span>Все монеты, % в год</span><b class="num ${cls(all.cagr)}">${p1(all.cagr)}</b><span class="num">худшая просадка ${nf(all.dd || 0, 1)} % · ${all.coins || 0} монет</span></div>
          <div><span>Монет в плюсе</span><b class="num">${f.profitable ?? "—"} из ${f.coins ?? "—"}</b><span class="num">шанс везения ≤ 10 % на ${f.p10 ?? "—"} (везение дало бы ~${Math.round((f.coins || 0) / 10)})</span></div>
          <div><span>Сделок в день</span><b class="num">${top.trades_day != null ? nf(top.trades_day, 1) : "—"}</b><span class="num">на всех 80 монетах вместе</span></div>
        </div>
        <div class="dim" style="margin:6px 0">По годам (топ-80): ${years(top)}</div>
        <div class="dim" style="margin:0 0 6px">Самые сильные монеты: ${best}</div>
        <div style="height:150px">${spark(top.curve || [])}</div>`;
    };
    $("#dbody").innerHTML = `<h3>${esc(e.name || e.strategy)} ${esc(e.timeframe || "")} · ${esc(params(e.params))}</h3>
      <div class="dim" style="margin:2px 0 10px">Найдено ежедневным отбором на ${esc(coin(e.pair))}; выходы: стоп ${esc(e.exits?.sl)} ATR, цель ${esc(e.exits?.tp || "нет")} R, трейлинг ${esc(e.exits?.tr || "нет")} ATR.
        Здесь — то же правило без изменений на остальных монетах; своя монета не учитывается. Каждая монета получает равную долю депозита, плечо 1, издержки Bybit.</div>
      ${block("Ранняя история (Binance, до Bybit)", e, "этих лет не видел ни один поиск")}
      ${r.coins ? block("Последние ~3 года Bybit", r, "те же годы, что видит поиск, но на других монетах") : ""}`;
    $("#drawer").classList.add("open", "wide"); $("#drawer").scrollTop = 0;
  }

  // The card mounts itself next to «Классика» and follows its loading: control.html and control.js stay untouched
  // while they are in ChatGPT's open PR (docs/COLLAB.md, rule 2). classic.js loads this file.
  function mount() {
    const ov = $("#clOverview")?.closest("section"), lab = $("#clLab")?.closest("section");
    if (ov && !$("#msOverview")) ov.insertAdjacentHTML("beforebegin", `<section class="card c12" data-tab="overview">
      <h2>Новые чемпионы · одно правило на всём рынке <span class="sub">держится на годах до Bybit, которых не видел ни один поиск, и на последних годах Bybit</span></h2>
      <div id="msOverview"><div class="empty">Загрузка…</div></div></section>`);
    if (lab && !$("#msLab")) lab.insertAdjacentHTML("beforebegin", `<section class="card c12" data-tab="lab">
      <h2>Массовый поиск · ранняя история · одно правило на всём рынке <span class="sub">все находки поиска на годах до Bybit и на других монетах — всё по клику</span></h2>
      <div id="msLab"><div class="empty">Загрузка…</div></div></section>`);
    const C = window.Classic;
    if (C && !C.__mass) {
      const L = C.load, R = C.render;
      C.load = async function (force) { const r = await L(force); load(force).catch(() => {}); return r; };
      C.render = function () { R(); try { render(); } catch (e) { console.warn("MassSearch", e); } };
      C.__mass = true;
    }
    if (["lab", "overview"].includes(S.tab)) load(true).catch(() => {});
  }

  window.MassSearch = {load, render};
  mount();
})();

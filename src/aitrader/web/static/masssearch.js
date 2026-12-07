"use strict";
// «Массовый поиск · ранняя история» в пульте (владелец, 06.12.2026: «Занимайся массовым поиском прибыльных алгоритмов,
// новых чемпионов»; всё новое — в пульте, понятные единицы). Только просмотр: ничего здесь не торгует.
// Подключается из classic.js и сама встаёт рядом с «Классикой» (control.html/control.js не трогаются: они в открытом PR ChatGPT).
// Данные — отчёты лаборатории прямо из репозитория (обновляются с каждым прогоном, без перезапуска бота):
//   research/prehistory/report.json         стратегии на ранней истории (Binance до Bybit) и на других монетах
//   research/prehistory/recent/report.json  те же правила на последних ~3,3 годах Bybit других монет
//   research/deep/best.json                 массовый поиск (3000 вариантов на правило и монету)
//   research/shadow/report.json             тень: правила записываются вперёд без сделок
//   research/marketwide/{picks,early/report,recent/report}.json  поиск правил для всего рынка
//   research/marketwide/reverse/{picks,recent/report,early/report}.json  обратный поиск (выбор на ранней истории)
//   research/marketwide/portfolio.json      портфель чемпионов: все выдержавшие правила вместе
//   research/newassets/report.json          новые активы: правила чемпионов на молодых монетах и акциях
//   research/shadow-stocks/report.json      тень акций
//   research/single/result.json             одиночные чемпионы: поиск на ранней истории актива, проверка на его годах Bybit
//   research/single1h{,-split,-rev}/result.json  одиночные чемпионы v2 на свечах 1h (поиск и проверка те же, правила вердикта те же)
//   research/single-y1/result.json, research/single15m/result.json  v3: активы с 1–2 ранними годами (1h–12h) и свечи 15m
//   research/single-pooled.json           одна поправка на все поиски одиночных стратегий вместе (scripts/single_pooled.py)
//   research/single-cv-tf/{cv,result}.json, research/single-cv-tf-rev/result.json  перекрёстная проверка в обе эпохи (07.12),
//     гипотеза = актив × тип × таймфрейм; research/single-cv/cv.json — первый прогон (актив × тип);
//   research/single-cv15/cv.json  та же двойная проверка на свечах 15m (07.12, research/single-cv15/protocol.json)
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/";
  const X = {early: null, recent: null, deep: null, shadow: null, picks: null, mwEarly: null, mwRecent: null, rvPicks: null, rvRecent: null, rvEarly: null, book: null, na: null, shStocks: null, single: null, singleRev: null, singleSplit: null, s1h: null, s1hSplit: null, s1hRev: null, sY1: null, s15: null, pooled: null, cv: null, cv1: null, cvF: null, cvR: null, cvF1: null, cvR1: null, err: "", sig: "", sort: "recent", at: 0};
  const p1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), 1) + " %";
  const pc = (v) => v == null || isNaN(v) ? "—" : nf(v * 100, 1) + " %";
  const day = (ms) => new Date(ms).toLocaleDateString("ru-RU", {month: "short", year: "numeric"});
  const coin = (pair) => String(pair || "").split("/")[0];
  const params = (p) => Object.entries(p || {}).filter(([k]) => k !== "model" && k !== "zero").map(([, v]) => v).join("/");

  async function get(path) {
    const r = await fetch(RAW + path + "?t=" + Math.floor(Date.now() / 300000), {cache: "no-store"});
    if (!r.ok) throw new Error(`${path} → ${r.status}`);
    return r.json();
  }

  async function load(force) {
    if (!force && !["lab", "overview"].includes(S.tab)) return;
    if (!force && Date.now() - X.at < 5 * 60e3 && X.early) return render();
    X.at = Date.now();
    const [e, r, d, sh, pk, me, mr, rp, rr, re, bk, na, ss, sg, sgr, sgs, h1, h1s, h1r, y1, m15, pl, cv, cvf, cvr, cv1, cvf1, cvr1, cv15] = await Promise.allSettled([get("research/prehistory/report.json"),
      get("research/prehistory/recent/report.json"), get("research/deep/best.json"), get("research/shadow/report.json"),
      get("research/marketwide/picks.json"), get("research/marketwide/early/report.json"), get("research/marketwide/recent/report.json"),
      get("research/marketwide/reverse/picks.json"), get("research/marketwide/reverse/recent/report.json"),
      get("research/marketwide/reverse/early/report.json"), get("research/marketwide/portfolio.json"),
      get("research/newassets/report.json"), get("research/shadow-stocks/report.json"), get("research/single/result.json"),
      get("research/single-rev/result.json"), get("research/single-split/result.json"), get("research/single1h/result.json"),
      get("research/single1h-split/result.json"), get("research/single1h-rev/result.json"), get("research/single-y1/result.json"),
      get("research/single15m/result.json"), get("research/single-pooled.json"), get("research/single-cv-tf/cv.json"),
      get("research/single-cv-tf/result.json"), get("research/single-cv-tf-rev/result.json"), get("research/single-cv/cv.json"),
      get("research/single-cv/result.json"), get("research/single-cv-rev/result.json"), get("research/single-cv15/cv.json")]);
    const ok = (x, old) => x.status === "fulfilled" ? x.value : old;
    X.early = ok(e, X.early); X.recent = ok(r, X.recent); X.deep = ok(d, X.deep); X.shadow = ok(sh, X.shadow);
    X.picks = ok(pk, X.picks); X.mwEarly = ok(me, X.mwEarly); X.mwRecent = ok(mr, X.mwRecent);
    X.rvPicks = ok(rp, X.rvPicks); X.rvRecent = ok(rr, X.rvRecent); X.rvEarly = ok(re, X.rvEarly); X.book = ok(bk, X.book);
    X.na = ok(na, X.na); X.shStocks = ok(ss, X.shStocks); X.single = ok(sg, X.single); X.singleRev = ok(sgr, X.singleRev); X.singleSplit = ok(sgs, X.singleSplit);
    X.s1h = ok(h1, X.s1h); X.s1hSplit = ok(h1s, X.s1hSplit); X.s1hRev = ok(h1r, X.s1hRev);
    X.sY1 = ok(y1, X.sY1); X.s15 = ok(m15, X.s15); X.pooled = ok(pl, X.pooled);
    X.cv = ok(cv, X.cv); X.cvF = ok(cvf, X.cvF); X.cvR = ok(cvr, X.cvR);
    X.cv1 = ok(cv1, X.cv1); X.cvF1 = ok(cvf1, X.cvF1); X.cvR1 = ok(cvr1, X.cvR1); X.cv15 = ok(cv15, X.cv15);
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

  function shadowHtml(short, doc) {
    const d = doc || X.shadow;
    if (!d || !d.variants) return `<div class="dim">Тень ещё не прислала первый отчёт.</div>`;
    const list = short ? d.variants.filter((v) => v.primary) : d.variants;
    const name = (v) => `${{macd: "MACD", hma_trend: "Разворот Hull MA"}[v.strategy] || v.strategy || "MACD"} ${v.timeframe || "12h"} ${params(v.params)}`;
    const rows = list.map((v) => {
      const b = v.top80 || {}, e = v.expected || {};
      return `<tr><td><b>${esc(name(v))}</b>${v.primary ? " " + pill("основной", "good") : ""}<div class="dim">найден на ${esc(coin(v.found_on))}</div></td>
        <td class="r num">${nf(b.days || 0, 1)}</td><td class="r num">${b.entries ?? 0}</td><td class="r num">${b.closed ?? 0} (${b.wins ?? 0})</td>
        <td class="r num">${b.open ?? 0}</td><td class="r num ${cls(b.total_pct)}"><b>${p1(b.total_pct)}</b></td>
        <td class="r num">${p1(e.to_date_pct)}</td><td class="r num">${b.entries_day != null ? nf(b.entries_day, 1) : "—"} <span class="dim">(${e.trades_day != null ? nf(e.trades_day, 1) : "—"})</span></td></tr>`;
    }).join("");
    const where = d.kind === "stock" ? `на ${d.universe ? d.universe.coins : ""} акциях и ETF Bybit (равная доля на бумагу, плечо 1)` : "на 80 самых оборотных монетах (1/80 депозита на монету, плечо 1)";
    return `<div class="dim" style="margin-bottom:6px">Запись вперёд без сделок с ${esc(String(d.start || "").slice(0, 10))} ${where}
      Свечи до ${d.data_to ? new Date(d.data_to + 12 * 3600e3).toLocaleString("ru-RU", {day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"}) : "—"}. Решение о демо — после 60 дней и 100 закрытых сделок, только твоё.</div>
      <div class="scroll"><table><thead><tr><th>Правило</th><th class="r">Дней</th><th class="r">Входов</th><th class="r">Закрыто (в плюсе)</th><th class="r">Открыто</th>
      <th class="r">Итог с начала</th><th class="r">Ожидание по бэктесту</th><th class="r">Входов в день (бэктест)</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function marketwideHtml(reverse) {
    const picks = ((reverse ? X.rvPicks : X.picks) || {}).picks || [];
    if (!picks.length) return `<div class="dim">${reverse ? "Обратный поиск" : "Поиск правил для всего рынка"} ещё не прислал результат.</div>`;
    const e = new Map((((reverse ? X.rvEarly : X.mwEarly) || {}).families || []).map((f) => [f.origin, f]));
    const r = new Map((((reverse ? X.rvRecent : X.mwRecent) || {}).families || []).map((f) => [f.origin, f]));
    const exam = (x) => reverse ? x.r : x.e;
    const holds = (f) => f && f.coins && ((f.portfolio_top || {}).cagr > 0) && f.profitable / f.coins >= 0.55 && f.p10 / f.coins >= 0.2;
    const list = picks.map((p) => ({p, e: e.get(p.id), r: r.get(p.id)})).sort((a, b) =>
      (holds(exam(b)) - holds(exam(a))) || (((exam(b) || {}).portfolio_top || {}).cagr || -1e9) - (((exam(a) || {}).portfolio_top || {}).cagr || -1e9));
    const n = list.filter((x) => holds(exam(x))).length;
    const rows = list.map((x) => {
      const {p, e: f0, r: g} = x, f = exam(x);
      const et = (f0 || {}).portfolio_top || {}, rt = (g || {}).portfolio_top || {};
      return `<tr><td><b>${esc(p.name)} ${esc(p.timeframe)}</b><div class="dim">${esc(params(p.params))} · стоп ${esc(p.exits.sl)} ATR${p.exits.tp ? `, цель ${esc(p.exits.tp)} R` : ""}${p.exits.tr ? `, трейлинг ${esc(p.exits.tr)} ATR` : ""}</div></td>
        <td class="r num ${cls(et.cagr)}"><b>${p1(et.cagr)}</b><div class="dim">просадка ${nf(et.dd || 0, 1)} %</div></td>
        <td class="r num ${cls(rt.cagr)}">${p1(rt.cagr)}<div class="dim">просадка ${nf(rt.dd || 0, 1)} %</div></td>
        <td class="r num">${rt.trades_day != null ? nf(rt.trades_day, 1) : "—"}</td>
        <td class="r num">${f ? `${f.profitable} из ${f.coins}` : "—"}<div class="dim">${f ? `везение ≤ 10 %: ${f.p10}` : ""}</div></td>
        <td>${holds(f) ? pill("держится", "good") : pill("не держится", "crit")}</td></tr>`;
    }).join("");
    const intro = reverse
      ? `Шаг 1: ${picks.length} лучших из ~30 000 правил по ранней истории всех монет (2018–2023). Шаг 2: те же правила на последних годах Bybit, которых этот поиск не видел.`
      : `Шаг 1: ${picks.length} лучших из ~13 000 правил, каждое сразу на всём топ-80 последних лет Bybit. Шаг 2: те же правила на ранней истории монет, которую поиск не видел.`;
    return `<div class="dim" style="margin-bottom:6px">${intro} <b>Держатся ${n} из ${picks.length}</b> — они добавлены в тень.</div>
      <div class="scroll" style="max-height:460px"><table><thead><tr><th>Правило</th>
      <th class="r">2018–2023, ранняя история<br><span class="dim">топ-80, % в год${reverse ? " (здесь его выбирали)" : ""}</span></th>
      <th class="r">2024–2026, Bybit<br><span class="dim">топ-80, % в год${reverse ? "" : " (здесь его выбирали)"}</span></th><th class="r">Сделок в день</th>
      <th class="r">Монет в плюсе (${reverse ? "Bybit" : "ранняя"})</th><th>Итог</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  const FAMILY = {macd: "trend", ema_cross: "trend", supertrend: "trend", hma_trend: "trend", donchian: "trend", adx_di: "trend",
    zscore: "revert", bb_revert: "revert", rsi_revert: "revert", stoch: "revert"};
  const strong = (r) => r.single === "✓✓ очень сильный" || r.single === "✓ сильный";

  // assets where the same kind of strategy is strong in both directions (chosen on the early years → tested on Bybit, and back)
  function bothHtml() {
    const f = (X.single || {}).rows || [], b = (X.singleRev || {}).rows || [];
    if (!f.length || !b.length) return "";
    const out = [];
    for (const x of f.filter(strong)) for (const y of b.filter(strong)) {
      if (x.pair !== y.pair || FAMILY[x.strategy] !== FAMILY[y.strategy]) continue;
      const same = JSON.stringify([x.strategy, x.timeframe, x.params, x.exits]) === JSON.stringify([y.strategy, y.timeframe, y.params, y.exits]);
      out.push(`<tr><td><b>${esc(coin(x.pair))}</b></td><td>${FAMILY[x.strategy] === "trend" ? "тренд" : "возврат к среднему"}</td>
        <td>${esc(x.name || x.strategy)} ${esc(x.timeframe)} <span class="dim">${esc(params(x.params))}</span><div class="dim">шанс везения ${pcS(x.bybit.p_null)}</div></td>
        <td>${esc(y.name || y.strategy)} ${esc(y.timeframe)} <span class="dim">${esc(params(y.params))}</span><div class="dim">шанс везения ${pcS(y.bybit.p_null)}</div></td>
        <td>${same ? pill("одна и та же стратегия", "good") : ""}</td></tr>`);
    }
    if (!out.length) return "";
    return `<h3 style="margin:10px 0 4px">Двойное подтверждение — сильнее всего</h3><div class="dim" style="margin-bottom:6px">Тот же тип стратегии на том же активе силён в обе стороны: выбран по ранним годам и держится на Bybit, и выбран по годам Bybit и держится на ранних.</div>
      <div class="scroll"><table><thead><tr><th>Актив</th><th>Тип</th><th>Выбор по ранним годам → проверка на Bybit</th><th>Выбор по Bybit → проверка на ранних</th><th></th></tr></thead><tbody>${out.join("")}</tbody></table></div>`;
  }
  const pcS = (p) => p == null ? "—" : p < 0.0001 ? "< 0,01 %" : nf(p * 100, 2) + " %";

  function singleHtml(short, rev, split, h1, dx, hx) {
    const d = dx || (h1 ? (split ? X.s1hSplit : rev ? X.s1hRev : X.s1h) : split ? X.singleSplit : rev ? X.singleRev : X.single);
    if (!d || !d.rows) return `<div class="dim">Поиск одиночных чемпионов ещё не прислал итог.</div>`;
    const rank = {"✓✓ очень сильный": 0, "✓ сильный": 1, "~ кандидат": 2};
    const rows = d.rows.filter((r) => r.single in rank && (!short || rank[r.single] <= 1));
    const pc2 = (p) => p == null ? "—" : p < 0.0001 ? "< 0,01 %" : nf(p * 100, 2) + " %";
    const c = d.counts || {};
    const how = hx ? hx : h1
      ? (split ? `Свечи 1h, активы без двух ранних лет: выбор до 01.12.2025, проверка на годе после (${d.judged} на проверке).`
        : rev ? `Свечи 1h, обратное направление: выбор по годам Bybit, проверка на ранней истории (${d.judged} на проверке).`
        : `Свечи 1h (вдвое больше сделок, чем у 2h): выбор по ранней истории, проверка на годах Bybit — на ценах Binance того же актива (${d.judged} на проверке), против 1000–10 000 «пустых» копий.`)
      : split
      ? `Активы без ранней истории (MNT, ATH, ETHFI, молодые монеты): выбор по годам Bybit до 01.12.2025, проверка на годе после (${d.judged} на проверке). Год проверки — слабее трёх лет: сильных почти столько, сколько дало бы везение.`
      : rev
      ? `Обратное направление: каждый актив искался по своим годам Bybit; лучшие (${d.judged} на проверке) проверены на ранней истории Binance этого же актива, которой поиск не видел.`
      : `Каждый актив с ≥ 2 годами ранней истории (${d.judged} стратегий на проверке) искался только по ранней истории (Binance, до Bybit);
      лучшие проверены на годах Bybit этого же актива, которых поиск не видел, против 1000–10 000 «пустых» копий.`;
    return `<div class="dim" style="margin-bottom:6px">${how}
      <b>Очень сильных — ${c["✓✓ очень сильный"] || 0}</b> (проходят поправку на число проверок), сильных — ${c["✓ сильный"] || 0} (везение дало бы ~${Math.round((d.judged || 0) / 100)}), кандидатов — ${c["~ кандидат"] || 0}.
      ${h1 || hx ? "Эти стратегии в тень пока не добавлены." : "Все сильные записываются в тени с 07.12 — каждый на своём активе."}</div>
      <div class="scroll"><table><thead><tr><th>Актив</th><th>Стратегия</th><th class="r">${split ? "Bybit до 12.2025 (выбор)" : rev ? "Bybit (выбор)" : "Ранняя история"}<br><span class="dim">% в год · просадка</span></th>
      <th class="r">${split ? "Последний год (проверка)" : rev ? "Ранняя история (проверка)" : "Bybit (проверка)"}<br><span class="dim">% в год · просадка</span></th><th class="r">Сделок</th><th class="r">Прибыль ÷ убытки</th><th class="r">Шанс, что это везение</th><th>Итог</th></tr></thead><tbody>${rows.map((r) => {
        const e = r.early || {}, b = (r.bybit || {}).pre || {};
        return `<tr><td><b>${esc(coin(r.pair))}</b></td><td>${esc(r.name || r.strategy)} ${esc(r.timeframe)}<div class="dim">${esc(params(r.params))} · стоп ${esc(r.exits.sl)} ATR${r.exits.tp ? `, цель ${esc(r.exits.tp)} R` : ""}${r.exits.tr ? `, трейлинг ${esc(r.exits.tr)} ATR` : ""}</div></td>
          <td class="r num ${cls(e.cagr)}">${p1(e.cagr)}<div class="dim">${nf(e.dd || 0, 1)} %</div></td><td class="r num ${cls(b.cagr)}"><b>${p1(b.cagr)}</b><div class="dim">${nf(b.dd || 0, 1)} %</div></td>
          <td class="r num">${b.trades ?? "—"}</td><td class="r num">${b.pf != null ? nf(b.pf, 2) : "—"}</td><td class="r num">${pc2((r.bybit || {}).p_null)}</td>
          <td>${r.single.startsWith("✓✓") ? pill(r.single, "good") : r.single.startsWith("✓") ? pill(r.single, "good") : pill(r.single, "warn")}</td></tr>`;
      }).join("")}</tbody></table></div>`;
  }

  // every strategy that passes the correction for the number of checks: its own run's, or the stricter one over the
  // 2h–12h and 1h forward searches together (research/single1h/result.json «pooled»: the same test years)
  function reliableHtml() {
    const runs = [[X.single, "2h–12h · ранние годы → Bybit"], [X.singleRev, "2h–12h · Bybit → ранние годы"],
      [X.singleSplit, "2h–12h · до 12.2025 → после"], [X.s1h, "1h · ранние годы → Bybit"], [X.s1hSplit, "1h · до 12.2025 → после"],
      [X.s1hRev, "1h · Bybit → ранние годы"], [X.sY1, "1h–12h · 1–2 ранних года → Bybit"], [X.s15, "15m · ранние годы → Bybit"],
      [X.cvF, "перекрёстная по таймфреймам · ранние годы → Bybit"], [X.cvR, "перекрёстная по таймфреймам · Bybit → ранние годы"],
      [X.cvF1, "перекрёстная · ранние годы → Bybit"], [X.cvR1, "перекрёстная · Bybit → ранние годы"]];
    const P = X.pooled || null;   // research/single-pooled.json: forward runs together, and every run of every direction
    const pool = P ? {checks: P.forward.checks, threshold: P.forward.threshold} : (X.s1h || {}).pooled || null;
    const strictIds = new Set(P ? P.all.passing.map((r) => r.id) : []);
    const excluded = new Set(P ? (P.excluded || []).map((r) => r.id) : []);   // other coin under the same ticker before the Bybit listing
    const by = new Map();
    const fine = (r) => { const b = (r.bybit || {}).pre || {}, p = (r.bybit || {}).p_null;
      return p != null && (b.trades || 0) >= 20 && (b.net || 0) > 0 && (b.pf || 0) >= 1.3 && p <= 0.01; };
    for (const [d, where] of runs) for (const r of (d || {}).rows || []) {
      if (r.invalid || excluded.has(r.id)) continue;
      const own = r.single === "✓✓ очень сильный";
      const forwardRun = d === X.single || d === X.s1h || d === X.sY1 || d === X.s15 || d === X.cvF || d === X.cvF1;
      const pooled = pool && forwardRun && fine(r) && r.bybit.p_null <= pool.threshold;
      if (!own && !pooled && !strictIds.has(r.id)) continue;
      const k = r.id || JSON.stringify([r.pair, r.strategy, r.timeframe, r.params, r.exits]);
      const x = by.get(k) || {r, where, own: false, pooled: false, strict: false};
      x.own = x.own || own; x.pooled = x.pooled || !!pooled; x.strict = x.strict || strictIds.has(r.id);
      by.set(k, x);
    }
    const list = [...by.values()].sort((a, b) => a.r.bybit.p_null - b.r.bybit.p_null);
    if (!list.length) return `<div class="dim">Пока ни одна стратегия не проходит поправку на число проверок.</div>`;
    const coins = new Set(list.map((x) => x.r.pair)).size;
    return `<div class="dim" style="margin-bottom:6px">Стратегии, которые выбраны на одной части истории своего актива, без изменений держатся на другой
      и проходят поправку на число проверок: <b>${list.length} на ${coins} активах</b>.
      «Своя поправка» — внутри своего поиска; «общая» — сразу на ${pool ? pool.checks : "все"} проверок всех поисков с одними и теми же годами проверки;
      ${P ? `«строже всех» — на все ${P.all.checks} проверок всех поисков во всех направлениях (её проходят ${P.all.passing.length}).` : ""}
      При такой поправке около 1 из 10 может оказаться везением. На демо — только по решению владельца.</div>
      <div class="scroll"><table><thead><tr><th>Актив</th><th>Стратегия</th><th>Поиск</th><th class="r">Проверка<br><span class="dim">% в год · просадка</span></th>
      <th class="r">Сделок</th><th class="r">Прибыль ÷ убытки</th><th class="r">Шанс, что это везение</th><th>Поправка</th></tr></thead><tbody>${list.map(({r, where, own, pooled, strict}) => {
        const b = r.bybit.pre || {};
        return `<tr><td><b>${esc(coin(r.pair))}</b></td><td>${esc(r.name || r.strategy)} ${esc(r.timeframe)}<div class="dim">${esc(params(r.params))} · стоп ${esc(r.exits.sl)} ATR${r.exits.tp ? `, цель ${esc(r.exits.tp)} R` : ""}${r.exits.tr ? `, трейлинг ${esc(r.exits.tr)} ATR` : ""}</div></td>
          <td class="dim">${esc(where)}</td><td class="r num ${cls(b.cagr)}"><b>${p1(b.cagr)}</b><div class="dim">${nf(b.dd || 0, 1)} %</div></td>
          <td class="r num">${b.trades ?? "—"}</td><td class="r num">${b.pf != null ? nf(b.pf, 2) : "—"}</td><td class="r num">${pcS(r.bybit.p_null)}</td>
          <td>${own ? pill("своя", "good") : ""} ${pooled ? pill("общая", "good") : ""} ${strict ? pill("строже всех", "good") : ""}</td></tr>`;
      }).join("")}</tbody></table></div>`;
  }

  // cross-validated in both eras (research/single-cv/protocol.json): each rule's best on the early years → judged on the
  // Bybit years, and its best on the Bybit years → judged on the early years; both must hold, Fisher's combined luck chance
  function cvHtml(short, first) {
    const d = first === "m15" ? X.cv15 : first ? X.cv1 : X.cv;
    const tfs = first === "m15" ? "15m" : "1h–12h";
    if (!d || !d.rows) return `<div class="dim">Перекрёстная проверка ещё не прислала итог.</div>`;
    const rank = {"✓✓ двойная проверка": 0, "✓ двойная": 1};
    const rows = d.rows.filter((h) => h.verdict in rank && (!short || rank[h.verdict] === 0 || !h.on_demo));
    const c = d.counts || {};
    const ex = (r) => `стоп ${esc(r.exits.sl)} ATR${r.exits.tp ? `, цель ${esc(r.exits.tp)} R` : ""}${r.exits.tr ? `, трейлинг ${esc(r.exits.tr)} ATR` : ""}`;
    const neu = new Set(d.rows.filter((h) => h.verdict === "✓✓ двойная проверка" && !h.on_demo).map((h) => h.pair)).size;
    const same = (h) => JSON.stringify([h.fold1.params, h.fold1.exits]) === JSON.stringify([h.fold2.params, h.fold2.exits]);
    return `<div class="dim" style="margin-bottom:6px">Для каждого из ${d.assets} активов с ≥ 2 годами в обеих эпохах, каждого из 10 типов стратегий${d.grid === "tf" ? ` и каждого таймфрейма (${tfs}) отдельно` : ""}:
      лучшая настройка на ранних годах (Binance, до Bybit) проверена на годах Bybit, и лучшая настройка на годах Bybit проверена на ранних годах.
      Обе проверки должны держаться сами (≥ 20 сделок, в плюсе, прибыль ÷ убытки ≥ 1,3, шанс везения ≤ 5 %); общий шанс везения — по Фишеру.
      <b>Двойная проверка — ${c["✓✓ двойная проверка"] || 0}</b> (общий шанс ≤ 0,1 % и поправка на ${d.hypotheses} гипотез), из них на новых монетах — ${neu};
      двойная без поправки — ${c["✓ двойная"] || 0}. Торговать — настройку первой проверки (выбрана на ранних годах, проверена на последних).
      На демо — только по решению владельца.</div>
      ${rows.length ? `<div class="scroll"><table><thead><tr><th>Актив</th><th>Стратегия для торговли</th><th class="r">Годы Bybit (проверка 1)<br><span class="dim">% в год · просадка</span></th>
      <th class="r">Сделок</th><th class="r">Прибыль ÷ убытки</th><th class="r">Шанс 1</th><th>Проверка 2: выбор по Bybit → ранние годы</th><th class="r">Общий шанс</th><th>Итог</th></tr></thead><tbody>${rows.map((h) => {
        const a = h.fold1, b = h.fold2, ta = a.test.pre || {}, tb = b.test.pre || {};
        return `<tr><td><b>${esc(coin(h.pair))}</b><div class="dim">${h.on_demo ? "уже на демо" : "новая монета"}</div></td>
          <td>${esc(h.name)} ${esc(a.timeframe)}<div class="dim">${esc(params(a.params))} · ${ex(a)}</div></td>
          <td class="r num ${cls(ta.cagr)}"><b>${p1(ta.cagr)}</b><div class="dim">${nf(ta.dd || 0, 1)} %</div></td><td class="r num">${ta.trades ?? "—"}</td>
          <td class="r num">${ta.pf != null ? nf(ta.pf, 2) : "—"}</td><td class="r num">${pcS(a.test.p_null)}</td>
          <td>${esc(b.timeframe)} <span class="dim">${esc(params(b.params))}</span><div class="dim">${tb.trades ?? "—"} сделок, ${p1(tb.cagr)} в год, прибыль ÷ убытки ${tb.pf != null ? nf(tb.pf, 2) : "—"}, шанс ${pcS(b.test.p_null)}</div></td>
          <td class="r num"><b>${pcS(h.p_cv)}</b></td><td>${pill(h.verdict, "good")}${same(h) ? " " + pill("одна и та же настройка", "good") : ""}</td></tr>`;
      }).join("")}</tbody></table></div>` : `<div class="empty">Ни одна гипотеза не держится в обе эпохи.</div>`}`;
  }

  function newAssetsHtml() {
    const d = X.na;
    if (!d || !d.rules) return `<div class="dim">Лаборатория новых активов ещё не прислала отчёт.</div>`;
    const KIND = {young: "Молодые монеты (90–900 дней на Bybit)", stock: "Акции и ETF Bybit (история 4–7 месяцев)"};
    const blocks = ["young", "stock"].map((k) => {
      const rows = d.rules.filter((g) => (g.kinds[k] || {}).judged >= 20).sort((a, b) =>
        (((b.kinds[k].portfolio || {}).cagr) ?? -1e9) - (((a.kinds[k].portfolio || {}).cagr) ?? -1e9)).slice(0, 12);
      if (!rows.length) return "";
      return `<h3 style="margin:10px 0 4px">${KIND[k]}</h3><div class="scroll"><table><thead><tr><th>Правило чемпиона</th><th class="r">Оценено</th>
        <th class="r">В плюсе</th><th class="r">Шанс везения ≤ 10 %<br><span class="dim">везение — ~10 %</span></th><th class="r">Портфель, % в год</th><th class="r">Просадка</th></tr></thead><tbody>${rows.map((g) => {
          const x = g.kinds[k], pf = x.portfolio || {};
          return `<tr><td><b>${esc(g.name)} ${esc(g.timeframe)}</b> <span class="dim">${esc(params(g.params))}</span></td><td class="r num">${x.judged} из ${x.assets}</td>
            <td class="r num">${nf(x.profitable / x.judged * 100, 0)} %</td><td class="r num">${nf(x.p10 / x.judged * 100, 0)} %</td>
            <td class="r num ${cls(pf.cagr)}"><b>${p1(pf.cagr)}</b></td><td class="r num">${nf(pf.dd || 0, 1)} %</td></tr>`;
        }).join("")}</tbody></table></div>`;
    }).join("");
    return `<div class="dim" style="margin-bottom:6px">Активы, которые все поиски пропускали: ${Object.entries(d.counts || {}).map(([k, v]) => `${({young: "молодые монеты", stock: "акции", metal: "металлы", energy: "нефть"})[k] || k} — ${v}`).join(", ")}.
      Правила чемпионов без изменений. На молодых монетах портфель в плюсе, но по отдельной монете — на уровне везения: доход дают несколько сильных трендов.
      Отдельный поиск на молодых монетах снова выбрал MACD 6h 26/40/15 (уже в тени). Акции: истории мало — лучшие правила поиска на акциях записываются в тени акций.</div>${blocks}`;
  }

  function bookHtml() {
    const b = X.book;
    if (!b || !b.books) return "";
    const rows = Object.entries(b.books).map(([name, x]) => `<tr><td><b>${esc(name)}</b><div class="dim">${x.rules.length} правил</div></td>
      <td class="r num ${cls(x.early.cagr)}"><b>${p1(x.early.cagr)}</b><div class="dim">просадка ${nf(x.early.dd || 0, 1)} %</div></td>
      <td class="r num ${cls(x.recent.cagr)}"><b>${p1(x.recent.cagr)}</b><div class="dim">просадка ${nf(x.recent.dd || 0, 1)} %</div></td>
      <td class="dim">${Object.entries(x.recent.years || {}).map(([y, v]) => `${y}: ${p1(v)}`).join(" · ")}</td></tr>`).join("");
    return `<div class="dim" style="margin-bottom:6px">Все правила, выдержавшие свою невиданную проверку, вместе: депозит поровну между правилами, внутри правила — 1/80 на монету, плечо 1.
      Средняя корреляция правил ${nf(b.mean_corr_recent || 0, 2)}: они похожи, поэтому выигрыш от сочетания умеренный.</div>
      <div class="scroll"><table><thead><tr><th>Портфель</th><th class="r">2018–2023<br><span class="dim">% в год</span></th><th class="r">2024–2026<br><span class="dim">% в год</span></th><th>По годам 2024–2026</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function render() {
    const ov = $("#msOverview"), lab = $("#msLab");
    if (!ov && !lab) return;
    const sig = JSON.stringify([(X.early || {}).created, (X.recent || {}).created, (X.deep || {}).created, (X.shadow || {}).created,
      (X.mwEarly || {}).created, (X.mwRecent || {}).created, (X.rvRecent || {}).created, (X.book || {}).created, (X.na || {}).created, (X.shStocks || {}).created, (X.single || {}).exam_run, (X.singleRev || {}).exam_run, (X.singleSplit || {}).exam_run, (X.s1h || {}).run, (X.s1hSplit || {}).run, (X.s1hRev || {}).run, (X.sY1 || {}).run, (X.s15 || {}).run, (X.pooled || {}).forward && X.pooled.forward.checks, (X.cv || {}).run, (X.cv15 || {}).run, X.sort, S.tab, X.err]);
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
        (good.length ? table(good.slice(0, 6)) : `<div class="empty">Пока ни одно правило не держится в оба периода.</div>`) +
        `<h2 style="margin:14px 0 4px">Самые надёжные стратегии <span class="sub">своя стратегия на своём активе, проходит поправку на число проверок</span></h2>${reliableHtml()}` +
        `<h2 style="margin:14px 0 4px">Двойная проверка <span class="sub">тип стратегии держится вне выборки в обеих эпохах</span></h2>${cvHtml(true)}` +
        `<h2 style="margin:14px 0 4px">Одиночные чемпионы</h2>${bothHtml()}${singleHtml(true)}` +
        `<h2 style="margin:14px 0 4px">Портфель чемпионов</h2>${bookHtml()}` +
        `<h2 style="margin:14px 0 4px">Тень · запись вперёд без сделок</h2>${shadowHtml(true)}`;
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
        <h2 style="margin:14px 0 4px">Тень · запись вперёд без сделок <span class="sub">правила, выдержавшие раннюю историю, — на живых свечах с 07.12</span></h2>${shadowHtml(false)}
        <h2 style="margin:18px 0 4px">Одиночные чемпионы <span class="sub">своя стратегия на своём активе: поиск на одной половине истории, проверка на другой</span></h2>${bothHtml()}
        <h3 style="margin:10px 0 4px">Выбор по ранним годам → проверка на годах Bybit</h3>${singleHtml(false)}
        <h3 style="margin:10px 0 4px">Выбор по годам Bybit → проверка на ранних годах</h3>${X.singleRev ? singleHtml(false, true) : ""}
        <h3 style="margin:10px 0 4px">Без ранней истории: выбор до 12.2025 → проверка на последнем годе</h3>${X.singleSplit ? singleHtml(false, false, true) : ""}
        <h2 style="margin:18px 0 4px">Самые надёжные стратегии <span class="sub">все поиски вместе</span></h2>${reliableHtml()}
        <h2 style="margin:18px 0 4px">Двойная проверка в обе эпохи <span class="sub">выбор на ранних годах → проверка на Bybit и выбор на Bybit → проверка на ранних</span></h2>${cvHtml(false)}
        ${X.cv15 ? `<h3 style="margin:10px 0 4px">Свечи 15m: та же двойная проверка (больше сделок на гипотезу)</h3>${cvHtml(false, "m15")}` : ""}
        ${X.cv1 ? `<h3 style="margin:10px 0 4px">Первый прогон: одна настройка на тип по всем таймфреймам</h3>${cvHtml(false, true)}` : ""}
        <h2 style="margin:18px 0 4px">Одиночные чемпионы v2 · свечи 1h <span class="sub">тот же поиск и те же правила вердикта на свечах 1h</span></h2>
        <h3 style="margin:10px 0 4px">Выбор по ранним годам → проверка на годах Bybit</h3>${X.s1h ? singleHtml(false, false, false, true) : `<div class="dim">Поиск 1h ещё не прислал итог.</div>`}
        ${X.s1hRev ? `<h3 style="margin:10px 0 4px">Выбор по годам Bybit → проверка на ранних годах</h3>${singleHtml(false, true, false, true)}` : ""}
        ${X.s1hSplit ? `<h3 style="margin:10px 0 4px">Без двух ранних лет: выбор до 12.2025 → проверка после</h3>${singleHtml(false, false, true, true)}` : ""}
        <h2 style="margin:18px 0 4px">Одиночные чемпионы v3 <span class="sub">новые активы и таймфреймы, те же правила вердикта</span></h2>
        <h3 style="margin:10px 0 4px">1–2 ранних года, 1h–12h → проверка на годах Bybit</h3>${X.sY1 ? singleHtml(false, false, false, false, X.sY1,
          `Активы и таймфреймы, у которых 1–2 ранних года (прежние поиски требовали ≥ 2): выбор по ранней истории, проверка на годах Bybit (${X.sY1.judged} на проверке).`) : `<div class="dim">Поиск ещё не прислал итог.</div>`}
        <h3 style="margin:10px 0 4px">Свечи 15m → проверка на годах Bybit</h3>${X.s15 ? singleHtml(false, false, false, false, X.s15,
          `Свечи 15m (вчетверо больше сделок, чем у 1h, и больше комиссий): выбор по ранней истории, проверка на годах Bybit (${X.s15.judged} на проверке).`) : `<div class="dim">Поиск ещё не прислал итог.</div>`}
        <h2 style="margin:18px 0 4px">Портфель чемпионов <span class="sub">все выдержавшие правила вместе</span></h2>${bookHtml()}
        <h2 style="margin:18px 0 4px">Новые активы <span class="sub">молодые монеты и акции Bybit, которых поиск не видел</span></h2>${newAssetsHtml()}
        <h2 style="margin:18px 0 4px">Тень акций <span class="sub">10 лучших правил поиска на акциях — на живых свечах с 07.12</span></h2>${X.shStocks ? shadowHtml(false, X.shStocks) : `<div class="dim">Тень акций ещё не прислала отчёт.</div>`}
        <h2 style="margin:18px 0 4px">Поиск правил для всего рынка <span class="sub">выбор на последних годах Bybit, проверка на ранней истории</span></h2>${marketwideHtml(false)}
        <h2 style="margin:18px 0 4px">Обратный поиск <span class="sub">выбор на ранней истории, проверка на последних годах Bybit</span></h2>${marketwideHtml(true)}
        <h2 style="margin:18px 0 4px">Одно правило на всём рынке <span class="sub">нажмите на заголовок — сортировка, на строку — по годам</span></h2>${table(fam)}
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

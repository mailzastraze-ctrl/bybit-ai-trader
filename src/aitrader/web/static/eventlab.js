"use strict";
// Лаборатория «надёжные сигналы по всему рынку» (владелец, 29.11.2026: «почему я не вижу вообще результаты
// лаборатории, лучшие её варианты и возможность посмотреть всё подробно»). Данные: /api/eventlab (статус
// загрузки, гипотезы и проверки, все варианты) и /api/eventlab/variant (кривая, монеты, сделки).
// Только просмотр: ничего здесь не торгует.
(() => {
  const EV = {data: null, sig: "", hyp: "all", grp: "all", onlyDet: false, q: ""};
  const GATES = {
    G1: ["Не везение", "Лучший результат гипотезы выше, чем у 95% таких же поисков на 200 рынках без преимущества"],
    G2: ["Проверка", "На проверочном периоде (поиск его не видел): плюс после издержек, t ≥ 2, и плюс при издержках ×1,5"],
    G3: ["SPA", "Тест Hansen SPA по всем вариантам гипотезы: p ≤ 0,05"],
    G4: ["Deflated Sharpe", "Sharpe с поправкой на число попыток ≥ 0,95"],
    G5: ["Широта", "Сделки на ≥ 20 монетах, ни одна монета не даёт больше 25% прибыли"],
    G6: ["Запечатано", "Плюс на последних 120 днях — их открыли только после того, как выбор был записан"],
  };
  const HYP = {REV: "Разворот после движения сильнее BTC", MOM: "Продолжение движения сильнее BTC", PREM: "Крайняя премия к индексу",
    FUND: "Фандинг против толпы после разворота цены", OI: "Цена × открытый интерес"};
  const GRP = {all: "все монеты", A: "A · ≥ $50 млн/день", B: "B · $10–50 млн", C: "C · $2–10 млн"};
  const STAGE = {list: "список монет готов", fetch: "загружаю историю", lab: "считаю лабораторию", done: "готово"};
  const bp = (v, d = 1) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), d);
  const t2 = (v) => v == null || isNaN(v) ? "—" : nf(v, 2);
  const day = (ms) => ms ? new Date(ms).toLocaleDateString("ru-RU", {day: "numeric", month: "short", year: "2-digit"}) : "—";
  const when = (ms) => new Date(ms).toLocaleString("ru-RU", {day: "2-digit", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit"});

  async function load(force) {
    if (!force && !["lab", "overview"].includes(S.tab)) return;
    try { EV.data = await api("/api/eventlab"); } catch (e) { EV.err = e.message; }
    render();
  }

  function statusLine(st, rep) {
    if (!st.run_id && !rep.created) return `<span class="dim">Первый прогон ещё не прислал данные.</span>`;
    const done = Object.keys(st.shards || {}).length, tot = st.shards_total || (st.listing || {}).shards || 8;
    const l = st.listing || {};
    const parts = [];
    if (st.stage && st.stage !== "done") parts.push(`<b>Сейчас:</b> ${esc(STAGE[st.stage] || st.stage)}${st.stage === "fetch" || st.stage === "list" ? ` · частей истории загружено ${done} из ${tot}` : ""}`);
    if (l.coins) parts.push(`монет в работе ${l.coins} (снятых с торгов ${l.closed || 0}, с 15-минутными свечами ${l.fifteen || 0})`);
    if (st.updated) parts.push(`обновлено ${ago(st.updated)}`);
    if (rep.created) parts.push(`последний отчёт ${ago(rep.created)}`);
    return parts.join(" · ");
  }

  function gateCell(g) {
    return `<span class="checks">${Object.entries(GATES).map(([k, [n, why]]) => {
      const v = g ? g[k] : undefined;
      return `<span class="pill ${v === true ? "good" : v === false ? "crit" : ""}" title="${esc(k + " · " + n + ": " + why)}">${v === true ? "✓" : v === false ? "✗" : "·"} ${esc(n)}</span>`;
    }).join("")}</span>`;
  }
  const per = (s) => s && s.n ? `<span class="num">${s.n}</span> <span class="dim">· ${nf(s.per_day, 1)}/день</span>` : "—";
  const res = (s) => s && s.n ? `<b class="num ${cls(s.mean_bp)}">${bp(s.mean_bp)}</b> <span class="dim num">t ${t2(s.t)}</span>` : "—";

  function render() {
    const d = EV.data || {}, st = d.status || {}, rep = d.report || {};
    const sig = [rep.created, st.updated, EV.hyp, EV.grp, EV.onlyDet, EV.q, S.tab].join("|");
    if (sig === EV.sig) return;
    EV.sig = sig;
    const ov = $("#evOverview");
    if (ov) {
      const conf = rep.confirmed || [];
      ov.innerHTML = `<div class="mission"><p>${rep.created ? (conf.length ? `<b class="pos">Подтверждено: ${conf.map((h) => esc(HYP[h] || h)).join(", ")}</b>` :
        `<b>Пока ни одна гипотеза не прошла все 6 проверок.</b> Лучший результат поиска t ${t2((rep.search || {}).best_t)} при пороге везения ${t2((rep.null || {}).q95_best_t)}.`) + " " : ""}${statusLine(st, rep)}</p>
        <button class="btn" onclick="setTab('lab');scrollTo(0,0)">Открыть лабораторию →</button></div>`;
    }
    const el = $("#evLab");
    if (!el || S.tab !== "lab") return;
    if (!rep.created) {
      el.innerHTML = `<div class="box">${statusLine(st, rep)}<br>Когда история всех монет загрузится, лаборатория сама проверит 5 гипотез на ~500 монетах и пришлёт сюда всё: вердикт, каждый вариант, сделки лучших.</div>`;
      return;
    }
    const nl = rep.null || {}, cal = (rep.calibration || {}).power_by_bp || {}, hy = rep.hypotheses || {};
    const conf = rep.confirmed || [];
    const perDay = conf.reduce((a, h) => a + (((hy[h] || {}).validation || {}).per_day || 0), 0);
    const per0 = (rep.data || {}).periods || {};
    el.innerHTML = `
      <div class="dim" style="margin:-4px 0 10px">${statusLine(st, rep)} · данные: ${(rep.data || {}).coins || "?"} монет, ${day((rep.data || {}).from)} → ${day((rep.data || {}).to)} ·
        поиск до ${day((per0.search || [])[1])}, проверка до ${day((per0.validation || [])[1])}, запечатано до ${day((per0.sealed || [])[1])}</div>
      <div class="kv2">
        <div><span>Подтверждено гипотез</span><b class="${conf.length ? "pos" : ""}">${conf.length} из ${Object.keys(hy).length}</b></div>
        <div><span>Сделок в день (подтверждённые)</span><b>${conf.length ? nf(perDay, 1) : "—"}</b></div>
        <div title="95% поисков на рынках без преимущества дают t ниже этого"><span>Порог везения, t</span><b class="num">${t2(nl.q95_best_t)}</b></div>
        <div><span>Лучший t реального поиска</span><b class="num ${(rep.search || {}).best_t > nl.q95_best_t ? "pos" : ""}">${t2((rep.search || {}).best_t)}</b></div>
        <div><span>Вариантов проверено</span><b class="num">${(rep.search || {}).tests || "—"}</b></div>
      </div>
      <div class="conote" style="margin-top:0">Проверка самого метода: на рынках без преимущества с искусственно заложенным преимуществом лаборатория находит его
        ${Object.entries(cal).map(([k, v]) => `+${Math.round(+k)} bp на сделку — в ${Math.round(v * 100)}% случаев`).join(", ") || "—"}.</div>
      <h2 style="margin:14px 0 6px">Гипотезы — выбранный вариант и 6 проверок <span class="sub">нажмите на строку — кривая, монеты, все сделки</span></h2>
      <table id="evHyp"><thead><tr><th>Гипотеза</th><th>Выбран на поиске</th><th class="r">Поиск: сделок</th><th class="r">итог bp / t</th>
        <th class="r">Проверка: сделок</th><th class="r">итог bp / t</th><th class="r">×1,5 издержек</th><th class="r">Запечатано</th><th class="nosort">Проверки</th><th>Итог</th></tr></thead>
      <tbody>${Object.entries(hy).map(([k, h]) => `<tr class="${h.vid ? "click" : ""}" data-vid="${esc(h.vid || "")}">
        <td><b>${esc(HYP[k] || h.title_ru || k)}</b><div class="dim mono">${esc(k)}</div></td>
        <td style="white-space:normal;max-width:300px">${h.chosen ? esc(shortLabel(rep, h.vid)) : `<span class="dim">на поиске нет варианта с плюсом после издержек</span>`}</td>
        <td class="r">${per(h.search)}</td><td class="r">${res(h.search)}</td><td class="r">${per(h.validation)}</td><td class="r">${res(h.validation)}</td>
        <td class="r num ${cls((h.validation_stress || {}).mean_bp)}">${h.validation_stress ? bp(h.validation_stress.mean_bp) : "—"}</td>
        <td class="r">${res(h.sealed)}</td><td>${gateCell(h.gates)}</td>
        <td>${h.confirmed ? pill("подтверждена", "good") : pill("не подтверждена", "")}</td></tr>`).join("")}</tbody></table>
      <div class="conote">Итог bp — средний результат одной сделки после комиссий ${nf(((rep.costs || {}).fee_bp_side || 5.5) * 2, 0)} bp, проскальзывания по ликвидности и фандинга (1 bp = 0,01%).
        t — надёжность по дням: сделки одного дня считаются одним наблюдением.</div>
      <h2 style="margin:18px 0 6px">Все варианты <span class="sub">${(rep.variants || []).length} — каждая гипотеза × параметры × группа ликвидности · сортировка по клику на заголовок</span></h2>
      <div class="toolbar">
        <span class="seg" id="evH">${["all", ...Object.keys(hy)].map((h) => `<button data-h="${h}" class="${EV.hyp === h ? "on" : ""}">${h === "all" ? "Все" : esc(h)}</button>`).join("")}</span>
        <span class="seg" id="evG">${Object.keys(GRP).map((g) => `<button data-g="${g}" class="${EV.grp === g ? "on" : ""}">${g === "all" ? "Все группы" : g}</button>`).join("")}</span>
        <label class="dim"><input type="checkbox" id="evDet" ${EV.onlyDet ? "checked" : ""}> только с подробностями</label>
        <input id="evQ" class="search" placeholder="Поиск по параметрам…" value="${esc(EV.q)}" autocomplete="off">
      </div>
      <div class="scroll" style="max-height:520px"><table id="evAll"><thead><tr><th>Вариант</th><th class="r">Поиск: сделок</th><th class="r">в день</th><th class="r">итог bp</th><th class="r">t</th>
        <th class="r">Проверка: сделок</th><th class="r">итог bp</th><th class="r">t</th><th class="r">×1,5</th><th class="r">монет</th></tr></thead><tbody>${variantsRows(rep)}</tbody></table></div>
      <details class="more"><summary>Как читать эту лабораторию</summary><div class="howto">
        Одно правило проверяется сразу на всех монетах Bybit; сигналы редкие — только сильные движения. История делится на три части:
        <b>поиск</b> (здесь выбирается лучший вариант), <b>проверка</b> (поиск её не видел) и <b>запечатанные последние 120 дней</b>, открытые один раз после записи выбора.
        Весь поиск повторяется на 200 искусственных рынках, где у цены нет никакой предсказуемости (знаки часовых движений перевёрнуты случайно, одинаково для всех монет):
        если реальный результат не лучше их 95%, это может быть везением. «Подтверждена» — только когда пройдены все 6 проверок.
        Регистрация гипотез до первого прогона: <span class="mono">research/intraday/hypotheses.json</span>.</div></details>`;
    el.querySelectorAll("#evHyp tr[data-vid]").forEach((tr) => { if (tr.dataset.vid) tr.onclick = () => openVariant(tr.dataset.vid); });
    el.querySelectorAll("#evAll tr[data-vid]").forEach((tr) => { if (tr.dataset.det === "1") tr.onclick = () => openVariant(tr.dataset.vid); });
    el.querySelectorAll("#evH button").forEach((b) => b.onclick = () => { EV.hyp = b.dataset.h; render(); });
    el.querySelectorAll("#evG button").forEach((b) => b.onclick = () => { EV.grp = b.dataset.g; render(); });
    $("#evDet").onchange = (e) => { EV.onlyDet = e.target.checked; render(); };
    const q = $("#evQ");
    q.oninput = () => { EV.q = q.value; clearTimeout(EV.qt); EV.qt = setTimeout(() => { render(); const n = $("#evQ"); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }, 250); };
  }

  function shortLabel(rep, vid) {  // the variant's label without the hypothesis name (it is in the first column)
    const v = (rep.variants || []).find((x) => x.vid === vid);
    return v ? v.label.split(" · ").slice(1).join(" · ") : vid;
  }

  function variantsRows(rep) {
    const q = EV.q.trim().toLowerCase();
    const rows = (rep.variants || []).filter((v) => (EV.hyp === "all" || v.hyp === EV.hyp) && (EV.grp === "all" || v.group === EV.grp) &&
      (!EV.onlyDet || v.detail) && (!q || (v.label + " " + v.key).toLowerCase().includes(q)));
    rows.sort((a, b) => (b.search.t - a.search.t) || (b.search.mean_bp - a.search.mean_bp));
    if (!rows.length) return `<tr><td colspan="10" class="empty">Нет вариантов под фильтр.</td></tr>`;
    return rows.map((v) => {
      const s = v.search || {}, w = v.validation || {};
      return `<tr class="${v.detail ? "click" : ""}" data-vid="${esc(v.vid)}" data-det="${v.detail ? 1 : 0}">
        <td>${v.chosen ? pill("выбран", "blue") + " " : ""}${esc(v.label)}${v.detail ? ` <span class="dim">▸ подробно</span>` : ""}</td>
        <td class="r num">${s.n || 0}</td><td class="r num">${nf(s.per_day || 0, 1)}</td><td class="r num ${cls(s.mean_bp)}">${s.n ? bp(s.mean_bp) : "—"}</td><td class="r num">${s.n ? t2(s.t) : "—"}</td>
        <td class="r num">${w.n || 0}</td><td class="r num ${cls(w.mean_bp)}">${w.n ? bp(w.mean_bp) : "—"}</td><td class="r num">${w.n ? t2(w.t) : "—"}</td>
        <td class="r num ${cls(v.validation_stress_bp)}">${w.n ? bp(v.validation_stress_bp) : "—"}</td><td class="r num">${s.coins || 0}</td></tr>`;
    }).join("");
  }

  // ------------------------------------------------------------------------ один вариант
  async function openVariant(vid) {
    closeDrawer();
    $("#dbody").innerHTML = `<div class="empty">Загружаю вариант…</div>`;
    $("#drawer").classList.add("open", "wide"); $("#drawer").scrollTop = 0;
    let v;
    try { v = await api(`/api/eventlab/variant?vid=${encodeURIComponent(vid)}`); } catch (e) { $("#dbody").innerHTML = `<div class="neg">Ошибка: ${esc(e.message)}</div>`; return; }
    const m = v.meta || {}, d = v.detail || {}, P = d.periods || {};
    EV.cur = {vid, label: m.label || vid, d};
    const tile = (name, s, note) => s && s.n ? `<div><span>${name}</span><b class="num ${cls(s.mean_bp)}">${bp(s.mean_bp)} bp</b>
      <span class="num" style="margin-top:3px">на сделку после издержек · ${s.n} сделок · ${nf(s.per_day, 1)} в день · t ${t2(s.t)}</span><span class="num">прибыльных ${Math.round((s.win || 0) * 100)}% · при издержках ×1,5: ${bp(s.stress_bp)} bp</span>${note ? `<span style="font-size:11px;margin-top:3px">${note}</span>` : ""}</div>` :
      `<div><span>${name}</span><b class="dim">нет сделок</b></div>`;
    $("#dbody").innerHTML = `<h3>${esc(m.label || vid)}</h3>
      <div class="dim" style="margin:2px 0 8px">${m.chosen ? pill("выбран лабораторией на поиске", "blue") + " · " : ""}<span class="mono">${esc(m.key || "")} · ${esc(m.group || "")}</span></div>
      ${d.periods ? `<div class="kv2">${tile("Поиск (здесь выбирали)", P.search)}${tile("Проверка (поиск не видел)", P.validation)}${tile("Запечатано: последние 120 дней", P.sealed, "открыто после записи выбора — только для просмотра")}</div>` : `<div class="box">Подробности сохраняются для выбранных и 5 лучших вариантов каждой гипотезы. Для этого варианта — только цифры в таблице.</div>`}
      ${d.curve ? `<h2 style="margin:14px 0 4px">Результат всех сделок подряд <span class="sub">USDT, если каждая сделка на 100 USDT · после всех издержек</span></h2><div id="evCurve" style="height:230px"></div>` : ""}
      ${d.coins ? `<h2 style="margin:16px 0 4px">По монетам <span class="sub">${d.coins.length} монет · нажмите — свечной график монеты со сделками варианта</span></h2>
        <div class="scroll" style="max-height:300px"><table id="evCoins"><thead><tr><th>Монета</th><th class="r">Сделок</th><th class="r">Средний итог bp</th><th class="r">Сумма, USDT на 100</th><th class="r">Прибыльных</th><th class="r" title="Оценка, притянутая к среднему всех монет: у монет с малым числом сделок она надёжнее сырого среднего">Оценка со сжатием bp</th></tr></thead>
        <tbody>${d.coins.map((c) => `<tr class="click" data-pair="${esc(c[0])}"><td><b>${esc(pair(c[0]))}</b></td><td class="r num">${c[1]}</td><td class="r num ${cls(c[2])}">${bp(c[2])}</td>
          <td class="r num ${cls(c[3])}">${bp(c[3] / 100, 2)}</td><td class="r num">${Math.round(c[4] * 100)}%</td><td class="r num ${cls(c[5])}">${bp(c[5])}</td></tr>`).join("")}</tbody></table></div>` : ""}
      ${d.trades ? `<h2 style="margin:16px 0 4px">Сделки <span class="sub">${d.shown < d.n_trades ? `последние ${d.shown} из ${d.n_trades}` : `все ${d.n_trades}`} · нажмите — сделка на графике</span></h2>
        <div class="toolbar"><input id="evTq" class="search" placeholder="Монета…" autocomplete="off"><span class="seg" id="evTs"><button data-s="all" class="on">Все</button><button data-s="win">Прибыльные</button><button data-s="loss">Убыточные</button><button data-s="stop">По стопу</button></span></div>
        <div class="scroll" style="max-height:420px" id="evTrWrap"></div>` : ""}`;
    if (d.curve) curve($("#evCurve"), d.curve, v.periods || {});
    $("#dbody").querySelectorAll("#evCoins tr[data-pair]").forEach((tr) => tr.onclick = () => chartOf(tr.dataset.pair));
    if (d.trades) {
      EV.tf = {q: "", s: "all"};
      const draw = () => { $("#evTrWrap").innerHTML = tradesTable(d); $("#evTrWrap").querySelectorAll("tr[data-i]").forEach((tr) => tr.onclick = () => { const t = d.trades[+tr.dataset.i]; chartOf(d.pairs[t[2]], t); }); };
      $("#evTq").oninput = (e) => { EV.tf.q = e.target.value.trim().toUpperCase(); draw(); };
      $("#evTs").querySelectorAll("button").forEach((b) => b.onclick = () => { EV.tf.s = b.dataset.s; $("#evTs").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); draw(); });
      draw();
    }
  }

  function tradesTable(d) {
    const f = EV.tf, rows = [];
    for (let i = d.trades.length - 1; i >= 0 && rows.length < 400; i--) {
      const t = d.trades[i], p = pair(d.pairs[t[2]]);
      if (f.q && !p.includes(f.q)) continue;
      if (f.s === "win" && !(t[9] > 0)) continue;
      if (f.s === "loss" && !(t[9] <= 0)) continue;
      if (f.s === "stop" && !t[10]) continue;
      rows.push(`<tr class="click" data-i="${i}"><td class="num" data-v="${t[0]}">${when(t[0])}</td><td><b>${esc(p)}</b> ${pill(t[3] > 0 ? "лонг" : "шорт", t[3] > 0 ? "good" : "crit")}</td>
        <td class="r num">${fmtPx(t[4])} → ${fmtPx(t[5])}</td><td>${t[10] ? "стоп" : "по времени"}</td><td class="r num ${cls(t[6])}">${bp(t[6])}</td>
        <td class="r num">${bp(-t[7])}</td><td class="r num ${cls(-t[8])}">${bp(-t[8])}</td><td class="r num ${cls(t[9])}"><b>${bp(t[9])}</b></td></tr>`);
    }
    return rows.length ? `<table id="evTrades"><thead><tr><th>Вход</th><th>Монета</th><th class="r nosort">Цена входа → выхода</th><th>Выход</th><th class="r">До издержек bp</th><th class="r">Издержки bp</th><th class="r">Фандинг bp</th><th class="r">Итог bp</th></tr></thead><tbody>${rows.join("")}</tbody></table>`
      : `<div class="empty">Нет сделок под фильтр.</div>`;
  }
  const fmtPx = (v) => { const a = Math.abs(v); return (+v).toLocaleString("ru-RU", {maximumFractionDigits: a >= 1000 ? 1 : a >= 10 ? 2 : a >= 1 ? 4 : 6}); };

  function chartOf(pairName, t) {
    const c = EV.cur;
    openChart(pairName, {tf: "1h", sid: c.vid, noBt: true, title: c.label, focus: t ? {t0: t[0], t1: t[1]} : null,
      sub: t ? `Сделка ${t[3] > 0 ? "лонг" : "шорт"} ${when(t[0])} → ${when(t[1])} · итог ${bp(t[9])} bp (до издержек ${bp(t[6])}, издержки ${bp(-t[7])}, фандинг ${bp(-t[8])})` : "Все сделки варианта на этой монете (без обводки — сделки лаборатории на истории)",
      below: `<div style="margin-top:12px"><button class="btn" id="evBack">← назад к варианту</button></div>`});
    const b = $("#evBack"); if (b) b.onclick = () => openVariant(c.vid);
  }

  function curve(el, pts, periods) {
    const W = el.clientWidth || 700, H = el.clientHeight || 230, L = 56, R = 10, T = 10, B = 24;
    if (!pts.length) { el.innerHTML = `<div class="empty">Нет данных.</div>`; return; }
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1] / 100);
    const x0 = xs[0], x1 = xs[xs.length - 1], ymin = Math.min(0, ...ys), ymax = Math.max(0, ...ys), span = (ymax - ymin) || 1;
    const X = (x) => L + (x - x0) / Math.max(1, x1 - x0) * (W - L - R), Y = (y) => T + (ymax - y) / span * (H - T - B);
    const band = (a, b, col) => a && b ? `<rect x="${X(a)}" y="${T}" width="${Math.max(0, X(b) - X(a))}" height="${H - T - B}" fill="${col}"/>` : "";
    const v = periods.validation || [], s = periods.sealed || [];
    const path = pts.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1] / 100).toFixed(1)}`).join("");
    const ticks = [ymin, (ymin + ymax) / 2, ymax];
    el.innerHTML = `<svg width="${W}" height="${H}">
      ${band(v[0], v[1], "rgba(57,135,229,.10)")}${band(s[0], s[1], "rgba(144,133,233,.16)")}
      <line x1="${L}" x2="${W - R}" y1="${Y(0)}" y2="${Y(0)}" stroke="#383835"/>
      ${ticks.map((y) => `<text x="${L - 6}" y="${Y(y) + 4}" text-anchor="end">${bp(y, 0)}</text>`).join("")}
      <path d="${path}" fill="none" stroke="${ys[ys.length - 1] >= 0 ? "#3fc23f" : "#e66767"}" stroke-width="1.6"/>
      <text x="${L}" y="${H - 6}">${day(x0)}</text><text x="${W - R}" y="${H - 6}" text-anchor="end">${day(x1)}</text>
      ${v[0] ? `<text x="${X(v[0]) + 4}" y="${T + 12}">проверка</text>` : ""}${s[0] ? `<text x="${X(s[0]) + 4}" y="${T + 12}">запечатано</text>` : ""}</svg>`;
  }

  window.EventLab = {load, render, openVariant};
})();

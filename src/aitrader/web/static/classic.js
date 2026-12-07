"use strict";
// «Классика» в пульте (владелец, 01.12.2026: «доработай мой проект»; только понятные единицы — % в год, худшее падение,
// USDT на 10 000). Данные: /api/classic (все правила на всех активах) и /api/classic/detail (кривая счёта, сделки).
// Только просмотр: ничего здесь не торгует.
(() => {
  const X = {data: null, sig: "", only: "passed", q: ""};
  const p1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), 1) + " %";
  const usd0 = (v) => v == null || isNaN(v) ? "—" : nf(v, 0) + " $";
  const day = (ms) => new Date(ms).toLocaleDateString("ru-RU", {day: "numeric", month: "short", year: "numeric"});
  const when = (ms) => new Date(ms).toLocaleString("ru-RU", {day: "2-digit", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit"});

  async function load(force) {
    if (!force && !["lab", "overview"].includes(S.tab)) return;
    try { X.data = await api("/api/classic"); } catch (e) { X.err = e.message; }
    render();
  }

  function rowsHtml(list, compact) {
    return list.map((r) => `<tr class="click" data-id="${esc(r.id)}">
      <td><b>${esc(r.asset_name)}</b><div class="dim">${esc(r.source)} · ${esc(r.from)} → ${esc(r.to)}</div></td>
      <td>${esc(r.title)}</td>
      <td class="r num ${cls(r.cagr)}"><b>${p1(r.cagr)}</b></td><td class="r num">${nf(r.max_dd, 1)} %</td>
      <td class="r num">${nf(r.per_year, 0)}</td>
      ${compact ? "" : `<td class="r num">${usd0(r.final)}</td><td class="r num ${cls(r.last_year_pct)}">${p1(r.last_year_pct)}</td>`}
      <td class="r num dim">${p1(r.hold && r.hold.cagr)} / ${nf((r.hold || {}).max_dd || 0, 0)} %</td>
      ${compact ? "" : `<td>${r.passed ? pill("прошло", "good") : `<span class="dim">${esc((r.why || []).join("; "))}</span>`}</td>`}</tr>`).join("");
  }
  const HEAD = (compact) => `<thead><tr><th>Актив</th><th>Правило</th><th class="r">% в год</th><th class="r">Худшее падение</th><th class="r">Сделок в год</th>
    ${compact ? "" : `<th class="r">Итог на 10 000 $</th><th class="r">Последний год</th>`}<th class="r">Просто держать: % в год / падение</th>${compact ? "" : "<th>Итог проверки</th>"}</tr></thead>`;

  function intro(d) {
    const sq = d.strategyquant_check;
    return `<div class="dim" style="font-size:12.5px;line-height:1.55;margin-bottom:10px">
      Известные правила, каждое записано один раз со своими числами — без перебора тысяч вариантов. История — самая длинная, что доступна
      нашим вычислителям: биткоин и эфир с 2017 года, золото (PAXG) с августа 2020 года (архив Binance), остальные монеты — с начала торгов на Bybit. Издержки Bybit: комиссия ${nf(d.costs.fee_pct, 3)} % и
      проскальзывание ${nf(d.costs.slip_pct, 2)} % на каждую сторону, плата за удержание позиции — средняя по Bybit. Риск ${nf(d.risk_pct, 1)} % счёта на сделку,
      без плеча, старт 10 000 $. <b>Проходит</b>, если в плюсе после издержек, в плюсе в каждой из четырёх четвертей истории, в плюсе с соседними
      параметрами и худшее падение не больше ${d.max_dd} %. Проверено ${d.tested}, прошло <b>${d.passed}</b>.
      Для честности: на случайных графиках без всякой закономерности эти проверки случайно проходит примерно ${d.luck_pass_pct || 4} из 100 —
      из ${d.tested} так могло пройти около ${Math.round(d.tested * (d.luck_pass_pct || 4) / 100)}. Прошедшее правило — кандидат, не гарантия.
      ${sq ? `<br>Ваш тест из StrategyQuant (пробой 200 часов на золоте, без комиссий) на нашей истории золота с августа 2020 года: ${sq.trades} сделок, итог ${usd0(sq.profit)}, ${p1(sq.cagr)} в год, худшее падение ${nf(sq.max_dd, 1)} % (в StrategyQuant с 2003 года: 724 сделки, +21 562 $, падение 16,98 %).` : ""}</div>`;
  }

  function render() {
    const d = X.data || {};
    const sig = JSON.stringify([d.ts, X.only, X.q, S.tab]);
    if (sig === X.sig) return;
    X.sig = sig;
    const ov = $("#clOverview"), lab = $("#clLab");
    if (!d.results) {
      const msg = `<div class="empty">${X.err ? "Ошибка: " + esc(X.err) : "Первый прогон ещё не прислал данные."}</div>`;
      if (ov) ov.innerHTML = msg; if (lab) lab.innerHTML = msg;
      return;
    }
    const passed = d.results.filter((r) => r.passed).sort((a, b) => (b.ret_dd || 0) - (a.ret_dd || 0));
    if (ov) {
      ov.innerHTML = `<div class="dim" style="margin-bottom:8px">Прошло ${d.passed} из ${d.tested} · прогон ${esc(String(d.made || "").slice(0, 16).replace("T", " "))} UTC</div>` +
        (passed.length ? `<div class="scroll" style="max-height:340px"><table>${HEAD(true)}<tbody>${rowsHtml(passed.slice(0, 12), true)}</tbody></table></div>`
          : `<div class="empty">Ни одно правило пока не прошло.</div>`);
      ov.querySelectorAll("tr[data-id]").forEach((tr) => tr.onclick = () => openDetail(tr.dataset.id));
    }
    if (lab) {
      let list = X.only === "passed" ? passed : d.results.slice().sort((a, b) => (b.cagr || 0) - (a.cagr || 0));
      if (X.q) list = list.filter((r) => (r.asset_name + " " + r.asset + " " + r.title).toLowerCase().includes(X.q));
      lab.innerHTML = intro(d) + `<div class="toolbar"><input id="clQ" class="search" placeholder="Актив или правило…" autocomplete="off" value="${esc(X.q)}">
        <span class="seg" id="clF"><button data-f="passed" class="${X.only === "passed" ? "on" : ""}">Прошли</button><button data-f="all" class="${X.only === "all" ? "on" : ""}">Все</button></span></div>
        <div class="scroll" style="max-height:560px"><table>${HEAD(false)}<tbody>${rowsHtml(list, false) || `<tr><td colspan="9" class="empty">Ничего</td></tr>`}</tbody></table></div>`;
      lab.querySelectorAll("tr[data-id]").forEach((tr) => tr.onclick = () => openDetail(tr.dataset.id));
      lab.querySelectorAll("#clF button").forEach((b) => b.onclick = () => { X.only = b.dataset.f; render(); });
      const q = $("#clQ"); if (q) q.oninput = (e) => { X.q = e.target.value.trim().toLowerCase(); X.sig = ""; render(); const n = $("#clQ"); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
    }
  }

  function curve(el, pts) {
    if (!el || !pts.length) return;
    const W = el.clientWidth || 700, H = el.clientHeight || 230, L = 64, R = 10, T = 10, B = 24;
    const ys = pts.map((p) => p[1]), ymin = Math.min(...ys, 10000), ymax = Math.max(...ys, 10000), span = (ymax - ymin) || 1;
    const t0 = pts[0][0], t1 = pts[pts.length - 1][0];
    const Xp = (t) => L + (t - t0) / Math.max(1, t1 - t0) * (W - L - R), Yp = (y) => T + (ymax - y) / span * (H - T - B);
    const path = pts.map((p, i) => `${i ? "L" : "M"}${Xp(p[0]).toFixed(1)},${Yp(p[1]).toFixed(1)}`).join("");
    el.innerHTML = `<svg width="${W}" height="${H}"><line x1="${L}" x2="${W - R}" y1="${Yp(10000)}" y2="${Yp(10000)}" stroke="#383835"/>
      ${[ymin, (ymin + ymax) / 2, ymax].map((y) => `<text x="${L - 6}" y="${Yp(y) + 4}" text-anchor="end">${nf(y, 0)} $</text>`).join("")}
      <path d="${path}" fill="none" stroke="#3987e5" stroke-width="1.7"/>
      <text x="${L}" y="${H - 6}">${day(t0)}</text><text x="${W - R}" y="${H - 6}" text-anchor="end">${day(t1)}</text></svg>`;
  }

  async function openDetail(id) {
    closeDrawer();
    $("#dbody").innerHTML = `<div class="empty">Загружаю…</div>`;
    $("#drawer").classList.add("open", "wide"); $("#drawer").scrollTop = 0;
    let v;
    try { v = await api(`/api/classic/detail?id=${encodeURIComponent(id)}`); } catch (e) { $("#dbody").innerHTML = `<div class="neg">Ошибка: ${esc(e.message)}</div>`; return; }
    const m = v.meta || {}, d = v.detail || {}, h = m.hold || {};
    const nb = (m.neighbours || []).map((x) => `${esc(Object.entries(x.params).map(([k, w]) => `${k}=${w}`).join(", "))}: ${p1(x.cagr)} в год, падение ${nf(x.max_dd, 1)} %`).join("<br>");
    $("#dbody").innerHTML = `<h3>${esc(m.asset_name)} · ${esc(m.title)}</h3>
      <div class="dim" style="margin:2px 0 10px">${esc(m.source)} · ${esc(m.from)} → ${esc(m.to)} · ${m.passed ? pill("прошло все проверки", "good") : esc((m.why || []).join("; "))}</div>
      <div class="kv2">
        <div><span>% в год</span><b class="num ${cls(m.cagr)}">${p1(m.cagr)}</b><span class="num">итог на 10 000 $: ${usd0(m.final)}</span></div>
        <div><span>Худшее падение</span><b class="num">${nf(m.max_dd, 1)} %</b><span class="num">просто держать: ${p1(h.cagr)} в год, падение ${nf(h.max_dd || 0, 1)} %</span></div>
        <div><span>Сделки</span><b class="num">${m.trades}</b><span class="num">${nf(m.per_year, 0)} в год · прибыльных ${m.win} %</span></div>
        <div><span>Четыре четверти истории</span><b class="num">${(m.quarters || []).map((x) => `<span class="${cls(x)}">${usd0(x)}</span>`).join(" · ")}</b><span class="num">последний год ${p1(m.last_year_pct)}</span></div>
      </div>
      <div class="dim" style="margin:8px 0">Соседние параметры: ${nb || "—"}. Издержки за всё время: ${usd0(m.costs)}${m.funding_per_year_pct ? `, плата за удержание по Bybit в среднем ${nf(m.funding_per_year_pct, 1)} % в год от позиции` : ""}.</div>
      <h2 style="margin:12px 0 4px">Счёт по неделям <span class="sub">старт 10 000 $</span></h2><div id="clCurve" style="height:240px"></div>
      ${(d.trades || []).length ? `<h2 style="margin:16px 0 4px">Сделки <span class="sub">последние ${d.trades.length}</span></h2><div class="scroll" style="max-height:420px">
        <table><thead><tr><th>Вход</th><th></th><th class="r">Цена входа → выхода</th><th>Выход</th><th>Причина</th><th class="r">Итог</th></tr></thead><tbody>${d.trades.slice().reverse().map((t) =>
          `<tr><td class="num">${when(t[0])}</td><td>${pill(t[2] > 0 ? "покупка" : "продажа", t[2] > 0 ? "good" : "crit")}</td><td class="r num">${t[3]} → ${t[4]}</td><td class="num">${when(t[1])}</td>
            <td class="dim">${esc({stop: "стоп", signal: "сигнал", end: "открыта"}[t[6]] || t[6])}</td><td class="r num ${cls(t[5])}"><b>${p1(t[5])}</b></td></tr>`).join("")}</tbody></table></div>` : ""}`;
    curve($("#clCurve"), d.curve || []);
  }

  window.Classic = {load, render, openDetail};
})();

// «Массовый поиск · ранняя история» (06.12.2026) подключается отсюда: control.html и control.js сейчас в открытом PR ChatGPT,
// правило docs/COLLAB.md — не править одни файлы параллельно. masssearch.js сама встаёт рядом с «Классикой».
(() => { const s = document.createElement("script"); s.src = "/static/masssearch.js"; document.body.appendChild(s); })();
// «Автолаб» (07.12.2026) подключается так же: autolab.js сама встаёт рядом с «Классикой».
(() => { const s = document.createElement("script"); s.src = "/static/autolab.js"; document.body.appendChild(s); })();
// «Портфельный тест · общий кошелёк» (07.12.2026): pooledtest.js сама встаёт рядом с «Классикой».
(() => { const s = document.createElement("script"); s.src = "/static/pooledtest.js"; document.body.appendChild(s); })();
// «Перепроверка портфеля и аудит демо» (07.12.2026, патч «TRADING RELIABILITY & PORTFOLIO VALIDATION»): auditcard.js встаёт
// в «Лаборатории» под портфельным тестом.
(() => { const s = document.createElement("script"); s.src = "/static/auditcard.js"; document.body.appendChild(s); })();

"use strict";
// «Портфельный тест · общий кошелёк» в пульте (владелец, 07.12.2026 13:40: «Исключить BEL … Сохранить 7x и коллективное
// реинвестирование. Повторить портфельный тест с депозитом $1 000»). Только просмотр: ничего здесь не торгует.
// Данные — research/portfolio-pooled/d1000/summary.json прямо из репозитория (обновляется прогоном leverage.yml без
// перезапуска бота). Подключается из classic.js и сама встаёт во «Обзоре» и «Лаборатории».
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/";
  const FILE = "research/portfolio-pooled/d1000/summary.json";
  const X = {d: null, err: "", at: 0, sig: ""};
  const coin = (pair) => String(pair || "").split("/")[0];
  const usd = (v) => v == null ? "—" : nf(v, 0) + " USDT";
  const pc = (v) => v == null ? "—" : nf(v, 1) + " %";

  async function load(force) {
    if (!force && !["lab", "overview"].includes(S.tab)) return;
    if (!force && Date.now() - X.at < 5 * 60e3 && X.d) return render();
    X.at = Date.now();
    try {
      const r = await fetch(RAW + FILE + "?t=" + Math.floor(Date.now() / 300000), {cache: "no-store"});
      if (!r.ok) throw new Error(`${FILE} → ${r.status}`);
      X.d = await r.json(); X.err = "";
    } catch (e) { X.err = e.message; }
    X.sig = "";
    render();
  }

  // the headline run: Bybit's own candles when computed, else the exams' prices
  const head = (d) => d.runs.main ? ["main", d.runs.main] : d.runs.exams ? ["exams", d.runs.exams] : null;

  function curve(el, pts) {
    if (!el || !pts.length) return;
    const W = el.clientWidth || 700, H = 200, Lm = 64, T = 8, B = 20;
    const ys = pts.map((p) => Math.log10(Math.max(1, p[1]))), lo = Math.min(...ys), hi = Math.max(...ys), sp = (hi - lo) || 1;
    const Xp = (i) => Lm + i / Math.max(1, pts.length - 1) * (W - Lm - 8), Yp = (y) => T + (hi - y) / sp * (H - T - B);
    const ticks = [];
    for (let e = Math.ceil(lo); e <= Math.floor(hi); e++) ticks.push(e);
    const day = (n) => new Date(n * 864e5).toISOString().slice(0, 7);
    el.innerHTML = `<svg width="${W}" height="${H}">
      ${ticks.map((e) => `<line x1="${Lm}" x2="${W - 8}" y1="${Yp(e)}" y2="${Yp(e)}" stroke="#383835"/><text x="${Lm - 6}" y="${Yp(e) + 4}" text-anchor="end">${nf(10 ** e, 0)}</text>`).join("")}
      <text x="${Lm}" y="${H - 4}">${day(pts[0][0])}</text><text x="${W - 8}" y="${H - 4}" text-anchor="end">${day(pts[pts.length - 1][0])}</text>
      <path d="${pts.map((p, i) => `${i ? "L" : "M"}${Xp(i).toFixed(1)},${Yp(Math.log10(Math.max(1, p[1]))).toFixed(1)}`).join("")}" fill="none" stroke="#3987e5" stroke-width="1.7"/></svg>`;
  }

  function overview(d) {
    const h = head(d);
    if (!h) return `<div class="empty">Тест ещё не посчитан</div>`;
    const x = h[1].by["7"] || {};
    return `<div class="kv2">
      <div><span>Итог при 7x из ${usd(h[1].capital)}</span><b class="num">${usd(x.final_usdt)}</b><span class="num">×${nf(x.final, 1)} · ${h[1].from} → ${h[1].to}</span></div>
      <div><span>Худшая просадка / худший месяц</span><b class="num">${pc(x.maxdd)}</b><span class="num">${pc(x.worst_month)} · в минусе ${x.neg_months ?? "—"} из ${x.months ?? "—"} мес.</span></div>
      <div><span>Ликвидаций</span><b class="num">${x.liquidations ?? "—"}</b><span class="num">стоп дальше ликвидации у ${x.stop_beyond_liq ?? "—"} из ${x.entries ?? "—"} входов</span></div>
      <div><span>Прибыль ÷ убытки</span><b class="num">${x.profit_factor == null ? "—" : nf(x.profit_factor, 2)}</b><span class="num">${esc(h[1].label)}</span></div>
    </div>`;
  }

  function lab(d) {
    const h = head(d);
    const runs = Object.entries(d.runs);
    const row7 = ([k, r]) => { const x = r.by["7"] || {}; return `<tr><td>${esc(r.label)}</td><td class="r num">${r.n}</td><td class="r num"><b>${usd(x.final_usdt)}</b></td>
      <td class="r num">×${nf(x.final, 2)}</td><td class="r num">${pc(x.maxdd)}</td><td class="r num ${cls(x.worst_month)}">${pc(x.worst_month)}</td>
      <td class="r num">${x.liquidations ?? "—"}</td><td class="r num">${nf(x.profit_factor, 2)}</td></tr>`; };
    const levs = h ? Object.keys(h[1].by).sort((a, b) => a - b) : [];
    return `<div class="dim" style="font-size:12.5px;line-height:1.55;margin-bottom:10px">
      Общий кошелёк: каждый новый вход получает 1/N реализованного капитала (N = ${h ? h[1].n : "—"}), позиция = маржа × плечо, не больше лимитов Bybit
      и 5 % оборота Bybit за прошлый час; комиссии, проскальзывание, влияние на цену, фандинг, ликвидации. Прибыль и убытки каждой стратегии
      идут в общий кошелёк и в следующие входы. История завышает: в окне годы проверки наших стратегий и годы отбора стратегий ChatGPT.
      Прогон ${esc(d.run)}; протокол — research/portfolio-pooled/d1000/protocol.json.</div>
      ${overview(d)}
      <h2 style="margin:14px 0 4px">Рост кошелька при 7x <span class="sub">логарифмическая шкала, USDT</span></h2><div id="ptCurve" style="height:200px"></div>
      <h2 style="margin:14px 0 4px">Все варианты при 7x</h2>
      <table><thead><tr><th>Вариант</th><th class="r">Стратегий</th><th class="r">Итог</th><th class="r">Капитал ×</th><th class="r">Просадка</th><th class="r">Худший месяц</th><th class="r">Ликвидаций</th><th class="r">PF</th></tr></thead>
      <tbody>${runs.map(row7).join("")}</tbody></table>
      ${h ? `<h2 style="margin:14px 0 4px">${esc(h[1].label)} <span class="sub">по плечам</span></h2>
      <table><thead><tr><th>Плечо</th><th class="r">Итог</th><th class="r">Капитал ×</th><th class="r">Доход в год</th><th class="r">Просадка</th><th class="r">Худший месяц</th><th class="r">Ликвидаций</th><th class="r">PF</th></tr></thead>
      <tbody>${levs.map((L) => { const x = h[1].by[L]; return `<tr${L === "7" ? ' style="font-weight:600"' : ""}><td>${L}x</td><td class="r num">${usd(x.final_usdt)}</td><td class="r num">×${nf(x.final, 2)}</td>
        <td class="r num">${pc(x.cagr)}</td><td class="r num">${pc(x.maxdd)}</td><td class="r num ${cls(x.worst_month)}">${pc(x.worst_month)}</td><td class="r num">${x.liquidations}</td><td class="r num">${nf(x.profit_factor, 2)}</td></tr>`; }).join("")}</tbody></table>
      <h2 style="margin:14px 0 4px">По стратегиям при 7x <span class="sub">прибыль в общий кошелёк</span></h2>
      <table><thead><tr><th>Монета</th><th class="r">Входов</th><th class="r">Ликвидаций</th><th class="r">Стоп дальше ликвидации</th><th class="r">Урезано ликвидностью</th><th class="r">Доля позиции</th><th class="r">Прибыль, USDT</th></tr></thead>
      <tbody>${h[1].per7.slice().sort((a, b) => b.pnl - a.pnl).map((p) => `<tr><td><b>${esc(coin(p.pair))}</b></td><td class="r num">${p.entries}</td><td class="r num">${p.liquidations}</td>
        <td class="r num">${p.stop_beyond_liq}</td><td class="r num">${p.capped_liquidity}</td><td class="r num">${nf((p.median_size_used || 0) * 100, 0)} %</td><td class="r num ${cls(p.pnl)}"><b>${nf(p.pnl, 0)}</b></td></tr>`).join("")}</tbody></table>` : ""}
      ${Object.keys(d.waiting || {}).length ? `<div class="dim" style="margin-top:10px">Ещё не посчитано (свечи и лимиты Bybit — только из main): ${Object.values(d.waiting).map(esc).join("; ")}.</div>` : ""}`;
  }

  function render() {
    const ov = $("#ptOverview"), lb = $("#ptLab");
    if (!ov && !lb) return;
    const sig = JSON.stringify([X.d && X.d.run, X.err]);
    if (sig === X.sig) return;
    X.sig = sig;
    if (!X.d) { const m = `<div class="empty">${X.err ? "Тест ещё не опубликован" : "Загрузка…"}</div>`; if (ov) ov.innerHTML = m; if (lb) lb.innerHTML = m; return; }
    if (ov) ov.innerHTML = overview(X.d);
    if (lb) { lb.innerHTML = lab(X.d); const h = head(X.d); if (h) curve($("#ptCurve"), h[1].curve7 || []); }
  }

  function mount() {
    const ov = $("#clOverview")?.closest("section"), lb = $("#clLab")?.closest("section");
    if (ov && !$("#ptOverview")) ov.insertAdjacentHTML("beforebegin", `<section class="card c12" data-tab="overview">
      <h2>Портфельный тест · общий кошелёк <span class="sub">11 стратегий демо, 1/11 капитала, 7x, депозит 1 000 USDT</span></h2>
      <div id="ptOverview"><div class="empty">Загрузка…</div></div></section>`);
    if (lb && !$("#ptLab")) lb.insertAdjacentHTML("beforebegin", `<section class="card c12" data-tab="lab">
      <h2>Портфельный тест · общий кошелёк <span class="sub">11 стратегий без BEL, 1 000 USDT, плечи 1–7x</span></h2>
      <div id="ptLab"><div class="empty">Загрузка…</div></div></section>`);
    const C = window.Classic;
    if (C && !C.__pooled) {
      const Ld = C.load, Rd = C.render;
      C.load = async function (force) { const r = await Ld(force); load(force).catch(() => {}); return r; };
      C.render = function () { Rd(); try { render(); } catch (e) { console.warn("PooledTest", e); } };
      C.__pooled = true;
    }
    if (["lab", "overview"].includes(S.tab)) load(true).catch(() => {});
  }

  window.PooledTest = {load, render};
  mount();
})();

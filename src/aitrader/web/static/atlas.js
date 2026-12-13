"use strict";
// «Atlas — основной движок» на вкладке «Автолаб» (владелец, 13.12.2026: «основной движок будет вот этот. Пусть он
// считает у меня на сервере…»). Сервер Atlas — отдельная служба Railway (atlas/server.go); здесь его состояние
// (/api/atlas), находки с проверкой на всей истории и экзамен двух стратегий со скриншота (research/atlas/exam.json).
// Полный интерфейс программы — /atlas/ (под паролем пульта). Ничего здесь не торгует.
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/atlas/";
  const X = {s: null, exam: null, parity: null, at: 0, examAt: 0, sig: "", open: new Set()};
  const f1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 1, minimumFractionDigits: 1}) + " %";
  const n2 = (v, d = 2) => v == null || isNaN(v) ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: d});
  const big = (v) => v == null ? "—" : v >= 1e9 ? n2(v / 1e9, 1) + " млрд" : v >= 1e6 ? n2(v / 1e6, 1) + " млн" : Math.round(v).toLocaleString("ru-RU");
  const date = (s) => s ? s.split("-").reverse().join(".") : "—";
  const VERD = {green: ["зелёный", "good"], yellow: ["жёлтый", "blue"], red: ["красный", "bad"]};
  const PHASE = {search: "идёт поиск", audit: "экзамен Q4", data: "загрузка истории", paused: "пауза", pausing: "пауза…",
    exhausted: "все варианты снимка рассмотрены", unavailable: "нет данных"};

  async function load(force) {
    if (!force && S.tab !== "lab") return;
    if (!force && Date.now() - X.at < 30e3) return render();
    X.at = Date.now();
    X.s = await fetch("/api/atlas", {cache: "no-store"}).then((r) => r.ok ? r.json() : null).catch(() => null);
    if (force || Date.now() - X.examAt > 10 * 60e3) {
      X.examAt = Date.now();
      const t = "?t=" + Math.floor(Date.now() / 600000);
      const get = (f) => fetch(RAW + f + t, {cache: "no-store"}).then((r) => r.ok ? r.json() : null).catch(() => null);
      [X.exam, X.parity] = await Promise.all([get("exam.json"), get("parity.json")]);
    }
    X.sig = "";
    render();
  }

  function strip(blocks) {
    const max = Math.max(5, ...blocks.map((b) => Math.abs(b.ret || 0)));
    return `<div class="at-strip">${blocks.map((b) => {
      const a = Math.min(1, Math.abs(b.ret || 0) / max), bg = b.ret > 0 ? `rgba(10,172,35,${.18 + .6 * a})` : b.ret < 0 ? `rgba(220,60,61,${.18 + .6 * a})` : "var(--surface-3)";
      return `<i style="background:${bg}" title="${esc(`${date(b.from)}–${date(b.to)}${b.partial ? " (неполный)" : ""}: ${f1(b.ret)}, PF ${n2(b.pf)}, просадка ${n2(b.dd, 1)} %, сделок ${b.n}`)}"></i>`;
    }).join("")}</div>`;
  }
  function owner(o) {
    if (!o) return `<span class="dim">проверка на всей истории ещё не сделана</span>`;
    const v = VERD[o.verdict] || [o.verdict, "off"];
    return `${pill(v[0], v[1])} вся история ${date(o.from)}→: в год ${f1(o.cagr)}, PF ${n2(o.full.pf)}, просадка ${n2(o.full.dd, 1)} %, кварталы ${esc(o.positive)}
      ${strip(o.blocks || [])}<span class="dim">${o.reasons && o.reasons.length ? esc(o.reasons.join(" · ")) : "все условия владельца выполнены"}</span>`;
  }
  function rule(f) {
    const r = f.rule || {};
    return `${esc(r.family || "")} ${f.frame}m, ${f.side < 0 ? "шорт" : "лонг"} · ${esc(r.filter || "")} · период ${r.length}, порог ${n2(r.level, 2)} · стоп ${n2(r.stopATR, 2)} ATR, цель ${n2(r.targetATR, 2)} ATR, до ${r.maxBars} баров`;
  }
  function server() {
    const s = X.s;
    if (!s) return `<div class="empty">Загрузка…</div>`;
    if (!s.available) return `<div class="empty">Сервер Atlas недоступен (${esc(s.reason || "нет ответа")}) — он запускается отдельной службой.</div>`;
    const p = s.progress || {}, cover = s.space ? 100 * s.covered / s.space : 0;
    let html = `<div class="at-head">${pill(s.paused ? "пауза" : s.running ? "работает" : "стоит", s.running && !s.paused ? "good" : "off")}
      <b>${esc(PHASE[p.phase] || p.phase || "")}</b>${p.symbol ? " · " + esc(p.symbol.replace("USDT", "")) : ""} · ${s.workers} потока
      ${p.rate ? ` · ${big(p.rate)} вариантов/с` : ""} · снимок ${date((s.window || [])[0])} → ${date((s.window || [])[2])}, новый каждые ${s.rollDays} дн.
      <a class="btn" href="/atlas/" target="_blank" rel="noopener">Открыть Atlas</a></div>
      <div class="dim at-note">Проверено ${big(s.tested)} уникальных вариантов из ${big(s.space)} (${n2(cover, 3)} %), отсеяно рано ${big(s.pruned)},
      повторов ${big(s.duplicates)} — их движок не считает заново; точка продолжения сохраняется на диске сервера.</div>`;
    const rows = (s.symbols || []).map((x) => {
      const fs = (x.findings || []).filter((f) => !f.preview);
      const best = fs[0] || (x.findings || [])[0];
      const k = x.symbol, open = X.open.has(k);
      let tr = `<tr class="at-row" data-k="${esc(k)}"><td><b>${esc(x.symbol.replace("USDT", ""))}</b></td>
        <td class="num">${n2(x.space ? 100 * x.covered / x.space : 0, 3)} %</td><td class="num">${fs.length}</td>
        <td class="at-rule">${best ? rule(best) + (best.preview ? ` <span class="dim">(обучение)</span>` : "") : `<span class="dim">${esc(x.error || x.notice || x.q4Note || "ещё нет кандидатов")}</span>`}</td>
        <td class="num">${best ? f1(100 * best.annual.return) : "—"}</td><td class="num">${best && !best.preview ? f1(100 * best.quarters[3].return) : "—"}</td>
        <td>${best && !best.preview ? owner(best.owner) : ""}</td></tr>`;
      if (open) for (const f of fs.slice(1)) tr += `<tr class="at-det"><td></td><td></td><td></td><td class="at-rule">${rule(f)}</td>
        <td class="num">${f1(100 * f.annual.return)}</td><td class="num">${f1(100 * f.quarters[3].return)}</td><td>${owner(f.owner)}</td></tr>`;
      return tr;
    }).join("");
    html += `<div class="scroll at-wrap"><table><thead><tr><th>Контракт</th><th>Пройдено</th><th>Находок</th><th>Лучшая находка</th>
      <th>Год (Atlas)</th><th>Последние 3 мес.</th><th>Вся история по кварталам (критерии владельца)</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    if ((s.archive || []).length) html += `<details class="more"><summary>Находки прежних снимков (${s.archive.length})</summary><div class="at-note">${s.archive.map((e) =>
      `<div>${esc(e.symbol.replace("USDT", ""))} ${esc(e.id)} · ${e.finding ? rule(e.finding) : ""} · ${e.result ? owner(e.result) : ""}</div>`).join("")}</div></details>`;
    return html;
  }
  function exam() {
    const e = X.exam;
    if (!e) return "";
    const par = {};
    for (const p of (X.parity && X.parity.results) || []) par[p.atlas_id] = p;
    return `<h3 class="at-h3">Две стратегии со скриншота — вся история Bybit до ${date(e.end)}</h3>` + e.results.map((r) => {
      const v = VERD[r.verdict] || [r.verdict, "off"], p = par[r.id];
      return `<div class="at-exam"><b>${esc(r.name)}</b> ${pill(v[0], v[1])}${r.symbol === "SOLUSDT" ? " " + pill("торгуется на демо", "blue") : ""}
        <div>С ${date(r.from)} (${n2(r.years, 1)} г.): ${f1(r.full.ret)}, в год ${f1(r.cagr)}, PF ${n2(r.full.pf)}, просадка ${n2(r.full.dd, 1)} %,
        ${r.full.n} сделок · кварталы в плюсе ${esc(r.positive)}, худший ${f1(r.worstBlock)} · год ${f1(r.year && r.year.ret)} · 3 мес. ${f1(r.q && r.q.ret)}
        · вдвое дороже исполнение ${f1(r.stress.ret)}</div>${strip(r.blocks || [])}
        ${r.reasons && r.reasons.length ? `<div class="dim">${esc(r.reasons.join(" · "))}</div>` : ""}
        ${p ? `<div class="dim">Бот против движка: ${p.exact_equal ? "все " + p.go + " сигналов совпали" : "есть расхождения"}; без точного оборота изменилось бы ${p.approx_changed} (${n2(p.approx_changed_pct, 1)} %) — бот берёт оборот у Bybit.</div>` : ""}</div>`;
    }).join("");
  }
  function render() {
    const el = $("#atLab");
    if (!el) return;
    const sig = JSON.stringify([X.s, X.exam && X.exam.end, !!X.parity, [...X.open]]);
    if (sig === X.sig) return;
    X.sig = sig;
    el.innerHTML = server() + exam();
  }
  function mount() {
    if ($("#atLab")) return;
    const before = $("#alLab")?.closest("section");
    if (!before) return;
    before.insertAdjacentHTML("beforebegin", `<section class="card c12" data-tab="lab">
      <h2>Atlas — основной движок <span class="sub">Bybit Atlas 2.2 владельца на сервере · только исследование</span></h2>
      <div id="atLab"><div class="empty">Загрузка…</div></div></section>`);
    const css = document.createElement("style");
    css.textContent = `.at-strip{display:flex;gap:2px;margin:3px 0 1px;min-width:120px}.at-strip i{flex:1 1 0;min-width:6px;height:12px;border-radius:3px}
      .at-head{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:4px}.at-head .btn{margin-left:auto}
      .at-note{font-size:12px;line-height:1.5;margin:4px 0 8px}.at-wrap td{vertical-align:top}.at-row{cursor:pointer}
      .at-rule{font-size:12px;line-height:1.45;max-width:420px}.at-det td{background:var(--surface-2);font-size:12px}
      .at-h3{font-size:14px;margin:14px 0 6px}.at-exam{font-size:12.5px;line-height:1.55;margin:0 0 10px}`;
    document.head.appendChild(css);
    document.addEventListener("click", (e) => {
      const tr = e.target.closest(".at-row");
      if (!tr || !tr.closest("#atLab")) return;
      const k = tr.dataset.k; X.open.has(k) ? X.open.delete(k) : X.open.add(k); X.sig = ""; render();
    });
    load(true).catch(() => {});
  }
  setInterval(() => { mount(); load(false).catch(() => {}); }, 3000);
})();

"use strict";
// «Тень: виртуальная торговля» на вкладке «Демо» (владелец, 13.12.2026: «хотя бы лучшие 50 конфигураций стратегий … должны
// постоянно делаться виртуально»). Каждая стратегия книги research/shadow-book/book.json торгует виртуально с часа своей
// заморозки; запись — research/shadow-book/state.json (shadow-book.yml, раз в сутки). Только просмотр, ничего не торгует.
// 14.12.2026: в плитке группы — BTC за те же часы (для сравнения); PF и доля выигрышей — только по закрытым сделкам.
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/shadow-book/";
  const X = {book: null, st: null, at: 0, sig: "", group: "", open: new Set()};
  const WHY = {end: "открыта", tp: "цель", stop: "стоп", "signal/time": "сигнал или время", liq: "ликвидация"};
  const GROUP = {A: ["50 лучших по всей истории", "good"], B: ["25 лучших по последнему году", "blue"], C: ["состав демо, виртуально", "off"]};
  const f1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 1, minimumFractionDigits: 1}) + " %";
  const n2 = (v) => v == null || isNaN(v) ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: 2});
  const sg = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";
  const when = (s) => s ? s.slice(0, 16).replace("T", " ").split(" ").map((x, i) => i ? x : x.split("-").reverse().join(".")).join(" ") : "—";

  async function load(force) {
    if (!force && S.tab !== "overview") return;
    if (!force && Date.now() - X.at < 10 * 60e3 && X.book) return render();
    X.at = Date.now();
    const t = "?t=" + Math.floor(Date.now() / 600000);
    const get = (f) => fetch(RAW + f + t, {cache: "no-store"}).then((r) => r.ok ? r.json() : null).catch(() => null);
    [X.book, X.st] = await Promise.all([get("book.json"), get("state.json")]);
    X.sig = "";
    render();
  }
  function spark(daily) {
    if (!daily || daily.length < 2) return "";
    const v = daily.map((d) => d[1]), lo = Math.min(0, ...v), hi = Math.max(0, ...v), span = hi - lo || 1;
    const pts = v.map((y, i) => `${(120 * i / (v.length - 1)).toFixed(1)},${(26 - 24 * (y - lo) / span).toFixed(1)}`).join(" ");
    const zero = (26 - 24 * (0 - lo) / span).toFixed(1);
    return `<svg class="sb-spark" viewBox="0 0 120 28"><line x1="0" x2="120" y1="${zero}" y2="${zero}" stroke="var(--border)"/>
      <polyline fill="none" stroke="${v.at(-1) >= 0 ? "#0aac23" : "#dc3c3d"}" stroke-width="1.5" points="${pts}"/></svg>`;
  }
  function body() {
    const st = X.st, book = X.book;
    const entries = book ? book.entries : [];
    const count = {};
    for (const e of entries) count[e.group] = (count[e.group] || 0) + 1;
    let html = `<div class="dim sb-note">Каждая стратегия торгует виртуально с часа своей заморозки — без отбора задним числом; 1x, весь кошелёк,
      свечи и фандинг Bybit, исполнение как в «Стабильности». Группа — один кошелёк с равными долями. Обновление раз в сутки после 00:00 UTC.
      PF — только по закрытым сделкам; «BTC» — как изменилась цена BTC за те же часы.</div>`;
    if (!st) {
      html += `<div class="empty">Книга заморожена ${when(book && book.created)} UTC: ${entries.length} стратегий
        (${Object.entries(count).map(([g, n]) => `${GROUP[g] ? GROUP[g][0] : g}: ${n}`).join(", ")}). Первая запись — после ближайшей полуночи UTC.</div>`;
      return html;
    }
    html += `<div class="sb-groups">${Object.entries(st.groups).sort().map(([g, x]) => {
      const t = GROUP[g] || [g, "off"];
      return `<div class="sb-g ${X.group === g ? "on" : ""}" data-g="${esc(g)}">${pill(t[0], t[1])}<b class="${sg(x.ret)}">${f1(x.ret)}</b>
        <span class="dim">просадка ${n2(x.dd)} % · сделок ${x.n || 0}${x.open ? ` (+${x.open} откр.)` : ""} · PF ${n2(x.pf)} · с ${when(x.from)}</span>
        ${x.btc != null ? `<span class="dim">BTC за то же время: <span class="${sg(x.btc)}">${f1(x.btc)}</span></span>` : ""}${spark(x.daily)}</div>`;
    }).join("")}</div>`;
    const rows = st.strategies.filter((r) => r.fwd && (!X.group || r.group === X.group)).sort((a, b) => b.fwd.ret - a.fwd.ret);
    html += `<div class="scroll sb-wrap"><table><thead><tr><th>#</th><th>Группа</th><th>Монета</th><th>Стратегия</th><th>Вперёд</th><th>Сделок</th><th>PF</th>
      <th>История: в год · кварталы · последний год</th></tr></thead><tbody>${rows.map((r, i) => {
      const e = r.evidence || {}, f = r.fwd, k = r.id + r.pair, open = X.open.has(k);
      let tr = `<tr class="sb-row" data-k="${esc(k)}"><td>${i + 1}</td><td>${esc(r.group)}</td><td><b>${esc(r.coin)}</b> <span class="dim">${esc(r.timeframe)}</span></td>
        <td class="sb-rule">${esc(r.strategy)} ${esc(JSON.stringify(r.params))}</td><td class="num ${sg(f.ret)}">${f1(f.ret)}</td>
        <td class="num">${f.n}${f.open ? ` +${f.open}` : ""}</td><td class="num">${n2(f.pf)}</td>
        <td class="dim">${f1(e.cagr)} · ${esc(e.blocks || "—")} · ${f1(e.year)}</td></tr>`;
      if (open) tr += `<tr class="sb-det"><td colspan="8">${(r.trades || []).length ? r.trades.map((t) => `${when(new Date(t[0]).toISOString())} ${t[2] > 0 ? "лонг" : "шорт"}
        ${f1(t[3])} (${esc(WHY[t[4]] || t[4])})`).join(" · ") : "сделок ещё не было"}</td></tr>`;
      return tr;
    }).join("")}</tbody></table></div>`;
    const bad = st.strategies.filter((r) => r.error);
    if (bad.length) html += `<div class="dim sb-note">Без данных: ${bad.map((r) => esc(r.coin)).join(", ")}</div>`;
    const other = (st.errors || []).filter((e) => !e.id);
    if (other.length) html += `<div class="dim sb-note">Ошибки данных: ${other.map((e) => esc(`${e.pair || "?"}: ${e.error || ""}`)).join("; ")}</div>`;
    return html;
  }
  function render() {
    const el = $("#sbook");
    if (!el) return;
    const sig = JSON.stringify([X.st && X.st.generated, X.book && X.book.entries.length, X.group, [...X.open]]);
    if (sig === X.sig) return;
    X.sig = sig;
    el.innerHTML = X.book ? body() : `<div class="empty">Загрузка…</div>`;
  }
  function mount() {
    if ($("#sbook")) return;
    const after = $("#stab")?.closest("section") || $("#demoNow")?.closest("section");
    if (!after) return;
    after.insertAdjacentHTML("afterend", `<section class="card c12" data-tab="overview">
      <h2>Тень: виртуальная торговля <span class="sub">лучшие конфигурации торгуют вперёд без денег · только исследование</span></h2>
      <div id="sbook"><div class="empty">Загрузка…</div></div></section>`);
    const css = document.createElement("style");
    css.textContent = `.sb-note{font-size:12px;line-height:1.5;margin:2px 0 8px}.sb-groups{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:8px;margin-bottom:10px}
      .sb-g{border:1px solid var(--border);border-radius:8px;padding:8px;cursor:pointer;display:flex;flex-direction:column;gap:3px;font-size:12.5px}
      .sb-g.on{outline:2px solid var(--accent,#3b82f6)}.sb-g b{font-size:18px}.sb-spark{width:100%;height:28px}
      .sb-wrap td{vertical-align:top}.sb-row{cursor:pointer}.sb-rule{font-size:12px;max-width:380px}.sb-det td{background:var(--surface-2);font-size:12px;line-height:1.5}`;
    document.head.appendChild(css);
    document.addEventListener("click", (e) => {
      const g = e.target.closest(".sb-g");
      if (g && g.closest("#sbook")) { X.group = X.group === g.dataset.g ? "" : g.dataset.g; X.sig = ""; render(); return; }
      const tr = e.target.closest(".sb-row");
      if (!tr || !tr.closest("#sbook")) return;
      const k = tr.dataset.k; X.open.has(k) ? X.open.delete(k) : X.open.add(k); X.sig = ""; render();
    });
    load(true).catch(() => {});
  }
  setInterval(() => { mount(); load(false).catch(() => {}); }, 3000);
})();

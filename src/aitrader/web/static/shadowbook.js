"use strict";
// «Тень: виртуальная торговля» на вкладке «Демо» (владелец, 13.12.2026: «хотя бы лучшие 50 конфигураций стратегий … должны
// постоянно делаться виртуально»). Каждая стратегия книги research/shadow-book/book.json торгует виртуально с часа своей
// заморозки; запись — research/shadow-book/state.json (shadow-book.yml, раз в сутки). Только просмотр, ничего не торгует.
// 14.12.2026: в плитке группы — BTC за те же часы (для сравнения); PF и доля выигрышей — только по закрытым сделкам.
// 15.12.2026 «Конвейер» (владелец: «Сделай все эти доработки»; docs/PIPELINE.md): в тени весь пул (группа D, кандидаты по
// истории и контроль), список «Выдвинуты», самопроверка по месяцам, фильтры по статусу и поиск по монете.
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/shadow-book/";
  const pageSize = () => typeof matchMedia === "function" && matchMedia("(max-width:680px)").matches ? 20 : 100;
  const X = {book: null, st: null, at: 0, sig: "", group: "", status: "", q: "", limit: pageSize(), open: new Set(), sort: {col: 6, dir: -1}, fetchFailed: false, loading: false};
  const SORT_KEY = "pult.shadow.global-sort.v1";
  try {
    const s = JSON.parse(localStorage.getItem(SORT_KEY));
    if (Number.isInteger(s?.col) && s.col >= 0 && s.col < 9 && [-1,1].includes(s.dir)) X.sort = s;
  } catch (e) { /* default: most closed trades */ }
  function sortRows(rows, sort) {
    const field = (r, col) => [r.rank, r.group, r.coin, r.strategy, r.status, r.fwd.ret, r.fwd.n, r.fwd.pf, r.evidence?.cagr][col];
    return [...rows].sort((a,b) => {
      const x = field(a,sort.col), y = field(b,sort.col);
      const missing = z => z == null || (typeof z === "number" && Number.isNaN(z));
      if (missing(x) !== missing(y)) return missing(x) ? 1 : -1;
      let cmp = missing(x) ? 0 : typeof x === "number" && typeof y === "number" ? x-y : String(x).localeCompare(String(y),"ru",{numeric:true});
      if (!cmp && sort.col === 6) cmp = (a.fwd.open || 0) - (b.fwd.open || 0);
      return cmp * sort.dir || keyOf(a).localeCompare(keyOf(b));
    });
  }
  const WHY = {end: "открыта", tp: "цель", stop: "стоп", "signal/time": "сигнал или время", liq: "ликвидация"};
  const GROUP = {A: ["50 лучших по всей истории", "good"], B: ["25 лучших по последнему году", "blue"], C: ["состав демо, виртуально", "off"],
    "D+": ["весь пул: кандидаты по истории", "good"], "D−": ["весь пул: контроль", "off"]};
  const STATUS = [["", "актуальные"], ["выдвинут", "выдвинуты"], ["в тени", "в тени"], ["отсеян", "отсеяны"], ["контроль", "контроль"], ["в составе", "в составе"], ["archive", "архив / нет данных"]];
  const f1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 1, minimumFractionDigits: 1}) + " %";
  const n2 = (v) => v == null || isNaN(v) ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: 2});
  const sg = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";
  const when = (s) => s ? s.slice(0, 16).replace("T", " ").split(" ").map((x, i) => i ? x : x.split("-").reverse().join(".")).join(" ") : "—";
  const keyOf = (r) => JSON.stringify([r.id,r.pair,r.group,r.rank]);
  const stTone = (s) => s === "выдвинут" ? "good" : s === "отсеян" ? "bad" : s === "в составе" ? "blue" : "off";

  async function load(force) {
    if (document.hidden || (!force && !onTab("overview"))) return;
    if (!force && X.fetchFailed && Date.now() - X.at < 60000) return;
    if (!force && Date.now() - X.at < 10 * 60e3 && (X.st || X.book)) return render();
    if (X.loading) return;
    X.loading = true;
    X.at = Date.now();
    const t = "?t=" + Math.floor(Date.now() / 600000);
    const get = (f) => fetch(RAW + f + t, {cache: "no-store"}).then((r) => r.ok ? r.json() : null).catch(() => null);
    try {
      const next = await get("state.json");
      X.fetchFailed = !next;
      if (next && (!X.st || Date.parse(next.end) >= Date.parse(X.st.end))) X.st = next;
      // Keep the previous valid snapshot if the network fails.
      if (!X.st) X.book = await get("book.json") || X.book;
      X.sig = "";
      render();
    } finally { X.loading = false; }
  }
  function spark(daily) {
    if (!daily || daily.length < 2) return "";
    const v = daily.map((d) => d[1]), lo = Math.min(0, ...v), hi = Math.max(0, ...v), span = hi - lo || 1;
    const pts = v.map((y, i) => `${(120 * i / (v.length - 1)).toFixed(1)},${(26 - 24 * (y - lo) / span).toFixed(1)}`).join(" ");
    const zero = (26 - 24 * (0 - lo) / span).toFixed(1);
    return `<svg class="sb-spark" viewBox="0 0 120 28"><line x1="0" x2="120" y1="${zero}" y2="${zero}" stroke="var(--border)"/>
      <polyline fill="none" stroke="${v.at(-1) >= 0 ? "#0aac23" : "#dc3c3d"}" stroke-width="1.5" points="${pts}"/></svg>`;
  }
  // group tiles: A–C are one wallet each; D (the whole pool) is shown as its two halves, an average per recipe
  function tiles(st) {
    const list = [];
    for (const [g, x] of Object.entries(st.groups).sort()) {
      if (x.kind === "pool") {
        list.push(["D+", x.candidates || {}, x], ["D−", x.control || {}, x]);
      } else list.push([g, x, x]);
    }
    return `<div class="sb-groups">${list.map(([g, x, base]) => {
      const t = GROUP[g] || [g, "off"], pool = g.startsWith("D");
      const ret = pool ? x.mean : x.ret;
      return `<div class="sb-g ${X.group === g ? "on" : ""}" data-g="${esc(g)}">${pill(t[0], t[1])}<b class="${sg(ret)}">${f1(ret)}${pool ? ` <span class="dim sb-avg">в среднем</span>` : ""}</b>
        <span class="dim">${pool ? `рецептов ${x.members || 0} · в плюсе ${x.positive != null ? n2(x.positive) + " %" : "—"} из торговавших`
          : `просадка ${n2(x.dd)} %`} · сделок ${x.n || 0}${x.open ? ` (+${x.open} откр.)` : ""} · PF ${n2(x.pf)} · с ${when(base.from)}</span>
        ${base.btc != null ? `<span class="dim">BTC за то же время: <span class="${sg(base.btc)}">${f1(base.btc)}</span></span>` : ""}${spark(x.daily)}</div>`;
    }).join("")}</div>`;
  }
  function row(r, i) {
    const e = r.evidence || {}, f = r.fwd, k = keyOf(r), open = X.open.has(k);
    let tr = `<tr class="sb-row" data-k="${esc(k)}"><td>${i + 1}</td><td>${esc(r.group)}</td><td><b>${esc(r.coin)}</b> <span class="dim">${esc(r.timeframe)}</span></td>
      <td class="sb-rule">${esc(r.strategy)} ${esc(JSON.stringify(r.params))}</td>
      <td>${r.status ? pill(r.status, stTone(r.status)) : "—"}${r.rule ? `<div class="dim sb-small">${esc(r.rule)}</div>` : ""}</td>
      <td class="num ${sg(f.ret)}">${f1(f.ret)}</td><td class="num">${f.n ?? "—"}${f.open ? ` +${f.open}` : ""}</td><td class="num">${n2(f.pf)}</td>
      <td class="dim">${f1(e.cagr)} · ${esc(e.blocks || "—")} · ${f1(e.year)}${e.pf != null ? ` · PF ${n2(e.pf)}` : ""}</td></tr>`;
    if (open) {
      const need = r.need ? `Порог выдвижения: PF ≥ ${n2(r.need.pf)}${r.need.dd != null ? `, просадка в тени ≤ ${n2(r.need.dd)} %` : ""}. ` : "";
      const nom = r.nominated ? `Выдвинут ${when(r.nominated)} UTC. ` : r.forward_only ? `Прошёл бы по тени ${when(r.forward_only)} UTC, но правила по истории нет. ` : "";
      tr += `<tr class="sb-det"><td colspan="9">${esc(nom + need)}${recordNote(r)}Заморожен ${when(r.frozen)} UTC. ${(r.trades || []).length ? r.trades.map((t) => `${when(new Date(t[0]).toISOString())} ${t[2] > 0 ? "лонг" : "шорт"}
        ${f1(t[3])} (${esc(WHY[t[4]] || t[4])})`).join(" · ") : "сделок ещё не было"}</td></tr>`;
    }
    return tr;
  }
  function recordNote(r) {
    if (!r.error) return "";
    return esc((r.last_good ? `Последняя проверенная запись: ${when(r.last_good.end)} UTC. ` : "Проверенной записи нет. ") +
      (r.terminal?.complete ? "Архив завершён. " : r.terminal ? "Архив неполон; расчёт контракта неизвестен. " : "Неактуальная запись. ") + r.error) + " ";
  }
  function mobileRow(r) {
    const f=r.fwd, k=keyOf(r), opened=X.open.has(k);
    return `<div><button type="button" class="sb-row sb-mobile-row" aria-expanded="${opened}" data-k="${esc(k)}"><span class="sb-mobile-row-top"><b>${esc(r.coin)} · ${esc(r.timeframe)}</b><strong class="${sg(f.ret)}">${f1(f.ret)}</strong></span><small>${esc(r.strategy)} · ${esc(r.status||"—")}</small><span class="sb-mobile-metrics"><span>Закрыто: ${f.n??"—"}${f.open?` · откр. ${f.open}`:""}</span><span>PF ${n2(f.pf)}</span><span>›</span></span></button>${opened?`<div class="sb-mobile-detail">${recordNote(r)}Параметры: ${esc(JSON.stringify(r.params))}<br>Заморожен ${when(r.frozen)} UTC<br>${(r.trades||[]).map(t=>esc(when(new Date(t[0]).toISOString())+" · "+(t[2]>0?"лонг":"шорт")+" · "+f1(t[3])+" · "+(WHY[t[4]]||t[4]))).join("<br>")||"Нет записей о сделках"}</div>`:""}</div>`;
  }
  const HEAD = `<thead><tr><th>#</th><th>Группа</th><th>Монета</th><th>Стратегия</th><th>Статус</th><th>В тени</th><th>Сделок</th><th>PF</th>
    <th>История: в год · кварталы · последний год</th></tr></thead>`;
  const SORT_LABELS = ["Ранг","Группа","Монета","Стратегия","Статус","В тени","Сделок","PF","История: в год · кварталы · последний год"];
  function globalHead() {
    return '<thead><tr>'+SORT_LABELS.map((label,i) => {
      const active = X.sort.col === i;
      const aria = active ? (X.sort.dir < 0 ? "descending" : "ascending") : "none";
      const title = i === 6 ? "Закрытые сделки; открытые — при равенстве" : i === 8 ? "Годовая доходность всей истории" : label;
      return '<th class="nosort" aria-sort="'+aria+'"><button type="button" class="sb-sort" data-sort="'+i+'" title="'+title+'">'+label+(active ? (X.sort.dir < 0 ? " ▼" : " ▲") : "")+'</button></th>';
    }).join("")+'</tr></thead>';
  }
  function pipeline(st) {
    const p = st.pipeline;
    if (!p) return "";
    const c = p.counts || {}, rr = p.rule || {};
    const ctrl = (c["контроль"] || 0) + (c["контроль: прошёл бы по тени"] || 0);
    let html = `<h3 class="sb-h">Конвейер кандидатов</h3><div class="dim sb-note">Выдвигается рецепт с правилом по истории (A — вся история,
      B — последний год, D — ваши критерии или «смесь»), когда в тени ≥ ${rr.minTrades} закрытых сделок, доходность в тени выше нуля,
      PF ≥ ${n2(rr.minPf)} и не меньше половины PF истории, просадка в тени не больше ${n2(rr.ddMult)} × просадки истории, а средняя сделка
      выше нуля с запасом в ${n2(rr.minT)} своей погрешности (это порог отбора, не доказательство независимости). Рецепты без правила по
      истории — контрольная группа: по ней видно, сколько «находок» даёт одно везение. Допуск к демо — только вашим словом.</div>
      <div class="sb-counts">${pill("выдвинуто " + (c["выдвинут"] || 0), "good")} ${pill("в тени " + (c["в тени"] || 0), "blue")}
      ${pill("отсеяно " + (c["отсеян"] || 0), "bad")} ${pill("контроль " + ctrl + (c["контроль: прошёл бы по тени"] ? ` (прошли бы по тени ${c["контроль: прошёл бы по тени"]})` : ""), "off")}
      ${pill("в составе " + (c["в составе"] || 0), "off")}</div>`;
    const nom = st.strategies.filter((r) => r.status === "выдвинут").sort((a, b) => (a.nominated || "").localeCompare(b.nominated || ""));
    html += nom.length ? `<div class="scroll sb-wrap"><table>${HEAD}<tbody>${nom.map(row).join("")}</tbody></table></div>`
      : `<div class="empty">Выдвинутых пока нет: нужно ≥ ${rr.minTrades} закрытых сделок в тени — у стратегий на 1h–4h это обычно 2–6 недель.</div>`;
    // self-check
    const months = (p.monthly || []).filter((m) => m.classes && Object.keys(m.classes).length);
    const order = ["A", "B", "C", "D+", "D−"];
    html += `<h3 class="sb-h">Самопроверка лаборатории</h3>`;
    if (months.length) {
      html += `<div class="dim sb-note">Средняя доходность рецепта за месяц в тени (в скобках — доля в плюсе среди тех, у кого была сделка).
        Если «кандидаты по истории» не лучше «контроля», отбор по истории ничего не добавляет.</div>
        <div class="scroll"><table><thead><tr><th>Месяц</th>${order.map((k) => `<th>${esc((p.classes || {})[k] || k)}</th>`).join("")}</tr></thead><tbody>${months.map((m) => `<tr>
        <td>${esc(m.month)} <span class="dim">${esc(m.from.slice(8, 10))}–${esc(m.to.slice(8, 10))}</span></td>${order.map((k) => {
          const z = m.classes[k];
          return `<td class="num">${z ? `<span class="${sg(z.mean)}">${f1(z.mean)}</span> <span class="dim">(${z.positive != null ? n2(z.positive) + " %" : "—"}, ${z.n})</span>` : "—"}</td>`;
        }).join("")}</tr>`).join("")}</tbody></table></div>`;
    } else html += `<div class="empty">Месяц считается, когда в нём есть хотя бы неделя записи.</div>`;
    const a = p.after || {}, fo = p.forward_only || {};
    html += `<div class="sb-note">${a.n ? `Выдвинутые, ${rr.afterDays} дней после выдвижения: <b>${a.n}</b>, в среднем <b class="${sg(a.mean)}">${f1(a.mean)}</b>,
      в плюсе ${n2(a.positive)} %; контроль за те же дни ${f1(a.control)}; лучше контроля ${n2(a.beat)} %.`
      : `Выдвинутых с ${rr.afterDays} днями после выдвижения ещё нет — первая проверка примерно через ${rr.afterDays} дней после первых выдвижений.`}
      ${fo.n ? `<br><span class="dim">Контроль, прошедший только по тени: ${fo.n}, в среднем ${f1(fo.mean)}, лучше контроля ${n2(fo.beat)} %.</span>` : ""}</div>`;
    return html;
  }
  function body() {
    const st = X.st, book = X.book;
    let html = `<div class="dim sb-note">Каждая стратегия торгует виртуально с часа своей заморозки — без отбора задним числом; 1x, весь кошелёк,
      свечи и фандинг Bybit, исполнение как в «Стабильности». Группы A–C — один кошелёк с равными долями; весь пул (D) — средняя по рецептам.
      Целевое обновление — ежечасно; фактическое время записи указано ниже. PF — только по закрытым сделкам; «BTC» — как изменилась цена BTC за те же часы.</div>`;
    if (!st) {
      const entries = book ? book.entries : [], count = {};
      for (const e of entries) count[e.group] = (count[e.group] || 0) + 1;
      html += `<div class="empty">Книга заморожена ${when(book && book.created)} UTC: ${entries.length} стратегий
        (${Object.entries(count).map(([g, n]) => `${g}: ${n}`).join(", ")}). Первая запись — после ближайшей полуночи UTC.</div>`;
      return html;
    }
    const total = st.strategies.length, ready = st.strategies.filter(r => r.fwd && !r.error).length;
    const latest = st.end, cov=st.coverage||{};
    html += '<div class="dim sb-note">Данные по '+esc(when(latest))+' UTC · актуальных: <b>'+ready+' / '+total+'</b>'
      +(cov.delisted ? ' · архив делистинга: '+cov.delisted+' (неполных '+(cov.delisted-cov.delisted_complete)+')' : '')+(cov.stale||cov.never_covered ? ' · неактуальных: '+((cov.stale||0)+(cov.never_covered||0)) : '')+(X.fetchFailed ? ' · ошибка обновления, показан последний снимок' : '')+'</div>';
    html += tiles(st) + pipeline(st);
    const q = X.q.trim().toUpperCase();
    const inGroup = (r) => !X.group || (X.group === "D+" ? r.group === "D" && r.rule : X.group === "D−" ? r.group === "D" && !r.rule : r.group === X.group);
    const inStatus = (r) => X.status==="archive" ? !!r.error : !r.error && (!X.status || (r.status || "").startsWith(X.status));
    const rows = sortRows(st.strategies.filter((r) => inGroup(r) && inStatus(r) && (!q || r.coin.toUpperCase().includes(q))).map(r=>r.error?{...r,fwd:r.last_good?.fwd||{},trades:r.last_good?.trades||[]}:r), X.sort);
    html += `<h3 class="sb-h">Все стратегии в тени <span class="dim">${rows.length}</span></h3>
      <div class="sb-tools"><input class="sb-q" type="search" aria-label="Поиск монеты в тени" placeholder="Монета…" value="${esc(X.q)}">
      ${STATUS.map(([k, t]) => `<button type="button" class="btn sb-st ${X.status === k ? "on" : ""}" data-st="${esc(k)}">${esc(t)}</button>`).join("")}</div>
      <select class="sb-mobile-sort" aria-label="Сортировка стратегий">${SORT_LABELS.flatMap((t,i)=>[-1,1].map(dir=>`<option value="${i}:${dir}" ${X.sort.col===i&&X.sort.dir===dir?"selected":""}>${esc(t)} ${dir<0?"↓":"↑"}</option>`)).join("")}</select>
      <div class="sb-mobile">${rows.slice(0,X.limit).map(mobileRow).join("")||'<div class="empty">Нет стратегий по фильтру</div>'}</div>
      <div class="scroll sb-wrap sb-global"><table id="shadowGlobalTable">${globalHead()}<tbody>${rows.slice(0, X.limit).map(row).join("")}</tbody></table></div>
      ${rows.length > X.limit ? `<button type="button" class="btn sb-more">Показать ещё ${Math.min(pageSize(), rows.length - X.limit)} из ${rows.length - X.limit}</button>` : ""}`;
    const bad = st.strategies.filter((r) => r.error && !r.terminal);
    if (bad.length) html += `<div class="dim sb-note">Без данных (${bad.length}): ${[...new Set(bad.map((r) => r.coin))].slice(0, 40).map(esc).join(", ")}</div>`;
    const other = (st.errors || []).filter((e) => !e.id);
    if (other.length) html += `<div class="dim sb-note">Ошибки данных: ${other.map((e) => esc(`${e.pair || "?"}: ${e.error || ""}`)).join("; ")}</div>`;
    return html;
  }
  function render() {
    const el = $("#sbook");
    if (!el) return;
    const sig = JSON.stringify([X.st && X.st.generated, X.book && X.book.entries.length, X.group, X.status, X.q, X.limit, X.sort, X.fetchFailed, [...X.open]]);
    if (sig === X.sig) return;
    X.sig = sig;
    const focus = document.activeElement && document.activeElement.classList.contains("sb-q");
    el.innerHTML = X.st || X.book ? body() : `<div class="empty">Загрузка…</div>`;
    if (focus) { const i = el.querySelector(".sb-q"); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }
  }
  function mount() {
    if ($("#sbook")) return;
    const after = $("#stab")?.closest("section") || $("#demoNow")?.closest("section");
    if (!after) return;
    after.insertAdjacentHTML("afterend", `<section class="card c12" data-tab="overview">
      <h2>Тень и конвейер кандидатов <span class="sub">весь пул торгует вперёд без денег · выдвижение по правилу · только исследование</span></h2>
      <div id="sbook"><div class="empty">Загрузка…</div></div></section>`);
    const css = document.createElement("style");
    css.textContent = `.sb-note{font-size:12px;line-height:1.5;margin:2px 0 8px}.sb-groups{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:8px;margin-bottom:10px}
      .sb-g{border:1px solid var(--border);border-radius:8px;padding:8px;cursor:pointer;display:flex;flex-direction:column;gap:3px;font-size:12.5px}
      .sb-g.on{outline:2px solid var(--accent,#3b82f6)}.sb-g b{font-size:18px}.sb-avg{font-size:12px;font-weight:400}.sb-spark{width:100%;height:28px}
      .sb-h{font-size:14px;margin:14px 0 6px}.sb-counts{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 8px}.sb-small{font-size:11px}
      .sb-tools{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:4px 0 8px}.sb-q{width:140px}.sb-st.on{outline:2px solid var(--accent,#3b82f6)}
      .sb-wrap td{vertical-align:top}.sb-row{cursor:pointer}.sb-rule{font-size:12px;max-width:380px}.sb-det td{background:var(--surface-2);font-size:12px;line-height:1.5}
      .sb-more{margin-top:6px}.sb-sort{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer;white-space:nowrap;text-align:left}`;
    document.head.appendChild(css);
    document.addEventListener("click", (e) => {
      if (!e.target.closest("#sbook")) return;
      const sort = e.target.closest(".sb-sort");
      if (sort) {
        const col = Number(sort.dataset.sort);
        if (!Number.isInteger(col) || col < 0 || col > 8) return;
        X.sort = {col, dir: X.sort.col === col ? -X.sort.dir : ([0,5,6,7,8].includes(col) ? -1 : 1)};
        try { localStorage.setItem(SORT_KEY,JSON.stringify(X.sort)); } catch(e) { /* no storage */ }
        X.limit = pageSize(); X.sig = ""; render(); return;
      }
      const g = e.target.closest(".sb-g");
      if (g) { X.group = X.group === g.dataset.g ? "" : g.dataset.g; X.limit = pageSize(); X.sig = ""; render(); return; }
      const st = e.target.closest(".sb-st");
      if (st) { X.status = st.dataset.st; X.limit = pageSize(); X.sig = ""; render(); return; }
      if (e.target.closest(".sb-more")) { X.limit += pageSize(); X.sig = ""; render(); return; }
      const tr = e.target.closest(".sb-row");
      if (!tr) return;
      const k = tr.dataset.k; X.open.has(k) ? X.open.delete(k) : X.open.add(k); X.sig = ""; render();
    });
    document.addEventListener("input", (e) => {
      if (!e.target.classList.contains("sb-q") || !e.target.closest("#sbook")) return;
      X.q = e.target.value; X.limit = pageSize(); X.sig = ""; render();
    });
    document.addEventListener("change",e=>{
      if(!e.target.classList.contains("sb-mobile-sort"))return;
      const [col,dir]=e.target.value.split(":").map(Number);
      X.sort={col,dir};X.limit=pageSize();X.sig="";render();
      try{localStorage.setItem(SORT_KEY,JSON.stringify(X.sort));}catch(e){}
    });
    load(false).catch(() => {});
  }
  window.ShadowBook = {state: () => X.st, sortRows};   // «Лента сделок» (layout.js) читает виртуальные сделки отсюда, без второй загрузки
  setInterval(() => { mount(); load(false).catch(() => {}); }, 3000);
})();

"use strict";
// «Поток и стакан» в пульте (владелец, 30.11.2026: стакан, объёмы, «всё абсолютно»; топ-100; свежие окна; всё новое — видно
// в пульте, с подробностями). Данные: /api/flow (ход прогона, список топ-100, проверка четырёх чемпионов, недельный
// скользящий экзамен) и /api/flow/detail (кривая варианта, его сделки на графиках). Только просмотр: ничего здесь не торгует.
(() => {
  const X = {data: null, sig: "", vq: "", vs: "t_cash", cq: ""};
  const GROUP = ["только цена", "+ объём", "+ поток сделок", "+ стакан", "+ OI и фандинг"];
  const SCOPE = {asset: "своя стратегия на каждом активе", market: "3 правила на весь рынок"};
  const LOOK = {30: "1 месяц", 90: "3 месяца", 365: "12 месяцев"};
  const STAGE = {universe: "выбираю топ-100", fetch: "загружаю архивы сделок и стакана", compute: "считаю все конфигурации и экзамен", done: "готово"};
  const COND = {vol: "Объём выше нормы", vol15: "Объём ≥ 1,5× нормы", cvd: "Поток рыночных сделок по сделке", big: "Крупные сделки по сделке",
    book: "Перекос стакана по сделке", oi: "Открытый интерес растёт", fund: "Фандинг не перегрет", mix: "≥ 3 из 5 признаков"};
  const t2 = (v) => v == null || isNaN(v) ? "—" : nf(v, 2);
  const sgn = (v, d = 1) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), d);
  const day = (ms) => ms ? new Date(ms).toLocaleDateString("ru-RU", {day: "numeric", month: "short", year: "2-digit"}) : "—";
  const when = (ms) => new Date(ms).toLocaleString("ru-RU", {day: "2-digit", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit"});

  async function load(force) {
    if (!force && !["lab", "overview"].includes(S.tab)) return;
    try { X.data = await api("/api/flow"); } catch (e) { X.err = e.message; }
    render();
  }

  function statusLine(st, rep) {
    if (!st.run_id && !rep.created) return `<span class="dim">Первый прогон ещё не прислал данные.</span>`;
    const parts = [], sh = st.shards || {}, done = Object.keys(sh).length;
    if (st.stage && st.stage !== "done") parts.push(`<b>Сейчас:</b> ${esc(STAGE[st.stage] || st.stage)}${st.stage === "fetch" ? ` · частей ${done} из 20` : ""}`);
    const days = Object.values(sh).reduce((a, x) => [a[0] + (x.trades_days || 0), a[1] + (x.book_days || 0)], [0, 0]);
    if (days[0]) parts.push(`загружено дней сделок ${nf(days[0], 0)}, дней стакана ${nf(days[1], 0)}`);
    if (st.updated) parts.push(`обновлено ${ago(st.updated)}`);
    if (rep.created) parts.push(`последний экзамен ${esc(rep.created)}`);
    return parts.join(" · ");
  }

  function focusLine(f) {
    if (!f || !f.n) return `Список топ-100 ещё не пришёл — демо торгует как раньше.`;
    const n = (k) => f.assets.filter((a) => (a.kind === "crypto") === k).length;
    return `Демо: новые входы только на топ-100 (${n(true)} крипто + ${n(false)} акций, ETF и металлов) и на монетах четырёх чемпионов${f.active ? "" : " — <b>сейчас не действует</b> (список устарел)"}; остальные позиции доживают по своим правилам. Список от ${esc(String(f.created || "—").slice(0, 16).replace("T", " "))} UTC.`;
  }

  function render() {
    const d = X.data || {}, st = d.status || {}, rep = d.report || {}, ch = d.champions || {}, f = d.focus || {};
    const sig = [rep.ts, ch.ts, st.updated, f.created, X.vq, X.vs, X.cq, X.open, S.tab].join("|");
    if (sig === X.sig) return;
    X.sig = sig;
    const p = rep.primary || {};
    const ov = $("#flOverview");
    if (ov) {
      ov.innerHTML = `<div class="mission"><p>${rep.created ? `Недельный экзамен с новыми данными: главный вариант (${esc(p.id || "")}) — итог ${sgn(p.total_pct, 2)}% капитала, t против нуля ${t2(p.t_cash)}; подтверждено вариантов: <b>${(rep.confirmed || []).length}</b> из ${(rep.variants || []).length}.` : `Экзамен с объёмами, потоком сделок, стаканом и OI ещё считается.`}
        ${(ch.champions || []).length ? ` Проверка четырёх чемпионов готова.` : ""} ${statusLine(st, rep)}</p>
        <p class="dim">${focusLine(f)}</p><button class="btn" onclick="setTab('lab');scrollTo(0,0)">Открыть «Поток и стакан» →</button></div>`;
    }
    const el = $("#flLab");
    if (!el || S.tab !== "lab") return;
    el.innerHTML = `<div class="dim" style="margin:-4px 0 10px">${statusLine(st, rep)} · протокол записан до первого экзамена (<span class="mono">research/flow/protocol.json</span>)</div>
      <div class="box" style="margin-bottom:12px">${focusLine(f)}</div>
      ${champions(ch)}
      ${rep.created ? exam(rep) : `<div class="box">Экзамен появится после загрузки архивов: каждый понедельник с 05.01.2026 отбор смотрит только на сделки, закрытые до этой даты (окно 1 / 3 / 12 месяцев), и торгует выбранное следующую неделю, которую не видел.</div>`}`;
    bind(el, rep);
  }

  // ------------------------------------------------------------------------ чемпионы
  function champions(ch) {
    const rows = ch.champions || [];
    if (!rows.length) return "";
    const m = (x) => x && x.n ? `<span class="num ${cls(x.mean)}">${sgn(x.mean)} bp</span> <span class="dim num">· ${x.n} сд. · t ${t2(x.t)}</span>` : `<span class="dim">—</span>`;
    return `<h2 style="margin:6px 0 4px">Четыре чемпиона с новыми данными <span class="sub">та же стратегия на своей монете: как есть и с одним новым условием входа; «оставил / выкинул» — сделки самой стратегии</span></h2>
      <div class="dim" style="margin-bottom:6px">Оба года отбор уже видел, когда выбирал чемпионов: их собственные цифры — не доказательство. Смысл — отделяет ли признак хорошие сделки от плохих (t разделения). Сравнений 64: |t| > 2 по случайности ~3 раза.</div>
      <div class="scroll"><table><thead><tr><th>Стратегия</th><th>Год до 01.12.2025</th><th>Последний год</th><th>Лимитные ордера (последний год)</th><th></th></tr></thead><tbody>
      ${rows.map((r) => r.error ? `<tr><td colspan="5">${esc(r.sym)}: ${esc(r.error)}</td></tr>` : `<tr><td><b>${esc(r.sym.replace("USDT", ""))}</b> — ${esc(r.label)}</td><td>${m(r.periods.P1.base)}</td><td>${m(r.periods.P2.base)}</td>
        <td>${(r.periods.P2.execution || {}).maker_skip ? `${m(r.periods.P2.execution.maker_skip)} <span class="dim">· исполнено ${Math.round(100 * (r.periods.P2.execution.fill_rate || 0))}%</span>` : "—"}</td>
        <td><button class="btn" data-open="${esc(r.sym)}">Условия</button> <button class="btn" data-champ="${esc(r.sym)}" data-tf="${esc(r.tf)}">График</button></td></tr>`).join("")}
      </tbody></table></div>
      ${rows.filter((r) => !r.error).map((r) => `<div class="flc" data-sym="${esc(r.sym)}" style="display:${X.open === r.sym ? "block" : "none"};margin:8px 0 14px">
        <h3 style="margin:6px 0">${esc(r.sym.replace("USDT", ""))} — ${esc(r.label)}: каждое новое условие</h3>
        <div class="scroll"><table><thead><tr><th>Условие</th><th>Период</th><th>С условием (заново)</th><th>Оставил</th><th>Выкинул</th><th class="r">t разделения</th></tr></thead><tbody>
        ${["P1", "P2"].flatMap((pn) => (ch.variants || []).map((v) => { const x = r.periods[pn].variants[v] || {};
          return `<tr><td>${esc(COND[v] || v)}</td><td class="dim">${pn === "P1" ? "год до" : "последний год"}</td>${x.available ? `<td>${m(x.rerun)}</td><td>${m(x.kept)}</td><td>${m(x.dropped)}</td><td class="r num ${Math.abs(x.separation_t || 0) >= 2 ? (x.separation_t > 0 ? "pos" : "neg") : ""}"><b>${t2(x.separation_t)}</b></td>` : `<td colspan="4" class="dim">нет данных (стакан — с 01.12.2025, OI — ~400 дней)</td>`}</tr>`; })).join("")}
        </tbody></table></div>
        ${["P1", "P2"].map((pn) => { const x = r.periods[pn].execution; return x ? `<div class="dim" style="margin-top:6px">${pn === "P1" ? "Год до" : "Последний год"}, исполнение: рынок ${m(x.taker)} · лимит (неисполненные пропущены) ${m(x.maker_skip)} · лимит, иначе рынок через 15 мин ${m(x.maker_fallback)} · пропущенные сделки сами по себе ${m(x.missed)} · исполнено ${Math.round(100 * (x.fill_rate || 0))}%</div>` : ""; }).join("")}
      </div>`).join("")}`;
  }

  // ------------------------------------------------------------------------ экзамен
  function exam(rep) {
    const p = rep.primary || {}, vs = (rep.variants || []).slice();
    const q = X.vq.toLowerCase();
    const rows = vs.filter((v) => !q || [v.id, SCOPE[v.scope], LOOK[v.lookback], GROUP[v.pool]].join(" ").toLowerCase().includes(q))
      .sort((a, b) => (b[X.vs] ?? -1e9) - (a[X.vs] ?? -1e9));
    const ab = rep.ablation || [];
    const cfgs = (rep.configs || []).filter((c) => !X.cq || c.label.toLowerCase().includes(X.cq.toLowerCase())).sort((a, b) => b.t - a.t).slice(0, 200);
    return `<h2 style="margin:16px 0 4px">Недельный скользящий экзамен <span class="sub">${esc(rep.exam.from)} → ${esc(rep.exam.to)}, ${rep.exam.weeks} недель · ${rep.universe.assets} активов · издержки по ликвидности</span></h2>
      <div class="kv2">
        <div><span>Главный вариант (назван заранее)</span><b>${esc(SCOPE[p.scope] || "")}, ${esc(LOOK[p.lookback] || "")}, ${esc(GROUP[p.pool] || "")}</b></div>
        <div><span>Итог за экзамен</span><b class="num ${cls(p.total_pct)}">${sgn(p.total_pct, 2)}%</b><span class="num">t против нуля ${t2(p.t_cash)} · против случайного ${t2(p.t_vs_base)}</span></div>
        <div><span>Сделки</span><b class="num">${p.trades || 0}</b><span class="num">${t2(p.per_day)} в день · ${sgn(p.bp_per_trade)} bp на сделку</span></div>
        <div><span>Вердикт</span><b class="${p.confirmed ? "pos" : "neg"}">${p.confirmed ? "подтверждён" : "не подтверждён"}</b><span class="num">Holm p ${t2(p.p_holm)}</span></div>
      </div>
      <div class="toolbar" style="margin-top:10px"><input id="flVq" class="search" placeholder="Фильтр вариантов…" value="${esc(X.vq)}" autocomplete="off">
        <span class="seg" id="flVs">${[["t_cash", "по t"], ["total_pct", "по итогу"], ["trades", "по сделкам"]].map(([k, n]) => `<button data-s="${k}" class="${X.vs === k ? "on" : ""}">${n}</button>`).join("")}</span></div>
      <div class="scroll"><table><thead><tr><th>Отбор</th><th>Окно</th><th>Данные</th><th class="r">Итог %</th><th class="r">Случайный %</th><th class="r">t vs 0</th><th class="r">t vs случайного</th><th class="r">Сделок</th><th class="r">bp/сделку</th><th class="r">Просадка %</th><th class="r">Старый отбор, те же дни</th><th></th></tr></thead><tbody>
      ${rows.map((v) => `<tr class="click" data-v="${esc(v.id)}"><td>${v.primary ? "★ " : ""}${esc(SCOPE[v.scope])}</td><td>${esc(LOOK[v.lookback])}</td><td>${esc(GROUP[v.pool])}</td>
        <td class="r num ${cls(v.total_pct)}"><b>${sgn(v.total_pct, 2)}</b></td><td class="r num ${cls(v.base_pct)}">${sgn(v.base_pct, 2)}</td><td class="r num">${t2(v.t_cash)}</td><td class="r num">${t2(v.t_vs_base)}</td>
        <td class="r num">${v.trades}</td><td class="r num ${cls(v.bp_per_trade)}">${sgn(v.bp_per_trade)}</td><td class="r num">${t2(v.dd_pct)}</td>
        <td class="r num">${v.vs_old ? `${sgn(v.vs_old.new_pct, 2)} vs ${sgn(v.vs_old.old_pct, 2)} (t ${t2(v.vs_old.t_new_minus_old)})` : "—"}</td><td>${v.confirmed ? pill("подтверждён", "good") : ""}</td></tr>`).join("")}
      </tbody></table></div>
      <h2 style="margin:16px 0 4px">Что добавляет каждая группа данных <span class="sub">тот же вариант с группой и без неё, те же дни</span></h2>
      <div class="scroll"><table><thead><tr><th>Отбор</th><th>Окно</th><th>Добавлено</th><th class="r">Разница, % капитала</th><th class="r">t</th></tr></thead><tbody>
      ${ab.map((a) => `<tr><td>${esc(SCOPE[a.scope])}</td><td>${esc(LOOK[a.lookback])}</td><td>${esc(a.added)}</td><td class="r num ${cls(a.delta_pct)}">${sgn(a.delta_pct, 2)}</td><td class="r num ${Math.abs(a.t || 0) >= 2 ? cls(a.t) : ""}">${t2(a.t)}</td></tr>`).join("")}
      </tbody></table></div>
      <h2 style="margin:16px 0 4px">Все конфигурации за экзамен <span class="sub">все активы, сделки с 05.01.2026 · ${(rep.configs || []).length} конфигураций</span></h2>
      <div class="dim">${(rep.groups || []).map((g) => `${esc(g.name)}: в плюсе ${g.positive} из ${g.configs}, t ≥ 2 — ${g.t_ge_2}`).join(" · ")}</div>
      <input id="flCq" class="search" placeholder="Поиск конфигурации…" value="${esc(X.cq)}" autocomplete="off" style="margin:6px 0">
      <div class="scroll" style="max-height:420px"><table><thead><tr><th>Конфигурация</th><th>Данные</th><th class="r">Сделок</th><th class="r">Активов</th><th class="r">bp/сделку</th><th class="r">Издержки bp</th><th class="r">t</th></tr></thead><tbody>
      ${cfgs.map((c) => `<tr><td>${esc(c.label)}</td><td class="dim">${esc(GROUP[c.group])}</td><td class="r num">${c.n}</td><td class="r num">${c.assets}</td><td class="r num ${cls(c.mean)}">${sgn(c.mean)}</td><td class="r num">${t2(c.cost)}</td><td class="r num"><b>${t2(c.t)}</b></td></tr>`).join("")}
      </tbody></table></div>
      <h2 style="margin:16px 0 4px">Прогон вперёд <span class="sub">выбор на ${esc((rep.forward || {}).date || "—")} заморожен ${esc((rep.forward || {}).frozen || "—")}</span></h2>
      <div>${((rep.forward || {}).primary || []).length ? (rep.forward.primary.map((x) => `<span class="pill">${esc(x.asset.replace("USDT", ""))} · ${esc(((rep.configs || []).find((c) => c.id === x.cfg) || {}).label || x.cfg)}</span>`).join(" ")) : `<span class="dim">Главный вариант на эту неделю ничего не выбрал.</span>`}</div>`;
  }

  function bind(el, rep) {
    const vq = $("#flVq"); if (vq) vq.oninput = (e) => { X.vq = e.target.value; X.sig = ""; render(); const n = $("#flVq"); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
    const cq = $("#flCq"); if (cq) cq.oninput = (e) => { X.cq = e.target.value; X.sig = ""; render(); const n = $("#flCq"); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } };
    el.querySelectorAll("#flVs button").forEach((b) => b.onclick = () => { X.vs = b.dataset.s; X.sig = ""; render(); });
    el.querySelectorAll("tr[data-v]").forEach((tr) => tr.onclick = () => openDetail("fl-" + tr.dataset.v));
    el.querySelectorAll("button[data-open]").forEach((b) => b.onclick = () => { X.open = X.open === b.dataset.open ? null : b.dataset.open; X.sig = ""; render(); });
    el.querySelectorAll("button[data-champ]").forEach((b) => b.onclick = () => openChart(b.dataset.champ.replace("USDT", "") + "/USDT:USDT", {tf: b.dataset.tf, title: b.dataset.champ}));
  }

  // ------------------------------------------------------------------------ подробности варианта
  function curve(el, pnl, base, day0) {
    if (!el || !pnl.length) return;
    const W = el.clientWidth || 700, H = el.clientHeight || 220, L = 56, R = 10, T = 10, B = 24;
    const cum = (a) => { let s = 0; return a.map((x) => (s += x) / 100); };
    const a = cum(pnl), b = cum(base || []), ys = a.concat(b), ymin = Math.min(0, ...ys), ymax = Math.max(0, ...ys), span = (ymax - ymin) || 1;
    const Xp = (i) => L + i / Math.max(1, a.length - 1) * (W - L - R), Yp = (y) => T + (ymax - y) / span * (H - T - B);
    const path = (s) => s.map((y, i) => `${i ? "L" : "M"}${Xp(i).toFixed(1)},${Yp(y).toFixed(1)}`).join("");
    el.innerHTML = `<svg width="${W}" height="${H}"><line x1="${L}" x2="${W - R}" y1="${Yp(0)}" y2="${Yp(0)}" stroke="#383835"/>
      ${[ymin, (ymin + ymax) / 2, ymax].map((y) => `<text x="${L - 6}" y="${Yp(y) + 4}" text-anchor="end">${sgn(y, 2)}%</text>`).join("")}
      ${b.length ? `<path d="${path(b)}" fill="none" stroke="#9a9a95" stroke-width="1.2"/>` : ""}<path d="${path(a)}" fill="none" stroke="#3987e5" stroke-width="1.7"/>
      <text x="${L + 8}" y="${T + 12}" fill="#3987e5">вариант</text><text x="${L + 90}" y="${T + 12}" fill="#9a9a95">случайный выбор</text>
      <text x="${L}" y="${H - 6}">${day(day0 * 864e5)}</text><text x="${W - R}" y="${H - 6}" text-anchor="end">${day((day0 + a.length - 1) * 864e5)}</text></svg>`;
  }

  async function openDetail(id) {
    closeDrawer();
    $("#dbody").innerHTML = `<div class="empty">Загружаю…</div>`;
    $("#drawer").classList.add("open", "wide"); $("#drawer").scrollTop = 0;
    let v;
    try { v = await api(`/api/flow/detail?id=${encodeURIComponent(id)}`); } catch (e) { $("#dbody").innerHTML = `<div class="neg">Ошибка: ${esc(e.message)}</div>`; return; }
    const d = v.detail || {}, m = v.meta || {}, title = `${SCOPE[m.scope] || ""} · ${LOOK[m.lookback] || ""} · ${GROUP[m.pool] || ""}`;
    X.cur = {id, title, d};
    $("#dbody").innerHTML = `<h3>${esc(title)}</h3>
      <div class="kv2"><div><span>Итог</span><b class="num ${cls(m.total_pct)}">${sgn(m.total_pct, 2)}%</b><span class="num">t ${t2(m.t_cash)} · против случайного ${t2(m.t_vs_base)}</span></div>
        <div><span>Сделки</span><b class="num">${m.trades}</b><span class="num">${sgn(m.bp_per_trade)} bp · прибыльных ${t2(m.win)}%</span></div></div>
      <h2 style="margin:12px 0 4px">Накопленный результат <span class="sub">% капитала, позиция 1/80</span></h2><div id="flDCurve" style="height:220px"></div>
      <h2 style="margin:16px 0 4px">Сделки <span class="sub">последние ${(d.trades || []).length} · нажмите — сделка на графике</span></h2>
      <input id="flTq" class="search" placeholder="Актив…" autocomplete="off"><div class="scroll" style="max-height:420px" id="flTrWrap"></div>`;
    curve($("#flDCurve"), d.curve || [], d.base || [], d.day0);
    const draw = (q) => {
      const rows = [];
      for (let i = (d.trades || []).length - 1; i >= 0 && rows.length < 400; i--) {
        const t = d.trades[i], a = String(d.pairs[t[3]] || "").replace("USDT", "");
        if (q && !a.includes(q)) continue;
        rows.push(`<tr class="click" data-i="${i}"><td class="num">${when(t[0])}</td><td><b>${esc(a)}</b> ${pill(t[2] > 0 ? "лонг" : "шорт", t[2] > 0 ? "good" : "crit")}</td>
          <td class="dim">${esc((d.configs || {})[String(t[4])] || "")}</td><td class="r num">${t[5]} → ${t[6]}</td><td class="num">${when(t[1])}</td><td class="r num">${sgn(-t[8])}</td><td class="r num ${cls(t[7])}"><b>${sgn(t[7])}</b></td></tr>`);
      }
      $("#flTrWrap").innerHTML = `<table><thead><tr><th>Вход</th><th>Актив</th><th></th><th class="r">Цена входа → выхода</th><th>Выход</th><th class="r">Издержки bp</th><th class="r">Итог bp</th></tr></thead><tbody>${rows.join("")}</tbody></table>`;
      $("#flTrWrap").querySelectorAll("tr[data-i]").forEach((tr) => tr.onclick = () => { const t = d.trades[+tr.dataset.i]; chartOf(String(d.pairs[t[3]]).replace("USDT", "") + "/USDT:USDT", t); });
    };
    $("#flTq").oninput = (e) => draw(e.target.value.trim().toUpperCase());
    draw("");
  }

  function chartOf(pairName, t) {
    const c = X.cur;
    openChart(pairName, {tf: "1h", sid: c.id, noBt: true, title: c.title, focus: t ? {t0: t[0], t1: t[1]} : null,
      sub: t ? `Сделка ${t[2] > 0 ? "лонг" : "шорт"} ${when(t[0])} → ${when(t[1])} · итог ${sgn(t[7])} bp` : "",
      below: `<div style="margin-top:12px"><button class="btn" id="flBack">← назад</button></div>`});
    const b = $("#flBack"); if (b) b.onclick = () => openDetail(c.id);
  }

  window.Flow = {load, render, openDetail};
})();

"use strict";
// «Стабильность по кварталам» на вкладке «Демо» (владелец, 13.12.2026: «показательными результатами является общая
// хорошая доходность и стабильность + конкретно доходность и стабильность за последний год и последние 3 месяца, а также
// разбиение всей истории на промежутки по 3 месяца»). Только просмотр: ничего здесь не торгует. Данные —
// research/stability/scorecard.json прямо из репозитория (обновляет stability-scorecard.yml без перезапуска бота).
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/stability/scorecard.json";
  const POOL = RAW.replace("scorecard.json", "pool.json");
  // Машина времени правил отбора (research/selection/test.py после stability-pool.yml): какое правило выбора по прошлым
  // кварталам зарабатывало в следующем квартале.
  const SEL = RAW.replace("stability/scorecard.json", "selection/result.json");
  const X = {d: null, pool: null, sel: null, err: "", at: 0, sig: "", open: new Set(), retired: false, reserve: false, select: false};
  const f1 = (v) => v == null || isNaN(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 1, minimumFractionDigits: 1}) + " %";
  const p1 = (v) => v == null || isNaN(v) ? "—" : Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 1, minimumFractionDigits: 1}) + " %";
  const n2 = (v) => v == null ? "—" : (+v).toLocaleString("ru-RU", {maximumFractionDigits: 2});
  const sg = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";
  const dm = (s) => s ? `${s.slice(8, 10)}.${s.slice(5, 7)}.${s.slice(2, 4)}` : "";
  const DOT = {green: "good", yellow: "warn", red: "crit"};

  async function load(force) {
    if (!force && S.tab !== "overview") return;
    if (!force && Date.now() - X.at < 10 * 60e3 && X.d) return render();
    X.at = Date.now();
    try {
      const t = "?t=" + Math.floor(Date.now() / 600000);
      const [r, q, s] = await Promise.all([fetch(RAW + t, {cache: "no-store"}), fetch(POOL + t, {cache: "no-store"}).catch(() => null),
        fetch(SEL + t, {cache: "no-store"}).catch(() => null)]);
      X.d = r.ok ? await r.json() : null; X.err = r.ok ? "" : "нет данных";
      X.pool = q && q.ok ? await q.json().catch(() => null) : null;
      X.sel = s && s.ok ? await s.json().catch(() => null) : null;
    } catch (e) { X.err = e.message; }
    X.sig = "";
    render();
  }

  // Полоса кварталов: одна клетка на 3 месяца, цвет — знак доходности, подсказка — даты, просадка, рынок.
  function strip(blocks, small, labels) {
    const max = Math.max(5, ...blocks.map((b) => Math.abs(b.ret || 0)));
    return `<div class="st-strip${small ? " sm" : ""}${labels ? " lb" : ""}">${blocks.map((b) => {
      const a = Math.min(1, Math.abs(b.ret || 0) / max), bg = b.ret > 0 ? `rgba(10,172,35,${.18 + .6 * a})` : b.ret < 0 ? `rgba(220,60,61,${.18 + .6 * a})` : "var(--surface-3)";
      const t = `${dm(b.from)}–${dm(b.to)}${b.partial ? " (неполный)" : ""}: ${f1(b.ret)}, просадка ${p1(b.dd)}, сделок ${b.n}; BTC ${f1(b.btc)} — ${b.regime}`;
      return `<i style="background:${bg}" title="${esc(t)}">${small ? "" : f1(b.ret).replace(" %", "")}${labels ? `<small>${b.from.slice(5, 7)}.${b.from.slice(2, 4)}</small>` : ""}</i>`;
    }).join("")}</div>`;
  }
  function spark(curve) {
    if (!curve || curve.length < 3) return "";
    const ys = curve.map((c) => Math.log(Math.max(c[1], 1e-6))), lo = Math.min(...ys), hi = Math.max(...ys), w = 120, h = 28;
    const pts = ys.map((y, i) => `${(i / (ys.length - 1) * w).toFixed(1)},${(h - 2 - (hi > lo ? (y - lo) / (hi - lo) : .5) * (h - 4)).toFixed(1)}`).join(" ");
    const up = curve.at(-1)[1] >= curve[0][1];
    return `<svg class="st-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><polyline points="${pts}" fill="none" stroke="var(--${up ? "pos" : "neg"})" stroke-width="1.5"/></svg>`;
  }
  // Рецепт Atlas (45-минутные свечи): почасовой прогон карты его не считает, строка — экзамен Atlas на всей истории
  // (research/atlas/exam.json), вердикт — по тому же правилу, что у остальных.
  function atlasNote(s) {
    const passed = s.atlas_verdict && s.atlas_verdict.level === "green";
    return `<div class="dim">Считал движок Atlas ${esc(s.engine || "")} на всей истории Bybit (экзамен по ${dm(s.exam_end)}): 45-минутные свечи, комиссии, проскальзывание и фандинг;
      каждый квартал — отдельный прогон. История с ${dm(s.first)} (${n2(s.full.years)} г.) · прибыль/убыток ${n2(s.full.pf)} · сделок ${s.full.n} ·
      издержки ×2: вся история ${f1(s.stress2?.full?.ret)}. Экзамен Atlas (те же пороги, только «прошёл / не прошёл»): ${passed ? "прошёл" : "не прошёл"}.
      В портфель выше не входит.</div>`;
  }
  function details(s) {
    const reg = Object.entries(s.regimes || {}).map(([k, v]) => `${esc(k)}: ${v.n} сделок, в среднем ${f1(v.avg)}, прибыль/убыток ${n2(v.pf)}`).join(" · ");
    return `<tr class="st-det"><td colspan="6">
      ${s.verdict.why.length ? `<div><b>Почему ${esc(s.verdict.text)}:</b> ${s.verdict.why.map(esc).join("; ")}.</div>` : ""}
      ${s.source === "atlas" ? atlasNote(s) : `<div class="dim">История с ${dm(s.first)} (${n2(s.full.years)} г.) · прибыль/убыток ${n2(s.full.pf)} · сделок ${s.full.n} · ровность роста ${n2(s.full.r2)} · стоп в среднем в ${n2(s.medianStop)} % от входа, при 7x дальше ликвидации у ${n2(s.stopBeyondLiq7)} % входов ·
        издержки ×2: вся история ${f1(s.stress2.full?.ret)}, год ${f1(s.stress2.year?.ret)} · параметры ${esc(JSON.stringify(s.params))} · выходы ${esc(JSON.stringify(s.exits))}</div>`}
      ${reg ? `<div class="dim">Рынок за 30 дней до входа (BTC) — ${reg}</div>` : ""}
      <table class="st-q"><thead><tr><th>Квартал</th><th class="r">Стратегия</th><th class="r">Просадка</th><th class="r">Сделок</th><th class="r">Монета</th><th class="r">BTC</th><th>Рынок</th></tr></thead><tbody>
      ${s.blocks.slice().reverse().map((b) => `<tr><td>${dm(b.from)}–${dm(b.to)}${b.partial ? " <span class='dim'>(неполный)</span>" : ""}</td><td class="r num ${sg(b.ret)}">${f1(b.ret)}</td>
        <td class="r num">${p1(b.dd)}</td><td class="r num">${b.n}</td><td class="r num ${sg(b.coin)}">${f1(b.coin)}</td><td class="r num ${sg(b.btc)}">${f1(b.btc)}</td><td>${esc(b.regime)}</td></tr>`).join("")}
      </tbody></table></td></tr>`;
  }
  function rows(list) {
    return list.map((s) => {
      const k = s.coin + s.id, open = X.open.has(k), f = s.full, y = s.year, q = s.q;
      return `<tr class="st-row" data-k="${esc(k)}"><td><span class="pill ${DOT[s.verdict.level]}">${esc(s.verdict.text)}</span>
          <b>${esc(s.coin)}</b> ${s.source === "atlas" ? pill("Atlas", "blue") + " " : ""}<span class="dim">${esc(s.timeframe)} · ${esc(s.name)}</span></td>
        <td class="r num" data-v="${f.cagr}"><b class="${sg(f.cagr)}">${f1(f.cagr)}</b><br><span class="dim">в год · просадка ${p1(f.dd)}</span></td>
        <td data-v="${f.positiveShare ?? ""}">${strip(s.blocks)}<span class="dim">в плюсе ${f.positiveBlocks} из ${f.blocks}</span> ${spark(s.curve)}</td>
        <td class="r num" data-v="${y?.ret ?? ""}"><b class="${sg(y?.ret)}">${f1(y?.ret)}</b><br><span class="dim">просадка ${p1(y?.dd)} · ${y?.n ?? 0} сд.</span></td>
        <td class="r num" data-v="${q?.ret ?? ""}"><b class="${sg(q?.ret)}">${f1(q?.ret)}</b><br><span class="dim">${q?.n ?? 0} сд.</span></td>
        <td class="r"><span class="dim">${open ? "▲" : "▼"}</span></td></tr>${open ? details(s) : ""}`;
    }).join("");
  }
  // Резерв: лучший рецепт архива на каждом активе по тем же критериям (research/stability/pool.json, stability-pool.yml).
  function reserve(pl) {
    if (!pl || !pl.best_per_asset) return "";
    const list = pl.best_per_asset.slice(0, 25);
    return `<button type="button" class="btn" id="stReserve">${X.reserve ? "Скрыть" : "Показать"} резерв архива (${pl.candidates} кандидатов из ${pl.recipes} рецептов)</button>
      ${X.reserve ? `<div class="dim st-alt">Каждый рецепт, когда-либо сохранённый лабораториями, проверен по тем же критериям: 🟢 + плюс при издержках ×2 за всю историю и за год, ≥ 30 сделок.
        Лучший на каждом активе. Это сортировка по той же истории, а не доказательство: подтвердить может только запись вперёд, допуск — только словом владельца. Данные по ${dm(pl.end)}.</div>
      <div class="scroll st-wrap"><table><thead><tr><th>Актив</th><th>Стратегия</th><th class="r">Кварталов в плюсе</th><th class="r">Вся история</th><th class="r">Последний год</th><th class="r">3 месяца</th><th class="r">Издержки ×2, год</th></tr></thead><tbody>
      ${list.map((r) => `<tr><td><b>${esc(r.coin)}</b> ${r.in_roster ? pill("в составе", "good") : ""}</td><td><span class="dim">${esc(r.timeframe)} · ${esc(r.strategy)} ${esc(JSON.stringify(r.params))}</span></td>
        <td class="r num">${r.full.positiveBlocks} из ${r.full.blocks}</td><td class="r num"><b class="${sg(r.full.cagr)}">${f1(r.full.cagr)}</b> <span class="dim">в год · ${p1(r.full.dd)}</span></td>
        <td class="r num"><span class="${sg(r.year?.ret)}">${f1(r.year?.ret)}</span> <span class="dim">${r.year?.n ?? 0} сд.</span></td><td class="r num ${sg(r.q?.ret)}">${f1(r.q?.ret)}</td>
        <td class="r num ${sg(r.stress2?.year?.ret)}">${f1(r.stress2?.year?.ret)}</td></tr>`).join("")}</tbody></table></div>` : ""}`;
  }
  // Какой способ отбора зарабатывает после выбора: на каждой границе квартала правило выбирает рецепты только по прошлому,
  // считается следующий квартал. Подписи правил — как в research/selection/test.py.
  const RULES = [["year", "Лучшие за последний год", "доходность за 4 квартала на худшую просадку"],
    ["year_all4", "Последний год, все 4 квартала в плюсе", "по доходности за год"],
    ["whole", "Вся история", "≥ 70 % кварталов в плюсе (не меньше 6), затем доходность на просадку"],
    ["blend", "Смесь", "последний год весь в плюсе и раньше ≥ 60 % кварталов в плюсе"],
    ["all", "Все подряд", "без отбора — то, что даёт выбор вслепую"]];
  function selection(sl) {
    if (!sl || !sl.summary) return "";
    const btn = `<button type="button" class="btn" id="stSelect">${X.select ? "Скрыть" : "Показать"} проверку правил отбора (машина времени по ${sl.recipes} рецептам архива)</button>`;
    if (!X.select) return btn;
    const dates = (sl.dates || []).slice(4);
    const cells = (rule) => {
      const by = {}; for (const x of (sl.by_boundary || {})[rule] || []) by[x.T] = x;
      const max = Math.max(5, ...dates.map((t) => Math.abs(by[t]?.next || 0)));
      return `<div class="st-strip sm">${dates.map((t) => {
        const x = by[t];
        if (!x) return `<i title="${esc(dm(t) + ": правилу не хватило истории")}"></i>`;
        const a = Math.min(1, Math.abs(x.next) / max), bg = x.next > 0 ? `rgba(10,172,35,${.18 + .6 * a})` : x.next < 0 ? `rgba(220,60,61,${.18 + .6 * a})` : "var(--surface-3)";
        return `<i style="background:${bg}" title="${esc(`выбор ${dm(t)} → следующий квартал ${f1(x.next)}, в плюсе ${Math.round(x.positive)} % выбранных, медиана ${f1(x.median)}, выбрано ${x.picked}${x.next2 != null ? `; два квартала ${f1(x.next2)}` : ""}`)}"></i>`;
      }).join("")}</div>`;
    };
    return `${btn}<div class="dim st-alt">На каждой границе квартала каждое правило выбирает ${sl.picks} рецептов (не больше ${sl.per_coin} на монету), глядя только на кварталы до неё;
        считается, сколько выбранные заработали в следующем квартале (без плеча, весь кошелёк на рецепт). Границы ${dm(dates[0])} — ${dm(dates.at(-1))}.</div>
      <div class="scroll st-wrap"><table><thead><tr><th>Правило</th><th class="r">Следующий квартал в среднем</th><th class="r">На общих границах</th><th class="r">Выбранных в плюсе</th>
        <th class="r">Лучше, чем «все подряд»</th><th class="r">Если каждый квартал выбирать заново</th><th>По границам (старые → новые)</th></tr></thead><tbody>
      ${RULES.filter(([k]) => sl.summary[k]).map(([k, t, how]) => { const s = sl.summary[k]; return `<tr><td><b>${esc(t)}</b><br><span class="dim">${esc(how)}</span></td>
        <td class="r num"><b class="${sg(s.avg_next)}">${f1(s.avg_next)}</b><br><span class="dim">границ ${s.boundaries}</span></td>
        <td class="r num ${sg(s.common_avg_next)}">${f1(s.common_avg_next)}<br><span class="dim">${s.common_boundaries} общих</span></td>
        <td class="r num">${Math.round(s.avg_positive)} %</td><td class="r num">${k === "all" ? "—" : `${s.beats_all} из ${s.boundaries}`}</td>
        <td class="r num ${sg(s.rotating)}">${f1(s.rotating)}</td><td>${cells(k)}</td></tr>`; }).join("")}</tbody></table></div>
      <div class="dim st-alt">Оговорка, записанная до прогона: рецепты архива найдены поисками, которые видели большую часть этой истории, поэтому уровни завышены у всех правил;
        смысл — в сравнении правил между собой. Подтвердить может только запись вперёд («Тень»), допуск — только словом владельца.</div>`;
  }
  function body(d) {
    const atl = d.atlas || [], all = d.strategies.concat(atl);
    const p = d.portfolio?.live, act = all.filter((s) => s.role === "active"), ret = all.filter((s) => s.role !== "active");
    const off = atl.filter((s) => s.role === "active").map((s) => s.coin);
    const box = (t, w, extra) => `<div><span>${t}</span><b class="${sg(w?.ret)}">${f1(w?.ret)}</b><span class="num">${extra || ""}просадка ${p1(w?.dd)}</span></div>`;
    const alt = (k, t) => { const v = d.portfolio?.[k]?.fresh; return v ? `<span>${t}: год ${f1(v.year.ret)} (просадка ${p1(v.year.dd)}), 3 мес. ${f1(v.q.ret)}, кварталов в плюсе ${v.positiveBlocks} из ${v.wholeBlocks}, ликвидаций ${v.liqs}</span>` : ""; };
    const cnt = (lv) => act.filter((s) => s.verdict.level === lv).length;
    // Стратегии, которые этот прогон не посчитал (история не скачалась): заметно, а не только мелко внизу. Роль в ошибке
    // пишет scorecard.js; в старых данных её нет — тогда показываются все.
    const lost = [...new Set((d.errors || []).filter((e) => e.id && (!e.role || e.role === "active")).map((e) => e.pair.split("/")[0]))];
    return `${lost.length ? `<div class="st-warn">${pill("не посчитаны", "crit")} В этом прогоне нет ${esc(lost.join(", "))}: история с биржи не скачалась
        (подробности — внизу карточки). Их нет ни в портфеле, ни в таблице до следующего пересчёта (раз в неделю и при смене состава).</div>` : ""}
      <div class="dim st-note">Точные рецепты, свечи и фандинг Bybit по ${dm(d.end)}, исполнение по часу, все издержки. Стратегия — одна на своей монете, весь кошелёк, без плеча;
        портфель — как на демо (общий кошелёк, 1/${p?.shares ?? 10} на вход, ${p?.leverage ?? 7}x, ликвидация всегда дальше стопа). Кварталы — по 3 месяца от последнего полного дня; рынок квартала — движение BTC
        (больше +10 % — рост, меньше −10 % — падение, иначе боковик). Наведите на клетку квартала, нажмите на строку — подробности.</div>
      ${p && p.fresh ? `<h3 class="st-h">Портфель демо: ${esc(p.strategies.join(", "))}</h3>
      <div class="dim st-note">Год, 3 месяца и каждый квартал — отдельный прогон с депозита ${Math.round(p.fresh.capital).toLocaleString("ru-RU")} USDT, как если бы компания стартовала в начале периода.
        ${off.length ? `Без ${esc(off.join(", "))}: рецепт Atlas на 45-минутных свечах этот прогон по часам не считает (его история — в таблице ниже, по экзамену Atlas), его доля 1/${p.shares} здесь не используется.` : ""}</div>
      <div class="kv2">${box("Последний год", p.fresh.year, `ликвидаций ${p.fresh.year.liqs} · `)}${box("Последние 3 месяца", p.fresh.q, `ликвидаций ${p.fresh.q.liqs} · `)}
        <div><span>Кварталов в плюсе</span><b>${p.fresh.positiveBlocks} из ${p.fresh.wholeBlocks}</b><span class="num">худший ${f1(p.fresh.worstBlock)} · ликвидаций ${p.fresh.liqs}</span></div>
        <div><span>Вся история подряд с ${dm(p.full.from)}</span><b class="${sg(p.full.cagr)}">${f1(p.full.cagr)} в год</b><span class="num">просадка ${p1(p.full.dd)} · ликвидаций ${p.liqs}</span></div></div>
      ${strip(p.fresh.blocks, false, true)}<div class="dim st-alt">${alt("live_stress2", "Издержки ×2")}${alt("even_shares", `Доля 1/${p.strategies.length} вместо 1/${p.shares}`)}${alt("live_1x", "Без плеча")}${alt("plain7x", "Как было до 13.12 (7x без защиты от ликвидации)")}</div>` : ""}
      <h3 class="st-h">Стратегии в торговле <span class="sub">🟢 ${cnt("green")} · 🟡 ${cnt("yellow")} · 🔴 ${cnt("red")}</span></h3>
      <div class="scroll st-wrap" id="stTable"><table><thead><tr><th>Стратегия</th><th class="r">Вся история</th><th>Кварталы (старые → новые)</th><th class="r">Последний год</th><th class="r">3 месяца</th><th class="nosort"></th></tr></thead>
        <tbody>${rows(act)}</tbody></table></div>
      ${ret.length ? `<button type="button" class="btn" id="stRetired">${X.retired ? "Скрыть" : "Показать"} снятые с новых входов (${ret.length})</button>
        ${X.retired ? `<div class="scroll st-wrap" id="stTableR"><table><thead><tr><th>Стратегия</th><th class="r">Вся история</th><th>Кварталы</th><th class="r">Последний год</th><th class="r">3 месяца</th><th class="nosort"></th></tr></thead><tbody>${rows(ret)}</tbody></table></div>` : ""}` : ""}
      ${reserve(X.pool)} ${selection(X.sel)}
      <div class="dim st-alt">Правило: 🟢 стабильная — за всю историю прибыль ≥ ${n2(d.rule.fullPF)} убытков, в плюсе ≥ ${d.rule.positiveShare} % кварталов, просадка ≤ ${d.rule.maxDD ?? 35} %, худший квартал не хуже ${d.rule.worstBlock ?? -15} %, последний год в плюсе, последние 3 месяца не в минусе, история ≥ 1,5 лет;
        🔴 слабая — вся история или последний год в минусе, либо в плюсе меньше половины кварталов; иначе 🟡. Прогон ${esc(d.run_id || "—")}.
        ${d.errors?.length ? "Не посчитано: " + d.errors.map((e) => esc(e.pair.replace("/USDT:USDT", "") + " — " + e.error)).join("; ") : ""}</div>`;
  }
  function render() {
    const el = $("#stab");
    if (!el) return;
    const sig = JSON.stringify([X.d && X.d.run_id, X.d && X.d.generated, X.pool && X.pool.recipes, X.sel && X.sel.summary, X.err, [...X.open], X.retired, X.reserve, X.select]);
    if (sig === X.sig) return;
    X.sig = sig;
    el.innerHTML = X.d && X.d.strategies ? body(X.d) : `<div class="empty">${X.err ? "Карта стабильности ещё не опубликована" : "Загрузка…"}</div>`;
    const sub = $("#stabSub"); if (sub && X.d) sub.textContent = `данные по ${dm(X.d.end)}`;
  }
  function mount() {
    if ($("#stab")) return;
    const after = $("#demoNow")?.closest("section");
    if (!after) return;
    after.insertAdjacentHTML("afterend", `<section class="card c12" data-tab="overview">
      <h2>Стабильность по кварталам <span class="sub" id="stabSub">вся история · последний год · последние 3 месяца</span></h2>
      <div id="stab"><div class="empty">Загрузка…</div></div></section>`);
    const css = document.createElement("style");
    css.textContent = `.st-strip{display:flex;gap:2px;margin:4px 0 2px;flex-wrap:nowrap;overflow-x:auto}.st-strip.lb i{height:34px;line-height:15px;padding-top:2px}
      .st-strip small{display:block;font-size:9px;color:var(--muted)}.st-strip i{flex:1 1 0;min-width:30px;height:22px;border-radius:4px;font-style:normal;font-size:10.5px;
      line-height:22px;text-align:center;color:var(--text);font-variant-numeric:tabular-nums;cursor:default}.st-strip.sm i{height:10px;min-width:8px}
      .st-wrap{max-height:none}.st-wrap td{vertical-align:top}.st-row{cursor:pointer}.st-spark{width:120px;height:28px;display:block;margin-top:2px}
      .st-det td{background:var(--surface-2);font-size:12.5px;line-height:1.5}.st-q{margin-top:6px}.st-h{margin:14px 0 4px;font-size:14px}
      .st-note,.st-alt{font-size:12px;line-height:1.5;margin:6px 0}.st-alt span{display:block}.st-warn{font-size:12.5px;line-height:1.5;margin:4px 0 8px}`;
    document.head.appendChild(css);
    document.addEventListener("click", (e) => {
      if (e.target.closest("#stRetired")) { X.retired = !X.retired; X.sig = ""; render(); return; }
      if (e.target.closest("#stReserve")) { X.reserve = !X.reserve; X.sig = ""; render(); return; }
      if (e.target.closest("#stSelect")) { X.select = !X.select; X.sig = ""; render(); return; }
      const tr = e.target.closest(".st-row");
      if (!tr || !tr.closest("#stab")) return;
      const k = tr.dataset.k; X.open.has(k) ? X.open.delete(k) : X.open.add(k); X.sig = ""; render();
    });
    X.sig = "";
    load(true).catch(() => {});
  }
  setInterval(() => { mount(); load(false).catch(() => {}); }, 3000);
})();

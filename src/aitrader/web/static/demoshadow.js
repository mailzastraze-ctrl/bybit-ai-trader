"use strict";
// «Демо против тени» по стратегиям (владелец, 24.12.2026). Только просмотр: сделки Demo (/api/trades) и записанные
// виртуальные сделки той же стратегии (research/shadow-book/state.json, группа C) за общий период. Ничего не торгует.
(() => {
  const UNIT = {m: 60e3, h: 3600e3, d: 86400e3};
  const tfMs = (tf) => (parseInt(tf, 10) || 1) * (UNIT[String(tf).slice(-1)] || UNIT.h);
  const ms = (v) => {
    if (typeof v === "number") return v;
    const s = String(v || "").replace(" ", "T");
    return Date.parse(/(Z|[+-]\d\d:?\d\d)$/.test(s) ? s : s + "Z");
  };
  const sum = (a) => a.length ? a.reduce((x, y) => x + y, 0) : null;

  // st – запись тени, tr – ответ /api/trades. Пара «демо ↔ тень»: та же сторона, вход не дальше одной свечи стратегии.
  function compare(st, tr) {
    const end = ms(st?.end), since = ms(tr?.system_since) || 0;
    const move = (t) => t.open_rate && t.close_rate ? (t.is_short ? -1 : 1) * (t.close_rate / t.open_rate - 1) * 100 : null;
    const demo = [...(tr?.closed || []).map((t) => ({id: t.sleeve_id, pair: t.pair, t: ms(t.open_date), side: t.is_short ? -1 : 1, ret: move(t), open: false})),
      ...(tr?.open || []).map((t) => ({id: t.enter_tag, pair: t.pair, t: ms(t.open_date), side: t.is_short ? -1 : 1, ret: null, open: true}))];
    return (st?.strategies || []).filter((r) => r.group === "C").map((r) => {
      const from = Math.max(ms(r.frozen) || 0, since), tol = Math.max(tfMs(r.timeframe), 45 * 60e3);
      const inside = (t) => t >= from && !(t > end);
      const d = demo.filter((x) => x.id === r.id && x.pair === r.pair && inside(x.t)).sort((a, b) => a.t - b.t);
      const s = (r.trades || []).map((x) => ({t: x[0], side: x[2] > 0 ? 1 : -1, ret: x[4] === "end" ? null : x[3], open: x[4] === "end"}))
        .filter((x) => inside(x.t)).sort((a, b) => a.t - b.t);
      const used = new Set();
      const signals = d.map((x) => {
        let best = -1;
        s.forEach((y, i) => {
          if (!used.has(i) && y.side === x.side && Math.abs(y.t - x.t) <= tol && (best < 0 || Math.abs(y.t - x.t) < Math.abs(s[best].t - x.t))) best = i;
        });
        if (best >= 0) used.add(best);
        return {t: x.t, side: x.side, demo: x, shadow: best >= 0 ? s[best] : null};
      });
      s.forEach((y, i) => { if (!used.has(i)) signals.push({t: y.t, side: y.side, demo: null, shadow: y}); });
      signals.sort((a, b) => b.t - a.t);
      const both = signals.filter((x) => x.demo && x.shadow);
      const closed = both.filter((x) => x.demo.ret != null && x.shadow.ret != null);
      return {id: r.id, pair: r.pair, coin: r.coin || String(r.pair).split("/")[0], strategy: r.strategy, timeframe: r.timeframe, from,
        demoN: d.length, shadowN: s.length, matched: both.length, onlyDemo: d.length - both.length, onlyShadow: s.length - both.length,
        closed: closed.length, demoRet: sum(closed.map((x) => x.demo.ret)), shadowRet: sum(closed.map((x) => x.shadow.ret)), signals};
    }).sort((a, b) => (b.onlyDemo + b.onlyShadow) - (a.onlyDemo + a.onlyShadow) || a.coin.localeCompare(b.coin));
  }
  window.DemoShadow = {compare};
  if (typeof document === "undefined") return;

  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/shadow-book/state.json";
  let doc = null, failed = false, busy = false, at = 0;
  const pct = (v) => v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toLocaleString("ru-RU", {maximumFractionDigits: 2}) + " %";
  const day = (t) => new Date(t).toLocaleString("ru-RU", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
  const one = (x) => !x ? "нет сделки" : x.open ? "открыта" : pct(x.ret);

  function draw() {
    const el = $("#demoShadow");
    if (!el) return;
    if (!doc) { el.innerHTML = `<p class="mobile-muted">${failed ? "Сравнение недоступно: нет данных демо или тени." : "Загрузка…"}</p>`; return; }
    const open = new Set([...el.querySelectorAll("details[open]")].map((x) => x.dataset.key));
    el.innerHTML = `<p class="mobile-muted">${failed ? "Ошибка обновления, показана прошлая запись. " : ""}Период у каждой стратегии: с начала её тени по ${esc(day(doc.end))}.
      Пара: та же сторона и вход не дальше одной свечи (минимум 45 минут). Результат пар: сумма движения цены без плеча по закрытым парам;
      в демо до комиссий, в тени после издержек, поэтому небольшая разница нормальна. Причину расхождения таблица не определяет: смотрите сверку сигналов и аудит сделок.</p>` +
      doc.rows.map((r) => `<details class="audit-row" data-key="${esc(r.id)}" ${open.has(r.id) ? "open" : ""}><summary><span><b>${esc(r.coin)}</b> · ${esc(window.UI?.method(r.id, r.strategy) || r.strategy)} ${esc(r.timeframe)}
        <small>демо ${r.demoN} · тень ${r.shadowN} · совпало ${r.matched}${r.onlyDemo ? ` · только демо ${r.onlyDemo}` : ""}${r.onlyShadow ? ` · только тень ${r.onlyShadow}` : ""}</small></span>
        <strong>${r.closed ? `${pct(r.demoRet)} / ${pct(r.shadowRet)}` : "—"}</strong></summary>
        ${r.signals.length ? r.signals.map((x) => `<p class="mobile-muted">${esc(day(x.t))} · ${x.side > 0 ? "лонг" : "шорт"} · демо: ${esc(one(x.demo))} · тень: ${esc(one(x.shadow))}</p>`).join("")
          : '<p class="mobile-muted">За период сделок не было.</p>'}</details>`).join("");
  }
  async function load() {
    if (busy || document.hidden || Date.now() - at < (failed ? 60e3 : 5 * 60e3)) return;
    busy = true; at = Date.now();
    try {
      const [st, tr] = await Promise.all([fetch(RAW + "?t=" + Math.floor(at / 600000), {cache: "no-store"}).then((r) => r.ok ? r.json() : null), api("/api/trades?limit=1000")]);
      if (!st?.strategies || !tr?.closed) throw new Error("no data");
      doc = {end: ms(st.end), rows: compare(st, tr)};
      failed = false;
    } catch (e) { failed = true; }
    busy = false;
    draw();
  }
  if ($("#demoShadow")) { load(); setInterval(load, 60e3); document.addEventListener("visibilitychange", load); }
})();

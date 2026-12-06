"use strict";
// Доходность системы по часам (владелец, 06.12: «почему он не сложный с почасовыми изменениями и скачками, чтобы
// видеть полностью объективно доходно-просадочные показатели»). Раньше было по точке на закрытие сделки и прямая
// между ними — провал открытой позиции между закрытиями не было видно. Теперь: каждый час (или 15 минут) — закрытые
// сделки + открытые позиции по цене закрытия свечи; полоса — насколько глубже результат уходил внутри часа;
// под графиком — изменение за каждый шаг и просадка от пика. Данные: /api/system/curve (web/syscurve.py).
(() => {
  const RANGES = [["24 ч", 24], ["7 дней", 168], ["30 дней", 720], ["Всё", 0]];
  const STEPS = [["1 час", "1h"], ["15 мин", "15m"]];
  const STEP_WORD = {"1h": ["час", "часа", "часов", "за час", "внутри часа"], "15m": ["15 мин", "15 мин", "15 мин", "за 15 минут", "внутри 15 минут"]};
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const nf = (v, d = 2) => (+v).toLocaleString("ru-RU", {minimumFractionDigits: d, maximumFractionDigits: d});
  const money = (v, d = 2, sign = true) => v == null || !isFinite(v) ? "—" :
    (v < 0 ? "−" : sign && v > 0 ? "+" : "") + nf(Math.abs(v), d) + " $";
  const pct = (v, d = 2) => v == null || !isFinite(v) ? "—" : (v < 0 ? "−" : v > 0 ? "+" : "") + nf(Math.abs(v * 100), d) + "%";
  const cls = (v) => v > 0.005 ? "pos" : v < -0.005 ? "neg" : "";
  const plural = (n, a, b, c) => { const m = Math.abs(n) % 100, k = m % 10; return m > 10 && m < 20 ? c : k === 1 ? a : k >= 2 && k <= 4 ? b : c; };
  const hours = (ms) => { const h = Math.round(ms / 36e5); if (h < 1) return `${Math.max(1, Math.round(ms / 6e4))} мин`;
    if (h < 48) return `${h} ${plural(h, "час", "часа", "часов")}`; const d = Math.floor(h / 24), r = h % 24;
    return `${d} ${plural(d, "день", "дня", "дней")}${r ? ` ${r} ч` : ""}`; };
  const when = (t, o = {}) => new Date(t).toLocaleString("ru-RU", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", ...o});
  const REASON = {stop_loss: "стоп", stoploss_on_exchange: "стоп на бирже", managed_stop: "защитный стоп", take_profit: "тейк-профит",
    exit_signal: "сигнал выхода", time_exit: "по времени", custom_exit: "фиксация прибыли", force_exit: "закрыта по команде",
    emergency_exit: "аварийный выход", trailing_stop_loss: "трейлинг-стоп", roi: "тейк-профит", liquidation: "ликвидация"};
  const col = (name, fb) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fb;

  const st = {range: 168, tf: "1h", data: {}, err: null, el: null, zoom: null, drag: null, timer: null, ro: null, tableOpen: false};

  // ---------------------------------------------------------------- данные
  async function load(force) {
    const tf = st.tf;
    if (!force && st.data[tf] && Date.now() - st.data[tf].at < 55e3) return render();
    try {
      const r = await fetch(`/api/system/curve?tf=${tf}`, {cache: "no-store"});
      if (!r.ok) throw new Error(`сервер ответил ${r.status}`);
      st.data[tf] = {at: Date.now(), d: await r.json()}; st.err = null;
    } catch (e) { st.err = e.message || String(e); }
    render();
  }

  function view() {
    const d = st.data[st.tf]?.d;
    if (!d) return null;
    const all = d.points.map((p) => ({t: p[0], v: p[1], real: p[2], open: p[3], worst: Math.min(p[4], p[1]), n: p[5]}));
    if (!all.length) return {d, pts: [], all};
    const end = all.at(-1).t;
    let from = st.zoom ? st.zoom[0] : st.range ? end - st.range * 36e5 : all[0].t;
    const to = st.zoom ? st.zoom[1] : end;
    let i0 = all.findIndex((p) => p.t >= from); if (i0 < 0) i0 = all.length - 1;
    const prev = i0 > 0 ? all[i0 - 1] : null;      // the step before the window: the change starts from it
    const pts = all.slice(i0).filter((p) => p.t <= to);
    from = Math.max(from, all[0].t);
    return {d, all, pts, prev, from: pts[0]?.t ?? from, to: pts.at(-1)?.t ?? to};
  }

  function stats(v) {
    const {pts, prev, d} = v, base = d.base;
    if (!pts.length) return null;
    const ref = prev || {v: pts[0].v, real: pts[0].real, t: pts[0].t};
    let peak = ref.v, peakT = ref.t, peakReal = ref.real, maxDD = 0, maxDDpct = 0, maxDDt = null, maxIn = 0, maxInT = null, closedDD = 0;
    let uwFrom = null, uwLong = 0, uwLongFrom = null, last = ref;
    const steps = [], days = new Map();
    for (const p of pts) {
      steps.push({t: p.t, d: p.v - last.v}); last = p;
      if (p.v >= peak - 0.005) { if (uwFrom != null && p.t - uwFrom > uwLong) { uwLong = p.t - uwFrom; uwLongFrom = uwFrom; } uwFrom = null; peak = Math.max(peak, p.v); peakT = p.t; }
      else if (uwFrom == null) uwFrom = peakT;
      const dd = peak - p.v, din = peak - p.worst;
      if (dd > maxDD) { maxDD = dd; maxDDt = p.t; maxDDpct = base ? dd / (base + peak) : null; }
      if (din > maxIn) { maxIn = din; maxInT = p.t; }
      peakReal = Math.max(peakReal, p.real); closedDD = Math.max(closedDD, peakReal - p.real);
      const day = new Date(p.t - 1).toLocaleDateString("ru-RU", {day: "numeric", month: "short"});  // a step ending at 00:00 belongs to the day before
      days.set(day, (days.get(day) || 0) + steps.at(-1).d);
    }
    const lastP = pts.at(-1);
    if (uwFrom != null && lastP.t - uwFrom > uwLong) { uwLong = lastP.t - uwFrom; uwLongFrom = uwFrom; }
    const change = lastP.v - ref.v;
    const sorted = steps.filter((s) => Math.abs(s.d) > 0.005);
    const best = sorted.reduce((a, s) => (!a || s.d > a.d ? s : a), null), worst = sorted.reduce((a, s) => (!a || s.d < a.d ? s : a), null);
    const dayArr = [...days.entries()].map(([k, x]) => ({k, d: x}));
    const bestDay = dayArr.reduce((a, s) => (!a || s.d > a.d ? s : a), null), worstDay = dayArr.reduce((a, s) => (!a || s.d < a.d ? s : a), null);
    return {change, changePct: base ? change / base : null, maxDD, maxDDpct, maxDDt, maxIn, maxInT, closedDD,
            cur: peak - lastP.v, curSince: uwFrom, uwLong, uwLongFrom, best, worst, bestDay, worstDay,
            up: sorted.filter((s) => s.d > 0).length, down: sorted.filter((s) => s.d < 0).length, steps, ratio: maxDD > 0.005 ? change / maxDD : null};
  }

  // ---------------------------------------------------------------- шкалы
  function nice(lo, hi, n) {
    const span = Math.max(hi - lo, 1e-9), raw = span / n, mag = 10 ** Math.floor(Math.log10(raw));
    const stepv = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((k) => span / k <= n) || 10 * mag;
    const out = []; for (let v = Math.ceil(lo / stepv) * stepv; v <= hi + 1e-9; v += stepv) out.push(+v.toFixed(10));
    return out;
  }
  function timeTicks(t0, t1, px) {
    const want = Math.max(2, Math.floor(px / 92)), span = t1 - t0;
    const opts = [36e5, 3 * 36e5, 6 * 36e5, 12 * 36e5, 864e5, 2 * 864e5, 7 * 864e5, 14 * 864e5];
    const iv = opts.find((o) => span / o <= want) || 30 * 864e5;
    const out = [], d = new Date(t0);
    if (iv >= 864e5) { d.setHours(0, 0, 0, 0); } else { d.setMinutes(0, 0, 0); d.setHours(Math.ceil(d.getHours() / (iv / 36e5)) * (iv / 36e5)); }
    for (let t = d.getTime(); t <= t1; ) {
      if (t >= t0) out.push(t);
      const n = new Date(t); if (iv >= 864e5) n.setDate(n.getDate() + iv / 864e5); else n.setTime(t + iv); t = n.getTime();
    }
    return {ticks: out, day: iv >= 864e5};
  }
  const tickLabel = (t, day) => { const d = new Date(t);
    return day || (d.getHours() === 0 && d.getMinutes() === 0) ? d.toLocaleDateString("ru-RU", {day: "numeric", month: "short"})
      : d.toLocaleTimeString("ru-RU", {hour: "2-digit", minute: "2-digit"}); };
  const shortMoney = (v) => { const a = Math.abs(v); const s = a >= 1e4 ? nf(a / 1e3, 0) + " тыс." : a >= 1e3 ? nf(a / 1e3, 1) + " тыс." : nf(a, a >= 100 ? 0 : 1);
    return (v < 0 ? "−" : v > 0 ? "+" : "") + s; };

  // ---------------------------------------------------------------- отрисовка
  function shell() {
    const el = st.el;
    el.innerHTML = `<div class="eq">
      <div class="eq-bar">
        <div class="seg" role="group" aria-label="Период">${RANGES.map(([l, h]) => `<button data-r="${h}">${l}</button>`).join("")}</div>
        <div class="seg" role="group" aria-label="Шаг">${STEPS.map(([l, tf]) => `<button data-tf="${tf}">${l}</button>`).join("")}</div>
        <button class="btn btn-ghost eq-unzoom" hidden>Сбросить масштаб</button>
        <span class="eq-upd dim"></span>
        <button class="btn btn-ghost eq-csv" title="Все точки графика в таблицу (CSV)">CSV</button>
      </div>
      <div class="eq-stats"></div>
      <div class="eq-plot"><svg></svg><div class="eq-sel"></div><div class="eq-msg">Загрузка…</div></div>
      <div class="eq-legend"></div>
      <details class="eq-table"><summary>Таблица по шагам</summary><div class="eq-tw"></div></details>
      <div class="eq-note"></div>
    </div>`;
    el.querySelectorAll("[data-r]").forEach((b) => b.onclick = () => { st.range = +b.dataset.r; st.zoom = null; render(); });
    el.querySelectorAll("[data-tf]").forEach((b) => b.onclick = () => { st.tf = b.dataset.tf; st.zoom = null; render(); load(); });
    el.querySelector(".eq-unzoom").onclick = () => { st.zoom = null; render(); };
    el.querySelector(".eq-csv").onclick = csv;
    el.querySelector("details").addEventListener("toggle", (e) => { st.tableOpen = e.target.open; if (st.tableOpen) table(); });
    const plot = el.querySelector(".eq-plot");
    plot.addEventListener("pointermove", hover); plot.addEventListener("pointerleave", () => { if (!st.drag) unhover(); });
    plot.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "touch") return hover(e);
      if (e.button !== 0) return;
      const x = px(e); st.drag = {x0: x, x1: x}; plot.setPointerCapture(e.pointerId);
    });
    plot.addEventListener("pointerup", (e) => {
      const g = st.geo, dr = st.drag; st.drag = null; el.querySelector(".eq-sel").style.display = "none";
      if (!dr || !g || Math.abs(dr.x1 - dr.x0) < 10) return;
      const a = g.T(Math.min(dr.x0, dr.x1)), b = g.T(Math.max(dr.x0, dr.x1));
      if (b - a >= 2 * (st.data[st.tf]?.d.step_ms || 36e5)) { st.zoom = [a, b]; render(); }
      plot.releasePointerCapture?.(e.pointerId);
    });
    plot.addEventListener("dblclick", () => { if (st.zoom) { st.zoom = null; render(); } });
    st.ro = new ResizeObserver(() => { if (st.el.offsetParent) render(); }); st.ro.observe(plot);
  }

  function render() {
    const el = st.el; if (!el) return;
    if (!el.querySelector(".eq")) shell();
    el.querySelectorAll("[data-r]").forEach((b) => b.classList.toggle("on", !st.zoom && +b.dataset.r === st.range));
    el.querySelectorAll("[data-tf]").forEach((b) => b.classList.toggle("on", b.dataset.tf === st.tf));
    el.querySelector(".eq-unzoom").hidden = !st.zoom;
    const msg = el.querySelector(".eq-msg"), v = view();
    if (!v) { msg.textContent = st.err ? `Кривая недоступна: ${st.err}` : "Загрузка…"; msg.style.display = "flex"; return; }
    if (v.pts.length < 2) { msg.textContent = "Сделок системы в этом окне нет."; msg.style.display = "flex"; el.querySelector("svg").innerHTML = ""; el.querySelector(".eq-stats").innerHTML = ""; return; }
    msg.style.display = "none";
    const sig = [st.tf, st.range, st.zoom, st.data[st.tf].at, el.querySelector(".eq-plot").clientWidth, st.err].join("|");
    if (sig === st.sig) return;
    st.sig = sig;
    const s = stats(v);
    st.view = v; st.stats = s;
    el.querySelector(".eq-upd").textContent = `${st.err ? "нет связи · " : ""}обновлено ${new Date(st.data[st.tf].at).toLocaleTimeString("ru-RU", {hour: "2-digit", minute: "2-digit"})}`;
    renderStats(v, s); draw(v, s); legend(v);
    if (st.tableOpen) table();
  }

  function renderStats(v, s) {
    const w = STEP_WORD[st.tf], tile = (l, val, sub, k = "", title = "") =>
      `<div class="eq-stat"${title ? ` title="${esc(title)}"` : ""}><span>${l}</span><b class="num ${k}">${val}</b><i>${sub}</i></div>`;
    const span = v.to - v.from;
    st.el.querySelector(".eq-stats").innerHTML = [
      tile("Итог за период", money(s.change), `${s.changePct != null ? pct(s.changePct) + " от счёта на старте · " : ""}${hours(span)}`, cls(s.change)),
      tile("Макс. просадка", money(-s.maxDD), `${s.maxDDpct != null ? pct(-s.maxDDpct) + " от пика · " : ""}по закрытым сделкам было ${money(-s.closedDD, 2, false)}`, s.maxDD > 0.005 ? "neg" : "",
           "От максимума итога до минимума, считая открытые позиции по цене закрытия каждого шага. Раньше график видел только закрытия сделок."),
      tile(`Глубже всего ${w[4]}`, money(-s.maxIn), s.maxInT ? `по минимумам свечей · ${when(s.maxInT)}` : "по минимумам свечей", s.maxIn > 0.005 ? "neg" : "",
           "Насколько ниже пика результат опускался внутри шага: открытые позиции по худшей цене свечи (минимум для лонга, максимум для шорта)."),
      tile("Сейчас от пика", s.cur > 0.005 ? money(-s.cur) : "на максимуме", s.cur > 0.005 && s.curSince ? `в просадке ${hours(v.to - s.curSince)}` : "новый максимум периода", s.cur > 0.005 ? "neg" : "pos"),
      tile("Дольше всего ниже пика", s.uwLong ? hours(s.uwLong) : "—", s.uwLongFrom ? `с ${when(s.uwLongFrom)}` : "без просадок", ""),
      tile(`Лучший / худший ${w[0]}`, `<span class="pos">${s.best ? money(s.best.d, 0) : "—"}</span> <span class="dim">/</span> <span class="neg">${s.worst ? money(s.worst.d, 0) : "—"}</span>`,
           `в плюс ${s.up} · в минус ${s.down} ${plural(s.down, w[0], w[1], w[2])}`),
      tile("Лучший / худший день", `<span class="pos">${s.bestDay && s.bestDay.d > 0 ? money(s.bestDay.d, 0) : "—"}</span> <span class="dim">/</span> <span class="neg">${s.worstDay && s.worstDay.d < 0 ? money(s.worstDay.d, 0) : "—"}</span>`,
           `${s.bestDay && s.bestDay.d > 0 ? s.bestDay.k : "—"} / ${s.worstDay && s.worstDay.d < 0 ? s.worstDay.k : "—"}`),
      tile("Доход к просадке", s.ratio == null ? "—" : `${s.ratio < 0 ? "−" : ""}${nf(Math.abs(s.ratio), 1)}×`, "итог за период ÷ макс. просадка", s.ratio == null ? "" : s.ratio >= 1 ? "pos" : s.ratio < 0 ? "neg" : ""),
    ].join("");
  }

  function legend(v) {
    const n = v.d.trades.length;
    st.el.querySelector(".eq-legend").innerHTML = `
      <span><i class="lg-line"></i>Итог с открытыми позициями</span>
      <span><i class="lg-dash"></i>Только закрытые сделки</span>
      <span><i class="lg-band"></i>Глубже внутри шага</span>
      <span><i class="lg-dot pos"></i><i class="lg-dot neg"></i>Закрытие сделки (прибыль / убыток)</span>
      <span><i class="lg-tri"></i>Вход (▲ лонг · ▼ шорт)</span>
      <span class="dim">Перетащите по графику — приблизить период · двойной клик — назад${n ? ` · сделок за всё время: ${n}` : ""}</span>`;
    const miss = v.d.missing || [];
    st.el.querySelector(".eq-note").innerHTML = `Каждая точка — результат системы на конец ${st.tf === "1h" ? "часа" : "15-минутки"}: закрытые сделки плюс открытые позиции по цене
      закрытия свечи на Bybit с комиссией выхода. Только сделки системы с ${when(Date.parse(v.d.since), {year: "numeric"})}: без сделок вручную и чужих проектов на демо-счёте.
      Последняя точка — сейчас, по данным бота.${miss.length ? ` <span class="warn-t">Нет свечей по ${esc(miss.join(", "))} — их позиции взяты по цене входа.</span>` : ""}`;
  }

  function draw(v, s) {
    const plot = st.el.querySelector(".eq-plot"), svg = plot.querySelector("svg");
    const W = Math.max(320, plot.clientWidth), narrow = W < 640;
    const L = narrow ? 50 : 66, R = narrow ? 8 : 14, H1 = narrow ? 200 : 260, H2 = narrow ? 50 : 62, H3 = narrow ? 62 : 82, G = 26, AX = 22;
    const y1 = 8, y2 = y1 + H1 + G, y3 = y2 + H2 + G, H = y3 + H3 + AX;
    const {pts} = v, t0 = v.from, t1 = v.to, pw = W - L - R;
    const X = (t) => L + (t - t0) / Math.max(t1 - t0, 1) * pw, T = (x) => t0 + (x - L) / pw * (t1 - t0);
    const C = {accent: col("--accent", "#338ced"), pos: col("--pos", "#2cc84a"), neg: col("--neg", "#ef6b6b"), mut: col("--muted", "#858c96"),
               line: col("--line", "#262a30"), line2: col("--line-2", "#323840"), surf: col("--surface", "#15171a"), text2: col("--text-2", "#b9bec6")};
    // main pane
    let lo = Math.min(0, ...pts.map((p) => Math.min(p.worst, p.real))), hi = Math.max(0, ...pts.map((p) => Math.max(p.v, p.real)));
    const pad = Math.max((hi - lo) * 0.08, 1); lo -= pad; hi += pad;
    const Y = (x) => y1 + (hi - x) / (hi - lo) * H1;
    const path = (arr, f) => arr.map((p, i) => `${i ? "L" : "M"}${X(p.t).toFixed(1)},${f(p).toFixed(1)}`).join("");
    const stepPath = (arr, f) => arr.map((p, i) => i ? `H${X(p.t).toFixed(1)}V${f(p).toFixed(1)}` : `M${X(p.t).toFixed(1)},${f(p).toFixed(1)}`).join("");
    const area = `${path(pts, (p) => Y(p.v))}L${X(pts.at(-1).t).toFixed(1)},${Y(Math.max(lo, Math.min(hi, 0))).toFixed(1)}L${X(pts[0].t).toFixed(1)},${Y(Math.max(lo, Math.min(hi, 0))).toFixed(1)}Z`;
    const band = `${path(pts, (p) => Y(p.v))}${[...pts].reverse().map((p) => `L${X(p.t).toFixed(1)},${Y(p.worst).toFixed(1)}`).join("")}Z`;
    const yt = nice(lo, hi, narrow ? 4 : 5);
    const {ticks, day} = timeTicks(t0, t1, pw);
    const mids = []; { const d = new Date(t0); d.setHours(24, 0, 0, 0); for (let t = d.getTime(); t < t1 && mids.length < 62; ) { mids.push(t); const n = new Date(t); n.setDate(n.getDate() + 1); t = n.getTime(); } }
    // bars pane
    const dmax = Math.max(1, ...s.steps.map((x) => Math.abs(x.d)));
    const Yb = (x) => y2 + H2 / 2 - x / dmax * (H2 / 2 - 2);
    const bw = Math.max(1, Math.min(14, pw / Math.max(pts.length, 1) * 0.72));
    // drawdown pane
    let peak = v.prev ? v.prev.v : pts[0].v; const dd = pts.map((p) => { peak = Math.max(peak, p.v); return {t: p.t, dd: peak - p.v, din: Math.max(peak - p.worst, peak - p.v)}; });
    const ddMax = Math.max(1, ...dd.map((x) => x.din));
    const Yd = (x) => y3 + x / ddMax * (H3 - 4);
    const ddArea = (f) => `M${X(dd[0].t).toFixed(1)},${y3}${dd.map((x) => `L${X(x.t).toFixed(1)},${Yd(f(x)).toFixed(1)}`).join("")}L${X(dd.at(-1).t).toFixed(1)},${y3}Z`;
    const ddWorst = dd.reduce((a, x) => (x.dd > a.dd ? x : a), dd[0]);
    // trades in the window
    const tr = (v.d.trades || []);
    const nearest = (t) => { let a = 0, b = pts.length - 1; while (b - a > 1) { const m = (a + b) >> 1; if (pts[m].t < t) a = m; else b = m; } return pts[Math.abs(pts[a].t - t) <= Math.abs(pts[b].t - t) ? a : b]; };
    const exits = tr.filter((x) => x.t1 && x.t1 >= t0 && x.t1 <= t1 + 1);
    const entries = tr.filter((x) => x.t0 >= t0 && x.t0 <= t1);
    const yEntry = y1 + H1 - 7;
    const gid = "eqg" + Math.random().toString(36).slice(2, 7);
    svg.setAttribute("width", W); svg.setAttribute("height", H); svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("role", "img"); svg.setAttribute("aria-label", `Доходность системы: итог ${money(s.change)}, максимальная просадка ${money(-s.maxDD)}`);
    svg.innerHTML = `<defs><linearGradient id="${gid}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${C.accent}" stop-opacity=".26"/><stop offset="1" stop-color="${C.accent}" stop-opacity="0"/></linearGradient>
        <clipPath id="${gid}c"><rect x="${L}" y="0" width="${pw}" height="${H}"/></clipPath></defs>
      ${mids.map((t) => `<line x1="${X(t)}" x2="${X(t)}" y1="${y1}" y2="${y3 + H3}" stroke="${C.line}" stroke-dasharray="2 4"/>`).join("")}
      ${yt.map((x) => `<line x1="${L}" x2="${W - R}" y1="${Y(x).toFixed(1)}" y2="${Y(x).toFixed(1)}" stroke="${x === 0 ? C.line2 : C.line}"/>
        <text x="${L - 8}" y="${(Y(x) + 4).toFixed(1)}" text-anchor="end" class="ax">${shortMoney(x)}</text>`).join("")}
      <g clip-path="url(#${gid}c)">
        <path d="${band}" fill="${C.neg}" fill-opacity=".2"/>
        <path d="${area}" fill="url(#${gid})"/>
        <path d="${stepPath(pts, (p) => Y(p.real))}" fill="none" stroke="${C.mut}" stroke-width="1.4" stroke-dasharray="4 3"/>
        <path d="${path(pts, (p) => Y(p.v))}" fill="none" stroke="${C.accent}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
        ${entries.map((x) => { const cx = X(x.t0); return x.short
          ? `<path d="M${(cx - 4.5).toFixed(1)},${yEntry - 3} L${(cx + 4.5).toFixed(1)},${yEntry - 3} L${cx.toFixed(1)},${yEntry + 4} Z" fill="${C.neg}" stroke="${C.surf}" stroke-width="1.5"/>`
          : `<path d="M${(cx - 4.5).toFixed(1)},${yEntry + 4} L${(cx + 4.5).toFixed(1)},${yEntry + 4} L${cx.toFixed(1)},${yEntry - 3} Z" fill="${C.pos}" stroke="${C.surf}" stroke-width="1.5"/>`; }).join("")}
        ${exits.map((x) => { const p = nearest(x.t1); return `<circle cx="${X(x.t1).toFixed(1)}" cy="${Y(p.v).toFixed(1)}" r="4.5" fill="${x.pnl >= 0 ? C.pos : C.neg}" stroke="${C.surf}" stroke-width="2"/>`; }).join("")}
      </g>
      <text x="${L}" y="${y2 - 8}" class="pane">Изменение ${STEP_WORD[st.tf][3]}</text>
      <line x1="${L}" x2="${W - R}" y1="${Yb(0)}" y2="${Yb(0)}" stroke="${C.line2}"/>
      <g clip-path="url(#${gid}c)">${s.steps.map((x) => Math.abs(x.d) < 0.005 ? "" : `<rect x="${(X(x.t) - bw / 2).toFixed(1)}" y="${Math.min(Yb(0), Yb(x.d)).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, Math.abs(Yb(x.d) - Yb(0))).toFixed(1)}" rx="${bw > 4 ? 1.5 : 0}" fill="${x.d > 0 ? C.pos : C.neg}" fill-opacity=".85"/>`).join("")}</g>
      <text x="${L - 8}" y="${y2 + 9}" text-anchor="end" class="ax">${shortMoney(dmax)}</text><text x="${L - 8}" y="${y2 + H2}" text-anchor="end" class="ax">${shortMoney(-dmax)}</text>
      <text x="${L}" y="${y3 - 8}" class="pane">Просадка от пика</text>
      <line x1="${L}" x2="${W - R}" y1="${y3}" y2="${y3}" stroke="${C.line2}"/>
      <g clip-path="url(#${gid}c)"><path d="${ddArea((x) => x.din)}" fill="${C.neg}" fill-opacity=".16"/><path d="${ddArea((x) => x.dd)}" fill="${C.neg}" fill-opacity=".42"/></g>
      <text x="${L - 8}" y="${y3 + 4}" text-anchor="end" class="ax">0</text><text x="${L - 8}" y="${y3 + H3}" text-anchor="end" class="ax">${shortMoney(-ddMax)}</text>
      ${ddWorst.dd > 0.5 ? `<text x="${Math.min(W - R - 4, Math.max(L + 4, X(ddWorst.t))).toFixed(1)}" y="${(Yd(ddWorst.dd) - 6).toFixed(1)}" text-anchor="${X(ddWorst.t) > W - 90 ? "end" : X(ddWorst.t) < L + 90 ? "start" : "middle"}" class="ax strong">макс. ${money(-ddWorst.dd, 0)}</text>` : ""}
      ${ticks.map((t) => `<line x1="${X(t)}" x2="${X(t)}" y1="${H - AX}" y2="${H - AX + 4}" stroke="${C.line2}"/><text x="${X(t).toFixed(1)}" y="${H - 6}" text-anchor="middle" class="ax">${tickLabel(t, day)}</text>`).join("")}
      <g class="eq-x" visibility="hidden"><line class="vx" y1="${y1}" y2="${y3 + H3}" stroke="${C.text2}" stroke-dasharray="3 3"/>
        <circle class="dot" r="5" fill="${C.accent}" stroke="${C.surf}" stroke-width="2"/></g>`;
    st.geo = {X, Y, T, L, R, W, pw, y1, H3, y3, nearest, pts, exits, entries, dd};
  }

  const px = (e) => { const g = st.geo, r = st.el.querySelector(".eq-plot").getBoundingClientRect(), x = e.clientX - r.left;
    return g ? Math.max(g.L, Math.min(g.W - g.R, x)) : x; };
  function hover(e) {
    const g = st.geo, el = st.el; if (!g) return;
    const x = px(e);
    if (st.drag) {
      st.drag.x1 = x; const sel = el.querySelector(".eq-sel");
      sel.style.display = "block"; sel.style.left = Math.min(st.drag.x0, x) + "px"; sel.style.width = Math.abs(x - st.drag.x0) + "px";
    }
    const p = g.nearest(g.T(x)), i = g.pts.indexOf(p), prev = i > 0 ? g.pts[i - 1] : st.view.prev;
    const cx = g.X(p.t), grp = el.querySelector(".eq-x");
    grp.setAttribute("visibility", "visible");
    grp.querySelector(".vx").setAttribute("x1", cx); grp.querySelector(".vx").setAttribute("x2", cx);
    grp.querySelector(".dot").setAttribute("cx", cx); grp.querySelector(".dot").setAttribute("cy", g.Y(p.v));
    const step = st.data[st.tf].d.step_ms, isNow = i === g.pts.length - 1 && p.t % step !== 0;
    const d = prev ? p.v - prev.v : null, ddv = g.dd[i];
    const inStep = (t) => t > p.t - (prev ? p.t - prev.t : step) && t <= p.t;
    const ev = [...g.exits.filter((x) => inStep(x.t1)).map((x) => `<div><span class="${x.pnl >= 0 ? "pos" : "neg"}">●</span> закрыта ${esc(x.coin)} ${x.short ? "шорт" : "лонг"} <b class="${x.pnl >= 0 ? "pos" : "neg"}">${money(x.pnl)}</b> <span class="dim">${esc(REASON[x.reason] || x.reason || "")}</span></div>`),
                ...g.entries.filter((x) => inStep(x.t0)).map((x) => `<div><span class="${x.short ? "neg" : "pos"}">${x.short ? "▼" : "▲"}</span> вход ${esc(x.coin)} ${x.short ? "шорт" : "лонг"}${x.lev ? ` ${nf(x.lev, 0)}×` : ""}</div>`)];
    const tip = el.querySelector(".eq-tip") || el.querySelector(".eq-plot").appendChild(Object.assign(document.createElement("div"), {className: "eq-tip"}));
    tip.innerHTML = `<div class="dim">${isNow ? "сейчас · " : ""}${when(p.t, {weekday: "short"})}</div>
      <div class="eq-tip-big num ${cls(p.v)}">${money(p.v)}</div>
      <div class="eq-tip-row"><span>закрытые сделки</span><b class="num">${money(p.real)}</b></div>
      <div class="eq-tip-row"><span>открытые позиции${p.n ? ` (${p.n})` : ""}</span><b class="num ${cls(p.open)}">${p.n ? money(p.open) : "—"}</b></div>
      ${d != null ? `<div class="eq-tip-row"><span>${STEP_WORD[st.tf][3]}</span><b class="num ${cls(d)}">${money(d)}</b></div>` : ""}
      <div class="eq-tip-row"><span>от пика</span><b class="num ${ddv.dd > 0.005 ? "neg" : ""}">${ddv.dd > 0.005 ? money(-ddv.dd) : "на пике"}</b></div>
      ${p.worst < p.v - 0.005 ? `<div class="eq-tip-row"><span>${STEP_WORD[st.tf][4]} до</span><b class="num neg">${money(p.worst)}</b></div>` : ""}
      ${ev.length ? `<div class="eq-tip-ev">${ev.join("")}</div>` : ""}`;
    tip.style.display = "block";
    const pw = el.querySelector(".eq-plot").clientWidth, tw = tip.offsetWidth;
    tip.style.left = (cx + 16 + tw > pw ? cx - tw - 16 : cx + 16) + "px";
    tip.style.top = Math.max(4, Math.min(g.Y(p.v) - 20, el.querySelector(".eq-plot").clientHeight - tip.offsetHeight - 4)) + "px";
  }
  function unhover() {
    const el = st.el; el.querySelector(".eq-x")?.setAttribute("visibility", "hidden");
    const tip = el.querySelector(".eq-tip"); if (tip) tip.style.display = "none";
  }

  function rows() {
    const v = st.view; if (!v) return [];
    let prev = v.prev, peak = prev ? prev.v : v.pts[0].v;
    return v.pts.map((p) => { const d = prev ? p.v - prev.v : 0; prev = p; peak = Math.max(peak, p.v); return {...p, d, dd: peak - p.v}; });
  }
  function table() {
    const r = rows().slice().reverse().slice(0, 500);
    st.el.querySelector(".eq-tw").innerHTML = `<table id="eqTable"><thead><tr><th>Время (конец шага)</th><th class="r">Итог</th><th class="r">Закрытые</th><th class="r">Открытые</th>
      <th class="r">Позиций</th><th class="r">Изменение</th><th class="r">От пика</th><th class="r">Внутри шага до</th></tr></thead><tbody>${r.map((p) => `<tr>
      <td data-v="${p.t}">${when(p.t, {weekday: "short"})}</td><td class="r num ${cls(p.v)}">${money(p.v)}</td><td class="r num">${money(p.real)}</td>
      <td class="r num ${cls(p.open)}">${p.n ? money(p.open) : "—"}</td><td class="r num">${p.n}</td><td class="r num ${cls(p.d)}">${money(p.d)}</td>
      <td class="r num ${p.dd > 0.005 ? "neg" : ""}">${p.dd > 0.005 ? money(-p.dd) : "—"}</td><td class="r num">${p.worst < p.v - 0.005 ? money(p.worst) : "—"}</td></tr>`).join("")}</tbody></table>
      ${rows().length > 500 ? `<div class="dim" style="padding:6px 2px">Показаны последние 500 шагов — все точки в CSV.</div>` : ""}`;
  }
  function csv() {
    const r = rows(); if (!r.length) return;
    const lines = ["time_utc;total_usdt;closed_usdt;open_usdt;open_positions;change_usdt;from_peak_usdt;worst_inside_step_usdt"]
      .concat(r.map((p) => [new Date(p.t).toISOString(), p.v, p.real, p.open, p.n, p.d.toFixed(2), (-p.dd).toFixed(2), p.worst].join(";")));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + lines.join("\n")], {type: "text/csv;charset=utf-8"}));
    a.download = `system-curve-${st.tf}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  window.EquityChart = {
    mount(el) {
      if (st.el === el) return render();
      st.el = el; render(); load(true);
      clearInterval(st.timer);
      st.timer = setInterval(() => { if (!document.hidden && st.el?.offsetParent) load(); }, 60e3);
    },
    render() { if (st.el && st.el.offsetParent) load(); },
    summary() { return st.stats ? {...st.stats, tf: st.tf} : null; },
  };
})();

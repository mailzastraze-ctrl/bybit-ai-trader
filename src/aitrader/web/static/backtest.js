// A strategy's backtest (owner, 29.11: "proper charts and trade histories of every strategy on the
// backtest"): the figures over the whole record and per segment (seen by the search / the screen's
// 3-month check / after the screen), the equity curve with its drawdown, and every trade in a sortable
// table – a click on a trade shows it on the candle chart above (static/chart.js). Read-only.
(() => {
  "use strict";
  const tv = (n, f) => (getComputedStyle(document.documentElement).getPropertyValue(n).trim() || f);  // colours of theme.css
  const C = {bg: tv("--chart-bg", "#13171c"), grid: tv("--chart-grid", "#20262e"), text: tv("--chart-text", "#8b95a1"), up: tv("--pos", "#2fbf71"),
             down: tv("--neg", "#ef5350"), line: tv("--accent-text", "#7aa7ff"), gold: tv("--warn", "#f0b429")};
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const nf = (v, d = 2) => (v == null || !isFinite(+v)) ? "—" : (+v).toLocaleString("ru-RU", {minimumFractionDigits: d, maximumFractionDigits: d});
  const pc = (v, d = 1) => (v == null || !isFinite(+v)) ? "—" : `${+v > 0 ? "+" : ""}${nf(v, d)}%`;
  const cls = (v) => (v == null || !isFinite(+v)) ? "" : +v > 0 ? "pos" : +v < 0 ? "neg" : "";
  const fmtP = (v) => { v = +v; if (!isFinite(v)) return "—"; const a = Math.abs(v);
    return v.toLocaleString("ru-RU", {maximumFractionDigits: a >= 1000 ? 1 : a >= 10 ? 2 : a >= 1 ? 4 : 6}); };
  const fmtD = (ms) => ms ? new Date(ms).toLocaleString("ru-RU", {day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit"}) : "—";
  const fmtDay = (ms) => ms ? new Date(ms).toLocaleDateString("ru-RU", {day: "2-digit", month: "short", year: "numeric"}) : "—";
  const dur = (ms) => { if (!(ms > 0)) return "—"; const h = ms / 36e5; return h < 48 ? `${nf(h, 0)} ч` : `${nf(h / 24, 1)} д`; };
  const SEG = {search: "подбор", check: "проверка 3 мес", after: "после отбора"};

  function mount(el, opt) {
    const st = {sid: opt.sid, pair: opt.pair || null, d: null, f: "all", sel: null};
    el.innerHTML = `<div class="bt"><div class="bt-msg">Загрузка бэктеста…</div></div>`;
    const root = el.firstElementChild;
    let alive = true;

    async function load() {
      try {
        const r = await fetch(`/api/backtest?sid=${encodeURIComponent(st.sid)}${st.pair ? `&pair=${encodeURIComponent(st.pair)}` : ""}`, {credentials: "same-origin"});
        if (!r.ok) throw new Error(r.status);
        st.d = await r.json();
      } catch (e) { root.innerHTML = `<div class="bt-msg">Бэктест недоступен: ${esc(e.message)}</div>`; return; }
      if (alive) render();
    }

    function segOf(t) {
      const d = st.d;
      if (d.experimental) return null;
      if (d.screen_at && t.t0 >= d.screen_at) return "after";
      if (d.holdout_from && t.t0 >= d.holdout_from) return "check";
      return d.source === "engine" ? "search" : null;
    }

    function render() {
      const d = st.d, e = d.engine || {};
      // an engine backtest shows the engine's own figures (the curve is marked to market every candle)
      const s = Object.assign({}, d.stats || {}, d.source === "engine" && e.trades != null
        ? {trades: e.trades, pf: e.pf, win: e.win, net: e.net, cagr: e.cagr, tpm: e.tpm} : {});
      if (!d.source || !(d.trades || []).length) {
        root.innerHTML = `<div class="bt-msg">${d.source ? "В бэктесте этой стратегии на этой монете нет сделок." :
          "Бэктест этой стратегии ещё не посчитан: лаборатория считает его после ближайшего прогона (отбор монет — раз в день, остальные — каждые ~3 часа)."}</div>`;
        return;
      }
      // running total of the compounded return, in time order
      let eq = 1; const cum = new Map();
      for (const t of [...d.trades].sort((a, b) => a.t0 - b.t0)) { eq *= 1 + (+t.ret || 0); cum.set(t, (eq - 1) * 100); }
      st.cum = cum;
      const src = d.experimental
        ? `Эксперимент владельца · исследовательский экзамен не пройден. Точные сигналы торговой стратегии, полная история Bybit после прогрева: ${esc(d.timeframe || "")}, ${fmtDay(d.from)} — ${fmtDay(d.to)}. Индивидуальный бэктест 1x, не портфель 7x; комиссии, проскальзывание и фандинг учтены.`
        : d.source === "engine"
        ? `Движок отбора — тот же, с теми же параметрами и выходами, что дал цифры в «Монетах», на свечах Bybit до последней закрытой: ${esc(d.timeframe || "")}, ${fmtDay(d.from)} — ${fmtDay(d.to)}. Весь капитал в каждой сделке, плечо 1x, комиссии Bybit, проскальзывание и фандинг учтены.`
        : `Freqtrade, тот же код, что торгует на демо: ${fmtDay(d.from)} — ${fmtDay(d.to)}${(d.pairs || []).length > 1 && !d.pair ? `, монеты: ${esc(d.pairs.map((p) => p.split("/")[0]).join(", "))}` : ""}. Доходность сделки — на позицию; кривая — как если бы весь капитал был в каждой сделке.`;
      const tiles = [
        ["Сделок", `${s.trades}`, s.tpm != null ? `${nf(s.tpm, 1)} в месяц` : ""],
        ["PF", s.pf != null ? nf(s.pf, 2) : "—", `прибыльных ${nf(s.win, 0)}%`],
        ["Доходность", pc(s.net, 1), s.cagr != null ? `${pc(s.cagr, 1)} в год` : ""],
        ["Макс. просадка", `−${nf(e.dd != null ? e.dd : s.dd, 1)}%`, e.dd != null ? "по кривой капитала" : "по закрытым сделкам"],
        ["Средняя сделка", pc(s.avg, 2), `лучшая ${pc(s.best, 1)} · худшая ${pc(s.worst, 1)}`],
        ["Лонг / шорт", `${d.trades.filter((t) => !t.short).length} / ${d.trades.filter((t) => t.short).length}`,
          e.bh != null ? `монета за период ${pc(e.bh, 0)}` : ""],
      ];
      const segs = (d.segments || []).filter((g) => g.trades || g.key !== "after");
      root.innerHTML = `
        <div class="bt-src">${src}</div>
        ${d.experimental ? `<div class="bt-note">Параметры: ${esc(JSON.stringify(d.params || {}))} · выходы: ${esc(JSON.stringify(d.exits || {}))}</div>
          <div class="bt-note">Комиссии: ${nf(e.fees, 2)}% от стартового капитала · фандинг: ${nf(e.funding, 2)}% · Sharpe: ${nf(e.sharpe, 2)}</div>` : ""}
        <div class="bt-tiles">${tiles.map(([k, v, sub]) => `<div><span>${k}</span><b class="${k === "Доходность" || k === "Средняя сделка" ? cls(k === "Доходность" ? s.net : s.avg) : ""}">${v}</b><i>${sub}</i></div>`).join("")}</div>
        ${segs.length ? `<table class="bt-seg"><thead><tr><th class="nosort">Отрезок</th><th class="nosort">Период</th><th class="r nosort">Сделок</th><th class="r nosort">PF</th><th class="r nosort">Прибыльных</th><th class="r nosort">Доходность</th><th class="r nosort">Просадка</th></tr></thead><tbody>
          ${segs.map((g) => `<tr><td>${esc(g.label)}</td><td class="dim">${fmtDay(g.from)} — ${g.key === "after" && !g.trades ? "сейчас" : fmtDay(g.to)}</td><td class="r num">${g.trades}</td>
            <td class="r num">${g.pf != null ? nf(g.pf, 2) : "—"}</td><td class="r num">${g.trades ? nf(g.win, 0) + "%" : "—"}</td>
            <td class="r num ${cls(g.net)}">${g.trades ? pc(g.net, 1) : "—"}</td><td class="r num">${g.trades ? "−" + nf(g.dd, 1) + "%" : "—"}</td></tr>`).join("")}
          </tbody></table>
          <div class="bt-note">Честная оценка — только отрезок «после отбора»: его поиск не видел. «Подбор» — история, на которой параметры выбирались из тысяч вариантов, поэтому там результат завышен.</div>` : ""}
        <div class="bt-h">Кривая капитала бэктеста <span class="dim">· просадка — красным снизу</span></div>
        <div class="bt-cv"><canvas></canvas><div class="bt-tip"></div></div>
        <div class="bt-h">Сделки бэктеста <span class="dim">· ${d.trades.length} · клик по сделке — показать на графике · сортировка по заголовку</span>
          <span class="bt-f">${[["all", "все"], ["long", "лонги"], ["short", "шорты"], ["win", "прибыльные"], ["loss", "убыточные"]]
            .map(([k, v]) => `<button data-f="${k}" class="${st.f === k ? "on" : ""}">${v}</button>`).join("")}<button data-csv="1">CSV ⇩</button></span></div>
        <div class="bt-tw" id="bt-${esc(st.sid)}"><table><thead><tr><th class="r">№</th><th>Вход</th><th>Сторона</th><th class="r">Цена входа</th><th>Выход</th><th class="r">Цена выхода</th>
          <th class="r">Держали</th><th class="r">Результат</th><th class="r">Итого</th><th>Причина выхода</th>${d.source === "engine" && !d.experimental ? "<th>Отрезок</th>" : ""}${!d.pair && (d.pairs || []).length > 1 ? "<th>Монета</th>" : ""}</tr></thead><tbody></tbody></table></div>`;
      root.querySelectorAll("[data-f]").forEach((b) => b.onclick = () => { st.f = b.dataset.f; root.querySelectorAll("[data-f]").forEach((x) => x.classList.toggle("on", x === b)); rows(); });
      root.querySelector("[data-csv]").onclick = csv;
      rows(); curve();
    }

    function keep(t) {
      return st.f === "all" || (st.f === "long" && !t.short) || (st.f === "short" && t.short) || (st.f === "win" && t.ret > 0) || (st.f === "loss" && t.ret <= 0);
    }

    function rows() {
      const d = st.d, R = d.reasons || {}, ord = [...d.trades].sort((a, b) => a.t0 - b.t0);
      const num = new Map(ord.map((t, i) => [t, i + 1]));
      const multi = !d.pair && (d.pairs || []).length > 1;
      const body = root.querySelector(".bt-tw tbody");
      body.innerHTML = ord.filter(keep).reverse().map((t) => {
        const sg = segOf(t), n = num.get(t);
        return `<tr class="click${st.sel === n ? " sel" : ""}" data-n="${n}">
          <td class="r num" data-v="${n}">${n}</td><td data-v="${t.t0}">${fmtD(t.t0)}</td>
          <td data-v="${t.short ? 1 : 0}"><span class="${t.short ? "neg" : "pos"}">${t.short ? "▼ шорт" : "▲ лонг"}</span></td>
          <td class="r num" data-v="${t.p0}">${fmtP(t.p0)}</td><td data-v="${t.t1 || 0}">${fmtD(t.t1)}</td><td class="r num" data-v="${t.p1}">${fmtP(t.p1)}</td>
          <td class="r num" data-v="${(t.t1 || 0) - t.t0}">${dur((t.t1 || 0) - t.t0)}</td>
          <td class="r num ${cls(t.ret)}" data-v="${t.ret}">${pc(t.ret * 100, 2)}</td>
          <td class="r num ${cls(st.cum.get(t))}" data-v="${st.cum.get(t)}">${pc(st.cum.get(t), 1)}</td>
          <td>${esc(R[t.why] || t.why || "—")}</td>${d.source === "engine" && !d.experimental ? `<td class="dim">${SEG[sg] || "—"}</td>` : ""}${multi ? `<td>${esc(String(t.pair || "").split("/")[0])}</td>` : ""}</tr>`;
      }).join("") || `<tr><td colspan="11" class="dim">Нет сделок в этом фильтре.</td></tr>`;
      body.querySelectorAll("tr[data-n]").forEach((tr) => tr.onclick = () => {
        st.sel = +tr.dataset.n; body.querySelectorAll("tr.sel").forEach((x) => x.classList.remove("sel")); tr.classList.add("sel");
        const t = ord[st.sel - 1]; if (opt.onTrade) opt.onTrade(t); curve();
      });
    }

    function curve() {
      const d = st.d, wrap = root.querySelector(".bt-cv"); if (!wrap) return;
      const cv = wrap.querySelector("canvas"), tip = wrap.querySelector(".bt-tip"), ctx = cv.getContext("2d");
      const pts = (d.curve || []).filter((p) => p && isFinite(p[0]) && isFinite(p[1]));
      const dpr = window.devicePixelRatio || 1, W = wrap.clientWidth || 800, H = opt.curveHeight || 210;
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.height = H + "px";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
      if (pts.length < 2) return;
      const R = 62, B = 20, pw = W - R, ph = H - B, ddH = ph * 0.22, eh = ph - ddH - 6;
      const t0 = pts[0][0], t1 = pts[pts.length - 1][0];
      const vals = pts.map((p) => 1 + p[1]); let peak = vals[0];
      const dds = vals.map((v) => { peak = Math.max(peak, v); return v / peak - 1; });
      const lo = Math.min(1, ...vals), hi = Math.max(1, ...vals), mdd = Math.min(...dds) || -0.01;
      const X = (t) => (t - t0) / Math.max(1, t1 - t0) * pw, Y = (v) => 4 + (1 - (v - lo) / ((hi - lo) || 1)) * (eh - 8), YD = (x) => eh + 6 + (x / mdd) * ddH;
      ctx.font = "11px system-ui, sans-serif"; ctx.textBaseline = "middle"; ctx.fillStyle = C.text;
      for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4, y = Math.round(Y(v)) + 0.5;
        ctx.strokeStyle = C.grid; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(pw, y); ctx.stroke(); ctx.fillText(pc((v - 1) * 100, 0), pw + 6, y); }
      ctx.fillText(`−${nf(-mdd * 100, 1)}%`, pw + 6, eh + 6 + ddH);
      const years = (t1 - t0) / 3.156e10, n = Math.max(2, Math.min(8, Math.floor(pw / 120)));
      for (let k = 0; k <= n; k++) { const t = t0 + (t1 - t0) * k / n;
        ctx.textAlign = k === 0 ? "left" : k === n ? "right" : "center";
        ctx.fillText(new Date(t).toLocaleDateString("ru-RU", years > 1.2 ? {month: "short", year: "2-digit"} : {day: "2-digit", month: "short"}), X(t), ph + 10); }
      ctx.textAlign = "left";
      // segment lines (labels left of the line near the right edge, one under the other)
      [[d.holdout_from, "проверка 3 мес", "#8b95a1"], [d.screen_at, "отбор", C.gold]].forEach(([ms, label, col], k) => {
        if (!ms || ms < t0 || ms > t1) return; const x = Math.round(X(ms)) + 0.5;
        ctx.strokeStyle = col; ctx.setLineDash([5, 4]); ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, ph); ctx.stroke(); ctx.setLineDash([]);
        const w = ctx.measureText(label).width; ctx.fillStyle = col;
        ctx.fillText(label, x + 4 + w > pw ? x - 4 - w : x + 4, 10 + k * 13);
      });
      // drawdown (below)
      ctx.beginPath(); ctx.moveTo(X(pts[0][0]), YD(0));
      pts.forEach((p, i) => ctx.lineTo(X(p[0]), YD(dds[i]))); ctx.lineTo(X(t1), YD(0)); ctx.closePath();
      ctx.fillStyle = "rgba(239,83,80,.35)"; ctx.fill();
      // equity: area + line, zero line
      const y1 = Math.round(Y(1)) + 0.5; ctx.strokeStyle = "#5b6573"; ctx.setLineDash([2, 3]); ctx.beginPath(); ctx.moveTo(0, y1); ctx.lineTo(pw, y1); ctx.stroke(); ctx.setLineDash([]);
      const g = ctx.createLinearGradient(0, 0, 0, eh); g.addColorStop(0, "rgba(122,167,255,.28)"); g.addColorStop(1, "rgba(122,167,255,0)");
      ctx.beginPath(); ctx.moveTo(X(pts[0][0]), Y(vals[0])); pts.forEach((p, i) => ctx.lineTo(X(p[0]), Y(vals[i])));
      ctx.lineTo(X(t1), eh); ctx.lineTo(X(t0), eh); ctx.closePath(); ctx.fillStyle = g; ctx.fill();
      ctx.beginPath(); pts.forEach((p, i) => (i ? ctx.lineTo(X(p[0]), Y(vals[i])) : ctx.moveTo(X(p[0]), Y(vals[i]))));
      ctx.strokeStyle = C.line; ctx.lineWidth = 1.8; ctx.stroke(); ctx.lineWidth = 1;
      // trade exits on the curve, the selected one ringed
      const ord = [...d.trades].sort((a, b) => a.t0 - b.t0);
      ord.forEach((t, i) => { const x = X(t.t1 || t.t0), v = 1 + st.cum.get(t) / 100; if (x < 0 || x > pw) return;
        ctx.beginPath(); ctx.arc(x, Y(v), st.sel === i + 1 ? 5 : 2.2, 0, Math.PI * 2); ctx.fillStyle = t.ret > 0 ? C.up : C.down; ctx.fill();
        if (st.sel === i + 1) { ctx.strokeStyle = C.gold; ctx.lineWidth = 2; ctx.stroke(); ctx.lineWidth = 1; } });
      cv.onmousemove = (ev) => {
        const r = cv.getBoundingClientRect(), x = ev.clientX - r.left; if (x > pw) { tip.style.display = "none"; return; }
        const t = t0 + x / pw * (t1 - t0); let k = 0; while (k < pts.length - 1 && pts[k + 1][0] <= t) k++;
        tip.innerHTML = `${fmtDay(pts[k][0])}<br>капитал <b class="${cls(pts[k][1])}">${pc(pts[k][1] * 100, 1)}</b> · просадка ${nf(dds[k] * 100, 1)}%`;
        tip.style.display = "block"; tip.style.left = Math.min(x + 12, W - 190) + "px"; tip.style.top = "8px";
      };
      cv.onmouseleave = () => { tip.style.display = "none"; };
      cv.onclick = (ev) => {  // a click on the curve picks the nearest trade
        const r = cv.getBoundingClientRect(), x = ev.clientX - r.left, t = t0 + x / pw * (t1 - t0);
        let best = 0, bd = Infinity; ord.forEach((tr, i) => { const dd = Math.abs((tr.t1 || tr.t0) - t); if (dd < bd) { bd = dd; best = i + 1; } });
        if (!best) return; st.sel = best; rows(); curve(); if (opt.onTrade) opt.onTrade(ord[best - 1]);
        root.querySelector("tr.sel")?.scrollIntoView({block: "nearest"});
      };
    }

    function csv() {
      const d = st.d, R = d.reasons || {}, ord = [...d.trades].sort((a, b) => a.t0 - b.t0);
      const iso = (ms) => ms ? new Date(ms).toISOString().replace("T", " ").slice(0, 16) : "";
      const lines = [["n", "pair", "side", "entry_utc", "entry_price", "exit_utc", "exit_price", "return_pct", "total_pct", "exit_reason", "segment"].join(",")];
      ord.forEach((t, i) => lines.push([i + 1, t.pair || d.pair || "", t.short ? "short" : "long", iso(t.t0), t.p0, iso(t.t1), t.p1,
        (t.ret * 100).toFixed(3), st.cum.get(t).toFixed(2), `"${R[t.why] || t.why || ""}"`, SEG[segOf(t)] || ""].join(",")));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["﻿" + lines.join("\n")], {type: "text/csv;charset=utf-8"}));
      a.download = `backtest-${(d.pair || "").split("/")[0] || "all"}-${d.code || d.id}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    }

    const ro = new ResizeObserver(() => { if (st.d && alive) curve(); }); ro.observe(root);
    load();
    return {destroy() { alive = false; ro.disconnect(); el.innerHTML = ""; }};
  }

  const css = `.bt{margin-top:14px}.bt-msg{color:var(--muted,#8b95a1);font-size:13px;padding:14px 0}
  .bt-src{font-size:12px;color:var(--muted,#8b95a1);line-height:1.5;margin-bottom:10px}
  .bt-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin-bottom:12px}
  .bt-tiles>div{background:var(--surface-2,#1b2129);border:1px solid var(--line-2,#2a313b);border-radius:8px;padding:8px 10px;display:flex;flex-direction:column;gap:2px}
  .bt-tiles span{font-size:11px;color:var(--muted,#8b95a1)}.bt-tiles b{font-size:18px;font-weight:650;font-variant-numeric:tabular-nums;color:var(--text,#e6e9ed)}.bt-tiles i{font-style:normal;font-size:11px;color:var(--muted,#8b95a1)}
  .bt .pos{color:#2fbf71}.bt .neg{color:#ef5350}.bt .dim{color:var(--muted,#8b95a1)}
  .bt table{width:100%;border-collapse:collapse;font-size:12.5px}.bt th{font-weight:500;color:var(--muted,#8b95a1);text-align:left;padding:5px 8px;border-bottom:1px solid var(--line-2,#2a313b);white-space:nowrap;position:sticky;top:0;background:var(--surface,#141413)}
  .bt td{padding:5px 8px;border-bottom:1px solid var(--line,#1f252d);white-space:nowrap;font-variant-numeric:tabular-nums}.bt .r{text-align:right}
  .bt-seg{margin-bottom:4px}.bt-note{font-size:11.5px;color:var(--muted,#8b95a1);margin:4px 0 12px;line-height:1.5}
  .bt-h{font-size:12px;font-weight:600;letter-spacing:.4px;text-transform:uppercase;color:var(--text-2,#c3c2b7);margin:12px 0 6px;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
  .bt-h .dim{text-transform:none;letter-spacing:0;font-weight:400}
  .bt-f{margin-left:auto;display:inline-flex;gap:3px;flex-wrap:wrap;text-transform:none;letter-spacing:0}
  .bt-f button{background:var(--surface-2,#1b2129);border:1px solid var(--line-2,#2a313b);color:var(--text-2,#b8c0ca);font:inherit;font-size:12px;font-weight:400;padding:3px 9px;border-radius:6px;cursor:pointer}.bt-f button.on{border-color:var(--accent,#3987e5);color:#fff;background:var(--accent-soft,#1d3150)}
  .bt-cv{position:relative;border-radius:8px;overflow:hidden;background:${C.bg}}.bt-cv canvas{display:block;width:100%;cursor:pointer}
  .bt-tip{position:absolute;display:none;background:var(--chart-bg,#0f1216);border:1px solid var(--line-2,#2f3742);border-radius:7px;padding:6px 9px;font-size:12px;color:var(--text,#e6e9ed);pointer-events:none;white-space:nowrap}
  .bt-tw{max-height:460px;overflow:auto;border:1px solid var(--line-2,#2a313b);border-radius:8px}
  .bt tr.click{cursor:pointer}.bt tr.click:hover td{background:var(--surface-2,#1b2129)}.bt tr.sel td{background:#2a2410}`;
  const s = document.createElement("style"); s.textContent = css; document.head.appendChild(s);
  window.TBacktest = {mount};
})();

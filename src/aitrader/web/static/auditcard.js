"use strict";
// «Перепроверка портфеля и аудит демо» в пульте (владелец, 07.12.2026 16:48, глобальный патч «TRADING RELIABILITY &
// PORTFOLIO VALIDATION»). Только просмотр: ничего здесь не торгует. Данные — research/portfolio-audit/summary.json и
// verdict.json, research/demo-audit/result.json прямо из репозитория (обновляются прогоном portfolio-audit.yml без
// перезапуска бота). Подключается из classic.js и сама встаёт в «Лабораторию».
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/";
  const FILES = {s: "research/portfolio-audit/summary.json", v: "research/portfolio-audit/verdict.json", a: "research/demo-audit/result.json"};
  const X = {d: null, err: "", at: 0, sig: ""};
  const usd = (v) => v == null ? "—" : nf(v, 0) + " USDT";
  const pc = (v) => v == null ? "—" : nf(v, 1) + " %";
  const NAMES = {A: "Точная логика (бот = движок)", B1: "MNT: PF не хуже", B2: "MNT: просадка не больше", B3: "MNT: плюс в 2024, 2025, 2026",
    B4: "MNT: издержки ×2 и опоздание", C1: "Портфель 7x: ликвидаций не больше", C2: "Портфель 7x: просадка не больше", C3: "Портфель 7x: каждый год в плюсе",
    C4: "Портфель 7x: стрессы", C5: "Монте-Карло: пропуски входов", C6: "Итог не ниже 75 % старого", D1: "Устойчивость параметров", D2: "CPCV",
    D3: "Walk-forward", D4: "DSR", D5: "«Пустые» истории"};

  async function load(force) {
    if (!force && S.tab !== "archive") return;
    if (!force && Date.now() - X.at < 5 * 60e3 && X.d) return render();
    X.at = Date.now();
    try {
      const t = "?t=" + Math.floor(Date.now() / 300000);
      const got = await Promise.all(Object.values(FILES).map((f) => fetch(RAW + f + t, {cache: "no-store"}).then((r) => r.ok ? r.json() : null)));
      X.d = {s: got[0], v: got[1], a: got[2]}; X.err = got[0] ? "" : "нет данных";
    } catch (e) { X.err = e.message; }
    X.sig = "";
    render();
  }

  function body(d) {
    const s = d.s, v = d.v || {}, a = d.a;
    const row = (name, x, y) => `<tr><td>${name}</td><td class="r num"><b>${usd(x.final_usdt)}</b></td><td class="r num">${pc(x.maxdd_intra ?? x.maxdd)}</td>
      <td class="r num ${cls(x.worst_month)}">${pc(x.worst_month)}</td><td class="r num">${x.liquidations ?? "—"}</td><td class="r num">${x.profit_factor == null ? "—" : nf(x.profit_factor, 2)}</td>
      <td class="r num">${y ? usd(y.final_usdt) + " · " + (y.liquidations ?? "—") + " ликв." : "—"}</td></tr>`;
    const gates = Object.entries(v.gates || {}).map(([k, g]) => `<tr><td>${esc(NAMES[k] || k)}</td><td class="r">${g.pass ? "✓" : "✗"}</td><td class="dim">${esc(g.detail)}</td></tr>`).join("");
    const mnt = (n, x) => `<tr><td>${n}</td><td class="r num">${x.trades}</td><td class="r num">${pc(x.net)}</td><td class="r num">${nf(x.pf, 2)}</td><td class="r num">${pc(x.dd_intra)}</td></tr>`;
    const tot = a ? Object.values(a.per || {}).reduce((t, p) => { for (const k of ["live_trades", "entries_ok", "false_entries", "duplicates", "signals", "taken", "busy", "missed", "exits_same", "exits_diff", "parity_mismatch", "parity_signals"]) t[k] = (t[k] || 0) + (p[k] || 0); return t; }, {}) : null;
    return `<div class="dim" style="font-size:12.5px;line-height:1.55;margin-bottom:10px">
      Вся история Bybit до 06.12.2026, старт 1 000 USDT, общий кошелёк, 1/11 реализованного капитала на вход, все издержки, лимиты и ступени маржи,
      ликвидации, просадка внутри сделок. История не независима: годы Bybit — окно отбора обеих MNT (ChatGPT) и окно проверки наших стратегий.
      Правило замены записано до прогона (research/portfolio-audit/protocol.json). Прогон ${esc(s.run_id)}.</div>
      <div class="kv2"><div><span>Итог по правилу замены</span><b>${s.swap ? "пройдено — MNT заменена" : "не пройдено: " + esc((s.failed || []).join(", "))}</b><span class="num">${Object.values(v.gates || {}).filter((g) => g.pass).length} из ${Object.keys(v.gates || {}).length} проверок</span></div>
      <div><span>MNT отдельно, 1x: PF новой / старой</span><b class="num">${nf(s.mnt_new.pf, 2)} / ${nf(s.mnt_old.pf, 2)}</b><span class="num">просадка ${pc(s.mnt_new.dd_intra)} / ${pc(s.mnt_old.dd_intra)}</span></div>
      <div><span>CPCV: новая лучше старой вне выборки</span><b class="num">${nf((s.cpcv.p_new_beats_old_oos || 0) * 100, 0)} %</b><span class="num">PBO сетки ${nf((s.cpcv.pbo || 0) * 100, 0)} %</span></div>
      <div><span>DSR новой (сетка / поиск ChatGPT)</span><b class="num">${nf(s.dsr.new.grid.dsr, 3)} / ${nf(s.dsr.new.chatgpt.dsr, 3)}</b><span class="num">Sharpe в год ${nf(s.dsr.new.grid.sr_ann, 2)}</span></div></div>
      <h2 style="margin:14px 0 4px">Портфель <span class="sub">просадка — внутри сделок</span></h2>
      <table><thead><tr><th>Вариант</th><th class="r">Итог</th><th class="r">Просадка</th><th class="r">Худший месяц</th><th class="r">Ликвидаций</th><th class="r">PF</th><th class="r">8x: итог · ликвидаций</th></tr></thead>
      <tbody>${row("7x, старая MNT", s.old_7x, s.old_8x)}${row("7x, новая MNT", s.new_7x, s.new_8x)}</tbody></table>
      <h2 style="margin:14px 0 4px">MNT отдельно <span class="sub">1x, свечи Bybit 2h, все издержки</span></h2>
      <table><thead><tr><th></th><th class="r">Сделок</th><th class="r">Доход</th><th class="r">PF</th><th class="r">Просадка внутри сделок</th></tr></thead>
      <tbody>${mnt("новая: MACD 14/34/9 + ADX > 20, 2/2R/3", s.mnt_new)}${mnt("старая: MACD 18/48/9, 2,5/3R/3", s.mnt_old)}</tbody></table>
      <h2 style="margin:14px 0 4px">Правило замены</h2><table><tbody>${gates}</tbody></table>
      ${tot ? `<h2 style="margin:14px 0 4px">Аудит демо <span class="sub">сделки с ${esc(a.since)}, окончательные свечи Bybit</span></h2>
      <div class="dim">Сделок ${tot.live_trades} (ручных закрытий ${a.manual}); входов по сигналу ${tot.entries_ok}, без сигнала ${tot.false_entries}, повторных ${tot.duplicates};
      сигналов в периоды допуска ${tot.signals}: взято ${tot.taken}, монета занята ${tot.busy}, пропущено ${tot.missed}; выходов как у движка ${tot.exits_same}, иначе ${tot.exits_diff};
      сигналы бот ↔ движок: расхождений ${tot.parity_mismatch} из ${tot.parity_signals}.</div>` : ""}
      <h2 style="margin:14px 0 4px">Графики</h2>
      ${(s.charts || []).map((c) => `<img src="${RAW}research/portfolio-audit/${esc(c)}" style="max-width:100%;margin:4px 0;border-radius:6px" loading="lazy">`).join("")}`;
  }

  function render() {
    const el = $("#auditLab");
    if (!el) return;
    const sig = JSON.stringify([X.d && X.d.s && X.d.s.run_id, X.err]);
    if (sig === X.sig) return;
    X.sig = sig;
    el.innerHTML = X.d && X.d.s ? body(X.d) : `<div class="empty">${X.err ? "Перепроверка ещё не опубликована" : "Загрузка…"}</div>`;
  }

  function mount() {
    if ($("#auditLab")) return;
    const lb = $("#ptLab")?.closest("section") || $("#clLab")?.closest("section");
    if (!lb) return;
    lb.insertAdjacentHTML("beforebegin", `<section class="card c12" data-tab="archive">
      <h2>Перепроверка портфеля и аудит демо <span class="sub">старая и новая MNT, 7x и 8x, только просмотр</span></h2>
      <div id="auditLab"><div class="empty">Загрузка…</div></div></section>`);
    X.sig = "";
    if (S.tab === "archive") load(true).catch(() => {});
  }

  setInterval(() => { mount(); load(false).catch(() => {}); }, 3000);
})();

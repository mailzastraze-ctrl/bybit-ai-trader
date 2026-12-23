"use strict";

const byId = (id) => document.getElementById(id);
const symbol = byId("symbol");
const capital = byId("capital");
const refresh = byId("refresh");
const rules = {
  hold: "Купить и держать",
  momentum: "Моментум 30",
  reversion: "Возврат к средней 20",
};
const markets = Array.from(symbol.options, ({value}) => value);
const fmt = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 2});
const signed = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 3, signDisplay: "exceptZero"});
const usd = new Intl.NumberFormat("ru-RU", {minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero"});
const day = new Intl.DateTimeFormat("ru-RU", {day: "numeric", month: "short", timeZone: "UTC"});
const dateTime = new Intl.DateTimeFormat("ru-RU", {
  day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC",
});
const percent = (value) => signed.format(value * 100) + " %";
const tone = (value) => value > 0 ? "pos" : value < 0 ? "neg" : "";
let snapshot;
let expiry;
let historyRequest;
let activeSeries;

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function state(text, warning = false) {
  return el("p", "lab-state" + (warning ? " warn" : ""), text);
}

function tile(title, value, metric, rows, className = "") {
  const box = el("article", "lab-tile " + className);
  box.append(el("h3", "", title), el("strong", "num main-number " + tone(metric), value));
  if (rows.length) {
    const list = el("dl");
    for (const [label, item] of rows) {
      const row = el("div");
      row.append(el("dt", "", label), el("dd", "num", item));
      list.append(row);
    }
    box.append(list);
  }
  return box;
}

function table(headers) {
  const tab = el("table", "lab-rows");
  const heading = tab.createTHead().insertRow();
  for (const title of headers) {
    const cell = el("th", "", title);
    cell.scope = "col";
    heading.append(cell);
  }
  return [tab, tab.createTBody()];
}

function drawFunding() {
  const target = byId("funding-live");
  const stamped = byId("snapshot-time");
  target.replaceChildren();
  if (!snapshot?.available || snapshot.expires_ms <= Date.now()) {
    const message = snapshot?.available ? "Котировки устарели. Обновите рынок." : "Свежие котировки недоступны.";
    stamped.textContent = message;
    return;
  }
  stamped.textContent = "Снимок стакана · " + dateTime.format(snapshot.as_of_ms) + " UTC";
  const selected = snapshot.markets[symbol.value];
  if (selected) {
    const grid = el("div", "lab-grid");
    const amount = capital.valueAsNumber;
    const canEstimate = capital.validity.valid && Number.isFinite(amount);
    const covers = canEstimate && amount <= selected.max_capital;
    const onePayment = selected.one_payment_net * amount;
    grid.append(
      tile("Ставка ближайшей выплаты", percent(selected.rate), selected.rate, [
        ["Расчёты", dateTime.format(selected.next_ms) + " UTC"],
        ["Интервал", fmt.format(selected.interval_hours) + " ч"],
      ]),
      tile("Издержки входа и выхода", percent(selected.cost), -selected.cost, [
        ["Спред", percent(selected.spread)],
        ["Комиссии", percent(selected.fees)],
        ["Проскальзывание", percent(selected.slippage)],
      ]),
      tile("После одной выплаты", covers ? usd.format(onePayment) + " USDT" : "—", covers ? onePayment : 0, [
        ["Первый уровень до", fmt.format(selected.max_capital) + " USDT"],
        ["Выплат до окупаемости*", selected.payments_to_break_even === null ? "—" : fmt.format(selected.payments_to_break_even)],
      ]),
    );
    target.append(grid);
    if (canEstimate && !covers) {
      target.append(state("Капитал выше доступного объёма на первом уровне. Для него оценка в USDT недоступна.", true));
    } else if (!canEstimate) {
      target.append(state("Введите капитал от 1 до 1 000 000 USDT.", true));
    }
    target.append(el("p", "dim", "* При неизменной ставке и неизменных котировках. Издержки показаны от общего капитала."));
  } else {
    target.append(state("Для выбранного актива нет полного снимка двух рынков.", true));
  }

  const [tab, body] = table(["Актив", "Ставка", "Базис", "Издержки"]);
  tab.setAttribute("aria-label", "Сравнение активов по фандингу и издержкам");
  for (const key of markets) {
    const item = snapshot.markets[key];
    const row = body.insertRow();
    const chosen = key === symbol.value;
    row.className = chosen ? "selected" : "";
    const choice = el("button", "", key.replace("USDT", ""));
    choice.type = "button";
    choice.setAttribute("aria-pressed", String(chosen));
    choice.onclick = () => selectMarket(key);
    row.insertCell().append(choice);
    for (const value of [item?.rate, item?.basis, item?.cost]) {
      row.insertCell().textContent = Number.isFinite(value) ? percent(value) : "—";
    }
  }
  target.append(tab);
}

async function get(path, signal) {
  const response = await fetch(path, {cache: "no-store", signal});
  if (!response.ok) throw new Error("HTTP " + response.status);
  return response.json();
}

const searchScenarios = {
  null: "Ложное срабатывание",
  continuation: "Продолжение импульса",
  reversal: "Разворот",
};

function searchBar(label, stats, version) {
  const row = el("div", "search-bar");
  const bar = el("span", "search-track");
  const fill = el("span", version);
  fill.style.width = (100 * stats.markets / stats.total) + "%";
  bar.setAttribute("aria-hidden", "true");
  bar.append(fill);
  row.append(el("span", "", label), bar, el("span", "num", stats.markets + "/" + stats.total));
  return row;
}

function drawSearchReport(data) {
  const content = document.createDocumentFragment();
  for (const lab of data.labs) {
    const detail = el("details", "search-result");
    const speed = fmt.format(lab.old.ms) + " → " + fmt.format(lab.new.ms) + " мс";
    detail.append(el("summary", "", lab.name + " · " + speed));
    detail.append(el("p", "dim", lab.gate));
    const graph = el("div", "search-graph");
    for (const [key, label] of Object.entries(searchScenarios)) {
      const group = el("div", "");
      group.append(el("h3", "", label), searchBar("До", lab.old.scenarios[key], "before"),
        searchBar("После", lab.new.scenarios[key], "after"));
      graph.append(group);
    }
    detail.append(graph);
    const [metrics, body] = table(["Показатель", "До", "После"]);
    for (const [label, before, after] of [
      ["Проверено вариантов", lab.old.tested, lab.new.tested],
      ["Семейств, медиана", lab.old.families, lab.new.families],
      ["Кандидатов на продолжении", lab.old.scenarios.continuation.candidates, lab.new.scenarios.continuation.candidates],
      ["Кандидатов на развороте", lab.old.scenarios.reversal.candidates, lab.new.scenarios.reversal.candidates],
      ["Контрольные рынки с находкой, %", lab.old.scenarios.null.rate * 100, lab.new.scenarios.null.rate * 100],
    ]) {
      const row = body.insertRow();
      const header = el("th", "", label);
      header.scope = "row";
      row.append(header);
      row.insertCell().textContent = fmt.format(before);
      row.insertCell().textContent = fmt.format(after);
    }
    detail.append(metrics);
    if (lab.name === "Автолаб") {
      const timing = data.calendar_ms;
      detail.append(el("p", "dim", "Отдельный тест расчёта торговых сессий с холодного старта — " +
        fmt.format(timing.old) + " → " + fmt.format(timing.new) + " мс."));
    }
    content.append(detail);
  }
  byId("search-validation-results").replaceChildren(content);
}

async function loadSearchReport() {
  try {
    drawSearchReport(await get("/api/control-lab/search-validation"));
  } catch {
    byId("search-validation-results").replaceChildren(state("Результаты проверки лабораторий недоступны.", true));
  }
}

async function loadExamReport() {
  const target = byId("exam-validation-results");
  try {
    const data = await get("/api/control-lab/exam-validation");
    const content = document.createDocumentFragment();
    for (const group of data.groups) {
      const detail = el("details", "search-result");
      detail.append(el("summary", "", group.title), el("p", "dim", group.description));
      const [metrics, body] = table(["Показатель", "До", "После"]);
      for (const [label, before, after] of group.rows) {
        const row = body.insertRow();
        const header = el("th", "", label);
        header.scope = "row";
        row.append(header);
        row.insertCell().textContent = before;
        row.insertCell().textContent = after;
      }
      detail.append(metrics);
      content.append(detail);
    }
    target.replaceChildren(content);
  } catch {
    target.replaceChildren(state("Результаты проверки экзаменатора недоступны.", true));
  }
}

const shadowArms = {
  fixed: ["Фиксированный", "#72a7ff"],
  regime: ["Режим BTC", "#48c9aa"],
  rotation: ["Ротация", "#e5ac57"],
  both: ["Режим и ротация", "#c295ed"],
  calendar: ["Календарь", "#e7828b"],
  cash: ["Денежный контроль", "#9fa9ba"],
};
const shadowUrl = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/" +
  "main/research/stage4/forward-v1.json";
const utc = (time) => dateTime.format(new Date(time)) + " UTC";

function shadowMetrics(result) {
  const content = document.createDocumentFragment();
  const [tab, body] = table(["Портфель", "Чистая доходн.", "PF", "Просадка", "Закрыто", "За 30 дней"]);
  tab.setAttribute("aria-label", "Портфели при двойных издержках");
  for (const [key, [name]] of Object.entries(shadowArms)) {
    const m = result.arms[key].metrics;
    const row = body.insertRow();
    const header = el("th", "", name);
    header.scope = "row";
    row.append(header);
    const pf = m.pf === null ? (m.winning_pnl > 0 ? "∞" : "—") : fmt.format(m.pf);
    for (const value of [percent(m.ret), pf, percent(m.dd), fmt.format(m.closed), fmt.format(m.per_30d)]) {
      row.insertCell().textContent = value;
    }
  }
  const wrap = el("div", "shadow-table");
  wrap.append(tab);
  content.append(wrap);

  const detail = el("details");
  detail.append(el("summary", "", "График капитала и решения портфелей"));
  const legend = el("div", "shadow-legend dim");
  const canvas = el("canvas", "shadow-curve");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Изменение капитала по дням UTC");
  const series = Object.entries(shadowArms).map(([key, [name, color]]) => {
    const item = el("span", "", name);
    item.style.setProperty("--series", color);
    legend.append(item);
    return {color, curve: result.arms[key].daily.map(([, value], day) => ({day, return: value.ret}))};
  });
  new ResizeObserver(() => paintChart(canvas, series, Math.max(1, Math.floor(result.days)))).observe(canvas);
  const [decisions, decisionRows] = table(["Портфель", "Открыто на срезе", "Замен", "Входов отклонено"]);
  for (const [key, [name]] of Object.entries(shadowArms)) {
    const m = result.arms[key].metrics;
    const row = decisionRows.insertRow();
    for (const value of [name, m.open, m.switches, m.blocked]) row.insertCell().textContent = value;
  }
  detail.append(legend, canvas, decisions);
  content.append(detail);

  const estimate = Object.entries(result.intervals);
  if (!estimate.length) {
    content.append(el("p", "dim", "Для оценки неопределённости требуется 42 полных суток. " +
      "Промежуточные значения описывают наблюдавшийся период."));
  } else {
    const bounds = el("details");
    bounds.append(el("summary", "", "Интервалы разницы с фиксированным портфелем"));
    const [intervalTable, intervalRows] = table(["Портфель", "Блоки 7 дней", "Блоки 14 дней"]);
    for (const [key, intervals] of estimate) {
      const row = intervalRows.insertRow();
      row.insertCell().textContent = shadowArms[key][0];
      for (const block of ["7", "14"]) row.insertCell().textContent = intervals[block].map(percent).join(" … ");
    }
    bounds.append(el("p", "dim", "Разница средней дневной лог-доходности. Для режима и ротации интервалы 97,5%, " +
      "для остальных сравнений 95%."), intervalTable);
    content.append(bounds);
  }
  return content;
}

async function loadShadowForward() {
  const target = byId("shadow-forward");
  try {
    const record = await get(shadowUrl);
    if (record.id !== "shadow-adaptation-v1") throw new Error("Unknown protocol");
    const {result} = record;
    const statuses = {registered: "Протокол зарегистрирован", running: "Форвард идёт", complete: "Окно завершено"};
    target.replaceChildren(el("p", "lab-state", statuses[record.status] + " · " +
      utc(record.from) + " — " + utc(record.until)));
    target.append(el("p", "dim", "Данные тени по " + utc(record.source_through) + "."));
    if (record.status !== "complete" && Date.now() - Date.parse(record.source_through) > 6 * 3600000) {
      target.append(state("Данные старше шести часов. Показана последняя опубликованная запись.", true));
    }
    if (result) target.append(shadowMetrics(result));
    else target.append(el("p", "dim", "Метрики появятся после первого полного дня UTC."));
  } catch {
    target.replaceChildren(state("Запись форварда недоступна.", true));
  }
}

let pilotLoaded = false;
byId("shadow-pilot").addEventListener("toggle", async () => {
  if (!byId("shadow-pilot").open || pilotLoaded) return;
  pilotLoaded = true;
  const target = byId("shadow-pilot-results");
  target.replaceChildren(state("Загрузка исторического прогона…"));
  try {
    const result = await get("/api/control-lab/shadow-pilot");
    target.replaceChildren(
      el("p", "dim", utc(result.from) + " — " + utc(result.through) + " · " +
        result.coverage + " рынков, " + result.recipes + " рецептов."),
      shadowMetrics(result),
    );
  } catch {
    pilotLoaded = false;
    target.replaceChildren(state("Исторический прогон недоступен.", true));
  }
});

async function loadFunding() {
  if (refresh.disabled) return;
  refresh.disabled = true;
  byId("snapshot-time").textContent = "Обновляем котировки…";
  try {
    snapshot = await get("/api/control-lab/funding");
  } catch {
    snapshot = null;
  } finally {
    clearTimeout(expiry);
    if (snapshot?.available) {
      expiry = setTimeout(drawFunding, Math.max(0, snapshot.expires_ms - Date.now()) + 20);
    }
    drawFunding();
    refresh.disabled = false;
  }
}

function drawHedge(windows, errors) {
  const target = byId("hedge-history");
  target.replaceChildren();
  const grid = el("div", "lab-grid duo");
  const [coverage, rows] = table(["Окно", "Свечи mark price", "Макс. рост от входа"]);
  coverage.setAttribute("aria-label", "Покрытие часовых свечей и движение mark price");
  const reasons = {
    mark_gap: "Пробел в часовых свечах mark price.",
    margin_exhausted: "Движение mark price могло исчерпать маржу шорта.",
  };
  for (const days of [7, 30]) {
    const w = windows?.[days];
    if (!w) {
      const unavailable = tile(days + " дней", "Нет оценки", 0, []);
      unavailable.append(el("p", "dim", reasons[errors?.[days]] || "Неполные данные или недоступен источник."));
      grid.append(unavailable);
      continue;
    }
    grid.append(tile(days + " дней · " + w.payments + " выплат", percent(w.return), w.return, [
      ["Фандинг · плюс " + w.positive_payments + "/" + w.payments, percent(w.funding)],
      ["Изменение базиса", percent(w.basis)],
      ["Комиссии и проскальзывание", percent(-w.fees - w.slippage)],
      ["При двойных издержках", percent(w.stress_return)],
    ]));
    const row = rows.insertRow();
    for (const value of [
      days + " дней",
      w.mark_hours === undefined ? "—" : fmt.format(w.mark_hours) + " из " + fmt.format(days * 24),
      Number.isFinite(w.max_mark_rise) ? percent(w.max_mark_rise) : "—",
    ]) row.insertCell().textContent = value;
  }
  target.append(grid);
  byId("hedge-coverage-rows").replaceChildren(coverage);
  byId("hedge-coverage").hidden = !rows.rows.length;
}

function paintChart(canvas, series, days) {
  const ctx = canvas.getContext("2d");
  const {width, height} = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const scale = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  ctx.scale(scale, scale);
  const style = getComputedStyle(canvas);
  const points = series.flatMap(({curve}) => curve.map((p) => p.return));
  const min = Math.min(-0.01, ...points);
  const max = Math.max(0.01, ...points);
  const x = (day) => 60 + day / days * (width - 68);
  const y = (value) => 11 + (max - value) / (max - min) * (height - 26);
  ctx.font = "11px system-ui";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  ctx.fillStyle = style.getPropertyValue("--text-2");
  ctx.strokeStyle = style.getPropertyValue("--line-2");
  for (const value of [min, ...(y(0) > 29 && y(0) < height - 32 ? [0] : []), max]) {
    ctx.beginPath();
    ctx.moveTo(x(0), y(value));
    ctx.lineTo(x(days), y(value));
    ctx.stroke();
    ctx.fillText(percent(value), x(0) - 6, y(value));
  }
  for (const {color, curve} of series) {
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.moveTo(x(0), y(0));
    for (const point of curve) ctx.lineTo(x(point.day), y(point.return));
    ctx.stroke();
  }
}


function drawChart() {
  if (!activeSeries) return;
  const canvas = byId("chart");
  const style = getComputedStyle(canvas);
  const series = Object.keys(rules).map((key) => ({
    color: style.getPropertyValue("--" + key), curve: activeSeries[key].curve,
  }));
  paintChart(canvas, series, 360);
}

function drawBenchmarks(data) {
  const status = byId("bench-status");
  const grid = el("div", "lab-grid");
  const period = byId("period");
  if (!data) {
    status.hidden = false;
    status.textContent = "Нет полного ряда из 360 дней и периода прогрева.";
    return;
  }
  status.hidden = true;
  period.textContent = day.format(data.start_ms) + " – " + day.format(data.end_ms) + " UTC · спот";
  for (const [key, label] of Object.entries(rules)) {
    const r = data.rules[key];
    grid.append(tile(label, percent(r.return), r.return, [
      ["Просадка", percent(-r.drawdown)],
      ["Сделок", fmt.format(r.closed_trades)],
      ["Дней в позиции", percent(r.exposure)],
      ["Профит-фактор", r.profit_factor === null ? "—" : fmt.format(r.profit_factor)],
      ["При двойных издержках", percent(r.stress_return)],
    ], "rule " + key));
  }
  byId("baseline-metrics").replaceChildren(grid);
  const [tab, body] = table(["Окно UTC", "Держать", "Моментум", "Возврат"]);
  tab.setAttribute("aria-label", "Доходность в четырёх 90-дневных окнах");
  const windowMs = 90 * 24 * 60 * 60 * 1000;
  data.rules.hold.blocks.forEach((_, i) => {
    const row = body.insertRow();
    row.insertCell().textContent = day.format(data.start_ms + windowMs * i) + " – " + day.format(data.start_ms + windowMs * (i + 1));
    for (const key of Object.keys(rules)) {
      const value = data.rules[key].blocks[i].return;
      const cell = row.insertCell();
      cell.textContent = percent(value);
      cell.className = tone(value);
    }
  });
  byId("blocks").replaceChildren(tab);
  byId("block-details").hidden = false;
  activeSeries = data.rules;
  byId("chart-wrap").hidden = false;
  drawChart();
}

async function loadHistory() {
  historyRequest?.abort();
  const request = new AbortController();
  historyRequest = request;
  const status = byId("bench-status");
  status.hidden = false;
  status.textContent = "Загрузка истории…";
  byId("period").textContent = "360 дней · дневные свечи UTC";
  byId("hedge-history").replaceChildren(state("Загрузка истории…"));
  byId("hedge-coverage").hidden = true;
  byId("baseline-metrics").replaceChildren();
  byId("block-details").hidden = true;
  byId("chart-wrap").hidden = true;
  activeSeries = null;
  try {
    const data = await get("/api/control-lab/history?symbol=" + encodeURIComponent(symbol.value), request.signal);
    if (request.signal.aborted) return;
    drawHedge(data.hedge, data.hedge_errors);
    drawBenchmarks(data.benchmarks);
  } catch {
    if (request.signal.aborted) return;
    status.textContent = "История недоступна. Попробуйте обновить страницу.";
    byId("hedge-history").replaceChildren(state("История недоступна.", true));
  }
}

function selectMarket(key) {
  symbol.value = key;
  const url = new URL(location.href);
  url.searchParams.set("symbol", key);
  history.replaceState(null, "", url);
  if (snapshot) drawFunding();
  loadHistory();
}

const initial = new URLSearchParams(location.search).get("symbol");
if (markets.includes(initial)) symbol.value = initial;
symbol.addEventListener("change", () => selectMarket(symbol.value));
capital.addEventListener("input", drawFunding);
refresh.addEventListener("click", loadFunding);
new ResizeObserver(drawChart).observe(byId("chart"));
loadFunding();
loadHistory();
setInterval(() => {
  if (document.visibilityState === "visible") loadFunding();
}, 60_000);

loadSearchReport();
loadExamReport();
loadShadowForward();

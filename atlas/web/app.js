"use strict";

const el = id => document.getElementById(id);
const integers = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 0});
const decimals = [0, 1, 2, 3, 4].map(digits => new Intl.NumberFormat("ru-RU", {
  minimumFractionDigits: digits, maximumFractionDigits: digits
}));
const int = value => integers.format(value);
const num = (value, digits = 2) => decimals[digits].format(value);
const pct = (value, sign = false) => (sign && value > 0 ? "+" : "") + num(value * 100, 1) + "%";
const pf = value => value >= 999 ? "≥999" : num(value);
const date = (value, compact = false) => new Intl.DateTimeFormat("ru-RU", {
  timeZone: "UTC", day: "2-digit", month: "2-digit", ...(compact ? {} : {year: "numeric"})
}).format(value);
const signClass = value => value > 0 ? "positive" : value < 0 ? "negative" : "";
const day = 86400000;
const collator = new Intl.Collator("ru-RU", {numeric: true});
const outcomes = {
  passed: {label: "Допуск получен", css: "badge-pass", priority: 0},
  forward: {label: "Нужен форвард", css: "badge-forward", priority: 1},
  partial: {label: "Неполный год", css: "badge-partial", priority: 2},
  failed: {label: "Условия не выполнены", css: "badge-fail", priority: 3},
  training: {label: "Отбор на истории", css: "badge-training", priority: 4}
};
const outcome = f => outcomes[f.outcome];
const columnsForQuarter = [
  {key: "return", label: "Доходность Q4", format: v => pct(v, true), signed: true},
  {key: "pf", label: "PF Q4", format: pf},
  {key: "trades", label: "Сделки Q4", format: int},
  {key: "drawdown", label: "Просадка Q4", format: pct, ascending: true}
].map(c => ({...c, key: `q4-${c.key}`, numeric: true, value: f => f.preview ? null : f.quarters[3][c.key]}));
const columnsForPeriod = [
  {key: "return", label: "Доходность · период", format: v => pct(v, true), signed: true},
  {key: "pf", label: "PF · период", format: pf},
  {key: "rate", label: "Сделок/мес.", format: v => num(v, 1)},
  {key: "drawdown", label: "Просадка · период", format: pct, ascending: true}
].map(c => ({...c, key: `period-${c.key}`, numeric: true, value: f => f.annual[c.key]}));
const identityColumns = [
  {key: "symbol", label: "Контракт", value: f => f.symbol, ascending: true},
  {key: "family", label: "Стратегия", value: f => f.rule.family, ascending: true},
  {key: "frame", label: "ТФ", value: f => f.frame, format: v => v + " мин", numeric: true, ascending: true}
];
const statusColumn = {key: "outcome", label: "Проверка", value: f => outcome(f).priority, ascending: true};
const filters = [
  {view: "q4", button: "q4Results", count: "q4Count", matches: f => !f.preview,
    empty: "В этом запуске ещё нет результатов Q4."},
  {view: "all", button: "all", count: "allCount", matches: () => true, empty: "Пока нет кандидатов."},
  {view: "forward", button: "forward", count: "forwardCount", matches: f => f.outcome === "forward",
    empty: "Пока нет кандидатов, у которых единственное препятствие к допуску — значимость Q4."},
  {view: "approved", button: "approved", count: "approvedCount", matches: f => f.passed,
    empty: "В этом запуске нет кандидатов, прошедших все проверки."}
];
const orders = {
  all: {key: "period-return", direction: -1},
  q4: {key: "q4-return", direction: -1},
  forward: {key: "q4-return", direction: -1},
  approved: {key: "q4-return", direction: -1},
  quarters: {key: "quarter", direction: 1},
  folds: {key: "test", direction: 1}
};
const periodMetrics = [
  {key: "return", label: "Доходность", format: v => pct(v, true), signed: true},
  {key: "pf", label: "PF", format: pf},
  {key: "trades", label: "Сделки", format: int},
  {key: "drawdown", label: "Просадка", format: pct, ascending: true}
].map(c => ({...c, numeric: true, value: r => r.result?.[c.key]}));
const quarterColumns = [{key: "quarter", label: "Период UTC", value: q => q.index, ascending: true}, ...periodMetrics];
const foldColumns = [{key: "test", label: "Подбор → тест", value: fold => fold.test, ascending: true}, ...periodMetrics.slice(0, 3)];

let report, selected, view = "all", firstState = true, incoming = false, timer, closed = false;
let formError = "", reportKey = "", reviewed = false, viewPicked = false, rowsKey = "", detailsKey = "";
let pointer = null, hit = null;

function sortedRows(rows, columns, order) {
  const {value} = columns.find(c => c.key === order.key);
  return rows.slice().sort((a, b) => {
    const left = value(a), right = value(b);
    if (left == null) return right == null ? 0 : 1;
    if (right == null) return -1;
    return order.direction * (typeof left === "number" ? left - right : collator.compare(left, right));
  });
}

function renderHeaders(id, columns, order, refresh) {
  const row = el(id);
  const signature = [...columns.map(c => c.key), order.key, order.direction].join("/");
  if (row.dataset.signature === signature) return;
  row.dataset.signature = signature;
  const focused = row.contains(document.activeElement) ? document.activeElement.dataset.sort : "";
  let focusTarget;
  row.replaceChildren(...columns.map(c => {
    const th = document.createElement("th");
    th.scope = "col";
    if (c.numeric) th.className = "numeric";
    const active = order.key === c.key;
    if (active) th.setAttribute("aria-sort", order.direction > 0 ? "ascending" : "descending");
    const button = document.createElement("button");
    button.className = "sort-header";
    button.type = "button";
    button.dataset.sort = c.key;
    const arrow = document.createElement("span");
    arrow.setAttribute("aria-hidden", "true");
    arrow.textContent = active ? (order.direction > 0 ? "↑" : "↓") : "↕";
    button.append(c.label, arrow);
    button.addEventListener("click", () => {
      order.direction = order.key === c.key ? -order.direction : c.ascending ? 1 : -1;
      order.key = c.key;
      refresh();
    });
    if (focused === c.key) focusTarget = button;
    th.append(button);
    return th;
  }));
  focusTarget?.focus({preventScroll: true});
}

function metricCell(row, c, v) {
  const value = c.value(v);
  return cell(row, value == null ? "—" : c.format ? c.format(value) : value,
    [c.numeric ? "numeric" : "", c.signed ? signClass(value) : "", value == null ? "missing" : ""].filter(Boolean).join(" "));
}

function cell(row, value, css) {
  const td = document.createElement("td");
  td.textContent = value;
  if (css) td.className = css;
  row.append(td);
  return td;
}

function listText(parent, values) {
  parent.replaceChildren(...values.map(value => {
    const li = document.createElement("li");
    li.textContent = value;
    return li;
  }));
}

function candidates() {
  const rows = report?.results.flatMap(result => result.findings ?? []) ?? [];
  const audited = new Set(rows.filter(f => !f.preview).map(f => f.id));
  return rows.filter(f => !f.preview || !audited.has(f.id.replace(/-fit$/, "")));
}

function renderQ4(state) {
  const r = state.report;
  const available = r?.results.filter(row => row.data.bars > 0 && !row.error) ?? [];
  const examined = available.filter(row => row.examined);
  const findings = examined.flatMap(row => row.findings.filter(f => !f.preview));
  const pending = available.filter(row => !row.examined);
  const auditing = state.progress.phase === "audit" && state.running;
  const period = el("q4Dates");
  period.hidden = !r?.window[3];
  period.textContent = r?.window[3] ? date(r.window[3]) + " — " + date(r.window[4] - day) + " UTC" : "";
  el("openQ4").hidden = findings.length === 0;
  el("audit").hidden = findings.length > 0 && pending.length === 0;
  el("audit").disabled = closed || state.running || !pending.some(row => row.search.tested > 0);
  el("audit").textContent = auditing ? "Считаются сделки Q4" : "Рассчитать Q4";
  let message;
  if (auditing) {
    message = "Считаются сделки за последние три месяца.";
  } else if (findings.length) {
    message = int(findings.length) + " кандидатов проверено на Q4.";
    if (pending.length && state.running) message += " Подбор остальных кандидатов продолжается.";
  } else if (pending.some(row => row.q4Note)) {
    message = pending.length === 1 ? pending[0].q4Note + "." : "Отбор кандидатов для Q4 продолжается.";
  } else if (r && !available.length) {
    message = "Для расчёта Q4 нужна загруженная история и кандидаты. Проверьте сведения по контрактам.";
  } else {
    message = "После отбора Atlas автоматически рассчитает сделки за последние три месяца.";
  }
  if (el("q4Status").textContent !== message) el("q4Status").textContent = message;
}

function renderKpis(state) {
  const running = state.running;
  const r = state.report;
  el("kpis").hidden = !running && !r?.covered;
  if (!running && !r?.covered) return;
  const dataSources = r?.results.filter(row => row.data.bars) ?? [];
  const speed = running ? state.progress.rate : r.tested / Math.max(.001,
    r.results.reduce((sum, row) => sum + row.search.seconds, 0));
  el("tested").textContent = int(r?.tested ?? 0) || "0";
  el("active").textContent = r ? "Отсеяно " + int(r.pruned) + " · совпало " + int(r.duplicates + (r.legacySkipped || 0)) : "Подготовка потока конфигураций";
  el("passed").textContent = r ? int(r.passed) : "—";
  el("candidates").textContent = r ? int(r.results.reduce((sum,row) => sum + row.findings.filter(f => !f.preview).length, 0)) + " проверено на Q4" : "Ожидается квартал 4";
  el("speed").textContent = speed > 0 ? int(speed) : "—";
  el("cpu").textContent = r ? "конфигураций/с · потоки " + int(r.workers) : "конфигураций/с";
  el("candles").textContent = dataSources.length ? int(dataSources.reduce((sum,row) => sum + row.data.bars, 0)) : "—";
  el("funding").textContent = dataSources.length ? int(dataSources.reduce((sum,row) => sum + row.data.fundingEvents, 0)) + " выплат funding" : "Торговые и mark-свечи";
}

function renderReport(r) {
  report = r;
  el("dashboard").hidden = !r;
  el("dateWindow").hidden = !r;
  if (!r) return;
  const ok = r.results.filter(row => row.search.tested > 0);
  const start = ok.length ? Math.min(...ok.map(row => row.data.availableFrom)) : r.window[0];
  el("dates").textContent = date(start) + " — " + date(r.window[4] - day);
  const total = candidates().length;
  const audited = candidates().filter(f => !f.preview);
  if (audited.length && !reviewed && !viewPicked) {
    view = "q4";
    selected = undefined;
  }
  if (!audited.length && view === "q4") view = "all";
  reviewed = audited.length > 0;
  el("q4Results").disabled = !audited.length;
  el("outcome").textContent = audited.length ?
    "Список для независимой проверки фиксируется один раз на контракт и окно." :
    total ? "Подбор идёт на обучающих кварталах. Q4 рассчитывается после фиксации списка." : "";
  el("markets").replaceChildren(...r.results.map(row => {
    const entry = document.createElement("div");
    entry.className = "market" + (row.error ? " market-error" : "");
    const symbol = document.createElement("strong");
    symbol.textContent = row.symbol;
    const quarters = row.data.partial ? "Q2–Q3" : "Q1–Q3";
    let note = row.error?.replace(row.symbol + ": ", "") ?? row.notice;
    if (!note) {
      note = int(row.search.eligible) + " прошли отбор на " + quarters + " · " + row.findings.filter(f=>!f.preview).length + " проверено на Q4";
      if (row.data.partial) {
        note = date(row.data.availableFrom) + "–" + date(r.window[4] - day) +
          " · " + row.data.days + " дн. · предварительно · " + note;
      }
    }
    entry.append(symbol, document.createTextNode(" · " + note));
    return entry;
  }));
  el("findingsPanel").hidden = total === 0;
  renderRows();
}

function renderRows() {
  const rows = candidates();
  const filter = filters.find(f => f.view === view);
  const metrics = view === "all" ? [...columnsForPeriod, ...columnsForQuarter.slice(0, 2)] : columnsForQuarter;
  const columns = [...identityColumns, ...metrics, statusColumn];
  const shown = sortedRows(rows.filter(filter.matches), columns, orders[view]);
  renderHeaders("candidateHeaders", columns, orders[view], renderRows);
  el("emptyFilter").hidden = shown.length !== 0 || rows.length === 0;
  el("emptyFilter").textContent = filter.empty;
  el("listCount").textContent = int(shown.length) + " из " + int(rows.length);
  el("openDetails").hidden = shown.length === 0;
  for (const tab of filters) {
    const checked = tab === filter;
    el(tab.button).classList.toggle("selected", checked);
    el(tab.button).setAttribute("aria-pressed", checked);
    el(tab.count).textContent = int(rows.filter(tab.matches).length);
  }
  const next = shown.some(f => f.id === selected) ? selected : shown[0]?.id;
  const key = JSON.stringify([view, shown.map(f => [f.id, ...columns.map(c => c.value(f)), f.reasons])]);
  const body = el("rows");
  if (key !== rowsKey) {
    rowsKey = key;
    const focused = body.contains(document.activeElement) ? document.activeElement.closest("tr")?.dataset.id : "";
    body.replaceChildren(...shown.map(f => candidateRow(f, metrics)));
    if (focused) [...body.rows].find(row => row.dataset.id === focused)?.querySelector("button").focus({preventScroll: true});
  }
  selectCandidate(next);
}

function candidateRow(f, metrics) {
  const row = document.createElement("tr");
  row.className = "result";
  row.dataset.id = f.id;
  const first = cell(row, "");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "pick";
  button.textContent = f.symbol;
  const side = document.createElement("span");
  side.className = "side";
  side.textContent = f.side > 0 ? "LONG" : "SHORT";
  button.setAttribute("aria-label", [f.symbol, side.textContent, f.rule.family, f.frame + " мин"].join(", "));
  first.append(button, side);
  row.addEventListener("click", () => selectCandidate(f.id));
  cell(row, f.rule.family, "family-name");
  metricCell(row, identityColumns[2], f);
  for (const c of metrics) metricCell(row, c, f);
  const result = outcome(f);
  const status = cell(row, "", "outcome");
  const badge = document.createElement("span");
  badge.className = "outcome-badge " + result.css;
  badge.textContent = result.label;
  status.append(badge);
  if (f.reasons?.length) {
    const reason = document.createElement("small");
    reason.className = "outcome-reason";
    reason.textContent = f.outcome === "forward" ? "Блочный тест Q4" : f.reasons[0];
    status.title = f.reasons.join("\n");
    status.append(reason);
  }
  return row;
}

function selectCandidate(id) {
  if (selected !== id) pointer = null;
  selected = id;
  for (const row of el("rows").rows) {
    const current = row.dataset.id === id;
    row.classList.toggle("current", current);
    row.querySelector("button").setAttribute("aria-pressed", current);
  }
  const f = candidates().find(row => row.id === selected);
  const key = f ? JSON.stringify([view, report.window, f]) : "";
  if (key !== detailsKey) {
    detailsKey = key;
    renderDetails(f);
  }
}

function chartSeries(f) {
  const start = report.window[3];
  if (view !== "all" && !f.preview) {
    if (f.q4Curve?.length > 1) return {values: f.q4Curve, origin: start, q4: true};
    const first = Math.round((start - f.availableFrom) / day);
    const base = f.curve[first];
    if (base > 0 && first < f.curve.length - 1) {
      return {values: f.curve.slice(first).map(v => v / base), origin: start, q4: true};
    }
  }
  return {values: f.curve, origin: f.availableFrom, q4: false};
}

function renderDetails(f) {
  el("details").hidden = !f;
  if (!f) return;
  const rule = f.rule;
  el("detailTitle").textContent = f.symbol + " · " + f.frame + " мин · " + rule.family;
  el("detailRule").textContent = rule.filter + " · период " + rule.length + " · уровень " +
    num(rule.level) + " · стоп " + num(rule.stopATR) + " ATR · тейк " + num(rule.targetATR) +
    " ATR · до " + rule.maxBars + " баров";
  el("pine").href = "api/pine/" + f.id;
  el("pine").hidden = f.preview;
  const quarterOnly = chartSeries(f).q4;
  const growth = quarterOnly ? f.quarters[3].return : f.annual.return;
  el("chartTitle").textContent = quarterOnly ? "Кривая капитала · Q4" : "Кривая капитала за период";
  el("qLegend").hidden = f.preview || quarterOnly;
  el("annualReturn").textContent = pct(growth, true);
  el("annualReturn").className = signClass(growth);
  el("verdict").className = outcome(f).css;
  el("verdict").textContent = outcome(f).label;
  const verdictDetail = f.outcome === "forward" ? "Для повторной проверки нужны новые данные и те же параметры." :
    f.preview ? "Один список на Q4 фиксируется заранее для каждого контракта. После расчёта новые находки видны в отборе." : "";
  el("verdictDetail").hidden = !verdictDetail;
  el("verdictDetail").textContent = verdictDetail;
  listText(el("reasons"), f.reasons ?? []);
  const values = [];
  if (!f.preview) {
    values.push(
      ["Устойчивые параметры", f.stable + " из " + f.neighbors],
      ["Прибыльные месяцы в Q4", f.positiveMonths + " из 3"],
      ["Сделок в месяц · Q4", num(f.quarters[3].rate, 1)],
      ["Q4 при повышенных издержках", pct(f.stress.return, true)],
      ["Блочный тест · исходное p", num(f.p, 4)],
      ["Блочный тест · p с поправкой", num(f.adjustedP, 4) + " / ≤0,05", f.adjustedP > 0.05 ? "badge-fail" : "badge-pass"],
      ["Запланировано проверок Q4", f.auditSlots ? int(f.auditSlots) : "—"]
    );
  }
  values.push(
    ["Комиссия / проскальзывание · период", pct(f.fees) + " / " + pct(f.slippage)],
    ["Вклад funding · период", pct(f.funding, true)]
  );
  el("auditStats").replaceChildren(...values.flatMap(([name, value, css]) => {
    const dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = name;
    dd.textContent = value;
    if (css) dd.className = css;
    return [dt, dd];
  }));
  renderQuarters(f);
  renderFolds(f);
  requestAnimationFrame(draw);
}

function renderQuarters(f = candidates().find(row => row.id === selected)) {
  renderHeaders("quarterHeaders", quarterColumns, orders.quarters, renderQuarters);
  const rows = f.quarters.map((q, i) => {
    const begin = Math.max(f.availableFrom, report.window[i]);
    const end = report.window[i + 1];
    const available = begin < end && !(i === 3 && f.preview);
    return {index: i, begin, end, result: available ? q : null};
  });
  el("quarters").replaceChildren(...sortedRows(rows, quarterColumns, orders.quarters).map(q => {
    const tr = document.createElement("tr");
    if (q.index === 3) tr.className = "q4";
    const range = q.begin < q.end ? date(q.begin, true) + " — " + date(q.end - day, true) : "нет свечей";
    const period = cell(tr, "Q" + (q.index + 1) + " · " + range);
    if (q.result && q.begin > report.window[q.index]) {
      const note = document.createElement("small");
      note.className = "coverage-note";
      note.textContent = "Неполный квартал";
      period.append(note);
    }
    for (const c of periodMetrics) metricCell(tr, c, q);
    return tr;
  }));
}

function renderFolds(f = candidates().find(row => row.id === selected)) {
  const rows = f.folds ?? [];
  el("noFolds").hidden = rows.length > 0;
  renderHeaders("foldHeaders", foldColumns, orders.folds, renderFolds);
  el("folds").replaceChildren(...sortedRows(rows, foldColumns, orders.folds).map(fold => {
    const row = document.createElement("tr");
    const rule = fold.rule;
    row.title = rule.family + " · " + rule.filter + " · " + rule.length + " / " + rule.level +
      " · ATR " + rule.stopATR + " / " + rule.targetATR + " · " + rule.maxBars + " баров";
    cell(row, "Q" + fold.train + " → Q" + fold.test);
    for (const c of foldColumns.slice(1)) metricCell(row, c, fold);
    return row;
  }));
}

function draw() {
  const canvas = el("chart");
  const f = candidates().find(row => row.id === selected);
  if (!f || el("details").hidden) {
    el("tooltip").hidden = true;
    return;
  }
  const bounds = canvas.getBoundingClientRect(), w = bounds.width, h = bounds.height;
  if (!w || !h) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(w * ratio);
  canvas.height = Math.round(h * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const left = 52, right = w - 15, top = 20, bottom = h - 31;
  const series = chartSeries(f);
  const data = series.values.map(value => (value - 1) * 100);
  const lo = Math.min(0, ...data), hi = Math.max(0, ...data);
  const pad = Math.max(2, (hi - lo) * .085);
  const min = lo - pad, max = hi + pad;
  const x = index => left + index / (data.length - 1) * (right - left);
  const y = value => top + (max - value) / (max - min) * (bottom - top);
  const origin = series.origin;
  const q = report.window.map(t => (t - origin) / day);
  ctx.font = '11px "Segoe UI", sans-serif';
  if (!f.preview && !series.q4) {
    ctx.fillStyle = "#1b3450";
    ctx.fillRect(x(q[3]), top, right - x(q[3]), bottom - top);
    ctx.fillStyle = "#9fbedf";
    ctx.fillText("Q4", x(q[3]) + 6, top + 13);
  }
  for (let i = 0; i <= 5; i++) {
    const value = max - i * (max - min) / 5, yy = y(value);
    ctx.strokeStyle = "#2b3b51";
    ctx.beginPath(); ctx.moveTo(left, yy); ctx.lineTo(right, yy); ctx.stroke();
    ctx.fillStyle = "#9baec7";
    ctx.fillText(num(value, 0) + "%", 0, yy + 4);
  }
  const dates = [origin, ...report.window.filter(t => t > origin && t <= (f.through || report.window[4]))];
  let previous = -Infinity;
  for (const dayStamp of dates) {
    const xx = x((dayStamp - origin) / day);
    ctx.strokeStyle = "#354b68";
    ctx.beginPath(); ctx.moveTo(xx, top); ctx.lineTo(xx, bottom); ctx.stroke();
    const label = date(series.q4 && dayStamp === report.window[4] ? dayStamp - day : dayStamp, true);
    ctx.fillStyle = "#a4b6cf";
    const target = Math.max(left, Math.min(right - ctx.measureText(label).width, xx - 13));
    if (target - previous > 35) {
      ctx.fillText(label, target, h - 10);
      previous = target;
    }
  }
  const gradient = ctx.createLinearGradient(0, top, 0, bottom);
  gradient.addColorStop(0, "#75bbf74a");
  gradient.addColorStop(1, "#75bbf700");
  const trace = () => {
    ctx.beginPath(); ctx.moveTo(x(0), y(data[0]));
    for (let i = 1; i < data.length; i++) ctx.lineTo(x(i), y(data[i]));
  };
  trace();
  ctx.lineTo(right, bottom); ctx.lineTo(left, bottom); ctx.closePath();
  ctx.fillStyle = gradient; ctx.fill();
  trace(); ctx.strokeStyle = "#86caff"; ctx.lineWidth = 1.75; ctx.stroke();
  const tooltip = el("tooltip");
  tooltip.hidden = true;
  hit = {left, right, w};
  if (pointer === null || pointer < left || pointer > right) return;
  const i = Math.min(data.length - 1, Math.max(0, Math.round((pointer - left) / (right - left) * (data.length - 1))));
  ctx.strokeStyle = "#aac8ec"; ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(x(i), top); ctx.lineTo(x(i), bottom); ctx.stroke();
  ctx.fillStyle = "#d8edff";
  ctx.beginPath(); ctx.arc(x(i), y(data[i]), 4, 0, Math.PI * 2); ctx.fill();
  const dayIndex = series.q4 ? Math.max(0, i - 1) : i;
  tooltip.textContent = date(origin + dayIndex * day) + " · " + pct(data[i] / 100, true);
  tooltip.hidden = false;
  tooltip.style.left = Math.max(0, Math.min(hit.w - tooltip.offsetWidth, x(i) + 10)) + "px";
  tooltip.style.top = Math.max(0, y(data[i]) - 34) + "px";
}

function renderState(state) {
  const busy = state.running;
  const archived = !!state.archiveOnly;
  if (archived) {
    el("title").textContent = "Архив стратегий Atlas";
    el("overview").textContent = "Сохранённые результаты и экзамены Bybit.";
  }
  el("search").hidden = archived;
  el("start").disabled = archived || busy || closed;
  el("symbols").disabled = archived || busy || closed;
  const p = state.progress;
  const data = state.report;
  const covered = data?.covered ?? 0;
  el("start").firstChild.textContent = covered ? "Продолжить " : "Старт ";
  el("stop").hidden = !busy || p.phase === "audit";
  el("stop").disabled = p.phase === "pausing";
  el("refresh").hidden = busy || !data?.covered;
  el("runStatus").hidden = !p.phase || !!state.error && !busy;
  el("stateDetail").textContent = [p.symbol, p.detail].filter(Boolean).join(" · ");
  el("statePercent").textContent = covered ? int(covered) + " из " + int(data.space) : "";
  if(busy) el("bar").removeAttribute("value");
  el("bar").hidden = !busy;
  const error = state.error || formError;
  el("error").hidden = !error;
  el("error").textContent = error;
  el("eventPanel").hidden = !state.logs?.length;
  listText(el("logs"), state.logs ?? []);
  renderKpis(state);
  renderQ4(state);
  el("audit").hidden = archived;
  if (firstState && state.report && !el("symbols").value) el("symbols").value = state.report.symbols.join(" ");
  firstState = false;
  const key = data ? [data.started,data.finished,data.covered,data.passed,
    data.results.map(row=>[row.examined, row.q4Note, row.findings.map(f=>f.id).join(",")].join(":")).join("|")].join("/") : "";
  if (reportKey !== key) {
    if (!data || report?.window[4] !== data.window[4]) {
      view = "all";
      reviewed = false;
      viewPicked = false;
      selected = undefined;
    }
    reportKey=key;
    renderReport(data);
  }
}

async function poll() {
  if (incoming || closed) return;
  incoming = true;
  try {
    const response = await fetch("api/state", {cache: "no-store"});
    if (!response.ok) throw new Error("Локальный процесс не ответил.");
    renderState(await response.json());
  } catch {
    el("error").textContent = "Связь с приложением потеряна. Запустите Bybit Atlas снова.";
    el("error").hidden = false;
  } finally {
    incoming = false;
  }
}

async function post(path, data) {
  const response = await fetch("api/" + path, {
    method: "POST", headers: {"Content-Type": "application/json", "X-Atlas": "1"}, body: JSON.stringify(data ?? {})
  });
  if (!response.ok) throw new Error((await response.text()).trim());
}

function showError(error) {
  formError = error.message;
  el("error").textContent = formError;
  el("error").hidden = false;
}

el("search").addEventListener("submit", async event => {
  event.preventDefault();
  formError = "";
  el("error").hidden = true;
  el("start").disabled = true;
  try {
    await post("start", {symbols: el("symbols").value});
    await poll();
  } catch (error) {
    showError(error);
    el("start").disabled = false;
  }
});
el("audit").addEventListener("click",async()=>{
  formError="";
  try {await post("examine");await poll();}catch(error){showError(error);}
});
el("refresh").addEventListener("click",async()=>{
  formError="";
  try {await post("start",{symbols:el("symbols").value,refresh:true});await poll();}catch(error){showError(error);}
});
el("stop").addEventListener("click", async () => {
  try {await post("stop"); await poll();} catch (error) {showError(error);}
});
el("quit").addEventListener("click", async () => {
  try {
    await post("quit");
    closed = true;
    clearInterval(timer);
    el("symbols").disabled = true;
    el("start").disabled = true;
    el("quit").disabled = true;
    el("stop").hidden = true;
    el("runStatus").hidden = true;
    el("error").textContent = "Приложение закрыто. Можно закрыть это окно.";
    el("error").hidden = false;
    window.close();
  } catch (error) {
    showError(error);
  }
});
function chooseView(next) {
  view = next;
  viewPicked = true;
  el("findingsPanel").querySelector(".results-scroll").scrollTop = 0;
  renderRows();
}

for (const tab of filters) el(tab.button).addEventListener("click", () => chooseView(tab.view));
el("openQ4").addEventListener("click", () => {
  chooseView("q4");
  el("findingsPanel").scrollIntoView({block: "start"});
});
el("openDetails").addEventListener("click", () => el("details").scrollIntoView({block: "start"}));
el("chart").addEventListener("pointermove", event => {
  pointer = event.clientX - el("chart").getBoundingClientRect().left;
  draw();
});
el("chart").addEventListener("pointerleave", () => {pointer = null; draw();});
new ResizeObserver(() => requestAnimationFrame(draw)).observe(el("chartWrap"));
poll();
timer = setInterval(poll, 750);

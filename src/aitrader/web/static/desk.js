'use strict';

(() => {
  const root = document.querySelector('#desk-main');
  const dialog = document.querySelector('#strategy-dialog');
  const details = document.querySelector('#strategy-content');
  const status = document.querySelector('#desk-status');
  const publicRepo = 'https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/';
  const github = 'https://github.com/mailzastraze-ctrl/bybit-ai-trader/blob/main/';
  const day = 86_400_000, pageSize = 14;
  const memo = new Map(), candidates = new Map(), charts = new Map(), detailCharts = new Map();
  const screenNames = { home: 'Обзор', demo: 'Демо-торговля', strategies: 'Стратегии', shadow: 'Тень',
    research: 'Поиск и проверки', archive: 'Архив' };
  const methods = {
    macd: 'Пересечение MACD', macd_cross: 'Пересечение MACD', macd_adx: 'MACD с фильтром ADX',
    rsi_revert: 'RSI: возврат к среднему', zscore: 'Z-score: возврат к среднему', zscore_revert: 'Z-score: возврат к среднему',
    ema_cross: 'Пересечение EMA', trend_ema: 'Тренд EMA', bb_revert: 'Возврат к полосам Боллинджера',
    supertrend: 'SuperTrend', stoch: 'Стохастик', adx_di: 'ADX и пересечение DI', donchian: 'Пробой канала Дончиана',
    hma_trend: 'Разворот Hull MA', efficiency: 'Коэффициент эффективности Кауфмана',
    atlas_frozen: 'Коэффициент эффективности Кауфмана', funding_reversal: 'Перекос фандинга',
    tsmom: 'Ценовой импульс', squeeze_momentum: 'Прорыв после сжатия волатильности',
  };
  const explanations = {
    macd: 'Вход и выход определяются пересечениями MACD и сигнальной линии.',
    macd_cross: 'Вход и выход определяются пересечениями MACD и сигнальной линии.',
    macd_adx: 'Сигнал MACD используется при достаточной силе тренда по ADX.',
    rsi_revert: 'Стратегия ищет возврат RSI из зоны перепроданности или перекупленности.',
    zscore: 'Вход при отклонении цены от среднего. Размер отклонения измеряется в стандартных отклонениях.',
    ema_cross: 'Направление сделки задаёт пересечение быстрой и медленной скользящих EMA.',
    bb_revert: 'Сигнал возникает у внешней полосы Боллинджера при ожидании возврата к средней линии.',
    donchian: 'Вход при пробое максимума или минимума за заданное число свечей.',
    adx_di: 'Направление задаёт пересечение DI, силу тренда проверяет ADX.',
    efficiency: 'Правило использует коэффициент эффективности Кауфмана, направление и сохранённые фильтры.',
  };
  const reason = { stop_loss: 'Стоп', stoploss_on_exchange: 'Стоп на бирже', stop: 'Стоп', sl: 'Стоп', roi: 'Тейк-профит',
    tp: 'Тейк-профит', signal: 'Сигнал выхода', exit_signal: 'Сигнал выхода', time: 'Лимит времени',
    trail: 'Трейлинг', trailing_stop_loss: 'Трейлинг', end: 'На момент среза', liq: 'Ликвидация', force_exit: 'Принудительный выход' };
  const labels = { len: 'Период, свечей', period: 'Период', lower: 'Нижний порог', upper: 'Верхний порог',
    fast: 'Быстрый период', slow: 'Медленный период', signal: 'Сигнальный период', adx: 'Минимум ADX',
    trend: 'Период тренда', side: 'Направление', exitL: 'Порог выхода лонга', exitS: 'Порог выхода шорта',
    entry: 'Порог входа', exit: 'Порог выхода', level: 'Порог', mult: 'Множитель', sl: 'Стоп, ATR',
    tp: 'Тейк-профит, R', tp_atr: 'Тейк-профит, ATR', tr: 'Трейлинг, ATR', hold: 'Лимит удержания, свечей',
    frame: 'Таймфрейм, мин', filters: 'Фильтры', zero: 'Фильтр линии нуля', model: 'Модель' };
  const state = { view: null, version: 0, list: null, overview: null, period: 30,
    demoMode: 'roster', shadowMode: 'all', archiveMode: 'system', detail: null, plotId: 0 };

  const escape = s => String(s ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const number = n => n === null || n === undefined || n === '' || !Number.isFinite(Number(n)) ? null : Number(n);
  const fmt = (n, digits = 2) => number(n) === null ? '—' : Number(n).toLocaleString('ru-RU', { maximumFractionDigits: digits });
  const signed = (n, suffix, digits = 2) => number(n) === null ? '—' : `${n > 0 ? '+' : n < 0 ? '−' : ''}${fmt(Math.abs(Number(n)), digits)} ${suffix}`;
  const money = n => signed(n, 'USDT'), pct = n => signed(n, '%');
  const tone = n => n > 0 ? 'pos' : n < 0 ? 'neg' : '';
  const stamp = n => typeof n === 'number' ? n : Date.parse(n);
  const date = n => Number.isFinite(stamp(n)) ? new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium' }).format(stamp(n)) : '—';
  const datetime = n => Number.isFinite(stamp(n)) ? new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' }).format(stamp(n)) : '—';
  const coin = pair => String(pair || '').split('/')[0];
  const side = val => val === 'short' || val === -1 ? 'Шорт' : val === 'long' || val === 1 ? 'Лонг' : '';
  const values = value => Array.isArray(value) ? value : Object.values(value || {});
  const withSort = (rows, key) => rows.slice().sort((a, b) => (stamp(key(b)) || 0) - (stamp(key(a)) || 0));
  const api = (route, query) => route + '?' + new URLSearchParams(Object.entries(query).filter(([, v]) => v));
  const link = (label, href) => `<a class="action" href="${escape(href)}">${escape(label)}</a>`;
  const empty = message => `<p class="empty">${escape(message)}</p>`;
  const tile = (label, value, color = '', note = '') => `<div class="value-tile"><span>${escape(label)}</span><strong class="${color}">${escape(value)}</strong>${note ? `<small>${escape(note)}</small>` : ''}</div>`;
  const grid = (...tiles) => `<div class="value-grid">${tiles.join('')}</div>`;
  const section = (title, body, action = '') => `<section class="section"><div class="section-heading"><h2>${escape(title)}</h2>${action}</div>${body}</section>`;
  const head = (title, sub = '') => `<div class="page-head"><div><h1 tabindex="-1">${escape(title)}</h1>${sub ? `<p>${escape(sub)}</p>` : ''}</div></div>`;
  const facts = pairs => {
    const rows = pairs.filter(([, x]) => x !== null && x !== undefined && x !== '');
    return rows.length ? `<dl class="facts">${rows.map(([k, v]) => `<div><dt>${escape(k)}</dt><dd>${escape(formatRaw(v))}</dd></div>`).join('')}</dl>` : '';
  };

  function formatRaw(value) {
    if (typeof value === 'boolean') return value ? 'Да' : 'Нет';
    if (typeof value === 'number') return fmt(value, 10);
    if (value && typeof value === 'object') return Object.entries(value).map(([k, v]) => Array.isArray(value) ? formatRaw(v) : `${labels[k] || k} · ${formatRaw(v)}`).join(' / ');
    return Object.hasOwn(methods, value) ? methods[value] : String(value ?? '—');
  }

  function data(url) {
    const cached = memo.get(url);
    if (cached && Date.now() - cached.at >= 2 * 60_000) memo.delete(url);
    if (!memo.has(url)) {
      const entry = { at: Date.now(), request: null };
      entry.request = fetch(url, { cache: 'no-cache', signal: AbortSignal.timeout(15_000) })
        .then(res => { if (!res.ok) throw new Error('HTTP ' + res.status); return res.json(); })
        .catch(() => { if (memo.get(url) === entry) memo.delete(url); return null; });
      memo.set(url, entry);
    }
    return memo.get(url).request;
  }
  const shadowData = () => data(publicRepo + 'research/shadow-book/state.json');
  const compactData = () => data(publicRepo + 'research/shadow-book/compact.json');
  const book = () => state.overview?.demo_book?.rows || [];

  function showStatus(ov) {
    status.dataset.tone = ov?.bot_up && !ov.entries_paused && !ov.kill_switch ? 'good' : 'warn';
    status.lastElementChild.textContent = !ov ? 'Нет связи' : !ov.bot_up ? 'Бот офлайн' : ov.kill_switch ? 'Входы остановлены' :
      ov.entries_paused ? 'Входы на паузе' : 'Демо онлайн';
  }

  function ruleName(id, raw, fallback = '') {
    const model = raw?.params?.model ?? raw?.recipe?.params?.model;
    const code = model || raw?.recipe?.strategy || raw?.strategy || raw?.family;
    const registered = (raw?.method || raw?.recipe?.name || raw?.title || fallback)
      .replace(/ \([^)]*архив[^)]*\)/gi, '').replace(/ — эксперимент \(экзамен не пройден\)$/i, '')
      .replace(/\s*·\s*\d+(?:m|h)$/i, '').trim();
    if (registered && !/^[a-z\d_:-]+$/i.test(registered)) return registered;
    if (methods[code]) return methods[code];
    if (code && !['external_frozen', 'demo_year_frozen'].includes(code)) return registered || String(code).replaceAll('_', ' ');
    return id?.startsWith('manual-') ? 'Ручная сделка' : 'Описание в архиве';
  }
  const codeId = id => typeof id === 'string' ? id.split('|')[0] : id;
  const match = (row, pair, id) => row.pair === pair && (row.id === id || row.id === `${id}@${coin(pair)}`);

  function demoItem(pair, id, names = {}) {
    const row = book().find(r => match(r, pair, id));
    const record = names[id] || {}, named = record.by_pair?.[pair] ? { ...record, ...record.by_pair[pair], method: '' } : record;
    const raw = row || named;
    const frame = raw.recipe?.frame || row?.timeframe || named.tf;
    return { key: `demo|${pair}|${id}`, source: 'demo', pair, id, raw,
      title: ruleName(id, raw, named.method), frame: typeof frame === 'string' && /^\d+$/.test(frame) ? frame + 'm' : frame };
  }

  function shadowItem(r) {
    const pair = r.pair, id = r.id;
    const demo = book().find(row => match(r, row.pair, row.id));
    const frame = r.signal_frame_minutes ? `${r.signal_frame_minutes}m` : demo?.recipe?.frame || r.timeframe;
    return { key: `shadow|${pair}|${id}|${r.group}|${r.rank}|${r.frozen}`, source: 'shadow', pair, id, raw: r,
      title: ruleName(id, r, demo?.method), frame };
  }

  function row(item, info, result, color = '', foot = '', trade = null, initial = '') {
    candidates.set(item.key, item);
    const symbol = [coin(item.pair), item.frame ? String(item.frame).replace(/m$/, ' мин').replace(/h$/, ' ч') : ''].filter(Boolean).join(' · ') || 'Портфель';
    return `<button class="row-card" data-candidate="${escape(item.key)}" data-initial="${escape(initial)}"${trade !== null ? ` data-trade="${escape(trade)}"` : ''} type="button">
      <span class="identity"><b>${escape(symbol)}</b><span class="method">${escape(item.title)}</span>${info ? `<span class="meta">${escape(info)}</span>` : ''}</span>
      <strong class="result ${color}">${escape(result)}${foot ? `<small>${escape(foot)}</small>` : ''}</strong><span class="arrow" aria-hidden="true">›</span></button>`;
  }

  function plot(target, title, points, unit, note = '', stepped = false) {
    const valid = (points || []).map(([t, n]) => [stamp(t), number(n)]).filter(([t, n]) => Number.isFinite(t) && n !== null);
    if (valid.length < 2) return empty(note || 'Для графика пока недостаточно точек.');
    const key = String(++state.plotId);
    target.set(key, { points: valid, unit, format: unit === 'money' ? money : pct, stepped,
      axis: unit === 'money' ? n => fmt(n, Math.abs(n) < 1 ? 2 : 0) : n => fmt(n, 1) + '%' });
    return `<figure class="desk-plot" data-plot="${key}"><canvas tabindex="0" role="img" aria-label="${escape(title)}"></canvas>
      <figcaption>${escape(note)}<span class="plot-value"></span></figcaption></figure>`;
  }

  function controls(attr, active, entries) {
    return `<div class="tools">${entries.map(([id, label]) => `<button class="action" type="button" data-${attr}="${id}" aria-pressed="${active === id}">${escape(label)}</button>`).join('')}</div>`;
  }

  function setupList(items, rowRender, { label = 'Найти монету или правило', sorts = [], noSearch = false } = {}) {
    state.list = { items, rowRender, label, sorts, noSearch, query: '', offset: 0, sort: sorts[0]?.[0] };
    return `${noSearch ? '' : `<div class="tools"><label><span class="sr-only">${escape(label)}</span><input type="search" id="desk-query" placeholder="${escape(label)}" autocomplete="off"></label>
      ${sorts.length ? `<select id="desk-sort" aria-label="Сортировка">${sorts.map(([key, text]) => `<option value="${escape(key)}">${escape(text)}</option>`).join('')}</select>` : ''}</div>`}
      <div id="desk-list"></div>`;
  }

  function drawList() {
    const l = state.list, el = root.querySelector('#desk-list');
    if (!el || !l) return;
    const q = l.query.toLocaleLowerCase('ru').trim().split(/\s+/).filter(Boolean);
    let matches = l.items.filter(entry => q.every(word => String(entry.search ?? '').toLocaleLowerCase('ru').includes(word)));
    const compare = l.sorts.find(([key]) => l.sort === key)?.[2];
    if (compare) matches = matches.slice().sort(compare);
    if (!matches.length) { el.innerHTML = empty('Ничего не найдено.'); return; }
    l.offset = Math.min(l.offset, Math.floor((matches.length - 1) / pageSize) * pageSize);
    const view = matches.slice(l.offset, l.offset + pageSize);
    el.innerHTML = `<div class="stack">${view.map(l.rowRender).join('')}</div>` + (matches.length > pageSize ? `<div class="pagination">
      <button class="action" type="button" data-page="-1" ${l.offset ? '' : 'disabled'}>Назад</button>
      <span aria-live="polite">${l.offset + 1}–${l.offset + view.length} из ${fmt(matches.length, 0)}</span>
      <button class="action" type="button" data-page="1" ${l.offset + view.length < matches.length ? '' : 'disabled'}>Далее</button></div>` : '');
  }

  function bookRows(names, trades) {
    const grouped = new Map();
    for (const t of trades?.closed || []) {
      const key = `${t.pair}|${codeId(t.sleeve_id)}`;
      const old = grouped.get(key) || { n: 0, pnl: null };
      old.n++;
      if (number(t.profit_abs) !== null) old.pnl = (old.pnl ?? 0) + Number(t.profit_abs);
      grouped.set(key, old);
    }
    return book().map(r => {
      const item = demoItem(r.pair, r.id, names), live = grouped.get(`${r.pair}|${r.id}`) || { n: 0, pnl: null };
      return { item, live, entry: r, search: [r.pair, item.frame, item.title].join(' ') };
    });
  }

  function rosterRow({ item, entry, live }) {
    const position = entry.position?.is_filled === false ? 'Ордер ожидает' : side(entry.position?.side);
    const meta = [position, entry.status === 'ready' ? 'Входы разрешены' : entry.status === 'closing' ? 'Только выход' :
      entry.status === 'paused' ? 'Входы на паузе' : entry.status === 'offline' ? 'Бот офлайн' : 'Проверка связи'].filter(Boolean);
    return row(item, meta.join(' · '), money(live.pnl), tone(live.pnl), `${live.n} закр.`);
  }

  function tradeItem(t, names, audit = false) {
    const item = demoItem(t.pair, codeId(audit ? t.strategy : t.sleeve_id ?? t.enter_tag), names);
    const when = audit ? t.close : t.close_date ?? t.open_date;
    const dir = audit ? side(t.side) : t.is_short ? 'Шорт' : 'Лонг';
    const pnl = audit ? t.pnl : t.profit_abs;
    return { item, t, pnl, dir, when, name: reason[t.reason ?? t.exit_reason] || (t.reason ?? t.exit_reason ?? 'Открыта'),
      id: t.trade_id ?? t.id, search: [t.pair, item.title, dir, t.id, t.trade_id].join(' ') };
  }
  const tradeRow = x => row(x.item, [x.dir, datetime(x.when), x.name].join(' · '),
    money(x.pnl), tone(x.pnl), x.t.manual ? 'Ручная' : 'Демо', x.id, 'demo');

  function shadowList(stateData) {
    return (stateData?.strategies || []).map(r => {
      const item = shadowItem(r);
      return { item, r, search: [r.pair, item.title, item.frame, r.status, r.group].join(' ') };
    });
  }
  function shadowRow({ item, r }) {
    return row(item, [r.status, `${fmt(r.fwd?.n, 0)} закр.`, r.fwd?.open ? `${r.fwd.open} откр.` : '', r.error ? 'Неполные данные' : ''].filter(Boolean).join(' · '),
      pct(r.fwd?.ret), tone(r.fwd?.ret), number(r.fwd?.pf) === null ? '' : `PF ${fmt(r.fwd.pf)}`, null, 'shadow');
  }

  function equity(ov, sys) {
    const all = sys?.points || [];
    const cut = all.length && state.period ? all.at(-1)[0] - state.period * day : 0;
    const selected = all.filter(([t]) => t >= cut);
    const start = selected !== all && state.period && selected.length ? (all.findLast(t => t[0] < cut)?.[1] ?? 0) : 0;
    const points = selected.map(([t, y]) => [t, y - start]);
    let peak = 0, dd = 0;
    for (const [, result] of points) { peak = Math.max(peak, result); dd = Math.max(dd, peak - result); }
    const total = points.at(-1)?.[1];
    const company = ov?.company?.demo;
    const copy = (sys?.missing || []).length
      ? `Часовая оценка с открытыми позициями. Неполные котировки: ${sys.missing.join(', ')}.`
      : 'Часовая оценка с открытыми позициями.';
    return grid(tile('Результат за период', money(total), tone(total)),
      tile('Просадка за период', money(points.length ? -dd : null), dd ? 'neg' : ''),
      tile('Открытых позиций', fmt(ov?.demo_book?.open_positions, 0)), tile('Стратегий в Демо', fmt(ov?.demo_book?.strategies, 0)))
      + section('Результат системы', `<div class="panel chart-panel">${controls('period', String(state.period), [['1', '24 ч'], ['7', '7 дней'], ['30', '30 дней'], ['0', 'Всё']])}
        ${plot(charts, 'Динамика результата системы в USDT', points, 'money', sys ? copy : 'Часовой ряд сейчас недоступен.')}
        ${company?.since ? `<p class="panel-note">Учёт системы с ${escape(date(company.since))}.</p>` : ''}</div>`);
  }

  function home(ov, sys, trades, names, compact) {
    const closes = (trades?.closed || []).slice(0, 4).map(t => tradeItem(t, names));
    const shadowN = compact?.coverage?.current;
    return head('Обзор', 'Результат системы и последние сделки Bybit Demo') + equity(ov, sys)
      + section('Последние сделки', closes.length ? `<div class="stack">${closes.map(tradeRow).join('')}</div>` : empty('Последние сделки недоступны.'), link('Все сделки', '#archive'))
      + section('Исследования', `<div class="links">${link(shadowN === undefined ? 'Открыть тень' : `Тень · ${fmt(shadowN, 0)} стратегий`, '#shadow')}
        ${link('Найденные стратегии', '#strategies')}${link('Результаты проверок', '#research')}</div>`);
  }

  function market(context) {
    const now = context?.now;
    if (!now?.coins?.length) return empty('Данные о рынке сейчас недоступны.');
    return `<div class="market-grid">${now.coins.map(r => `<article class="panel">
      <div class="section-heading"><h3>${escape(r.coin)}</h3><strong class="${tone(r.funding)}">${escape(signed(r.funding, '%', 5))}</strong></div>
      <p class="muted">${escape(r.funding_note || 'Ставка фандинга')}</p>
      ${facts([['Счетов в лонге', number(r.long_share) === null ? null : fmt(r.long_share, 1) + ' %'],
        ['Открытый интерес за сутки', number(r.oi_1d) === null ? null : pct(r.oi_1d)],
        ['Открытый интерес за неделю', number(r.oi_7d) === null ? null : pct(r.oi_7d)],
        ['Цена за неделю', number(r.mom_7d) === null ? null : pct(r.mom_7d)]])}</article>`).join('')}</div>`
      + (context.generated ? `<p class="panel-note">Срез рынка · ${escape(context.generated)}</p>` : '');
  }

  function demo(ov, trades, names, context) {
    const rows = bookRows(names, trades);
    const positions = ov?.open_trades || trades?.open || [];
    const totals = ov?.company?.demo;
    let list;
    if (state.demoMode === 'roster') list = setupList(rows, rosterRow);
    else if (state.demoMode === 'open') list = setupList(positions.map(t => tradeItem(t, names)), tradeRow);
    else if (state.demoMode === 'market') list = market(context);
    else list = setupList((trades?.closed || []).map(t => tradeItem(t, names)), tradeRow);
    return head('Демо-торговля', totals?.since ? `Результат системы с ${date(totals.since)}` : 'Состав, позиции и сделки на Bybit Demo')
      + grid(tile('Закрытый P&L', money(totals?.closed_pnl), tone(totals?.closed_pnl)),
        tile('Открытый P&L', money(totals?.open_pnl), tone(totals?.open_pnl)), tile('Фактор прибыли', fmt(totals?.pf)),
        tile('Закрытых сделок', fmt(totals?.closed, 0)))
      + section('Стратегии и сделки', controls('demo-mode', state.demoMode,
        [['roster', 'Состав'], ['open', 'Позиции'], ['closed', 'Закрытые'], ['market', 'Рынок']]) + list);
  }

  function strategies(cards, names, trades) {
    const seen = new Set();
    const roster = bookRows(names, trades);
    for (const r of roster) seen.add(`${r.item.id}|${r.item.pair}`);
    const library = [];
    for (const c of cards?.cards || []) for (const pair of c.pairs?.length ? c.pairs.filter(Boolean) : ['']) {
      const key = `${c.id}|${pair}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const item = { key: 'library|' + key, source: 'library', pair, id: c.id, raw: c,
        title: ruleName(c.id, c), frame: c.timeframe };
      library.push({ item, c, search: [pair, item.title, c.timeframe, c.status].join(' ') });
    }
    const list = setupList([...roster, ...library], x => {
      if (x.entry) return rosterRow(x);
      const o = x.c.oos || {};
      return row(x.item, x.c.status || '', pct(number(o.total_return) === null ? null : o.total_return * 100), tone(o.total_return),
        o.profit_factor == null ? '' : `PF ${fmt(o.profit_factor)}`, null, 'history');
    });
    return head('Стратегии', 'Правило, таймфрейм, результаты и параметры каждого рецепта')
      + section('Каталог', list, link('Полная база', '/explorer'));
  }

  function shadow(full, compact) {
    const w = compact?.wallets, p = w?.portfolio, coverage = compact?.coverage ?? full?.coverage;
    const all = shadowList(full);
    const list = all.filter(({ r }) => state.shadowMode === 'all' || (state.shadowMode === 'closed' ? r.fwd?.n > 0 : r.fwd?.open > 0));
    const feed = state.shadowMode === 'trades';
    const transactions = feed ? withSort(all.flatMap(({ item, r, search }) => (r.trades || []).map(t =>
      ({ item, search, when: t[4] === 'end' ? t[0] : t[1], t }))), x => x.when) : [];
    const sort = [
      ['recent', 'Сначала активные', (a, b) => (b.r.fwd?.open || 0) - (a.r.fwd?.open || 0) || (b.r.fwd?.n || 0) - (a.r.fwd?.n || 0)],
      ['return', 'По доходности', (a, b) => (number(b.r.fwd?.ret) ?? -Infinity) - (number(a.r.fwd?.ret) ?? -Infinity)],
      ['coin', 'По монете', (a, b) => coin(a.r.pair).localeCompare(coin(b.r.pair))],
    ];
    return head('Тень', compact?.end ? `Виртуальное исполнение · 1× · данные по ${datetime(compact.end)}` : 'Виртуальное исполнение, 1×')
      + grid(tile('Стратегий с данными', fmt(coverage?.current, 0)), tile('Закрытых сделок', fmt(coverage?.current_closed, 0)),
        tile('Общий портфель', pct(p?.return_pct), tone(p?.return_pct)), tile('PF портфеля', fmt(p?.profit_factor)))
      + section('Рецепты и сделки', controls('shadow-mode', state.shadowMode, [['all', 'Все'], ['closed', 'Закрытия'], ['open', 'Позиции'], ['trades', 'Сделки']])
        + (full ? (feed ? setupList(transactions, ({ item, when, t }) => row(item,
          [side(t[2]), datetime(when), reason[t[4]] || t[4]].join(' · '), pct(t[3]), tone(t[3]), 'Тень', t[0], 'shadow'))
          : setupList(list, shadowRow, { sorts: sort })) : empty('Журнал тени сейчас недоступен.')));
  }

  function archive(audit, names, full) {
    const shadows = state.archiveMode === 'shadow';
    const entries = shadows ? shadowList(full).filter(({ r }) => r.terminal || String(r.status).includes('делист'))
      : withSort(values(audit?.trades).filter(t => state.archiveMode === 'manual' ? t.manual : !t.manual), t => t.close)
        .map(t => tradeItem(t, names, true));
    return head('Архив', 'Закрытые сделки и архив делистинга') + controls('archive-mode', state.archiveMode,
      [['system', 'Сделки системы'], ['manual', 'Ручные'], ['shadow', 'Делистинги']])
      + (shadows ? (full ? setupList(entries, shadowRow) : empty('Архив делистингов сейчас недоступен.'))
        : (audit?.trades ? setupList(entries, tradeRow) : empty('Журнал закрытых сделок сейчас недоступен.')))
      + section('Диагностика', `<div class="links">${link('Сигналы и аудит', '/control-classic#overview')}${link('Служебные отчёты', '/control-classic#archive')}${link('3D-офис', '/hq')}</div>`);
  }

  function research(auto, native) {
    const counts = auto?.totals;
    const mark = native?.markets;
    const nativeRows = mark && Object.entries(mark).map(([pair, x]) => {
      const a = x.arms?.legacy, b = x.arms?.structural;
      return `<div class="panel"><h3>${escape(coin(pair))} · ${x.selected ? 'Есть допуск' : 'Без допуска'}</h3>
        <p class="panel-note">Прежняя версия ${fmt(a?.r0, 0)} попыток · v1 ${fmt(b?.r0, 0)} · OR ${fmt(b?.or, 0)} · R2 ${fmt(b?.r2, 0)}.</p></div>`;
    }).join('');
    const items = (auto?.holdout || []).map(x => {
      const item = { key: 'exam|' + x.k, id: x.k, pair: x.pair, source: 'exam', frame: x.tf,
        title: String(x.desc || '').split(';')[0] || 'Экзамен Автолаба', raw: x };
      return { item, x, search: [x.pair, x.tf, x.desc, x.label].join(' ') };
    });
    return head('Поиск и проверки', 'Результаты Автолаба и других исследовательских лабораторий')
      + grid(tile('Проверено конфигураций', fmt(counts?.evals, 0)), tile('Прошли R2', fmt(counts?.r2, 0)),
        tile('Экзаменов H', fmt(counts?.looks, 0)), tile('Текущий цикл', fmt(auto?.cycle, 0)))
      + (nativeRows ? section('Нативный эксперимент Bybit', nativeRows, link('Отчёт', github + 'research/structural-v1/bybit/RESULT.md')) : '')
      + section('Исторические экзамены Автолаба', items.length ? setupList(items, ({ item, x }) =>
        row(item, `${x.label || 'Экзамен'} · ${fmt(x.trades, 0)} сделок`, pct(x.net), tone(x.net), x.pf == null ? '' : `PF ${fmt(x.pf)}`, null, 'test'))
        : empty('Исторические экзамены сейчас недоступны.'))
      + section('Лаборатории и эксперименты', `<div class="links">${link('Проверка лабораторий', '/control-lab#search-validation')}
        ${link('Экзаменатор', '/control-lab#exam-validation')}${link('84-дневная тень', '/control-lab#shadow-forward')}
        ${link('Atlas', '/atlas')}${link('Остальные лаборатории', '/control-classic#lab')}</div>`);
  }

  async function render(focus = false, preserveList = false) {
    const raw = location.hash.slice(1);
    const aliases = new Map([['overview', 'demo'], ['scenes', 'research'], ['journal', 'archive'], ['al', 'research']]);
    const view = Object.hasOwn(screenNames, raw) ? raw : aliases.get(raw) || 'home';
    const token = ++state.version;
    const changed = state.view !== view;
    const listBefore = preserveList && !changed ? state.list : null;
    state.view = view;
    if (changed) {
      state.list = null;
      root.innerHTML = head(screenNames[view]) + empty('Загружаем данные…');
      window.scrollTo(0, 0);
    }
    document.title = screenNames[view] + ' · AI Trader';
    for (const a of document.querySelectorAll('[data-nav]')) {
      if (a.dataset.nav === view) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    }
    root.setAttribute('aria-busy', 'true');
    const overview = data('/api/overview');
    const requests = {
      home: ['/api/system/curve?tf=1h', '/api/trades', '/api/names', publicRepo + 'research/shadow-book/compact.json'],
      demo: state.demoMode === 'market' ? ['/api/trades', '/api/names', publicRepo + 'research/context/result.json']
        : ['/api/trades', '/api/names'],
      strategies: ['/api/cards', '/api/names', '/api/trades'],
      shadow: [publicRepo + 'research/shadow-book/state.json', publicRepo + 'research/shadow-book/compact.json'],
      archive: state.archiveMode === 'shadow' ? ['/api/trade-audit', '/api/names', publicRepo + 'research/shadow-book/state.json']
        : ['/api/trade-audit', '/api/names'],
      research: [publicRepo + 'research/auto/summary.json', publicRepo + 'research/structural-v1/bybit/summary.json'],
    }[view];
    const [ov, ...content] = await Promise.all([overview, ...requests.map(data)]);
    if (token !== state.version) return;
    state.overview = ov;
    showStatus(ov);
    charts.clear();
    candidates.clear();
    state.list = null;
    const html = { home: () => home(ov, ...content), demo: () => demo(ov, ...content), strategies: () => strategies(...content),
      shadow: () => shadow(...content), archive: () => archive(...content), research: () => research(...content) }[view]();
    root.innerHTML = html;
    root.removeAttribute('aria-busy');
    if (listBefore && state.list) {
      Object.assign(state.list, { query: listBefore.query, sort: listBefore.sort, offset: listBefore.offset });
      const query = root.querySelector('#desk-query'), sort = root.querySelector('#desk-sort');
      if (query) query.value = listBefore.query;
      if (sort) sort.value = listBefore.sort;
    }
    drawList();
    DeskChart.mount(root, charts);
    if (focus) root.querySelector('h1')?.focus({ preventScroll: true });
  }

  function compactMetrics(m = {}) {
    const count = m.trades ?? m.n, ret = m.net ?? m.ret, pf = m.pf, dd = m.dd;
    return grid(tile('Чистая доходность', pct(ret), tone(ret)), tile('Фактор прибыли', fmt(pf)),
      tile('Макс. просадка', dd == null ? '—' : fmt(dd) + ' %'), tile('Сделок', fmt(count, 0)));
  }

  function tradeFacts(t, unit = 'money') {
    const fees = number(t.fee_open_cost) !== null && number(t.fee_close_cost) !== null ? Number(t.fee_open_cost) + Number(t.fee_close_cost)
      : number(t.entryFee) !== null && number(t.exitFee) !== null ? Number(t.entryFee) + Number(t.exitFee) : t.fees;
    const cost = unit === 'fraction' ? pct : money;
    return facts([
      ['Вход', datetime(t.open ?? t.entry ?? t.t0 ?? t.et ?? t.open_date)],
      ['Выход', datetime(t.close ?? t.exit ?? t.t1 ?? t.xt ?? t.close_date)],
      ['Цена входа', t.entry_price ?? t.entryPrice ?? t.ep ?? t.open_rate ?? t.p0],
      ['Цена выхода', t.weighted_exit ?? t.exitPrice ?? t.xp ?? t.close_rate ?? t.p1],
      ['Фандинг', number(t.reported_funding ?? t.funding) === null ? null : cost(t.reported_funding ?? t.funding)],
      ['Комиссии', number(fees) === null ? null : cost(fees)],
      ['Плечо', t.leverage ?? t.lev], ['Объём выхода', t.exit_qty ?? t.qty], ['Исполнений выхода', t.exit_fills],
      ['Проскальзывание стопа', number(t.stop_slippage_quote) === null ? null : money(t.stop_slippage_quote)],
      ['Режим BTC', ({ bull: 'Рост', bear: 'Снижение', neutral: 'Боковой' }[t.regime])],
    ]);
  }

  function detailTrades(trades, unit, selected) {
    if (!trades.length) return empty('Сделок в этом источнике пока нет.');
    const ordered = withSort(trades, t => t.close ?? t.exit ?? t.t1 ?? t.xt ?? t.entry ?? t.open ?? t.t0 ?? t.et);
    const select = t => selected != null && String(t.id ?? t.trade_id ?? t.entry) === String(selected);
    const choice = ordered.filter(select);
    const visible = [...choice, ...ordered.filter(t => !select(t))].slice(0, state.detail?.tradeLimit || 12);
    return `<div class="stack">${visible.map(t => {
      const short = t.is_short ?? t.short;
      const dir = side(t.side ?? t.dir ?? t.d ?? (short == null ? null : short ? 'short' : 'long'));
      const when = t.close ?? t.exit ?? t.t1 ?? t.xt ?? t.entry ?? t.open ?? t.t0 ?? t.et;
      const outcome = unit === 'money' ? t.pnl ?? t.profit_abs : t.pct ?? (t.ret == null ? null : t.ret * (unit === 'fraction' ? 100 : 1));
      const why = t.reason ?? t.why ?? t.exit_reason;
      return `<details class="trade-entry"${select(t) ? ' open' : ''}><summary>${escape([dir, datetime(when), reason[why] || why].filter(Boolean).join(' · '))}
        <strong class="${tone(outcome)}">${escape(unit === 'money' ? money(outcome) : pct(outcome))}</strong></summary>${tradeFacts(t, unit)}</details>`;
    }).join('')}</div>${ordered.length > visible.length ? `<div class="pagination"><span>Показано ${visible.length} из ${ordered.length}</span>
      <button type="button" class="action" data-more-trades>Ещё сделки</button></div>` : ''}`;
  }

  function historyView(x) {
    const { bt, item } = x;
    const raw = item.raw || {}, recipe = raw.recipe || {};
    const oos = raw.oos;
    const fallbackMetrics = oos?.trades != null ? {
      trades: oos.trades, net: number(oos.total_return) === null ? null : oos.total_return * 100,
      pf: oos.profit_factor, dd: number(oos.max_drawdown) === null ? null : Math.abs(oos.max_drawdown * 100),
    } : recipe.A || (raw.evidence ? { n: raw.evidence.n, pf: raw.evidence.pf, dd: raw.evidence.dd } : null);
    const curve = bt?.curve?.length ? bt.curve.map(([t, v]) => [t, v * 100]) :
      raw.curve?.length ? raw.curve.map(([t, v]) => [t, (v - 1) * 100]) : [];
    const metrics = bt?.stats?.trades ? bt.stats : fallbackMetrics;
    const note = bt?.from && bt?.to ? `Бэктест · ${date(bt.from)} — ${date(bt.to)}` : 'Опубликованный исторический ряд';
    const set = plot(detailCharts, 'Историческая доходность стратегии', curve, 'percent',
      curve.length ? note : 'Для этого рецепта архив не содержит кривую капитала.');
    const evidence = raw.evidence ?? {};
    return (metrics ? compactMetrics(metrics) : '') + `<div class="panel chart-panel">${set}</div>`
      + (number(evidence.cagr) !== null ? facts([['Среднегодовая', pct(evidence.cagr)], ['Последний год', pct(evidence.year)],
        ['Прибыльных периодов', evidence.blocks]]) : '')
      + (bt?.trades?.length ? section('Сделки бэктеста', detailTrades(bt.trades, 'fraction', null)) : '');
  }

  function executionShadow(x) {
    const r = x.shadow;
    if (!r) return empty('Для этого рецепта пока нет записи в тени.');
    const f = r.fwd || r.last_good?.fwd;
    const start = stamp(r.frozen);
    const p = r.last_good?.trade_history || r.trade_history || [];
    const initial = x.compact?.wallets?.initial_usdt;
    const closed = p.slice().sort((a, b) => a.exit - b.exit);
    const equity = r.equity_curve || r.last_good?.equity_curve;
    const curve = equity?.length ? equity.slice() : [];
    if (!curve.length && number(initial) > 0 && closed.length && Number.isFinite(start)) {
      let cumulative = 0;
      curve.push([start, 0]);
      for (const t of closed) {
        const pnl = number(t.pnl);
        if (pnl === null || !Number.isFinite(stamp(t.exit))) break;
        cumulative += pnl;
        curve.push([t.exit, 100 * cumulative / initial]);
      }
    }
    const note = equity?.length ? 'Дневные точки капитала с оценкой открытых позиций.' : curve.length
      ? 'По закрытым сделкам. Сводная доходность учитывает открытые позиции.' : 'Пока нет закрытий с полным учётом для графика.';
    return compactMetrics(f) + `<div class="panel chart-panel">${plot(detailCharts, 'Виртуальная доходность стратегии', curve,
      'percent', note, !equity?.length)}</div>`
      + facts([['Начало наблюдения', datetime(r.frozen)], ['Данные по', datetime(r.through ?? r.last_good?.end)],
        ['Открытых позиций', f?.open], ['Статус', r.status], ['Покрытие', r.error ? r.terminal ? 'Архив неполон' : 'Последний проверенный снимок' : null]])
      + (r.open_position ? section('Открытая позиция', tradeFacts(r.open_position)) : '')
      + section('Виртуальные закрытия', detailTrades(p, 'percent', x.selected));
  }

  function executionDemo(x) {
    const active = (state.overview?.open_trades || []).filter(t => t.pair === x.item.pair && codeId(t.enter_tag) === x.item.id);
    const positions = active.length ? section('Открытые позиции', active.map(t => `<div class="panel">
      <h3>${escape(side(t.is_short ? 'short' : 'long'))} · ${escape(money(t.profit_abs))}</h3>
      ${facts([['Маржа', number(t.stake_amount) === null ? null : fmt(t.stake_amount) + ' USDT'],
        ['Текущая цена', t.current_rate], ['Стоп', t.stop_loss_abs]])}${tradeFacts(t)}</div>`).join('')) : '';
    if (!x.audit?.trades) return positions + empty('Журнал Демо сейчас недоступен.');
    const tradeList = values(x.audit.trades).filter(t => t.pair === x.item.pair && codeId(t.strategy) === x.item.id);
    const settled = tradeList.filter(t => !t.manual && number(t.pnl) !== null && Number.isFinite(stamp(t.close)))
      .sort((a, b) => stamp(a.close) - stamp(b.close));
    let pnl = 0, gp = 0, gl = 0, peak = 0, dd = 0;
    const points = settled.length ? [[stamp(settled[0].open) || stamp(settled[0].close), 0]] : [];
    for (const t of settled) {
      const v = Number(t.pnl);
      pnl += v;
      if (v > 0) gp += v;
      else gl -= v;
      peak = Math.max(peak, pnl);
      dd = Math.max(dd, peak - pnl);
      points.push([stamp(t.close), pnl]);
    }
    return grid(tile('Закрытый P&L', money(settled.length ? pnl : null), tone(pnl)), tile('Фактор прибыли', fmt(gl ? gp / gl : null)),
      tile('Просадка по закрытиям', money(settled.length ? -dd : null), dd ? 'neg' : ''), tile('Закрытых сделок', fmt(settled.length, 0)))
      + `<div class="panel chart-panel">${plot(detailCharts, 'Результат по закрытым сделкам Демо', points, 'money',
        points.length ? 'P&L закрытий стратегии по архиву Демо.' : 'Для графика закрытых сделок пока недостаточно данных.', true)}</div>`
      + positions + section('Сделки Демо', detailTrades(tradeList, 'money', x.selected));
  }

  function segmentChart(bt, segment) {
    const trades = (bt?.trades || []).filter(t => stamp(t.t0) >= segment.from && (!segment.to || stamp(t.t0) < segment.to))
      .sort((a, b) => stamp(a.t1 || a.t0) - stamp(b.t1 || b.t0));
    let equity = 1;
    return [[segment.from, 0], ...trades.filter(t => number(t.ret) !== null).map(t => {
      equity *= 1 + Number(t.ret);
      return [t.t1 ?? t.t0, (equity - 1) * 100];
    })];
  }

  function testView(x) {
    const raw = x.item.raw || {};
    if (x.item.source === 'exam') {
      const h = x.evidence?.holdout, row = h?.metrics || raw, stress = h?.stress;
      const equity = (h?.curve || []).map(([d, v]) => [d * day, (v - 1) * 100]);
      return compactMetrics(row) + `<div class="panel chart-panel">${plot(detailCharts, 'Доходность на историческом экзамене H', equity, 'percent',
        equity.length ? 'Ретроспективное окно H.' : 'Кривая для этого вердикта отсутствует в опубликованном пакете.')}</div>`
        + facts([['Вердикт', raw.label], ['Окно H', h?.window?.join(' — ')], ['p по нулевым историям', h?.p_null ?? raw.p_null],
          ['Нулевых историй', h?.nulls], ['Нижняя граница, годовая', number(h?.boot?.lo) === null ? null : pct(h.boot.lo)]])
        + (raw.why?.length ? `<p class="panel-note">${escape(raw.why.join(' · '))}</p>` : '')
        + (stress ? section('Стресс-издержки', compactMetrics(stress)) : '')
        + (h?.trades?.length ? section('Сделки окна H', detailTrades(h.trades, 'percent', null)) : '');
    }
    const segments = x.bt?.segments || [], annual = raw.recipe?.annual_replay, atlas = raw.recipe?.atlas_report;
    const folds = raw.folds || [];
    const segmentNames = { search: 'Подбор на истории', check: 'Проверка до отбора', after: 'История после отбора' };
    return (annual ? section('Годовой тест · ' + date(annual.start) + ' — ' + date(annual.end), compactMetrics(annual.normal)
      + (annual.complete === false ? '<p class="detail-hint">История начинается после границы годового окна.</p>' : '')
      + (annual.double ? section('Двойные издержки', compactMetrics(annual.double)) : '')) : '')
      + (atlas ? section('Тест Atlas', compactMetrics({ ...atlas, net: atlas.return_pct, dd: atlas.dd_pct })
        + `<p class="panel-note">${escape(atlas.reason || atlas.window || '')}</p>`) : '')
      + segments.map(s => section(segmentNames[s.key] || s.label, compactMetrics(s)
        + `<div class="panel chart-panel">${plot(detailCharts, 'Доходность окна по закрытиям', segmentChart(x.bt, s), 'percent',
          `По сделкам, открытым с ${date(s.from)} по ${date(s.to)}.`, true)}</div>`)).join('')
      + (folds.length ? section('Окна проверки', `<div class="stack">${folds.map(f => `<div class="panel"><h3>${escape(f.test || 'Тестовое окно')}</h3>
        <p class="panel-note">${escape(pct(number(f.ret) === null ? null : f.ret * 100))} · ${escape(fmt(f.trades, 0))} сделок</p></div>`).join('')}</div>`) : '')
      + (raw.why_not?.length ? section('Ограничения', `<p class="panel-note">${escape(raw.why_not.join(' · '))}</p>`) : '')
      + (!segments.length && !annual && !atlas && !folds.length ? empty('Отдельный тест для этого рецепта пока не опубликован.') : '');
  }

  function ruleView(x) {
    const { item, bt, evidence, shadow: virtual } = x;
    const raw = item.raw || {}, recipe = raw.recipe || {};
    const genome = evidence?.genome || {};
    const params = recipe.params || raw.params || genome.params || bt?.params || virtual?.params;
    const filters = recipe.filters || raw.filters || genome.filters || params?.filters;
    const exits = recipe.exits || raw.exits || bt?.exits || genome.risk || virtual?.exits;
    const rawCode = params?.model || recipe.strategy || raw.strategy || raw.family || genome.rule;
    const idea = raw.idea || explanations[rawCode] || evidence?.description;
    const translate = values => facts(Object.entries(values || {}).map(([key, val]) => [labels[key] || key, val]));
    const riskOff = raw.experimental ? 'Эксперимент Демо. Исследовательский экзамен не пройден.' : '';
    return `<div class="panel"><h3>${escape(item.title)}</h3>${idea ? `<p class="panel-note">${escape(idea)}</p>` : ''}
      ${facts([['Версия', item.id], ['Рынок', item.pair], ['Таймфрейм', item.frame], ['Заморозка тени', virtual?.frozen ? datetime(virtual.frozen) : null]])}
      ${riskOff ? `<p class="detail-hint">${escape(riskOff)}</p>` : ''}</div>`
      + (params ? section('Параметры входа', translate(params)) : '')
      + (genome.entry?.length ? section(genome.logic === 'or' ? 'Вход по любому условию' : 'Условия входа', translate(genome.entry)) : '')
      + (genome.regime ? section('Режим рынка', translate(genome.regime)) : '')
      + (filters && Object.keys(filters).length ? section('Фильтры', translate(filters)) : '')
      + (exits ? section('Выходы', typeof exits === 'string' ? `<p class="panel-note">${escape(exits)}</p>` : translate(exits)) : '')
      + (recipe.verdict ? section('Решение о допуске', `<p class="panel-note">${escape(recipe.verdict)}</p>`) : '')
      + (!params && !exits && !genome.entry ? empty('Журнал не содержит точных параметров этой записи.') : '');
  }

  function drawDetail() {
    const x = state.detail;
    if (!x || !dialog.open) return;
    detailCharts.clear();
    const tabs = x.item.source === 'exam' ? [['test', 'Экзамен'], ['rules', 'Правила']]
      : [['history', 'История'], ['test', 'Тесты'], ['shadow', 'Тень'], ['demo', 'Демо'], ['rules', 'Правила']];
    const menu = `<nav class="detail-nav" aria-label="Данные стратегии">${tabs.map(([key, name]) =>
      `<button class="action" type="button" data-detail-tab="${key}" aria-pressed="${x.tab === key}">${name}</button>`).join('')}</nav>`;
    const view = { history: historyView, test: testView, shadow: executionShadow, demo: executionDemo, rules: ruleView }[x.tab];
    details.innerHTML = menu + (x.loading && x.tab !== 'rules' ? empty('Загружаем данные стратегии…') : view(x));
    DeskChart.mount(details, detailCharts);
  }

  async function openDetail(item, initial, selected) {
    const tab = item.source === 'exam' ? 'test' : initial || (item.source === 'shadow' ? 'shadow' : 'history');
    const x = { item, tab, selected, tradeLimit: 12, loading: true, shadow: item.source === 'shadow' ? item.raw : null };
    state.detail = x;
    dialog.querySelector('#strategy-title').textContent = item.title;
    dialog.querySelector('#strategy-symbol').textContent = [coin(item.pair), item.frame, { shadow: 'Тень', demo: 'Демо', exam: 'Автолаб' }[item.source]].filter(Boolean).join(' · ');
    dialog.showModal();
    dialog.scrollTop = 0;
    drawDetail();
    const evidencePath = item.raw?.evidence;
    const demoMatch = book().find(r => r.pair === item.pair && (r.id === item.id || (r.id && item.id === `${r.id}@${coin(item.pair)}`)));
    const sid = demoMatch?.id ?? item.id;
    if (item.source === 'exam') {
      if (typeof evidencePath === 'string' && /^research\/auto\/evidence\/[a-f0-9]+\.json$/.test(evidencePath))
        x.evidence = await data(publicRepo + evidencePath);
    } else {
      const [bt, audit, virtual, compact] = await Promise.all([sid ? data(api('/api/backtest', { sid, pair: item.pair })) : null,
        data('/api/trade-audit'), x.shadow ? null : shadowData(), compactData()]);
      Object.assign(x, { bt, audit, compact });
      const matches = virtual?.strategies?.filter(r => match(r, item.pair, sid)) || [];
      x.shadow ||= matches.find(r => r.group === 'C') || matches[0] || null;
      if (demoMatch) x.item = { ...x.item, id: sid, raw: { ...item.raw, recipe: demoMatch.recipe } };
    }
    if (state.detail === x && dialog.open) {
      x.loading = false;
      drawDetail();
    }
  }

  root.addEventListener('input', event => {
    if (event.target.id !== 'desk-query' || !state.list) return;
    state.list.query = event.target.value;
    state.list.offset = 0;
    drawList();
  });
  root.addEventListener('change', event => {
    if (event.target.id !== 'desk-sort' || !state.list) return;
    state.list.sort = event.target.value;
    state.list.offset = 0;
    drawList();
  });
  root.addEventListener('click', event => {
    const btn = event.target.closest('button');
    if (!btn) return;
    const d = btn.dataset;
    if (d.candidate) {
      const item = candidates.get(d.candidate);
      if (item && !dialog.open) openDetail(item, d.initial, d.trade ?? null);
      return;
    }
    if (d.page && state.list) {
      state.list.offset = Math.max(0, state.list.offset + Number(d.page) * pageSize);
      drawList();
      root.querySelector('.row-card')?.focus();
      return;
    }
    if (d.period !== undefined) state.period = Number(d.period);
    else if (d.demoMode) state.demoMode = d.demoMode;
    else if (d.shadowMode) state.shadowMode = d.shadowMode;
    else if (d.archiveMode) state.archiveMode = d.archiveMode;
    else return;
    render();
  });
  details.addEventListener('click', event => {
    if (event.target.closest('[data-more-trades]') && state.detail) {
      const before = dialog.scrollTop;
      state.detail.tradeLimit += 24;
      drawDetail();
      dialog.scrollTop = before;
      return;
    }
    const tab = event.target.closest('[data-detail-tab]')?.dataset.detailTab;
    if (!tab || !state.detail) return;
    state.detail.tab = tab;
    state.detail.tradeLimit = 12;
    drawDetail();
    details.querySelector(`[data-detail-tab="${tab}"]`)?.focus({ preventScroll: true });
    dialog.scrollTop = 0;
  });
  dialog.addEventListener('close', () => {
    state.detail = null;
    details.replaceChildren();
    DeskChart.mount(details, detailCharts);
    detailCharts.clear();
  });
  function refreshLive() {
    if (document.hidden || dialog.open || root.getAttribute('aria-busy') === 'true') return;
    memo.delete('/api/overview');
    if (['home', 'demo'].includes(state.view) && !root.querySelector('input:focus, select:focus, canvas:focus, button:focus')) {
      memo.delete('/api/trades');
      memo.delete('/api/system/curve?tf=1h');
      render(false, true);
    } else {
      data('/api/overview').then(ov => {
        if (ov) state.overview = ov;
        showStatus(ov);
      });
    }
  }
  document.querySelector('#desk-refresh').addEventListener('click', () => { memo.clear(); render(false, true); });
  window.addEventListener('hashchange', () => render(true));
  window.addEventListener('pageshow', event => { if (event.persisted) refreshLive(); });
  document.addEventListener('visibilitychange', refreshLive);
  setInterval(refreshLive, 60_000);
  render();
})();

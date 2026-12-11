/* Calendar-aligned daily, equal-capital portfolio at 1x. Discovery and sealed references are supplied separately. */
'use strict';
const L = require('./lib.js');

const MIN_DAYS = 30;
const MAX_CORR = 0.8;

function correlation(x, y) {
  const mx = L.mean(x), my = L.mean(y);
  let xy = 0, xx = 0, yy = 0;
  for (let i = 0; i < x.length; i++) {
    const a = x[i] - mx, b = y[i] - my;
    xy += a * b; xx += a * a; yy += b * b;
  }
  return xx > 0 && yy > 0 ? Math.max(-1, Math.min(1, xy / Math.sqrt(xx * yy))) : null;
}

function metrics(returns) {
  let equity = 1, peak = 1, dd = 0, profit = 0, loss = 0;
  for (const r of returns) {
    const pnl = equity * r;
    if (pnl > 0) profit += pnl; else loss -= pnl;
    equity += pnl; peak = Math.max(peak, equity); dd = Math.max(dd, 1 - equity / peak);
  }
  const sd = L.sd(returns);
  return { days: returns.length, net: 100 * (equity - 1), dd: 100 * dd, pf: loss > 0 ? profit / loss : null,
    sharpe: sd > 0 ? L.mean(returns) / sd * Math.sqrt(365) : null };
}

// Build the roster calendar once per phase. Missing dates and unknown histories are never filled with zeros.
function reference(roster, curves, field) {
  const missing = [], members = [];
  for (const { id, name, g } of roster) {
    const curve = curves[id];
    const s = g && curve && curve.genome === L.keyOf(g) && curve[field];
    if (!g || !s?.days?.length || s.days.length !== s.r.length) { missing.push(id); continue; }
    const byDay = new Map();
    s.days.forEach((d, i) => { if (Number.isFinite(s.r[i])) byDay.set(d, s.r[i]); });
    members.push({ id, name, h: s.h, byDay });
  }
  return { roster: roster.length, missing, members };
}

function compare(mine, ref) {
  const { roster, members, missing } = ref;
  const result = { status: 'unavailable', roster, missing, days: 0, each: [], qualified: false };
  if (!mine?.days?.length || !members.length) return result;
  const rows = [], candidate = [];
  for (let i = 0; i < mine.days.length; i++) {
    const day = mine.days[i];
    if (!Number.isFinite(mine.r[i]) || !members.every(c => c.byDay.has(day))) continue;
    rows.push(members.map(c => c.byDay.get(day))); candidate.push(mine.r[i]);
  }
  result.days = candidate.length;
  if (result.days < MIN_DAYS || result.days < 0.8 * mine.days.length) return result;
  const each = members.map((c, k) => ({ id: c.id, name: c.name, holdout: c.h, corr: correlation(candidate, rows.map(r => r[k])) }));
  const basket = rows.map(L.mean), before = metrics(basket);
  const after = metrics(basket.map((r, i) => (r * members.length + candidate[i]) / (members.length + 1)));
  const basketCorr = correlation(candidate, basket);
  Object.assign(result, { each, before, after, basketCorr, deltaDD: after.dd - before.dd, deltaNet: after.net - before.net,
    deltaPF: before.pf != null && after.pf != null ? after.pf - before.pf : null });
  if (missing.length || basketCorr == null || each.some(x => x.corr == null) || result.deltaPF == null) return result;
  result.maxCorr = Math.max(basketCorr, ...each.map(x => x.corr));
  const improves = result.deltaPF >= 0 && (result.deltaDD < 0 || (result.deltaNet > 0 && result.deltaDD <= 0));
  result.qualified = result.maxCorr < MAX_CORR && improves;
  result.status = result.maxCorr >= MAX_CORR ? 'correlated' : improves ? 'qualified' : 'weak_contribution';
  return result;
}

module.exports = { correlation, metrics, reference, compare, MAX_CORR };

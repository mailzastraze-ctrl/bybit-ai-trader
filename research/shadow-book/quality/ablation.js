const {totals,lowerBound} = require('./screen');
const DAY = 86400000;

function conditions(c) {
  const p = c.params ?? {};
  if (['ema_cross','rsi_revert'].includes(c.strategy) && p.trend > 0) return [['trend',{...p,trend:0}]];
  if (c.strategy === 'macd' && p.zero) return [['zero',{...p,zero:0}]];
  if (c.strategy === 'adx_di' && p.thr > -1) return [['adx',{...p,thr:-1}]];
  return [];
}

function compare(base, counter, start, end) {
  const key = t => `${t.entry}:${t.exit}:${t.dir}:${t.reason}`;
  const keys = new Set(base.map(key));
  const other = new Set(counter.map(key));
  const pf = totals(base.map(t=>t.pnl)).pf;
  const equivalent = counter.every(t=>keys.has(key(t))) && base.every(t=>other.has(key(t)));
  const removedPf = totals(counter.map(t=>t.pnl)).pf;
  const drop = pf > 0 && Number.isFinite(pf) && Number.isFinite(removedPf) ? 1-removedPf/pf : null;
  const first = Math.floor(start/DAY);
  const days = Array.from({length:Math.floor(end/DAY)-first+1},()=>[0,1]);
  for (const [rows,sign] of [[base,1],[counter,-1]]) {
    for (const t of rows) days[Math.floor(t.exit/DAY)-first][0] += sign*t.pnl;
  }
  const lower = lowerBound(days);
  return {pf:Number.isFinite(pf)?pf:null, removedPf:Number.isFinite(removedPf)?removedPf:null,
    added:counter.filter(t=>!keys.has(key(t))).length, lost:base.filter(t=>!other.has(key(t))).length,
    relativeDrop:drop, lowerDailyPnl:lower, confirmed:!equivalent && drop>=.15 && lower>0};
}

function ablate(row, x, start, end, prep, simulate) {
  return conditions(x.c).map(([condition, params]) => {
    const variant = prep(x.pair,{...x.c,params});
    const ledger = simulate([variant], {start,end}).trades.filter(t=>t.reason!=='end');
    return {condition,...compare(row.trade_history,ledger,start,end)};
  });
}

module.exports = {ablate};

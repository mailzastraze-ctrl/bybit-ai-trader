const DAY = 86400000;
const SAMPLE_COUNT = 4000;
const TARGET_PF = 1.4;

function totals(values) {
  let gain = 0, loss = 0;
  for (const value of values) {
    gain += Math.max(0, value);
    loss -= Math.min(0, value);
  }
  return {gain, loss, pf: loss ? gain / loss : gain ? Infinity : null};
}

function lowerBound(days) {
  if (!days.length) return null;
  let seed = 123456789;
  function draw() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return Math.floor(seed / 4294967296 * days.length);
  }
  const estimates = [];
  for (let k = 0; k < SAMPLE_COUNT; k++) {
    let pnl = 0, count = 0;
    for (let i = 0; i < days.length;) {
      const start = draw();
      for (let j = 0; j < 3 && i < days.length; j++, i++) {
        const day = days[(start + j) % days.length];
        pnl += day[0];
        count += day[1];
      }
    }
    if (count) estimates.push(pnl / count);
  }
  return estimates.sort((a,b) => a-b)[Math.floor(estimates.length * .05)] ?? null;
}

function tradeReturns(row) {
  return (row.trade_history ?? []).map(t => {
    const notional = t.qty * t.entryPrice;
    return {exit:t.exit, net:t.pnl / notional, gross:t.gross / notional,
      fees:(t.entryFee + t.exitFee) / notional, funding:t.funding / notional};
  });
}

function live(row) {
  const fail = (reason, n = 0, pf = null, lower = null) =>
    ({status:'noise', reason, n, pf:Number.isFinite(pf) ? pf : null, lower});
  if (row.error || row.terminal || !row.fwd) return fail('unavailable');
  const trades = tradeReturns(row);
  const n = trades.length;
  if (n !== row.fwd.n || trades.some(t => !Number.isFinite(t.net))) return fail('invalid_ledger', n);
  const {pf} = totals(row.trade_history.map(t => t.pnl));
  if (n < 15) return fail('sample', n, pf);
  const from = Math.floor(Date.parse(row.frozen) / DAY);
  const through = Math.floor(Date.parse(row.through) / DAY);
  const days = Array.from({length:through - from + 1}, () => [0,0]);
  for (const t of trades) {
    const i = Math.floor(t.exit / DAY) - from;
    if (!days[i]) return fail('invalid_ledger', n, pf);
    days[i][0] += t.net;
    days[i][1]++;
  }
  const lower = lowerBound(days);
  if (!(pf >= 1.3)) return fail('pf', n, pf, lower);
  if (!(lower > 0)) return fail('bootstrap', n, pf, lower);
  return {status:'live', n, pf:Number.isFinite(pf) ? pf : null, noLoss:pf === Infinity, lower};
}

function edge(row) {
  const elapsed = (Date.parse(row.through) - Date.parse(row.frozen)) / DAY;
  const trades = tradeReturns(row).sort((a,b) => a.exit-b.exit);
  const n = trades.length;
  if (row.error || !row.fwd || !(elapsed > 0) || n !== row.fwd.n) return {status:'unavailable'};
  if (!n) return {status:'no_closed_trades', n, monthly:0};
  if (trades.some(t => ![t.net,t.gross,t.fees,t.funding].every(Number.isFinite))) return {status:'unavailable'};
  const values = trades.map(t => t.net - .0005);
  function sufficient(shift) {
    const adjusted = values.map(x => x + shift);
    const {gain,loss} = totals(adjusted);
    return gain > 0 && gain >= TARGET_PF * loss && adjusted.every(x => x > -1)
      && adjusted.reduce((sum,x) => sum + Math.log1p(x), 0) > 0;
  }
  let low = -Math.max(...values), high = .01 - Math.min(...values);
  for (let i = 0; i < 50; i++) {
    const mid = (low+high)/2;
    if (sufficient(mid)) high = mid;
    else low = mid;
  }
  const mean = values.reduce((a,b) => a+b,0)/n;
  return {n, monthly:n*30/elapsed, meanNetBp:mean*10000, requiredNetBp:(mean+high)*10000,
    gapBp:Math.max(0,high)*10000, hurdleMet:sufficient(0),
    status:n < 15 ? 'thin_sample' : sufficient(0) ? 'meets_model' : 'below_model'};
}

module.exports = {live, edge, lowerBound, totals};

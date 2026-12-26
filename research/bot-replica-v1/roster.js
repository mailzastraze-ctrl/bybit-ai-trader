'use strict';

// Reuse the native replay of the exact existing demo recipes as the comparison series.
const fs = require('node:fs');
const { inv, prep, simulate } = require('../shadow-book/shadow');
const day = 86_400_000;
const end = Date.parse('2026-12-26T00:00:00Z');
const recipes = Object.entries(inv.pairs).flatMap(([pair, rows]) => rows
  .filter(row => row.group === 'C').map(row => prep(pair, row)));
if (recipes.length !== 11) throw Error('Incomplete demo comparison roster');
const start = Math.ceil(Math.max(end - 360 * day, ...recipes.map(row => row.first)) / day) * day;
const days = (end - start) / day;
if (days < 90 || !recipes.every(row => row.meta.end >= end)) throw Error('Incomplete roster comparison window');
const equity = Array(days + 1).fill(0);
for (const row of recipes) {
  const run = simulate([row], { start, end, capital: 10000 / recipes.length });
  for (let i = 0; i <= days; i++) equity[i] += run.eq[i * day / run.step];
}
const returns = equity.slice(1).map((value, i) => value / equity[i] - 1);
if (!returns.every(Number.isFinite)) throw Error('Invalid comparison returns');
const [, , , output, nativeRun] = process.argv;
fs.writeFileSync(output, JSON.stringify({ start, end, returns, native_run: Number(nativeRun) }) + '\n');

// Bounded diagnostics for the archived Search3 and Flow engines.
const fs = require('node:fs');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const [lab, budgetArg, input, output, configArg, symbol] = process.argv.slice(2);
const budget = Number(budgetArg);
const ids = new Set(configArg?.split(',').filter(Boolean));
if (!['search3', 'flow'].includes(lab) || !input || !output || !ids.size ||
    !Number.isSafeInteger(budget) || budget < ids.size || budget > 2000) {
  throw Error('Usage: node replay.js search3|flow BUDGET INPUT OUTPUT CONFIG_ID[,ID] [FLOW_SYMBOL]');
}
function selected(configs) {
  const found = configs.filter(conf => ids.has(conf.id));
  if (found.length !== ids.size) throw Error('unknown configuration ID');
  return found;
}
if (lab === 'search3') {
  const {gridConfigs} = require('../../../screener/s3lib');
  selected(gridConfigs());
  const result = spawnSync(process.execPath, [require.resolve('../../../screener/grid'),
    '--panel', input, '--worlds', 'real', '--only', [...ids].join(','), '--out', output, '--workers', '2'],
  {stdio: 'inherit'});
  if (result.error) throw result.error;
  process.exit(result.status ?? 1);
}
if (!symbol || !/^[A-Z0-9]+USDT$/.test(symbol)) throw Error('Flow requires one USDT symbol');
const flow = require('../../../screener/flow');
const data = require('../../../screener/flowlib');
const configs = selected(flow.configs()).map((conf, idx) => ({...conf, idx}));
const candles = data.loadAsset(path.join(input, 'cache'), symbol);
if (!candles) throw Error('missing Flow archive for ' + symbol);
const pair = symbol.slice(0, -4) + '/USDT:USDT';
const loadSeries = kind => data.readJson(path.join(input, 'funding', data.seriesFile(pair, kind)));
const trades = flow.assetTrades(configs, candles, loadSeries('funding'), loadSeries('oi1h'));
fs.writeFileSync(output, JSON.stringify({symbol, budget, configs: configs.map(conf => ({
  id: conf.id, n: (trades.get(conf.idx)?.length ?? 0) / 7,
  trades: Array.from(trades.get(conf.idx) ?? []),
}))}) + '\n');

// Render the already recorded OR trials using the same descriptions as Autolab.
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const genome = require('../../../screener/auto/genome');

const journal = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'trials.json.gz'))));
const columns = ['Рецепт', 'Рынок', 'ТФ', 'Цикл', 'Форма', 'Правило', 'Отказ',
  'R1 PF', 'V доходность %', 'V PF', 'V просадка %', 'Стресс T+V доходность %', 'Стресс T+V PF', 'DSR'];
const rows = journal.audit.structural.flatMap(({ cycle, result }) => result.assets.flatMap(asset =>
  asset.recs.filter(record => record.r0 && genome.isStructural(record.g)).map(record => [
    record.k, record.pair.replace('/USDT:USDT', 'USDT'), record.tf, cycle + 1,
    genome.entryShape(record.g), genome.describe(record.g), record.why,
    record.r1?.pf, record.v?.net, record.v?.pf, record.v?.dd, record.stress?.net, record.stress?.pf, record.dsr?.p,
  ])));

const field = value => {
  const cell = String(value ?? '');
  return /[",\r\n]/.test(cell) ? '"' + cell.replaceAll('"', '""') + '"' : cell;
};
process.stdout.write([columns, ...rows].map(row => row.map(field).join(',')).join('\n') + '\n');

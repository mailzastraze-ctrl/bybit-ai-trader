// Engine ↔ bot exit parity, the engine side: the owner's engine on the same OKX candles and window
// as the bot's research backtest (scripts/diag/parity_bot.py), then trade by trade against both
// bot variants (tick trail / trail on closed candles). Gross price returns, equal weight per trade,
// so the comparison is about entries and exits only (no sizing, fees or funding).
//   node scripts/diag/parity_engine.js work/diag
'use strict';
const fs = require('fs');
const path = require('path');
const E = require('../../screener/engine.js');
const S = require('../../screener/screen.js');

const dir = process.argv[2];
const cfgs = JSON.parse(fs.readFileSync(path.join(__dirname, 'configs.json'), 'utf8'));
const bot = JSON.parse(fs.readFileSync(path.join(dir, 'bot.json'), 'utf8'));
const START = Date.UTC(2024, 2, 16), END = Date.UTC(2026, 11, 1);
const IV = { '2h': '120', '4h': '240', '6h': '360', '12h': '720' };

function stats(rs) {
  const pos = rs.filter((r) => r > 0).reduce((a, b) => a + b, 0), neg = -rs.filter((r) => r < 0).reduce((a, b) => a + b, 0);
  const mean = rs.length ? rs.reduce((a, b) => a + b, 0) / rs.length : 0;
  return { n: rs.length, pf: neg > 0 ? +(pos / neg).toFixed(3) : null, mean_pct: +(100 * mean).toFixed(3) };
}
const ms = (s) => Date.parse(String(s).replace(' ', 'T').replace(/\+00:00$/, 'Z').replace(/(\d)$/, '$1Z'));

const out = [];
for (const c of cfgs) {
  const run = bot.runs.find((r) => r.id === c.id);
  const f = path.join(dir, `${c.id}.candles.json`);
  if (!run || !fs.existsSync(f)) { out.push({ id: c.id, missing: true }); continue; }
  const d = JSON.parse(fs.readFileSync(f, 'utf8'));
  const strat = E.getBuiltin(c.rule);
  const p = S.symmetric(c.rule, { ...c.engine });
  const from = d.t.findIndex((t) => t >= START), to = (() => { let k = d.t.length - 1; while (k > 0 && d.t[k] >= END) k--; return k; })();
  const r = E.run(d, strat, p, S.settings(c.exits, null), { from, to, iv: IV[c.tf] });
  const eng = r.bt.trades.filter((t) => t.reason !== 'end').map((t) => ({ open: t.et, close: t.xt, ep: t.ep, xp: t.xp, dir: t.dir, why: t.reason,
    r: t.dir * (t.xp / t.ep - 1) }));
  const row = { id: c.id, rule: c.rule, tf: c.tf, coin: c.coin, batch: c.batch, engine: { ...stats(eng.map((t) => t.r)), exits: count(eng.map((t) => t.why)) } };
  for (const mode of ['tick', 'close']) {
    const bt = (run[mode] || []).map((t) => ({ open: ms(t.open), close: ms(t.close), dir: t.short ? -1 : 1, why: t.why,
      r: (t.short ? -1 : 1) * (t.xp / t.ep - 1) }));
    const byOpen = new Map(bt.map((t) => [t.open, t]));
    let matched = 0, sameExit = 0, dExit = 0;
    const diffs = [];
    for (const t of eng) {
      const b = byOpen.get(t.open);
      if (!b || b.dir !== t.dir) continue;
      matched++;
      if (b.close === t.close) sameExit++;
      else if (b.close < t.close) dExit++;
      diffs.push(b.r - t.r);
    }
    if (mode === 'close') {  // the first differences, for reading
      const iso = (x) => new Date(x).toISOString().slice(0, 16);
      const lastExit = (t) => { const prev = eng.filter((u) => u.close <= t.open).pop(); return prev ? iso(prev.close) + ' ' + prev.why : '-'; };
      row.unmatched = eng.filter((t) => !byOpen.has(t.open)).slice(0, 6).map((t) => `${iso(t.open)} ${t.dir > 0 ? 'L' : 'S'} after ${lastExit(t)}`);
      row.botOnly = bt.filter((b) => !eng.some((t) => t.open === b.open)).slice(0, 4).map((b) => `${iso(b.open)} ${b.dir > 0 ? 'L' : 'S'} ${b.why}`);
      row.exitDiff = eng.filter((t) => byOpen.has(t.open) && byOpen.get(t.open).close !== t.close).slice(0, 6)
        .map((t) => { const b = byOpen.get(t.open); return `${iso(t.open)} engine ${t.why} ${iso(t.close)} ${(100 * t.r).toFixed(2)}% | bot ${b.why} ${iso(b.close)} ${(100 * b.r).toFixed(2)}%`; });
    }
    row[mode] = { ...stats(bt.map((t) => t.r)), exits: count(bt.map((t) => t.why)), matched_entries: matched,
      same_exit_bar: sameExit, bot_exits_earlier: dExit,
      mean_gap_pct: diffs.length ? +(100 * diffs.reduce((a, b) => a + b, 0) / diffs.length).toFixed(3) : null };
  }
  out.push(row);
}
function count(a) { const o = {}; for (const x of a) o[x] = (o[x] || 0) + 1; return o; }
fs.writeFileSync(path.join(dir, 'parity.json'), JSON.stringify(out, null, 1));
for (const r of out) {
  if (r.missing) { console.log(r.id, 'missing'); continue; }
  console.log(`${r.id} ${r.rule} ${r.tf} ${r.coin}  batch engPF ${r.batch.engine_pf} botPF ${r.batch.bot_pf}`);
  console.log(`   engine      n ${r.engine.n} PF ${r.engine.pf} mean ${r.engine.mean_pct}%  ${JSON.stringify(r.engine.exits)}`);
  for (const m of ['tick', 'close']) {
    const x = r[m];
    console.log(`   bot ${m.padEnd(6)} n ${x.n} PF ${x.pf} mean ${x.mean_pct}%  matched ${x.matched_entries} same exit ${x.same_exit_bar} earlier ${x.bot_exits_earlier} gap ${x.mean_gap_pct}%  ${JSON.stringify(x.exits)}`);
  }
  for (const k of ['unmatched', 'botOnly', 'exitDiff']) for (const l of r[k] || []) console.log(`     ${k}: ${l}`);
}

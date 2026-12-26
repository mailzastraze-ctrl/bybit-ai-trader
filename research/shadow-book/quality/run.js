const fs = require('node:fs');
const path = require('node:path');
const {live,edge} = require('./screen');
const archive = path.join(__dirname,'../archive.json');
const file = process.argv[2] ?? (fs.existsSync(archive) ? archive : path.join(__dirname,'../state.json'));
const out = process.argv[3] ?? __dirname;
const state = JSON.parse(fs.readFileSync(file));
const buckets = new Map();
const rows = state.strategies.map(row=>{
  const quality = live(row);
  const required = edge(row);
  const key = row.pair + ' ' + row.timeframe;
  if (!buckets.has(key)) buckets.set(key,[]);
  buckets.get(key).push(required);
  return {id:row.id,pair:row.pair,timeframe:row.timeframe,group:row.group,rank:row.rank,quality,edge:required,
    ablation:quality.status==='live'?row.ablation??null:null};
});
const good = rows.filter(row=>row.quality.status==='live');
const confirmed = good.filter(row=>row.ablation?.retained?.length);
const unchecked = good.filter(row=>!row.ablation || row.ablation.error);
const sample = rows.filter(row=>row.quality.n>=15);
const reasons = {};
for (const row of rows) reasons[row.quality.reason ?? 'live'] = (reasons[row.quality.reason ?? 'live']??0)+1;
const median = xs => {const v=xs.sort((a,b)=>a-b);const i=Math.floor(v.length/2);return !v.length?null:v.length%2?v[i]:(v[i-1]+v[i])/2;};
const groups = [...buckets.entries()].map(([market, rs])=>{
  const measured=rs.filter(r=>r.n>0);
  return {market, recipes:rs.length, measured:measured.length, zero:rs.filter(r=>r.n===0).length,
    unavailable:rs.filter(r=>r.status==='unavailable').length, n15:rs.filter(r=>r.n>=15).length,
    breaches:measured.filter(r=>!r.hurdleMet).length,
    monthly:median(rs.filter(r=>r.monthly!==undefined).map(r=>r.monthly)),
    requiredNetBp:median(measured.map(r=>r.requiredNetBp)), gapBp:median(measured.map(r=>r.gapBp))};
});
const edgeSummary = rows.reduce((m,r)=>(m[r.edge.status]=(m[r.edge.status]??0)+1,m),{});
const fmt = n => Number.isFinite(n) ? n.toFixed(2) : '—';
const demo = state.groups.C;
const recommendation = confirmed.length===0 && unchecked.length===0
  ? `Рекомендация владельцу — приостановить новые входы текущего демо-ростера, сохранив исполнение выходов по открытым позициям. В тени у общего кошелька демо PF ${demo.pf} на ${demo.n} закрытиях, доходность ${demo.ret}%, просадка ${demo.dd}%. В составе в тени живых ${good.filter(r=>r.group==='C').length}, среди всего пула подтверждённых вкладов ${confirmed.length}. Это основание для паузы при текущем уровне данных. Оценка будущего ожидания требует более длинного форварда. Решение применяется отдельно по разрешению владельца.`
  : `Живых с подтверждённым вкладом ${confirmed.length}, живых с незавершённой проверкой ${unchecked.length}.`;
const result = {end:state.end,total:rows.length,live:good.length,confirmed:confirmed.length,
  withoutAblation:unchecked.length,reasons,edgeSummary,demo:{pf:demo.pf,n:demo.n,ret:demo.ret,dd:demo.dd},groups,rows};
fs.mkdirSync(out,{recursive:true});
fs.writeFileSync(path.join(out,'result.json'),JSON.stringify(result)+'\n');
fs.writeFileSync(path.join(out,'RESULT.md'),`# Качество тени и минимальный край

Срез ${state.end}. Живых ${good.length} из ${rows.length}. Меньше 15 закрытий у ${reasons.sample??0}, нет действующей записи у ${reasons.unavailable??0}, порог PF не пройден у ${reasons.pf??0}, бутстрэп не пройден у ${reasons.bootstrap??0}.

| Рецепт с ≥15 сделками | Закрыто | PF | Нижняя граница среднего P/L |
|---|---:|---:|---:|
${sample.map(r=>`| ${r.id} | ${r.quality.n} | ${fmt(r.quality.pf)} | ${fmt(100*r.quality.lower)}% |`).join('\n')}

Ablation выполнен для ${good.filter(r=>r.ablation?.tests?.length).length} рецептов; подтверждённых вкладов ${confirmed.length}. При фиксации уже исполненных входов удаление фильтра не меняет эти сделки. Сравнение выполняется на объединении исходных и контрфактических входов за то же окно.

Минимальный край рассчитан по ${groups.length} сочетаниям рынка и ТФ. Без закрытых сделок ${edgeSummary.no_closed_trades??0}, тонкая выборка ${edgeSummary.thin_sample??0}, достаточная выборка ниже расчётного порога ${edgeSummary.below_model??0}, выше расчётного порога ${edgeSummary.meets_model??0}. Для каждого рецепта JSON хранит реальный темп и требуемую среднюю чистую сделку в б.п. после haircut. Частота сама по себе не ограничивает PF сверху. При нуле сделок положительный Calmar на наблюдаемом темпе недостижим.

${recommendation}
`);
console.log(JSON.stringify({total:rows.length,live:good.length,confirmed:confirmed.length,reasons,edgeSummary,groups:groups.length}));

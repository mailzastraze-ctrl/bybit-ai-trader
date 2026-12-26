'use strict';
// Independent single-wallet event replay. Signal definitions are shared with the frozen recipe contract;
// the execution loop below does not import shadow.js, consume its previous state, or use its simulator.
const fs = require('fs'), path = require('path');
const E = require('../../screener/engine.js'), X = require('../../screener/external-models.js');
const [work, publishedFile, replayFile, outFile] = process.argv.slice(2);
const read = p => JSON.parse(fs.readFileSync(p, 'utf8'));
const inv = read(path.join(work, 'inventory.json')), published = read(publishedFile), replay = read(replayFile);
const H = 3600000, D = 24*H, FEE = .00055, MAKER = .0002, SLIP = .0002;
const key = (r,p=r.pair) => JSON.stringify([r.id,p,r.group,r.rank]);
const index = rows => {
  const m = new Map();
  for (const row of rows) {
    const k = key(row);
    if (m.has(k)) throw Error('duplicate row '+k);
    m.set(k,row);
  }
  return m;
};
const old = index(published.strategies), fresh = index(replay.strategies);
const errors = [], unavailable = [], archived = [], total = {recipes:0, candles:0, signalBars:0, ambiguous:0, blockedPosition:0,
  insufficientWallet:0, invalidAtr:0, sizeRejected:0, entries:0, closed:0, open:0, endpointEntrySignals:0};
const expected = new Set(), byTimeframe = {};
function equal(a,b,label) {
  if (a === b) return;
  if (typeof a === 'number' && typeof b === 'number' && Number.isFinite(a) && Number.isFinite(b)
      && Math.abs(a-b)<=1e-10*Math.max(1,Math.abs(a),Math.abs(b))) return;
  if (a && b && typeof a==='object' && typeof b==='object' && Array.isArray(a)===Array.isArray(b)) {
    const ka=Object.keys(a).sort(), kb=Object.keys(b).sort();
    if (ka.length===kb.length && ka.every((k,i)=>k===kb[i])) {
      for (const k of ka) equal(a[k],b[k],label+'.'+k);
      return;
    }
  }
  throw Error(label+' mismatch: '+JSON.stringify(a)+' vs '+JSON.stringify(b));
}
function equalClosed(referenceRows, recorded, label, published = false) {
  // Published archives from before execution attribution have no optional exit details.
  const expected = published ? referenceRows.map(({exit_details, ...trade}, i) =>
    recorded[i]?.exit_details === undefined ? trade : {...trade, exit_details}) : referenceRows;
  equal(expected, recorded, label);
}
function reference(pair, recipe, get) {
  const atlas=recipe.strategy==='atlas_frozen', execution=atlas?900000:H, tf=atlas?'15m':'1h';
  const meta=get('meta'), fund=get('funding'), d=get(recipe.timeframe), h=get(tf);
  const iv=recipe.timeframe.endsWith('m')?parseInt(recipe.timeframe)*60000:recipe.timeframe.endsWith('d') ? parseInt(recipe.timeframe)*D : parseInt(recipe.timeframe)*H;
  const start=Math.ceil(Date.parse(recipe.frozen)/H)*H, end=inv.delistings?.[pair]?.end <= inv.end ? inv.delistings[pair].end : inv.end;
  if (meta.end!==end || h.t.at(-1)+execution!==end || d.t.at(-1)+iv!==Math.floor(end/iv)*iv)
    throw Error('wrong endpoint');
  if (!meta.coverage[recipe.timeframe]?.usable || !meta.coverage[tf]?.usable) throw Error('coverage');
  for (const [series,step] of [[d,iv],[h,execution]]) {
    if (series.t.some((t,i)=>i>0 && t-series.t[i-1]!==step)) throw Error('gap');
  }
  if (end>start && Math.max(d.t[500]+iv,h.t[0],fund.t[0])>start) throw Error('warmup');
  if (!fund.t.length || fund.t[0]>meta.launch+2*D || fund.t.at(-1)<end-D) throw Error('funding coverage');
  let signals,atr;
  if(atlas) {
    const a=get(recipe.id+'-atlas');
    if(a.t.length!==d.t.length||a.sig.length!==d.t.length||a.atr.length!==d.t.length||a.t.some((t,i)=>t!==d.t[i]))throw Error('Atlas signals');
    signals={longEntry:a.sig.map(v=>v&&a.side===1),shortEntry:a.sig.map(v=>v&&a.side===-1),
      longExit:new Uint8Array(d.t.length),shortExit:new Uint8Array(d.t.length)};
    atr=a.atr.map(v=>v===null?NaN:v);
  }else {
    const base=recipe.strategy==='external_frozen'?X.native:E.getBuiltin(recipe.strategy);
    if (!base) throw Error('unknown strategy');
    signals=E.normalizeSignals(base.signals(d,E.paramsWithDefaults(base,recipe.params),E.ta),d.c.length);
    atr=E.ta.atr(d.h,d.l,d.c,14);
  }
  const funding=E.prepare(h,fund.t,fund.r,String(execution/60000)).fundBar;
  const counts={signalBars:0,ambiguous:0,blockedPosition:0,insufficientWallet:0,invalidAtr:0,sizeRejected:0,entries:0};
  let wallet=1000, position=null, ledger=[], caps=0, liquidations=0;
  const exits=recipe.exits, leverage=Math.min(1,Math.max(...meta.tiers.map(t=>t[2])));
  const tiers=meta.tiers.filter(t=>t[2]>=leverage), maxNotional=Math.max(...tiers.map(t=>t[0]));
  const qty=meta.qty||{}, step=+qty.qtyStep||0, minQty=+qty.minOrderQty||0, minNotional=+qty.minNotionalValue||0;
  function settle(raw,reason,at,maker=false,details=null) {
    const p=position, px=reason==='liq'?raw:raw*(1-(maker?0:p.dir*SLIP));
    const fee=reason==='liq'?0:p.qty*px*(maker?MAKER:FEE);
    const gross=reason==='liq'?-p.margin:p.dir*p.qty*(px-p.ep);
    wallet+=gross-fee;
    const pnl=gross-fee-p.entryFee+p.fund;
    ledger.push({coin:pair,entry:p.et,exit:at,dir:p.dir,pnl,ret:100*pnl/p.base,reason,lev:leverage,dist:p.dist,
      entryPrice:p.ep,exitPrice:px,qty:p.qty,gross,entryFee:p.entryFee,exitFee:fee,funding:p.fund,
      ...(details ? {exit_details:details} : {})});
    if(reason==='liq')liquidations++;
    position=null;
  }
  const i0=(start-h.t[0])/execution, i1=(end-h.t[0])/execution;
  if(end>start && (!Number.isInteger(i0)||i0<0||i1>h.t.length))throw Error('execution range');
  for(let i=i0;i<i1;i++) {
    const t=h.t[i], k=(t-d.t[0])/iv-1, boundary=Number.isInteger(k)&&k>=500&&k<d.t.length;
    if(position) {
      const cost=-position.dir*position.qty*h.o[i]*funding[i];wallet+=cost;position.fund+=cost;
      if(Number.isInteger(k)&&k>=0) {
        const crossed = position.dir>0?signals.longExit[k]:signals.shortExit[k];
        if(crossed || (exits.hold>0&&t-position.et>=exits.hold*iv))
          settle(h.o[i],'signal/time',t,false,{trigger:crossed?'signal':'time'});
      }
    }
    if(boundary&&(signals.longEntry[k]||signals.shortEntry[k])) {
      counts.signalBars++;
      if(position)counts.blockedPosition++;
      else if(wallet<=0)counts.insufficientWallet++;
      else if(signals.longEntry[k]&&signals.shortEntry[k])counts.ambiguous++;
      else if(!(atr[k]>0))counts.invalidAtr++;
      else {
        const dir=signals.longEntry[k]?1:-1, baseWallet=Math.max(0,wallet);
        const want=baseWallet*leverage;
        let margin=Math.min(want/leverage,Math.max(0,wallet)/(1+leverage*FEE));
        if(margin*leverage>maxNotional){margin=maxNotional/leverage;caps++;}
        const ep=h.o[i]*(1+dir*SLIP);
        let q=margin*leverage/ep;if(step>0)q=Math.floor(q/step+1e-9)*step;
        const notional=q*ep;
        if(!(q>0)||q<minQty||notional<minNotional)counts.sizeRejected++;
        else {
          margin=notional/leverage;
          const tier=tiers.find(z=>z[0]>=notional)||tiers.at(-1);
          const fee=notional*FEE;wallet-=fee;counts.entries++;
          position={dir,ep,qty:q,margin,base:baseWallet,mmr:tier[1]/100,entryFee:fee,fund:0,et:t,
            sl:ep-dir*exits.sl*atr[k],tp:exits.tp>0?ep+dir*exits.tp*exits.sl*atr[k]:null,
            trail:exits.tr>0?ep-dir*exits.tr*atr[k]:null,hi:ep,lo:ep,dist:exits.sl*atr[k]/ep};
        }
      }
    }
    if(!position)continue;
    const p=position, stop=p.trail===null?p.sl:p.dir>0?Math.max(p.sl,p.trail):Math.min(p.sl,p.trail);
    const liq=p.ep-p.dir*(p.margin-p.mmr*p.qty*p.ep)/p.qty;
    const bad=p.dir>0?h.l[i]:h.h[i], good=p.dir>0?h.h[i]:h.l[i];
    const adverse=(a,b)=>p.dir>0?a<=b:a>=b, favorable=(a,b)=>p.dir>0?a>=b:a<=b;
    // Open first; then conservative adverse-first intrabar event priority.
    if(adverse(h.o[i],liq))settle(h.o[i],'liq',t);
    else if(adverse(h.o[i],stop))settle(h.o[i],'stop',t,false,{reference:stop});
    else if(p.tp!==null&&favorable(h.o[i],p.tp))settle(h.o[i],'tp',t,true,{reference:p.tp});
    else if((p.dir>0?liq>=stop:liq<=stop)&&adverse(bad,liq))settle(liq,'liq',t+execution);
    else if(adverse(bad,stop))settle(stop,'stop',t+execution,false,{reference:stop});
    else if(adverse(bad,liq))settle(liq,'liq',t+execution);
    else if(p.tp!==null&&favorable(good,p.tp))settle(p.tp,'tp',t+execution,true,{reference:p.tp});
    else {
      p.hi=Math.max(p.hi,h.h[i]);p.lo=Math.min(p.lo,h.l[i]);
      const j=(t+execution-d.t[0])/iv-1;
      if(p.trail!==null&&Number.isInteger(j)&&j>=0&&Number.isFinite(atr[j])) {
        const next=p.dir>0?p.hi-exits.tr*atr[j]:p.lo+exits.tr*atr[j];
        p.trail=p.dir>0?Math.max(p.trail,next):Math.min(p.trail,next);
      }
    }
  }
  if(position)settle(h.c[i1-1],'end',end);
  const closed=ledger.filter(t=>t.reason!=='end'), open=ledger.find(t=>t.reason==='end')||null;
  // Independent native-bar enumeration checks that the hourly event scan saw every eligible signal.
  const eligible=d.t.reduce((n,t,k)=>n+Number(k>=500&&t+iv>=start&&t+iv<end&&
    Boolean(signals.longEntry[k]||signals.shortEntry[k])),0);
  equal(counts.signalBars,eligible,'native-bar enumeration');
  const j=(end-d.t[0])/iv-1;
  const terminal=Number(end>=start&&Number.isInteger(j)&&j>=500&&j<d.t.length&&Boolean(signals.longEntry[j]||signals.shortEntry[j]));
  return {counts,closed,open,caps,liquidations,candles:Math.max(0,i1-i0),terminal};
}
if(Date.parse(published.end)!==inv.end||Date.parse(replay.end)!==inv.end)throw Error('snapshot does not match frozen inventory');
for(const [pair, recipes] of Object.entries(inv.pairs)) {
  const cache=new Map();
  const get=k=>{
    if(!cache.has(k))cache.set(k,read(path.join(work,'native',pair.replace(/[/:]/g,'_')+'__'+k+'.json')));
    return cache.get(k);
  };
  for(const c of recipes) {
    if(c.strategy==='benchmark')continue;
    const k=key(c,pair);if(expected.has(k))throw Error('duplicate inventory identity '+k);expected.add(k);
    try {
      const o=old.get(k), n=fresh.get(k);
      if(!o||!n)throw Error('missing published/replayed row');
      if(o.terminal?.complete) {
        if(!n.terminal?.complete)throw Error('terminal archive replay unavailable');
        const a=reference(pair,c,get);
        equalClosed(a.closed,o.last_good.trade_history,'archived published closed',true);
        equalClosed(a.closed,n.last_good.trade_history,'archived replay closed');
        equal(a.open,o.last_good.open_position||null,'archived published mark');
        equal(a.open,n.last_good.open_position||null,'archived replay mark');
        equal(o.last_good.fwd,n.last_good.fwd,'archived forward stats');
        equal(n.terminal.settlement_pending,Boolean(a.open),'archived settlement pending');
        archived.push({key:k,closed:a.closed.length,settlement_pending:Boolean(a.open)});
        continue;
      }
      if(o.error) {
        // A known unavailable recipe is never certified as a match. Audit it separately.
        // A newly missing previously valid record is still a hard failure below.
        if(!n.error)throw Error('published unavailable but replay unexpectedly usable');
        unavailable.push({key:k,published:o.error,replayed:n.error});
        continue;
      }
      if(n.error)throw Error('previously valid recipe failed replay');
      const a=reference(pair,c,get);
      equalClosed(a.closed,o.trade_history,'published closed',true);equal(a.open,o.open_position||null,'published open');
      equalClosed(a.closed,n.trade_history,'candidate closed');equal(a.open,n.open_position||null,'candidate open');
      equal(o.fwd,n.fwd,'forward stats');
      equal(n.fwd.n,a.closed.length,'closed count');equal(n.fwd.open,Number(Boolean(a.open)),'open count');
      for(const [field,v] of Object.entries(a.counts))equal(n.execution?.[field]??0,v,'execution '+field);
      equal(n.execution?.notionalCaps??0,a.caps,'notional caps');equal(n.execution?.liquidations??0,a.liquidations,'liquidations');
      total.recipes++;total.candles+=a.candles;total.closed+=a.closed.length;total.open+=Number(Boolean(a.open));
      total.endpointEntrySignals+=a.terminal;
      for(const [field,v] of Object.entries(a.counts))total[field]+=v;
      byTimeframe[c.timeframe]=(byTimeframe[c.timeframe]||0)+1;
    }catch(e){errors.push({key:k,error:String(e.message||e)});}
  }
}
if(expected.size!==old.size||expected.size!==fresh.size)errors.push({error:'inventory/state size mismatch'});
const result={snapshot:published.end,expected:expected.size,matched:total.recipes,archived,unavailable,total,byTimeframe,errors,
  method:'Independent one-position execution using frozen indicator definitions; exact discrete fields and numeric tolerance 1e-10 relative/absolute. Terminal close signals are reported separately, not filled without the next hour.'};
fs.writeFileSync(outFile,JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify({...result,errors:errors.slice(0,10)},null,2));
if(errors.length || !total.recipes || total.recipes+unavailable.length+archived.length!==expected.size)process.exitCode=1;

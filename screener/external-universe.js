'use strict';
// Uses the company's native execution and unchanged thresholds. Source performance is NOT reused.
const fs=require('fs'),path=require('path'),E=require('./engine.js'),S=require('./screen.js'),R=require('./recheck.js');
const {strat}=require('./external-models.js');
const [dir,rawFile,listingFile,shardArg,parityDir]=process.argv.slice(2);
const registry=require('../research/market-audit-next/candidates.json').candidates;
const listing=JSON.parse(fs.readFileSync(listingFile));
const shard=Number(shardArg), listed=new Set(listing.crypto.filter(c=>c.shard===shard).map(c=>c.pair));
const raw=JSON.parse(fs.readFileSync(rawFile));
raw.external_results=[];raw.external_survivors=[];raw.external_decoy_scores=[];
const day=86400000;
function read(c,tf){return JSON.parse(fs.readFileSync(path.join(dir,R.base(c.pair)+'__'+tf+'.json')));}
function validate(d,f,step){
 if(!Array.isArray(d.t)||!d.t.length||d.t.some((t,i)=>!Number.isFinite(t)||(i&&t-d.t[i-1]!==step)))throw Error('candle gap');
 for(const k of ['o','h','l','c','v'])if(!d[k]||d[k].length!==d.t.length||d[k].some(x=>!Number.isFinite(x)))throw Error('invalid OHLCV');
 if(d.t.some((_,i)=>d.l[i]<=0||d.h[i]<Math.max(d.o[i],d.c[i],d.l[i])||d.l[i]>Math.min(d.o[i],d.c[i])||d.v[i]<0))throw Error('invalid OHLCV shape');
 if(!f.t.length||f.t.length!==f.r.length||f.r.some(x=>!Number.isFinite(x))||f.t[0]>d.t[0]+day||f.t.at(-1)<d.t.at(-1)-day||f.t.some((t,i)=>!Number.isFinite(t)||(i&&(t<=f.t[i-1]||t-f.t[i-1]>day))))throw Error('funding incomplete');
}
function neighbors(c){
 const p=c.params, out=[];
 const steps={fast:1,slow:2,signal:1,adx:2,ema:10,lookback:1,volume_ema:2,n: c.model==='grok_don'?5:1,lo:5,hi:5};
 for(const k of Object.keys(p))if(steps[k])for(const s of [-1,1]){
  const q={...p,[k]:p[k]+s*steps[k]};
  if(q[k]>0&&(!q.fast||!q.slow||q.fast<q.slow)&&(!q.lo||q.lo<q.hi))out.push(q);
 }
 return out;
}

const pick=m=>({trades:m.trades,pf:m.pf,net:m.netPct,dd:m.maxDD,sharpe:m.sharpe,win:m.winRate,tpm:m.tradesPerMonth,years:m.days/365});
function audit(c,d,iv,fund,full){
 const st=strat(c),p=c.params,end=d.c.length-1,warm=300,hold=d.t.findIndex(t=>t>=d.t[end]-90*day),year=d.t.findIndex(t=>t>=d.t[hold]-365*day);
 if(d.t[end]-d.t[0]<900*day||year-warm<365*day/(iv*60000)||hold<=year)throw Error('insufficient history for native exam');
 const exits={sl:c.sl_atr,tp:+(c.tp_atr/c.sl_atr).toFixed(6),tr:c.trail_atr,hold:(c.model==='false'||c.model==='macd_adaptive_adx')?p.hold:500};
 const settings={...S.settings(exits,d),funding:true};
 const run=(data,params,from,to,stress=1)=>E.run(data,st,params,{...settings,takerFee:settings.takerFee*stress,makerFee:settings.makerFee*stress,slippage:settings.slippage*stress},{from,to,iv:String(iv),fundBar:fund});
 const a=run(d,p,warm,hold-1),A=pick(a.m),r2=S.steadiness(a.bt.eq,0).r2;
 const parts=[0,1,2].every(k=>{const x=Math.floor(k*a.bt.eq.length/3),y=Math.floor((k+1)*a.bt.eq.length/3)-1;return y>x&&a.bt.eq[y]>a.bt.eq[x]});
 const stability=A.trades>=20&&A.tpm>=.5&&A.tpm<=12&&A.pf>=1.4&&A.net>0&&A.dd<=25&&r2>=.75&&parts;
 if(!full&&!stability)return {score:0};
 const nb=neighbors(c), robust=nb.length?nb.filter(q=>{const m=run(d,q,warm,hold-1).m;return m.netPct>0&&m.pf>=1.15}).length/nb.length:0;
 const b=run(d,p,hold,end),B=pick(b.m),w=run(d,p,year,hold-1),wf=pick(w.m);
 const mc=E.monteCarlo(a.bt.trades.concat(b.bt.trades).map(t=>t.pct),{sims:600,method:'bootstrap',seed:99});
 const stress=run(d,p,warm,end,1.5).m;
 const checks={stability,neighbors:robust>=.7,last90:B.trades>=1&&B.net>=0&&B.dd<=25,fixed_year:wf.trades>=1&&wf.pf>=1.1&&wf.net>0,monte_carlo:mc.ddQ[4]<=35&&mc.probLoss<=10,stress:stress.netPct>0};
 const pass=Object.values(checks).every(Boolean);
 const score=pass?A.sharpe*r2*robust:0;
 const row={strategy:'external_frozen',family:'external_frozen',name:c.model+' '+c.coin+' (native)',pair:c.pair,timeframe:c.timeframe,params:{model:c.model,...p},exits,A,B,r2,robust,wf,mc:{dd95:mc.ddQ[4],ploss:mc.probLoss},p:1,score,holdout_from:d.t[hold],wf_from:d.t[year],candidate_id:c.id};
 if(!full)return {score};
 let nulls=null;
 if(pass&&score>0){
  let exceed=0;
  for(let seed=1;seed<=999;seed++){
   const q=run(R.nullHistory(d,seed),p,warm,hold-1);
   // Same fixed statistic on every history; robust constant cancels.
   if(q.m.sharpe*S.steadiness(q.bt.eq,0).r2>=A.sharpe*r2)exceed++;
  }
  nulls={n:999,exceed,p:(exceed+1)/1000};
 }
 return {row,checks,score,nulls,native_full:pick(run(d,p,warm,end).m),stress:pick(stress),history:{from:d.t[0],to:d.t[end],bars:d.t.length}};
}
fs.mkdirSync(parityDir,{recursive:true});
for(const c of registry.filter(x=>listed.has(x.pair))){
 const result={id:c.id,pair:c.pair,config:c,status:'failed'};
 try{
  const d=read(c,c.timeframe),f=read(c,'funding'),iv=Number(c.timeframe.slice(0,-1))*60;
  validate(d,f,iv*60000);
  const fund=E.prepare(d,f.t,f.r,String(iv)).fundBar;
  if(!fund||fund.length!==d.t.length||Array.from(fund).some(x=>!Number.isFinite(x)))throw Error('invalid funding alignment');
  const a=audit(c,d,iv,fund,true);
  Object.assign(result,a,{status:a.score>0?'awaiting_luck_and_parity':'failed_checks'});
  // Match exactly the company's 3 daily-shuffled target/decoy replicas.
  const decoys=[];
  for(let k=1;k<=3;k++){
   const block=Math.round(1440/iv),perm=S.permutation(Math.floor(d.c.length/block),7777+k*131+iv);
   const score=audit(c,S.decoySeries(d,perm,block),iv,fund,false).score;
   if(score>0)decoys.push(score);
  }
  raw.external_decoy_scores.push(...decoys);
  if(a.score>0&&a.nulls){
   const sg=strat(c).signals(d,c.params,E.ta), bits=x=>Array.from(x,Number);
   fs.writeFileSync(path.join(parityDir,c.id+'.json'),JSON.stringify({id:c.id,row:a.row,data:d,signals:{long_sig:bits(sg.longEntry),short_sig:bits(sg.shortEntry),exit_long_sig:bits(sg.longExit),exit_short_sig:bits(sg.shortExit)}}));
   raw.external_survivors.push(a.row);
  }
 }catch(e){result.error=String(e);result.status='error';}
 raw.external_results.push(result);
 console.log(c.id,result.status,result.error||'');
}
fs.writeFileSync(rawFile,JSON.stringify(raw));

'use strict';
// Research-only adapters. Source entries preserved; company native execution is deliberately separate.
const fs=require('fs'),path=require('path');
const E=require('./engine.js'), S=require('./screen.js'), R=require('./recheck.js');
const [dir,coin,out]=process.argv.slice(2), pair=coin+'/USDT:USDT';
const cfgs=require('../research/market-audit-next/candidates.json').candidates.filter(x=>x.coin===coin);
const read=tf=>JSON.parse(fs.readFileSync(path.join(dir,R.base(pair)+'__'+tf+'.json')));
const f=read('funding');
if(!f.t.length||f.t.length!==f.r.length||f.r.some(x=>!Number.isFinite(x)))throw Error('invalid funding');
const validate=(d,step)=>{
 if(!d.t.length||d.t.some((t,i)=>i&&t-d.t[i-1]!==step))throw Error('candle gap');
 for(const k of ['o','h','l','c','v'])if(d[k].length!==d.t.length||d[k].some(x=>!Number.isFinite(x)))throw Error('invalid OHLCV');
 if(d.t.some((_,i)=>d.l[i]<=0||d.h[i]<Math.max(d.o[i],d.c[i],d.l[i])||d.l[i]>Math.min(d.o[i],d.c[i])||d.v[i]<0))throw Error('invalid shape');
 if(f.t[0]>d.t[0]+86400000||f.t.at(-1)<d.t.at(-1)-86400000||f.t.some((t,i)=>i&&(t<=f.t[i-1]||t-f.t[i-1]>86400000)))throw Error('funding incomplete');
};
const sg=n=>({longEntry:new Uint8Array(n),shortEntry:new Uint8Array(n),longExit:new Uint8Array(n),shortExit:new Uint8Array(n)});
const base=E.getBuiltin('macd');
function strat(c){
 return {id:c.model,params:[],signals(d,p,ta){
  const n=d.c.length, m=c.model, r=sg(n);
  if(m.startsWith('macd')||m==='grok_macd'){
   const s=base.signals(d,p,ta);
   const ad=m==='macd_adx'?ta.adx(d.h,d.l,d.c,14).adx:null;
   const em=m==='macd_ema'?ta.ema(d.c,p.ema):null;
   for(let i=1;i<n;i++){
    const ok=!ad||ad[i]>p.adx;
    r.longEntry[i]=s.longEntry[i]&&ok&&(!em||d.c[i]>em[i]);
    r.shortEntry[i]=s.shortEntry[i]&&ok&&(!em||d.c[i]<em[i]);
    if(m!=='grok_macd'){r.longExit[i]=s.longExit[i];r.shortExit[i]=s.shortExit[i];}
   }return r;
  }
  if(m==='false'){
   const hi=ta.shift(ta.highest(d.h,p.lookback),1),lo=ta.shift(ta.lowest(d.l,p.lookback),1),v=ta.ema(d.v,p.volume_ema);
   for(let i=1;i<n;i++){
    r.longEntry[i]=d.l[i]<lo[i]&&d.c[i]>lo[i]&&d.c[i]>d.o[i]&&d.v[i]>v[i-1];
    r.shortEntry[i]=d.h[i]>hi[i]&&d.c[i]<hi[i]&&d.c[i]<d.o[i]&&d.v[i]>v[i-1];
    r.longExit[i]=r.shortEntry[i];r.shortExit[i]=r.longEntry[i];
   }return r;
  }
  if(m==='grok_don'){
   const hi=ta.shift(ta.highest(d.h,p.n),1),lo=ta.shift(ta.lowest(d.l,p.n),1);
   for(let i=1;i<n;i++){
    r.longEntry[i]=d.c[i]>hi[i]&&!(d.c[i-1]>hi[i-1]);
    r.shortEntry[i]=d.c[i]<lo[i]&&!(d.c[i-1]<lo[i-1]);
   }return r;
  }
  if(m==='grok_ema'){
   const a=ta.ema(d.c,p.fast),b=ta.ema(d.c,p.slow);
   for(let i=1;i<n;i++){r.longEntry[i]=a[i]>b[i]&&a[i-1]<=b[i-1];r.shortEntry[i]=a[i]<b[i]&&a[i-1]>=b[i-1];}return r;
  }
  if(m==='grok_rsi'){
   const a=ta.rsi(d.c,p.n);
   for(let i=1;i<n;i++){r.longEntry[i]=a[i]<p.lo&&a[i-1]>=p.lo;r.shortEntry[i]=a[i]>p.hi&&a[i-1]<=p.hi;}return r;
  }
  throw Error('unsupported model '+m);
 }};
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
function audit(c,d,iv){
 const st=strat(c), p=c.params, settings=S.settings({sl:c.sl_atr,tp:c.tp_atr/c.sl_atr,tr:c.trail_atr},d);
 if(c.model==='false')settings.maxBars=p.hold;
 const fund=E.prepare(d,f.t,f.r,String(iv)).fundBar;
 if(!fund||fund.length!==d.t.length||Array.from(fund).some(x=>!Number.isFinite(x)))throw Error('invalid funding alignment');
 settings.funding=true;
 const end=d.c.length-1, hold=d.t.findIndex(t=>t>=d.t[end]-90*86400000), year=d.t.findIndex(t=>t>=d.t[hold]-365*86400000), warm=300;
 if(d.t[end]-d.t[0]<900*86400000||year<=warm||hold<=year)throw Error('insufficient history for native exam');
 const run=(data,params,from,to,stress=1)=>E.run(data,st,params,{...settings,takerFee:settings.takerFee*stress,makerFee:settings.makerFee*stress,slippage:settings.slippage*stress},{from,to,iv:String(iv),fundBar:fund});
 const A=run(d,p,warm,hold-1), B=run(d,p,hold,end), full=run(d,p,warm,end), wf=run(d,p,year,hold-1), stress=run(d,p,warm,end,1.5);
 const r2=S.steadiness(A.bt.eq,0).r2, parts=[0,1,2].every(k=>{const a=Math.floor(k*A.bt.eq.length/3),b=Math.floor((k+1)*A.bt.eq.length/3)-1;return b>a&&A.bt.eq[b]>A.bt.eq[a]});
 const nb=neighbors(c), robust=nb.length?nb.filter(q=>{const x=run(d,q,warm,hold-1).m;return x.netPct>0&&x.pf>=1.15}).length/nb.length:0;
 const mc=E.monteCarlo(A.bt.trades.concat(B.bt.trades).map(t=>t.pct),{sims:600,method:'bootstrap',seed:99});
 const checks={stability:A.m.trades>=20&&A.m.tradesPerMonth>=.5&&A.m.tradesPerMonth<=12&&A.m.pf>=1.4&&A.m.netPct>0&&A.m.maxDD<=25&&r2>=.75&&parts,neighbors:robust>=.7,last90:B.m.trades>=1&&B.m.netPct>=0&&B.m.maxDD<=25,fixed_year:wf.m.trades>=1&&wf.m.pf>=1.1&&wf.m.netPct>0,monte_carlo:mc.ddQ[4]<=35&&mc.probLoss<=10,stress:stress.m.netPct>0};
 const score=A.m.sharpe*r2*robust, passed=Object.values(checks).every(Boolean);
 // Frozen candidate-specific null test, not the company's full-search luck test.
 // All candidates that reach this step are tested on 999 identical-seed null histories.
 let nulls=null;
 if(passed){
  let exceed=0;
  for(let seed=1;seed<=999;seed++){
   const nd=R.nullHistory(d,seed), q=run(nd,p,warm,hold-1);
   const sc=q.m.sharpe*S.steadiness(q.bt.eq,0).r2*robust;
   if(sc>=score)exceed++;
  }
  nulls={n:999,exceed,p:(exceed+1)/1000};
 }
 return {id:c.id,pair,config:c,history:{from:d.t[0],to:d.t[end],bars:d.t.length,funding:f.t.length},native_full:full.m,train:A.m,last90:B.m,fixed_year:wf.m,stress:stress.m,r2,robust,mc:{dd95:mc.ddQ[4],loss:mc.probLoss},checks,preliminary_pass:passed,score,nulls,green:false,note:'Native execution adaptation; historical replication only. Fixed-null p is not the full-search green gate.'};
}
const results=[];
for(const c of cfgs){
 try {
  const raw=read(c.timeframe==='1h'?'1h':'2h'), iv=Number(c.timeframe.slice(0,-1))*60;
  validate(raw,c.timeframe==='1h'?3600000:7200000);
  const d=c.timeframe==='4h'?R.aggregate(raw,2):raw;
  results.push(audit(c,d,iv));
 }catch(e){results.push({id:c.id,pair,config:c,error:String(e),green:false});}
 console.log(c.id, JSON.stringify(results.at(-1)));
}
fs.writeFileSync(out,JSON.stringify({pair,results},null,2));
if(results.every(x=>x.error))process.exitCode=1;

'use strict';
// Isolated adaptive search. No trading writes. Train-only refinement, validation-only final selection.
const fs=require('fs'),path=require('path'),cp=require('child_process'),E=require('../../screener/engine.js'),S=require('../../screener/screen.js'),L=require('../../screener/auto/lib.js'),X=require('../../screener/external-models.js');
const D=864e5,TF=['1h','2h','4h','6h','12h'],FAMS=['macd_adx','rsi_revert','zscore','macd','ema_cross'];
const key=c=>L.canon([c.strategy,c.timeframe,c.params,c.exits]);
function base(c){return c.strategy==='external_frozen'?X.native:E.getBuiltin(c.strategy)}
function valid(c){const p=c.params,b=base(c);return !!b&&(!b.valid||b.valid(p))&&(p.fast===undefined||p.fast<p.slow)&&(c.strategy!=='rsi_revert'||p.lower<p.exitL&&p.exitL<80&&p.exitS<p.upper)&&c.exits.sl>0}
function propose(f,tf,r){
 const pick=a=>a[Math.floor(r()*a.length)],p={};let strategy=f;
 if(f==='macd'||f==='macd_adx'){Object.assign(p,{fast:pick([4,6,8,10,12,14,17,20,24,30]),slow:pick([20,26,34,42,50,60,70,80,100,120]),signal:pick([4,6,8,9,10,12,15,18]),zero:pick([0,1,1])});if(f==='macd_adx'){strategy='external_frozen';p.model='macd_adx';p.adx=pick([15,18,20,22,25,28,32]);}}
 if(f==='ema_cross')Object.assign(p,{fast:pick([3,5,8,10,14,20,26,32,40]),slow:pick([20,30,42,56,72,96,120,150,200]),trend:pick([0,50,100,150,200,300,400])});
 if(f==='rsi_revert'){p.len=pick([3,5,7,9,11,14,18,21,28,35]);p.lower=pick([10,15,20,25,30,35,40,45]);p.upper=100-p.lower;p.exitL=pick([45,50,55,60,65,70]);p.exitS=100-p.exitL;p.trend=pick([0,50,100,150,200,300,400]);}
 if(f==='zscore'){p.len=pick([10,14,20,28,40,56,80,120,160]);p.entry=pick([1.5,1.75,2,2.25,2.5,2.75,3,3.25,3.5]);p.exit=pick([0,.25,.5,.75,1,1.25,1.5]);}
 return {strategy,timeframe:tf,params:p,exits:{sl:pick([1.25,1.5,2,2.5,3,4]),tp:pick([0,1.25,1.5,2,2.5,3,4]),tr:pick([0,0,1.5,2,3,4]),hold:pick([0,0,12,24,48,96,500])}};
}
function neighbors(c){
 const out=[];
 for(const [k,v] of Object.entries(c.params)){if(typeof v!=='number'||!v||['zero','upper','exitS'].includes(k))continue;
 for(const m of [.8,1.2]){let x=Number.isInteger(v)?Math.max(1,Math.round(v*m)):+(v*m).toFixed(3);if(x===v)continue;let p={...c.params,[k]:x};if(c.strategy==='rsi_revert'){if(k==='lower')p.upper=100-x;if(k==='exitL')p.exitS=100-x;}out.push({...c,params:p});}}
 for(const k of ['sl','tp','tr','hold'])if(c.exits[k]>0)for(const m of [.8,1.2])out.push({...c,exits:{...c.exits,[k]:k==='hold'?Math.max(1,Math.round(c.exits[k]*m)):+(c.exits[k]*m).toFixed(3)}});
 return [...new Map(out.filter(valid).map(c=>[key(c),c])).values()].filter(x=>key(x)!==key(c));
}
if(require.main===module){
 const [pair,dir,invPath,outDir]=process.argv.slice(2),inv=JSON.parse(fs.readFileSync(invPath)),read=k=>JSON.parse(fs.readFileSync(path.join(dir,pair.replace(/[/:]/g,'_')+'__'+k+'.json'))),meta=read('meta'),fund=read('funding'),end=meta.end;
 const ds=new Map();for(const tf of TF){if(!meta.coverage[tf]?.usable)continue;const d=read(tf);if(d.t.some((_,i)=>![d.o[i],d.h[i],d.l[i],d.c[i],d.v[i]].every(Number.isFinite)||d.l[i]<=0||d.h[i]<Math.max(d.o[i],d.c[i])||d.l[i]>Math.min(d.o[i],d.c[i])||d.v[i]<0))continue;d._fund=E.prepare(d,fund.t,fund.r,String(60*parseInt(tf))).fundBar;if(!d._fund||Array.from(d._fund).some(x=>!Number.isFinite(x)))continue;ds.set(tf,d);}
 const out={pair,tested:0,trainPass:0,validationPass:0,groups:[],qualified:false};
 const dest=path.join(outDir,pair.split('/')[0]+'.search.json');
 function save(){fs.writeFileSync(dest,JSON.stringify(out));console.log('FAMILY',JSON.stringify({pair,tested:out.tested,trainPass:out.trainPass,validationPass:out.validationPass,selected:out.selected,holdout:out.holdout,full:out.full,error:out.error}));}
 if(!ds.size){out.error='no valid data';save();process.exit(0);}
 const start=Math.ceil(Math.max(fund.t[0],...[...ds.values()].map(d=>d.t[500]))/D)*D;
 if(end-start<180*D){out.error='short post-warmup history';save();process.exit(0);}
 const b1=start+Math.floor((end-start)/D*.6)*D,b2=start+Math.floor((end-start)/D*.8)*D,mid=start+Math.floor((b1-start)/D/2)*D;
 const train=[start,b1-7*D],val=[b1+7*D,b2-7*D],hold=[b2+7*D,end];
 const ix=(a,x)=>{let l=0,h=a.length;while(l<h){let m=(l+h)>>1;if(a[m]<x)l=m+1;else h=m;}return l;};
 function run(c,w,cm=1){const d=ds.get(c.timeframe),iv=60*parseInt(c.timeframe),b=base(c),st={...S.settings(c.exits,d),liquidation:true,mmr:meta.tiers[0][1],funding:true};for(const k of ['takerFee','makerFee','slippage'])st[k]*=cm;const from=ix(d.t,w[0]),to=ix(d.t,w[1])-1;if(from<500||to<=from+5)return null;const z=E.run(d,b,c.params,st,{from,to,iv:String(iv),fundBar:d._fund}),m=z.m,r=L.dailyReturns(z.bt.eq,d.t,z.bt.from).r;return {n:m.trades,pf:m.pf,net:m.netPct,dd:m.maxDD,cagr:m.cagr,tpm:m.tradesPerMonth,sharpe:m.sharpe,r2:S.steadiness(z.bt.eq,1440/iv).r2,liq:m.liq,dailySharpe:L.sd(r)>0?L.mean(r)/L.sd(r):0};}
 const okay=(x,n,pf,dd)=>x&&x.n>=n&&x.pf>=pf&&x.net>0&&x.dd<=dd&&!x.liq&&Number.isFinite(x.sharpe);
 const seen=new Map(),trialSR=[],short=[];
 function evalTrain(c){
  const k=key(c);if(seen.has(k))return seen.get(k);if(!valid(c))return null;
  out.tested++;const a=run(c,train);if(a&&Number.isFinite(a.dailySharpe))trialSR.push(a.dailySharpe);
  const row={c:{...c,pair},a,rank:-Infinity};seen.set(k,row);
  if(!okay(a,40,1.4,25))return row;
  const l=run(c,[start,mid-7*D]),r=run(c,[mid+7*D,b1-7*D]),stress=run(c,train,2);
  if(!okay(l,15,1.2,30)||!okay(r,15,1.2,30)||!okay(stress,40,1.2,30))return row;
  row.rank=Math.min(l.sharpe,r.sharpe,a.sharpe)+.2*Math.log1p(a.tpm)-.025*a.dd+.25*a.r2;
  row.stress=stress;out.trainPass++;return row;
 }
 for(const tf of ds.keys())for(const f of FAMS){
  const rnd=L.mulberry32(L.seedOf(pair,tf,f,'family-20261212')),group=new Map();const add=c=>{const x=evalTrain(c);if(x)group.set(key(c),x);};
  const seed=Object.values(inv.originals).find(c=>f==='macd_adx'?c.strategy==='external_frozen':c.strategy===f);if(seed)add({...seed,timeframe:tf,exits:{...seed.exits,hold:seed.exits.hold||0}});
  let count=0,attempt=0;while(count<96&&attempt++<3000){const c=propose(f,tf,rnd);if(!valid(c)||group.has(key(c)))continue;add(c);count++;}
  const anchors=[...group.values()].filter(x=>Number.isFinite(x.rank)).sort((a,b)=>b.rank-a.rank).slice(0,3);
  for(const x of anchors)for(const c of neighbors(x.c))add(c);
  const ranked=[...group.values()].filter(x=>Number.isFinite(x.rank)).sort((a,b)=>b.rank-a.rank);
  // Flat regions required before validation; evaluate local perturbations on train only.
  for(const x of ranked.slice(0,5)){
   const near=neighbors(x.c),stable=near.filter(c=>okay(evalTrain(c)?.a,30,1.3,35)).length/Math.max(1,near.length);
   if(stable>=.8)short.push({...x,stable,family:f});
  }
  out.groups.push({tf,f,tested:group.size,trainEligible:ranked.length,shortlisted:short.filter(x=>x.family===f&&x.c.timeframe===tf).length});
 }
 const candidates=[];
 for(const x of short){const b=run(x.c,val),q=run(x.c,val,2);if(!okay(b,20,1.5,25)||!okay(q,15,1.2,30))continue;
  candidates.push({...x,b,q,score:Math.min(x.a.sharpe,b.sharpe)+.2*Math.log1p(Math.min(x.a.tpm,b.tpm))-.025*Math.max(x.a.dd,b.dd)+.5*x.stable});}
 candidates.sort((a,b)=>b.score-a.score||key(a.c).localeCompare(key(b.c)));out.validationPass=candidates.length;
 if(!candidates.length){save();process.exit(0);}
 const x=candidates[0],c={pair,strategy:x.c.strategy,timeframe:x.c.timeframe,params:x.c.params,exits:x.c.exits};c.id='family-'+L.keyOf(key(c));out.selected={...x,c};out.searchStart=start;
 // Freeze winner and comparison cohort before any holdout read. Only original locked winner is examined.
 const cohort=[c,...[...seen.values()].filter(q=>q.c.timeframe===c.timeframe&&key(q.c)!==key(c)&&q.a&&q.a.n>=20).sort((a,b)=>(Number.isFinite(b.rank)?b.rank:-999)-(Number.isFinite(a.rank)?a.rank:-999)).slice(0,63).map(q=>({...q.c,id:'cohort-'+L.keyOf(key(q.c))}))];
 const ni={pairs:{[pair]:cohort},configs:Math.max(266,Object.keys(inv.pairs).length)*5000+(inv.configs||0),searchStart:start,trialSR,assetMultiplicity:Math.max(266,Object.keys(inv.pairs).length)};
 const tmp=path.join(outDir,pair.split('/')[0]+'.frozen.json');fs.writeFileSync(tmp,JSON.stringify(ni));
 out.holdout=run(c,hold);out.full=run(c,[start,end]);out.holdout2=run(c,hold,2);out.holdout3=run(c,hold,3);save();
 // Do not spend thousands of null simulations on economically failed candidates; mark as rejected not qualified.
 if(!okay(out.holdout,20,1.5,35)||!okay(out.holdout2,15,1.2,35)||!okay(out.full,20,1.4,25)){out.strictStatus='economic gate failed; not sent to statistical examiner';save();process.exit(0);}
 const exdir=path.join(outDir,'exam');fs.mkdirSync(exdir,{recursive:true});
 const r=cp.spawnSync('node',['research/top25-exam/family-exam-runner.js',pair,dir,tmp,exdir],{stdio:'inherit'});
 if(r.status!==0){out.strictStatus='exam error '+r.status;save();process.exit(0);}
 out.strictStatus='exam executed';save();
}
module.exports={propose,neighbors,valid};

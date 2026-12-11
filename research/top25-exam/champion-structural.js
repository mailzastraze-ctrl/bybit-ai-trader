'use strict';
const fs=require('fs'),path=require('path');
const E=require('../../screener/engine.js'),S=require('../../screener/screen.js'),R=require('../../screener/recheck.js'),L=require('../../screener/auto/lib.js');
const [pair,dir,invPath,outDir]=process.argv.slice(2);
const C=require('../../screener/combo.js'), PR=require('../../screener/auto/prims.js'), X=require('../../screener/external-models.js');
const Structural=require('./structural-signals.js');
const builtin=id=>id==='external_frozen'?X.native:E.getBuiltin(id);
const inv=JSON.parse(fs.readFileSync(invPath)),P=require('./protocol.json'),g=P.gates;
const file=k=>path.join(dir,pair.replace(/[/:]/g,'_')+'__'+k+'.json');
const read=k=>JSON.parse(fs.readFileSync(file(k)));
const fund=read('funding'),meta=read('meta'),D=864e5,raws=new Map(),end=meta.end;
const orig=inv.pairs[pair],errors=[],N=Math.max(266,inv.originalAssetMultiplicity||0,Object.keys(inv.pairs).length),alpha=g.alpha/N;
const nullSims=Math.max(g.null_sims,Math.ceil(2/alpha));
const oosSims=Math.max(g.bootstrap_sims,Math.ceil(2/alpha));
const tfMin=tf=>tf==='1d'?1440:tf.endsWith('h')?60*parseInt(tf):parseInt(tf);
const rng=(...args)=>L.mulberry32(L.seedOf(pair,...args));
function get(tf){
 if(raws.has(tf))return raws.get(tf);
 const d=read(tf),iv=tfMin(tf);
 if(d.t.some((_,i)=>![d.o[i],d.h[i],d.l[i],d.c[i],d.v[i]].every(Number.isFinite)||d.l[i]<=0||d.h[i]<Math.max(d.o[i],d.c[i])||d.l[i]>Math.min(d.o[i],d.c[i])||d.v[i]<0))throw Error('bad OHLCV');
 d._fund=E.prepare(d,fund.t,fund.r,String(iv)).fundBar;
 if(!d._fund||d._fund.length!==d.t.length||Array.from(d._fund).some(x=>!Number.isFinite(x)))throw Error('bad funding');
 raws.set(tf,d);return d;
}
function ix(a,x){let l=0,h=a.length;while(l<h){let m=(l+h)>>1;if(a[m]<x)l=m+1;else h=m;}return l;}
function usable(c){return !!builtin(c.strategy)&&!c.exits.hold_at_open&&!(c.exits.sl<=0);}
const unsupported=[],seeds=[];
for(const c of orig){
 let reason=null;
 if(!usable(c))reason='exact engine adapter unavailable';
 else if(meta.coverage&&!meta.coverage[c.timeframe]?.usable)reason='timeframe data unavailable';
 else try{
  const d=get(c.timeframe);
  if(end-Math.ceil(Math.max(d.t[500],fund.t[0])/D)*D<180*D)reason='insufficient comparable post-warmup history for diagnostics';
 }catch(err){reason=String(err.message);}
 if(reason)unsupported.push({id:c.id,strategy:c.strategy,timeframe:c.timeframe,reason});
 else seeds.push(c);
}
if(!seeds.length){fs.writeFileSync(path.join(outDir,pair.split('/')[0]+'.json'),JSON.stringify({pair,unsupported,error:'no supported exact configurations'}));process.exit(0);}
let start=Math.ceil(Math.max(...seeds.map(c=>get(c.timeframe).t[500]),fund.t[0])/D)*D;
if(end-start<180*D)throw Error('less than 180 diagnostic days after warmup');
const split1=start+Math.floor((end-start)/D*.6)*D,split2=start+Math.floor((end-start)/D*.8)*D;
const train=[start,split1-7*D],val=[split1+7*D,split2-7*D],hold=[split2+7*D,end];
function wrap(base,c){
 const f=c.filters||{}, cond=c.conditions||[];
 if(!c.structural&&!cond.length&&!Object.keys(f).length)return base;
 return {...base,signals(d,p,ta){
  d._step=d.t[1]-d.t[0];d._fundEvents=fund;
  const raw=E.normalizeSignals(base.signals(d,p,ta),d.c.length),sg=c.structural?Structural.transform(d,raw,c.structural):raw,m=C.entryMasks(d,f);
  const masks=cond.map(q=>PR.masks(d,q));
  for(const [k,side,mask] of [['longEntry','L',m.long],['shortEntry','S',m.short]]){
   const v=Uint8Array.from(sg[k]);for(let i=0;i<v.length;i++)if(!mask[i]||masks.some(x=>!x[side][i]))v[i]=0;sg[k]=v;
  }return sg;
 }};
}
function run(c,w,cm=1,override=null,delay=0){
 const d=override||get(c.timeframe),iv=tfMin(c.timeframe),base=builtin(c.strategy),p=E.paramsWithDefaults(base,c.params);
 if(base.valid&&!base.valid(p))return null;
 let st={...S.settings(c.exits,d),liquidation:true,mmr:meta.tiers[0][1],funding:true};
 for(const k of ['takerFee','makerFee','slippage'])st[k]*=cm;
 let a=ix(d.t,w[0]),b=ix(d.t,w[1])-1;if(a<500||b<=a+5)return null;
 let strat=wrap(base,c);
 if(delay)strat={...strat,signals(d,p,ta){const s=E.normalizeSignals(wrap(base,c).signals(d,p,ta),d.c.length),out={};for(const k of ['longEntry','shortEntry','longExit','shortExit']){const v=new Uint8Array(d.c.length);for(let i=delay;i<v.length;i++)v[i]=s[k][i-delay];out[k]=v;}return out;}};
 let z=E.run(d,strat,p,st,{from:a,to:b,iv:String(iv),fundBar:d._fund});
 if(!z.m||!Number.isFinite(z.m.sharpe)||!z.bt.eq||z.bt.eq.length===0)return null;
 return {m:z.m,bt:z.bt,daily:L.dailyReturns(z.bt.eq,d.t,z.bt.from)};
}
const pack=z=>z?{n:z.m.trades,pf:z.m.pf,net:z.m.netPct,dd:z.m.maxDD,cagr:z.m.cagr,sharpe:z.m.sharpe,sortino:z.m.sortino,calmar:z.m.calmar,tpm:z.m.tradesPerMonth,liq:z.m.liq,fees:z.m.fees,funding:z.m.funding,days:z.m.days,r2:S.steadiness(z.bt.eq,Math.max(1,z.bt.eq.length/Math.max(1,z.m.days))).r2}:null;
const okay=(z,n,pf,dd)=>!!z&&z.m.trades>=n&&z.m.pf>=pf&&z.m.netPct>0&&z.m.maxDD<=dd&&!z.m.liq;
const key=c=>L.canon([c.strategy,c.timeframe,c.params,c.exits,c.filters||{},c.conditions||[],c.structural||{}]);
function neighbors(c){
 const out=[];
 for(const [k,v] of Object.entries(c.params)){
  if(typeof v!=='number'||v===0||['zero','upper','exitS','hi'].includes(k))continue;
  for(const a of [.8,.9,1.1,1.2]){
   let x=Number.isInteger(v)?Math.round(v*a):+(v*a).toFixed(4);
   if(x!==v&&x>0){
    const params={...c.params,[k]:x};
    if(c.strategy==='rsi_revert'){if(k==='lower')params.upper=100-x;if(k==='exitL')params.exitS=100-x;}
    if(c.strategy==='stoch'&&k==='lo')params.hi=100-x;
    out.push({...c,params});
   }
  }
 }
 for(const k of ['sl','tp','tr'])if(c.exits[k]>0)for(const a of [.8,1.2])out.push({...c,exits:{...c.exits,[k]:+(c.exits[k]*a).toFixed(3)}});
 if(c.structural){
 const q=c.structural;
 for(const k of ['wait','k','volume','level','kexit'])if(Number.isFinite(q[k]))for(const mul of [.8,1.2]){
  const v=['wait','level'].includes(k)?Math.max(1,Math.round(q[k]*mul)):+(q[k]*mul).toFixed(3);
  if(v!==q[k])out.push({...c,structural:{...q,[k]:v}});
 }
 if(q.len)out.push({...c,structural:{...q,len:q.len===20?50:20}});
 }
 return [...new Map(out.map(x=>[key(x),{...x,id:'local-'+L.keyOf(key(x))}])).values()].filter(x=>key(x)!==key(c));
}
const map=new Map(),sr=[];
function add(c){
 const k=key(c);if(map.has(k))return;
 try{
  const t=run(c,train),v=run(c,val);
  if(!t||!v){errors.push({id:c.id,error:'invalid candidate or data'});return;}
  const tr=t.daily.r,vr=v.daily.r;
  const rank=Math.min(t.m.sharpe,v.m.sharpe)+.15*Math.log1p(Math.min(t.m.tradesPerMonth,v.m.tradesPerMonth))-.008*Math.max(t.m.maxDD,v.m.maxDD);
  map.set(k,{c,t:pack(t),v:pack(v),rank,eligible:okay(t,20,1.3,35)&&okay(v,15,1.3,35)});
  sr.push(L.sd(tr)>0?L.mean(tr)/L.sd(tr):0);
 }catch(e){errors.push({id:c.id,error:String(e.message)});}
}
const parent=seeds[0]; add(parent);
function variants(c){
 const rows=[],emit=(q,exits=c.exits)=>{const x={...c,structural:q,exits};x.id='struct-'+L.keyOf(key(x));x.modification=JSON.stringify(q);rows.push(x);};
 const entries=[];
 for(const entry of ['follow','break','reclaim','pullback'])for(const wait of [2,4,8])for(const k of [.1,.25,.5])entries.push({entry,wait,k});
 for(const k of [.55,.7,.85])for(const volume of [.8,1.2,1.6])entries.push({entry:'quality',wait:0,k,volume});
 const exits=[{exit:'ema',len:20},{exit:'ema',len:50},{exit:'momentum',level:40},{exit:'momentum',level:45},{exit:'shock',kexit:1},{exit:'shock',kexit:1.5},{exit:'shock',kexit:2}];
 for(const q of exits){emit(q);for(const hold of [12,24,48])emit(q,{...c.exits,hold:c.exits.hold?Math.min(c.exits.hold,hold):hold});}
 for(const q of entries){emit(q);
  for(const regime of ['rising','quiet'])emit({...q,regime});
  for(const e of exits.filter(x=>x.len===50||x.level===40||x.kexit===1.5))emit({...q,...e});
 }
 return rows;
}
for(const c of variants(parent))add(c);
const bestFirst=[...map.values()].filter(a=>a.c.id!==parent.id).sort((a,b)=>b.rank-a.rank).slice(0,8);
for(const a of bestFirst)for(const c of neighbors(a.c))add(c);
const baseline=map.get(key(parent));
function diagnose(c,w){
 const z=run(c,w);if(!z)return null;
 const d=get(c.timeframe),adx=C.adx(d,14),atr=E.ta.atr(d.h,d.l,d.c,14),pct=Float64Array.from(atr,(a,i)=>a/d.c[i]),med=C.rollingMedian(pct,500,100),ema=C.ema(d.c,100);
 const groups={};function put(k,t){let a=groups[k]||={n:0,wins:0,gain:0,loss:0,sum:0,mae:0,mfe:0};a.n++;a.wins+=t.pct>0?1:0;a.gain+=Math.max(0,t.pct);a.loss+=Math.max(0,-t.pct);a.sum+=t.pct;a.mae+=t.mae;a.mfe+=t.mfe;}
 for(const t of z.bt.trades){const i=Math.max(0,t.ei-1);put(t.dir>0?'long':'short',t);put('ADX:'+(!Number.isFinite(adx[i])?'unknown':adx[i]>=25?'trend':adx[i]<20?'range':'mixed'),t);put('ATR:'+(!Number.isFinite(med[i])?'unknown':pct[i]>med[i]?'high':'low'),t);put('EMA:'+(t.dir*(d.c[i]-ema[i])>0?'aligned':'opposed'),t);put('exit:'+t.reason,t);put('year:'+new Date(t.et).getUTCFullYear(),t);}
 for(const a of Object.values(groups)){a.pf=a.loss?a.gain/a.loss:null;a.expectancy=a.sum/a.n;a.mae/=a.n;a.mfe/=a.n;}
 return {metrics:pack(z),groups};
}
const baselineDiag={train:diagnose(parent,train),validation:diagnose(parent,val)};
console.log('DIAG',pair,JSON.stringify(baselineDiag));
function beats(a,b){return !!b&&a.c.id!==parent.id&&a.eligible&&a.t.net>b.t.net*.8&&a.v.net>b.v.net*.8&&Math.min(a.t.pf,a.v.pf)>=Math.min(b.t.pf,b.v.pf)&&Math.max(a.t.dd,a.v.dd)<=Math.max(b.t.dd,b.v.dd)&&a.rank>b.rank;}

const configs=[...map.values()],ranked=configs.filter(x=>x.eligible).sort((a,b)=>b.rank-a.rank||key(a.c).localeCompare(key(b.c)));
const report={pair,parent,baselineDiag,comparisons:[...map.values()].map(x=>({id:x.c.id,recipe:x.c,train:x.t,validation:x.v,rank:x.rank,eligible:x.eligible})),history:{start,end,launch:meta.launch,fullCandleStart:Math.min(...[...raws.values()].map(d=>d.t[0])),coverage:meta.coverage||null},sourceCount:orig.length,supported:seeds.length,unsupported,computed:configs.length,discoveryPass:ranked.length,errors:errors.slice(0,50),alpha,selected:null,qualified:false};
const out=path.join(outDir,pair.split('/')[0]+'.json');
const improved=ranked.filter(a=>beats(a,baseline)); console.log('DISCOVERY',pair,JSON.stringify({computed:configs.length,eligible:ranked.length,improved:improved.length,top:ranked.slice(0,3).map(x=>({id:x.c.id,structural:x.c.structural,train:x.t,validation:x.v}))})); report.baselineHoldout=pack(run(parent,hold));report.baselineFull=pack(run(parent,[start,end])); if(!improved.length){fs.writeFileSync(out,JSON.stringify(report));console.log('NO VALIDATED IMPROVEMENT',pair,configs.length);process.exit(0);}
const selected=improved[0],c=selected.c;
report.selected={...selected,hash:L.sha(key(c))};
fs.writeFileSync(out+'.frozen',JSON.stringify(report.selected));
const z=run(c,[start,end]),h=run(c,hold),s2=run(c,hold,2),s3=run(c,hold,3),delay=run(c,hold,1,null,1); const bh=run(parent,hold),bf=run(parent,[start,end]);report.baselineHoldout=pack(bh);report.baselineFull=pack(bf);report.selectedDiag={train:diagnose(c,train),validation:diagnose(c,val),holdout:diagnose(c,hold)};
if(!z||!h||!s2||!s3||!delay)throw Error('missing selected results');
function boot(r,block,sims,tag,center=false){
 const rnd=rng('boot',tag,block),fin=[],dd=[],means=[];const avg=L.mean(r);
 for(let j=0;j<sims;j++){
  let n=0,e=1,pk=1,m=0,tot=0;
  while(n<r.length){let a=Math.floor(rnd()*r.length);for(let k=0;k<block&&n<r.length;k++,n++){const x=r[(a+k)%r.length]-(center?avg:0);tot+=x;e*=Math.max(0,1+x);pk=Math.max(pk,e);m=Math.max(m,1-e/pk);}}
  fin.push(e-1);dd.push(m*100);means.push(tot/r.length);
 }
 fin.sort((a,b)=>a-b);dd.sort((a,b)=>a-b);
 return {sims,block,lo:E.percentile(fin,.05),pLoss:fin.filter(x=>x<=0).length/sims,dd95:E.percentile(dd,.95),pMean:(1+means.filter(x=>x>=avg).length)/(sims+1)};
}
function probSharpe(r,benchmark){
 const m=L.moments(r),s=m.sd?m.mean/m.sd:0;
 let ac=0,ss=0;for(let i=0;i<r.length;i++){const x=r[i]-m.mean;ss+=x*x;if(i)ac+=x*(r[i-1]-m.mean);}
 const rho=Math.max(0,Math.min(.9,ss?ac/ss:0)),neff=r.length*(1-rho)/(1+rho);
 return {value:L.ncdf((s-benchmark)*Math.sqrt(Math.max(1,neff-1))/Math.sqrt(Math.max(1e-9,1-m.skew*s+(m.kurt-1)*s*s/4))),sr:s,neff};
}
const trialN=g.trial_count_lower_bound+6325+Math.max(inv.configs,10000)+configs.length;
const gamma=.5772156649;
const trialSD=L.sd(sr);
const expected=trialSD*((1-gamma)*L.ninv(1-1/trialN)+gamma*L.ninv(1-1/(trialN*Math.E)));
const dsr=sr.length>1&&trialSD>0?probSharpe(h.daily.r,expected).value:null,psr=probSharpe(h.daily.r,0).value;
const mc=[7,30].map(b=>boot(h.daily.r,b,g.bootstrap_sims,'mc'));
const oosP=Math.max(...[7,30].map(b=>boot(h.daily.r,b,oosSims,'centered',true).pMean));
const near=neighbors(c).map(x=>{try{return run(x,hold);}catch{return null;}});
const neighborShare=near.length?near.filter(x=>okay(x,15,1.3,35)).length/near.length:0;
const blocks=Array.from({length:6},(_,i)=>[start+Math.floor((end-start)/D*i/6)*D+7*D,start+Math.floor((end-start)/D*(i+1)/6)*D-7*D]);
const blockMat=[],series=[];
for(const x of configs){
 try{
  const b=blocks.map(w=>run(x.c,w));
  if(b.some(q=>!q||q.m.trades<3))continue;
  blockMat.push({id:x.c.id,k:key(x.c),r:b.map(q=>q.daily.r),metric:b.map(q=>pack(q))});
 }catch(e){}
}
const target=blockMat.find(x=>x.k===key(c));
const srOf=r=>L.sd(r)>0?L.mean(r)/L.sd(r):0;
const getR=(x,ks)=>ks.flatMap(k=>x.r[k]);
let pbo=null,cpcv=null,wf=null;
if(target&&blockMat.length>=10){
 let bad=0,n=0,good=0;
 for(let i=0;i<4;i++)for(let j=i+1;j<5;j++)for(let k=j+1;k<6;k++){
  const is=[i,j,k],os=[0,1,2,3,4,5].filter(x=>!is.includes(x));
  const all=blockMat.map(x=>({x,is:srOf(getR(x,is)),os:srOf(getR(x,os))})).sort((a,b)=>b.is-a.is);
  const q=all[0].os,rank=all.filter(x=>x.os<q).length+.5*all.filter(x=>x.os===q).length;
  if(rank/all.length<=.5)bad++;
  if(L.mean(getR(target,os))>0&&q>0)good++;
  n++;
 }
 pbo=bad/n;cpcv=good/n;
 let pos=0,m=0;
 for(let k=2;k<6;k++){
  const is=Array.from({length:k},(_,j)=>j);
  const best=[...blockMat].sort((a,b)=>srOf(getR(b,is))-srOf(getR(a,is)))[0];
  if(L.mean(best.r[k])>0&&L.mean(target.r[k])>0)pos++;m++;
 }
 wf=pos/m;
 // Equal daily lengths across independent block runs, trim only common edge day.
 const lens=blocks.map((_,k)=>Math.min(...blockMat.map(x=>x.r[k].length)));
 for(const x of blockMat)series.push({id:x.id,key:x.k,r:x.r.flatMap((a,k)=>a.slice(0,lens[k]))});
}
function perturb(d,mode,seed,iv){
 const rand=L.mulberry32(seed),n=d.c.length,idx=Array.from({length:n-1},(_,i)=>i+1);
 let ids=idx;
 if(mode==='block'){let block=Math.max(1,Math.round(7*1440/iv)),arr=[];for(let i=0;i<idx.length;i+=block)arr.push(idx.slice(i,i+block));L.shuffle(rand,arr);ids=arr.flat();}
 const a={t:d.t,o:[d.o[0]],h:[d.h[0]],l:[d.l[0]],c:[d.c[0]],v:[d.v[0]],_fund:d._fund};
 for(let i=1;i<n;i++){const j=ids[i-1],p=d.c[j-1],q=a.c[i-1],noise=mode==='noise'?Math.exp((rand()-.5)*.002):1;
  const o=q*d.o[j]/p*noise,h=q*d.h[j]/p*noise,l=q*d.l[j]/p*noise,c=q*d.c[j]/p*noise;
  a.o.push(o);a.h.push(Math.max(h,o,c));a.l.push(Math.min(l,o,c));a.c.push(c);a.v.push(d.v[j]);}
 return a;
}
const d=get(c.timeframe),iv=tfMin(c.timeframe);
const noise=[1,2,3].map(i=>pack(run(c,hold,1,perturb(d,'noise',L.seedOf(pair,'noise',i),iv))));
function nullTest(mode){
 let ge=0,n=0;const limit=Math.floor(alpha*(nullSims+1)-1);
 for(let i=1;i<=nullSims;i++){
  const seed=L.seedOf(pair,mode,i)||1;
  const nd=mode==='mirror'?R.nullHistory(d,seed):perturb(d,'block',seed,iv);nd._fund=d._fund;
  const q=run(c,hold,1,nd);
  n++;if(!q||q.m.sharpe>=h.m.sharpe)ge++;
  if(ge>limit)break;
 }
 const p=n===nullSims?(ge+1)/(n+1):null;
 return {mode,n,ge,p,pLower:(ge+1)/(nullSims+1),pass:p!==null&&p<=alpha};
}
const nulls=['mirror','block'].map(nullTest);
const regimes=blocks.map(w=>pack(run(c,w)));
const regimeShare=regimes.filter(x=>x&&x.net>0).length/regimes.length;
const full=pack(z),ho=pack(h),stress=[pack(s2),pack(s3)];
const gates={minimumHistory:end-start>=g.minHistoryDays*D,improvesHoldout:!!bh&&h.m.pf>=bh.m.pf&&h.m.maxDD<=bh.m.maxDD&&h.m.netPct>=bh.m.netPct&&h.m.trades>=.7*bh.m.trades,historyFromLaunch:meta.coverage?meta.coverage[c.timeframe]?.fromLaunch===true:true,full:okay(z,g.full_trades,g.full_pf,g.full_dd),holdout:okay(h,g.holdout_trades,g.holdout_pf,g.holdout_dd),
 stress2:okay(s2,15,g.stress2_pf,35),stress3:okay(s3,15,g.stress3_pf,35),delay:okay(delay,15,1.2,35),noise:noise.every(x=>x&&x.net>0&&x.pf>=1.2),
 neighbors:neighborShare>=g.neighbors,mc:mc.every(x=>x.lo>0&&x.pLoss<=g.mc_loss_max&&x.dd95<=g.mc_dd95_max),
 dsr:dsr!==null&&dsr>=g.dsr_min,psr:psr>=g.psr_min,pbo:pbo!==null&&pbo<=g.pbo_max,wf:wf!==null&&wf>=g.wf_positive_share,cpcv:cpcv!==null&&cpcv>=g.cpcv_positive_share,
 oos:oosP<=alpha,nulls:nulls.every(x=>x.pass),regimes:regimeShare===1,
 old_company_gates: S.steadiness(z.bt.eq,1440/iv).r2>=.75&&full.tpm>=.5&&full.tpm<=12&&near.filter(x=>okay(x,15,1.3,35)).length/Math.max(1,near.length)>=.8};
Object.assign(report,{full,holdout:ho,stress,delay:pack(delay),noise,mc,dsr,psr,pbo,wf,cpcv,neighborShare,regimeShare,regimes,oosP,nulls,gates,trialN,trialSD,blockModels:blockMat.length,spaInput:series.length?{selected:key(c),series}:null});
fs.writeFileSync(out,JSON.stringify(report));
console.log('EXAM',pair,JSON.stringify({id:c.id,full,holdout:ho,dsr,psr,pbo,cpcv,wf,mc,failed:Object.keys(gates).filter(k=>!gates[k])}));

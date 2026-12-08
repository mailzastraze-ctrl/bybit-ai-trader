'use strict';
// Local optimization of archived configurations. Research only.
const fs=require('fs'),path=require('path'),crypto=require('crypto');
const E=require('./engine.js'),S=require('./screen.js'),P=require('./prehistory.js'),R=require('./recheck.js'),L=require('./auto/lib.js');
const root='research/deep-native',proto=JSON.parse(fs.readFileSync(root+'/protocol.json')),A=JSON.parse(fs.readFileSync(root+'/archive-seeds.json'));
const g=proto.gates, D=864e5, K=['t','o','h','l','c','v'], date=s=>Date.parse(s+'T00:00:00Z'), read=f=>JSON.parse(fs.readFileSync(f));
const [pair,dir,other,out]=process.argv.slice(2);
const seeds=A.seeds.filter(s=>s.pair===pair), nAssets=new Set(A.seeds.map(s=>s.pair)).size;
const f=(d,k)=>path.join(d,P.base(pair)+'__'+k+'.json');
const iv=s=>s==='15m'?15:60*parseInt(s), at=(t,x)=>{let l=0,h=t.length;while(l<h){let m=(l+h)>>1;if(t[m]<x)l=m+1;else h=m;}return l;};
const trim=(d,n)=>Object.fromEntries(K.map(k=>[k,d[k].slice(0,n)]));
const fund=read(f(dir,'funding')), limits=read(path.join(dir,'risk_limits.json'))[pair];
if(!limits?.tiers?.length||!fund.t?.length)throw Error('missing risk or funding');
const seedOf=(...v)=>L.seedOf(pair,...v), rng=L.mulberry32;
const pack=m=>m?{n:m.trades,pf:m.pf,net:m.netPct,dd:m.maxDD,cagr:m.cagr,sharpe:m.sharpe,tpm:m.tradesPerMonth,liq:m.liq}:null;
const ok=(m,n,p,dd=35)=>m&&m.trades>=n&&m.pf>=p&&m.netPct>0&&m.maxDD<=dd&&Number.isFinite(m.sharpe);
const score=m=>m.sharpe+.15*Math.log1p(Math.max(0,m.pf-1))+.15*Math.log1p(m.tradesPerMonth)-.008*m.maxDD;
const window=(d,a,b)=>({from:Math.max(500,at(d.t,a)),to:at(d.t,b)-1});
function quality(d,step){let missing=0,bad=0,max=0;for(let i=0;i<d.t.length;i++){if(!(d.l[i]>0&&d.h[i]>=Math.max(d.o[i],d.c[i])&&d.l[i]<=Math.min(d.o[i],d.c[i])&&d.v[i]>=0))bad++;if(i){let z=(d.t[i]-d.t[i-1])/step-1;if(z<0||z%1)bad++;missing+=Math.max(0,z);max=Math.max(max,z);}}return {bars:d.t.length,missing,bad,maxGap:max,pass:d.t.length>500&&!bad&&missing/(missing+d.t.length)<.005&&max*step<=D};}
function attach(d,fd,m){d._fund=E.prepare(d,fd.t,fd.r,String(m)).fundBar;return d;}
const cache=new Map(),qa={};
function data(tf,end){let key=tf+end;if(cache.has(key))return cache.get(key);let m=iv(tf),b=m===15?15:60,raw=read(f(dir,b===15?'15m':'1h'));let d=P.aggregate(trim(raw,at(raw.t,end)),m/b,b*60000);let q=quality(d,m*60000);qa[tf]=q;if(!q.pass)throw Error(tf+' data quality '+JSON.stringify(q));attach(d,fund,m);cache.set(key,d);return d;}
function run(d,c,w,cm=1,full=false,lev=1,delay=0){
 if(w.to<=w.from+10)return null;
 let st=S.settings(c.exits,d);st.leverage=lev;st.liquidation=lev>1;st.mmr=limits.mmr_pct;
 for(const k of ['takerFee','makerFee','slippage'])st[k]*=cm;
 let b=E.getBuiltin(c.strategy),p=S.symmetric(c.strategy,{...c.params});if(!b||b.valid&&!b.valid(p))return null;
 let strat=b;if(delay)strat={...b,signals(d,p,ta){let s=E.normalizeSignals(b.signals(d,p,ta),d.c.length),r={};for(let k of ['longEntry','shortEntry','longExit','shortExit']){let a=new Uint8Array(d.c.length);for(let i=delay;i<a.length;i++)a[i]=s[k][i-delay];r[k]=a;}return r;}};
 const o={...w,iv:String(iv(c.timeframe)),fundBar:d._fund};return full?E.run(d,strat,p,st,o):E.evaluate(d,strat,p,st,o);
}
function variants(c){const a=[c];for(let [k,v] of Object.entries(c.params)){if(typeof v!=='number'||['zero','upper','exitS','hi'].includes(k)||v===0)continue;for(let z of [.8,.9,1.1,1.2]){let w=Number.isInteger(v)?Math.round(v*z):+(v*z).toFixed(3);if(w>0&&w!==v)a.push({...c,params:{...c.params,[k]:w}});}}
 for(let sl of [1.5,2,2.5,3,4])for(let tp of [0,1.5,2,3,4])for(let tr of [0,2,3])a.push({...c,exits:{...c.exits,sl,tp,tr}});
 return a;
}
function key(c){return JSON.stringify([c.timeframe,c.strategy,Object.entries(S.symmetric(c.strategy,{...c.params})).sort(),Object.entries(c.exits).sort()]);}
function perturb(d,seed,mode,m){let rnd=rng(seed),z={t:d.t,o:[d.o[0]],h:[d.h[0]],l:[d.l[0]],c:[d.c[0]],v:[d.v[0]]},idx=Array.from({length:d.t.length-1},(_,i)=>i+1);
 if(mode==='block'){let n=Math.max(1,Math.round(7*1440/m)),b=[];for(let i=0;i<idx.length;i+=n)b.push(idx.slice(i,i+n));L.shuffle(rnd,b);idx=b.flat();}
 for(let i=1;i<d.t.length;i++){let j=idx[i-1],p=d.c[j-1],q=z.c[i-1],a=d.o[j]/p,b=d.h[j]/p,c=d.l[j]/p,e=d.c[j]/p;if(mode==='noise'){let k=Math.exp((rnd()-.5)*.002);a*=k;b*=k;c*=k;e*=k;}z.o.push(q*a);z.c.push(q*e);z.h.push(q*Math.max(a,b,e));z.l.push(q*Math.min(a,c,e));z.v.push(d.v[j]);}
 z._fund=d._fund;return z;
}
function nullTest(d,c,w,real,mode){let ge=0,done=0,alpha=.05/nAssets,limit=Math.floor(alpha*(g.nulls+1)-1);
 for(let i=0;i<g.nulls;i++){let seed=seedOf(mode,i),z=mode==='mirror'?R.nullHistory(d,seed||1):perturb(d,seed,'block',iv(c.timeframe));z._fund=d._fund;let v=run(z,c,w);done++;if(!v||v.sharpe>=real.sharpe)ge++;if(ge>limit)break;}
 return {mode,done,ge,p:done===g.nulls?(ge+1)/(done+1):null,pLower:(ge+1)/(g.nulls+1),pass:done===g.nulls&&(ge+1)/(done+1)<=alpha,alpha};
}
function bootstrap(r,block){let rnd=rng(seedOf('boot',block)),dd=[],fin=[];for(let j=0;j<g.bootstrap;j++){let e=1,pk=1,m=0,n=0;while(n<r.length){let at=Math.floor(rnd()*r.length);for(let i=0;i<block&&n<r.length;i++,n++){e*=Math.max(0,1+r[(at+i)%r.length]);pk=Math.max(pk,e);m=Math.max(m,1-e/pk);}}fin.push(e-1);dd.push(m);}fin.sort((a,b)=>a-b);dd.sort((a,b)=>a-b);return {sims:g.bootstrap,block,lo:E.percentile(fin,.05)*100,dd95:E.percentile(dd,.95)*100,pLoss:fin.filter(x=>x<=0).length/g.bootstrap};}
function dsr(r,trialSR,n){let m=L.moments(r),sr=m.sd?m.mean/m.sd:0,sd=L.sd(trialSR.map(x=>x/Math.sqrt(365))),gamma=.5772156649;let expected=sd*((1-gamma)*L.ninv(1-1/n)+gamma*L.ninv(1-1/(n*Math.E)));let ac=0,ss=0;for(let i=0;i<r.length;i++){ss+=(r[i]-m.mean)**2;if(i)ac+=(r[i]-m.mean)*(r[i-1]-m.mean);}let rho=Math.min(.9,Math.max(0,ss?ac/ss:0)),neff=r.length*(1-rho)/(1+rho);return {value:L.ncdf((sr-expected)*Math.sqrt(Math.max(1,neff-1))/Math.sqrt(Math.max(1e-9,1-m.skew*sr+(m.kurt-1)/4*sr*sr))),trials:n,neff,note:'approximate; discovery dispersion and global historical trial lower bound'};}
const TRAIN=date('2024-07-01'), V0=date('2024-07-08'), V1=date('2025-05-25'), H0=date('2025-06-01'), END=date('2026-12-07');
let seen=new Set(),all=[],trainSR=[],errors=[],matrix=[];
function blockScores(c){
 let d=data(c.timeframe,V1), start=Math.max(d.t[500],fund.t[0]), step=(V1-start)/6;
 if(step<60*D)return null;
 let a=[];for(let k=0;k<6;k++){let w=window(d,start+k*step+3*D,start+(k+1)*step-3*D),m=run(d,c,w);if(!m||m.trades<3||!Number.isFinite(m.sharpe))return null;a.push(m.sharpe);}return a;
}
function pbo(mat){
 if(mat.length<10)return {value:null,configs:mat.length,splits:0};
 let bad=0,n=0;for(let i=0;i<4;i++)for(let j=i+1;j<5;j++)for(let k=j+1;k<6;k++){
  let is=[i,j,k],os=[0,1,2,3,4,5].filter(q=>!is.includes(q)),mean=(r,ks)=>ks.reduce((a,b)=>a+r[b],0)/ks.length;
  let a=mat.map(r=>({i:mean(r,is),o:mean(r,os)})).sort((a,b)=>b.i-a.i);
  let rank=a.filter(r=>r.o<a[0].o).length+.5*a.filter(r=>r.o===a[0].o).length;
  if(rank/a.length<=.5)bad++;n++;
 }return {value:bad/n,configs:mat.length,splits:n,note:'CSCV 6 blocks, 3/3, 3-day boundary embargo; excludes configurations with insufficient block trades'};
}
for(let s of seeds)for(let c of variants(s)){let k=key(c);if(seen.has(k))continue;seen.add(k);try{let d=data(c.timeframe,TRAIN),w=window(d,Math.max(d.t[0],fund.t[0]),TRAIN),m=run(d,c,w);if(m){trainSR.push(m.sharpe);let b=blockScores(c);if(b)matrix.push(b);}if(!ok(m,g.trainTrades,g.trainPF,g.trainDD))continue;
 let mid=Math.floor((w.from+w.to)/2),t1=run(d,c,{from:w.from,to:mid}),t2=run(d,c,{from:mid+1,to:w.to});if(!ok(t1,10,1.1)||!ok(t2,10,1.1))continue;
 let vdata=data(c.timeframe,V1),vw=window(vdata,V0,V1),v=run(vdata,c,vw),v2=run(vdata,c,vw,2),v3=run(vdata,c,vw,3);
 if(!ok(v,g.validationTrades,g.validationPF)||!ok(v2,10,g.cost2PF)||!ok(v3,10,g.cost3PF))continue;
 all.push({c,train:pack(m),val:pack(v),val2:pack(v2),val3:pack(v3),rank:Math.min(score(m),score(v))});
 }catch(e){errors.push(String(e.message));}}
all.sort((a,b)=>b.rank-a.rank||key(a.c).localeCompare(key(b.c)));
let pboResult=pbo(matrix);let report={pair,pbo:pboResult,seeds:seeds.length,uniqueTrials:seen.size,scoredTrials:trainSR.length,discoveryPass:all.length,qa,errors:[...new Set(errors)].slice(0,10),frozen:null};
if(all.length){
 let best=all[0],c=best.c;report.frozen={...best,hash:crypto.createHash('sha256').update(key(c)).digest('hex')};fs.mkdirSync(path.dirname(out),{recursive:true});fs.writeFileSync(out+'.frozen.json',JSON.stringify(report.frozen));
 let d=data(c.timeframe,END),w=window(d,H0,END),real=run(d,c,w,1,true),m=real?.m;
 if(m){
  let stress=[2,3].map(x=>pack(run(d,c,w,x))),late=pack(run(d,c,w,1,false,1,1)),noise=[1,2,3].map(x=>pack(run(perturb(d,seedOf('noise',x),'noise',iv(c.timeframe)),c,w)));
  let daily=L.dailyReturns(real.bt.eq,d.t,real.bt.from).r;
  let mc=[7,30].map(x=>bootstrap(daily,x)), ds=dsr(daily,trainSR,Math.max(17995013,seen.size));
  let nb=variants(c).filter(z=>z.exits===c.exits&&key(z)!==key(c));let near=nb.map(z=>run(d,z,w));let nearShare=near.filter(z=>ok(z,15,1.3)).length/Math.max(1,near.length);
  let periods=[2024,2025,2026].map(y=>({year:y,...pack(run(d,c,window(d,Date.UTC(y,0,1),Math.min(END,Date.UTC(y+1,0,1)))))}));
  let lev=[3,5,7].map(x=>{let a=run(d,c,w,1,true,x),stop=a?.bt.trades.filter(t=>t.sd==null||t.sd>=100/x-limits.mmr_pct-1).length;return {leverage:x,...pack(a?.m),stopBeyondBuffer:stop};});
  let cross=null;try{let raw=read(f(other,'pre'));let b=raw.base_minutes||60,mn=iv(c.timeframe);if(mn%b===0&&raw.fund?.t?.length){let end=Math.min(H0,raw.t[raw.t.length-1]+b*60000),cd=attach(P.aggregate(trim(raw,at(raw.t,end)),mn/b,b*60000),raw.fund,mn);let cw=window(cd,raw.fund.t[0],end);if(cd.t[cw.to]-cd.t[cw.from]>=365*D)cross=pack(run(cd,c,cw));}}catch(e){report.crossError=String(e.message);}
  let gates={holdout:ok(m,g.holdoutTrades,g.holdoutPF,g.holdoutDD),cost2:stress[0]?.net>0&&stress[0]?.pf>=g.cost2PF,cost3:stress[1]?.net>0&&stress[1]?.pf>=g.cost3PF,late:late?.net>0&&late?.pf>=1.2,noise:noise.every(z=>z?.net>0&&z.pf>=1.2),neighbors:nearShare>=g.neighborShare,bootstrap:mc.every(z=>z.lo>0&&z.dd95<=g.bootstrapDD95&&z.pLoss<=g.bootstrapLossMax),dsr:ds.value>=g.dsrMin,pbo:pboResult.value!==null&&pboResult.value<=g.pboMax,early:cross?.n>=g.earlyMinTrades&&cross.pf>=g.earlyPF&&cross.net>0,periods:periods.every(z=>z.net>0),funding:fund.t[0]<=d.t[w.from]&&fund.t.at(-1)>=d.t[w.to]-D};
  // Always test randomness, even when another gate fails. Early rejection saves resources.
  let nulls=['mirror','block'].map(mode=>nullTest(d,c,w,m,mode));gates.nulls=nulls.every(x=>x.pass);
  report.exam={holdout:pack(m),stress,late,noise,mc,dsr:ds,neighborShare:nearShare,periods,leverage:lev,cross,nulls,gates,passedIndividual:Object.values(gates).every(Boolean),passedAll:false,remaining:['independent forward','full portfolio-level CPCV','engine parity','pooled portfolio and actual mark-price liquidation']};
 }
}
fs.mkdirSync(path.dirname(out),{recursive:true});fs.writeFileSync(out,JSON.stringify(report,null,2));console.log('EXAM '+JSON.stringify({pair,trials:report.uniqueTrials,passDiscovery:report.discoveryPass,seed:report.frozen?.c.id,params:report.frozen?.c.params,exits:report.frozen?.c.exits,exam:report.exam,errors:report.errors}));

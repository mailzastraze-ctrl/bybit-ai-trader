'use strict';
// Frozen recipes only. No tuning or trading changes. Historical diagnostic, never admission.
const fs=require('fs'),path=require('path'),E=require('../../screener/engine.js'),S=require('../../screener/screen.js'),L=require('../../screener/auto/lib.js'),X=require('../../screener/external-models.js');
const [pair,dir,invPath,outDir]=process.argv.slice(2),inv=JSON.parse(fs.readFileSync(invPath)),D=864e5;
const read=k=>JSON.parse(fs.readFileSync(path.join(dir,pair.replace(/[/:]/g,'_')+'__'+k+'.json')));
const fund=read('funding'),meta=read('meta'),btc=JSON.parse(fs.readFileSync('work/btc12h.json')),end=meta.end;
const tfs=new Map(),result=[],errors=[];
function lower(a,v){let i=0,j=a.length;while(i<j){let m=(i+j)>>1;if(a[m]<v)i=m+1;else j=m;}return i;}
function get(tf){if(tfs.has(tf))return tfs.get(tf);if(!meta.coverage[tf]?.usable)throw Error('missing candle coverage '+tf);let d=read(tf),iv=60*parseInt(tf);if(d.t.some((_,i)=>![d.o[i],d.h[i],d.l[i],d.c[i],d.v[i]].every(Number.isFinite)||d.l[i]<=0||d.h[i]<Math.max(d.o[i],d.c[i])||d.l[i]>Math.min(d.o[i],d.c[i])||d.v[i]<0))throw Error('invalid OHLCV');d._fund=E.prepare(d,fund.t,fund.r,String(iv)).fundBar;if(!d._fund||d._fund.length!==d.t.length||Array.from(d._fund).some(x=>!Number.isFinite(x)))throw Error('bad funding');tfs.set(tf,d);return d;}
function run(c,w,cm=1){
 const d=get(c.timeframe),iv=60*parseInt(c.timeframe),base=c.strategy==='external_frozen'?X.native:E.getBuiltin(c.strategy);
 if(!base||c.exits.hold_at_open||!(c.exits.sl>0))throw Error('unsupported exact engine adapter');
 const p=E.paramsWithDefaults(base,c.params);if(base.valid&&!base.valid(p))return null;
 const st={...S.settings(c.exits,d),liquidation:true,mmr:meta.tiers[0][1],funding:true};for(const k of ['takerFee','makerFee','slippage'])st[k]*=cm;
 const a=lower(d.t,w[0]),b=lower(d.t,w[1])-1;if(a<500||b<=a+5)return null;
 return E.run(d,base,p,st,{from:a,to:b,iv:String(iv),fundBar:d._fund});
}
function pack(z){if(!z)return null;let m=z.m;return {n:m.trades,pf:m.pf,net:m.netPct,dd:m.maxDD,cagr:m.cagr,tpm:m.tradesPerMonth,r2:S.steadiness(z.bt.eq,z.bt.eq.length/Math.max(1,m.days)).r2,liq:m.liq,sharpe:m.sharpe,days:m.days};}
function tradePath(r){let e=1,pk=1,dd=0;for(const v of r){e*=Math.max(0,1+v/100);pk=Math.max(pk,e);dd=Math.max(dd,1-e/pk);}return {net:100*(e-1),dd:100*dd};}
function dropStress(z,tag){const r=z.bt.trades.map(t=>t.pct),n=r.length,ids=r.map((_,i)=>i).sort((i,j)=>r[j]-r[i]),cut=new Set(ids.slice(0,Math.ceil(n*.05))),top=tradePath(r.filter((_,i)=>!cut.has(i))),rnd=L.mulberry32(L.seedOf(pair,tag,'drop')),net=[],dd=[];
 if(!n)return null;for(let j=0;j<500;j++){const ix=r.map((_,i)=>i);L.shuffle(rnd,ix);const keep=new Set(ix.slice(0,Math.floor(.8*n))),x=tradePath(r.filter((_,i)=>keep.has(i)));net.push(x.net);dd.push(x.dd);}net.sort((a,b)=>a-b);dd.sort((a,b)=>a-b);return {removedBest:Math.ceil(n*.05),withoutBest:top,skip20:{simulations:500,pLoss:net.filter(v=>v<=0).length/500,net05:E.percentile(net,.05),dd95:E.percentile(dd,.95)},note:'trade-return deletion, not re-execution; DD here closed-trade only'};}
function regimes(z,tf){const groups={},iv=parseInt(tf)*3600000;for(const t of z.bt.trades){const decision=t.et;const j=lower(btc.t,decision-12*3600000+1)-1;if(j<60)continue;const ret=btc.c[j]/btc.c[j-60]-1;const label=ret>.10?'BTC bull':ret<-.10?'BTC bear':'BTC range';let a=groups[label]||={n:0,gain:0,loss:0,sum:0};a.n++;a.gain+=Math.max(0,t.pct);a.loss+=Math.max(0,-t.pct);a.sum+=t.pct;}for(const a of Object.values(groups)){a.pf=a.loss?a.gain/a.loss:null;a.expectancy=a.sum/a.n;}return groups;}
function neighbors(c){let out=[];for(const [k,v] of Object.entries(c.params)){if(typeof v!=='number'||!v||['zero','upper','exitS','hi'].includes(k))continue;for(const m of [.8,1.2]){let x=Number.isInteger(v)?Math.round(v*m):+(v*m).toFixed(4);if(x===v||x<=0)continue;let p={...c.params,[k]:x};if(c.strategy==='rsi_revert'){if(k==='lower')p.upper=100-x;if(k==='exitL')p.exitS=100-x;}out.push({...c,params:p});}}
 for(const k of ['sl','tp','tr'])if(c.exits[k]>0)for(const m of [.8,1.2])out.push({...c,exits:{...c.exits,[k]:+(c.exits[k]*m).toFixed(4)}});return out;}
for(const c of inv.pairs[pair]){
 try{
 const d=get(c.timeframe),start=Math.ceil(Math.max(d.t[500],fund.t[0])/D)*D;if(end-start<180*D)throw Error('short post-warmup history');
 const split=start+Math.floor((end-start)/D*.8)*D,win=[start,end],ho=[split+7*D,end],early=[start,split-7*D];
 const z=run(c,win),h=run(c,ho),a=run(c,early);if(!z||!h||!a)throw Error('empty test window');
 const full=pack(z),holdout=pack(h),pre=pack(a),own=c.origin===pair;
 const two=pack(run(c,win,2)),three=pack(run(c,win,3)),h2=pack(run(c,ho,2));
 const windows=[];for(let s=start;s+182*D<=end;s+=182*D)windows.push(pack(run(c,[s,s+182*D])));
 const positive=windows.length?windows.filter(x=>x&&x.net>0).length/windows.length:0;
 const screen=full.pf>=2&&full.dd<=15&&full.n>=200&&full.r2>=.85&&holdout.pf>=1.5&&holdout.n>=20&&pre.pf>=1.4&&two.pf>=1.5&&three.pf>=1.05&&h2.pf>=1.2&&positive>=.8&&!full.liq;
 const extra=own||screen;
 let neighbor=null,drop=null,byRegime=null,holdRegime=null;
 if(extra){const near=neighbors(c).map(x=>{try{return pack(run(x,ho));}catch{return null;}});neighbor={n:near.length,share:near.length?near.filter(x=>x&&x.n>=15&&x.pf>=1.3&&x.net>0&&x.dd<=35&&!x.liq).length/near.length:0};drop=dropStress(z,c.id);byRegime=regimes(z,c.timeframe);holdRegime=regimes(h,c.timeframe);}
 const gate={history:end-start>=900*D&&meta.coverage[c.timeframe]?.fromLaunch===true,quality:screen,neighbor:!!neighbor&&neighbor.share>=.8,drop:!!drop&&drop.withoutBest.net>0&&drop.skip20.pLoss<=.05,frequency:full.tpm>=15};
 result.push({pair,source:c.origin,id:c.id,timeframe:c.timeframe,full,holdout,pre,two,three,h2,windows,positive,neighbor,drop,byRegime,holdRegime,gate,screen,qualified:false});
 }catch(e){errors.push({id:c.id,source:c.origin,error:String(e.message)});}
}
fs.writeFileSync(path.join(outDir,pair.split('/')[0]+'.json'),JSON.stringify({pair,result,errors,qualified:false}));console.log('SURVIVAL',pair,JSON.stringify({n:result.length,errors:errors.length,screen:result.filter(x=>x.screen).length,own:result.filter(x=>x.source===pair)}));

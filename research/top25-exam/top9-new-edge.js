'use strict';
// New independent price/volume/funding hypotheses; no changes to frozen originals.
// Search train/validation only; one locked winner per instrument, then strict exam.
const fs=require('fs'),path=require('path'),E=require('../../screener/engine.js'),S=require('../../screener/screen.js'),L=require('../../screener/auto/lib.js');
const cache=new WeakMap();
function features(d){
 if(cache.has(d))return cache.get(d);
 const a=E.ta.atr(d.h,d.l,d.c,14),em={},vol={},high={},low={};
 for(const n of [12,24,48,96]){em[n]=E.ta.ema(d.c,n);vol[n]=E.ta.ema(d.v,n);high[n]=E.ta.highest(d.h,n);low[n]=E.ta.lowest(d.l,n);}
 const r=E.ta.rsi(d.c,14),f={a,em,vol,high,low,r};cache.set(d,f);return f;
}
const model={id:'edge_v4',params:[],signals(d,p){
 const n=d.c.length,z={};for(const k of ['longEntry','shortEntry','longExit','shortExit'])z[k]=new Uint8Array(n);
 const f=features(d),w=p.window,mean=f.em[w],a=f.a;
 for(let i=w+2;i<n;i++){
  if(!(a[i-1]>0)||!Number.isFinite(mean[i-1])||!(f.vol[w][i-1]>0))continue;
  const v=d.v[i]/f.vol[w][i-1],dev=(d.c[i]-mean[i-1])/a[i-1],prev=(d.c[i-1]-mean[i-2])/a[i-2],range=d.h[i]-d.l[i];
  if(!(range>0))continue;
  const loc=(d.c[i]-d.l[i])/range,trend=(mean[i-1]-mean[i-w/2|0])/a[i-1],u=f.high[w][i-1],lo=f.low[w][i-1];
  let l=false,s=false;
  if(p.kind===0){l=d.l[i]<lo&&d.c[i]>lo&&loc>.6;s=d.h[i]>u&&d.c[i]<u&&loc<.4;}
  if(p.kind===1){l=prev<-p.k&&dev>prev&&loc>.6;s=prev>p.k&&dev<prev&&loc<.4;}
  if(p.kind===2){l=d.c[i]>u&&loc>.7&&trend>0;s=d.c[i]<lo&&loc<.3&&trend<0;}
  if(p.kind===3){l=trend>p.k&&prev<0&&dev>=0;s=trend<-p.k&&prev>0&&dev<=0;}
  if(p.kind===4){l=dev<-p.k&&loc>.75&&d.c[i]>d.o[i];s=dev>p.k&&loc<.25&&d.c[i]<d.o[i];}
  if(p.kind===5){l=f.r[i-1]<35&&f.r[i]>=35&&trend>0;s=f.r[i-1]>65&&f.r[i]<=65&&trend<0;}
  if(p.kind===6){l=d.c[i]>d.h[i-1]&&d.c[i-1]<d.o[i-1]&&d.v[i-1]>f.vol[w][i-2]*p.k;s=d.c[i]<d.l[i-1]&&d.c[i-1]>d.o[i-1]&&d.v[i-1]>f.vol[w][i-2]*p.k;}
  if(v>=p.volume){z.longEntry[i]=+l;z.shortEntry[i]=+s;}
  if(p.exit===1){z.longExit[i]=+(dev>0&&prev<=0);z.shortExit[i]=+(dev<0&&prev>=0);}
  if(p.exit===2){z.longExit[i]=+(dev<0&&prev>=0);z.shortExit[i]=+(dev>0&&prev<=0);}
 }
 return z;
}};
module.exports={model};
if(require.main===module){
 const [pair,dir,invPath,outDir]=process.argv.slice(2),inv=JSON.parse(fs.readFileSync(invPath)),read=k=>JSON.parse(fs.readFileSync(path.join(dir,pair.replace(/[/:]/g,'_')+'__'+k+'.json'))),meta=read('meta'),fund=read('funding'),D=864e5;
 const tfset=['1h',inv.pairs[pair][0].timeframe].filter((x,i,a)=>a.indexOf(x)===i),rows=[];let tested=0;
 const start=Math.ceil(Math.max(fund.t[0],...tfset.map(tf=>read(tf).t[500]))/D)*D,end=meta.end;
 const b1=start+Math.floor((end-start)/D*.6)*D,b2=start+Math.floor((end-start)/D*.8)*D;
 function ix(a,x){let l=0,h=a.length;while(l<h){let m=(l+h)>>1;if(a[m]<x)l=m+1;else h=m;}return l;}
 const data=new Map();
 for(const tf of tfset){const d=read(tf),iv=60*parseInt(tf);d._fund=E.prepare(d,fund.t,fund.r,String(iv)).fundBar;data.set(tf,d);}
 function run(c,w,cost=1){const d=data.get(c.timeframe),iv=60*parseInt(c.timeframe),st={...S.settings(c.exits,d),liquidation:true,mmr:meta.tiers[0][1],funding:true};for(const k of ['takerFee','makerFee','slippage'])st[k]*=cost;const z=E.run(d,model,c.params,st,{from:ix(d.t,w[0]),to:ix(d.t,w[1])-1,iv:String(iv),fundBar:d._fund});const m=z.m;return {pf:m.pf,n:m.trades,dd:m.maxDD,net:m.netPct,tpm:m.tradesPerMonth,sharpe:m.sharpe,cagr:m.cagr,r2:S.steadiness(z.bt.eq,1440/iv).r2,liq:m.liq};}
 for(const tf of tfset)for(let kind=0;kind<7;kind++)for(const window of [12,24,48,96])for(const k of [1,1.75,2.5])for(const volume of [0,1.3])for(const exit of [0,kind===2||kind===3||kind===5?2:1])for(const [sl,tp,tr,hold] of [[1.5,1.5,0,12],[2,2,0,24],[2.5,3,2,48]]){
  const c={pair,strategy:'edge_v4',timeframe:tf,params:{kind,window,k,volume,exit},exits:{sl,tp,tr,hold}};tested++;
  const a=run(c,[start,b1-7*D]);if(a.n<60||a.pf<1.3||a.dd>25||a.liq)continue;
  const b=run(c,[b1+7*D,b2-7*D]);if(b.n<20||b.pf<1.3||b.dd>25||b.liq)continue;
  const q=run(c,[b1+7*D,b2-7*D],2);if(q.pf<1.2||q.net<=0||q.liq)continue;
  const score=Math.min(a.sharpe,b.sharpe)+.2*Math.log1p(Math.min(a.tpm,b.tpm))-.025*Math.max(a.dd,b.dd);
  rows.push({c,a,b,q,score});
 }
 rows.sort((a,b)=>b.score-a.score);const selected=rows[0]||null;
 const out={pair,tested,preliminary:rows.length,selected,qualified:false};
 if(selected){const c=selected.c;c.id='edge-'+L.keyOf(L.canon([c.timeframe,c.params,c.exits]));out.holdout=run(c,[b2+7*D,end]);out.stress=run(c,[b2+7*D,end],2);out.full=run(c,[start,end]);}
 fs.mkdirSync(outDir,{recursive:true});fs.writeFileSync(path.join(outDir,pair.split('/')[0]+'.json'),JSON.stringify(out));console.log('SEARCH',JSON.stringify(out));
}

'use strict';
// Research only: transform an original closed-bar entry into a bounded, causal setup.
const E=require('../../screener/engine.js'), C=require('../../screener/combo.js');
const cache=new WeakMap();
function features(d){
 if(cache.has(d))return cache.get(d);
 const n=d.c.length, atr=E.ta.atr(d.h,d.l,d.c,14), vema=C.ema(d.v,30), ema20=C.ema(d.c,20), ema50=C.ema(d.c,50), adx=C.adx(d,14), rsi=E.ta.rsi(d.c,14);
 const f={atr,vema,ema20,ema50,adx,rsi};cache.set(d,f);return f;
}
function transform(d,raw,q){
 const n=d.c.length,f=features(d),out={};
 for(const k of ['longEntry','shortEntry','longExit','shortExit'])out[k]=Uint8Array.from(raw[k]||new Uint8Array(n));
 if(!q)return out;
 if(q.entry){
  out.longEntry.fill(0);out.shortEntry.fill(0);
  let dir=0,start=-1,ref=0,extreme=0,scale=0;
  for(let i=1;i<n;i++){
   const l=raw.longEntry[i]&&!raw.longEntry[i-1],s=raw.shortEntry[i]&&!raw.shortEntry[i-1];
   if(l&&s){dir=0;continue;}
   if(l||s){dir=l?1:-1;start=i;ref=d.c[i];extreme=dir>0?d.h[i]:d.l[i];scale=f.atr[i];}
   if(!dir)continue;
   if(i-start>q.wait||!Number.isFinite(scale)||scale<=0){dir=0;continue;}
   if(i===start&&q.entry!=='quality')continue;
   if(i>start&&((dir>0&&raw.longExit[i])||(dir<0&&raw.shortExit[i]))){dir=0;continue;}
   const move=dir*(d.c[i]-ref)/scale, body=dir*(d.c[i]-d.o[i])/scale;
   let ok=false;
   if(q.entry==='follow')ok=move>=q.k&&body>0;
   if(q.entry==='break')ok=dir*(d.c[i]-extreme)>q.k*scale;
   if(q.entry==='reclaim')ok=dir*(d.c[i]-d.c[i-1])>=q.k*scale&&dir*(d.c[i]-d.o[i])>0;
   if(q.entry==='pullback')ok=move<=-q.k&&body>0;
   if(q.entry==='quality'){
    const range=d.h[i]-d.l[i], loc=range>0?(dir>0?d.c[i]-d.l[i]:d.h[i]-d.c[i])/range:0;
    ok=loc>=q.k&&d.v[i]>=q.volume*f.vema[i-1];
   }
   if(q.regime==='rising')ok=ok&&f.adx[i]>f.adx[Math.max(0,i-3)];
   if(q.regime==='quiet')ok=ok&&f.adx[i]<25;
   if(ok){out[dir>0?'longEntry':'shortEntry'][i]=1;dir=0;}
  }
 }
 if(q.exit){
  for(let i=1;i<n;i++){
   if(q.exit==='ema'){
    const m=q.len===20?f.ema20:f.ema50;
    if(d.c[i]<m[i]&&d.c[i-1]>=m[i-1])out.longExit[i]=1;
    if(d.c[i]>m[i]&&d.c[i-1]<=m[i-1])out.shortExit[i]=1;
   }else if(q.exit==='momentum'){
    if(f.rsi[i]<q.level&&f.rsi[i-1]>=q.level)out.longExit[i]=1;
    if(f.rsi[i]>100-q.level&&f.rsi[i-1]<=100-q.level)out.shortExit[i]=1;
   }else if(q.exit==='shock'){
    if(d.c[i-1]-d.c[i]>q.kexit*f.atr[i-1])out.longExit[i]=1;
    if(d.c[i]-d.c[i-1]>q.kexit*f.atr[i-1])out.shortExit[i]=1;
   }
  }
 }
 return out;
}
module.exports={transform};
if(require.main===module){
 const n=800,d={t:[],o:[],h:[],l:[],c:[],v:[]},raw={};
 for(const k of ['longEntry','shortEntry','longExit','shortExit'])raw[k]=new Uint8Array(n);
 for(let i=0;i<n;i++){const p=100+Math.sin(i/9)*5+i*.01;d.t.push(i*3600000);d.o.push(p+.1);d.c.push(p);d.h.push(p+.8);d.l.push(p-.8);d.v.push(100+i%40);if(i%31===0)raw.longEntry[i]=1;if(i%43===0)raw.shortEntry[i]=1;if(i%53===0)raw.longExit[i]=1;if(i%61===0)raw.shortExit[i]=1;}
 for(const entry of ['follow','break','reclaim','pullback','quality'])for(const exit of ['ema','momentum','shock']){
  const q={entry,wait:6,k:entry==='quality'?.65:.2,volume:1,exit,len:20,level:45,kexit:1.5};
  const a=transform(d,raw,q);for(const j of [101,350,617]){
   const dd=Object.fromEntries(Object.entries(d).map(([k,v])=>[k,v.slice(0,j)])),rr=Object.fromEntries(Object.entries(raw).map(([k,v])=>[k,v.slice(0,j)])),b=transform(dd,rr,q);
   for(const k of Object.keys(b))for(let i=0;i<j;i++)if(a[k][i]!==b[k][i])throw Error('prefix violation '+entry+' '+exit+' '+k+' '+i);
  }
 }
 console.log('structural signal prefix tests passed');
}

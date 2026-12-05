'use strict';
const E=require('./engine.js');
const sg=n=>({longEntry:new Uint8Array(n),shortEntry:new Uint8Array(n),longExit:new Uint8Array(n),shortExit:new Uint8Array(n)});
const base=E.getBuiltin('macd');
// Frozen FLOKI signal: pandas adjust=False EMA/Wilder, rolling linear quantile,
// zero-side MACD cross, 60-day adaptive ADX and causal dollar-volume filter.
// The existing native execution engine owns all stops, targets and time exits.
function ewm(v,alpha,min){
 const out=new Float64Array(v.length).fill(NaN);let prev=NaN,count=0;
 for(let i=0;i<v.length;i++){if(!Number.isFinite(v[i]))continue;
  prev=Number.isFinite(prev)?(1-alpha)*prev+alpha*v[i]:v[i];if(++count>=min)out[i]=prev;}
 return out;
}
function adaptiveSignals(d,p){
 const n=d.c.length,r=sg(n),tr=new Float64Array(n),plus=new Float64Array(n),minus=new Float64Array(n);
 for(let i=0;i<n;i++){
  tr[i]=i?Math.max(d.h[i]-d.l[i],Math.abs(d.h[i]-d.c[i-1]),Math.abs(d.l[i]-d.c[i-1])):d.h[i]-d.l[i];
  if(i){const u=d.h[i]-d.h[i-1],v=d.l[i-1]-d.l[i];plus[i]=u>v&&u>0?u:0;minus[i]=v>u&&v>0?v:0;}
 }
 const atr=ewm(tr,1/14,14),pd=ewm(plus,1/14,14),md=ewm(minus,1/14,14);
 const dx=Float64Array.from(pd,(v,i)=>{const a=100*v/atr[i],b=100*md[i]/atr[i];return 100*Math.abs(a-b)/(a+b);});
 const adx=ewm(dx,1/14,14);
 const a=ewm(d.c,2/(p.fast+1),p.slow),b=ewm(d.c,2/(p.slow+1),p.slow);
 const m=Float64Array.from(a,(v,i)=>v-b[i]),s=ewm(m,2/(p.signal+1),p.signal);
 const window=p.n*4,minimum=p.n*2,sorted=[];
 const lower=x=>{let l=0,h=sorted.length;while(l<h){const mid=(l+h)>>1;if(sorted[mid]<x)l=mid+1;else h=mid;}return l;};
 let volume=0;
 for(let i=0;i<n;i++){
  if(i>=window&&Number.isFinite(adx[i-window]))sorted.splice(lower(adx[i-window]),1);
  if(Number.isFinite(adx[i]))sorted.splice(lower(adx[i]),0,adx[i]);
  volume+=d.c[i]*d.v[i];if(i>=120)volume-=d.c[i-120]*d.v[i-120];
  if(i<59||sorted.length<minimum||volume/Math.min(i+1,120)*4<1e6)continue;
  const ix=(sorted.length-1)*p.adx/100,lo=Math.floor(ix),q=sorted[lo]+(sorted[Math.ceil(ix)]-sorted[lo])*(ix-lo);
  if(!(adx[i]>q))continue;
  r.longEntry[i]=m[i]>s[i]&&m[i-1]<=s[i-1]&&(!p.zero||m[i]>0);
  r.shortEntry[i]=m[i]<s[i]&&m[i-1]>=s[i-1]&&(!p.zero||m[i]<0);
 }
 return r;
}
function strat(c){
 return {id:c.model,params:[],signals(d,p,ta){
  const n=d.c.length, m=c.model, r=sg(n);
  if(m==='macd_adaptive_adx')return adaptiveSignals(d,p);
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

module.exports={strat, native:{id:'external_frozen',name:'Frozen external candidate',params:[],signals(d,p,ta){return strat({model:p.model}).signals(d,p,ta);}}};

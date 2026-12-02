'use strict';
const E=require('./engine.js');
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

module.exports={strat, native:{id:'external_frozen',name:'Frozen external candidate',params:[],signals(d,p,ta){return strat({model:p.model}).signals(d,p,ta);}}};

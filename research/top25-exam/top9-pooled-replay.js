'use strict';
// Research-only pooled-wallet replay. Original signals, hourly execution, no future marks.
const fs=require('fs'),path=require('path'),E=require('../../screener/engine.js'),X=require('../../screener/external-models.js');
const H=3600000,D=24*H,inv=JSON.parse(fs.readFileSync('work/inventory.json'));
const read=(p,k)=>JSON.parse(fs.readFileSync(path.join('work/native',p.replace(/[/:]/g,'_')+'__'+k+'.json')));
const data=[];
for(const [pair,cs] of Object.entries(inv.pairs)){
 const c=cs[0],meta=read(pair,'meta'),fund=read(pair,'funding'),d=read(pair,c.timeframe),h=read(pair,'1h'),iv=parseInt(c.timeframe)*H;
 if(!meta.coverage[c.timeframe]?.usable||!meta.coverage['1h']?.usable)throw Error('missing data '+pair);
 if(!fund.t.length||fund.t[0]>meta.launch+2*D||fund.t.at(-1)<meta.end-D)throw Error('fund coverage '+pair);
 for(const a of [d,h])if(a.t.some((_,i)=>![a.o[i],a.h[i],a.l[i],a.c[i],a.v[i]].every(Number.isFinite)||a.l[i]<=0||a.h[i]<Math.max(a.o[i],a.c[i])||a.l[i]>Math.min(a.o[i],a.c[i])))throw Error('invalid price '+pair);
 const base=c.strategy==='external_frozen'?X.native:E.getBuiltin(c.strategy),p=E.paramsWithDefaults(base,c.params),sg=E.normalizeSignals(base.signals(d,p,E.ta),d.c.length);
 const atr=E.ta.atr(d.h,d.l,d.c,14),f=E.prepare(h,fund.t,fund.r,'60').fundBar;
 const first=Math.ceil(Math.max(d.t[500]+iv,h.t[0],fund.t[0])/D)*D;
 if(!Number.isFinite(first)||first>=meta.end)throw Error('warmup '+pair);
 const q=meta.qty||{};
 data.push({pair,c,meta,d,h,iv,sg,atr,f,first,levMax:Math.max(...meta.tiers.map(t=>t[2])),qtyStep:+q.qtyStep||0,minQty:+q.minOrderQty||0,minNotional:+q.minNotionalValue||0});
}
if(data.length!==9)throw Error('expected all 9');
const end=Math.min(...data.map(x=>x.meta.end));
function simulate(start,lev=7,cm=1,mode='standard'){
 const fee=.00055*cm,maker=.0002*cm,slip=.0002*cm,N=data.length;
 let wallet=1000,peak=1000,dd=0,ddWorst=0,fees=0,funding=0,slippage=0,liqs=0,skip=0,cap=0,win=0,gp=0,gl=0,concurrent=0,minWallet=1000;
 const pos=new Map(),trades=[],months={},curve=[],byCoin={};
 const equity=(ts,field='c')=>{let e=wallet;for(const [x,p] of pos){let i=(ts-x.h.t[0])/H;if(i>=0&&i<x.h.t.length){const price=field==='worst'?(p.dir>0?x.h.l[i]:x.h.h[i]):x.h[field][i];e+=p.dir*p.qty*(price-p.ep);}}return e;};
 const close=(x,p,raw,why,ts,isMaker=false)=>{
   const px=why==='liq'?raw:raw*(1-(isMaker?0:p.dir*slip)),f=why==='liq'?0:p.qty*px*(isMaker?maker:fee);
   const gross=why==='liq'?-p.margin:p.dir*p.qty*(px-p.ep);
   wallet+=gross-f;fees+=f;if(!isMaker&&why!=='liq')slippage+=p.qty*Math.abs(raw-px);
   const pnl=gross-f-p.entryFee+p.fund;
   if(pnl>0){win++;gp+=pnl;}else gl-=pnl;
   if(why==='liq')liqs++;
   const row={coin:x.pair,entry:p.et,exit:ts,ep:p.ep,xp:px,margin:p.margin,notional:p.qty*p.ep,dir:p.dir,pnl,fees:p.entryFee+f,funding:p.fund,reason:why,leverage:p.lev};
   trades.push(row);let a=byCoin[x.pair]||{n:0,pnl:0,liq:0};a.n++;a.pnl+=pnl;a.liq+=why==='liq'?1:0;byCoin[x.pair]=a;pos.delete(x);
 };
 for(let t=start;t<end;t+=H){
   // Funding on the hourly open, then scheduled exits, before new positions.
   for(const [x,p] of [...pos]){
     const i=(t-x.h.t[0])/H;if(i<0||i>=x.h.t.length)throw Error('missing active hour');
     const cost=-p.dir*p.qty*x.h.o[i]*x.f[i];wallet+=cost;p.fund+=cost;funding+=cost;
     let k=(t-x.d.t[0])/x.iv-1;
     if(Number.isInteger(k)&&k>=0&&((p.dir>0?x.sg.longExit[k]:x.sg.shortExit[k])||(x.c.exits.hold>0&&(t-p.et)>=x.c.exits.hold*x.iv)))close(x,p,x.h.o[i],'signal/time',t,false);
   }
   const baseWallet=Math.max(0,wallet);
   for(const x of data){
     if(t<x.first||pos.has(x)||wallet<=0)continue;
     const k=(t-x.d.t[0])/x.iv-1,i=(t-x.h.t[0])/H;
     if(!Number.isInteger(k)||k<500||k>=x.d.t.length||!Number.isInteger(i)||i<0||i>=x.h.t.length)continue;
     const l=x.sg.longEntry[k],s=x.sg.shortEntry[k];if(!l===!s)continue;
     const dir=l?1:-1,a=x.atr[k];if(!(a>0))continue;
     const locked=[...pos.values()].reduce((z,p)=>z+p.margin,0),lv=Math.min(lev,x.levMax);
     const avail=Math.max(0,wallet-locked),target=baseWallet/N;
     let m=Math.min(target,avail/(1+lv*fee));
     const tiers=x.meta.tiers.filter(z=>z[2]>=lv),maxNotional=Math.max(...tiers.map(z=>z[0]));
     if(!Number.isFinite(maxNotional)||maxNotional<=0)throw Error('tier missing '+x.pair);
     if(m*lv>maxNotional){m=maxNotional/lv;cap++;}
     const raw=x.h.o[i],ep=raw*(1+dir*slip);
     let qty=m*lv/ep;if(x.qtyStep>0)qty=Math.floor(qty/x.qtyStep+1e-9)*x.qtyStep;
     const notional=qty*ep;
     if(!(qty>0)||qty<x.minQty||notional<x.minNotional){skip++;continue;}
     m=notional/lv;const tier=tiers.find(z=>z[0]>=notional)||tiers.at(-1),mmr=tier[1]/100,ef=notional*fee;
     wallet-=ef;fees+=ef;slippage+=qty*Math.abs(ep-raw);
     const sl=ep-dir*x.c.exits.sl*a,tp=x.c.exits.tp>0?ep+dir*x.c.exits.tp*x.c.exits.sl*a:null;
     pos.set(x,{dir,ep,qty,margin:m,lev:lv,mmr,entryFee:ef,fund:0,et:t,sl,tp,trail:x.c.exits.tr>0?ep-dir*x.c.exits.tr*a:null,hi:ep,lo:ep});
   }
   concurrent=Math.max(concurrent,pos.size);
   for(const [x,p] of [...pos]){
     const i=(t-x.h.t[0])/H,o=x.h.o[i],h=x.h.h[i],l=x.h.l[i];
     const stop=p.trail===null?p.sl:(p.dir>0?Math.max(p.sl,p.trail):Math.min(p.sl,p.trail));
     const liq=p.ep-p.dir*(p.margin-p.mmr*p.qty*p.ep)/p.qty;
     const adverse=(price,level)=>p.dir>0?price<=level:price>=level;
     const favorable=(price,level)=>p.dir>0?price>=level:price<=level;
     const bad=p.dir>0?l:h,good=p.dir>0?h:l;
     if(adverse(o,liq)){close(x,p,o,'liq',t);continue;}
     if(adverse(o,stop)){close(x,p,o,'stop',t);continue;}
     if(p.tp!==null&&favorable(o,p.tp)){close(x,p,o,'tp',t,true);continue;}
     // Worst case when both stop and target touched; liquidation first if closer than stop.
     if((p.dir>0?liq>=stop:liq<=stop)&&adverse(bad,liq)){close(x,p,liq,'liq',t+H);continue;}
     if(adverse(bad,stop)){close(x,p,stop,'stop',t+H);continue;}
     if(adverse(bad,liq)){close(x,p,liq,'liq',t+H);continue;}
     if(p.tp!==null&&favorable(good,p.tp)){close(x,p,p.tp,'tp',t+H,true);continue;}
     p.hi=Math.max(p.hi,h);p.lo=Math.min(p.lo,l);
     // Trail only advances after a complete strategy candle, not from future high/low.
     const k=(t+H-x.d.t[0])/x.iv-1;
     if(p.trail!==null&&Number.isInteger(k)&&k>=0&&Number.isFinite(x.atr[k])){
       const next=p.dir>0?p.hi-x.c.exits.tr*x.atr[k]:p.lo+x.c.exits.tr*x.atr[k];
       p.trail=p.dir>0?Math.max(p.trail,next):Math.min(p.trail,next);
     }
   }
   const e=equity(t),worst=equity(t,'worst');
   ddWorst=Math.max(ddWorst,peak>0?1-worst/peak:1);
   peak=Math.max(peak,e);dd=Math.max(dd,peak>0?1-e/peak:1);minWallet=Math.min(minWallet,wallet);
   if((t+H)%D===0){curve.push([t+H,e]);months[new Date(t+H-1).toISOString().slice(0,7)]=e;}
 }
 for(const [x,p] of [...pos])close(x,p,x.h.c.at(-1),'end',end,false);
 peak=Math.max(peak,wallet);dd=Math.max(dd,1-wallet/peak);
 const years=(end-start)/D/365,ret={mode,leverage:lev,costMultiplier:cm,start:new Date(start).toISOString(),end:new Date(end).toISOString(),capital:wallet,netPct:(wallet/1000-1)*100,cagr:wallet>0?(Math.pow(wallet/1000,1/years)-1)*100:-100,dd:100*dd,ddWorst:100*Math.max(ddWorst,dd),peak,fees,funding,slippage,liqs,skipped:skip,notionalCaps:cap,minWallet,n:trades.length,tpm:trades.length/((end-start)/D/30.44),pf:gl?gp/gl:null,winPct:trades.length?100*win/trades.length:0,maxConcurrent:concurrent,byCoin,months,curve,trades};
 return ret;
}
const first=Math.min(...data.map(x=>x.first)),common=Math.max(...data.map(x=>x.first));
const rows=[simulate(first,7,1,'staggered'),simulate(common,7,1,'common'),simulate(first,7,2,'staggered stress2'),simulate(first,1,1,'staggered 1x')];
fs.mkdirSync('work/final',{recursive:true});fs.writeFileSync('work/final/portfolio.json',JSON.stringify({sources:data.map(x=>({pair:x.pair,id:x.c.id,first:new Date(x.first).toISOString(),launch:new Date(x.meta.launch).toISOString(),coverage:x.meta.coverage,levMax:x.levMax})),rows}));
for(const a of rows){let {curve,trades,months,...b}=a;console.log('PORTFOLIO',JSON.stringify(b));console.log('YEARS',a.mode,JSON.stringify(Object.fromEntries(Object.entries(months).filter(([k])=>k.endsWith('-12')).concat(Object.entries(months).slice(-1)))));}

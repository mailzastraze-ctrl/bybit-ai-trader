"""Independent portfolio scenario on shared SELECTION dates. Isolated margin approximation."""
import math, json
import numpy as np
import pandas as pd
from engine import VERSION, Research, matches, dbopen, api, interval_ms
from auxiliary import series
from numba import njit

@njit(cache=True,nogil=True)
def trades_leveraged(a,mark,X,Q,atr,funding,c,start,end,cost,L,mmr):
    out=[];side=c[0];horizon=c[11];i=max(start,200)
    while i+1<end:
        if not matches(X,Q,c,i) or (c[15] and matches(X,Q,c,i-1)) or not np.isfinite(atr[i]) or atr[i]<=0:
            i+=1;continue
        e=i+1;z=e+horizon-1
        if z>=end:break
        entry=a[e,0];st=entry-side*atr[i]*c[12]/100.;tp=entry+side*atr[i]*c[13]/100.;trail=atr[i]*c[14]/100.;best=entry;carry=0.;path=[];liq=0
        for j in range(e,z+1):
            op,hi,lo,cl=a[j,0],a[j,1],a[j,2],a[j,3]; carry+=side*funding[j]*op/entry
            adverse=mark[j,2] if side==1 else mark[j,1]
            markopen=mark[j,0]; trade_adverse=lo if side==1 else hi
            # Approximate relative timing using synchronous linear adverse paths.
            # If mark and trade diverge, the actual intrabar ordering is unknowable.
            opening_margin=1/L+side*(markopen/entry-1)-cost*(1+markopen/entry)-carry-mmr*markopen/entry
            adverse_margin=1/L+side*(adverse/entry-1)-cost*(1+adverse/entry)-carry-mmr*adverse/entry
            opening_exit=(side==1 and (op<=st or op>=tp)) or (side==-1 and (op>=st or op<=tp))
            hit_stop=(side==1 and lo<=st) or (side==-1 and hi>=st)
            stop_fraction=abs((st-op)/(trade_adverse-op)) if hit_stop and not opening_exit and trade_adverse!=op else 1.
            liq_fraction=opening_margin/(opening_margin-adverse_margin) if opening_margin>0 and adverse_margin<=0 else 2.
            px=cl;exitnow=False
            if opening_margin<=0 or (not opening_exit and adverse_margin<=0 and (not hit_stop or liq_fraction<=stop_fraction)):liq=1;exitnow=True
            elif side==1:
                if op<=st:px=op;exitnow=True
                elif op>=tp:px=tp;exitnow=True
                elif lo<=st:px=st;exitnow=True
                elif hi>=tp:px=tp;exitnow=True
                else:
                    best=max(best,hi)
                    if trail>0:st=max(st,best-trail)
            else:
                if op>=st:px=op;exitnow=True
                elif op<=tp:px=tp;exitnow=True
                elif hi>=st:px=st;exitnow=True
                elif lo<=tp:px=tp;exitnow=True
                else:
                    best=min(best,lo)
                    if trail>0:st=min(st,best+trail)
            exitnow=exitnow or j==z
            val=px if exitnow else mark[j,3]
            ret=max(-1.,L*(side*(val/entry-1)-cost*(1+val/entry)-carry))
            if liq:ret=-1.
            path.append(ret)
            if exitnow:break
        out.append((e,j,liq,np.array(path)));i=j+1
    return out

def aggregate(events,n,capital):
    # time, type (0 update/exit; 1 entry), strategy, trade ID, value, liquidation, exit
    events.sort(key=lambda x:(x[0],x[1],x[2]));cash=capital;positions={};curve=[capital];times=[events[0][0]-1 if events else 0];closed=[];liqs=0;skipped=0;per=[[] for _ in range(n)]
    for tm,group in __import__('itertools').groupby(events,key=lambda x:x[0]):
        g=list(group)
        for _,kind,s,k,val,liq,exitnow in g:
            if kind!=0 or k not in positions:continue
            allocation,_=positions[k];eq=allocation*(1+val)
            if exitnow:
                cash+=eq;del positions[k];closed.append(eq-allocation);per[s].append((tm,eq-allocation));liqs+=liq
            else:positions[k]=(allocation,eq)
        equity=cash+sum(x[1] for x in positions.values());unit=equity/n
        for _,kind,s,k,val,liq,exitnow in g:
            if kind!=1:continue
            allocation=min(cash,unit)
            if allocation<=1e-10:skipped+=1;continue
            cash-=allocation;positions[k]=(allocation,allocation*(1+val))
        curve.append(cash+sum(x[1] for x in positions.values()));times.append(tm)
    eq=np.array(curve);peak=np.maximum.accumulate(eq);dd=float(np.max(1-eq/np.maximum(peak,1e-12)));win=sum(max(x,0) for x in closed);loss=sum(max(-x,0) for x in closed)
    days=pd.to_datetime(times,unit='ms',utc=True).floor('D'); frame=pd.DataFrame(index=pd.date_range(days.min(),days.max(),freq='D')) if events else pd.DataFrame()
    for i,p in enumerate(per):
        if p:
            d=pd.DataFrame(p,columns=['t','p']);d['t']=pd.to_datetime(d.t,unit='ms',utc=True).dt.floor('D');frame[str(i)]=d.groupby('t').p.sum().reindex(frame.index,fill_value=0)
        elif len(frame):frame[str(i)]=0.
    corr=[[float(x) if np.isfinite(x) else None for x in row] for row in frame.corr().to_numpy()] if len(frame) else []
    return {'final':float(eq[-1]),'dd':dd,'trades':len(closed),'liquidations':liqs,'skipped_no_cash':skipped,'pf':float(win/max(loss,1e-12)),'times':times,'equity':eq.tolist(),'daily_realized_pnl_correlation':corr}

def run_portfolio(packets,cfg,leverages,capital,mmr,stop,log):
    if not packets:raise ValueError('Нет стратегий')
    if len(packets)!=len(leverages) or not all(math.isfinite(x) and 1<=x<=15 for x in leverages) or not math.isfinite(capital) or capital<=0 or not 0<mmr<.05:raise ValueError('Некорректные параметры портфеля')
    if any(p.get('engine_version') not in ('5.1.0', VERSION) for p in packets):raise ValueError('Стратегии требуют повторной проверки в текущей версии')
    start=max(pd.Timestamp(p['history']['selection_start']).value//1000000 for p in packets);end=min(pd.Timestamp(p['history']['holdout_start']).value//1000000 for p in packets)
    if end<=start:raise ValueError('Нет общего периода отбора')
    events=[];key=0
    for s,(p,L) in enumerate(zip(packets,leverages)):
        if stop.is_set():raise InterruptedError('Остановлено')
        r=Research(p['symbol'],p['interval'],*cfg,stop,log)
        try:
            if r.digest!=p['snapshot']:raise ValueError('Снимок изменён: '+p['symbol'])
            step=interval_ms(r.iv);db=dbopen(r.folder/'market.sqlite')
            try:
                def get(k):return int(db.execute('SELECT v FROM meta WHERE k=?',(k,)).fetchone()[0])
                raw=series(db,'mark',r.symbol,r.iv,get('launch'),get('cutoff'),stop,log,api,step)
            finally:db.close()
            mark=raw.set_index('t').reindex(r.t)[['o','h','l','c']].to_numpy(float)
            a=int(np.searchsorted(r.t,start));b=int(np.searchsorted(r.t,end-step,side='right'))
            if not np.isfinite(mark[a:b]).all() or (mark[a:b]<=0).any():raise ValueError('Неполная mark-price история '+p['symbol']+'; тест остановлен')
            c=np.array(p['configuration'],np.int64);tr=trades_leveraged(r.a,mark,r.X,r.Q,r.atr,r.funding,c,a,b,r.cost,L,mmr)
            for e,j,liq,path in tr:
                key+=1;events.append((int(r.t[e]),1,s,key,-L*r.cost,0,False))
                for off,val in enumerate(path):
                    last=off==len(path)-1;events.append((int(r.t[e+off]+step),0,s,key,float(val),int(liq) if last else 0,last))
            log(f'{p["symbol"]} {p["interval"]} x{L}: {len(tr)} сделок на общем периоде')
        finally:r.close()
    if not events:raise ValueError('Нет сделок на общем периоде')
    result=aggregate(events,len(packets),capital);result.update({'start':int(start),'end':int(end),'capital':capital,'mmr':mmr,'strategies':[{'id':p['id'],'symbol':p['symbol'],'interval':p['interval'],'leverage':L} for p,L in zip(packets,leverages)],'status':'SELECTION_SCENARIO_NOT_OOS','model':'Shared cash, equal target margin at entry, isolated liquidation approximation, mark close equity, no historical risk tiers. Correlation of daily realized PnL.'});return result

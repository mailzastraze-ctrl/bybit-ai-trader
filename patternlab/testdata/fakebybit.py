import numpy as np
H=3600000; D=24*H
class Fake:
    def __init__(self, end):
        self.end=end; self.calls=0; self.series={}
        self.launch={'SYMUSDT': end-420*D, 'BTCUSDT': end-500*D}
        for s in self.launch:
            rng=np.random.default_rng(len(s))
            n=int((end-self.launch[s])//(30*60000))+10
            t=self.launch[s]//(30*60000)*(30*60000)+np.arange(n)*30*60000
            c=np.round(np.cumprod(1+rng.normal(0,.006,n))*(50 if s=='SYMUSDT' else 30000),4)
            o=np.r_[c[0],c[:-1]]; h=np.round(np.maximum(o,c)*(1+abs(rng.normal(0,.002,n))),4); l=np.round(np.minimum(o,c)*(1-abs(rng.normal(0,.002,n))),4)
            v=np.round(rng.uniform(100,200,n),2)
            self.series[s]=(t,o,h,l,c,v)
    def kl(self,s,iv,a,b):
        st=int(iv)*60000; t,o,h,l,c,v=self.series[s]; m=int(iv)//30
        out=[]
        for k in range(a//st*st,b+1,st):
            if k<self.launch[s] or k+st>self.end: continue
            i=np.searchsorted(t,k); j=i+m
            if j>len(t): continue
            out.append([str(k),str(o[i]),str(h[i:j].max()),str(l[i:j].min()),str(c[j-1]),str(round(v[i:j].sum(),2)),"0"])
        return out[::-1]
    def __call__(self, path, p):
        self.calls+=1
        s=p.get('symbol')
        if path.endswith('instruments-info'): return {'list':[{'symbol':s,'contractType':'LinearPerpetual','settleCoin':'USDT','launchTime':str(self.launch[s])}]}
        if path.endswith('/kline'): return {'list':self.kl(s,p['interval'],int(p['start']),int(p['end']))[:1000]}
        if path.endswith('funding/history'):
            e=int(p['endTime']); ts=[t for t in range(self.launch[s]//(8*H)*(8*H), min(e,self.end)+1, 8*H) if t>=self.launch[s]][::-1][:200]
            return {'list':[{'fundingRateTimestamp':str(t),'fundingRate':'0.0001'} for t in ts]}
        if path.endswith('open-interest'):
            st={'1h':H,'30min':H//2}[p['intervalTime']]; a=int(p['startTime']); b=int(p['endTime'])
            ts=[t for t in range(a//st*st,b+1,st) if self.launch[s]+5*D<=t<=self.end][::-1][:200]
            return {'list':[{'timestamp':str(t),'openInterest':str(1000+(t//st)%97)} for t in ts]}
        raise ValueError(path)

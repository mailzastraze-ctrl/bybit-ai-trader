"""Sample-based search diagnostics; never treats selected candidates as independent tests."""
import json, math, sqlite3
import numpy as np
from scipy.stats import norm
from research_stats import dsr,pbo,max_bootstrap
from settings import MODES, slippage_atr_mult, liq_threshold

def total_trials(r):
    from gate import trial_report
    return trial_report(r)['trial_count_global_conservative']

def returns(r,key):
    from engine import simulate
    c=np.array(list(map(int,key.split(','))),np.int64)
    _,tr=simulate(r.a,r.X,r.Q,r.atr,r.funding,c,r.train,r.lock,r.cost,True,slippage_atr_mult,liq_threshold)
    # Closed-trade log returns by UTC day, including inactive days. Not mark-to-market Sharpe.
    days=r.t//86400000;lo=days[r.train];hi=days[r.lock-1];x=np.zeros(int(hi-lo+1))
    if len(tr):np.add.at(x,days[tr[:,1].astype(int)]-lo,np.log1p(np.maximum(tr[:,2],-.999999)))
    return x

def audit(r,key,mode='Balanced'):
    count,blocks,reps=MODES[mode];N=total_trials(r)
    # Uniform random SQLite sample of all hypotheses, including rejects. Full simulation only for this cohort.
    rng=np.random.default_rng(2026);keys=[key];n=r.total
    if n>0:
        # Append-only tested table; sample by rowid. Gaps (legacy deletes) are skipped.
        maxid=r.db.execute('SELECT max(rowid) FROM tested').fetchone()[0] or 0
        if maxid>0:
            take=min(count, maxid)
            # Prefer contiguous 1..maxid when small; for large tables sample 0..maxid-1 then shift.
            if maxid<=100000:
                pool=np.arange(1, maxid+1)
                ids=rng.choice(pool, size=take, replace=False)
            else:
                ids=rng.choice(maxid, size=take, replace=False)+1
            for i in ids:
                row=r.db.execute('SELECT k FROM tested WHERE rowid=?',(int(i),)).fetchone()
                if row and row[0] not in keys:keys.append(row[0])
    x=np.column_stack([returns(r,k) for k in keys]);valid=np.std(x,axis=0)>1e-15
    result={'mode':mode,'trial_count_global_conservative':N,'sampled':len(keys),'nonconstant':int(valid.sum()),'days':len(x),'DSR':None,'PBO_sample':None,'p_bootstrap_family':None,'p_bonferroni_HAC_approx':None,'status':'INSUFFICIENT','limitations':'Closed-trade daily log returns, not mark-to-market. DSR approximates independent null maxima using sampled Sharpe dispersion. PBO/bootstrap cover sampled fixed rules, not full adaptive search. No claim of independent evidence.'}
    if len(x)<30 or valid.sum()<2 or not valid[0]:return result
    X=x[:,valid];sr,d,threshold=dsr(X,max(N,X.shape[1]));result.update(DSR=float(d[0]) if np.isfinite(d[0]) else None,sharpe_daily=float(sr[0]),expected_max_sharpe=float(threshold))
    # Newey-West long-run variance of the mean, normal approximation; conservative global Bonferroni.
    y=X[:,0];z=y-y.mean();T=len(y);lag=min(T-1,max(1,int(4*(T/100)**(2/9))));v=np.dot(z,z)/T
    for j in range(1,lag+1):v+=2*(1-j/(lag+1))*np.dot(z[j:],z[:-j])/T
    if v>0:result['p_bonferroni_HAC_approx']=float(min(1.,N*norm.sf(y.mean()*np.sqrt(T/v))))
    if blocks and len(X)>=blocks*5:
        result['PBO_sample'],result['CSCV_splits']=pbo(X,blocks)
    if reps:result['p_bootstrap_family']=float(max_bootstrap(X,reps,min(7,len(X)),seed=42)[0])
    if mode=='Full cohort':
        result.update(full_cohort_pbo(r,blocks))
        result['limitations']+=' Full-cohort PBO covers all saved fixed rule configurations in this database, not the entire adaptive discovery process or other databases.'
    result['status']='DIAGNOSTIC_ONLY'
    return result

def full_cohort_pbo(r,blocks=8):
    """Explicit, potentially slow full rerun, only on the pre-holdout selection window."""
    import tempfile
    from research_stats import pbo_block_moments
    count=r.total;days=int(r.t[r.lock-1]//86400000-r.t[r.train]//86400000+1);k=days//blocks
    if count<2 or k<5:return {'PBO_full':None,'full_cohort_nonconstant':0,'full_cohort_examined':0}
    n=0;done=0
    with tempfile.TemporaryDirectory(prefix='pbo_',dir=r.folder) as d:
        from pathlib import Path
        # At 1m trials, 8 blocks: 128 MB for both float64 moment arrays.
        s=np.memmap(Path(d)/'sum.bin',mode='w+',dtype=np.float64,shape=(count,blocks));w=np.memmap(Path(d)/'square.bin',mode='w+',dtype=np.float64,shape=(count,blocks))
        try:
            for key, in r.db.execute('SELECT k FROM tested ORDER BY rowid'):
                if r.stop.is_set():raise InterruptedError('Статистический экзамен остановлен')
                x=returns(r,key);done+=1
                if np.std(x)>1e-15:
                    y=x[days%blocks:].reshape(blocks,k);s[n]=y.sum(1);w[n]=(y*y).sum(1);n+=1
                if done%1000==0:r.log(f'PBO full: {done:,}/{count:,}')
            if n<2:return {'PBO_full':None,'full_cohort_nonconstant':n,'full_cohort_examined':done}
            p,split=pbo_block_moments(s[:n],w[:n],k)
            return {'PBO_full':p,'PBO_full_splits':split,'full_cohort_nonconstant':n,'full_cohort_examined':done}
        finally:
            s.flush();w.flush();del s,w

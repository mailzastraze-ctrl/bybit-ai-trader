"""Checkpoint-based selection gate. Never accesses the reserved holdout.
PASS means selection diagnostics passed, not independent evidence.
"""
import json, math, sqlite3
from collections import defaultdict
import numpy as np
from scipy.stats import norm
from research_stats import dsr, pbo, max_bootstrap

POLICY='gate-1'
MODES={'Fast':(64,6,199,20), 'Full':(256,10,999,50)}
EPOCH=4096

def trial_report(r):
    """Deduplicate migrated keys within explicit migration lineage only.
    Unrelated databases/cost settings are separate hypotheses. Missing historical
    metadata cannot be reconstructed. No assumed independence discount.
    """
    paths=sorted(r.folder.parent.glob('*/research_*.sqlite'))
    parent={p:p for p in paths}
    def root(p):
        while parent[p]!=p:p=parent[p]
        return p
    for p in paths:
        with sqlite3.connect(p,timeout=30) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
                row=db.execute("SELECT v FROM meta WHERE k='legacy_import'").fetchone()
                if row:
                    old=p.parent/row[0]
                    if old in parent:parent[root(p)]=root(old)
    groups=defaultdict(list)
    for p in paths:groups[root(p)].append(p)
    raw=unique=extra=0
    expr="CASE WHEN json_type(metrics,'$.robustness')='object' THEN COALESCE(json_extract(metrics,'$.robustness.parameter_variants'),0)+COALESCE(json_array_length(metrics,'$.robustness.walk_forward_recalibrated'),0)+2 ELSE 0 END"
    for group in groups.values():
        # SQLite temporary B-tree only for overlapping migrated databases.
        if len(group)==1:
            with sqlite3.connect(group[0],timeout=30) as db:
                n,e=db.execute(f'SELECT count(*),coalesce(sum({expr}),0) FROM tested').fetchone();raw+=n;unique+=n;extra+=e
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
                    v=db.execute("SELECT v FROM meta WHERE k='extra_checks'").fetchone()
                    if v:extra+=max(0,int(v[0])-e)
            continue
        with sqlite3.connect('') as temp:
            temp.execute('CREATE TABLE u(k TEXT PRIMARY KEY,e INTEGER) WITHOUT ROWID');historical=0
            for p in group:
                with sqlite3.connect(p,timeout=30) as db:
                    raw+=db.execute('SELECT count(*) FROM tested').fetchone()[0]
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
                        v=db.execute("SELECT v FROM meta WHERE k='extra_checks'").fetchone()
                        if v:historical=max(historical,int(v[0]))
                    temp.executemany('INSERT INTO u VALUES (?,?) ON CONFLICT(k) DO UPDATE SET e=max(e,excluded.e)',db.execute(f'SELECT k,{expr} FROM tested'))
            n,e=temp.execute('SELECT count(*),coalesce(sum(e),0) FROM u').fetchone();unique+=n;extra+=max(e,historical)
    gp=0
    for pattern in ('*/features_v4a_*/manifest.json','*/features_gp2_*/manifest.json'):
        for p in r.folder.parent.glob(pattern):
            m=json.loads(p.read_text(encoding='utf-8'));gp+=sum(max(1,int(v.get('trials',1))) for v in m['ledger'])
    return dict(raw_rule_rows=raw,unique_rule_trials=unique,migration_duplicates=raw-unique,extra_checks=extra,gp_trials=gp,trial_count_global_conservative=max(2,unique+extra+gp,r.total),effective_trial_count=None,limitations='Recorded hypotheses only; unknown historical attempts not recoverable. No independence discount; global recorded count is used as conservative multiplicity input, not a proven effective count.')

def hac_p(y,N):
    z=y-y.mean();n=len(y);lag=min(n-1,max(1,int(4*(n/100)**(2/9))));v=np.dot(z,z)/n
    for j in range(1,lag+1):v+=2*(1-j/(lag+1))*np.dot(z[j:],z[:-j])/n
    return float(min(1,N*norm.sf(y.mean()*np.sqrt(n/v)))) if v>0 else None

def evaluate_matrix(x,report,mode):
    _,blocks,reps,_=MODES[mode];N=report['trial_count_global_conservative'];out=dict(DSR=None,PBO=None,p_bootstrap=None,p_global_HAC=None,status='INSUFFICIENT')
    if len(x)<max(60,blocks*5) or x.shape[1]<2 or not np.isfinite(x).all() or np.std(x[:,0])<=1e-15:return out
    x=x[:,np.std(x,axis=0)>1e-15]
    if x.shape[1]<min(12, max(2,report['unique_rule_trials'])):return out
    _,d,_=dsr(x,max(N,x.shape[1]));out.update(DSR=float(d[0]) if np.isfinite(d[0]) else None,PBO=pbo(x,blocks)[0],p_bootstrap=float(max_bootstrap(x,reps,min(7,len(x)))[0]),p_global_HAC=hac_p(x[:,0],N),cohort_nonconstant=x.shape[1],days=len(x))
    if any(out[k] is None for k in ('DSR','PBO','p_bootstrap','p_global_HAC')):return out
    out['status']='PASS' if out['DSR']>=.95 and out['PBO']<=.20 and out['p_bootstrap']<=.05 and out['p_global_HAC']<=.05 else 'FAIL'
    return out

def checkpoint(r,force=False):
    mode=r.gate_mode
    if mode=='Off' or r.stop.is_set():return False
    count,_,_,cap=MODES[mode];epoch=r.total
    row=r.db.execute('SELECT trials FROM gate_epochs WHERE mode=? AND policy=?',(mode,POLICY)).fetchone()
    if row and not getattr(r,'gate_error',None) and (epoch==row[0] or (not force and epoch-row[0]<EPOCH)):return True
    candidates=r.db.execute('SELECT k FROM tested WHERE rank IS NOT NULL ORDER BY rank DESC,k LIMIT ?',(cap,)).fetchall()
    if not candidates:return True
    report=trial_report(r);rng=np.random.default_rng(2026);maxid=r.db.execute('SELECT max(rowid) FROM tested').fetchone()[0] or 0
    # Uniform rowid sample; sample includes rejects; no ORDER BY RANDOM scan.
    ids=rng.choice(maxid,size=min(count,maxid),replace=False)+1
    keys=[row[0] for i in ids if (row:=r.db.execute('SELECT k FROM tested WHERE rowid=?',(int(i),)).fetchone())]
    from audit import returns
    cache={}
    def get(k):
        if k not in cache:cache[k]=returns(r,k)
        return cache[k]
    for k in keys:
        if r.stop.is_set():return
        get(k)
    # Joint family: sampled rejects + all finalists, shared max-bootstrap and PBO.
    # One simulation per unique rule and one matrix computation per checkpoint.
    finalist_keys=[k for (k,) in candidates]
    all_keys=list(dict.fromkeys(keys+finalist_keys))
    for k in finalist_keys:
        if r.stop.is_set():return
        get(k)
    X=np.column_stack([cache[k] for k in all_keys]);valid=np.std(X,axis=0)>1e-15
    idx={k:i for i,k in enumerate(np.array(all_keys)[valid])};Z=X[:,valid]
    _,blocks,reps,_=MODES[mode];N=report['trial_count_global_conservative'];common=None
    reference=Z[:,[idx[k] for k in keys if k in idx]]
    if len(Z)>=max(60,blocks*5) and reference.shape[1]>=min(12,max(2,report['unique_rule_trials'])) and Z.shape[1]>=2:
        from research_stats import sharpe
        sr,d,_=dsr(Z,max(N,Z.shape[1]),reference=sharpe(reference));p,ns=pbo(Z,blocks)
        boot=max_bootstrap(Z,reps,min(7,len(Z)))
        # Descriptive effective dimensionality, never used to discount global N.
        corr=np.corrcoef(reference,rowvar=False);effective_rank=float(reference.shape[1]**2/np.sum(corr*corr))
        common=(d,p,boot,ns,effective_rank)
    rows=[]
    for k in finalist_keys:
        if r.stop.is_set():return
        v=dict(DSR=None,PBO=None,p_bootstrap=None,p_global_HAC=None,status='INSUFFICIENT')
        if common is not None and k in idx:
            d,p,boot,ns,eff=common;i=idx[k];y=Z[:,i]
            v.update(DSR=float(d[i]) if np.isfinite(d[i]) else None,PBO=p,p_bootstrap=float(boot[i]),p_global_HAC=hac_p(y,N),CSCV_splits=ns,sample_effective_rank=eff)
            if all(v[j] is not None for j in ('DSR','PBO','p_bootstrap','p_global_HAC')):
                v['status']='PASS' if v['DSR']>=.95 and p<=.20 and v['p_bootstrap']<=.05 and v['p_global_HAC']<=.05 else 'FAIL'
        v.update(report,mode=mode,policy=POLICY,checkpoint_trials=epoch,sampled=len(keys),cohort_nonconstant=int(valid.sum()),days=len(X),limitations=report['limitations']+' Joint sampled fixed-rule cohort including finalists, adaptive selection window; daily closed-trade log returns. HAC/DSR approximations; no independent evidence. Full mode is larger sampled cohort, not exhaustive.')
        rows.append((k,mode,POLICY,epoch,v['status'],json.dumps(v,allow_nan=False)))
    with r.db:
        r.db.executemany('INSERT OR REPLACE INTO gate_results VALUES (?,?,?,?,?,?)',rows)
        r.db.execute('INSERT OR REPLACE INTO gate_epochs VALUES (?,?,?)',(mode,POLICY,epoch))
    r.log(f'Statistical gate {mode}: {sum(v[4]=="PASS" for v in rows)}/{len(rows)} PASS; recorded trials {report["trial_count_global_conservative"]:,}')
    return True

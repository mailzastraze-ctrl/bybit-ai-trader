"""Economic-first discovery on immutable pre-holdout market data."""
import json, math, time
import numpy as np
from numba import njit, prange
from engine import simulate, score, bootstrap, direction_screen, config_key
from search_space import Explorer, seeds, tail_seeds
from settings import slippage_atr_mult as ATR_SLIP, liq_threshold as LIQ_THRESHOLD

BATCH = 128
REPLAY = 64

@njit(cache=True, nogil=True)
def directional_baselines(a, horizons, bounds, cost):
    table = np.zeros((4, int(horizons.max()) + 1, 2))
    for i in range(4):
        start, end = max(bounds[i], 200), bounds[i+1]
        for h in horizons:
            n = max(0, end - start - h)
            long_wins, short_wins = 0, 0
            for j in range(start, end - h):
                change = a[j+h, 3] / a[j+1, 0] - 1.
                long_wins += change - 2*cost > 0
                short_wins += -change - 2*cost > 0
            table[i, h, 0] = short_wins / max(1, n)
            table[i, h, 1] = long_wins / max(1, n)
    return table


@njit(cache=True, nogil=True, parallel=True)
def simulate_batch(a, X, Q, atr, funding, C, bounds, cost, slippage_atr_mult, liq_threshold, baseline):
    """Use the same fill simulator for every block with a shared unconditional baseline."""
    out = np.zeros((len(C), 4, 11), np.float64)
    for i in prange(len(C)):
        h, side_index = C[i, 11], (C[i, 0] + 1) // 2
        for k in range(4):
            m, _ = simulate(a, X, Q, atr, funding, C[i], bounds[k], bounds[k+1], cost, False,
                            slippage_atr_mult, liq_threshold, baseline[k, h, side_index])
            out[i, k] = m
    return out


def evaluate_all(a, X, Q, atr, funding, C, bounds, cost, slippage_atr_mult=None, liq_threshold=LIQ_THRESHOLD):
    horizons = np.unique(C[:, 11])
    table = directional_baselines(a, horizons, bounds, cost)
    return simulate_batch(a, X, Q, atr, funding, C, bounds, cost, slippage_atr_mult, liq_threshold, table)


def assess(m, months, minfreq, minpf):
    """Comparable research ranking, NOT a statistical p-value or holdout result."""
    v=m[1:]; count=float(v[:,0].sum()); duration=sum(months[1:]); freq=count/duration
    if not count: return None
    pf=float(v[:,2].min()); dd=float(v[:,4].max()); growth=float(v[:,5].sum()); event_n=float(v[:,8].sum())
    dr=float(v[:,9].sum()/max(event_n,1)); base=float(np.average(v[:,10],weights=np.maximum(v[:,8],1)))
    trainfreq=float(m[0,0]/months[0]); wr=float(v[:,1].sum()/count)
    reasons=[]
    if min(v[:,0])<8:reasons.append('Мало сделок в блоках')
    if freq<minfreq or trainfreq<minfreq:reasons.append('Частота ниже цели')
    if pf<minpf or m[0,2]<minpf:reasons.append('PF ниже цели')
    if min(v[:,3])<=0 or m[0,3]<=0:reasons.append('Убыточный блок')
    if dd>.35 or m[0,4]>.5:reasons.append('Высокая просадка')
    if m[:,6].sum()>0:reasons.append('Потеря капитала')
    target=not reasons
    # Shrink each block's PF towards 1 when evidence is sparse. Sample size and
    # frequency affect ranking even when a rare rule has no recorded losses.
    counts = v[:, 0]
    shrink = counts / (counts + 24.)
    log_pf = np.log(np.clip(v[:, 2], .12, 3.0)) * shrink
    block_growth = np.clip(v[:, 5] / np.asarray(months[1:]), -.65, .40)
    frequency = min(freq, trainfreq)
    ratio = frequency / minfreq
    activity = 1.6 * (min(ratio, 1.) - 1.) + .38 * math.log1p(min(ratio, 3.))
    # A higher frequency cannot compensate for negative compounded selection
    # returns. The separate activity cohort still helps evolve those entries.
    economic_penalty = 3.8 * (growth <= 0) + .9 * (m[0, 5] <= 0) + .7 * np.mean(v[:, 5] <= 0)
    rank = (1.6 * float(log_pf.min()) + .7 * float(log_pf.mean()) +
            1.6 * float(block_growth.min()) + .4 * float(block_growth.mean()) +
            activity - economic_penalty - 2.4 * dd -
            1.3 * float(np.mean(counts < 8)) - 2. * float(np.any(m[:, 6] > 0)))
    if not math.isfinite(rank):return None
    return float(rank),int(target),{'blocks':m.tolist(),'summary':[freq,wr,pf,dd,growth,count,dr,base,event_n],
        'research_reasons':reasons,'train_frequency':trainfreq,'train_pf':float(m[0,2])}

def init(r):
    r.db.executescript('''CREATE TABLE IF NOT EXISTS discovery_v5(k TEXT PRIMARY KEY,score REAL,tier INTEGER,metrics TEXT);
    CREATE INDEX IF NOT EXISTS discovery_v5_rank ON discovery_v5(tier DESC,score DESC);
    CREATE TABLE IF NOT EXISTS research_rank_v6(k TEXT PRIMARY KEY, tier INTEGER, score REAL);
    CREATE INDEX IF NOT EXISTS research_rank_v6_order ON research_rank_v6(tier DESC,score DESC);
    CREATE TABLE IF NOT EXISTS activity_v6(k TEXT PRIMARY KEY, score REAL);
    CREATE INDEX IF NOT EXISTS activity_v6_order ON activity_v6(score DESC);''')
    if not r.db.execute("SELECT 1 FROM meta WHERE k='v6_archive_end'").fetchone():
        end = r.db.execute("SELECT coalesce(max(rowid),0) FROM discovery_v5").fetchone()[0]
        r.db.execute("INSERT OR IGNORE INTO meta VALUES ('v6_archive_end', ?)", (str(end),))
        r.db.commit()
    if not r.db.execute("SELECT 1 FROM meta WHERE k='v5_replay_end'").fetchone():
        end=r.db.execute('SELECT coalesce(max(rowid),0) FROM tested').fetchone()[0]
        r.db.executemany('INSERT OR IGNORE INTO meta VALUES (?,?)',[('v5_replay_end',str(end)),('v5_replay_cursor','0')]);r.db.commit()

def meta(r,key,default=0):
    row=r.db.execute('SELECT v FROM meta WHERE k=?',(key,)).fetchone();return int(row[0]) if row else default

def counts(r):
    init(r)
    return {'replayed_cursor':meta(r,'v5_replay_cursor'),'replay_end':meta(r,'v5_replay_end'),
            'simulated':meta(r,'v5_simulated'),'strict':meta(r,'v5_strict',-1)}

def strict_payload(r,k,c,m,payload):
    """Two explicit qualification policies. Legacy stays unchanged; economic-first
    requires stronger execution stress/robustness instead of fixed-horizon accuracy.
    Both feed the same multiplicity-aware statistical gate and sealed holdout.
    """
    legacy=score(m,r.months,r.minfreq,r.minpf)
    if m[0,2]<r.minpf or m[0,3]<=0 or m[0,4]>.5 or m[0,6]>0:return None,payload
    legacy=legacy if legacy and direction_screen(r.a,r.X,r.Q,c,int(r.bounds[0]),int(r.bounds[1]),r.cost) else None
    candidate=assess(m,r.months,r.minfreq,r.minpf)
    economic=bool(candidate and candidate[1] and m[1:,0].sum()>=40 and m[1:,4].max()<=.30)
    if not legacy and not economic:return None,payload
    full,tr=simulate(r.a,r.X,r.Q,r.atr,r.funding,c,r.train,r.lock,r.cost,True,ATR_SLIP,LIQ_THRESHOLD)
    stress,_=simulate(r.a,r.X,r.Q,r.atr,r.funding,c,r.train,r.lock,r.cost*2,False,2*ATR_SLIP,LIQ_THRESHOLD)
    robust=r.robustness(k);ci=bootstrap(tr,r.t,r.iv,start=r.train,end=r.lock)
    payload.update(continuous_selection=full.tolist(),stress_2x=stress.tolist(),robustness=robust,bootstrap=ci)
    common=bool(full[6]==0 and full[2]>=r.minpf and stress[6]==0 and stress[3]>0 and ci and ci['lower_mean_block']>0)
    wf=robust['walk_forward_recalibrated'];fraction=robust['parameter_pass_fraction']
    if legacy and common and full[4]<=.35 and stress[2]>1 and fraction>=.7 and all(w['pf']>1 and w['net']>0 and w['trades']>=8 for w in wf):
        payload.update(summary=legacy[1],qualification_policy='LEGACY_DIRECTION')
        rank=legacy[0]
    elif economic and common and full[4]<=.30 and stress[2]>=1.05 and stress[4]<=.35 and fraction>=.8 and all(w['pf']>=1.05 and w['net']>0 and w['trades']>=8 and w['dd']<=.30 for w in wf):
        payload['qualification_policy']='ECONOMIC_V5';rank=candidate[0]
    else:
        payload['research_reasons'].append('Не пройдены стресс / устойчивость / bootstrap');return None,payload
    return rank-2*full[4]-.5*ci['block_close_dd_p95']+.25*fraction,payload

def run(r,notify,limit=0):
    """Limit is new hypotheses; replay of old discarded hypotheses is independent, bounded and resumable."""
    init(r)
    initial, started = r.total, time.monotonic()
    cursor, end = meta(r, "v5_replay_cursor"), meta(r, "v5_replay_end")
    simulated, strict_n = meta(r, "v5_simulated"), meta(r, "v5_strict", -1)
    if strict_n < 0:
        strict_n = r.db.execute("SELECT count(*) FROM tested WHERE rank IS NOT NULL").fetchone()[0]
    seed_plan = list(seeds(r))
    seed_key = "seed_v6_" + getattr(r, "family_key", "all")
    seed_offset = meta(r, seed_key)
    tail_plan = list(tail_seeds(r)) if r.family == "All" else []
    tail_key = "tail_seed_v1_" + r.family_key
    tail_offset = meta(r, tail_key)
    next_refresh, explorer = -1, None
    first = True
    baseline = None
    while not r.stop.is_set() and (not limit or r.total-initial<limit or (first and cursor<end and r.family=='All')):
        first = False
        target = min(BATCH, max(0, limit - (r.total - initial))) if limit else BATCH
        if target and r.total >= next_refresh:
            leaders = r.db.execute("SELECT k FROM research_rank_v6 ORDER BY tier DESC, score DESC LIMIT 160").fetchall()
            activity = r.db.execute("SELECT k FROM activity_v6 ORDER BY score DESC LIMIT 120").fetchall()
            distinct = dict.fromkeys(x[0] for x in leaders + activity + r.top(100))
            parents = [list(map(int, k.split(","))) for k in distinct] + r.gp_seeds
            explorer = Explorer(r.names, r.allowed, parents)
            next_refresh = r.total + 1024
        new = {}
        seed_quota = min(target, max(1, target // 2))
        tail_quota = min(seed_quota // 4, max(0, len(tail_plan) - tail_offset))
        attempts = 0
        while len(new) < target and not r.stop.is_set():
            proposed = {}
            # Read only a full, consumable page of seeds. The cursor advances
            # atomically with the trials, so pause/resume never skips a recipe.
            if tail_quota:
                step = min(tail_quota, target - len(new))
                for c in tail_plan[tail_offset:tail_offset + step]:
                    proposed[config_key(c)] = c
                tail_offset += step
                tail_quota -= step
                seed_quota -= step
            elif seed_quota and seed_offset < len(seed_plan):
                step = min(seed_quota, target - len(new), len(seed_plan) - seed_offset)
                for c in seed_plan[seed_offset:seed_offset + step]:
                    proposed[config_key(c)] = c
                seed_offset += step
                seed_quota -= step
            else:
                for _ in range(max(32, 2 * (target - len(new)))):
                    c = explorer.propose(r.rng)
                    proposed[config_key(c)] = c
            existing = {k for k, in r.db.execute(
                "SELECT k FROM tested WHERE k IN (" + ",".join("?" for _ in proposed) + ")", list(proposed)
            )}
            for k, c in proposed.items():
                if k not in existing:
                    new[k] = c
                if len(new) >= target:
                    break
            attempts += 1
            if attempts > 120:
                raise RuntimeError("Доступные варианты исчерпаны. Выберите более широкое семейство.")
        if r.stop.is_set():break
        old=[]
        # Replay all old rules over time, irrespective of current family; do not count duplicates as new trials.
        if cursor<end and r.family=='All':
            old=r.db.execute('SELECT rowid,k,rank FROM tested WHERE rowid>? AND rowid<=? ORDER BY rowid LIMIT ?',(cursor,end,REPLAY)).fetchall()
            cursor=old[-1][0] if old else end
        already={k for _,k,_ in old if r.db.execute('SELECT 1 FROM discovery_v5 WHERE k=?',(k,)).fetchone()}
        entries=[(k,list(map(int,k.split(','))),False,rank) for _,k,rank in old if k not in already]+[(k,c,True,None) for k,c in new.items()]
        if not entries:
            # Already evaluated rows still advance the persisted replay cursor.
            r.db.execute("INSERT OR REPLACE INTO meta VALUES ('v5_replay_cursor',?)",(str(cursor),));r.db.commit()
            if cursor<end and r.family=='All':continue
            break
        C=np.asarray([c for k,c,isnew,rank in entries],dtype=np.int64)
        horizons = np.unique(C[:, 11])
        if baseline is None or any(h not in baseline[0] for h in horizons):
            from search_space import SEARCH_HORIZONS
            horizon_set = np.unique(np.r_[SEARCH_HORIZONS, horizons, list(baseline[0]) if baseline else []]).astype(np.int64)
            baseline = set(horizon_set), directional_baselines(r.a, horizon_set, r.bounds, r.cost)
        M = simulate_batch(r.a, r.X, r.Q, r.atr, r.funding, C, r.bounds, r.cost, ATR_SLIP, LIQ_THRESHOLD, baseline[1])
        if r.stop.is_set():break
        tested=[];updates=[];research=[];current_rank=[];activity=[];added=0
        for (k,c,isnew,oldrank),m in zip(entries,M):
            if r.stop.is_set():return
            result=assess(m,r.months,r.minfreq,r.minpf)
            payload={'blocks':m.tolist()};rank=None
            if result:
                sc,tier,payload=result
                if oldrank is None:rank,payload=strict_payload(r,k,np.asarray(c,np.int64),m,payload)
                level = 2 if rank is not None or oldrank is not None else tier
                research.append((k,sc,level,None if isnew else json.dumps(payload,allow_nan=False,separators=(',',':'))))
                current_rank.append((k,level,sc))
                if min(payload["train_frequency"], payload["summary"][0]) >= .8 * r.minfreq and not m[:,6].any():
                    activity.append((k, sc))
            else:research.append((k,None,0,'{}'))
            if isnew:tested.append((k,rank,json.dumps(payload,allow_nan=False,separators=(',',':'))));added+=int(rank is not None)
            elif oldrank is None:
                updates.append((rank,json.dumps(payload,allow_nan=False,separators=(',',':')),k));added+=int(rank is not None)
        # All evidence and cursor are committed together; interrupted batch will be retried.
        r.db.executemany('INSERT INTO tested VALUES (?,?,?)',tested)
        r.db.executemany('UPDATE tested SET rank=?,metrics=? WHERE k=? AND rank IS NULL',updates)
        r.db.executemany('INSERT OR IGNORE INTO discovery_v5 VALUES (?,?,?,?)',research)
        r.db.executemany('INSERT OR REPLACE INTO research_rank_v6 VALUES (?,?,?)',current_rank)
        r.db.executemany('INSERT OR REPLACE INTO activity_v6 VALUES (?,?)',activity)
        if updates or added:r.db.execute('DELETE FROM gate_epochs')
        simulated+=len(entries);strict_n+=added
        r.db.executemany('INSERT OR REPLACE INTO meta VALUES (?,?)',[(r.family_key,str(r.family_total+len(tested))),('rng',json.dumps(r.rng.getstate())),('v5_replay_cursor',str(cursor)),('v5_simulated',str(simulated)),('v5_strict',str(strict_n)),(seed_key,str(seed_offset)),(tail_key,str(tail_offset))]);r.db.commit();r.total+=len(tested);r.family_total+=len(tested)
        if added and r.gate_mode!='Off':r.gate_checkpoint()
        elif r.gate_mode!='Off' and r.total//4096!=(r.total-len(tested))//4096:r.gate_checkpoint()
        notify(r.total,(r.total-initial)/max(.001,time.monotonic()-started),None)
    if not r.stop.is_set():r.gate_checkpoint()

def packets(r,limit=40,preview=True):
    init(r)
    rows = r.db.execute("""
        SELECT d.k,n.score,n.tier,coalesce(d.metrics,t.metrics)
        FROM research_rank_v6 n JOIN discovery_v5 d ON n.k=d.k JOIN tested t ON d.k=t.k
        ORDER BY n.tier DESC,n.score DESC LIMIT ?
        """, (limit,)).fetchall()
    # Present existing leaders immediately after importing 5.1. Re-rank the
    # retained archive sample on the same terms while 6.0 explores new rules.
    archive_end = meta(r, "v6_archive_end")
    if archive_end and not hasattr(r, "_legacy_frontier"):
        r._legacy_frontier = r.db.execute("""
            SELECT d.k,d.tier,coalesce(d.metrics,t.metrics)
            FROM discovery_v5 d JOIN tested t ON d.k=t.k
            WHERE d.score IS NOT NULL AND d.rowid <= ?
            ORDER BY d.tier DESC,d.score DESC LIMIT ?
            """, (archive_end, max(128, limit * 3))).fetchall()
    old = getattr(r, "_legacy_frontier", ())
    seen_new = {row[0] for row in rows}
    for k, tier, raw in old:
        if k in seen_new:
            continue
        metrics = json.loads(raw)
        blocks = np.asarray(metrics.get("blocks", []))
        if blocks.shape == (4, 11):
            rank = assess(blocks, r.months, r.minfreq, r.minpf)
            if rank:
                rows.append((k, rank[0], tier, raw))
    rows.sort(key=lambda row: (row[2], row[1]), reverse=True)
    rows = rows[:limit]
    result={}
    for k,rank,m in r.top(limit):
        p=r.packet(k,rank,json.loads(m));p.update(tier='STRICT',strict_qualified=True);result[k]=p
    # Include statistically eligible leaders even if outside first strict list.
    if r.gate_mode!='Off':
        for k,rank,m in r.eligible_top(limit):
            if k not in result:
                p=r.packet(k,rank,json.loads(m));p.update(tier='STRICT',strict_qualified=True);result[k]=p
    for k,rank,tier,m in rows:
        if k in result:continue
        p=r.packet(k,rank,json.loads(m));p.update(tier='TARGET' if tier else 'RESEARCH',strict_qualified=False,status='RESEARCH_ONLY');result[k]=p
    out=sorted(result.values(),key=priority,reverse=True)
    if preview:
        # Real contiguous selection equity for first leaders. Cache by rule within this slice.
        cache=getattr(r,'_preview_cache',{});r._preview_cache=cache
        for p in out[:3]:
            k=config_key(p['configuration'])
            if k not in cache:
                c=np.asarray(p['configuration'],np.int64);m,tr=simulate(r.a,r.X,r.Q,r.atr,r.funding,c,r.train,r.lock,r.cost,True,ATR_SLIP,LIQ_THRESHOLD)
                eq=np.r_[1.,np.cumprod(1+tr[:,2])];idx=np.unique(np.linspace(0,len(eq)-1,min(len(eq),500)).astype(int));cache[k]={'equity':eq[idx].tolist(),'trades':int(m[0]),'pf':float(m[2]),'dd':float(m[4])}
            p['preview']=cache[k]
        if len(cache)>100:cache.clear()
    return out

def priority(p):
    return (2 if p.get('strict_qualified',p.get('status')=='SELECTION_ONLY') else 1 if p.get('tier')=='TARGET' else 0,p['score'])

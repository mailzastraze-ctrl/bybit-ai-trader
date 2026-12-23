"""Pattern lab (owner 13.12.2026): exact fast kernel, compact rule memory, incremental history (research only).

Every check runs in a subprocess: the engine's modules have plain names (`engine`, `portfolio`, `settings`) that must
not shadow the repository's own packages in the test process. Without numba a pure-Python stand-in is used."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PL = ROOT / "patternlab"


def run(code, tmp_path):
    if not (PL / "engine" / "engine.py").exists():
        import pytest
        pytest.skip("patternlab/ is not mounted here")
    # numba writes its compile cache next to the sources unless told otherwise; /app is read-only in the image.
    env = dict(os.environ, BPE_DATA_DIR=str(tmp_path / "bpe"), NUMBA_CACHE_DIR=str(tmp_path / "numba"))
    path = [str(PL / "engine"), str(PL), str(PL / "testdata")]
    try:
        import numba  # noqa: F401
    except ImportError:
        path.insert(0, str(PL / "numbashim"))  # pure-Python stand-in for numba's decorators
    env["PYTHONPATH"] = os.pathsep.join(path)
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=900)
    assert out.returncode == 0, out.stderr[-3000:]
    return out.stdout


def test_fast_kernel_is_bit_identical(tmp_path):
    res = json.loads(run("import selfcheck, json; print(json.dumps(selfcheck.main(120)))", tmp_path).strip().splitlines()[-1])
    assert res["identical"] and res["trades"] > 100


def test_seen_set_and_incremental_history(tmp_path):
    code = f"""
import numpy as np
from lean import Seen, key_hash
s = Seen()
h = key_hash(['1,1,2,3,1,0,0,0,0,0,0,12,100,200,0,1', 'x', 'y'])
assert not s.contains(h).any()
s.add(h[:2]); assert s.contains(h).tolist() == [True, True, False]
s.compact(); s.add(h[2:]); assert s.contains(h).all() and len(s.compact()) == 3
from fakebybit import Fake
from history import Store, epoch_cutoff
H, end = 3600000, 1797120000000
f = Fake(end)
st = Store(r'{tmp_path}/hist', f, lambda m: None)
st.update('BTCUSDT', ['120'], end); st.update('SYMUSDT', ['120'], end)
f.end = end + 6 * H; calls = f.calls
st.update('SYMUSDT', ['120'], end + 6 * H)
assert f.calls - calls <= 5, f.calls - calls          # only the new candles, not the whole history
cut = epoch_cutoff(end)
one, two = st.snapshot('SYMUSDT', '120', cut), st.snapshot('SYMUSDT', '120', cut)
assert one[3] == two[3] and one[0][-1] == cut + 1 - 2 * H and len(one[0]) >= 1500
assert set(one[4]) == {{'oi', 'btc', 'funding'}}
print('ok')
"""
    assert run(code, tmp_path).strip().endswith("ok")


def test_owner_objective_needs_every_quarter_not_one_good_period(tmp_path):
    """Owner 13.12: «он мог выдать лучший короткий период при ужасной общей истории». One great recent stretch with a
    poor long history must not qualify; steady quarters must."""
    code = """
import numpy as np
from owner import Layout, summarize
H = 3600000
t = 1700000000000 // (2 * H) * (2 * H) + np.arange(14000) * 2 * H      # ~3.2 years of 2h candles
lay = Layout(t, 2 * H)
nb = len(lay.idx) - 1
def blocks(rets, trades=12):
    m = np.zeros((nb, 11))
    for k, r in enumerate(rets):
        m[k, 0] = trades; m[k, 1] = trades // 2
        m[k, 3] = r; m[k, 2] = 3.0 if r > 0 else 0.5
        m[k, 5] = np.log1p(r); m[k, 4] = .05
    return m
steady = summarize(blocks([.06] * nb), lay, [None] * nb, 3)
burst = summarize(blocks([-.08] * (nb - 3) + [.5, .5, .5]), lay, [None] * nb, 3)
assert nb >= 8 and lay.seal < len(t) and steady["qualified_core"] and not burst["qualified_core"]
assert steady["score"] > burst["score"] and steady["positive_share"] == 1.0
print("ok")
"""
    assert run(code, tmp_path).strip().endswith("ok")


def test_stage2_features_exact_with_auxiliary_series(tmp_path):
    code = """
import numpy as np
from engine import features
from stage2_feature_reference import features as reference
rng = np.random.default_rng(20261217)
n = 1400
c = 100 * np.exp(np.cumsum(rng.normal(0, .01, n)))
o = np.r_[c[0], c[:-1]]
a = np.column_stack((o, np.maximum(o,c)*1.002, np.minimum(o,c)*.998, c, rng.lognormal(8,1,n)))
aux = {'btc': c * np.exp(rng.normal(0,.02,n)), 'oi': rng.lognormal(8,.1,n), 'funding': rng.normal(0,.0001,n)}
for v in aux.values(): v[::71] = np.nan
for data in (None, aux):
    for train in (700, 1000):
        old, new = reference(a, train, data), features(a, train, data)
        assert old[0] == new[0]
        for x, y in zip(old[1:], new[1:]): np.testing.assert_array_equal(x,y)
print('ok')
"""
    assert run(code, tmp_path).strip().endswith("ok")


def test_tail_seeds_have_an_independent_resume_cursor(tmp_path):
    code = """
import os
import random
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import discovery
from engine import config_key
from search_space import tail_seeds

db_path = Path(os.environ["BPE_DATA_DIR"]) / "tail-cursor.sqlite"
fields = dict(names=["return 3", "return 6", "return 12"], allowed=(0, 1, 2), gp_seeds=[],
              family="All", family_key="family_all", gate_mode="Off", stop=threading.Event(),
              a=np.ones((300, 5)), X=np.ones((3, 300)), Q=np.ones((3, 12)), atr=np.ones(300),
              funding=np.zeros(300), bounds=np.array([200, 225, 250, 275, 300]), cost=.00055,
              months=[1, 1, 1, 1], minpf=1.2, minfreq=15,
              rng=random.Random(47), top=lambda limit: [], gate_checkpoint=lambda: None)
discovery.simulate_batch = lambda a, X, Q, atr, funding, C, *args: np.zeros((len(C), 4, 11))

def reopen():
    db = sqlite3.connect(db_path)
    db.executescript("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);"
                     "CREATE TABLE IF NOT EXISTS tested(k TEXT PRIMARY KEY,rank REAL,metrics TEXT);"
                     "CREATE TABLE IF NOT EXISTS gate_epochs(k TEXT PRIMARY KEY);")
    n = db.execute("SELECT count(*) FROM tested").fetchone()[0]
    return SimpleNamespace(db=db, total=n, family_total=n, **fields)

r = reopen()
legacy = list(discovery.seeds(r))
plan = list(tail_seeds(r))
assert len(plan) == len(set(map(config_key, plan))) == 72
assert plan[0][0] == -plan[1][0] and plan[0][1:] == plan[1][1:]
r.db.execute("INSERT INTO tested VALUES (?, NULL, '{}')", (config_key(legacy[0]),))
r.db.execute("INSERT INTO meta VALUES ('seed_v6_family_all','1')")
r.db.commit()
r.db.close()
r = reopen()
discovery.run(r, lambda *_: None, 12)
assert (discovery.meta(r, "seed_v6_family_all"), discovery.meta(r, "tail_seed_v1_family_all")) == (6, 1)
r.db.close()
r = reopen()
discovery.run(r, lambda *_: None, 10)
assert (discovery.meta(r, "seed_v6_family_all"), discovery.meta(r, "tail_seed_v1_family_all")) == (10, 2)
assert r.total == 23
for recipe in [legacy[0], *plan[:2]]:
    assert r.db.execute("SELECT 1 FROM tested WHERE k=?", (config_key(recipe),)).fetchone()
r.db.close()
db_path.unlink()
print("ok")
"""
    assert run(code, tmp_path).strip().endswith("ok")

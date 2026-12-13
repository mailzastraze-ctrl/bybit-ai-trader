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

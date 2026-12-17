"""Run Atlas's independent Go regression suite on CI runners with Go installed."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_atlas_stage2_go_suite():
    if not shutil.which("go") or not (ROOT / "atlas" / "go.mod").exists():
        pytest.skip("Atlas or Go not mounted")
    subprocess.run(["go", "test", "-buildvcs=false", "-count=1", "./..."], cwd=ROOT / "atlas", check=True, timeout=240)

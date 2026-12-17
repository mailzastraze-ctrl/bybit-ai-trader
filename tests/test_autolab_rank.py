"""Exact rolling percentile-rank parity, including ties and missing observations."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RANK_TEST = ROOT / "screener" / "auto" / "rank.test.js"


@pytest.mark.skipif(shutil.which("node") is None or not RANK_TEST.exists(), reason="Node or rank test unavailable")
def test_exact_rolling_rank():
    subprocess.run(["node", "--test", str(RANK_TEST)], check=True, cwd=ROOT)

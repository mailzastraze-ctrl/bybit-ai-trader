"""scripts/daily_labs.py – the daily labs are started once per slot, after the labs they read from."""
import importlib.util
from datetime import UTC, datetime
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "daily_labs.py"
if not SCRIPT.exists():  # the Freqtrade image mounts tests/ but not scripts/
    pytest.skip("scripts/ not mounted", allow_module_level=True)
spec = importlib.util.spec_from_file_location("daily_labs", SCRIPT)
dl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dl)


def test_latest_slot_is_today_after_the_slot_and_yesterday_before_it():
    assert dl.latest_slot("03:23", datetime(2026, 12, 1, 10, 0, tzinfo=UTC)) == datetime(2026, 12, 1, 3, 23, tzinfo=UTC)
    assert dl.latest_slot("09:17", datetime(2026, 12, 1, 9, 0, tzinfo=UTC)) == datetime(2026, 11, 30, 9, 17, tzinfo=UTC)


def test_plan_dispatches_missing_labs_once_and_respects_their_inputs():
    now = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    due, why = dl.plan({}, now)
    assert set(due) == {"search3.yml", "universe-screen.yml", "flow-lab.yml", "classic-lab.yml", "autolab.yml"}
    assert "universe-screen.yml" in why["portfolio-lab.yml"]
    running = {"universe-screen.yml": [{"status": "in_progress"}], "search3.yml": [{"status": "completed"}],
               "flow-lab.yml": [{"status": "queued"}], "classic-lab.yml": [{"status": "completed"}],
               "autolab.yml": [{"status": "completed"}]}
    due, why = dl.plan(running, now)
    assert due == [] and why["search3.yml"] == "ran since its slot"
    done = {**running, "universe-screen.yml": [{"status": "completed", "conclusion": "failure"}]}
    due, _ = dl.plan(done, now)
    assert due == ["portfolio-lab.yml", "shadow.yml", "shadow-stocks.yml"]  # a failed screen leaves yesterday's output

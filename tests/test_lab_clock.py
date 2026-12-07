"""scripts/lab_clock.py – research-lab every 3 h and Autolab every 2 h, never twice at once."""
import importlib.util
from datetime import UTC, datetime
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "lab_clock.py"
if not SCRIPT.exists():  # the Freqtrade image mounts tests/ but not scripts/
    pytest.skip("scripts/ not mounted", allow_module_level=True)
spec = importlib.util.spec_from_file_location("lab_clock", SCRIPT)
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


def run(created, status="completed", conclusion="success"):
    return {"created_at": created, "status": status, "conclusion": conclusion}


def test_a_lab_without_runs_is_due():
    due, why = lc.plan({}, NOW)
    assert due == ["research.yml", "autolab.yml"] and why == {}


def test_each_lab_waits_for_its_own_cadence():
    runs = {"research.yml": [run("2026-12-07T13:04:26Z")], "autolab.yml": [run("2026-12-07T11:55:47Z")]}
    due, why = lc.plan(runs, NOW)
    assert due == ["autolab.yml"]                     # 3 h 4 min since Autolab's last run, cadence 2 h
    assert "16:04" in why["research.yml"]             # research-lab: 1 h 56 min since, cadence 3 h


def test_a_queued_or_running_lab_is_never_dispatched_again():
    runs = {"research.yml": [run("2026-12-07T09:00:00Z", status="in_progress", conclusion=None)],
            "autolab.yml": [run("2026-12-07T14:59:00Z", status="queued", conclusion=None)]}
    due, why = lc.plan(runs, NOW)
    assert due == [] and why["research.yml"] == why["autolab.yml"] == "a run is queued or running"


def test_cancelled_runs_did_no_work_and_do_not_count():
    runs = {"research.yml": [run("2026-12-07T14:40:00Z", conclusion="cancelled"), run("2026-12-07T10:08:50Z")],
            "autolab.yml": [run("2026-12-07T14:41:00Z", conclusion="cancelled"),
                            run("2026-12-07T14:30:00Z", status="pending", conclusion="cancelled")]}
    due, _ = lc.plan(runs, NOW)
    assert due == ["research.yml", "autolab.yml"]


def test_failed_runs_count_as_runs():  # a failing lab is not hammered every tick: the next try waits its cadence
    due, _ = lc.plan({"autolab.yml": [run("2026-12-07T14:00:00Z", conclusion="failure")],
                      "research.yml": [run("2026-12-07T13:00:00Z", conclusion="failure")]}, NOW)
    assert due == []

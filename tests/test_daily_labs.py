"""scripts/daily_labs.py – the daily labs are started once per slot, after the labs they read from."""
import importlib.util
import re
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


def test_weekly_slot_is_this_weeks_day_once_passed_else_last_weeks():
    mon = datetime(2026, 12, 14, 4, 57, tzinfo=UTC)   # Monday
    assert dl.latest_slot("Mon 04:41", mon) == datetime(2026, 12, 14, 4, 41, tzinfo=UTC)
    assert dl.latest_slot("Mon 04:41", datetime(2026, 12, 14, 3, 0, tzinfo=UTC)) == datetime(2026, 12, 7, 4, 41, tzinfo=UTC)
    assert dl.latest_slot("Mon 04:41", datetime(2026, 12, 16, 10, 0, tzinfo=UTC)) == datetime(2026, 12, 14, 4, 41, tzinfo=UTC)
    assert dl.latest_slot("Sun 23:00", mon) == datetime(2026, 12, 13, 23, 0, tzinfo=UTC)


def test_every_lab_with_only_its_own_cron_has_a_slot():
    # GitHub's cron can skip whole nights. The clock covers research-lab.
    wfdir = SCRIPT.parents[1] / ".github" / "workflows"
    clocked = {"lab-clock.yml", "research.yml"}
    clocked |= {"demo14-history.yml"}   # not a lab: export of the demo14 experiment the owner revoked 09.12 (#154)
    cron_only = {f.name for f in wfdir.glob("*.yml") if re.search(r"^\s+schedule:", f.read_text(), re.M)} - clocked
    assert cron_only <= set(dl.LABS), cron_only - set(dl.LABS)
    for wf in dl.LABS:
        assert (wfdir / wf).exists() and "workflow_dispatch" in (wfdir / wf).read_text(), wf


def test_plan_dispatches_missing_labs_once_and_respects_their_inputs():
    now = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    due, why = dl.plan({}, now)
    assert set(due) == {"universe-screen.yml", "classic-lab.yml", "shadow-book.yml", "stability-scorecard.yml",
                        "stability-pool.yml"}
    assert "universe-screen.yml" in why["portfolio-lab.yml"]
    assert "shadow-book.yml" in why["orders.yml"]   # «Порядки» read the shadow's record (15.12.2026)
    running = {"universe-screen.yml": [{"status": "in_progress"}], "classic-lab.yml": [{"status": "completed"}],
               "shadow-book.yml": [{"status": "completed"}], "stability-scorecard.yml": [{"status": "completed"}],
               "stability-pool.yml": [{"status": "completed"}], "orders.yml": [{"status": "completed"}],
               "context.yml": [{"status": "completed"}]}
    due, why = dl.plan(running, now)
    assert due == [] and why["classic-lab.yml"] == "ran since its slot"
    done = {**running, "universe-screen.yml": [{"status": "completed", "conclusion": "failure"}]}
    due, _ = dl.plan(done, now)
    assert due == ["portfolio-lab.yml", "shadow.yml", "shadow-stocks.yml"]  # a failed refresh leaves the last good input


def test_archived_workflows_have_no_automatic_entry_point():
    wfdir = SCRIPT.parents[1] / ".github" / "workflows"
    retired = {"autolab.yml", "pattern-lab.yml", "search3.yml", "intraday-lab.yml", "flow-lab.yml",
               "atlas-minute.yml", "atlas-timemachine.yml"}
    assert retired.isdisjoint(dl.LABS)
    for name in retired:
        workflow = (wfdir / name).read_text()
        triggers = re.split(r"(?m)^[^#\s]", workflow.split("\non:\n", 1)[1], maxsplit=1)[0]
        assert re.findall(r"(?m)^  ([a-z_]+):", triggers) == ["workflow_dispatch"], name

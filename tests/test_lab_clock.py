"""The clock starts the frozen-book research and shadow workflows once per slot."""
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
    assert due == ["research.yml", "shadow-book.yml", "bybit-paper.yml"] and why == {}


def test_each_lab_waits_for_its_own_cadence():
    runs = {"research.yml": [run("2026-12-07T13:04:26Z")], "shadow-book.yml": [run("2026-12-07T13:55:47Z")],
            "bybit-paper.yml": [run("2026-12-07T12:58:00Z")]}
    due, why = lc.plan(runs, NOW)
    assert due == ["shadow-book.yml"]
    assert "16:04" in why["research.yml"]             # research-lab: 1 h 56 min since, cadence 3 h
    assert "16:58" in why["bybit-paper.yml"]


def test_a_queued_or_running_lab_is_never_dispatched_again():
    runs = {"research.yml": [run("2026-12-07T09:00:00Z", status="in_progress", conclusion=None)],
            "shadow-book.yml": [run("2026-12-07T14:59:00Z", status="queued", conclusion=None)],
            "bybit-paper.yml": [run("2026-12-07T09:00:00Z", status="in_progress", conclusion=None)]}
    due, why = lc.plan(runs, NOW)
    assert due == [] and set(why.values()) == {"a run is queued or running"}


def test_cancelled_runs_did_no_work_and_do_not_count():
    runs = {"research.yml": [run("2026-12-07T14:40:00Z", conclusion="cancelled"), run("2026-12-07T10:08:50Z")],
            "shadow-book.yml": [run("2026-12-07T14:41:00Z", conclusion="cancelled"),
                                run("2026-12-07T14:30:00Z", status="pending", conclusion="cancelled")]}
    due, _ = lc.plan(runs, NOW)
    assert due == ["research.yml", "shadow-book.yml", "bybit-paper.yml"]


def test_failed_runs_count_as_runs():  # a failing lab is not hammered every tick: the next try waits its cadence
    due, _ = lc.plan({"shadow-book.yml": [run("2026-12-07T14:10:00Z", conclusion="failure")],
                      "research.yml": [run("2026-12-07T13:00:00Z", conclusion="failure")],
                      "bybit-paper.yml": [run("2026-12-07T12:00:00Z", conclusion="failure")]}, NOW)
    assert due == []


def test_a_lab_run_github_never_started_does_not_block_the_lab():
    # 07.12: a dispatched run can stay "queued" for ever without a job – after an hour it no longer counts
    runs = {"shadow-book.yml": [run("2026-12-07T13:50:00Z", status="queued", conclusion=None),
                                run("2026-12-07T11:00:00Z")],
            "research.yml": [run("2026-12-07T14:20:00Z", status="queued", conclusion=None)],
            "bybit-paper.yml": [run("2026-12-07T12:00:00Z")]}
    due, why = lc.plan(runs, NOW)
    assert due == ["shadow-book.yml"]                               # queued 70 min, nothing running → stuck
    assert why["research.yml"] == "a run is queued or running"     # queued 40 min → still on its way


def test_a_run_waiting_behind_a_running_one_is_not_stuck():
    runs = {"research.yml": [run("2026-12-07T12:00:00Z", status="pending", conclusion=None),
                             run("2026-12-07T09:00:00Z", status="in_progress", conclusion=None)]}
    due, why = lc.plan(runs, NOW)
    assert "research.yml" not in due and why["research.yml"] == "a run is queued or running"


def tick(rid, created, status="completed", event="workflow_dispatch"):
    return {"id": rid, "created_at": created, "status": status, "conclusion": None, "event": event}


def test_the_chain_is_alive_while_a_tick_runs_or_was_just_dispatched():
    assert "running" in lc.chain_alive([tick(2, "2026-12-07T14:31:00Z", "in_progress")], NOW)
    assert "on its way" in lc.chain_alive([tick(3, "2026-12-07T14:55:00Z", "queued"),
                                           tick(2, "2026-12-07T14:25:00Z")], NOW)


def test_a_tick_that_never_started_means_the_chain_stopped():
    # the 19:12 UTC tick of 07.12: queued with no job, the previous tick done → the revive starts a new one
    runs = [tick(9, "2026-12-07T14:12:00Z", "queued"), tick(8, "2026-12-07T13:41:00Z"),
            tick(7, "2026-12-07T14:07:00Z", "in_progress", event="schedule")]
    assert lc.chain_alive(runs, NOW, me=7) is None
    assert lc.chain_alive(runs, NOW, me=None) is None              # revive runs never count as ticks


def test_shadow_hourly_target_without_overlapping_active_replay():
    recent = {"shadow-book.yml": [run("2026-12-07T14:15:00Z")]}
    assert "shadow-book.yml" not in lc.plan(recent, NOW)[0]
    old = {"shadow-book.yml": [run("2026-12-07T13:59:00Z")]}
    assert "shadow-book.yml" in lc.plan(old, NOW)[0]
    active = {"shadow-book.yml": [run("2026-12-07T13:00:00Z", status="in_progress", conclusion=None)]}
    assert "shadow-book.yml" not in lc.plan(active, NOW)[0]

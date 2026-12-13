"""The owner's main engine Atlas 2.2 seen from the bot: HEALTH part and the `atlas silent` flag (observation only)."""

from datetime import timedelta

import pytest

from aitrader import atlaswatch, observe
from aitrader.registry import Registry
from aitrader.util import utcnow


def _summary(covered=1000, done=10, phase="search", paused=False, error=""):
    return {"version": "2.2.0", "running": True, "paused": paused, "error": error,
            "progress": {"phase": phase, "done": done}, "tested": covered * 2, "covered": covered, "space": 8000,
            "symbols": [{"symbol": "SOLUSDT", "findings": [
                {"id": "a", "passed": False, "owner": {"verdict": "red"}},
                {"id": "b", "passed": True, "owner": {"verdict": "green"}},
                {"id": "c", "passed": False, "preview": True}]},
                {"symbol": "MNTUSDT", "findings": []}]}


class _Resp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


@pytest.fixture
def reg(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_TOKEN", "t" * 20)
    monkeypatch.setenv("ATLAS_URL", "http://atlas.test:8080/")
    return Registry(tmp_path / "r.db")


def test_off_without_token(tmp_path, monkeypatch):
    monkeypatch.delenv("ATLAS_TOKEN", raising=False)
    r = Registry(tmp_path / "r.db")
    assert atlaswatch.part(r) == "?"
    atlaswatch.poll(r, get=lambda *a, **k: pytest.fail("no request without a token"))
    assert atlaswatch.part(r) == "off" and atlaswatch.flags(r) == []
    assert "atlas=[off]" in observe.status_line(r)


def test_reachable_engine_in_the_health_line(reg):
    seen = []
    now = utcnow()
    st = atlaswatch.poll(reg, now, get=lambda url, timeout: seen.append(url) or _Resp(_summary()))
    assert seen == ["http://atlas.test:8080/" + "t" * 20 + "/api/summary"]
    s = st["state"]
    assert (s["contracts"], s["findings"], s["passed"], s["exams"], s["green"]) == (2, 2, 1, 2, 1)
    part = atlaswatch.part(reg, now)
    assert part == "search 12.5%, contracts 2, findings 2 passed 1, exams 2 green 1, moved 0.0h"
    assert f"atlas=[{part}]" in observe.status_line(reg, now) and atlaswatch.flags(reg, now) == []


def test_stuck_or_unreachable_engine_becomes_a_red_flag_after_six_hours(reg):
    t0 = utcnow() - timedelta(hours=8)
    atlaswatch.poll(reg, t0, get=lambda url, timeout: _Resp(_summary()))
    # it answers, but nothing moves for 7 hours: silent
    atlaswatch.poll(reg, t0 + timedelta(hours=7), get=lambda url, timeout: _Resp(_summary()))
    assert atlaswatch.flags(reg, t0 + timedelta(hours=7)) == ["atlas silent > 6h"]
    assert "atlas silent > 6h" in observe.red_flags(reg, t0 + timedelta(hours=7))
    # it moves again: the flag clears
    atlaswatch.poll(reg, t0 + timedelta(hours=7, minutes=15), get=lambda url, timeout: _Resp(_summary(covered=1500)))
    assert atlaswatch.flags(reg, t0 + timedelta(hours=7, minutes=15)) == []

    def down(url, timeout):
        raise ConnectionError("refused")

    later = t0 + timedelta(hours=10)
    atlaswatch.poll(reg, later, get=down)
    assert atlaswatch.part(reg, later) == "unreachable ConnectionError, seen 2.8h"
    assert atlaswatch.flags(reg, later) == []  # 2.8 h: not yet
    atlaswatch.poll(reg, later + timedelta(hours=4), get=down)
    assert atlaswatch.flags(reg, later + timedelta(hours=4)) == ["atlas silent > 6h"]


def test_rest_and_pause_are_not_silence(reg):
    t0 = utcnow() - timedelta(hours=20)
    for h in (0, 8, 16):  # a finished snapshot waits for the next one; the owner's pause is his
        atlaswatch.poll(reg, t0 + timedelta(hours=h), get=lambda url, timeout: _Resp(_summary(phase="exhausted")))
        assert atlaswatch.flags(reg, t0 + timedelta(hours=h)) == []
    atlaswatch.poll(reg, t0 + timedelta(hours=19), get=lambda url, timeout: _Resp(_summary(phase="search", paused=True)))
    assert atlaswatch.part(reg, t0 + timedelta(hours=19)).startswith("paused") and atlaswatch.flags(reg) == []


def test_never_seen_engine_and_registry_failures(reg, monkeypatch):
    t0 = utcnow() - timedelta(hours=7)

    def down(url, timeout):
        raise TimeoutError("slow")

    atlaswatch.poll(reg, t0, get=down)
    assert atlaswatch.part(reg, t0) == "unreachable TimeoutError, seen never"
    assert atlaswatch.flags(reg, t0 + timedelta(hours=1)) == []
    assert atlaswatch.flags(reg) == ["atlas silent > 6h"]  # configured but never answered for 7 h

    def broken(*a, **k):
        raise RuntimeError("database is locked")

    import requests

    monkeypatch.setattr(requests, "get", down)
    monkeypatch.setattr(reg, "kv_set", broken)
    atlaswatch.poll_quietly(reg)  # one warning line, never a traceback in the supervisor's thread

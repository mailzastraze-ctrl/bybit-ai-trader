"""The labs' clock: start research-lab and Autolab when their time has come (called by lab-clock.yml).

GitHub's cron for this repository runs hours late or not at all (see scripts/daily_labs.py). research-lab
chained itself every ~3 h with `workflow_dispatch`, which is reliable, until 07.12.2026: since #140 it
chains only a run with `search=true` (the search is started by hand), so its quick runs – the forward
test of the frozen book → server import, the daily labs (scripts/daily_labs.py), the registry backup –
were left to that cron. Autolab (its own cron every 2 h) did not start once on it in its first 3 hours
on main. lab-clock.yml ticks every ~30 min by chaining itself; this script dispatches each lab whose
last run on main is older than its cadence and which has no run queued or running.

Idempotent: a lab just dispatched shows as queued, so a second tick dispatches nothing new.

    GH_TOKEN=… GITHUB_REPOSITORY=owner/repo python scripts/lab_clock.py [--dry-run]
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import UTC, datetime, timedelta

# workflow file → (minutes between runs, inputs for the dispatch: the workflow's defaults)
CLOCK: dict[str, tuple[int, dict]] = {
    "research.yml": (180, {}),   # 8 runs a day (PROJECT_STATUS.md); search stays off: started only by hand
    "autolab.yml": (120, {}),    # every 2 h (docs/AUTOLAB.md)
}
ACTIVE = {"queued", "in_progress", "waiting", "pending", "requested"}
API = "https://api.github.com"


def _req(method: str, path: str, body: dict | None = None) -> dict:
    r = urllib.request.Request(f"{API}{path}", method=method, data=json.dumps(body).encode() if body else None,
                               headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}",
                                        "Accept": "application/vnd.github+json", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}


def _ts(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def latest_runs(repo: str, wf: str) -> list[dict]:
    """The workflow's latest runs on main (newest first)."""
    return _req("GET", f"/repos/{repo}/actions/workflows/{wf}/runs?branch=main&per_page=30").get("workflow_runs", [])


def plan(runs: dict[str, list[dict]], now: datetime) -> tuple[list[str], dict[str, str]]:
    """Which labs to dispatch now, and why each other one waits (pure: `runs` = latest runs on main).

    A cancelled run does not count: on this repo it is a cron run that waited behind another one and
    was replaced, so it did no work."""
    due, why = [], {}
    for wf, (every, _inputs) in CLOCK.items():
        rs = [r for r in runs.get(wf) or [] if r.get("conclusion") != "cancelled"]
        if any(r.get("status") in ACTIVE for r in rs):
            why[wf] = "a run is queued or running"
            continue
        last = max((t for r in rs if (t := _ts(r.get("created_at"))) is not None), default=None)
        if last is not None and now - last < timedelta(minutes=every):
            why[wf] = f"last run {last:%d.%m %H:%M} UTC, next after {last + timedelta(minutes=every):%H:%M} UTC"
            continue
        due.append(wf)
    return due, why


def main(dry: bool) -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    now = datetime.now(UTC)
    runs = {wf: latest_runs(repo, wf) for wf in CLOCK}
    due, why = plan(runs, now)
    for wf, w in why.items():
        print(f"{wf}: {w}")
    failed = 0
    for wf in due:
        print(f"{wf}: due – dispatching" + (" (dry run)" if dry else ""))
        if dry:
            continue
        try:  # one refused dispatch must not cost the other lab its run
            _req("POST", f"/repos/{repo}/actions/workflows/{wf}/dispatches", {"ref": "main", "inputs": CLOCK[wf][1]})
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"{wf}: dispatch failed: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main("--dry-run" in sys.argv))

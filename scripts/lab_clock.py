"""The labs' clock: start research-lab and Autolab when their time has come (called by lab-clock.yml).

GitHub's cron for this repository runs hours late or not at all (see scripts/daily_labs.py). research-lab
chained itself every ~3 h with `workflow_dispatch`, which is reliable, until 07.12.2026: since #140 it
chains only a run with `search=true` (the search is started by hand), so its quick runs – the forward
test of the frozen book → server import, the daily labs (scripts/daily_labs.py), the registry backup –
were left to that cron. Autolab (its own cron every 2 h) did not start once on it in its first 3 hours
on main. lab-clock.yml ticks every ~30 min by chaining itself; this script dispatches each lab whose
last run on main is older than its cadence and which has no run queued or running.

Idempotent: a lab just dispatched shows as queued, so a second tick dispatches nothing new.

A dispatched run can stay "queued" for ever without a single job (07.12.2026: the tick dispatched at
19:12 UTC never started, the chain stopped, Autolab and research-lab with it). Such a run did no work:
after STUCK_MIN it no longer counts as a lab's run in progress, and the hourly `--revive` run of
lab-clock.yml starts a new tick when no tick is running or just dispatched.

    GH_TOKEN=… GITHUB_REPOSITORY=owner/repo python scripts/lab_clock.py [--dry-run]
    GH_TOKEN=… GITHUB_REPOSITORY=owner/repo GITHUB_RUN_ID=… python scripts/lab_clock.py --revive [--dry-run]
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
    "shadow-book.yml": (60, {}),  # hourly target; never overlap an active full replay
}
ACTIVE = {"queued", "in_progress", "waiting", "pending", "requested"}
WAITING = ACTIVE - {"in_progress"}
STUCK_MIN = 60   # waiting this long with nothing of the workflow running = GitHub never started it
HANDOFF_MIN = 10  # a tick dispatched this recently is the chain's next tick on its way
CLOCK_WF = "lab-clock.yml"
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


def stuck(r: dict, rs: list[dict], now: datetime) -> bool:
    """A run that has waited STUCK_MIN while nothing of its workflow runs: GitHub never started it."""
    t = _ts(r.get("created_at"))
    return (r.get("status") in WAITING and t is not None and now - t > timedelta(minutes=STUCK_MIN)
            and not any(x.get("status") == "in_progress" for x in rs))


def plan(runs: dict[str, list[dict]], now: datetime) -> tuple[list[str], dict[str, str]]:
    """Which labs to dispatch now, and why each other one waits (pure: `runs` = latest runs on main).

    A cancelled run does not count: on this repo it is a cron run that waited behind another one and
    was replaced, so it did no work. Nor does a stuck one (see `stuck`)."""
    due, why = [], {}
    for wf, (every, _inputs) in CLOCK.items():
        rs = [r for r in runs.get(wf) or [] if r.get("conclusion") != "cancelled"]
        rs = [r for r in rs if not stuck(r, rs, now)]
        if any(r.get("status") in ACTIVE for r in rs):
            why[wf] = "a run is queued or running"
            continue
        last = max((t for r in rs if (t := _ts(r.get("created_at"))) is not None), default=None)
        if last is not None and now - last < timedelta(minutes=every):
            why[wf] = f"last run {last:%d.%m %H:%M} UTC, next after {last + timedelta(minutes=every):%H:%M} UTC"
            continue
        due.append(wf)
    return due, why


def chain_alive(runs: list[dict], now: datetime, me: str | int | None = None) -> str | None:
    """Why the chain of ticks is alive (None = it stopped): a tick running, or one dispatched within
    HANDOFF_MIN (the previous tick hands over to it). The hourly revive runs themselves never count."""
    for r in runs:
        if str(r.get("id")) == str(me) or r.get("event") == "schedule":
            continue
        t = _ts(r.get("created_at"))
        if r.get("status") == "in_progress":
            return f"tick {r.get('id')} is running"
        if r.get("status") in WAITING and t is not None and now - t <= timedelta(minutes=HANDOFF_MIN):
            return f"tick {r.get('id')} dispatched {t:%H:%M} UTC is on its way"
    return None


def _dispatch(repo: str, wf: str, inputs: dict) -> None:
    _req("POST", f"/repos/{repo}/actions/workflows/{wf}/dispatches", {"ref": "main", "inputs": inputs})


def revive(dry: bool) -> int:
    """The hourly cron run: start a new tick if the chain stopped (its next tick never started)."""
    repo = os.environ["GITHUB_REPOSITORY"]
    alive = chain_alive(latest_runs(repo, CLOCK_WF), datetime.now(UTC), os.environ.get("GITHUB_RUN_ID"))
    if alive:
        print(f"clock: alive – {alive}")
        return 0
    print("clock: no tick running – starting a new one" + (" (dry run)" if dry else ""))
    if not dry:
        _dispatch(repo, CLOCK_WF, {})
    return 0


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
            _dispatch(repo, wf, CLOCK[wf][1])
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"{wf}: dispatch failed: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    sys.exit(revive(dry_run) if "--revive" in sys.argv else main(dry_run))

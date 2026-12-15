"""Start the daily labs when their time has come (called by research-lab, every ~3 h).

GitHub's cron for this repository runs hours late or not at all (30.11–01.12.2026: the universe
screen due 03:23 started 13:58 the next day, search3 due 00:37 never started on its own, the
portfolio and intraday labs 11–13 h late), so the daily labs and their forward records missed
days. research-lab itself runs every ~3 h, started by the labs' clock (lab-clock.yml chains itself with
`workflow_dispatch`, which is reliable; scripts/lab_clock.py).
This script dispatches each daily lab once per day: when the latest slot (today's, or yesterday's
before today's slot) has passed and no run of that lab started since, and the labs it reads from
have finished their own latest slot. A weekly lab has a slot with its weekday ("Mon 04:41").
Idempotent: running it twice dispatches nothing new.

14.12.2026: the shadow book (00:23), the pattern lab (02:17) and the weekly stability scorecard
(Mon 04:41) had only their own cron – that night none of the three started. They are here now.

    GH_TOKEN=… GITHUB_REPOSITORY=owner/repo python scripts/daily_labs.py [--dry-run]
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

# workflow file → (slot UTC "HH:MM", labs whose output it reads)
LABS: dict[str, tuple[str, tuple[str, ...]]] = {
    "search3.yml": ("00:37", ()),
    "universe-screen.yml": ("03:23", ()),
    "portfolio-lab.yml": ("05:17", ("universe-screen.yml",)),
    "intraday-lab.yml": ("06:41", ("universe-screen.yml", "portfolio-lab.yml")),
    "flow-lab.yml": ("09:17", ()),
    "classic-lab.yml": ("07:53", ()),
    "shadow.yml": ("05:41", ("universe-screen.yml",)),   # MACD 12h shadow (owner, 06.12.2026), reads the screen's candles
    "shadow-stocks.yml": ("06:11", ("universe-screen.yml",)),   # stock shadow (owner, 06.12.2026), after the day's screen
    "autolab.yml": ("01:41", ()),   # Autolab (owner, 07.12.2026): lab-clock.yml starts it every 2 h; this is the daily safety net
    "shadow-book.yml": ("00:23", ()),   # Тень (owner, 13.12.2026): the best configurations trade virtually, recorded daily
    "pattern-lab.yml": ("02:17", ()),   # the owner's Pattern Engine 6.0 (13.12.2026), resumes its search daily
    "stability-scorecard.yml": ("Mon 04:41", ()),   # stability by the owner's criteria (13.12.2026), weekly
    "stability-pool.yml": ("Sun 21:11", ()),   # the pool → the shadow book's queue (owner, 15.12.2026 «Конвейер»), weekly
    "orders.yml": ("05:03", ("shadow-book.yml", "stability-scorecard.yml")),   # «Порядки преимущества» (owner, 15.12.2026)
    "context.yml": ("05:37", ("stability-scorecard.yml",)),   # «Контекст рынка и мета-фильтр» (owner, 15.12.2026)
}
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
API = "https://api.github.com"


def latest_slot(slot: str, now: datetime) -> datetime:
    """The latest slot that has passed: "HH:MM" every day, "Mon HH:MM" once a week (UTC)."""
    day, _, hhmm = slot.rpartition(" ")
    h, m = (int(x) for x in hhmm.split(":"))
    s = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if day:
        s -= timedelta(days=(now.weekday() - WEEKDAYS.index(day)) % 7)
        return s if s <= now else s - timedelta(days=7)
    return s if s <= now else s - timedelta(days=1)


def _req(method: str, path: str, body: dict | None = None) -> dict:
    r = urllib.request.Request(f"{API}{path}", method=method, data=json.dumps(body).encode() if body else None,
                               headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}",
                                        "Accept": "application/vnd.github+json", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}


def runs_since(repo: str, wf: str, since: datetime) -> list[dict]:
    created = urllib.parse.quote(f">={since:%Y-%m-%dT%H:%M:%SZ}")
    q = f"/repos/{repo}/actions/workflows/{wf}/runs?per_page=20&created={created}"
    return [r for r in _req("GET", q).get("workflow_runs", []) if r.get("conclusion") != "cancelled"]


def plan(runs: dict[str, list[dict]], now: datetime) -> tuple[list[str], dict[str, str]]:
    """Which labs to dispatch now, and why each other one waits (pure: `runs` = runs since slot)."""
    due, why = [], {}
    for wf, (_slot, deps) in LABS.items():
        if runs.get(wf):
            why[wf] = "ran since its slot"
            continue
        # a lab it reads from must have finished its own latest slot (any outcome: a failed screen
        # leaves yesterday's output, which is still better than skipping the day)
        waiting = [d for d in deps if not any(r.get("status") == "completed" for r in runs.get(d) or [])]
        if waiting:
            why[wf] = "waits for " + ", ".join(waiting)
            continue
        due.append(wf)
    return due, why


def main(dry: bool) -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    now = datetime.now(UTC)
    runs = {wf: runs_since(repo, wf, latest_slot(slot, now)) for wf, (slot, _) in LABS.items()}
    due, why = plan(runs, now)
    for wf, w in why.items():
        print(f"{wf}: {w}")
    failed = 0
    for wf in due:
        print(f"{wf}: due since {latest_slot(LABS[wf][0], now):%d.%m %H:%M} UTC – dispatching" + (" (dry run)" if dry else ""))
        if dry:
            continue
        try:  # one refused dispatch must not cost the other labs their day
            _req("POST", f"/repos/{repo}/actions/workflows/{wf}/dispatches", {"ref": "main"})
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"{wf}: dispatch failed: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main("--dry-run" in sys.argv))

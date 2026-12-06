"""The deployed Demo approvals and the dates when research candidates passed."""

from pathlib import Path

from aitrader.util import parse_dt, read_json


def snapshot(config_dir: Path) -> dict:
    doc = read_json(config_dir / "demo-approvals.json")
    return doc if isinstance(doc, dict) else {}


def pass_history(screen: dict, seed: dict | None = None) -> dict:
    """Last actual green result by immutable configuration ID, including earlier exams."""
    previous = screen.get("pass_history") or {}
    history = dict(previous)
    for exam in (seed or {}, screen):
        at = exam.get("created") or exam.get("ts")
        try:
            date = parse_dt(at)
        except (ValueError, OverflowError, OSError):
            continue
        if date is None:
            continue
        for pair, results in (exam.get("coins") or {}).items():
            for row in results or []:
                if not isinstance(row, dict) or not row.get("id") or row.get("pair") != pair or row.get("beats_luck") is not True:
                    continue
                old = parse_dt((history.get(row["id"]) or {}).get("at"))
                if old is None or date >= old:
                    history[row["id"]] = {"at": at, "run_id": exam.get("run_id"),
                                          "result": {k: v for k, v in row.items() if k != "curve"}}
    return history

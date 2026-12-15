"""The deployed Demo approvals and the dates when research candidates passed."""

from pathlib import Path

from aitrader.util import parse_dt, read_json


def snapshot(config_dir: Path) -> dict:
    doc = read_json(config_dir / "demo-approvals.json")
    return doc if isinstance(doc, dict) else {}


def roster_pairs(config_dir: Path) -> set[str]:
    """The coins of the demo roster (`approved`): only the owner's word changes them (owner, 15.12.2026 on #181:
    the learner's losing-coin rule must not close new entries on them by itself)."""
    approved = snapshot(config_dir).get("approved")
    return {str(p) for p in approved} if isinstance(approved, dict) else set()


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


def year_experiment(row: dict, doc: dict, config: dict) -> bool:
    """The owner's five exact allowances use their own route, with no research promotion."""
    from aitrader.families import demo_year

    record = doc.get("year_experiment") or {}
    exchange = config.get("exchange") or {}
    return (exchange.get("name") == "bybit" and exchange.get("demo_trading") is True
            and record.get("profile") == demo_year.PROFILE and bool(record.get("owner_decision"))
            and record.get("approved") == demo_year.APPROVED
            and row.get("admission") == "owner_demo_experiment"
            and row.get("research_status") == "failed" and row.get("beats_luck") is False
            and demo_year.to_params(row) is not None)


def atlas_experiment(row: dict, doc: dict, config: dict) -> bool:
    """The owner's Atlas 2.2 strategies (13.12.2026): exact recipes of aitrader.families.atlas, Bybit Demo only."""
    from aitrader.families import atlas, demo_year

    record = doc.get("atlas_experiment") or {}
    exchange = config.get("exchange") or {}
    return (exchange.get("name") == "bybit" and exchange.get("demo_trading") is True
            and bool(record.get("owner_decision")) and record.get("approved") == atlas.APPROVED
            and atlas.APPROVED == demo_year.ATLAS
            and row.get("admission") == "owner_demo_experiment" and row.get("family") == atlas.NAME
            and row.get("beats_luck") is False and atlas.to_params(row) is not None)

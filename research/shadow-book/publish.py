"""Research-only, fail-closed shadow publication. Never force-push."""
import argparse
import json
import runpy
import subprocess
import time
from datetime import datetime
from pathlib import Path

ROOT = Path("research/shadow-book")
FORWARD = Path("research/stage4/forward-v1.json")
FIELDS = ("id", "pair", "group", "rank", "strategy", "timeframe", "params", "exits", "frozen", "evidence")


def load(p):
    return json.loads(p.read_text())


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()


def stamp(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("timezone required")
    return t


def index(rows):
    result = {}
    for row in rows:
        k = tuple(row[f] for f in FIELDS[:4])
        if k in result:
            raise ValueError(f"duplicate frozen entry {k}")
        result[k] = row
    return result


def valid_record(row, end):
    if row.get("error"):
        return row.get("last_good")
    if "fwd" not in row:
        raise ValueError("missing forward record")
    return {**row, "end": row.get("through", end)}


def validate(book, old, new):
    b, n = index(book["entries"]), index(new["strategies"])
    if b.keys() != n.keys():
        raise ValueError("candidate does not cover the current frozen book")
    if new["created"] != book["created"]:
        raise ValueError("book creation mismatch")
    for k, row in n.items():
        if any(row.get(f) != b[k].get(f) for f in FIELDS):
            raise ValueError(f"frozen recipe changed: {k}")
        rec = valid_record(row, new["end"])
        terminal = row.get("terminal")
        if terminal:
            if row.get("status") != "архив: делистинг" or not row.get("error") or "nominated" in row:
                raise ValueError(f"terminal contract still eligible: {k}")
            if terminal.get("complete"):
                if rec is None or stamp(rec["end"]) != stamp(terminal["at"]):
                    raise ValueError(f"incomplete terminal record: {k}")
                if bool(rec["fwd"]["open"]) != terminal["settlement_pending"]:
                    raise ValueError(f"terminal settlement status mismatch: {k}")
                if any(t.get("exit", 0) > terminal["end"] for t in rec["trade_history"]):
                    raise ValueError(f"trade beyond delisting: {k}")
        if rec is not None:
            if stamp(rec["end"]) > stamp(new["end"]):
                raise ValueError(f"record beyond endpoint: {k}")
            if not isinstance(rec.get("trade_history"), list):
                raise ValueError(f"missing trade history: {k}")
            trades = rec["trade_history"]
            if rec["fwd"]["n"] != len(trades):
                raise ValueError(f"closed trade count mismatch: {k}")
    if not old:
        return
    if stamp(new["end"]) < stamp(old["end"]):
        raise ValueError("global endpoint regression")
    for k, row in index(old["strategies"]).items():
        if k not in n:
            raise ValueError(f"lost frozen record: {k}")
        a, z = valid_record(row, old["end"]), valid_record(n[k], new["end"])
        if a is None:
            continue
        if z is None or stamp(z["end"]) < stamp(a["end"]):
            raise ValueError(f"lost last valid record: {k}")
        h = a.get("trade_history", [])
        prefix = z.get("trade_history", [])[:len(h)]
        if len(prefix) != len(h) or any(
            ({f: v for f, v in current.items() if f != "exit_details" or f in prior}) != prior
            for prior, current in zip(h, prefix, strict=True)
        ):
            raise ValueError(f"closed trade history changed: {k}")


def git(*args, check=True):
    return subprocess.run(["git", *args], check=check, text=True)


def update_forward(new, native):
    if not native.is_dir() or not FORWARD.is_file():
        return
    try:
        from research.stage4.forward import forward, verify_prefix

        previous = load(FORWARD)
        if previous["status"] == "complete":
            return
        result = forward(new, native, load(FORWARD.with_name("protocol-v1.json")))
        verify_prefix(previous, result)
    except (ImportError, KeyError, TypeError, OSError, ValueError) as exc:
        print(f"::warning title=Stage 4 forward paused::{exc}")
        return
    FORWARD.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    git("add", str(FORWARD))
    print("Stage 4 forward", result["status"], result["source_through"])


def publish(candidate, message):
    # Candidate lives outside the disposable Git worktree, including across retries.
    state = (candidate / "state.json").read_bytes()
    report = (candidate / "REPORT.md").read_bytes()
    new = json.loads(state)
    if not report.strip():
        raise ValueError("empty report")
    git("config", "user.name", "shadow-book")
    git("config", "user.email", "actions@users.noreply.github.com")
    for attempt in range(5):
        git("fetch", "--no-tags", "origin", "main")
        git("reset", "--hard", "FETCH_HEAD")
        archive = ROOT / "archive.json"
        previous = archive if archive.exists() else ROOT / "state.json"
        old = load(previous) if previous.exists() else None
        validate(load(ROOT / "book.json"), old, new)
        # Publication must use the projection on the branch being updated.
        # A computation started before a UI fix can finish after that fix lands.
        projection = runpy.run_path(str(ROOT / "compact.py"))
        compact = json_bytes(projection["build"](new))
        public = json_bytes(projection["public_view"](new))
        archive.write_bytes(state)
        (ROOT / "state.json").write_bytes(public)
        (ROOT / "REPORT.md").write_bytes(report)
        (ROOT / "compact.json").write_bytes(compact)
        git("add", str(archive), str(ROOT / "state.json"), str(ROOT / "REPORT.md"), str(ROOT / "compact.json"))
        update_forward(new, candidate.parent / "native")
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            print("Already published")
            return
        git("commit", "-m", message)
        if git("push", "origin", "HEAD:main", check=False).returncode == 0:
            print("Published", new["end"], len(new["strategies"]))
            return
        time.sleep(3 * (attempt + 1))
    raise RuntimeError("publication retries exhausted; candidate retained as artifact")


def self_test():
    from copy import deepcopy
    entry = dict(id="x", pair="X", group="A", rank=1, strategy="s",
                 timeframe="1h", params={}, exits={}, frozen="2026-12-15T00:00:00Z", evidence={})
    b = {"created": entry["frozen"], "entries": [entry]}
    def doc(hour, trades):
        end = f"2026-12-16T{hour}:00:00Z"
        return {"created": b["created"], "end": end, "strategies": [
            {**entry, "through": end, "fwd": {"n": len(trades)}, "trade_history": trades}]}
    a, z = doc("17", [{"exit": 1}]), doc("18", [{"exit": 1}, {"exit": 2}])
    validate(b, a, z)
    validate(b, z, z)
    richer = deepcopy(z)
    richer["strategies"][0]["trade_history"][0]["exit_details"] = {"reference": 8}
    validate(b, a, richer)
    try:
        validate(b, richer, z)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted removal of published execution details")
    stale = deepcopy(z)
    stale["strategies"][0] = {**entry, "error": "missing data", "last_good":
        {"end": a["end"], "fwd": {"n": 1}, "trade_history": [{"exit": 1}]}}
    validate(b, a, stale)
    for broken in [doc("16", [{"exit": 1}]), doc("18", []), doc("18", [{"exit": 3}])]:
        try:
            validate(b, a, broken)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted invalid history")
    for mutation in ("missing", "duplicate", "recipe", "error"):
        broken = deepcopy(z)
        rows = broken["strategies"]
        if mutation == "missing": rows.clear()
        elif mutation == "duplicate": rows.append(rows[0])
        elif mutation == "recipe": rows[0]["params"] = {"changed": 1}
        else: rows[0] = {**entry, "error": "missing"}
        try:
            validate(b, a, broken)
        except ValueError:
            pass
        else:
            raise AssertionError(mutation)
    print("9 shadow publication validation cases passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", nargs="?", type=Path)
    parser.add_argument("--message", default="shadow-book: publish forward record [skip ci]")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    else:
        publish(args.candidate, args.message)

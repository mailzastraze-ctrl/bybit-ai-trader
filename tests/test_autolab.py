"""Autolab – the autonomous research lab (docs/AUTOLAB.md).

What the owner's patch requires to be proven, each with a test:
* no look-ahead in any condition or compiled genome (with a negative control that must be caught);
* the learner never learns from the sealed holdout or the forward record;
* a cycle survives an interruption: the restarted shard repeats nothing and loses nothing, `learn` never counts twice;
* the same state and seed give the same plan and the same results (reproducible);
* on markets without any edge the whole pipeline finds nothing strong (no false proof of profitability);
* the learner really steers the search (the plan changes with what it learnt) and finds a planted edge;
* the gates are not weaker than the project's existing ones, and the lab never touches the trading code.
"""

from __future__ import annotations

import gzip
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AUTO = ROOT / "screener" / "auto"
node = pytest.mark.skipif(shutil.which("node") is None or not AUTO.exists() or not (ROOT / "research" / "auto" / "protocol.json").exists(),
                          reason="node, screener/auto or research/auto not available (Freqtrade image)")
repo = pytest.mark.skipif(not (ROOT / "research" / "auto" / "protocol.json").exists() or not (ROOT / ".github").exists(),
                          reason="the repository's research/ and .github/ are not mounted (Freqtrade image)")


def js(*args, cwd=None) -> dict:
    out = subprocess.run(["node", str(AUTO / "selftest.js"), *args], capture_output=True, text=True, check=True, cwd=cwd)
    return json.loads(out.stdout.strip().splitlines()[-1])


def cyc(*args) -> str:
    out = subprocess.run(["node", str(AUTO / "cycle.js"), *map(str, args)], capture_output=True, text=True, check=True, cwd=ROOT)
    return out.stdout


def memory_keys(state: Path) -> list[str]:
    keys = []
    for f in sorted((state / "memory").glob("*.jsonl.gz")):
        keys += [json.loads(x)["k"] for x in gzip.decompress(f.read_bytes()).decode().splitlines() if x]
    return keys


@node
def test_no_lookahead_in_any_condition_or_genome():
    r = js("lookahead")
    assert r["control_caught"], "the harness must catch a condition that peeks one candle ahead"
    assert r["checked"] > 400
    assert r["n_bad"] == 0, r["bad"]


@node
def test_learner_never_sees_holdout_or_forward():
    assert js("blind")["same"]


@pytest.fixture(scope="module")
def synth(tmp_path_factory):
    d = tmp_path_factory.mktemp("autolab-data")
    js("synth", str(d), "3", "edge")
    return d


@node
def test_cycle_resume_idempotent_and_reproducible(synth, tmp_path):
    state = tmp_path / "state"
    plan = tmp_path / "plan.json"
    cyc("plan", "--state", state, "--out", plan, "--budget", 60, "--shards", 1, "--plan-data", synth)
    p = json.loads(plan.read_text())
    assets = p["shards"]["0"]
    assert len(assets) == 3 and sum(len(j["items"]) for j in assets) >= 50
    # the same state and seed give the same plan
    plan2 = tmp_path / "plan2.json"
    cyc("plan", "--state", state, "--out", plan2, "--budget", 60, "--shards", 1, "--plan-data", synth)
    p2 = json.loads(plan2.read_text())
    assert [x["k"] for j in p["shards"]["0"] for x in j["items"]] == [x["k"] for j in p2["shards"]["0"] for x in j["items"]]
    # uninterrupted shard
    full = tmp_path / "full" / "res-0.json"
    full.parent.mkdir()
    cyc("shard", "--plan", plan, "--shard", 0, "--data", synth, "--out", full, "--workers", 2)
    a = json.loads(full.read_text())
    # interrupted shard: the checkpoint holds the first finished asset only, then the shard is started again
    cut = tmp_path / "cut" / "res-0.json"
    cut.parent.mkdir()
    first = (full.parent / "res-0.json.partial.jsonl").read_text().splitlines()[0]
    (cut.parent / "res-0.json.partial.jsonl").write_text(first + "\n")
    cyc("shard", "--plan", plan, "--shard", 0, "--data", synth, "--out", cut, "--workers", 2)
    b = json.loads(cut.read_text())
    assert b["resumed"] == 1

    def recs(x):
        return sorted((r["k"], r["stage"], r.get("why")) for asset in x["assets"] for r in asset["recs"])
    assert recs(a) == recs(b), "a resumed shard must give exactly the uninterrupted results (reproducible, no loss, no repeat)"
    # learn twice: the second time is a no-op; no key twice in memory
    res = tmp_path / "cut"
    out1 = cyc("learn", "--state", state, "--plan", plan, "--results", res)
    out2 = cyc("learn", "--state", state, "--plan", plan, "--results", res)
    assert "already ingested" in out2 and "already ingested" not in out1
    keys = memory_keys(state)
    assert len(keys) == len(set(keys)) == len(recs(a))
    ledger = json.loads((state / "ledger.json").read_text())
    assert len(ledger["cycles"]) == 1
    # the next plan never repeats an evaluated genome
    plan3 = tmp_path / "plan3.json"
    cyc("plan", "--state", state, "--out", plan3, "--budget", 60, "--shards", 1, "--plan-data", synth)
    nxt = {x["k"] for j in json.loads(plan3.read_text())["shards"]["0"] for x in j["items"]}
    assert not nxt & set(keys)


@node
def test_null_markets_give_no_strong_strategy(tmp_path):
    data = tmp_path / "null"
    js("synth", str(data), "4")
    state = tmp_path / "state"
    cyc("local", "--state", state, "--data", data, "--report", tmp_path / "rep", "--budget", 160, "--cycles", 2, "--workers", 2,
        "--nullsFirst", 100, "--nullsMore", 300)
    hold = json.loads((state / "holdout.json").read_text())
    assert not [h for h in hold if h["verdict"]["level"] in ("strong", "very_strong")], hold
    summary = json.loads((tmp_path / "rep" / "summary.json").read_text())
    assert summary["totals"]["levels"].get("strong", 0) == 0 and summary["totals"]["levels"].get("very_strong", 0) == 0
    assert (tmp_path / "rep" / "REPORT.md").read_text().startswith("# Автолаб")


@node
def test_learner_steers_the_search_and_finds_a_planted_edge(synth, tmp_path):
    state = tmp_path / "state"
    cyc("local", "--state", state, "--data", synth, "--report", tmp_path / "rep", "--budget", 200, "--cycles", 4, "--workers", 2,
        "--nullsFirst", 100, "--nullsMore", 300)
    learner = json.loads((state / "learner.json").read_text())
    ledger = json.loads((state / "ledger.json").read_text())
    # the pattern miner found the planted regularity and handed it to the learner
    assert learner["patterns"]["EDGE/USDT:USDT"].get("streak", 0) >= 2
    # the learner changes what is planned: the same seed from a learnt state and from a fresh state differ
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    cyc("plan", "--state", state, "--out", a, "--budget", 200, "--shards", 1, "--seed", 77, "--plan-data", synth)
    cyc("plan", "--state", tmp_path / "fresh", "--out", b, "--budget", 200, "--shards", 1, "--seed", 77, "--plan-data", synth)
    ga = [x["grp"] for j in json.loads(a.read_text())["shards"]["0"] for x in j["items"]]
    gb = [x["grp"] for j in json.loads(b.read_text())["shards"]["0"] for x in j["items"]]
    assert "transfer" in ga and "transfer" not in gb
    # guided experiments beat the blind control on the same data
    g = sum(c["groups"]["guided"]["r2"] for c in ledger["cycles"])
    c = sum(c["groups"]["control"]["r2"] for c in ledger["cycles"])
    assert g > c
    # and the planted edge reaches the sealed holdout and passes it
    hold = json.loads((state / "holdout.json").read_text())
    found = [h for h in hold if h["pair"].startswith("EDGE") and h["verdict"]["level"] in ("strong", "very_strong")]
    assert found, "the planted edge (a bounce after three down closes) must be found"
    assert not [h for h in hold if not h["pair"].startswith("EDGE") and h["verdict"]["level"] in ("strong", "very_strong")]
    # every passed candidate has an evidence package
    for h in found:
        pkg = json.loads((tmp_path / "rep" / "evidence" / f"{h['k']}.json").read_text())
        assert pkg["holdout"]["trades"] and pkg["gates"] and pkg["hypothesis"]["lineage"]


@repo
def test_gates_not_weaker_than_the_projects():
    p = json.loads((ROOT / "research" / "auto" / "protocol.json").read_text())
    s = p["holdout"]["strong"]
    # the project's «сильная»: ≥ 20 trades, in profit, profit ÷ loss ≥ 1.3, luck chance ≤ 1 % (claude/reports/2026-12-07-top-all.md)
    assert s["trades"] >= 20 and s["net_gt"] >= 0 and s["pf"] >= 1.3 and s["p_null"] <= 0.01
    # and more on top: deflated Sharpe, bootstrap, cost stress, ruin
    assert s["dsr_tv"] >= 0.95 and s["boot_lo_gt"] >= 0 and s["stress_net_gt"] >= 0 and s["ruin_1x"] <= 0.05
    r = p["rungs"]
    assert r["R1"]["trades"] >= 30 and r["R1"]["pf"] >= 1.25 and r["R1"]["dd"] <= 35 and r["R1"]["blocks_positive"] == 3
    assert r["R2"]["null_tv"]["p_max"] <= 0.1 and r["R2"]["pbo_max"] <= 0.5
    assert p["holdout"]["learner_blind"] and p["research_only"]


@repo
def test_lab_never_touches_trading():
    for f in AUTO.glob("*.js"):
        txt = f.read_text()
        assert "src/" not in txt and "'ft'" not in txt, f
        if "'config'" in txt or "config/" in txt:   # only the champions are read, for the comparison in the evidence packages
            assert f.name == "cycle.js" and "demo-approvals.json" in txt and "writeFileSync(path.join(ROOT, 'config'" not in txt
    lines = (ROOT / "research" / "archive" / "workflows" / "autolab.yml").read_text().splitlines()
    for i, line in enumerate(lines):   # the main repository gets research/auto only; `git add -A` is the state's own repo
        if "git add" in line:
            assert "research/auto" in line or (line.strip() == "git add -A" and any("cd work/state" in x for x in lines[max(0, i - 6):i])), line
    out = subprocess.run(["python", str(ROOT / "scripts" / "trading_fingerprint.py"), "--root", str(ROOT)], capture_output=True, text=True, check=True)
    fp = json.loads(out.stdout)
    assert fp["files"] > 50 and len(fp["digest"]) == 64 and fp["facts"]["MAX_LEVERAGE"] == 1.0


@node
def test_data_quality_trims_a_long_hole_and_rejects_bad_data(tmp_path):
    h = 3600_000
    t0 = 1_600_000_000_000 // h * h
    ts = [t0 + i * h for i in range(24 * 500)] + [t0 + (24 * 520 + i) * h for i in range(24 * 450)]   # a 20-day hole
    px = [10 + (i % 50) * 0.01 for i in range(len(ts))]
    doc = {"t": ts, "o": px, "h": [p * 1.01 for p in px], "l": [p * 0.99 for p in px], "c": px, "v": [1.0] * len(ts), "pair": "X/USDT:USDT"}
    (tmp_path / "X_USDT_USDT__recent.json").write_text(json.dumps(doc))
    bad = dict(doc, c=[p * (3 if i == 15000 else 1) for i, p in enumerate(px)], pair="Y/USDT:USDT")
    bad["c"][16000] = -1
    (tmp_path / "Y_USDT_USDT__recent.json").write_text(json.dumps(bad))
    js_code = ("const D=require(process.argv[1]);const a=D.loadAsset(process.argv[2],'X/USDT:USDT'),b=D.loadAsset(process.argv[2],'Y/USDT:USDT');"
               "console.log(JSON.stringify({a:a.quality,from:a.from,b:b.quality}))")
    out = json.loads(subprocess.check_output(["node", "-e", js_code, str(AUTO / "data.js"), str(tmp_path)], text=True))
    assert out["a"]["ok"] and out["a"]["trimmed"]["gap_days"] == 20 and out["from"] == ts[24 * 500]
    assert not out["b"]["ok"] and "non-positive price" in out["b"]["why"]


@node
def test_exam_statistics_and_resume_with_missing_holdout():
    subprocess.run(["node", "--test", str(AUTO / "upgrade.test.js")], check=True, cwd=ROOT)

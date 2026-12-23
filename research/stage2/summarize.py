"""Keep all observed paths, rejected cases, raw timings, and recipe digests."""
import gzip
import json
import sys
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
LABS = {
    "atlas": ("Atlas", "Обучение, шаги Walk-Forward и проверка соседних параметров."),
    "auto": ("Автолаб", "R1 и пороги сделок, PF и прибыли на валидации V. Полный R2 здесь не запускался."),
    "pattern": ("Patternlab", "Поисковый порог с минимальной частотой 15 сделок в месяц и PF 1,2."),
}


def load(path):
    return json.loads(path.read_text())


def save(path, report):
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def by_version(rows, cases, timing):
    scores = {}
    for scenario in ("null", "continuation", "reversal"):
        subset = [r for r in rows if cases[r["key"]]["scenario"] == scenario]
        markets = sum(bool(r["discoveries"]) for r in subset)
        extra = 0
        for row in subset:
            if scenario == "null":
                break
            partner = next(r for r in rows if r["key"] == row["key"].removesuffix(scenario) + "null")
            hit = {r["id"] for r in row["discoveries"]}
            no_effect = {r["id"] for r in partner["discoveries"]}
            extra += bool(hit - no_effect)
        scores[scenario] = {"markets": markets, "total": len(subset), "rate": markets / len(subset),
                            "candidates": sum(len(r["discoveries"]) for r in subset)}
        if scenario != "null":
            scores[scenario]["markets_with_extra_candidate"] = extra
    return dict(ms=round(median(timing), 2), tested=sum(r["tested"] for r in rows),
                families=median(r["families"] for r in rows), scenarios=scores)


def summarize(directory, exact):
    source = load(directory / "cases.json")
    cases = {case["key"]: case for case in source}
    evidence = {"cases": source, "measurements": {}}
    summary = []
    for kind, (name, gate) in LABS.items():
        runs = {arm: load(directory / f"{kind}-{arm}.json") for arm in ("old1", "new1", "new2", "old2")}
        first = {}
        medians = {}
        for arm in ("old", "new"):
            a, b = runs[arm + "1"], runs[arm + "2"]
            assert set(cases) == {r["key"] for r in a}
            assert [(r["key"], r["digest"]) for r in a] == [(r["key"], r["digest"]) for r in b]
            first[arm] = a
            medians[arm] = by_version(a, cases, [r["ms"] for r in a + b])
        same = sum(a["digest"] == b["digest"] for a, b in zip(first["old"], first["new"], strict=True))
        if exact and kind in ("atlas", "auto"):
            assert same == len(cases)
        summary.append({"name": name, "gate": gate, **medians, "identical_cases": same})
        evidence["measurements"][kind] = runs
    evidence["summary"] = summary
    return summary, evidence


def main():
    dense_path, pilot_path = map(Path, sys.argv[1:])
    dense, raw = summarize(dense_path, exact=True)
    _, pilot = summarize(pilot_path, exact=False)
    kernel = load(dense_path / "autolab-kernel.json")
    calendar = load(dense_path / "autolab-calendar.json")
    for name, data in (("synthetic-dense", raw), ("synthetic-pilot", pilot)):
        content = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
        (HERE / (name + ".json.gz")).write_bytes(gzip.compress(content, mtime=0))
    save(HERE / "autolab-kernel.json", kernel)
    save(HERE / "autolab-calendar.json", calendar)
    save(HERE.parents[1] / "src/aitrader/data/stage2-validation.json", {
        "baseline": "0d171c2d1b6940fa8d732d88ec75efea46078710",
        "cases_per_scenario": 12, "labs": dense,
        "calendar_ms": {arm: round(median(r[arm]["ms"] for r in calendar["runs"]), 2) for arm in ("old", "new")},
    })


if __name__ == "__main__":
    main()

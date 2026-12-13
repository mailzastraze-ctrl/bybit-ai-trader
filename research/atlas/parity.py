"""Research only: the bot's Atlas family (src/aitrader/families/atlas.py) against the Go engine on real history.

1. exact turnover – every signal of the whole history must be the same;
2. the bot's turnover (volume × typical price, Freqtrade has no quote turnover) – how many signals change;
3. the live window – the bot sees only its last 720/1000 15m candles: every Go signal of the last year and
   3,000 random candles are recomputed on that window alone.
Writes research/atlas/parity.json."""
import gzip, json, pathlib, random, sys, time
import pandas as pd

sys.path.insert(0, str(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "src")))
from aitrader.families import atlas as A  # noqa: E402

exam = json.loads(pathlib.Path("research/atlas/exam.json").read_text())
out = {"family_file": A.__file__, "results": []}
for res in exam["results"]:
    sym = res["symbol"]
    recipe = next(r for r in A.RECIPES if r.atlas_id == res["id"])
    c = json.loads(gzip.open(f"work/atlas-data/{sym}.json.gz").read())
    df = pd.DataFrame({"date": pd.to_datetime(c["T"], unit="ms", utc=True), "open": c["O"], "high": c["H"],
                       "low": c["L"], "close": c["C"], "volume": c["V"], "quote": c["Q"]})
    ms = df["date"].map(lambda x: int(x.timestamp() * 1000)).to_numpy()
    go = set(res["signals"])

    def entries(frame):
        s = A.recipe_signals(frame, recipe)["sig"].to_numpy()
        return set(int(t) + 15 * 60000 for t in ms[: len(frame)][s]) if len(frame) == len(df) else s

    t0 = time.time()
    exact = entries(df)
    approx = entries(df.drop(columns=["quote"]))
    row = {"symbol": sym, "id": recipe.id, "atlas_id": res["id"], "go": len(go), "exact": len(exact),
           "exact_only_go": sorted(go - exact)[:10], "exact_only_bot": sorted(exact - go)[:10],
           "exact_equal": exact == go, "approx": len(approx), "approx_changed": len(approx ^ go),
           "approx_changed_pct": round(100 * len(approx ^ go) / max(1, len(go)), 2),
           "approx_examples": sorted(approx ^ go)[-6:]}
    # live window: the signal on the last candle only, from the last `w` candles
    year = ms[-1] - 365 * 86400000
    idx_of = {int(t): i for i, t in enumerate(ms)}
    probes = sorted({idx_of[t - 15 * 60000] for t in go if t >= year and (t - 15 * 60000) in idx_of})
    rng = random.Random(13)
    cand = [i for i in range(len(df)) if ms[i] >= year]
    probes = sorted(set(probes) | set(rng.sample(cand, min(3000, len(cand)))))
    for w in (720, 1000):
        bad, checked = [], 0
        for i in probes:
            if i + 1 < w:
                continue
            part = df.iloc[i + 1 - w: i + 1].drop(columns=["quote"]).reset_index(drop=True)
            s = A.recipe_signals(part, recipe)["sig"].to_numpy()
            full = (int(ms[i]) + 15 * 60000) in approx
            checked += 1
            if bool(s[-1]) != full:
                bad.append(int(ms[i]))
        row[f"live{w}"] = {"checked": checked, "differ": len(bad), "examples": bad[:6]}
    row["seconds"] = round(time.time() - t0, 1)
    out["results"].append(row)
    print(json.dumps(row), flush=True)
pathlib.Path("research/atlas/parity.json").write_text(json.dumps(out, indent=1))

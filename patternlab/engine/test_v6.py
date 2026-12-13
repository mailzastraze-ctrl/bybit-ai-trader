"""Regression coverage for reported data failures, new search and Pine/report exports."""
import json
import sqlite3
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import numpy as np

import engine
from discovery import assess, evaluate_all
from indicators import columns
from pine_export import ALPHABET, encode_signals, supported_feature
from regression_test import fixture
from results import data_for, frozen_signals, generate_pine, period_report, trade_csv, write_pine
from search_space import seeds


def snapshot_repair(folder):
    t, a = fixture(folder, 4200)
    first = int(t[0])
    missing = int(t[816])
    known_funding = [(int(ts), 1e-5) for ts in t[::8]]
    empty = []
    with sqlite3.connect(folder/"market.sqlite") as db:
        db.execute("UPDATE meta SET v=? WHERE k='launch'", (str(first-40*3_600_000),))
        db.execute("UPDATE candles SET l=-1 WHERE t=?", (missing,))
        db.execute("DELETE FROM funding WHERE t=?", (missing,))

    def fake(path, params, stop):
        if path.endswith("kline"):
            lo, hi = params["start"], params["end"]
            if lo <= missing <= hi and not empty:
                empty.append(missing)
                return {"list": []}
            hit = np.flatnonzero((t >= lo) & (t <= hi))
            return {"list": [[str(t[i]), *map(str,a[i])] for i in reversed(hit)]}
        assert path.endswith("/funding/history"), path
        lo, hi = params["startTime"], params["endTime"]
        return {"list": [{"fundingRateTimestamp": str(ts), "fundingRate": str(r)}
                         for ts, r in known_funding if lo <= ts <= hi]}

    stop = threading.Event()
    stop.wait = lambda _: False
    with patch("engine.api", fake):
        _, loaded, prices, funding, digest, _ = engine.download("AAAUSDT", "60", stop, lambda _: None)
    np.testing.assert_array_equal(loaded, t)
    np.testing.assert_array_equal(prices, a)
    assert funding[816] == known_funding[102][1]
    assert empty and json.loads((folder/"coverage.json").read_text())["starts_after_listing"]
    # A cache can be opened offline, even with conflicting vendor listing metadata.
    with patch("engine.api", side_effect=AssertionError("Called network on complete snapshot")):
        assert engine.download("AAAUSDT", "60", stop, lambda _: None)[4] == digest
    return stop


def manage_search(folder, stop):
    args = ("AAAUSDT", "60", 5.5, 3., 15., 1.2, 2, stop, lambda _: None)
    with patch("engine.api", side_effect=AssertionError("Unexpected network")):
        r = engine.Research(*args)
        atr = r.atr
        lead = {name: x.to_numpy() for name, x in columns(r.a, atr)}
        cut = r.train
        prefix = dict(columns(r.a[:cut], atr[:cut]))
        for name, values in lead.items():
            np.testing.assert_allclose(values[:cut], prefix[name], equal_nan=True)
            assert supported_feature(name), name
        config = list(seeds(r))
        assert len(config) > 1200 and len({c[11] for c in config}) >= 10
        sample = np.array(config[:10], dtype=np.int64)
        batch = evaluate_all(r.a, r.X, r.Q, r.atr, r.funding, sample, r.bounds, r.cost)
        for i, c in enumerate(sample):
            for j, (lo, hi) in enumerate(zip(r.bounds[:-1], r.bounds[1:])):
                m, _ = engine.simulate(r.a, r.X, r.Q, r.atr, r.funding, c, lo, hi, r.cost)
                np.testing.assert_array_equal(batch[i,j], m)
        r.discover(lambda *_: None, 12)
        key = "seed_v6_" + r.family_key
        row = lambda: int(r.db.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()[0])
        offset = row()
        assert offset >= 6
        r.close()

        r = engine.Research(*args)
        assert row() == offset
        r.discover(lambda *_: None, 10)
        assert row() > offset and r.total == 22
        p = r.display_packets(preview=False)[0]
        result = period_report(p, "selection", engine.DATA)
        assert len(result["trades"]) == int(result["metrics"][0]) == sum(x[1] for x in result["months"])
        assert all(np.diff(result["curve"][0]) >= 0)
        assert len(trade_csv(result).splitlines()) == len(result["trades"])+1
        try:
            period_report(p,"holdout",engine.DATA)
        except ValueError as exc:
            assert "закрыт" in str(exc)
        else:
            raise AssertionError("Opened holdout from the report tab")
        oi = r.names.index("OI change 6")
        cfg = [1,1,oi,6,1,0,0,0,0,0,0,6,150,250,0,1]
        old = r.packet(engine.config_key(cfg), 0., p["metrics"])
        text, is_replay = generate_pine(old, engine.DATA)
        assert is_replay and "Historical replay." in text and "input.time" not in text
        t, _, _, X, Q, a, c = data_for(old, engine.DATA)
        flags = frozen_signals(X, Q, a, c, r.train, r.lock)
        expected = np.asarray([i+r.train+c[11]<r.lock and engine.matches(X,Q,c,i+r.train)
                    and not engine.matches(X,Q,c,i+r.train-1) for i in range(r.lock-r.train)])
        np.testing.assert_array_equal(flags, expected)
        encoded = encode_signals(flags)
        decoded = [bool(ALPHABET.index(encoded[i//6]) & 1 << (i%6)) for i in range(len(flags))]
        np.testing.assert_array_equal(decoded, expected)
        assert "array.from(" in text and encoded in text
        script, path, replay = write_pine(old, engine.DATA)
        assert replay and path.suffix == ".pine" and path.read_text(encoding="utf-8") == script
        r.close()


def ranking():
    sparse = np.asarray([[16, 10, 99., .06, .12, .06, 0., 0., 12, 8, .5]] * 4)
    active = np.asarray([[85, 53, 1.38, .11, .13, .10, 0., 0., 70, 42, .5]] * 4)
    months = [5, 2, 2, 2]
    assert assess(active, months, 15, 1.2)[0] > assess(sparse, months, 15, 1.2)[0]
    assert assess(sparse, months, 15, 1.2)[1] == 0


def main():
    ranking()
    with tempfile.TemporaryDirectory() as tmp, patch("engine.DATA", Path(".")):
        engine.DATA = Path(tmp)
        folder = engine.DATA/"AAAUSDT_60"
        stop = snapshot_repair(folder)
        manage_search(folder, stop)
    print("PASS 6.0: verified late start, corrupt/temporary candles, funding repair, cache reuse, causal features,"
          " simulator parity, search ranking and resume, sealed holdout, dated reports and Pine replay")


if __name__ == "__main__":
    main()

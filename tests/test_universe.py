"""Every Bybit asset with its own best strategy (owner, 29.11.2026): the universe screen, the
coin desks of experiment 2, every TradFi perpetual in the lane, and the demo-host guard."""

import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest

from aitrader import demoguard, observe, tradfi
from aitrader import desks as D
from aitrader.lab import apply_universe
from aitrader.lifecycle import Lifecycle
from aitrader.registry import Registry
from aitrader.research import universe as U
from aitrader.settings import Settings
from aitrader.util import iso, utcnow

ROOT = Path(__file__).resolve().parents[1]
DAY = 86_400_000
NOW = 1_800_000_000_000


def test_universe_merge_requires_unique_complete_shards(tmp_path):
    raw = {"series": 6, "decoys": 3, "survivors": [], "decoy_scores": []}
    (tmp_path / "raw-0.json").write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="missing.*raw-1.json"):
        U.load_screen_shards(tmp_path, 2)
    (tmp_path / "raw-1.json").write_text(json.dumps(raw | {"decoys": 0}))
    with pytest.raises(ValueError, match="invalid universe shard raw-1.json"):
        U.load_screen_shards(tmp_path, 2)
    (tmp_path / "raw-1.json").write_text(json.dumps(raw))
    assert U.load_screen_shards(tmp_path, 2) == [raw, raw]
    duplicate = tmp_path / "duplicate"
    duplicate.mkdir()
    (duplicate / "raw-0.json").write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="duplicate universe shard"):
        U.load_screen_shards(tmp_path, 2)


def test_incomplete_and_stale_import_keep_the_current_roster(tmp_path):
    s = Settings(data_dir=tmp_path)
    reg = Registry(s.registry_path)
    current = {"run_id": "250", "coins": {"MNT/USDT:USDT": [{"id": "incumbent"}]}}
    reg.kv_set("universe_screen", current)
    assert apply_universe(s, reg, {"run_id": "260", "stats": {"shards": 11, "expected_shards": 12}}) == {
        "skipped": "incomplete_shards",
    }
    assert apply_universe(s, reg, {"run_id": "249"}) == {"skipped": "older_run"}
    assert reg.kv_get("universe_screen") == current


def test_closed_candles_only_even_when_a_restored_cache_contains_a_forming_bar(tmp_path):
    coin = {"pair": "MNT/USDT:USDT", "symbol": "MNTUSDT"}
    interval = U.TIMEFRAMES["2h"] * 60_000
    forming = NOW // interval * interval
    f = tmp_path / U.series_file(coin["pair"], "2h")
    f.write_text(json.dumps({"t": [forming - interval, forming], **{k: [1, 2] for k in "ohlcv"}}))
    assert U.download(None, coin, "2h", tmp_path, NOW) == 1
    assert json.loads(f.read_text())["t"] == [forming - interval]


def inst(sym, base, days, **kw):
    return {"symbol": sym, "baseCoin": base, "quoteCoin": "USDT", "settleCoin": "USDT", "contractType": "LinearPerpetual",
            "status": "Trading", "launchTime": str(NOW - days * DAY), **kw}


def test_instruments_split_into_screened_crypto_and_tradfi():
    doc = U.classify([inst("BTCUSDT", "BTC", 2400), inst("NEWUSDT", "NEW", 200), inst("USDCUSDT", "USDC", 2000),
                      inst("NVDAUSDT", "NVDA", 200, marketRegion="US", underlyingTicker="NVDA", fullName="Nvidia Corp"),
                      inst("XAUUSDT", "XAU", 250), inst("SPXUSDT", "SPX", 1000),  # SPX6900: a memecoin, screened as crypto
                      inst("BTCPERP", "BTC", 2400, quoteCoin="USDC", settleCoin="USDC"),
                      inst("ETHUSDT-26DEC", "ETH", 2400, contractType="LinearFutures")], NOW, shards=4)
    assert [c["pair"] for c in doc["crypto"]] == ["BTC/USDT:USDT", "SPX/USDT:USDT"]
    assert all(0 <= c["shard"] < 4 and c["shard"] == U.shard_of(c["symbol"], 4) for c in doc["crypto"])
    assert {t["pair"]: (t["kind"], t["region"]) for t in doc["tradfi"]} == {
        "NVDA/USDT:USDT": ("stock", "US"), "XAU/USDT:USDT": ("metal", "")}
    assert doc["skipped"] == {"stable": 1, "young": 1, "other": 2}


def test_candles_merge_incrementally_sorted_unique_and_trimmed():
    old = {"t": [1, 2, 3], "o": [1, 1, 1], "h": [2, 2, 2], "l": [0, 0, 0], "c": [1, 1, 1], "v": [5, 5, 5]}
    d = U.merge_rows(old, [["4", "2", "3", "1", "2.5", "7", "x"], ["3", "9", "9", "9", "9", "9"], ["bad"]], since_ms=2)
    assert d["t"] == [2, 3, 4] and d["c"] == [1, 9.0, 2.5] and len(d["o"]) == len(d["v"]) == 3


def test_target_decoy_acceptance_over_all_shards():
    real = [{"pair": f"C{i}", "score": float(s)} for i, s in enumerate([10, 9, 8, 7, 6, 5, 4, 3, 2, 1])]
    # 2 decoy copies: luck share at k accepted = (#decoys ≥ score / 2) / k
    acc = U.accept(real, [9.5, 6.5, 6.2, 4.5, 4.2, 3.1, 2.2, 2.1], decoys=2, q=0.2)
    # k=4 (score 7): 1 decoy ≥ 7 over 2 copies → 0.5 / 4 = 0.125 ≤ 0.2; from k=5 on the share stays above 0.2
    assert [x["score"] for x in acc] == [10, 9, 8, 7] and acc[-1]["luck_share"] == 0.125
    assert U.accept(real, [99.0] * 20, decoys=2) == []  # decoys beat everything: nothing is accepted


def sv(pair, score, net, dd, r2, years=2.7, tf="12h", strategy="macd", family="macd_cross", **kw):
    return {"strategy": strategy, "family": family, "name": strategy, "pair": pair, "timeframe": tf, "score": score,
            "params": {"fast": 12, "slow": 26, "signal": 9, "zero": 1}, "exits": {"sl": 2, "tp": 3, "tr": 0},
            "A": {"trades": 40, "pf": 2.0, "net": net, "dd": dd, "sharpe": 1.5, "win": 50, "tpm": 1.2, "years": years},
            "B": {"trades": 3, "net": 2.0}, "r2": r2, "robust": 0.8, "wf": {"net": 5}, "mc": {"dd95": 12}, "p": 0.05, **kw}


def test_best_per_coin_is_stability_times_return_not_trade_count():
    a = sv("BTC/USDT:USDT", 3.0, net=60, dd=10, r2=0.9)                     # ~19 %/yr, DD 10 → 1.71
    b = sv("BTC/USDT:USDT", 5.0, net=200, dd=40, r2=0.8, strategy="ema_cross", family="ema_cross")  # higher return, deep DD
    c = sv("BTC/USDT:USDT", 2.5, net=30, dd=3, r2=0.95, tf="4h", strategy="rsi_revert", family="rsi_revert")  # small return, tiny DD → best
    e = sv("ETH/USDT:USDT", 2.8, net=40, dd=8, r2=0.85)
    doc = U.merge([{"survivors": [a, b, c, e], "decoy_scores": [], "decoys": 3, "evaluated": 100, "series": 8}],
                  {"crypto": [{"pair": "BTC/USDT:USDT"}, {"pair": "ETH/USDT:USDT"}], "tradfi": [{"pair": "NVDA/USDT:USDT"}]})
    btc = doc["coins"]["BTC/USDT:USDT"]
    assert [x["strategy"] for x in btc] == ["rsi_revert", "macd", "ema_cross"]
    assert btc[0]["desk_score"] == pytest.approx(btc[0]["cagr"] / 3 * 0.95, abs=0.01) and btc[0]["id"].startswith("uni-")
    assert doc["order"][0] == "BTC/USDT:USDT" and doc["stats"]["accepted"] == 4 and doc["stats"]["tradfi"] == 1
    assert all(x["beats_luck"] for xs in doc["coins"].values() for x in xs)  # no decoys here: every one beats luck
    assert U.uni_id(a) != U.uni_id(e) and U.uni_id(a) == U.uni_id(dict(a))


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_screen_shard_raw_output_feeds_the_merge(tmp_path):
    from test_screen import _swing_series
    data = tmp_path / "candles"
    data.mkdir()
    _swing_series(data, 4, 720, 1200, 9, trend=1.0)
    out = tmp_path / "raw-0.json"
    subprocess.run(["node", str(ROOT / "screener" / "screen.js"), "--mode", "swing", "--data", str(data), "--out", str(out),
                    "--swing-combos", "150", "--top", "3", "--workers", "2", "--coins", "0", "--raw", "1"],
                   check=True, timeout=600)
    raw = json.loads(out.read_text())
    assert raw["raw"] and raw["survivors"] and raw["decoys"] == 2 and isinstance(raw["decoy_scores"], list)
    assert all(x["pairs"] == [x["pair"]] for x in raw["survivors"])  # own coin only
    doc = U.merge([raw])
    assert doc["coins"] and all(xs[0]["desk_score"] >= xs[-1]["desk_score"] for xs in doc["coins"].values())


# ------------------------------------------------------------------ server + desks of experiment 2
@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)  # the test suite runs the lanes by default (conftest)
    monkeypatch.delenv("DEMO_CORE", raising=False)
    monkeypatch.setenv("AITRADER_TRADFI_FILE", str(tmp_path / "aitrader" / "tradfi_instruments.json"))
    s = Settings(data_dir=tmp_path, app_dir=ROOT)
    s.ensure_dirs()
    yield s, Registry(s.registry_path)
    tradfi._apply({})  # forget dynamic instruments between tests


def universe_doc(**coins):
    return {"created": iso(), "stats": {"crypto_screened": 3, "passed_seven": 9, "accepted": 4},
            "coins": coins, "order": list(coins),
            "tradfi": [{"pair": "NVDA/USDT:USDT", "symbol": "NVDAUSDT", "base": "NVDA", "kind": "stock", "region": "US",
                        "underlying": "NVDA", "name": "Nvidia"},
                       {"pair": "0700/USDT:USDT", "symbol": "0700USDT", "base": "0700", "kind": "stock", "region": "HK",
                        "underlying": "0700", "name": "Tencent"},
                       {"pair": "XAG/USDT:USDT", "symbol": "XAGUSDT", "base": "XAG", "kind": "metal", "region": ""},
                       {"pair": "ZZZ/USDT:USDT", "symbol": "ZZZUSDT", "base": "ZZZ", "kind": "stock", "region": "XX"}]}


def merged(*svs):
    return U.merge([{"survivors": list(svs), "decoy_scores": [], "decoys": 3}])["coins"]


def test_experiment_two_every_coin_gets_only_its_best_strategy(env):
    s, reg = env
    lc = s.lifecycle
    assert (lc.desk_source, lc.desk_epoch, lc.desk_coins, lc.desk_all_coins, lc.desk_start_flat) == \
        ("universe", 2, 0, False, False)
    life = Lifecycle(s, reg)
    reg.kv_set("desks", {"epoch": 1, "created": iso(), "coins": {"ETH/USDT:USDT": {"pair": "ETH/USDT:USDT", "strategy": "old"}}})
    # no universe screen yet: experiment 1 keeps its desks
    assert life.ensure_desks(set())["epoch"] == 1
    coins = merged(sv("BTC/USDT:USDT", 3.0, 60, 10, 0.9), sv("BTC/USDT:USDT", 2.0, 30, 3, 0.95, tf="4h",
                                                              strategy="rsi_revert", family="rsi_revert"),
                   sv("SOL/USDT:USDT", 2.0, 50, 12, 0.8, tf="6h", strategy="ema_cross", family="ema_cross"),
                   sv("DOGE/USDT:USDT", 2.0, 50, 12, 0.8, tf="1d"))  # a timeframe the bot cannot host: skipped
    res = apply_universe(s, reg, universe_doc(**coins))
    assert res == {"coins": 3, "tradfi": 5}
    man = life.build_manifest([], set(), False)
    crypto = [x for x in man.sleeves if x.note != "tradfi"]
    by = {x.pairs[0]: x for x in crypto}
    assert set(by) == {"BTC/USDT:USDT", "SOL/USDT:USDT"} and all(len(x.pairs) == 1 for x in crypto)  # no guests
    btc = by["BTC/USDT:USDT"]
    assert btc.timeframe == "4h" and btc.family == "rsi_revert" and btc.params["exit_mode"] == 1  # engine's exits
    assert btc.id == coins["BTC/USDT:USDT"][0]["id"] and btc.stage == "exploration"
    row = reg.one("SELECT * FROM strategies WHERE id=?", (btc.id,))
    assert row["stage"] == "exploration" and row["oos"]["universe"] and row["oos"]["autopilot"]
    st = reg.kv_get("desks")
    assert st["epoch"] == 2 and st["coins"]["BTC/USDT:USDT"]["assigned"] and st["coins"]["BTC/USDT:USDT"]["coin_scores"] == {}
    # frozen: a later screen with a better BTC strategy fills only open coins
    coins2 = merged(sv("BTC/USDT:USDT", 9.0, 300, 2, 0.99, strategy="donchian", family="turtle"),
                    sv("ADA/USDT:USDT", 2.0, 40, 9, 0.8))
    apply_universe(s, reg, universe_doc(**coins2) | {"created": "later"})
    reg.kv_set("universe_screen", reg.kv_get("universe_screen") | {"ts": "t2"})
    man = life.build_manifest([], set(), False)
    by = {x.pairs[0]: x.id for x in man.sleeves if x.note != "tradfi"}
    assert by["BTC/USDT:USDT"] == btc.id and "ADA/USDT:USDT" in by
    # the owner may pick another accepted configuration of the coin
    opts = life.desk_options("BTC/USDT:USDT")
    assert opts[0]["strategy"] == coins2["BTC/USDT:USDT"][0]["id"]
    life.set_desk("BTC/USDT:USDT", [opts[0]["strategy"]])
    man = life.build_manifest([], set(), False)
    assert {x.pairs[0]: x.id for x in man.sleeves if x.note != "tradfi"}["BTC/USDT:USDT"] == opts[0]["strategy"]
    # epoch 2 never closes other open trades: they end on their own strategy's rules
    assert life.flatten_for_experiment(None, [{"trade_id": 1, "enter_tag": "old", "pair": "ETH/USDT:USDT"}]) == []


def test_every_tradfi_perpetual_trades_the_unfitted_trend_rule(env):
    s, reg = env
    life = Lifecycle(s, reg)
    life.import_tradfi(ROOT / "research" / "tradfi")
    apply_universe(s, reg, universe_doc())
    assert tradfi.is_tradfi("NVDA/USDT:USDT") and tradfi.is_tradfi("0700/USDT:USDT") and tradfi.is_tradfi("XAG/USDT:USDT")
    assert not tradfi.is_tradfi("ZZZ/USDT:USDT") and not tradfi.is_tradfi("SPX/USDT:USDT")  # unknown region; memecoin
    pairs = life.tradfi_pairs()
    assert {"NVDA/USDT:USDT", "0700/USDT:USDT", "XAG/USDT:USDT", "SPY/USDT:USDT", "XAU/USDT:USDT"} <= set(pairs)
    reg.kv_set(tradfi.K_STATE, {"available": {p: True for p in pairs}})
    by = {x.id: x for x in life.tradfi_sleeves(set())}
    assert "XAU/USDT:USDT" not in by["tf-trend-4h-30d"].pairs and "NVDA/USDT:USDT" in by["tf-trend-4h-30d"].pairs
    assert by["xau-macd-12h"].pairs == ["XAU/USDT:USDT"]  # gold keeps the autopilot's strategy
    # sessions: NYSE for US stocks, Hong Kong hours (with the lunch break) for HK, Globex for silver
    t = pd.Series(pd.to_datetime(["2026-12-01 02:00", "2026-12-01 04:30", "2026-12-01 15:00", "2026-12-05 15:00"], utc=True))
    assert tradfi.session_open(t, "0700/USDT:USDT").tolist() == [True, False, False, False]  # 10:00 / 12:30 HKT, Sat
    assert tradfi.session_open(t, "NVDA/USDT:USDT").tolist() == [False, False, True, False]
    assert tradfi.session_open(t, "XAG/USDT:USDT").tolist()[2] is True
    # the bot (another process) reads the same file
    tradfi._apply({})
    tradfi.refresh_instruments(force=True)
    assert tradfi.is_tradfi("NVDA/USDT:USDT")


def test_signal_check_ignores_signals_from_before_a_strategy_traded_the_coin(env):
    s, reg = env
    now = utcnow().replace(second=0, microsecond=0)
    cols = ["date", "enter_long", "enter_short", "enter_tag"]

    def row(minutes_ago, tag):
        return [(now - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M:%S"), 1, 0, tag]

    candles = {"XRP/USDT:USDT": {"columns": cols, "data": [row(300, "new"), row(240, "new"), row(60, "new")]}}
    reg.kv_set("desks", {"created": iso(now - timedelta(hours=8)),
                         "coins": {"XRP/USDT:USDT": {"pair": "XRP/USDT:USDT", "manual": True, "updated": iso(now),
                                                     "picks": [{"strategy": "new", "assigned": iso(now - timedelta(hours=2))}]}}})
    out = observe.signal_check(candles, [], iso(now - timedelta(hours=8)), now, active_since=observe.desk_starts(reg))
    assert (out["signals"], out["missed"]) == (1, 1)  # only the signal after the owner's choice counts


def test_signed_requests_only_go_to_the_demo_host():
    class Client:
        def __init__(self, host):
            self.host = host

        def sign(self, path, api="public", method="GET", params=None, headers=None, body=None):
            return {"url": f"https://{self.host}/v5/{path}", "method": method}

    real, demo = Client("api.bybit.com"), Client("api-demo.bybit.com")
    assert demoguard.guard(real) and not demoguard.guard(real)  # wrapped once
    assert real.sign("market/kline", "public")["url"].startswith("https://api.bybit.com")  # market data untouched
    with pytest.raises(demoguard.RealMoneyBlocked):
        real.sign("order/create", ["v5", "private"], "POST", {})
    demoguard.guard(demo)
    assert demo.sign("order/create", "private", "POST", {})["url"].startswith("https://api-demo.bybit.com")


def test_ccxt_bybit_demo_private_requests_pass_and_mainnet_ones_are_refused():
    """Through ccxt's own request path (generated endpoint → sign → fetch), the HTTP layer stubbed."""
    ccxt = pytest.importorskip("ccxt")
    sent = []

    def client(demo):
        ex = ccxt.bybit({"apiKey": "k", "secret": "s", "enableRateLimit": False})
        if demo:
            ex.enable_demo_trading(True)
        ex.fetch = lambda url, method="GET", headers=None, body=None: sent.append(url) or {"retCode": 0, "result": {}}
        assert demoguard.guard(ex)
        return ex

    with pytest.raises(demoguard.RealMoneyBlocked):
        client(False).privatePostV5OrderCreate({"category": "linear", "symbol": "BTCUSDT", "side": "Buy",
                                                "orderType": "Market", "qty": "0.001"})
    assert sent == []  # never left the process
    client(True).privatePostV5OrderCreate({"category": "linear", "symbol": "BTCUSDT", "side": "Buy",
                                           "orderType": "Market", "qty": "0.001"})
    assert len(sent) == 1 and "api-demo." in sent[0]
    client(False).publicGetV5MarketTime()  # public market data is never touched
    assert len(sent) == 2


def test_desk_frequency_label_is_display_only():
    ev = {"A": [D.Option("slow", "f", "12h", 100, 20, 900, 0.05, fixed_score=5.0),
                D.Option("fast", "f", "2h", 100, 300, 900, 0.05, fixed_score=1.0)]}
    d = D.assign_best(ev, 0)
    assert d["A"]["strategy"] == "slow" and d["A"]["bucket"] == "rare"  # 20 trades in ~30 months: rare, still best


def test_funding_history_is_merged_and_charged_by_the_engine(tmp_path):
    d = U.merge_funding({"t": [1, 2], "r": [0.0001, 0.0002]},
                        [{"fundingRateTimestamp": "3", "fundingRate": "-0.003"}, {"fundingRateTimestamp": "2", "fundingRate": "0.0002"},
                         {"bad": 1}], since_ms=2)
    assert d == {"t": [2, 3], "r": [0.0002, -0.003]}
    if shutil.which("node") is None:
        return
    n, step = 50, 7_200_000
    (tmp_path / "C_USDT_USDT__2h.json").write_text(json.dumps({"t": [i * step for i in range(n)], "o": [1] * n, "h": [1] * n,
                                                                "l": [1] * n, "c": [1] * n, "v": [1] * n}))
    (tmp_path / "C_USDT_USDT__funding.json").write_text(json.dumps({"t": [step * 10 + 1, step * 20 + 5], "r": [0.01, -0.02]}))
    out = subprocess.run(["node", "-e", "const S=require(process.argv[1]);const fs=require('fs');const f=process.argv[2];"
                          "const d=S.withFunding(JSON.parse(fs.readFileSync(f)),f,'120');"
                          "console.log(JSON.stringify([d._fund.length,d._fund[10],d._fund[20]]))",
                          str(ROOT / "screener" / "screen.js"), str(tmp_path / "C_USDT_USDT__2h.json")],
                         check=True, capture_output=True, text=True).stdout
    assert json.loads(out) == [n, 0.01, -0.02]


def test_tradfi_lane_follows_at_most_tradfi_max_instruments_us_first(env):
    s, reg = env
    s.lifecycle.tradfi_max = 4
    life = Lifecycle(s, reg)
    life.import_tradfi(ROOT / "research" / "tradfi")
    rows = [{"pair": f"K{i}/USDT:USDT", "symbol": f"K{i}USDT", "base": f"K{i}", "kind": "stock", "region": "KR", "launch": i}
            for i in range(5)]
    rows += [{"pair": f"U{i}/USDT:USDT", "symbol": f"U{i}USDT", "base": f"U{i}", "kind": "stock", "region": "US", "launch": 10 - i}
             for i in range(3)]
    apply_universe(s, reg, universe_doc() | {"tradfi": rows})
    demo = life.tradfi_demo_pairs((reg.kv_get("tradfi_cfg") or {})["tf-trend-4h-30d"])
    assert demo == ["SPY/USDT:USDT", "U2/USDT:USDT", "U1/USDT:USDT", "U0/USDT:USDT"]  # XAU excluded; US, oldest first


def test_every_profitable_seven_check_configuration_competes_luck_is_information_only():
    """Owner, 29.11: "on every asset the best of all strategies selected for that asset, if it is
    profitable" – the decoy comparison no longer removes coins (first screen: 3 coins of 223)."""
    a = sv("BTC/USDT:USDT", 3.0, 60, 10, 0.9)
    b = sv("ETH/USDT:USDT", 1.0, 40, 8, 0.85)
    loser = sv("SOL/USDT:USDT", 2.0, -5, 8, 0.85)  # not profitable: never a desk
    doc = U.merge([{"survivors": [a, b, loser], "decoy_scores": [2.5, 2.4, 1.5], "decoys": 1}])
    assert set(doc["coins"]) == {"BTC/USDT:USDT", "ETH/USDT:USDT"}
    eth, btc = doc["coins"]["ETH/USDT:USDT"][0], doc["coins"]["BTC/USDT:USDT"][0]
    assert not eth["beats_luck"] and eth["luck"] == 3.0 and btc["luck"] == 0.0
    assert doc["stats"]["coins"] == 2 and doc["stats"]["coins_beating_luck"] <= 1


def test_a_coin_without_a_screen_find_keeps_its_best_walk_forward_strategy(env):
    s, reg = env
    life = Lifecycle(s, reg)
    reg.upsert("experiments", {"id": "x-wf", "created": iso(), "family": "rsi_revert", "spec": {}, "status": "done",
                               "result": {"pair_stats": {"XRP/USDT:USDT": {"pnl": 300, "trades": 20},
                                                         "BTC/USDT:USDT": {"pnl": 900, "trades": 20}},
                                          "oos": {"n_days": 360, "max_drawdown": 0.05}}})
    reg.upsert("strategies", {"id": "wf", "experiment_id": "x-wf", "family": "rsi_revert", "params": {"p": 1},
                              "pairs": ["XRP/USDT:USDT"], "sides": ["long", "short"], "stage": "exploratory", "score": 1.0,
                              "oos": {"timeframe": "1h", "max_drawdown": 0.05}, "gates": {}, "live": {},
                              "created": iso(), "updated": iso(), "stage_since": iso(), "history": []})
    coins = merged(sv("BTC/USDT:USDT", 3.0, 60, 10, 0.9))
    apply_universe(s, reg, universe_doc(**coins))
    man = life.build_manifest([], set(), False)
    by = {x.pairs[0]: x.id for x in man.sleeves if x.note != "tradfi"}
    assert by == {"BTC/USDT:USDT": coins["BTC/USDT:USDT"][0]["id"], "XRP/USDT:USDT": "wf"}  # BTC: the screen decides
    assert reg.one("SELECT stage FROM strategies WHERE id='wf'")["stage"] == "exploration"


def test_top100_focus_limits_new_entries_and_keeps_the_champions(env, monkeypatch):
    """Owner, 30.11.2026: new entries only on the flow lab's top-100 (+ the champions' coins); off with FOCUS_TOP=0."""
    from aitrader import flowlab
    s, reg = env
    life = Lifecycle(s, reg)
    coins = merged(sv("BTC/USDT:USDT", 3.0, 60, 10, 0.9), sv("SOL/USDT:USDT", 2.0, 50, 12, 0.8, tf="6h", strategy="ema_cross", family="ema_cross"),
                   sv("UMA/USDT:USDT", 2.0, 50, 12, 0.8, tf="4h", strategy="bb_revert", family="bb_revert"))
    apply_universe(s, reg, universe_doc(**coins))
    pairs = lambda: {p for x in life.build_manifest([], set(), False).sleeves for p in x.pairs}  # noqa: E731
    before = pairs()
    assert {"BTC/USDT:USDT", "SOL/USDT:USDT", "UMA/USDT:USDT"} <= before
    # a short list is a failed import: no restriction
    flowlab.store_status(reg, {"run_id": "1", "stage": "universe", "universe": {"assets": [["BTCUSDT", "crypto", 1e9]]}})
    assert pairs() == before
    top = [["BTCUSDT", "crypto", 1e9], ["NVDAUSDT", "stock", 5e6]] + [[f"C{i}USDT", "crypto", 1e7] for i in range(60)]
    flowlab.store_status(reg, {"run_id": "1", "stage": "universe", "universe": {"crypto": 61, "tradfi": 1, "assets": top}})
    after = pairs()
    assert "BTC/USDT:USDT" in after and "UMA/USDT:USDT" in after          # in the top-100 / a champion
    assert "SOL/USDT:USDT" not in after                                  # outside: no new entries
    assert all(p in flowlab.focus_pairs(reg) for p in after)
    monkeypatch.setenv("FOCUS_TOP", "0")
    from aitrader.settings import Settings
    s2 = Settings(data_dir=s.data_dir, app_dir=ROOT)
    assert {"SOL/USDT:USDT"} <= {p for x in Lifecycle(s2, reg).build_manifest([], set(), False).sleeves for p in x.pairs}


def test_demo_trades_only_strategies_that_passed_every_check(env, monkeypatch):
    """Owner, 01.12.2026: «на демо … только прошедшие все проверки стратегии»: only coin desks whose strategy beat
    luck in the universe screen open trades; the others (and the TradFi lane) keep their open trades to the end."""
    from aitrader.settings import Settings
    s, reg = env
    coins = merged(sv("BTC/USDT:USDT", 3.0, 60, 10, 0.9), sv("MNT/USDT:USDT", 2.0, 50, 12, 0.8, tf="2h", strategy="macd", family="macd_cross"))
    apply_universe(s, reg, universe_doc(**coins))
    u = reg.kv_get("universe_screen")
    mnt = u["coins"]["MNT/USDT:USDT"][0]["id"]
    for xs in u["coins"].values():
        for c in xs:
            c["beats_luck"] = c["id"] == mnt
    reg.kv_set("universe_screen", u)
    monkeypatch.setenv("DEMO_PASSED_ONLY", "1")
    life = Lifecycle(Settings(data_dir=s.data_dir, app_dir=ROOT), reg)
    btc = u["coins"]["BTC/USDT:USDT"][0]["id"]
    life.build_manifest([], set(), False)  # the desks exist (their strategy rows too)
    man = life.build_manifest([{"enter_tag": btc, "pair": "BTC/USDT:USDT"}], set(), False)
    trading = {x.id: x for x in man.sleeves if x.stage != "closing"}
    assert set(trading) == {mnt} and trading[mnt].pairs == ["MNT/USDT:USDT"]
    closing = {x.id for x in man.sleeves if x.stage == "closing"}
    assert btc in closing                                              # its open trade ends on its own rules
    for xs in u["coins"].values():                                     # BTC passes later: it trades at once
        for c in xs:
            c["beats_luck"] = True
    reg.kv_set("universe_screen", u)
    assert {x.id for x in life.build_manifest([], set(), False).sleeves if x.stage != "closing"} == {mnt, btc}
    monkeypatch.setenv("DEMO_PASSED_ONLY", "0")
    life2 = Lifecycle(Settings(data_dir=s.data_dir, app_dir=ROOT), reg)
    assert {mnt, btc} <= {x.id for x in life2.build_manifest([], set(), False).sleeves}


def test_start_over_closes_every_bot_trade_once_and_restarts_the_record(env):
    """Owner, 01.12.2026: «Закрой все демо сделки и позиции, обнови историю, начинаем всё заново … Первый подопытный mnt»."""
    s, reg = env
    life = Lifecycle(s, reg)

    class FT:
        def __init__(self, fail=()):
            self.closed, self.fail = [], set(fail)

        def forceexit(self, tid):
            if tid in self.fail:
                raise RuntimeError("bot busy")
            self.closed.append(tid)

    trades = [{"trade_id": 1, "pair": "MNT/USDT:USDT", "enter_tag": "uni-mnt"},
              {"trade_id": 2, "pair": "XAU/USDT:USDT", "enter_tag": "xau-macd-12h"},
              {"trade_id": 3, "pair": "BTC/USDT:USDT", "enter_tag": "exec-test-1"}]
    ft = FT(fail={2})
    life.start_over(ft, trades)
    assert ft.closed == [1] and reg.kv_get("restart_done") is None      # a failed close: tried again next cycle
    ft = FT()
    life.start_over(ft, trades)
    assert ft.closed == [1, 2] and reg.kv_get("restart_done") == life.RESTART and reg.kv_get("system_since")
    assert life.start_over(FT(), trades) == []                          # once


def test_green_admission_selects_one_best_per_coin(env, monkeypatch):
    from aitrader.web import desks_api

    s, reg = env
    pair, other = "BTC/USDT:USDT", "SOL/USDT:USDT"
    original = merged(sv(pair, 3.0, 60, 10, 0.9))
    apply_universe(s, reg, universe_doc(**original))
    life = Lifecycle(s, reg)
    life.build_manifest([], set(), False)
    old = reg.kv_get("desks")["coins"][pair]["strategy"]
    updated = merged(sv(pair, 3.0, 60, 10, 0.9),
                     sv(pair, 2.8, 50, 12, 0.8, tf="2h"),
                     sv(pair, 2.7, 50, 12, 0.8, tf="4h"),
                     sv(other, 2.6, 50, 12, 0.8, tf="6h"))
    apply_universe(s, reg, universe_doc(**updated))
    u = reg.kv_get("universe_screen")
    green = set()
    for xs in u["coins"].values():
        for c in xs:
            c["beats_luck"] = c["id"] != old
            if c["beats_luck"]:
                green.add(c["id"])
    assert len(green) == 3
    reg.kv_set("universe_screen", u)
    monkeypatch.setenv("DEMO_PASSED_ONLY", "1")
    life = Lifecycle(Settings(data_dir=s.data_dir, app_dir=ROOT), reg)
    monkeypatch.setattr(life, "focus", lambda: {pair})  # green-only exception to the old focus list
    man = life.build_manifest([{"enter_tag": old, "pair": pair}], set(), False)
    active = {x.id: x.pairs for x in man.sleeves if x.accept_entries}
    winner = max((c for c in u["coins"][pair] if c["beats_luck"]),
                 key=lambda c: (c["desk_score"], -int(c["id"].removeprefix("uni-"), 16)))["id"]
    reserve = next(c["id"] for c in u["coins"][pair] if c["beats_luck"] and c["id"] != winner)
    other_winner = u["coins"][other][0]["id"]
    assert set(active) == {winner, other_winner}
    assert len(man.sleeves_for(pair)) == 1
    assert man.sleeves_for(pair)[0].id == winner
    assert man.by_id(reserve) is None
    assert man.by_id(old).stage == "closing"
    assert all(x.leverage == 1 and x.risk == life.lc.risk_exploration for x in man.sleeves if x.accept_entries)
    assert reg.kv_get("desks")["coins"][pair]["strategy"] == old
    view = desks_api.overview(reg, [], active, passed_only=True)
    assert {x["id"] for d in view["desks"] for x in d["picks"] if x["demo_active"]} == {winner, other_winner}
    assert {x["id"] for d in view["desks"] for x in d["picks"] if x["luck"]} == green
    excluded = life.build_manifest([], {other}, False)
    assert all(other not in x.pairs for x in excluded.sleeves)
    # Losing the mark stops new entries, but never discards the trade's exit rules.
    lost = next(c for c in u["coins"][pair] if c["id"] == winner)
    lost["beats_luck"] = False
    reg.kv_set("universe_screen", u)
    after = life.build_manifest([{"enter_tag": lost["id"], "pair": pair}], set(), True)
    assert after.entries_paused
    assert after.by_id(lost["id"]).stage == "closing"
    assert not after.by_id(lost["id"]).pairs
    assert {x.id for x in after.sleeves if x.accept_entries} == {reserve, other_winner}
    assert len(after.sleeves_for(pair)) == 1
    # A still-green incumbent that is overtaken by a better strategy keeps exits only.
    lost["beats_luck"] = True
    reg.kv_set("universe_screen", u)
    replaced = life.build_manifest([{"enter_tag": reserve, "pair": pair}], set(), False)
    assert replaced.by_id(reserve).stage == "closing"
    assert replaced.sleeves_for(pair)[0].id == winner
    # With no green candidate on a coin, it opens nothing.
    for c in u["coins"][pair]:
        c["beats_luck"] = False
    reg.kv_set("universe_screen", u)
    assert not life.build_manifest([], set(), False).sleeves_for(pair)


def test_owner_uma_admission_keeps_open_trade_and_other_green_coin(env, monkeypatch):
    from aitrader.lifecycle import OWNER_UMA_BB, UMA_PAIR
    from aitrader.web import desks_api

    s, reg = env
    monkeypatch.setenv("DEMO_PASSED_ONLY", "1")
    life = Lifecycle(Settings(data_dir=s.data_dir, app_dir=ROOT), reg)
    other = "BTC/USDT:USDT"
    apply_universe(s, reg, universe_doc(**merged(sv(UMA_PAIR, 3.0, 60, 10, 0.9), sv(other, 3.0, 60, 10, 0.9))))
    uni = reg.kv_get("universe_screen")
    for candidates in uni["coins"].values():
        candidates[0]["beats_luck"] = True
    reg.kv_set("universe_screen", uni)
    before = life.build_manifest([], set(), False)
    old_uma = before.sleeves_for(UMA_PAIR)[0]
    other_id = before.sleeves_for(other)[0].id

    life.import_external(ROOT / "research" / "external")
    open_trades = [{"enter_tag": old_uma.id, "pair": UMA_PAIR}]
    after = life.build_manifest(open_trades, set(), False)
    assert [sl.id for sl in after.sleeves_for(UMA_PAIR)] == [OWNER_UMA_BB]
    uma = after.by_id(OWNER_UMA_BB)
    assert (uma.timeframe, uma.sides, uma.leverage, uma.risk, uma.score) == (
        "2h", ["long", "short"], 1, life.lc.risk_exploration, 0,
    )
    assert (uma.params["sl_atr"], uma.params["lab_tp"], uma.params["lab_trail"], uma.params["max_hold"]) == (2.8, 4, 2.8, 1000)
    closing = after.by_id(old_uma.id)
    assert closing.stage == "closing" and closing.params == old_uma.params and closing.timeframe == old_uma.timeframe
    assert not closing.pairs
    assert after.sleeves_for(other)[0].id == other_id
    assert life.passed_all_checks() == {old_uma.id, other_id}
    active = {x.id: x.pairs for x in after.sleeves if x.accept_entries}
    view = desks_api.overview(reg, open_trades, active, passed_only=True)
    pick = next(x for desk in view["desks"] for x in desk["picks"] if x["id"] == OWNER_UMA_BB)
    assert pick["demo_active"] and pick["manual"] and not pick["luck"]
    excluded = life.build_manifest(open_trades, {UMA_PAIR}, True)
    assert excluded.entries_paused and not excluded.sleeves_for(UMA_PAIR)
    assert excluded.by_id(old_uma.id).stage == "closing"

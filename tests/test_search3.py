"""«Поиск v3» (owner, 30.11.2026; docs/SEARCH3.md): the protocol is registered and locked, the grid is the 2 000
registered configurations, the exam never sees the future, the JS and Python portfolios agree, the null world keeps
co-movement and kills sign lags, a planted edge is really earned, the statistics and the gates behave, and what the lab
sends is what the control room shows. Research only – nothing here trades."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from aitrader.registry import Registry

ROOT = Path(__file__).resolve().parents[1]
node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def js(code: str):
    out = subprocess.run(["node", "-e", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return json.loads(out)


# ---------------------------------------------------------------------------- protocol and grid
@node
def test_protocol_registered_and_locked(tmp_path, monkeypatch):
    from search3 import protocol as PR
    reg = PR.check()                                   # the committed file matches the code
    assert reg["spec_hash"] and len(reg["grid_list"]) == 2000
    f = tmp_path / "p.json"
    monkeypatch.setattr(PR, "FILE", f)
    PR.check(write=True)
    doc = json.loads(f.read_text())
    doc["spec_hash"] = "x"
    f.write_text(json.dumps(doc))
    with pytest.raises(SystemExit, match="spec_changed"):
        PR.check()


@node
def test_grid_is_2000_unique_registered_configurations():
    g = js("console.log(JSON.stringify(require('./screener/s3lib.js').gridConfigs()))")
    assert len(g) == 2000 and len({c["id"] for c in g}) == 2000
    groups = {}
    for c in g:
        groups[c["group"]] = groups.get(c["group"], 0) + 1
    assert groups == {"main": 1600, "single": 200, "regime": 120, "trend": 80}
    keys = {json.dumps([c["rule"], c["tf"], c["params"], c["filters"], c["exit"]], sort_keys=True) for c in g}
    assert len(keys) == 2000
    ema = [c for c in g if c["rule"] == "ema_cross" and c["tf"] == "4h" and c["mask"] == "none" and c["exit"] == "trend"]
    assert sorted(c["params"]["fast"] for c in ema) == [6, 9, 12, 18, 24]         # window scales 0.5 … 2 of 12
    assert all(c["params"]["fast"] < c["params"]["slow"] for c in g if c["rule"] in ("ema_cross", "macd"))


def test_windows_schedule():
    from search3 import protocol as PR
    w = PR.windows(PR.F0 + 25 * PR.DAY_MS)
    retro = [x for x in w if x["k"] > 0]
    assert len(retro) == 26 and [x["k"] for x in retro if x["stage"] == "sealed"] == [3, 2, 1]
    assert retro[-1]["end"] == PR.F0 and all(b["anchor"] == a["end"] for a, b in zip(w, w[1:], strict=False))
    fwd = [x for x in w if x["stage"] == "forward"]
    assert [x["anchor"] for x in fwd] == [PR.F0, PR.F0 + 21 * PR.DAY_MS]
    assert PR.FORWARD_EVAL == PR.F0 + 84 * PR.DAY_MS


# ---------------------------------------------------------------------------- JS pieces
@node
def test_portfolio_js_and_python_agree():
    from search3 import exam as EX
    rng = np.random.default_rng(4)
    rows = []
    for _ in range(600):
        et = int(rng.integers(0, 10_000))
        rows.append([et, et + int(rng.integers(1, 400)), int(rng.choice([-1, 1])), int(rng.integers(0, 120))])
    acc_js = js(f"const L=require('./screener/s3lib.js');console.log(JSON.stringify(L.portfolio({json.dumps(rows)}, 30, 18)))")
    old = EX.MAX_OPEN, EX.MAX_SIDE
    EX.MAX_OPEN, EX.MAX_SIDE = 30, 18
    try:
        acc_py = EX.portfolio([tuple(r) for r in rows])
    finally:
        EX.MAX_OPEN, EX.MAX_SIDE = old
    assert sorted(acc_js) == sorted(acc_py) and 0 < len(acc_py) < len(rows)
    # the limits hold at every entry
    acc = sorted(acc_py, key=lambda i: rows[i][0])
    for i in acc:
        live = [j for j in acc if rows[j][0] <= rows[i][0] < rows[j][1]]
        assert len(live) <= 30 and len({rows[j][3] for j in live}) == len(live)


@node
def test_mark_to_market_adds_up_to_the_net_and_costs_by_bucket():
    r = js("""const L=require('./screener/s3lib.js');
      const close=new Float64Array(10).map((_,i)=>100+i*2); const tr=[2*864e5+3600e3, 6*864e5+7200e3, 1, 103, 111, -4, 2, 3];
      const inc=L.mtm(tr, close, 0, 1); let s=0; for(let k=1;k<inc.length;k+=2) s+=inc[k];
      console.log(JSON.stringify({s, net:L.netBp(tr), cost:L.costBp(2), costA:L.costBp(0), costD:L.costBp(3,1.5)}))""")
    assert abs(r["s"] - r["net"]) < 1e-9
    assert r["cost"] == 2 * (5.5 + 10) and r["costA"] == 2 * (5.5 + 2) and r["costD"] == pytest.approx(2 * (5.5 + 25) * 1.5)


@node
def test_null_world_shares_one_sign_per_timestamp():
    r = js("""const L=require('./screener/s3lib.js');
      const mk=(s,k)=>{const n=400,t=new Float64Array(n),o=new Float64Array(n),h=new Float64Array(n),l=new Float64Array(n),c=new Float64Array(n);
        let p=10*k; for(let i=0;i<n;i++){t[i]=1.7e12+i*7.2e6; o[i]=p; p*=Math.exp(0.01*Math.sin(i*s)+0.002); c[i]=p; h[i]=Math.max(o[i],c[i])*1.003; l[i]=Math.min(o[i],c[i])*0.997;}
        return {t,o,h,l,c,v:new Float64Array(n).fill(1)};};
      const a=mk(0.7,1), b=mk(1.3,3), na=L.nullWorld(a,5), nb=L.nullWorld(b,5);
      let same=0, flips=0, absA=0;
      const mu=(d)=>{let s=0;for(let i=1;i<d.c.length;i++)s+=Math.log(d.c[i]/d.c[i-1]);return s/(d.c.length-1);};
      const ma=mu(a), mb=mu(b);
      for(let i=1;i<400;i++){const fa=Math.abs(Math.log(na.c[i]/na.c[i-1])-Math.log(a.c[i]/a.c[i-1]))>1e-12, fb=Math.abs(Math.log(nb.c[i]/nb.c[i-1])-Math.log(b.c[i]/b.c[i-1]))>1e-12;
        if(fa===fb) same++; if(fa) flips++;
        const ra=Math.log(na.c[i]/na.c[i-1])-ma, r0=Math.log(a.c[i]/a.c[i-1])-ma; if(Math.abs(Math.abs(ra)-Math.abs(r0))<1e-9) absA++;}
      let ok=true; for(let i=0;i<400;i++) if(!(na.h[i]>=Math.max(na.o[i],na.c[i])-1e-12&&na.l[i]<=Math.min(na.o[i],na.c[i])+1e-12)) ok=false;
      console.log(JSON.stringify({same, flips, absA, ok}))""")
    assert r["same"] == 399 and 120 < r["flips"] < 280 and r["absA"] == 399 and r["ok"]


@node
def test_exam_histories_never_see_the_date():
    r = js("""const X=require('./screener/exam.js'), L=require('./screener/s3lib.js');
      const n=12*1300, d={t:[],o:[],h:[],l:[],c:[],v:[]}; let p=10;
      for(let i=0;i<n;i++){d.t.push(Date.UTC(2023,0,1)+i*7.2e6); d.o.push(p); p*=1.0005; d.c.push(p); d.h.push(p*1.01); d.l.push(p*0.99); d.v.push(1);}
      const c={pair:'X/USDT:USDT', d2:L.typed(d), fund:null, daily:null}; const A=Date.UTC(2026,2,10,13);
      const h=X.histories(c, A, {historyDays:1200});
      const out={}; for(const tf of Object.keys(L.TF_K)){const s=h.search[tf]; out[tf]=[s.t[s.t.length-1]+L.TF_MIN[tf]*60000<=A, s.t[0]>=A-1200*864e5, h.full[tf].t[h.full[tf].t.length-1]>A];}
      console.log(JSON.stringify({out, elig:X.eligibleAt(c, A, {minDays:900}), early:X.eligibleAt(c, Date.UTC(2024,0,1), {minDays:900})}))""")
    assert all(all(v) for v in r["out"].values()) and r["elig"] and not r["early"]


@node
def test_planted_world_really_earns_the_edge():
    r = js("""const G=require('./screener/grid.js'), L=require('./screener/s3lib.js');
      const rnd=L.mulberry(9), n=12*700, d={t:new Float64Array(n),o:new Float64Array(n),h:new Float64Array(n),l:new Float64Array(n),c:new Float64Array(n),v:new Float64Array(n)};
      let p=50; for(let i=0;i<n;i++){d.t[i]=Date.UTC(2024,0,1)+i*7.2e6; d.o[i]=p; p*=Math.exp((rnd()-0.5)*0.02); d.c[i]=p; d.h[i]=Math.max(d.o[i],p)*1.002; d.l[i]=Math.min(d.o[i],p)*0.998; d.v[i]=1e9/p;}
      const day0=Math.floor(d.t[0]/864e5), daily=L.coinDaily(d, day0, 800);
      const base=[]; {const x=JSON.parse(JSON.stringify({t:[...d.t],o:[...d.o],h:[...d.h],l:[...d.l],c:[...d.c],v:[...d.v]})); const t=L.typed(x);
        const tr=G.plantCoin(t, null, d.t[0], daily, day0, 0); base.push(...tr.map((r)=>L.netBp(r)));}
      const tr=G.plantCoin(d, null, d.t[0], daily, day0, 150);
      const m=(a)=>a.reduce((s,x)=>s+x,0)/a.length;
      console.log(JSON.stringify({n:tr.length, planted:m(tr.map((r)=>L.netBp(r))), zero:m(base)}))""")
    assert r["n"] > 30 and r["planted"] > r["zero"] + 60


# ---------------------------------------------------------------------------- statistics
def test_newey_west_holm_and_clusters():
    from search3 import stats as S
    rng = np.random.default_rng(1)
    x = np.zeros(3000)
    e = rng.normal(0, 1, 3000)
    for i in range(1, 3000):
        x[i] = 0.8 * x[i - 1] + e[i]
    naive = x.mean() / x.std() * np.sqrt(len(x))
    assert abs(S.nw(x)["t"]) < abs(naive)                      # autocorrelation widens the error
    assert S.nw(rng.normal(0.2, 1, 2000))["t"] > 5
    h = S.holm({"S0": 0.01, "S3": 0.04})
    assert h["S0"]["reject"] and h["S3"]["reject"] and h["S0"]["p_holm"] == pytest.approx(0.02)
    assert not S.holm({"S0": 0.03, "S3": 0.04})["S0"]["reject"]
    f = rng.normal(0, 0.02, (3, 300))
    closes = np.array([np.exp(np.cumsum(f[g] + rng.normal(0, 0.004, 300))) for g in range(3) for _ in range(5)])
    closes[0, :250] = np.nan
    lab = S.coin_clusters(closes, (0, 300), k=3)
    assert lab[0] == 3 and len(set(lab[1:5])) == 1 and len(set(lab[5:10])) == 1 and lab[1] != lab[5] != lab[10]
    est, lo, hi = S.ratio_ci(rng.normal(8, 20, 400), np.ones(400), B=400)
    assert lo < 8 < hi and lo < est < hi


# ---------------------------------------------------------------------------- the exam's merge
def _row(et_day: int, days: int, side: int, move: float, bucket: int = 0):
    day = 86_400_000
    et, xt = et_day * day + 3_600_000, (et_day + days) * day + 3_600_000
    inc = [et_day, 0.0, et_day + days, move]
    return [et, xt, side, 100.0, 100.0 * (1 + side * move / 1e4), 0.0, bucket, 0, inc]


def test_exam_picks_s0_by_desk_score_and_keeps_sealed_windows_closed():
    from search3 import exam as EX
    day0, nd = 0, 400
    wins = [{"k": 3, "anchor": 100 * 86_400_000, "end": 121 * 86_400_000, "stage": "open"},
            {"k": 2, "anchor": 121 * 86_400_000, "end": 142 * 86_400_000, "stage": "open"},
            {"k": 1, "anchor": 142 * 86_400_000, "end": 163 * 86_400_000, "stage": "sealed"}]
    good = {"strategy": "macd", "timeframe": "4h", "params": {"fast": 12}, "exits": {"sl": 2, "tp": 2, "tr": 0},
            "A": {"net": 300, "dd": 10, "years": 2.5}, "r2": 0.9, "score": 2}
    bad = good | {"params": {"fast": 13}, "A": {"net": 40, "dd": 20, "years": 2.5}, "r2": 0.8, "score": 1}
    res = []
    for w in wins:
        d = w["anchor"] // 86_400_000
        for c in range(6):
            res.append({"pair": f"C{c}/USDT:USDT", "k": w["k"], "anchor": w["anchor"], "eligible": True, "passers": [
                good | {"oos": [_row(d + 1, 3, 1, 120.0)]}, bad | {"oos": [_row(d + 2, 3, 1, -80.0)]}]})
    anchors = {"day0": day0, "nd": nd, "windows": wins}
    r = EX.run(res, [], {"anchors": {}}, anchors, data_end=170 * 86_400_000, sealed_open=False)
    assert r["stages"]["sealed"]["opened"] is False and r["windows"][-1]["S0"] is None
    o = r["stages"]["open"]
    assert o["S0"]["trades"] == 12 and o["S0"]["bp_per_trade"][0] == pytest.approx(120 - EX.cost_bp(0))
    assert o["S0"]["pnl_bp"] > o["S0"]["base_bp"]                      # the base mixes in the bad passer
    r2 = EX.run(res, [], {"anchors": {}}, anchors, data_end=170 * 86_400_000, sealed_open=True)
    assert r2["stages"]["sealed"]["opened"] and r2["windows"][-1]["S0"] is not None
    assert EX.s0_eligible([bad | {"A": {"net": -5, "dd": 5, "years": 2}}]) == []


def test_s3_choice_is_the_best_pooled_t_with_enough_trades():
    from search3 import exam as EX
    rng = np.random.default_rng(2)
    rows = []
    for _c in range(8):
        cand = [{"daily": [[int(d), float(rng.normal(30, 50))] for d in range(0, 600, 7)], "trades": 90, "pass": True, "oos": []},
                {"daily": [[int(d), float(rng.normal(0, 50))] for d in range(0, 600, 7)], "trades": 90, "pass": True, "oos": []},
                {"daily": [[1, 999.0]], "trades": 2, "pass": True, "oos": []}]
        rows.append({"cand": cand})
    ch = EX.s3_choice(rows, [{}, {}, {}])
    assert ch["winner"] == 0 and ch["t"][2] is None


# ---------------------------------------------------------------------------- the grid's gates
def _world(tmp_path: Path, edge: int | None, kind: str = "real", seed: int = 0) -> Path:
    rng = np.random.default_rng(seed)
    C, nd, nc = 30, 900, 25
    periods = {"external": [0, 200], "search": [200, 660], "validation": [660, 780], "sealed": [780, 900]}
    pnl = rng.normal(0, 3, (C, nd)).astype(np.float32)
    ent = rng.integers(0, 3, (C, nd)).astype(np.uint16)
    coin = rng.normal(0, 50, (C, nc, 4)).astype(np.float32)
    closes = np.exp(np.cumsum(rng.normal(0, 0.03, (nc, nd)), axis=1)).astype(np.float32)
    summ = {}
    for i in range(C):
        n = [int(ent[i, a:b].sum()) for a, b in periods.values()]
        summ[f"g{i:04d}"] = {"raw": sum(n), "accepted": sum(n), "n": n, "net": [float(pnl[i, a:b].sum() * 80) for a, b in periods.values()],
                             "net_stress": [float(pnl[i, a:b].sum() * 80 - 100) for a, b in periods.values()]}
    if edge is not None:
        pnl[edge] += 2.0
        coin[edge] = np.abs(coin[edge]) + 30
        for k, (a, b) in enumerate(periods.values()):
            summ[f"g{edge:04d}"]["net"][k] = float(pnl[edge, a:b].sum() * 80)
            summ[f"g{edge:04d}"]["net_stress"][k] = float(pnl[edge, a:b].sum() * 80 * 0.8)
    d = tmp_path / f"{kind}-{seed}"
    d.mkdir()
    pnl.tofile(d / "pnl.f32")
    ent.tofile(d / "ent.u16")
    coin.tofile(d / "coin.f32")
    closes.tofile(d / "closes.f32")
    (d / "meta.json").write_text(json.dumps({"world": d.name, "kind": kind, "bp": 0, "seed": seed, "configs": [f"g{i:04d}" for i in range(C)],
                                             "coins": nc, "nd": nd, "day0": 19_000, "periods": periods, "summary": summ}))
    return d


def test_grid_gates_find_a_strong_edge_and_reject_noise(tmp_path):
    from search3 import grid as G
    nulls = []
    for s in range(1, 21):
        d = _world(tmp_path, None, "null", s)
        nulls.append(G.summarize(d))
    null = G.null_thresholds(nulls, 30)
    strong = G.finish(G.summarize(_world(tmp_path, 7, "real", 99)), null)
    assert strong["chosen"] == "g0007" and strong["gates"]["G1"] and strong["gates"]["G2"] and strong["gates"]["G3"]
    noise = G.finish(G.summarize(_world(tmp_path, None, "real", 98)), null)
    assert not noise["confirmed"] and not noise["gates"]["G3"]
    rows = G.config_rows(G.load(tmp_path / "real-99"), {})
    assert len(rows) == 30 and rows[7]["search"]["t"] > 5


# ---------------------------------------------------------------------------- control room
def _export():
    trade = [1_000_000, 4_600_000, 0, 1, 10.0, 10.2, 200.0, 15.0, 0.0, 185.0, True]
    return {"created": "2026-12-01T03:00:00Z", "run_id": "9",
            "exam": {"stages": {"open": {"opened": True, "S0": {"pnl_bp": 1.0, "bp_per_trade": [1.0, float("nan"), 2.0]}}}, "verdict": {}},
            "grid": {"chosen": {"chosen": "g0001", "gates": {"G1": False}}, "configs": [{"id": "g0001", "label": "MACD 4h", "tf": "4h"}],
                     "detail_ids": ["g0001"]},
            "details": {"s3-exam-S0": {"pairs": ["SOL/USDT:USDT"], "trades": [trade], "curve": [[0, 1.0]]},
                        "s3-g0001": {"pairs": ["SOL/USDT:USDT"], "trades": [trade], "curve": []}}}


def test_search3_store_detail_and_chart_trades(tmp_path):
    from aitrader import search3lab
    reg = Registry(tmp_path / "r.sqlite")
    search3lab.store_status(reg, {"run_id": "9", "stage": "fetch", "shard": 2, "fetch": {"coins": 40}})
    assert search3lab.store_report(reg, _export()) == 2
    ov = search3lab.overview(reg)
    assert "details" not in ov["report"] and ov["status"]["stage"] == "done"
    assert ov["report"]["exam"]["stages"]["open"]["S0"]["bp_per_trade"][1] is None     # NaN never reaches the browser
    d = search3lab.detail(reg, "s3-g0001")
    assert d["meta"]["label"] == "MACD 4h" and d["detail"]["trades"][0][9] == 185.0
    assert search3lab.detail(reg, "s3-nope") is None
    ch = search3lab.chart_trades(reg, "s3-exam-S0", "SOL/USDT:USDT")
    assert ch["trades"][0]["why"] == "sl" and ch["trades"][0]["ret"] == 0.0185
    assert search3lab.label(reg, "s3-g0001")["method"] == "MACD 4h"


def test_lab_import_keeps_search3(tmp_path):
    from aitrader import lab, search3lab
    from aitrader.settings import Settings
    s = Settings(data_dir=tmp_path, app_dir=ROOT)
    s.ensure_dirs()
    reg = Registry(s.registry_path)
    lab.apply_import(s, reg, {"search3_status": {"run_id": "9", "stage": "list", "listing": {"coins": 600}}})
    lab.apply_import(s, reg, {"search3": _export()})
    assert search3lab.overview(reg)["report"]["grid"]["chosen"]["chosen"] == "g0001"
    msgs = [r["message"] for r in reg.q("SELECT message FROM events ORDER BY id DESC LIMIT 5")]
    assert any("search v3" in m for m in msgs)


def test_search3_page_and_api(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    import importlib
    monkeypatch.setenv("AITRADER_DATA", str(tmp_path))
    monkeypatch.setenv("WEB_PASSWORD", "pw")
    monkeypatch.setenv("FT_API_URL", "http://127.0.0.1:9")
    import aitrader.settings as settings
    settings._settings = None
    import aitrader.web.app as webapp
    importlib.reload(webapp)
    from fastapi.testclient import TestClient

    from aitrader import search3lab
    client = TestClient(webapp.app)
    a = ("admin", "pw")
    assert client.get("/api/search3", auth=a).json() == {"status": {}, "report": {}}
    search3lab.store_report(Registry(webapp.S.registry_path), _export())
    assert client.get("/api/search3", auth=a).json()["report"]["grid"]["chosen"]["chosen"] == "g0001"
    assert client.get("/api/search3/detail", params={"id": "s3-g0001"}, auth=a).json()["detail"]["trades"]
    assert client.get("/api/search3/detail", params={"id": "s3-x"}, auth=a).status_code == 404
    ch = client.get("/api/chart/trades", params={"pair": "SOL/USDT:USDT", "sid": "s3-g0001"}, auth=a).json()
    assert ch["history"]["s3-g0001"]["trades"] and ch["labels"]["s3-g0001"]["method"] == "MACD 4h"
    html = client.get("/", auth=a).text
    assert 'id="s3Lab"' in html and 'data-lab-target="searchPanel"' in html and "/static/search3.js" in html
    assert "openDetail" in client.get("/static/search3.js").text

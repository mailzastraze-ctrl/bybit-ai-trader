"""«Поиск v3» CLI (workflow `search3.yml`; docs/SEARCH3.md).

  python -m search3 protocol [--write]                 register / check research/search3/protocol.json
  python -m search3 plan                               what this run computes (GITHUB_OUTPUT)
  python -m search3 list  --out DIR                    every crypto USDT perpetual (+ closed) → listing.json (16 shards)
  python -m search3 fetch --out DIR --shard K          2h candles + funding from launch (incremental cache)
  python -m search3 panel --caches DIR --listing F --fetch DIR --out DIR      the grid's panel + the data inventory
  python -m search3 anchors --out F                    the exam's dates (retro + passed forward dates)
  python -m search3 pairs --listing F --shard K --out F
  python -m search3 exam-b --exam-a DIR --anchors F --out F                  S3 candidates per date
  python -m search3 world --dir DIR --out F            one grid world → its summary
  python -m search3 merge --out research/search3 [...] [--import]            report, choices, forward, control room
  python -m search3 status --stage S [--shard K] [--message M]               progress for the control room
"""

from __future__ import annotations

import argparse
import calendar
import json
import logging
import os
import subprocess
import time
from pathlib import Path

log = logging.getLogger("search3")
ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "research/search3"


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(prog="search3")
    ap.add_argument("cmd", choices=["protocol", "plan", "list", "fetch", "panel", "anchors", "pairs", "exam-b", "worlds", "world", "merge",
                                    "status"])
    ap.add_argument("--job", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=16)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=16)
    ap.add_argument("--listing", type=Path)
    ap.add_argument("--caches", type=Path)
    ap.add_argument("--fetch", type=Path)
    ap.add_argument("--anchors", type=Path)
    ap.add_argument("--exam-a", dest="exam_a", type=Path)
    ap.add_argument("--exam-c", dest="exam_c", type=Path)
    ap.add_argument("--candidates", type=Path)
    ap.add_argument("--worlds", type=Path)
    ap.add_argument("--real", type=Path)
    ap.add_argument("--panel", type=Path)
    ap.add_argument("--grid-forward", dest="grid_forward", type=Path)
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--stage", default="")
    ap.add_argument("--message", default="")
    ap.add_argument("--import", dest="do_import", action="store_true")
    ap.add_argument("--server", default=os.environ.get("LAB_SERVER", ""))
    ap.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    a = ap.parse_args(argv)
    now_ms = int(time.time() * 1000)
    from search3 import protocol as PR

    if a.cmd == "protocol":
        reg = PR.check(write=a.write)
        log.info("protocol %s (%d grid configurations)", reg["spec_hash"][:12], len(reg["grid_list"]))
        return 0
    if a.cmd == "plan":
        return plan(now_ms)
    if a.cmd == "status":
        return status(a)
    if a.cmd == "anchors":
        from search3 import exam as EX
        doc = EX.anchors_doc(now_ms)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(doc))
        log.info("exam: %d dates", len(doc["windows"]))
        return 0
    if a.cmd == "pairs":
        doc = json.loads(a.listing.read_text())
        rows = [c["pair"] for c in doc["coins"] if c["shard"] == a.shard]
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text("\n".join(rows))
        return 0
    if a.cmd == "exam-b":
        from search3 import exam as EX
        res = EX.load_results(a.exam_a, "ea-*.json")
        anchors = json.loads(a.anchors.read_text())
        doc = EX.candidates(EX.index_a(res), anchors["windows"])
        a.out.write_text(json.dumps(doc))
        log.info("S3 candidates for %d dates", len(doc["anchors"]))
        return 0
    if a.cmd == "worlds":
        print(",".join(x for i, x in enumerate(world_list()) if i % a.jobs == a.job))
        return 0
    if a.cmd == "world":
        from search3 import grid as G
        s = G.summarize(a.dir)
        a.out.write_text(json.dumps(s, default=float))
        log.info("%s: best t %.2f, chosen %s", s["world"], s["max_t"], s.get("chosen"))
        return 0
    if a.cmd == "merge":
        return merge(a, now_ms)

    from aitrader.research.universe import Relay
    from search3 import data as D
    if a.cmd == "list":
        from intraday import data as ID
        doc = ID.listing(Relay(a.server, a.run_id), now_ms, a.shards)
        doc["now"] = now_ms
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "listing.json").write_text(json.dumps(doc, indent=0))
        log.info("search3 listing: %d coins (%d closed)", len(doc["coins"]), sum(c["status"] != "Trading" for c in doc["coins"]))
        return 0
    if a.cmd == "fetch":
        doc = json.loads((a.out / "listing.json").read_text())
        done = D.refresh_shard(Relay(a.server, a.run_id), doc, a.shard, a.out / "cache", now_ms)
        (a.out / f"fetch-{a.shard}.json").write_text(json.dumps(done))
        log.info("shard %d: %d coins, %d series, %d failed", a.shard, done["coins"], done["series"], len(done["failed"]))
        return 0 if len(done["failed"]) <= max(3, done["coins"] // 10) else 1
    if a.cmd == "panel":
        doc = json.loads(a.listing.read_text())
        caches = sorted(p for p in a.caches.iterdir() if p.is_dir()) if a.caches else []
        meta = D.build_panel(caches, doc, a.out, now_ms, PR.EXT, 120, 120)
        firsts, statuses = {}, {c["pair"]: c["status"] for c in doc["coins"]}
        for f in sorted(a.fetch.rglob("fetch-*.json")) if a.fetch else []:
            firsts.update(json.loads(f.read_text()).get("first") or {})
        dates = [w["anchor"] for w in PR.windows(now_ms)]
        y = 2021
        while True:
            for m in (1, 4, 7, 10):
                d = PR.ms(f"{y}-{m:02d}-01T00:00:00")
                if d < now_ms:
                    dates.append(d)
            y += 1
            if PR.ms(f"{y}-01-01T00:00:00") > now_ms:
                break
        inv = D.inventory(firsts, statuses, sorted(set(dates)), now_ms)
        (a.out / "inventory.json").write_text(json.dumps(inv))
        log.info("panel: %d coins, %d days; inventory %d dates", len(meta["coins"]), meta["nd"], len(inv))
        return 0
    return 1


def world_list() -> list[str]:
    """Every world of the grid: the real one, the null worlds, the planted worlds per level (fixed seeds)."""
    from search3.protocol import PROTOCOL as P
    w = ["real"] + [f"null:{i}" for i in range(1, P["grid"]["null_worlds"] + 1)]
    base = {"0": 10001, "20": 20001, "50": 30001}
    for bp, n in P["grid"]["calibration"]["levels_bp"].items():
        w += [f"plant:{bp}:{base[bp] + i}" for i in range(n)]
    return w


# ---------------------------------------------------------------------------- plan
def plan(now_ms: int) -> int:
    from search3 import protocol as PR
    retro = RES / "exam/retro.json"
    retro_done = retro.exists() and json.loads(retro.read_text()).get("sealed_opened")
    fwd = [w for w in PR.windows(now_ms) if w["stage"] == "forward"]
    out = {
        "exam": "true" if (not retro_done or fwd) else "false",
        "exam_only": "" if not retro_done else ",".join(str(w["k"]) for w in fwd),
        "grid_full": "false" if (RES / "grid/choices.json").exists() else "true",
        "grid_forward": "true" if (RES / "grid/choices.json").exists() and fwd else "false",
    }
    out["grid_only"] = ""
    if out["grid_forward"] == "true":
        out["grid_only"] = json.loads((RES / "grid/choices.json").read_text()).get("chosen") or ""
    lines = [f"{k}={v}" for k, v in out.items()]
    print("\n".join(lines))
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as fh:
            fh.write("\n".join(lines) + "\n")
    return 0


def status(a) -> int:
    upd = {"run_id": a.run_id, "stage": a.stage, "message": a.message or None}
    if a.stage == "fetch" and a.out:
        f = a.out / f"fetch-{a.shard}.json"
        d = json.loads(f.read_text()) if f.exists() else {}
        upd["shard"] = a.shard
        upd["fetch"] = {"coins": d.get("coins"), "series": d.get("series"), "failed": len(d.get("failed") or [])}
    if a.stage == "list" and a.out and (a.out / "listing.json").exists():
        doc = json.loads((a.out / "listing.json").read_text())
        upd["listing"] = {"coins": len(doc["coins"]), "closed": sum(c["status"] != "Trading" for c in doc["coins"]), "shards": doc.get("shards")}
    try:
        from aitrader.research.labclient import LabClient
        res = LabClient(a.server, a.run_id).import_batch({"search3_status": upd}) if a.server else None
        log.info("status %s: %s", a.stage, res)
    except Exception as e:  # noqa: BLE001 – progress is best effort
        log.warning("status %s: %s", a.stage, e)
    return 0


# ---------------------------------------------------------------------------- merge
def _read(f: Path, default=None):
    try:
        return json.loads(f.read_text()) if f and f.exists() else default
    except (OSError, ValueError):
        return default


def merge(a, now_ms: int) -> int:
    import numpy as np

    from search3 import exam as EX
    from search3 import grid as G
    from search3 import protocol as PR
    from search3 import report as RP
    from search3 import stats as S

    reg = PR.check()
    out: Path = a.out
    (out / "exam").mkdir(parents=True, exist_ok=True)
    (out / "grid").mkdir(parents=True, exist_ok=True)
    (out / "forward").mkdir(parents=True, exist_ok=True)
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    panel = _read(a.panel / "panel.json") if a.panel else None
    data_end = int(panel["end_ms"]) if panel else now_ms
    inv = _read(a.panel / "inventory.json", []) if a.panel else []
    if inv:
        (out / "inventory.json").write_text(json.dumps(inv, indent=0))
    else:
        inv = _read(out / "inventory.json", [])
    exp: dict = {"created": created, "run_id": a.run_id, "protocol": {"spec_hash": reg["spec_hash"], "registered": reg["registered"]},
                 "inventory": inv, "exam": {}, "grid": {}, "forward": {}, "details": {}}

    # ------------------------------------------------------------------ exam
    retro = _read(out / "exam/retro.json")
    if a.exam_a and a.exam_a.exists():
        A = EX.load_results(a.exam_a, "ea-*.json")
        Cr = EX.load_results(a.exam_c, "ec-*.json") if a.exam_c else []
        cands = _read(a.candidates, {"anchors": {}})
        anchors = json.loads(a.anchors.read_text())
        rwin = [w for w in anchors["windows"] if w["k"] > 0]
        if any(int(r["k"]) > 0 for r in A):
            sealed_complete = all(w["end"] <= data_end for w in rwin if w["stage"] == "sealed")
            ad = anchors | {"windows": rwin}
            choices = out / "exam/choices.json"
            if not choices.exists():
                r0 = EX.run(A, Cr, cands, ad, data_end, sealed_open=False)
                choices.write_text(json.dumps({"frozen": created, "rules": ["S0", "S3"], "open": r0["stages"].get("open"),
                                               "verdict_open": {k: v["open"] for k, v in r0["verdict"].items()}}, indent=1, default=float))
            retro = EX.run(A, Cr, cands, ad, data_end, sealed_open=sealed_complete) | {"sealed_opened": sealed_complete, "created": created}
            (out / "exam/retro.json").write_text(json.dumps(RP.clean(retro)))
        fwin = [w for w in anchors["windows"] if w["k"] <= 0]
        if fwin and any(int(r["k"]) <= 0 for r in A):
            frozen = {}
            for w in fwin:
                fz = _read(out / f"forward/picks-{w['anchor']}.json")
                if fz:
                    frozen[str(w["anchor"])] = fz
            fwd = EX.run(A, Cr, cands, anchors | {"windows": fwin}, data_end, sealed_open=False, frozen=frozen)
            for anc, picks in fwd["forward_picks"].items():
                f = out / f"forward/picks-{anc}.json"
                if not f.exists():
                    f.write_text(json.dumps(picks | {"anchor": int(anc), "frozen": created}, indent=0))
            exp["forward"]["exam"] = {k: v for k, v in fwd.items() if k in ("stages", "windows", "curve")}
            exp["details"]["s3-fwd-S0"] = RP.detail_from_trades(fwd["trades"]["S0"]["pairs"], fwd["trades"]["S0"]["trades"], fwd["curve"]["S0"], None,
                                                                fwd["trades"]["S0"]["n"])
    if retro:
        exp["exam"] = {k: v for k, v in retro.items() if k not in ("trades", "forward_picks")}
        for r in ("S0", "S3"):
            t = retro["trades"][r]
            exp["details"][f"s3-exam-{r}"] = RP.detail_from_trades(t["pairs"], t["trades"], retro["curve"][r], None, t["n"])

    # ------------------------------------------------------------------ grid
    gch, gsave = out / "grid/choices.json", out / "grid/grid.json"
    labels = {c["id"]: c for c in _grid_labels()}
    summaries = [_read(f) for f in sorted(a.worlds.rglob("summary-*.json"))] if a.worlds and a.worlds.exists() else []
    summaries = [s for s in summaries if s]
    n_null = sum(1 for s in summaries if s["kind"] == "null")
    need = int(os.environ.get("SEARCH3_MIN_NULLS", reg["grid"]["null_worlds"]))
    if summaries and not gch.exists() and n_null < need:
        # the registered luck threshold needs every null world: no choice now, the next run computes the grid again
        log.warning("grid: only %d of %d null worlds finished – no choice in this run", n_null, need)
        exp["grid"] = {"pending": f"{n_null} of {need} null worlds finished; the grid runs again"}
    if summaries and not gch.exists() and n_null >= need and any(s["kind"] == "real" for s in summaries):
        null = G.null_thresholds(summaries, len(labels) or 2000)
        real = next(s for s in summaries if s["kind"] == "real")
        # the choice and the gates before the sealed period are written first
        pre = G.finish(real, null)
        gch.write_text(json.dumps({"frozen": created, "chosen": pre.get("chosen"), "label": labels.get(pre.get("chosen") or "", {}).get("label"),
                                   "t": pre.get("chosen_t"), "gates_before_sealed": {k: v for k, v in (pre.get("gates") or {}).items() if k not in ("G6", "G7")}},
                                  indent=1, default=float))
        planted_id = _planted_id(labels)
        rw = G.load(a.real) if a.real and (a.real / "meta.json").exists() else None
        rows = G.config_rows(rw, labels) if rw else []
        chosen = {k: v for k, v in pre.items() if k not in ("dsr_in",)} | {"label": labels.get(pre.get("chosen") or "", {}).get("label")}
        gdoc = {"created": created, "null": {k: v for k, v in null.items() if k != "max_t"} |
                {"real_beats_share": round(float(np.mean(np.array(null["max_t"]) < real["max_t"])), 3) if null["max_t"] else None},
                "calibration": G.calibration(summaries, null, planted_id), "planted_id": planted_id, "chosen": chosen,
                "confirmed": bool(pre.get("confirmed")), "configs": rows, "periods": (rw or {}).get("meta", {}).get("periods"),
                "day0": (rw or {}).get("meta", {}).get("day0"), "coins": (rw or {}).get("meta", {}).get("coins")}
        if rw and a.panel:
            top = [r["id"] for r in sorted((r for r in rows if r["eligible"]), key=lambda r: -r["search"]["t"])[:10]]
            ids = list(dict.fromkeys([x for x in [pre.get("chosen"), planted_id, *top] if x]))
            det = _grid_detail(a.panel, ids)
            gdet = {}
            for cid in ids:
                c = det["configs"].get(cid)
                if not c:
                    continue
                i = rw["meta"]["configs"].index(cid)
                d0 = rw["meta"]["day0"]
                curve = [[int((d0 + d) * 86_400_000), round(float(v), 2)] for d, v in enumerate(np.cumsum(rw["pnl"][i])) if d % 3 == 0]
                per = {k: [int((d0 + p[0]) * 86_400_000), int((d0 + p[1]) * 86_400_000)] for k, p in rw["meta"]["periods"].items()}
                gdet[f"s3-{cid}"] = RP.detail_from_trades(det["pairs"], c["trades"], curve, per)
            (out / "grid/details.json").write_text(json.dumps(RP.clean(gdet), separators=(",", ":")))
            gdoc["detail_ids"] = ids
        gsave.write_text(json.dumps(RP.clean(gdoc)))
    gdoc = _read(gsave) if gch.exists() else None
    if gdoc:
        exp["grid"] = gdoc
        exp["details"].update(_read(out / "grid/details.json", {}) or {})
    # the grid winner forward: its daily P&L from the first 21-day date after its choice
    ch = _read(gch)
    if ch and ch.get("chosen") and a.grid_forward and (a.grid_forward / "real/meta.json").exists():
        gw = G.load(a.grid_forward / "real")
        frozen_ms = calendar.timegm(time.strptime(ch["frozen"], "%Y-%m-%dT%H:%M:%SZ")) * 1000
        starts = [w["anchor"] for w in PR.windows(now_ms) if w["stage"] == "forward" and w["anchor"] >= frozen_ms]
        if starts and ch["chosen"] in gw["meta"]["configs"]:
            i = gw["meta"]["configs"].index(ch["chosen"])
            d0 = starts[0] // 86_400_000 - gw["meta"]["day0"]
            series = gw["pnl"][i, d0:]
            exp["forward"]["grid"] = {"start": starts[0], "days": int(len(series)), "pnl_bp": round(float(series.sum()), 2), **S.nw(series)}

    # ------------------------------------------------------------------ forward verdict
    fw = exp["forward"]
    fw.update({"start": PR.F0, "evaluation": PR.FORWARD_EVAL,
               "frozen": sorted(int(f.stem.split("-")[1]) for f in (out / "forward").glob("picks-*.json"))})
    st = ((fw.get("exam") or {}).get("stages") or {}).get("forward")
    if now_ms >= PR.FORWARD_EVAL and st and st.get("opened"):
        p = {k: max(st[k]["vs_base"]["p"], st[k]["vs_cash"]["p"]) for k in ("S0", "S3")}
        if fw.get("grid"):
            p["G"] = S.p_one_sided(fw["grid"]["t"])
        h = S.holm(p)
        fw["verdict"] = h
        fw["verdict_text"] = "Verdict: " + ", ".join(f"{k} {'confirmed' if v['reject'] else 'not confirmed'} (Holm p {v['p_holm']:.3f})" for k, v in h.items())

    exp["status"] = {"exam_sealed_opened": bool((retro or {}).get("sealed_opened")), "grid_chosen": bool(ch and ch.get("chosen"))}
    exp = RP.clean(exp)
    report = {k: v for k, v in exp.items() if k != "details"}
    (out / "report.json").write_text(json.dumps(report, default=float))
    (out / "REPORT.md").write_text(RP.markdown(exp))
    work = Path(os.environ.get("SEARCH3_EXPORT", "work/search3-export.json"))
    work.parent.mkdir(parents=True, exist_ok=True)
    work.write_text(json.dumps(exp, separators=(",", ":"), default=float))
    log.info("search3 merge: exam %s, grid %s", "yes" if retro else "no", "yes" if gdoc else "no")
    if a.do_import and a.server:
        from aitrader.research.labclient import LabClient
        res = LabClient(a.server, a.run_id).import_batch({"search3": exp})
        log.info("server import: %s", res)
        if not res:
            raise SystemExit("server import failed")
    return 0


def _grid_labels() -> list[dict]:
    try:
        out = subprocess.run(["node", "-e", "const L=require('./screener/s3lib.js');console.log(JSON.stringify(L.gridConfigs().map(c=>({...c,label:L.configLabel(c)}))))"],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
        return json.loads(out)
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError) as e:
        log.warning("grid labels: %s", e)
        return []


def _planted_id(labels: dict[str, dict]) -> str | None:
    for cid, c in labels.items():
        if c["rule"] == "ema_cross" and c["tf"] == "4h" and c["mask"] == "none" and c["exit"] == "trend" and c["params"].get("fast") == 12 \
                and c["params"].get("slow") == 26:
            return cid
    return None


def _grid_detail(panel: Path, ids: list[str]) -> dict:
    f = Path("work/search3-detail.json")
    f.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["node", str(ROOT / "screener/grid.js"), "--panel", str(panel), "--detail", ",".join(ids), "--out", str(f)], check=True)
    return json.loads(f.read_text())


if __name__ == "__main__":
    raise SystemExit(main())

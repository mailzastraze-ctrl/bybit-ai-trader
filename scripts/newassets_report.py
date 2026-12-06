"""Report of the new assets lab (newassets.yml): the shadow's frozen champion rules on the assets no search has
covered – young coins (90–900 days on Bybit) and Bybit's TradFi perpetuals – per rule and per kind of asset.

    python scripts/newassets_report.py CONFIGS RAW_DIR LIST OUT_DIR RUN_ID NULLS
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prehistory_report import _num, portfolio  # noqa: E402

KINDS = {"young": "молодые монеты", "stock": "акции и ETF", "metal": "металлы", "energy": "нефть и газ"}


def main() -> None:
    configs_p, raw, list_p, out_dir, run_id, nulls = sys.argv[1:7]
    configs = {c["id"]: c for c in json.loads(Path(configs_p).read_text())}
    assets = json.loads(Path(list_p).read_text())
    res = {}
    for f in sorted(Path(raw).rglob("prehistory-*.json")):
        for job in json.loads(f.read_text()).get("jobs") or []:
            for r in job.get("results") or []:
                res[r["id"]] = r
    cover = {}
    for f in sorted(Path(raw).rglob("coverage-*.json")):
        for c in json.loads(f.read_text()):
            cover[c["pair"]] = c
    rules: dict[str, dict] = {}
    for cid, c in configs.items():
        r = res.get(cid) or {}
        ok = r.get("status") == "ok" and (r.get("pre") or {}).get("trades", 0) >= 5 and r.get("p_null") is not None
        g = rules.setdefault(c["origin"], {"id": c["origin"], "name": c["name"], "timeframe": c["timeframe"], "params": c["params"],
                                           "exits": c["exits"], "kinds": {}})
        k = g["kinds"].setdefault(c["kind"], {"assets": 0, "judged": 0, "profitable": 0, "p10": 0, "curves": [], "tpm": 0.0,
                                               "best": []})
        k["assets"] += 1
        if not ok:
            continue
        k["judged"] += 1
        k["profitable"] += (r["pre"].get("net") or 0) > 0
        k["p10"] += r["p_null"] <= 0.1
        k["curves"].append(r.get("curve"))
        k["tpm"] += r["pre"].get("tpm") or 0
        k["best"].append({"pair": c["pair"], "p": r["p_null"], "cagr": r["pre"].get("cagr"), "trades": r["pre"].get("trades")})
    for g in rules.values():
        for k in g["kinds"].values():
            k["portfolio"] = portfolio(k.pop("curves"), k.pop("tpm") / 30.44) if k["judged"] else None
            k["best"] = sorted(k["best"], key=lambda b: b["p"])[:8]
    doc = {"created": datetime.now(UTC).isoformat(timespec="seconds"), "run_id": run_id, "nulls": nulls,
           "counts": assets.get("counts"), "with_candles": sum(1 for c in cover.values() if c.get("ok")), "rules": list(rules.values())}
    o = Path(out_dir)
    o.mkdir(parents=True, exist_ok=True)
    (o / "report.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    cnt = assets.get("counts") or {}
    lines = ["# Новые активы: правила чемпионов на монетах и TradFi, которых поиск не видел", "",
             f"Прогон {run_id}, {doc['created']}. Только исследование: ничего не торгует.", "",
             "Все поиски брали только монеты, которые торгуются на Bybit дольше 900 дней (225 штук). Здесь — то, что они пропускали: "
             + ", ".join(f"{KINDS.get(k, k)} — {v}" for k, v in cnt.items()) + f" (свечи есть у {doc['with_candles']}). "
             f"32 правила тени без изменений; мерило — {nulls} «пустых» копий истории каждого актива. История короткая "
             "(от 3 месяцев), поэтому оценивается актив, где после разогрева индикаторов осталось ≥ 60 дней и ≥ 5 сделок. "
             "Одно везение дало бы «шанс везения ≤ 10 %» примерно на 1 активе из 10. Портфель — все оценённые активы вида "
             "поровну, плечо 1.", ""]
    for kind in [k for k in ("young", "stock", "metal", "energy") if any(k in g["kinds"] for g in rules.values())]:
        rows = [g for g in rules.values() if (g["kinds"].get(kind) or {}).get("judged")]
        rows.sort(key=lambda g: -((g["kinds"][kind].get("portfolio") or {}).get("cagr") or -1e9))
        lines += [f"## {KINDS.get(kind, kind).capitalize()}", "",
                  "| Правило | Оценено | В плюсе | Шанс везения ≤ 10 % | Портфель: % в год | Худшая просадка | Сделок в день | Лучшие (шанс везения) |",
                  "|---|---|---|---|---|---|---|---|"]
        for g in rows:
            k = g["kinds"][kind]
            pf = k.get("portfolio") or {}
            best = ", ".join(f"{b['pair'].split('/')[0]} {_num(b['p'] * 100, 1)} %" for b in k["best"][:5] if b["p"] <= 0.1) or "–"
            lines.append(f"| {g['name']} {g['timeframe']} {'/'.join(str(v) for kk, v in g['params'].items() if kk not in ('zero', 'model'))} | "
                         f"{k['judged']} из {k['assets']} | {k['profitable']} ({_num(k['profitable'] / k['judged'] * 100, 0)} %) | "
                         f"{k['p10']} ({_num(k['p10'] / k['judged'] * 100, 0)} %) | {_num(pf.get('cagr'))} % | {_num(pf.get('dd'))} % | "
                         f"{_num(pf.get('trades_day'), 1)} | {best} |")
        lines.append("")
    lines += ["На демо ничего не попадает без решения владельца."]
    (o / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:60]))


if __name__ == "__main__":
    main()

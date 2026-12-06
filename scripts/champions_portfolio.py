"""Portfolio of the market-wide champions («портфель чемпионов»): every rule that held on both windows, together.

Owner, 06.12.2026: «Продолжай поиск чемпионов». Each rule is a top-80 portfolio already (1/80 of its capital per
coin, 1x; weekly equity points in the lab's reports). Here the rules share the capital equally (1/R each, rebalanced
weekly), on the early history (2018–2023, Binance) and on the recent Bybit years, from the committed reports:

  research/prehistory/report.json, research/prehistory/recent/report.json   (MACD 12h of the shadow)
  research/marketwide/early/report.json, research/marketwide/recent/report.json   (forward market-wide search)
  research/marketwide/reverse/recent/report.json + research/marketwide/stage1 of the reverse search (if present)

    python scripts/champions_portfolio.py OUT_DIR
"""

from __future__ import annotations

import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

WEEK = 7 * 86_400_000


def _load(p: str) -> dict:
    f = Path(p)
    try:
        return json.loads(f.read_text()) if f.exists() else {}
    except (OSError, ValueError):
        return {}


def _num(v, nd: int = 1) -> str:
    try:
        return f"{float(v):.{nd}f}".replace(".", ",").replace("-", "−")
    except (TypeError, ValueError):
        return "–"


def weekly(curve: list) -> dict[int, float]:
    """[[ms, equity], …] (weekly points) → {week index: return of that week}."""
    out, prev = {}, None
    for t, v in curve or []:
        w = int(t // WEEK)
        if prev is not None and prev[1] > 0 and w != prev[0]:
            out[w] = v / prev[1] - 1
        prev = (w, v)
    return out


def combine(series: list[dict[int, float]]) -> dict:
    weeks = sorted(set().union(*series)) if series else []
    if not weeks:
        return {}
    value, peak, dd, years, rets = 1.0, 1.0, 0.0, {}, []
    for w in weeks:
        rs = [s[w] for s in series if w in s]
        r = sum(rs) / len(rs) if rs else 0.0
        rets.append(r)
        value *= 1 + r
        peak = max(peak, value)
        dd = max(dd, 1 - value / peak)
        y = datetime.fromtimestamp(w * WEEK / 1000, UTC).year
        years[y] = years.get(y, 1.0) * (1 + r)
    span = max(len(weeks) / 52.18, 1e-9)
    mean = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / max(len(rets) - 1, 1))
    return {"weeks": len(weeks), "cagr": round((value ** (1 / span) - 1) * 100, 2), "dd": round(dd * 100, 2),
            "sharpe": round(mean / sd * math.sqrt(52.18), 2) if sd > 0 else None,
            "years": {str(y): round((v - 1) * 100, 1) for y, v in sorted(years.items())}}


def corr(a: dict[int, float], b: dict[int, float]) -> float | None:
    ks = sorted(set(a) & set(b))
    if len(ks) < 20:
        return None
    x, y = [a[k] for k in ks], [b[k] for k in ks]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sxy = sum((p - mx) * (q - my) for p, q in zip(x, y, strict=True))
    sxx, syy = sum((p - mx) ** 2 for p in x), sum((q - my) ** 2 for q in y)
    return round(sxy / math.sqrt(sxx * syy), 2) if sxx > 0 and syy > 0 else None


def holds(f: dict | None) -> bool:
    return bool(f and f.get("coins") and ((f.get("portfolio_top") or {}).get("cagr") or 0) > 0
                and f["profitable"] / f["coins"] >= 0.55 and f["p10"] / f["coins"] >= 0.2)


def rules() -> list[dict]:
    """Every rule with a top-80 curve on both windows that holds on its unseen window."""
    out = []
    shadow = _load("research/shadow/protocol.json").get("variants") or []
    pe = {f["origin"]: f for f in _load("research/prehistory/report.json").get("families") or []}
    pr = {f["origin"]: f for f in _load("research/prehistory/recent/report.json").get("families") or []}
    for v in shadow:
        if v["id"].startswith("macd12-") and v.get("origin") in pe and v["origin"] in pr and holds(pe[v["origin"]]):
            out.append({"id": v["id"], "label": f"MACD 12h {v['params']['fast']}/{v['params']['slow']}/{v['params']['signal']}",
                        "source": "отбор → другие монеты", "early": pe[v["origin"]], "recent": pr[v["origin"]]})
    me = {f["origin"]: f for f in _load("research/marketwide/early/report.json").get("families") or []}
    mr = {f["origin"]: f for f in _load("research/marketwide/recent/report.json").get("families") or []}
    for p in _load("research/marketwide/picks.json").get("picks") or []:
        if holds(me.get(p["id"])) and p["id"] in mr:
            out.append({"id": p["id"], "label": f"{p['name']} {p['timeframe']} " + "/".join(str(x) for k, x in p["params"].items() if k != "zero"),
                        "source": "поиск для рынка", "early": me[p["id"]], "recent": mr[p["id"]]})
    re_ = {f["origin"]: f for f in _load("research/marketwide/reverse/early/report.json").get("families") or []}
    rr = {f["origin"]: f for f in _load("research/marketwide/reverse/recent/report.json").get("families") or []}
    seen = {r["id"] for r in out}
    for p in _load("research/marketwide/reverse/picks.json").get("picks") or []:
        if p["id"] in seen or not holds(rr.get(p["id"])) or p["id"] not in re_:
            continue
        out.append({"id": p["id"], "label": f"{p['name']} {p['timeframe']} " + "/".join(str(x) for k, x in p["params"].items() if k != "zero"),
                    "source": "обратный поиск", "early": re_[p["id"]], "recent": rr[p["id"]]})
    return out


def main() -> None:
    out_dir = Path(sys.argv[1])
    rs = rules()
    for r in rs:
        r["we"] = weekly((r["early"].get("portfolio_top") or {}).get("curve"))
        r["wr"] = weekly((r["recent"].get("portfolio_top") or {}).get("curve"))
        r["solo_early"] = combine([r["we"]])
        r["solo_recent"] = combine([r["wr"]])
    # the champions portfolio: all rules; and a lean core – the three with the best recent return ÷ drawdown,
    # chosen on the recent window only, so the early window judges the choice
    core = sorted(rs, key=lambda r: -((r["solo_recent"].get("cagr") or 0) / max(r["solo_recent"].get("dd") or 1, 1)))[:3]
    books = {
        "все правила": rs,
        "ядро (3 лучших по доходу ÷ просадке за 2024–2026)": core,
    }
    res = {}
    for name, members in books.items():
        res[name] = {"rules": [m["label"] for m in members], "early": combine([m["we"] for m in members]),
                     "recent": combine([m["wr"] for m in members])}
    cr = [c for i, a in enumerate(rs) for b in rs[i + 1:] if (c := corr(a["wr"], b["wr"])) is not None]
    doc = {"created": datetime.now(UTC).isoformat(timespec="seconds"), "books": res,
           "rules": [{k: r[k] for k in ("id", "label", "source", "solo_early", "solo_recent")} for r in rs],
           "mean_corr_recent": round(sum(cr) / len(cr), 2) if cr else None}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "portfolio.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    lines = ["# Портфель чемпионов: правила для всего рынка вместе", "",
             f"{doc['created']}. Только расчёт по отчётам лаборатории: ничего не торгует. Каждое правило — портфель топ-80 (1/80 на монету, "
             "плечо 1); правила делят депозит поровну, раз в неделю. 2018–2023 — ранняя история Binance (монеты, у которых она есть), "
             "2024–2026 — Bybit. Средняя корреляция недельных результатов правил: "
             f"{_num(doc['mean_corr_recent'], 2)} (1 — двигаются одинаково).", "",
             "| Портфель | Правил | 2018–2023: % в год | Худшая просадка | 2024–2026: % в год | Худшая просадка | По годам 2024–2026 |",
             "|---|---|---|---|---|---|---|"]
    for name, b in res.items():
        ys = ", ".join(f"{y}: {_num(v, 0)} %" for y, v in b["recent"].get("years", {}).items())
        lines.append(f"| {name} | {len(b['rules'])} | {_num(b['early'].get('cagr'))} % | {_num(b['early'].get('dd'))} % | "
                     f"{_num(b['recent'].get('cagr'))} % | {_num(b['recent'].get('dd'))} % | {ys} |")
    lines += ["", "## Каждое правило отдельно", "",
              "| Правило | Откуда | 2018–2023: % в год / просадка | 2024–2026: % в год / просадка |", "|---|---|---|---|"]
    for r in sorted(rs, key=lambda r: -(r["solo_recent"].get("cagr") or 0)):
        lines.append(f"| {r['label']} | {r['source']} | {_num(r['solo_early'].get('cagr'))} % / {_num(r['solo_early'].get('dd'))} % | "
                     f"{_num(r['solo_recent'].get('cagr'))} % / {_num(r['solo_recent'].get('dd'))} % |")
    lines += ["", "Ядро: " + "; ".join(res["ядро (3 лучших по доходу ÷ просадке за 2024–2026)"]["rules"]) + ".",
              "", "Недельные точки: просадка внутри недели не видна, реальная может быть немного больше. С плечом 2 доход и просадка "
              "примерно вдвое больше. На демо ничего не попадает без решения владельца."]
    (out_dir / "PORTFOLIO.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

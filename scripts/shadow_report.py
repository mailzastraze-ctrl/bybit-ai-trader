"""Report of the MACD 12h shadow (shadow.yml; research/shadow/protocol.json) in plain words for the owner.

The universe (the 80 screened coins with the highest 30-day turnover) is frozen at the first run in
research/shadow/universe.json and never recomputed.

    python scripts/shadow_report.py PROTOCOL RAW_DIR INSTRUMENTS OUT_DIR RUN_ID
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

DAY_MS = 86_400_000
TOP = 80


def _num(v, nd: int = 1) -> str:
    try:
        return f"{float(v):.{nd}f}".replace(".", ",").replace("-", "−")
    except (TypeError, ValueError):
        return "–"


def _base(pair: str) -> str:
    b = pair
    for ch in ["/", " ", ".", "@", "$", "+", ":"]:
        b = b.replace(ch, "_")
    return b


def load_raw(raw: Path) -> dict[str, dict]:
    pairs: dict[str, dict] = {}
    for f in sorted(raw.rglob("shadow-*.json")):
        pairs.update(json.loads(f.read_text()).get("pairs") or {})
    return pairs


def universe(raw_pairs: dict[str, dict], frozen: Path, names: dict[str, str], now: str, top: int = TOP) -> dict:
    if frozen.exists():
        return json.loads(frozen.read_text())
    ranked = sorted((b for b, r in raw_pairs.items() if r.get("turnover")), key=lambda b: -raw_pairs[b]["turnover"])
    doc = {"frozen": now, "rule": f"top {top} by 30-day turnover at the first run",
           "pairs": [names.get(b, b) for b in ranked[:top]],
           "turnover": {names.get(b, b): raw_pairs[b]["turnover"] for b in ranked[:top]}}
    frozen.parent.mkdir(parents=True, exist_ok=True)
    frozen.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    return doc


def book(trades: list[tuple[str, list]], coins: int, start: int, now_ms: int) -> dict:
    """Portfolio of 1/coins per coin at 1x: a trade's share = its result on the coin ÷ coins."""
    closed = [(p, t) for p, t in trades if t[6] != "end"]
    open_ = [(p, t) for p, t in trades if t[6] == "end"]
    days = max((now_ms - start) / DAY_MS, 0.0)
    by_day: dict[int, float] = {}
    for _, t in closed:
        d = int(t[1] // DAY_MS)
        by_day[d] = by_day.get(d, 0.0) + t[5] / coins
    curve, total, peak, dd = [], 0.0, 0.0, 0.0
    for d in sorted(by_day):
        total += by_day[d]
        peak = max(peak, total)
        dd = max(dd, peak - total)
        curve.append([d * DAY_MS, round(total, 3)])
    mtm = sum(t[5] for _, t in open_) / coins
    wins = sum(1 for _, t in closed if t[5] > 0)
    return {"coins": coins, "days": round(days, 1), "entries": len(trades), "closed": len(closed), "open": len(open_),
            "wins": wins, "closed_pct": round(total, 3), "open_pct": round(mtm, 3), "total_pct": round(total + mtm, 3),
            "worst_drop_pct": round(dd, 3), "entries_day": round(len(trades) / days, 2) if days >= 1 else None,
            "curve": curve}


def build(proto: dict, raw_pairs: dict, names: dict[str, str], uni: dict, run_id: str) -> dict:
    start = int(datetime.fromisoformat(proto["start"][:20].replace("Z", "+00:00")).timestamp() * 1000)
    now_ms = max((r.get("last") or 0) for r in raw_pairs.values()) + 12 * 3600 * 1000 if raw_pairs else start
    top = set(uni.get("pairs") or [])
    out = []
    for v in proto["variants"]:
        rows_top, rows_all = [], []
        for b, r in raw_pairs.items():
            pair = names.get(b, b)
            for t in (r.get("variants") or {}).get(v["id"], []):
                rows_all.append((pair, t))
                if pair in top:
                    rows_top.append((pair, t))
        exp = (v.get("expected") or {}).get("recent_top80") or {}
        if v.get("pair"):   # a single-asset champion: the whole share on its own asset
            rows_top = [(p, t) for p, t in rows_all if p == v["pair"]]
            bt = book(rows_top, 1, start, now_ms)
        else:
            bt = book(rows_top, max(len(top), 1), start, now_ms)
        days = bt["days"]
        expected = {"cagr": exp.get("cagr"), "trades_day": exp.get("trades_day"),
                    "to_date_pct": round(((1 + (exp.get("cagr") or 0) / 100) ** (days / 365) - 1) * 100, 3) if days else 0.0}
        out.append({"id": v["id"], "found_on": v.get("found_on"), "pair": v.get("pair"), "strategy": v["strategy"], "timeframe": v["timeframe"],
                    "params": v["params"], "exits": v["exits"],
                    "primary": v["id"] == proto.get("primary", "").split(" ")[0], "top80": bt, "expected": expected,
                    "all": {k: x for k, x in book(rows_all, max(len(raw_pairs), 1), start, now_ms).items() if k != "curve"},
                    "trades": [[p, *t] for p, t in sorted(rows_top, key=lambda x: x[1][0])][-400:]})
    return {"created": datetime.now(UTC).isoformat(timespec="seconds"), "run_id": run_id, "start": proto["start"][:20],
            "data_to": now_ms - 12 * 3600 * 1000 if raw_pairs else None, "coins_with_data": len(raw_pairs),
            "universe": {"frozen": uni.get("frozen"), "coins": len(top)}, "variants": out}


def markdown(doc: dict) -> str:
    out = [
        ("# Тень акций: правила поиска на акциях Bybit" if "stock" in doc.get("kind", "") else "# Тень: MACD 12h и правила для всего рынка на топ-80"),
        "",
        f"Прогон {doc['run_id'] or '–'}, {doc['created']}. Только запись: ничего не торгует, демо не меняется.",
        "",
        (f"Лучшие правила поиска на акциях Bybit записываются вперёд с {doc['start'][:10]} на {doc['universe']['coins']} акциях и ETF "
         f"(список заморожен {str(doc['universe']['frozen'])[:10]}). Каждой бумаге — равная доля депозита, плечо 1. "
         "Истории акций на Bybit всего 4–7 месяцев, поэтому только запись вперёд может проверить эти правила. "
         if doc.get("kind") == "stock" else
         f"Правила MACD 12h, которые держались на ранней истории других монет (2018–2023) и на последних годах Bybit, и правила "
         "поиска для всего рынка, выдержавшие раннюю историю, "
         f"записываются вперёд с {doc['start'][:10]} на 80 самых оборотных монетах (список заморожен {str(doc['universe']['frozen'])[:10]}). "
         "Каждой монете — 1/80 депозита, плечо 1, те же комиссии и плата за удержание, что в бэктесте. "),
        "Открытые сделки — по последней цене.",
        "",
        "| Вариант | Найден на | Дней | Входов | Закрыто (прибыльных) | Открыто | Итог с начала | Худший спад | Ожидание по бэктесту к этой дате | Входов в день (бэктест) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for v in doc["variants"]:
        b, e = v["top80"], v["expected"]
        rule = {"macd": "MACD", "hma_trend": "Разворот Hull MA", "ema_cross": "Пересечение EMA", "supertrend": "SuperTrend",
                "rsi_revert": "RSI: возврат к среднему", "zscore": "Z-score: возврат к среднему", "stoch": "Стохастик",
                "bb_revert": "Полосы Боллинджера: возврат"}.get(v.get("strategy"), v.get("strategy"))
        name = f"{rule} {v.get('timeframe')} " + "/".join(str(x) for k, x in v["params"].items() if k != "zero") + (" — основной" if v["primary"] else "")
        out.append(f"| {name} | {str(v['found_on']).split('/')[0]} | {_num(b['days'], 1)} | {b['entries']} | {b['closed']} ({b['wins']}) | "
                   f"{b['open']} | {_num(b['total_pct'], 2)} % | {_num(b['worst_drop_pct'], 2)} % | {_num(e['to_date_pct'], 2)} % | "
                   f"{_num(b['entries_day'], 1)} ({_num(e['trades_day'], 1)}) |")
    out += ["", "Решение о демо — только после ≥ 60 дней и ≥ 100 закрытых сделок (`research/shadow/protocol.json`) и только владельцем."]
    return "\n".join(out) + "\n"


def main() -> None:
    proto_p, raw, inst_p, out_dir, run_id = sys.argv[1:6]
    proto = json.loads(Path(proto_p).read_text())
    inst = json.loads(Path(inst_p).read_text())
    names = {_base(c["pair"]): c["pair"] for c in (inst.get("crypto") or []) + (inst.get("assets") or [])}
    raw_pairs = load_raw(Path(raw))
    o = Path(out_dir)
    uni = universe(raw_pairs, o / "universe.json", names, datetime.now(UTC).isoformat(timespec="seconds"), int(proto.get("top") or TOP))
    doc = build(proto, raw_pairs, names, uni, run_id) | {"kind": "stock" if "stock" in proto.get("name", "").lower() else "crypto"}
    o.mkdir(parents=True, exist_ok=True)
    (o / "report.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    (o / "REPORT.md").write_text(markdown(doc))
    print(markdown(doc))


if __name__ == "__main__":
    main()

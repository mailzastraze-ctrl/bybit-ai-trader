"""Demo audit: the bot's real trades against each strategy's own logic on Bybit's final candles (owner, 07.12.2026:
«Проверить точное соответствие реальных входов/выходов оригинальной логике всех 11 стратегий. Отсутствие пропущенных,
ложных и повторных сигналов. … Проверить стопы, трейлинг, расчёт маржи, реинвестирование и обработку обрывов соединения»).

    python scripts/demo_audit.py REGISTRY.sqlite ROWS.json ENGINE.json CACHE_DIR OUT_DIR RUN_ID

REGISTRY: the live registry backup (closed trades, events, equity); ROWS: the audited configurations (screen format);
ENGINE: screener/demo_audit_engine.js output (signals and trades of the research engine on Bybit's final candles).
Checks:
  * parity on real candles – the bot's Python signals (aitrader.families, exactly what the bot computes) against the
    research engine's (JS) on the same Bybit candles since the audit start;
  * entries – every live entry has the strategy's signal on the candle that closed just before it (else "false"), no
    signal has two entries ("duplicate"), every signal while the strategy was admitted led to an entry unless the coin
    held a position ("missed");
  * exits – each closed trade against the engine's trade from the same entry: exit candle, reason and price;
  * margin – stake ÷ (wallet ÷ admitted strategies) and leverage at every entry.
Read-only: nothing on the server changes.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src")
from aitrader.families import get_family  # noqa: E402
from aitrader.research.screen import to_params  # noqa: E402

TFM = {"15m": 15, "1h": 60, "2h": 120, "4h": 240, "6h": 360, "12h": 720}
GRACE_MIN = 45   # the bot acts on the first 15m candle after the higher candle closes (+ HTF_GRACE_ROWS)
SID = re.compile(r"\(((?:uni|gpt|owner|fw|tf)-[0-9a-z-]+)\)")


def ts(s) -> float | None:
    if s is None:
        return None
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.UTC)
    return d.timestamp() * 1000


def iso(ms: float) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime("%d.%m %H:%M")


def admissions(events: list[tuple[str, str]], start_ms: float) -> dict[str, list[list[float]]]:
    """sid → [[from, to]] from the «Допуск к новым входам» events (lifecycle); a sid first seen as removed was admitted
    before the window."""
    win: dict[str, list[list[float]]] = {}
    for at, msg in sorted(events):
        m = re.search(r"Допуск к новым входам", msg or "")
        if not m:
            continue
        t = ts(at)
        add_part, _, rem_part = msg.partition("Сняты")
        added = SID.findall(add_part.split("Добавлены", 1)[1]) if "Добавлены" in add_part else []
        removed = SID.findall(rem_part)
        for sid in added:
            w = win.setdefault(sid, [])
            if not w or w[-1][1] is not None:
                w.append([t, None])
        for sid in removed:
            w = win.setdefault(sid, [])
            if not w:
                w.append([start_ms, t])
            elif w[-1][1] is None:
                w[-1][1] = t
    return win


def admitted_count(events: list[tuple[str, str]], at_ms: float) -> int | None:
    n = None
    for at, msg in sorted(events):
        m = re.search(r"Допуск к новым входам (\d+) → (\d+)", msg or "")
        if m and ts(at) <= at_ms:
            n = int(m.group(2))
    return n


def frame(cache: Path, pair: str, tf: str) -> pd.DataFrame | None:
    b = pair
    for ch in "/ .@$+:":
        b = b.replace(ch, "_")
    f = cache / f"{b}__{tf}.json"
    if not f.exists():
        return None
    d = json.loads(f.read_text())
    return pd.DataFrame({"t": d["t"], "open": d["o"], "high": d["h"], "low": d["l"], "close": d["c"], "volume": d["v"]}).astype(float)


def exit_class(reason: str | None) -> str:
    r = str(reason or "")
    if r in ("stop_loss", "stoploss_on_exchange", "trailing_stop_loss", "managed_stop", "liquidation"):
        return "stop"
    if r == "take_profit":
        return "tp"
    if r in ("exit_signal",):
        return "signal"
    if r in ("time_exit",):
        return "time"
    return r or "?"


ENGINE_CLASS = {"sl": "stop", "trail": "stop", "liq": "stop", "tp": "tp", "signal": "signal", "time": "time", "end": "open"}


def main(reg_path: Path, rows_path: Path, eng_path: Path, cache: Path, out: Path, run_id: str, since: str = "2026-12-01") -> None:
    rows = {r["id"]: r for r in json.loads(rows_path.read_text())}
    eng = {e["id"]: e for e in json.loads(eng_path.read_text())}
    con = sqlite3.connect(reg_path)
    con.row_factory = sqlite3.Row
    start = ts(since + "T00:00:00Z")
    trades = [dict(r) for r in con.execute("SELECT * FROM live_trades WHERE open_date >= ? ORDER BY open_date", (since,))]
    events = [(r["ts"], r["message"]) for r in con.execute("SELECT ts, message FROM events WHERE ts >= ? AND message LIKE '%Допуск к новым входам%'", (since,))]
    equity = [(ts(r["ts"]), r["equity"]) for r in con.execute("SELECT ts, equity FROM equity WHERE ts >= ? ORDER BY ts", (since,))]
    kv = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM kv WHERE key IN ('reconcile', 'sigcheck', 'signals')")}
    now = max([ts(t["close_date"]) or 0 for t in trades] + [e[0] or 0 for e in equity] + [start])
    win = admissions(events, start)
    busy: dict[str, list[tuple]] = {}
    for t in trades:
        busy.setdefault(t["pair"], []).append((ts(t["open_date"]), ts(t["close_date"]) or now,
                                               (t["sleeve_id"] or "").removeprefix("manual-"), -1 if t["is_short"] else 1))
    per, details = {}, []
    for sid, row in rows.items():
        e = eng.get(sid)
        pair, tf = row["pair"], row["timeframe"]
        tfm = TFM[tf] * 60e3
        st = per.setdefault(sid, {"pair": pair.split("/")[0], "timeframe": tf, "live_trades": 0, "entries_ok": 0, "false_entries": 0,
                                  "duplicates": 0, "signals": 0, "taken": 0, "busy": 0, "missed": 0, "exits_same": 0, "exits_diff": 0,
                                  "exit_price_diff": [], "parity_mismatch": None, "parity_signals": 0, "stake_ratio": [], "leverage": []})
        if e is None or e.get("missing"):
            st["note"] = "no Bybit candles"
            continue
        # parity: the bot's Python signals on the same candles
        df = frame(cache, pair, tf)
        p = to_params(row)
        if df is not None and p is not None:
            res = get_family(row["family"]).populate(df, p)
            py = {(int(df.t[i] + tfm), 1) for i in range(len(df)) if res.long_sig.iat[i]} | \
                 {(int(df.t[i] + tfm), -1) for i in range(len(df)) if res.short_sig.iat[i]}
            py = {x for x in py if x[0] >= start}
            js = {(int(s[0]), s[1]) for s in e["signals"] if s[2] == "entry" and s[0] >= start}
            st["parity_signals"] = len(js | py)
            st["parity_mismatch"] = len(js ^ py)
            if js ^ py:
                st["parity_examples"] = [f"{iso(t)} {'long' if d > 0 else 'short'} {'only engine' if (t, d) in js else 'only bot'}"
                                         for t, d in sorted(js ^ py)[:5]]
        mine = [t for t in trades if (t["sleeve_id"] or "").removeprefix("manual-") == sid and t["pair"] == pair]
        st["live_trades"] = len(mine)
        sigs = [s for s in e["signals"] if s[2] == "entry"]
        used: dict[tuple, int] = {}
        for t in mine:
            o, d = ts(t["open_date"]), (-1 if t["is_short"] else 1)
            hit = [s for s in sigs if s[1] == d and s[0] - 120e3 <= o <= s[0] + GRACE_MIN * 60e3]
            if hit:
                st["entries_ok"] += 1
                k = (hit[0][0], d)
                used[k] = used.get(k, 0) + 1
                if used[k] > 1:
                    st["duplicates"] += 1
            else:
                st["false_entries"] += 1
                details.append(f"{st['pair']} {sid}: вход {iso(o)} {'short' if d < 0 else 'long'} без сигнала стратегии на закрытой свече")
            # exit against the engine's trade from the same entry candle
            et = [x for x in e["trades"] if x["dir"] == d and abs(x["et"] - o) <= GRACE_MIN * 60e3 + 120e3]
            c = ts(t["close_date"])
            if et and c and not (t["sleeve_id"] or "").startswith("manual-"):
                x = et[0]
                same_bar = x["xt"] - 120e3 <= c <= x["xt"] + tfm + GRACE_MIN * 60e3
                same_reason = ENGINE_CLASS.get(x["reason"], x["reason"]) == exit_class(t["exit_reason"])
                if same_bar and same_reason:
                    st["exits_same"] += 1
                else:
                    st["exits_diff"] += 1
                    details.append(f"{st['pair']} {sid}: выход {iso(c)} {t['exit_reason']} по {t['close_rate']}; движок — {iso(x['xt'])} "
                                   f"{x['reason']} по {x['xp']:.6g}")
                if t["close_rate"] and x["xp"]:
                    st["exit_price_diff"].append(abs(t["close_rate"] / x["xp"] - 1) * 100)
            # margin: stake ÷ (wallet ÷ admitted) and leverage
            n = admitted_count(events, o)
            eq = next((v for t0, v in reversed(equity) if t0 and t0 <= o), None)
            if n and eq and t.get("stake_amount"):
                st["stake_ratio"].append(t["stake_amount"] / (eq / n))
            if t.get("leverage"):
                st["leverage"].append(t["leverage"])
        # coverage: every signal while admitted
        for w0, w1 in win.get(sid, []):
            for s in sigs:
                t0 = s[0]
                if not (w0 <= t0 < (w1 or now)) or t0 > now - 3600e3:
                    continue
                st["signals"] += 1
                if (t0, s[1]) in used:
                    st["taken"] += 1
                elif any(a < t0 <= b and not (who == sid and dd != s[1] and b <= t0 + GRACE_MIN * 60e3)
                         for a, b, who, dd in busy.get(pair, [])):
                    st["busy"] += 1
                elif any(a < t0 <= b for a, b, _w, _d in busy.get(pair, [])):
                    # the same strategy's opposite trade closed by this very cross: the engine reverses, the bot must enter too
                    st["missed"] += 1
                    st["missed_reversal"] = st.get("missed_reversal", 0) + 1
                    details.append(f"{st['pair']} {sid}: разворот {iso(t0)} {'long' if s[1] > 0 else 'short'} — встречная сделка закрыта, "
                                   "нового входа нет (движок разворачивается)")
                else:
                    st["missed"] += 1
                    details.append(f"{st['pair']} {sid}: сигнал {iso(t0)} {'long' if s[1] > 0 else 'short'} без входа, монета свободна")
        st["admitted"] = [[iso(a), iso(b) if b else "сейчас"] for a, b in win.get(sid, [])]
    for st in per.values():
        xs = st.pop("exit_price_diff")
        st["exit_price_diff_median"] = round(sorted(xs)[len(xs) // 2], 3) if xs else None
        sr = st.pop("stake_ratio")
        st["stake_ratio_median"] = round(sorted(sr)[len(sr) // 2], 3) if sr else None
        lv = st.pop("leverage")
        st["leverage"] = sorted(set(round(x, 2) for x in lv))
    out.mkdir(parents=True, exist_ok=True)
    doc = {"run_id": run_id, "created": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "since": since, "registry_until": iso(now),
           "trades_total": len(trades), "manual": sum(1 for t in trades if (t["sleeve_id"] or "").startswith("manual-")),
           "per": per, "details": details, "admissions_events": len(events), "kv": {k: json.loads(v) if v else None for k, v in kv.items()}}
    (out / "result.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    tot = {k: sum(s.get(k) or 0 for s in per.values()) for k in ("live_trades", "entries_ok", "false_entries", "duplicates", "signals", "taken", "busy",
                                                                    "missed", "exits_same", "exits_diff", "parity_mismatch", "parity_signals")}
    L = ["# Аудит демо-торговли: реальные сделки против логики стратегий", "",
         f"Прогон {run_id}. Сделки бота с {since} (реестр до {iso(now)} UTC), окончательные свечи Bybit каждой стратегии; "
         "логика — исследовательский движок (оригинал стратегии) и код бота (Python) на тех же свечах.", "",
         f"Итого: сделок {tot['live_trades']} (ручных закрытий в реестре {doc['manual']}); входов по сигналу {tot['entries_ok']}, без сигнала {tot['false_entries']}, "
         f"повторных {tot['duplicates']}; сигналов в периоды допуска {tot['signals']} — взято {tot['taken']}, монета занята {tot['busy']}, пропущено {tot['missed']}; "
         f"выходов как у движка {tot['exits_same']}, иначе {tot['exits_diff']}; расхождений сигналов бот ↔ движок {tot['parity_mismatch']} из {tot['parity_signals']}.", "",
         "| Стратегия | ТФ | Допуск (UTC) | Сделок | Вход по сигналу | Без сигнала | Повторных | Сигналов | Взято | Занята | Пропущено | Выход как у движка | Иначе | "
         "Разница цены выхода, % | Ставка ÷ (кошелёк ÷ N) | Плечо | Сигналы бот ↔ движок |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for sid, s in per.items():
        adm = "; ".join(f"{a}–{b}" for a, b in s.get("admitted") or []) or "—"
        par = "—" if s["parity_mismatch"] is None else f"{s['parity_mismatch']} из {s['parity_signals']}"
        L.append(f"| {s['pair']} {sid} | {s['timeframe']} | {adm} | {s['live_trades']} | {s['entries_ok']} | {s['false_entries']} | {s['duplicates']} | "
                 f"{s['signals']} | {s['taken']} | {s['busy']} | {s['missed']} | {s['exits_same']} | {s['exits_diff']} | "
                 f"{'—' if s['exit_price_diff_median'] is None else s['exit_price_diff_median']} | {'—' if s['stake_ratio_median'] is None else s['stake_ratio_median']} | "
                 f"{', '.join(f'{x:g}x' for x in s['leverage']) or '—'} | {par} |")
    if details:
        L += ["", "## Расхождения", ""] + [f"- {x}" for x in details[:80]]
    ex = [f"- {s['pair']}: " + "; ".join(s["parity_examples"]) for s in per.values() if s.get("parity_examples")]
    if ex:
        L += ["", "## Сигналы бот ↔ движок: примеры расхождений", ""] + ex
    L += ["", "Оговорки: открытые сейчас позиции в реестре не хранятся (в нём только закрытые сделки), поэтому «монета занята» "
          "учитывает только закрытые сделки; «ставка ÷ (кошелёк ÷ N)» берёт ближайшую запись капитала в реестре (раз в несколько минут) "
          "и число допущенных стратегий из событий допуска."]
    (out / "RESULT.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[:8]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5]), sys.argv[6], *sys.argv[7:8])

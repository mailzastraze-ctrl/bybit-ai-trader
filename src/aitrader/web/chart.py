"""One candle chart for every page (owner, 23.11: "everywhere proper charts with candles and
trades, on history too"): Bybit candles of any coin and timeframe, back as far as the history
goes, and every trade on that coin – the demo trades of this bot and the strategies' trades
from the lab's backtest on history. Read-only; nothing here changes trading.

Candles come from Bybit's public market data (the same prices the demo trades on), not from the
bot, which keeps only ~10 days of its own 15m candles."""

from __future__ import annotations

import json
import threading
import time
from datetime import UTC, datetime

from aitrader import reconcile
from aitrader.registry import Registry
from aitrader.util import iso, parse_dt
from aitrader.web import names

BYBIT = "https://api.bybit.com/v5/market/kline"
INTERVAL = {"15m": "15", "30m": "30", "1h": "60", "2h": "120", "4h": "240", "6h": "360", "12h": "720", "1d": "D"}
TF_MS = {"15m": 900_000, "30m": 1_800_000, "1h": 3_600_000, "2h": 7_200_000, "4h": 14_400_000, "6h": 21_600_000,
         "12h": 43_200_000, "1d": 86_400_000}
MAX_LIMIT = 1000          # Bybit's page size
LIVE_TTL_S = 30           # the newest page changes with every candle
HIST_TTL_S = 6 * 3600     # closed history never changes
CACHE_MAX = 400
HISTORY_KEY = "history_trades"  # kv: strategy id → the lab's backtest trades per coin (lab.apply_import)
EH_INDEX = "engine_history"     # kv: universe configuration → its engine backtest (meta; desk-history.yml)
EH_PREFIX = "eh:"               # kv: one configuration's trades and equity curve

_cache: dict[tuple, tuple[float, list]] = {}
_lock = threading.Lock()


def symbol(pair: str) -> str:
    """'BTC/USDT:USDT' → 'BTCUSDT' (also '1000PEPE/USDT:USDT' → '1000PEPEUSDT')."""
    base, _, rest = str(pair).partition("/")
    quote = rest.split(":")[0] or "USDT"
    return f"{base}{quote}".upper()


def parse_kline(payload: dict | None) -> list[list]:
    """Bybit kline page (newest first) → [[ms, open, high, low, close, volume], ...] oldest first."""
    rows = (((payload or {}).get("result") or {}).get("list")) or []
    out = []
    for r in rows:
        try:
            out.append([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])])
        except (TypeError, ValueError, IndexError):
            continue
    out.sort(key=lambda r: r[0])
    return out


def _fetch(sym: str, interval: str, end_ms: int | None, limit: int) -> list[list]:
    import requests
    params = {"category": "linear", "symbol": sym, "interval": interval, "limit": limit}
    if end_ms:
        params["end"] = end_ms
    r = requests.get(BYBIT, params=params, timeout=10, headers={"User-Agent": "aitrader-chart"})
    r.raise_for_status()
    data = r.json()
    if data.get("retCode") not in (0, None):
        raise RuntimeError(f"bybit: {data.get('retMsg')}")
    return parse_kline(data)


def candles(pair: str, tf: str = "1h", end_ms: int | None = None, limit: int = 500, fetch=None) -> dict:
    """Up to `limit` candles ending at `end_ms` (default: now). Older pages are immutable and kept
    for hours; the newest page for 30 s. `fetch` is injectable for tests and previews."""
    if tf not in INTERVAL:
        raise ValueError(f"timeframe {tf} not supported")
    limit = max(10, min(int(limit), MAX_LIMIT))
    now = int(time.time() * 1000)
    live = end_ms is None or end_ms >= now - TF_MS[tf]
    # bucket the end so neighbouring requests share a cache entry
    key = (symbol(pair), tf, None if live else int(end_ms) // TF_MS[tf], limit)
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < (LIVE_TTL_S if live else HIST_TTL_S):
        rows = hit[1]
    else:
        rows = (fetch or _fetch)(symbol(pair), INTERVAL[tf], None if live else int(end_ms), limit)
        with _lock:
            if len(_cache) >= CACHE_MAX:
                for k in sorted(_cache, key=lambda k: _cache[k][0])[: CACHE_MAX // 4]:
                    _cache.pop(k, None)
            _cache[key] = (time.time(), rows)
    return {"pair": pair, "timeframe": tf, "candles": rows, "more": len(rows) >= limit}


# ---------------------------------------------------------------------------- trades on a coin
def _ms(v) -> int | None:
    d = parse_dt(v) if v is not None else None
    return int(d.timestamp() * 1000) if d else None


def demo_trades(reg: Registry, pair: str, status: list[dict] | None = None, since: str | None = None) -> list[dict]:
    """Every demo trade on the coin (closed from the registry, open from the bot), oldest first."""
    out = []
    for t in reg.q("SELECT trade_id, sleeve_id, is_short, open_date, close_date, open_rate, close_rate, profit_abs, "
                   "profit_ratio, exit_reason FROM live_trades WHERE pair=? ORDER BY open_date", (pair,)):
        if str(t.get("sleeve_id") or "").startswith("exec-test"):
            continue
        manual = str(t.get("sleeve_id") or "").startswith(reconcile.MANUAL_PREFIX)  # closed by hand: out of statistics
        out.append({"id": t.get("trade_id"), "sid": reconcile.strategy_of(t.get("sleeve_id")), "short": bool(t.get("is_short")),
                    "t0": _ms(t.get("open_date")), "t1": _ms(t.get("close_date")), "p0": t.get("open_rate"),
                    "p1": t.get("close_rate"), "pnl": t.get("profit_abs"), "ret": t.get("profit_ratio"),
                    "why": "manual" if manual and t.get("exit_reason") != "sold_on_exchange" else t.get("exit_reason"),
                    "open": False, "manual": manual})
    for t in status or []:
        if not isinstance(t, dict) or t.get("pair") != pair or str(t.get("enter_tag") or "").startswith("exec-test"):
            continue
        if float(t.get("amount") or 0) <= 0:
            continue  # an entry order still working: no position yet
        out.append({"id": t.get("trade_id"), "sid": t.get("enter_tag"), "short": bool(t.get("is_short")),
                    "t0": _ms(t.get("open_date")), "t1": None, "p0": t.get("open_rate"), "p1": t.get("current_rate"),
                    "pnl": t.get("profit_abs"), "ret": t.get("profit_ratio"), "why": None, "open": True,
                    "stop": t.get("stop_loss_abs")})
    if since:
        s = _ms(since) or 0
        for t in out:
            t["before_experiment"] = bool(t["t0"] and t["t0"] < s)
    return out


def history_trades(reg: Registry, pair: str, sids: list[str]) -> dict:
    """The backtest trades of these strategies on the coin: a universe configuration's engine run
    over its whole record (`engine_history`, the same run as the figures in «Монеты»), otherwise the
    lab's Freqtrade year (`history_trades`)."""
    store = reg.kv_get(HISTORY_KEY) or {}
    eng = (reg.kv_get(EH_INDEX) or {}).get("configs") or {}
    out = {}
    for sid in sids:
        if sid.startswith("ev-"):          # a variant of the market-wide event lab (aitrader.eventlab)
            from aitrader import eventlab
            out[sid] = eventlab.chart_trades(reg, sid, pair)
            continue
        if sid.startswith("fl-"):          # a weekly-exam variant of «Поток и стакан» (aitrader.flowlab)
            from aitrader import flowlab
            out[sid] = flowlab.chart_trades(reg, sid, pair)
            continue
        if sid.startswith("s3-"):          # an exam portfolio or a grid configuration of «Поиск v3» (aitrader.search3lab)
            from aitrader import search3lab
            out[sid] = search3lab.chart_trades(reg, sid, pair)
            continue
        m = eng.get(sid)
        if m and m.get("pair") == pair:
            rec = engine_record(reg, sid) or {}
            out[sid] = {"source": "engine", "from": m.get("from"), "to": m.get("to"), "ts": m.get("ts"),
                        "holdout_from": m.get("holdout_from"), "screen_at": m.get("screen_at"),
                        "trades": [_engine_trade(sid, r) for r in rec.get("trades") or []]}
            continue
        h = store.get(sid) or {}
        rows = (h.get("pairs") or {}).get(pair) or []
        out[sid] = {"source": "freqtrade" if h else None, "from": h.get("from"), "to": h.get("to"), "ts": h.get("ts"),
                    "trades": [{"sid": sid, "short": bool(r[2]), "t0": r[0], "t1": r[1], "p0": r[3], "p1": r[4],
                                "ret": r[5], "why": r[6] if len(r) > 6 else None, "hist": True} for r in rows]}
    return out


def _engine_trade(sid: str, r: list) -> dict:
    """history.js row [entry ms, exit ms, short, entry, exit, return %, reason, fees %, funding %, bars]."""
    return {"sid": sid, "short": bool(r[2]), "t0": r[0], "t1": r[1], "p0": r[3], "p1": r[4],
            "ret": round(float(r[5] or 0.0) / 100.0, 6), "why": r[6], "hist": True,
            "fees": r[7] if len(r) > 7 else None, "funding": r[8] if len(r) > 8 else None, "bars": r[9] if len(r) > 9 else None}


def engine_record(reg: Registry, sid: str) -> dict | None:
    return reg.kv_get(EH_PREFIX + sid)


META = ("pair", "timeframe", "strategy", "name", "params", "exits", "from", "to", "bars", "holdout_from", "screen_at",
        "metrics", "recent", "run_id")


def store_engine_history(reg: Registry, doc: dict | None, *, only_missing: bool = False) -> int:
    """Lab import (desk-history.yml): every universe configuration's engine backtest – trades and
    equity curve per configuration (`eh:<id>`), an index with each one's figures (`engine_history`).
    A configuration missing from a run keeps its last record (a desk may trade a configuration a later
    screen dropped; its candles may be missing for a day)."""
    rows = [r for r in (doc or {}).get("results") or [] if isinstance(r, dict) and r.get("id") and r.get("ok")]
    if not rows:
        return 0
    ts = iso(datetime.now(UTC))
    count = 0
    upsert = "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value"
    with reg.conn() as c:
        c.execute("BEGIN IMMEDIATE")
        current = c.execute("SELECT value FROM kv WHERE key=?", (EH_INDEX,)).fetchone()
        index = json.loads(current["value"]) if current else {}
        configs = index.get("configs") or {}
        for r in rows:
            if only_missing and r["id"] in configs:
                continue
            c.execute(upsert, (EH_PREFIX + r["id"], json.dumps({"trades": r.get("trades") or [],
                      "curve": r.get("curve") or []}, separators=(",", ":"))))
            configs[r["id"]] = {k: r.get(k) for k in META} | {"ts": ts, "n": len(r.get("trades") or [])}
            count += 1
        if count:
            if not only_missing or not current:
                index.update(created=(doc or {}).get("created"), best_created=(doc or {}).get("best_created"))
            index.update(ts=ts, configs=configs)
            c.execute(upsert, (EH_INDEX, json.dumps(index)))
    return count


# ---------------------------------------------------------------------------- a strategy's backtest
REASONS = {"sl": "стоп", "trail": "трейлинг-стоп", "tp": "тейк-профит", "signal": "сигнал выхода", "time": "по времени",
           "end": "открыта на конец данных", "liq": "ликвидация", "stop_loss": "стоп", "stoploss_on_exchange": "стоп",
           "managed_stop": "защитный стоп", "take_profit": "тейк-профит", "exit_signal": "сигнал выхода",
           "time_exit": "по времени", "custom_exit": "фиксация прибыли", "force_exit": "открыта на конец данных",
           "roi": "тейк-профит", "trailing_stop_loss": "трейлинг-стоп",
           "sold_on_exchange": "закрыта вручную на Bybit (вне статистики)", "manual": "закрыта вручную (вне статистики)"}


def stats(rets: list[float], days: float | None = None) -> dict:
    """Figures of a list of trade returns (fractions of capital, compounded in order, as the engine
    trades 100 % of capital): trades, wins, PF, total and average return, max drawdown of the closed
    trades, trades per month."""
    n = len(rets)
    if not n:
        return {"trades": 0}
    gp = sum(r for r in rets if r > 0)
    gl = -sum(r for r in rets if r < 0)
    eq, peak, dd = 1.0, 1.0, 0.0
    for r in rets:
        eq *= 1 + r
        peak = max(peak, eq)
        dd = max(dd, 1 - eq / peak)
    out = {"trades": n, "wins": sum(1 for r in rets if r > 0), "win": round(100 * sum(1 for r in rets if r > 0) / n, 1),
           "pf": round(gp / gl, 3) if gl > 0 else (99.0 if gp > 0 else None), "net": round((eq - 1) * 100, 2),
           "avg": round(100 * sum(rets) / n, 3), "best": round(100 * max(rets), 2), "worst": round(100 * min(rets), 2),
           "dd": round(dd * 100, 2)}
    if days and days > 0:
        out["tpm"] = round(n / days * 30.44, 2)
        years = days / 365.25
        out["cagr"] = round(((eq ** (1 / years)) - 1) * 100, 2) if eq > 0 and years >= 0.25 else None
    return out


def _segments(trades: list[dict], t_from: int | None, t_to: int | None, holdout: int | None, screen: int | None) -> list[dict]:
    """The record split by what the search saw: the search period, the screen's last-3-months check,
    and the time after the screen (never seen by it – out of sample)."""
    cuts = [("search", "в подборе (поиск видел)", t_from, holdout or screen),
            ("check", "проверка: последние 3 месяца до отбора", holdout, screen),
            ("after", "после отбора (вне выборки)", screen, None)]
    out = []
    for key, label, a, b in cuts:
        if a is None:
            continue
        xs = [t for t in trades if t["t0"] is not None and t["t0"] >= a and (b is None or t["t0"] < b)]
        end = b or t_to
        days = (end - a) / 86_400_000 if end and end > a else None
        out.append({"key": key, "label": label, "from": a, "to": end, **stats([t["ret"] for t in xs], days)})
    return out


def backtest(reg: Registry, sid: str, pair: str | None = None) -> dict:
    """One strategy's backtest for the owner: every trade, the equity curve, the figures over the whole
    record and per segment (seen by the search / the screen's check / after the screen). A universe
    configuration: the engine's run over its whole record; otherwise the lab's Freqtrade year."""
    nm = names.names(reg).get(sid) or {}
    head = {"id": sid, "code": nm.get("code"), "method": nm.get("method") or sid}
    m = ((reg.kv_get(EH_INDEX) or {}).get("configs") or {}).get(sid)
    if m and (pair is None or m.get("pair") == pair):
        rec = engine_record(reg, sid) or {}
        trades = [_engine_trade(sid, r) for r in rec.get("trades") or []]
        curve = [[int(t), float(v) / 100.0] for t, v in rec.get("curve") or []]
        days = (m["to"] - m["from"]) / 86_400_000 if m.get("to") and m.get("from") else None
        experimental = m.get("strategy") == "demo14_frozen"
        return head | {"pair": m.get("pair"), "timeframe": m.get("timeframe"), "source": "engine", "ts": m.get("ts"),
                       "experimental": experimental, "research_status": "failed" if experimental else None,
                       "from": m.get("from"), "to": m.get("to"), "holdout_from": m.get("holdout_from"),
                       "screen_at": m.get("screen_at"), "params": m.get("params"), "exits": m.get("exits"),
                       "engine": m.get("metrics") or {}, "stats": stats([t["ret"] for t in trades], days),
                       "segments": [] if experimental else _segments(
                           trades, m.get("from"), m.get("to"), m.get("holdout_from"), m.get("screen_at")),
                       "trades": trades, "curve": curve, "reasons": REASONS}
    h = (reg.kv_get(HISTORY_KEY) or {}).get(sid) or {}
    pairs = h.get("pairs") or {}
    pick = [pair] if pair else sorted(pairs)
    trades = sorted((_ft_trade(sid, p, r) for p in pick for r in pairs.get(p) or []), key=lambda t: t["t0"] or 0)
    t_from, t_to = _ms(h.get("from")), _ms(h.get("to"))
    days = (t_to - t_from) / 86_400_000 if t_from and t_to else None
    eq, curve = 1.0, ([[t_from, 0.0]] if t_from else [])
    for t in trades:
        eq *= 1 + float(t["ret"] or 0.0)
        curve.append([t["t1"] or t["t0"], round(eq - 1, 6)])
    return head | {"pair": pair, "pairs": sorted(pairs), "timeframe": None, "source": "freqtrade" if h else None, "ts": h.get("ts"),
                   "from": t_from, "to": t_to, "stats": stats([t["ret"] for t in trades], days), "segments": [],
                   "trades": trades, "curve": curve, "reasons": REASONS}


def _ft_trade(sid: str, pair: str, r: list) -> dict:
    return {"sid": sid, "pair": pair, "short": bool(r[2]), "t0": r[0], "t1": r[1], "p0": r[3], "p1": r[4],
            "ret": float(r[5] or 0.0), "why": r[6] if len(r) > 6 else None, "hist": True}


def coin_strategies(reg: Registry, pair: str, sleeve_pairs: dict[str, list[str]] | None = None) -> list[str]:
    """The strategies that trade this coin now: its desk strategies first, then the guests."""
    from aitrader import desks as D
    d = ((reg.kv_get("desks") or {}).get("coins") or {}).get(pair) or {}
    own = [x["strategy"] for x in D.picks(d)]
    guests = sorted(sid for sid, ps in (sleeve_pairs or {}).items() if pair in (ps or []) and sid not in own)
    return own + guests


def coin_trades(reg: Registry, pair: str, status: list[dict] | None, sleeve_pairs: dict[str, list[str]] | None,
                extra: list[str] | None = None) -> dict:
    """Everything the chart draws on one coin, with each strategy's code and method."""
    sids = coin_strategies(reg, pair, sleeve_pairs)
    for s in extra or []:
        if s and s not in sids:
            sids.append(s)
    since = (reg.kv_get("desks") or {}).get("created")
    demo = demo_trades(reg, pair, status, since)
    nm = names.names(reg)
    every = sorted(set(sids) | {t["sid"] for t in demo if t.get("sid")})
    from aitrader import eventlab
    labels = {s: {"code": (nm.get(s) or {}).get("code"), "method": (nm.get(s) or {}).get("method") or s} for s in every}
    labels.update({s: eventlab.label(reg, s) for s in every if eventlab.is_variant(s)})
    from aitrader import search3lab
    labels.update({s: search3lab.label(reg, s) for s in every if search3lab.is_sid(s)})
    from aitrader import flowlab
    labels.update({s: flowlab.label(reg, s) for s in every if flowlab.is_sid(s)})
    return {"pair": pair, "experiment_since": since, "strategies": sids,
            "labels": labels,
            "demo": demo, "history": history_trades(reg, pair, sids)}


def store_history(reg: Registry, results: list[dict] | None) -> int:
    """Lab import: keep each strategy's backtest trades per coin (`shadow.history`), replacing
    its previous record. Compact rows: [open ms, close ms, short, open rate, close rate, return, reason]."""
    if not results:
        return 0
    store = reg.kv_get(HISTORY_KEY) or {}
    n = 0
    for r in results:
        if not isinstance(r, dict) or not r.get("id") or not r.get("ok"):
            continue
        store[r["id"]] = {"ts": iso(datetime.now(UTC)), "from": r.get("from"), "to": r.get("to"),
                          "params_key": r.get("params_key"), "pairs": r.get("pairs") or {}}
        n += 1
    if n:
        reg.kv_set(HISTORY_KEY, store)
    return n

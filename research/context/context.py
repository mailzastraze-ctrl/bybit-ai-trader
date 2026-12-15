"""«Контекст рынка и мета-фильтр» – research only (owner, 15.12.2026: «давай запаримся и реально дадим системе все возможные
данные которые могут быть полезны»; protocol research/context/PROTOCOL.md, written before the run). Nothing here trades.

1. Data, free and known before an entry: Bybit 4h candles, funding, open interest and the share of accounts long (through the
   bot's EU relay), the Fear & Greed index (alternative.me) and BTC implied volatility (Deribit DVOL). Cached between runs
   (actions/cache), fetched incrementally.
2. Features at every trade's entry of the stability scorecard's exact recipes (research/stability/trades.json).
3. The pre-registered meta-filter test: a walk-forward logistic model by calendar quarter; skip the 30 % of a quarter's trades
   with the lowest score; compare kept vs skipped vs all.
4. «Context now» for the roster's coins – what the crowd, funding and open interest say at this hour.

    python3 research/context/context.py [--cache DIR] [--out DIR] [--trades FILE] [--offline]
"""
from __future__ import annotations

import argparse
import bisect
import gzip
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
H4 = 4 * 3600 * 1000
DAY = 24 * 3600 * 1000
SKIP_SHARE, MIN_TRAIN, RIDGE, SEED = 0.30, 150, 1.0, 20261215
FEATURES = [
    ("funding", "фандинг по сделке"), ("funding_z", "фандинг к своим 30 дням"), ("oi_1d", "открытый интерес за сутки"),
    ("oi_7d", "открытый интерес за неделю"), ("crowd", "толпа на стороне сделки"), ("vol_ratio", "волатильность: сутки к 30 дням"),
    ("mom_7d", "монета за неделю по сделке"), ("btc_7d", "BTC за неделю по сделке"), ("fng", "индекс страха по сделке"),
    ("dvol_z", "ожидаемая волатильность BTC (DVOL)"),
]
NAMES = [f for f, _ in FEATURES]


# ------------------------------------------------------------------ data
def _sym(pair: str) -> str:
    return pair.split("/")[0] + "USDT"


def _merge(old: list, new: list) -> list:
    d = {int(r[0]): r for r in old}
    d.update({int(r[0]): r for r in new})
    return [d[k] for k in sorted(d)]


def fetch_coin(relay, pair: str, since: int, cache: dict) -> dict:
    """Incremental: pages back from now to the newest cached point (or `since`). Each series is independent – a failure
    leaves that series as cached and is reported."""
    sym, now, errs = _sym(pair), int(time.time() * 1000), []
    out = {k: list(cache.get(k) or []) for k in ("kline", "funding", "oi", "ls")}
    floor = dict(cache.get("floor") or {})
    for k in out:   # the cache only grows forward: when an earlier start is needed, that series is fetched again in full
        if out[k] and floor.get(k, 10 ** 15) > since:
            out[k] = []

    def stop_at(k):
        return max(since, int(out[k][-1][0]) + 1) if out[k] else since

    # 4h candles (newest first, 1000 a page)
    try:
        lo, end, rows = stop_at("kline"), now, []
        for _ in range(60):
            res = relay.get("/v5/market/kline", {"category": "linear", "symbol": sym, "interval": "240", "end": end, "limit": 1000})
            lst = res.get("list") or []
            rows += [[int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])] for x in lst]
            if not lst or int(lst[-1][0]) <= lo:
                break
            end = int(lst[-1][0]) - 1
        out["kline"] = _merge(out["kline"], [r for r in rows if r[0] >= lo - H4])
    except Exception as e:  # noqa: BLE001
        errs.append(f"kline {e}")
    # funding (every 8h or 4h, 200 a page)
    try:
        lo, end, rows = stop_at("funding"), now, []
        for _ in range(120):
            res = relay.get("/v5/market/funding/history", {"category": "linear", "symbol": sym, "endTime": end, "limit": 200})
            lst = res.get("list") or []
            rows += [[int(x["fundingRateTimestamp"]), float(x["fundingRate"])] for x in lst]
            last = min((int(x["fundingRateTimestamp"]) for x in lst), default=None)
            if not lst or last is None or last <= lo:
                break
            end = last - 1
        out["funding"] = _merge(out["funding"], [r for r in rows if r[0] >= lo])
    except Exception as e:  # noqa: BLE001
        errs.append(f"funding {e}")
    # open interest, 4h (cursor pages)
    try:
        lo, rows, cursor = stop_at("oi"), [], ""
        for _ in range(200):
            p = {"category": "linear", "symbol": sym, "intervalTime": "4h", "startTime": lo, "endTime": now, "limit": 200}
            if cursor:
                p["cursor"] = cursor
            res = relay.get("/v5/market/open-interest", p)
            lst = res.get("list") or []
            rows += [[int(x["timestamp"]), float(x["openInterest"])] for x in lst]
            cursor = res.get("nextPageCursor") or ""
            if not lst or not cursor:
                break
        out["oi"] = _merge(out["oi"], rows)
    except Exception as e:  # noqa: BLE001
        errs.append(f"oi {e}")
    # share of accounts long, 4h (newest first); without a time range if the endpoint refuses one (then recent only)
    try:
        lo, end, rows, ranged = stop_at("ls"), now, [], True
        for _ in range(80):
            prm = {"category": "linear", "symbol": sym, "period": "4h", "limit": 500}
            if ranged:
                prm.update(startTime=lo, endTime=end)
            try:
                res = relay.get("/v5/market/account-ratio", prm)
            except RuntimeError:
                if not ranged:
                    raise
                ranged = False
                continue
            lst = res.get("list") or []
            rows += [[int(x["timestamp"]), float(x["buyRatio"])] for x in lst]
            last = min((int(x["timestamp"]) for x in lst), default=None)
            if not ranged or not lst or last is None or last <= lo or len(lst) < 500:
                break
            end = last - 1
        out["ls"] = _merge(out["ls"], rows)
    except Exception as e:  # noqa: BLE001
        errs.append(f"ls {e}")
    for k in ("kline", "funding", "oi", "ls"):
        if not any(e.startswith(k + " ") for e in errs):
            floor[k] = min(floor.get(k, since), since) if out[k] else floor.get(k, 10 ** 15)
    out["floor"] = floor
    out["errors"] = errs
    return out


def fetch_global(cache: dict) -> dict:
    """Fear & Greed (daily) and Deribit DVOL for BTC (12h). Direct requests; a failure keeps the cache."""
    import requests
    out = {"fng": list(cache.get("fng") or []), "dvol": list(cache.get("dvol") or []), "errors": []}
    try:
        r = requests.get("https://api.alternative.me/fng/", params={"limit": 0, "format": "json"}, timeout=30)
        rows = [[int(x["timestamp"]) * 1000, float(x["value"])] for x in r.json().get("data") or []]
        out["fng"] = _merge(out["fng"], rows)
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"fng {e}")
    try:
        now = int(time.time() * 1000)
        lo = int(out["dvol"][-1][0]) + 1 if out["dvol"] else int(datetime(2021, 4, 1, tzinfo=timezone.utc).timestamp() * 1000)
        end, rows = now, []
        for _ in range(40):
            r = requests.get("https://www.deribit.com/api/v2/public/get_volatility_index_data",
                             params={"currency": "BTC", "start_timestamp": lo, "end_timestamp": end, "resolution": "43200"}, timeout=30)
            res = (r.json() or {}).get("result") or {}
            data = res.get("data") or []
            rows += [[int(x[0]), float(x[4])] for x in data]
            first = min((int(x[0]) for x in data), default=None)
            if not data or first is None or first <= lo:
                break
            end = first - 1
            time.sleep(0.2)
        out["dvol"] = _merge(out["dvol"], rows)
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"dvol {e}")
    return out


def load_cache(d: Path, name: str) -> dict:
    p = d / f"{name}.json.gz"
    if p.exists():
        try:
            return json.loads(gzip.decompress(p.read_bytes()))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def save_cache(d: Path, name: str, obj: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json.gz").write_bytes(gzip.compress(json.dumps(obj, separators=(",", ":")).encode()))


# ------------------------------------------------------------------ features (only what is known before the entry)
class Series:
    def __init__(self, rows: list, ts_offset: int = 0, col: int = 1):
        rows = sorted(rows or [], key=lambda r: r[0])
        self.t = [int(r[0]) + ts_offset for r in rows]   # time the value became known
        self.v = np.array([float(r[col]) for r in rows]) if rows else np.array([])

    def idx(self, at: int) -> int:
        """Index of the last value known strictly before `at` (−1 if none)."""
        return bisect.bisect_left(self.t, at) - 1

    def last(self, at: int, back: int = 0):
        i = self.idx(at) - back
        return float(self.v[i]) if i >= 0 else math.nan

    def window(self, at: int, n: int) -> np.ndarray:
        i = self.idx(at)
        return self.v[max(0, i - n + 1): i + 1] if i >= 0 else np.array([])


def coin_series(c: dict) -> dict:
    # conservative: a 4h candle is known at its close (start + 4h); open interest and the account ratio of a 4h period
    # only at the period's end (timestamp + 4h); funding at its settlement time
    return {"close": Series(c.get("kline"), H4, 4), "funding": Series(c.get("funding")), "oi": Series(c.get("oi"), H4),
            "ls": Series(c.get("ls"), H4)}


def _z(x: float, w: np.ndarray) -> float:
    if not np.isfinite(x) or len(w) < 10 or np.std(w) == 0:
        return math.nan
    return float((x - np.mean(w)) / np.std(w))


def _chg(s: Series, at: int, back: int) -> float:
    a, b = s.last(at), s.last(at, back)
    return a / b - 1 if np.isfinite(a) and np.isfinite(b) and b > 0 else math.nan


def features_at(cs: dict, btc: dict, glob: dict, at: int, d: int) -> dict:
    f = {}
    fr = cs["funding"].last(at)
    f["funding"] = fr * d if np.isfinite(fr) else math.nan
    fz = _z(fr, cs["funding"].window(at, 90))
    f["funding_z"] = fz * d if np.isfinite(fz) else math.nan
    f["oi_1d"], f["oi_7d"] = _chg(cs["oi"], at, 6), _chg(cs["oi"], at, 42)
    br = cs["ls"].last(at)
    f["crowd"] = (br - 0.5) * d if np.isfinite(br) else math.nan
    cl = cs["close"].window(at, 181)
    if len(cl) >= 60:
        r = np.diff(np.log(cl))
        f["vol_ratio"] = float(np.std(r[-6:]) / np.std(r)) if np.std(r) > 0 else math.nan
    else:
        f["vol_ratio"] = math.nan
    m = _chg(cs["close"], at, 42)
    f["mom_7d"] = m * d if np.isfinite(m) else math.nan
    b = _chg(btc["close"], at, 42) if btc else math.nan
    f["btc_7d"] = b * d if np.isfinite(b) else math.nan
    g = glob["fng"].last(at)
    f["fng"] = (g - 50) / 50 * d if np.isfinite(g) else math.nan
    dv = glob["dvol"].last(at)
    f["dvol_z"] = _z(dv, glob["dvol"].window(at, 180))
    return f


# ------------------------------------------------------------------ the meta-filter test
def ecdf_rank(train: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Rank 0…1 of x within the training values (NaN → 0.5)."""
    t = np.sort(train[np.isfinite(train)])
    out = np.full(len(x), 0.5)
    if len(t) < 5:
        return out
    ok = np.isfinite(x)
    out[ok] = (np.searchsorted(t, x[ok], side="right") - 0.5) / len(t)
    return np.clip(out, 0, 1)


def logit_fit(X: np.ndarray, y: np.ndarray, ridge: float = RIDGE) -> np.ndarray:
    A = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(A.shape[1])
    R = np.eye(A.shape[1]) * ridge
    R[0, 0] = 0
    for _ in range(60):
        p = 1 / (1 + np.exp(-np.clip(A @ w, -30, 30)))
        step = np.linalg.solve((A * (p * (1 - p))[:, None]).T @ A + R, A.T @ (p - y) + R @ w)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def predict(w: np.ndarray, X: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(w[0] + X @ w[1:], -30, 30)))


def pf(r: np.ndarray) -> float | None:
    g, lo = float(r[r > 0].sum()), float(-r[r < 0].sum())
    return round(g / lo, 3) if lo > 0 else (None if g == 0 else 99.0)


def quarter(ms: int) -> str:
    d = datetime.fromtimestamp(ms / 1000, timezone.utc)
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def quarter_start(q: str) -> int:
    y, n = int(q[:4]), int(q[-1])
    return int(datetime(y, 3 * (n - 1) + 1, 1, tzinfo=timezone.utc).timestamp() * 1000)


def walk_forward(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda r: r["entry"])
    F = np.array([[r["f"][n] for n in NAMES] for r in rows], float)
    y = np.array([r["ret"] for r in rows], float)
    entry = np.array([r["entry"] for r in rows])
    exit_ = np.array([r["exit"] for r in rows])
    kept = np.full(len(rows), -1)            # −1 not judged, 1 kept, 0 skipped
    score = np.full(len(rows), math.nan)
    qs = sorted({quarter(int(t)) for t in entry})
    per_q = []
    for q in qs:
        a = quarter_start(q)
        nq = qs[qs.index(q) + 1] if qs.index(q) + 1 < len(qs) else None
        b = quarter_start(nq) if nq else 10 ** 15
        tr = exit_ < a
        te = (entry >= a) & (entry < b)
        if tr.sum() < MIN_TRAIN or te.sum() == 0:
            continue
        Xtr = np.column_stack([ecdf_rank(F[tr, j], F[tr, j]) for j in range(len(NAMES))]) - 0.5
        Xte = np.column_stack([ecdf_rank(F[tr, j], F[te, j]) for j in range(len(NAMES))]) - 0.5
        w = logit_fit(Xtr, (y[tr] > 0).astype(float))
        cut = float(np.quantile(predict(w, Xtr), SKIP_SHARE))
        p = predict(w, Xte)
        k = p >= cut
        idx = np.where(te)[0]
        kept[idx], score[idx] = k.astype(int), p
        ra, rk = y[te], y[te][k]
        per_q.append({"quarter": q, "train": int(tr.sum()), "n": int(te.sum()), "kept": int(k.sum()),
                      "mean_all": round(float(ra.mean()), 3), "mean_kept": round(float(rk.mean()), 3) if len(rk) else None,
                      "mean_skipped": round(float(ra[~k].mean()), 3) if (~k).any() else None})
    return {"kept": kept, "score": score, "per_q": per_q, "y": y}


def judge(rows: list[dict], wf: dict) -> dict:
    kept, y = wf["kept"], wf["y"]
    j = kept >= 0
    if j.sum() < 30:
        return {"status": "мало сделок для проверки", "judged": int(j.sum())}
    k, s = (kept == 1), (kept == 0)
    rng = np.random.default_rng(SEED)
    yk, ys = y[k], y[s]
    boots = [rng.choice(yk, len(yk)).mean() - rng.choice(ys, len(ys)).mean() for _ in range(2000)] if len(ys) and len(yk) else [0]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    pq = wf["per_q"]
    better = sum(1 for q in pq if q["mean_kept"] is not None and q["mean_kept"] > q["mean_all"])
    role = np.array([r["role"] for r in rows])
    halves = {}
    for g in ("active", "retired"):
        m = role == g
        a, b = y[m & k], y[m & s]
        halves[g] = round(float(a.mean() - b.mean()), 3) if len(a) and len(b) else None
    crit = {"a": bool(lo > 0), "b": bool((pf(yk) or 0) >= 1.1 * (pf(y[j]) or 0)),
            "c": bool(pq and better >= 0.6 * len(pq)), "d": bool(all(v is not None and v > 0 for v in halves.values()))}
    return {"status": "есть", "judged": int(j.sum()), "kept": int(k.sum()), "skipped": int(s.sum()),
            "mean_all": round(float(y[j].mean()), 3), "mean_kept": round(float(yk.mean()), 3), "mean_skipped": round(float(ys.mean()), 3),
            "pf_all": pf(y[j]), "pf_kept": pf(yk), "pf_skipped": pf(ys),
            "sum_all": round(float(y[j].sum()), 1), "sum_kept": round(float(yk.sum()), 1),
            "diff_ci": [round(float(lo), 3), round(float(hi), 3)], "quarters": len(pq), "better_quarters": better,
            "halves": halves, "criteria": crit, "passed": all(crit.values()), "per_quarter": pq}


def describe(rows: list[dict]) -> list[dict]:
    """Descriptive, not a decision: mean trade by fifth of each feature (whole-sample cut points) and the sign of its link by
    quarter."""
    y = np.array([r["ret"] for r in rows])
    qn = np.array([quarter(r["entry"]) for r in rows])
    out = []
    for n, label in FEATURES:
        x = np.array([r["f"][n] for r in rows], float)
        ok = np.isfinite(x)
        if ok.sum() < 50:
            out.append({"feature": n, "label": label, "n": int(ok.sum()), "fifths": None})
            continue
        cuts = np.quantile(x[ok], [0.2, 0.4, 0.6, 0.8])
        b = np.searchsorted(cuts, x[ok], side="right")
        fifths = [round(float(y[ok][b == i].mean()), 3) if (b == i).any() else None for i in range(5)]
        pos = neg = 0
        for q in sorted(set(qn[ok])):
            m = qn[ok] == q
            if m.sum() >= 15 and np.std(x[ok][m]) > 0:
                c = np.corrcoef(np.argsort(np.argsort(x[ok][m])), np.argsort(np.argsort(y[ok][m])))[0, 1]
                pos += c > 0
                neg += c < 0
        out.append({"feature": n, "label": label, "n": int(ok.sum()), "fifths": fifths,
                    "spread": round(fifths[4] - fifths[0], 3) if None not in (fifths[0], fifths[4]) else None,
                    "quarters_pos": int(pos), "quarters_neg": int(neg)})
    return out


def context_now(coins: dict, glob: dict, roster: list[str]) -> dict:
    now = int(time.time() * 1000) + 1
    rows = []
    for pair in roster:
        cs = coins.get(pair)
        if not cs:
            continue
        fr, br = cs["funding"].last(now), cs["ls"].last(now)
        cl = cs["close"].window(now, 181)
        vr = None
        if len(cl) >= 60:
            r = np.diff(np.log(cl))
            vr = round(float(np.std(r[-6:]) / np.std(r)), 2) if np.std(r) > 0 else None
        oi1, oi7, m7 = _chg(cs["oi"], now, 6), _chg(cs["oi"], now, 42), _chg(cs["close"], now, 42)
        crowd = None if not np.isfinite(br) else ("толпа в лонгах" if br >= 0.6 else "толпа в шортах" if br <= 0.4 else "ровно")
        rows.append({"pair": pair, "coin": pair.split("/")[0],
                     "funding": round(fr * 100, 4) if np.isfinite(fr) else None,
                     "funding_note": None if not np.isfinite(fr) else ("лонги платят шортам" if fr > 0 else "шорты платят лонгам" if fr < 0 else "ноль"),
                     "long_share": round(br * 100, 1) if np.isfinite(br) else None, "crowd": crowd,
                     "oi_1d": round(oi1 * 100, 1) if np.isfinite(oi1) else None, "oi_7d": round(oi7 * 100, 1) if np.isfinite(oi7) else None,
                     "mom_7d": round(m7 * 100, 1) if np.isfinite(m7) else None, "vol_ratio": vr})
    g, dv = glob["fng"].last(now), glob["dvol"].last(now)
    return {"coins": rows, "fng": None if not np.isfinite(g) else round(g),
            "fng_note": None if not np.isfinite(g) else ("крайний страх" if g < 25 else "страх" if g < 45 else "нейтрально" if g <= 55 else "жадность" if g <= 75 else "крайняя жадность"),
            "dvol": None if not np.isfinite(dv) else round(dv, 1), "dvol_z": None if not np.isfinite(_z(dv, glob["dvol"].window(now, 180))) else round(_z(dv, glob["dvol"].window(now, 180)), 2)}


# ------------------------------------------------------------------ report
def report_md(res: dict) -> str:
    j, L = res["test"], []
    L += ["# Контекст рынка и мета-фильтр", "",
          f"Прогон {res['generated']}. Протокол (записан до прогона): `research/context/PROTOCOL.md`. Только исследование.", "",
          f"Данные: {res['data']['coins']} монет Bybit (свечи 4h, фандинг, открытый интерес, доля счетов в лонгах), индекс страха, "
          f"DVOL. Сделок рецептов карты стабильности: {res['data']['trades']}. Ошибки данных: {res['data']['errors'] or 'нет'}.", "",
          "## Итог", "", f"**{res['verdict']}**", ""]
    if j.get("status") == "есть":
        c = j["criteria"]
        L += ["| | Все | Оставленные | Пропущенные |", "|---|---|---|---|",
              f"| Сделок | {j['judged']} | {j['kept']} | {j['skipped']} |",
              f"| Средняя сделка, % | {j['mean_all']} | {j['mean_kept']} | {j['mean_skipped']} |",
              f"| Прибыль/убыток | {j['pf_all']} | {j['pf_kept']} | {j['pf_skipped']} |",
              f"| Сумма сделок, % | {j['sum_all']} | {j['sum_kept']} | — |", "",
              f"Условия: (а) разница оставленных и пропущенных {j['diff_ci']} — {'да' if c['a'] else 'нет'}; (б) прибыль/убыток ×1,1 — "
              f"{'да' if c['b'] else 'нет'}; (в) лучше на {j['better_quarters']} из {j['quarters']} кварталов — {'да' if c['c'] else 'нет'}; "
              f"(г) активные {j['halves'].get('active')}, снятые {j['halves'].get('retired')} — {'да' if c['d'] else 'нет'}.", "",
              "| Квартал | Обучение | Сделок | Оставлено | Все, % | Оставленные, % | Пропущенные, % |", "|---|---|---|---|---|---|---|"]
        L += [f"| {q['quarter']} | {q['train']} | {q['n']} | {q['kept']} | {q['mean_all']} | {q['mean_kept']} | {q['mean_skipped']} |"
              for q in j["per_quarter"]]
    L += ["", "## Признаки по отдельности (описание, не решение)", "",
          "| Признак | Сделок | Средняя сделка по пятым частям (низ → верх), % | Верх − низ | Кварталов связь + / − |", "|---|---|---|---|---|"]
    for d in res["features"]:
        L.append(f"| {d['label']} | {d['n']} | {' · '.join('—' if v is None else str(v) for v in (d['fifths'] or []))} | "
                 f"{d.get('spread')} | {d.get('quarters_pos', '—')} / {d.get('quarters_neg', '—')} |")
    n = res["now"]
    L += ["", "## Контекст сейчас", "", f"Индекс страха: {n.get('fng')} ({n.get('fng_note')}); DVOL BTC {n.get('dvol')} "
          f"(относительно 90 дней {n.get('dvol_z')}).", "",
          "| Монета | Фандинг, % | Кто платит | Доля счетов в лонгах, % | Толпа | OI сутки, % | OI неделя, % | Неделя, % | Волатильность сутки/30 дн. |",
          "|---|---|---|---|---|---|---|---|---|"]
    L += [f"| {r['coin']} | {r['funding']} | {r['funding_note']} | {r['long_share']} | {r['crowd']} | {r['oi_1d']} | {r['oi_7d']} | "
          f"{r['mom_7d']} | {r['vol_ratio']} |" for r in n["coins"]]
    L += ["", "Оговорка: рецепты отобраны на этой же истории; сравниваются оставленные и пропущенные сделки внутри тех же стратегий. "
          "Решает запись вперёд.", ""]
    return "\n".join(L)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="work/context-cache")
    ap.add_argument("--out", default=str(HERE))
    ap.add_argument("--trades", default=str(ROOT / "research/stability/trades.json"))
    ap.add_argument("--approvals", default=str(ROOT / "config/demo-approvals.json"))
    ap.add_argument("--offline", action="store_true", help="use the cache only (tests)")
    a = ap.parse_args(argv)
    cache, out = Path(a.cache), Path(a.out)
    tp = Path(a.trades)
    trades = json.loads(tp.read_text())["strategies"] if tp.exists() else {}
    roster = list((json.loads(Path(a.approvals).read_text()).get("approved") or {}).keys()) if Path(a.approvals).exists() else []
    pairs = sorted({v["pair"] for v in trades.values()} | set(roster) | {"BTC/USDT:USDT"})
    first = {}
    for v in trades.values():
        if v["trades"]:
            first[v["pair"]] = min(first.get(v["pair"], 10 ** 15), min(t[0] for t in v["trades"]))
    errors = []
    relay = None
    if not a.offline:
        try:
            sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
            from aitrader.research.universe import Relay
            relay = Relay(os.environ.get("LAB_SERVER", ""), os.environ.get("GITHUB_RUN_ID", ""))
        except Exception as e:  # noqa: BLE001
            errors.append(f"relay: {e}")
    raw = {}
    for p in pairs:
        c = load_cache(cache, _sym(p))
        if relay is not None:
            # BTC is every trade's market: its history reaches back to the earliest trade of all
            own = min(first.values(), default=10 ** 15) if p == "BTC/USDT:USDT" else first.get(p, 10 ** 15)
            since = min(own, int(time.time() * 1000) - 400 * DAY) - 60 * DAY
            c = fetch_coin(relay, p, since, c)
            if c.get("errors"):
                errors.append(f"{p}: " + "; ".join(c["errors"]))
            save_cache(cache, _sym(p), {k: v for k, v in c.items() if k != "errors"})
        raw[p] = c
    g = load_cache(cache, "global")
    if not a.offline:
        g = fetch_global(g)
        errors += g.get("errors") or []
        save_cache(cache, "global", {k: v for k, v in g.items() if k != "errors"})
    coins = {p: coin_series(c) for p, c in raw.items()}
    glob = {"fng": Series(g.get("fng"), DAY), "dvol": Series(g.get("dvol"), 12 * 3600 * 1000)}   # known a day / 12 h later
    btc = coins.get("BTC/USDT:USDT")
    rows = []
    for sid, v in trades.items():
        cs = coins.get(v["pair"])
        if not cs:
            continue
        for t in v["trades"]:
            if t[4] == "end":
                continue  # still open at the replay's end: no result yet
            rows.append({"id": sid, "pair": v["pair"], "role": v.get("role", "active"), "entry": int(t[0]), "exit": int(t[1]),
                         "dir": int(t[2]), "ret": float(t[3]), "f": features_at(cs, btc, glob, int(t[0]), int(t[2]))})
    wf = walk_forward(rows) if rows else None
    test = judge(rows, wf) if wf else {"status": "нет сделок (research/stability/trades.json ещё не записан)"}
    if test.get("status") == "есть":
        verdict = ("мета-фильтр помогает вне выборки — предложение владельцу: месяц в тени" if test["passed"]
                   else "мета-фильтр по контексту пользы не доказал — сделки чемпионов не фильтруем")
    else:
        verdict = test["status"]
    cover = {n: round(100 * float(np.mean([np.isfinite(r["f"][n]) for r in rows])), 0) if rows else 0 for n in NAMES}
    res = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "protocol": "research/context/PROTOCOL.md",
           "verdict": verdict, "passed": bool(test.get("passed")),
           "data": {"coins": len(pairs), "trades": len(rows), "strategies": len(trades), "coverage": cover,
                    "points": {p: {k: len(raw[p].get(k) or []) for k in ("kline", "funding", "oi", "ls")} for p in pairs},
                    "fng": len(g.get("fng") or []), "dvol": len(g.get("dvol") or []), "errors": errors[:20]},
           "test": test, "features": describe(rows) if rows else [], "now": context_now(coins, glob, roster)}
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    (out / "REPORT.md").write_text(report_md(res))
    print("CONTEXT", verdict, "| trades", len(rows), "| errors", len(errors))


if __name__ == "__main__":
    main()

"""Portfolio forward book: registration once, then an append-only daily record (stage B4).

`research/portfolio/record.json` holds, per pre-registered hypothesis:

  registration   computed ONCE, the first time the hypothesis is seen, and never recomputed:
                 `history` (every day before the sealed year – reference only) and `sealed` (the
                 365 days before the registration date, opened once). For a hypothesis whose
                 provenance says the period was already seen (H1p: TSMOM was chosen on it) the
                 sealed year is a replication: it can reject, it cannot confirm.
  forward        one row per complete UTC day after the registration date, appended and never
                 rewritten. A later recomputation that differs only counts as a revision.
  stop           the hypothesis' own stop rule: forward drawdown beyond the 99th percentile of
                 drawdowns its registration history gives over the same number of days.

Only the forward record is clean evidence. Before 90 valid days it is a direction, not a verdict;
"works" follows forward v2 (≥ 90 days, daily t above the anytime-valid boundary, alpha over BTC
> 0). Nothing here trades or reaches the live server.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from aitrader.evidence import anytime_t_boundary, newey_west_t
from portfolio.engine import daily_returns, simulate
from portfolio.hypotheses import BTC, eligible, targets

DAY_MS = 86_400_000
FORMAT = 1
COLUMNS = ["day", "net", "gross", "funding", "costs", "turnover", "gross_exp", "net_exp", "btc", "names"]
COVERAGE = 0.8           # a day is recorded only if ≥ 80 % of yesterday's coins have a candle


def day_str(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d")


def day_ms(s: str) -> int:
    return int(datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=UTC).timestamp() * 1000)


def spec_hash(spec: dict) -> str:
    core = {k: spec.get(k) for k in ("construction", "params", "universe", "book")}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]


def load_specs(folder: Path) -> list[dict]:
    return [json.loads(f.read_text()) for f in sorted(folder.glob("*.json"))]


# ------------------------------------------------------------------ statistics
def max_drawdown(x: np.ndarray) -> float:
    if len(x) == 0:
        return 0.0
    eq = np.concatenate([[1.0], np.cumprod(1.0 + np.asarray(x, dtype=float))])
    return float(np.max(1.0 - eq / np.maximum.accumulate(eq)))


def stats(x: np.ndarray, btc: np.ndarray | None = None, extra: dict | None = None) -> dict:
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n == 0:
        return {"days": 0}
    sd = float(np.std(x, ddof=1)) if n > 1 else 0.0
    out = {"days": n, "total": round(float(np.prod(1.0 + x) - 1.0), 4),
           "ann_mean": round(float(x.mean() * 365), 4), "ann_vol": round(sd * np.sqrt(365), 4),
           "sharpe": round(float(x.mean() / sd * np.sqrt(365)), 2) if sd > 0 else None,
           "max_dd": round(max_drawdown(x), 4), "t_nw": round(newey_west_t(x), 2)}
    if btc is not None and len(btc) == n and n > 5:
        b = np.asarray(btc, dtype=float)
        vb = float(np.var(b))
        beta = float(np.cov(b, x, bias=True)[0, 1] / vb) if vb > 0 else 0.0
        neutral = x - beta * b
        out |= {"beta_btc": round(beta, 3), "alpha_ann": round(float(neutral.mean() * 365), 4),
                "alpha_t": round(newey_west_t(neutral), 2), "btc_total": round(float(np.prod(1.0 + b) - 1.0), 4)}
    return out | (extra or {})


def dd_limit(history: np.ndarray, horizon: int, q: float = 0.99, paths: int = 1000, block: int = 10,
             seed: int = 20261129) -> float | None:
    """q-quantile of the max drawdown over `horizon` days, stationary bootstrap of the history."""
    h = np.asarray(history, dtype=float)
    if len(h) < 60 or horizon < 1:
        return None
    rng = np.random.default_rng(seed + horizon)
    n, dds = len(h), np.empty(paths)
    for k in range(paths):
        idx = np.empty(horizon, dtype=int)
        i = rng.integers(n)
        for s in range(horizon):
            if s and rng.random() < 1.0 / block:
                i = rng.integers(n)
            idx[s] = i
            i = (i + 1) % n
        dds[k] = max_drawdown(h[idx])
    return round(float(np.quantile(dds, q)), 4)


# ------------------------------------------------------------------ the book
def run_book(panel: dict, specs: list[dict], record: dict | None, now_ms: int) -> dict:
    rec = record or {"format": FORMAT, "hypotheses": {}}
    rec.setdefault("hypotheses", {})
    t = panel["t"]
    ret = daily_returns(panel["close"])
    pairs = list(panel["pairs"])
    btc = ret[:, pairs.index(BTC)] if BTC in pairs else np.zeros(len(t))
    have = np.isfinite(panel["close"]).sum(axis=1)
    complete = np.ones(len(t), dtype=bool)
    complete[1:] = have[1:] >= COVERAGE * have[:-1]
    names = eligible(panel).sum(axis=1)
    for spec in specs:
        hid = spec["id"]
        h = rec["hypotheses"].setdefault(hid, {})
        hsh = spec_hash(spec)
        if h.get("spec_hash") and h["spec_hash"] != hsh:
            h["spec_changed"] = True       # never re-register silently: the record stops here
            continue
        h["spec_hash"], h["registered"], h["title"] = hsh, spec["registered"], spec.get("title", hid)
        w = targets(panel, spec)
        b = spec.get("book") or {}
        sim = simulate(w, ret, panel["fund"], b.get("cost", 0.001), b.get("band", 0.005))
        reg = day_ms(spec["registered"])
        live = np.flatnonzero(sim["gross_exp"] > 0)
        first = int(live[0]) + 1 if len(live) else len(t)       # first day that earns a return
        sealed_from = reg - 365 * DAY_MS
        hist_idx = np.flatnonzero((np.arange(len(t)) >= first) & (t < sealed_from))
        seal_idx = np.flatnonzero((np.arange(len(t)) >= first) & (t >= sealed_from) & (t < reg))
        if "registration" not in h:
            h["registration"] = {
                "opened": datetime.now(UTC).isoformat(timespec="seconds"),
                "provenance": spec.get("provenance") or {},
                "history": stats(sim["net"][hist_idx], btc[hist_idx], {"from": day_str(int(t[hist_idx[0]])) if len(hist_idx) else None}),
                "sealed": stats(sim["net"][seal_idx], btc[seal_idx], {"from": day_str(int(sealed_from)), "to": day_str(int(reg - DAY_MS)),
                                                                       "turnover_yr": round(float(sim["turnover"][seal_idx].sum() * 365 / max(1, len(seal_idx))), 2),
                                                                       "gross_exp": round(float(sim["gross_exp"][seal_idx].mean()), 3) if len(seal_idx) else None,
                                                                       "net_exp": round(float(sim["net_exp"][seal_idx].mean()), 3) if len(seal_idx) else None}),
                "history_returns": [round(float(v), 6) for v in sim["net"][np.concatenate([hist_idx, seal_idx])]],
            }
        fw = h.setdefault("forward", {"start": day_str(reg + DAY_MS), "days": [], "revisions": 0})
        known = {r[0]: r for r in fw["days"]}
        for i in np.flatnonzero(t > reg):
            d = day_str(int(t[i]))
            if not complete[i]:
                break                       # a partial download: retry on the next run
            row = [d] + [round(float(sim[k][i]), 6) for k in ("net", "gross", "funding", "costs", "turnover", "gross_exp", "net_exp")] \
                + [round(float(btc[i]), 6), int(names[i])]
            if d in known:
                if abs(known[d][1] - row[1]) > 1e-6:
                    fw["revisions"] += 1
                continue
            fw["days"].append(row)
        x = np.array([r[1] for r in fw["days"]], dtype=float)
        bx = np.array([r[8] for r in fw["days"]], dtype=float)
        h["forward_stats"] = stats(x, bx, {"t_needed": anytime_t_boundary(len(x)) if len(x) else None,
                                           "verdict_from": day_str(reg + 91 * DAY_MS)})
        lim = dd_limit(np.array(h["registration"]["history_returns"]), len(x)) if len(x) else None
        h["stop"] = {"dd": h["forward_stats"].get("max_dd", 0.0), "dd_limit_99": lim,
                     "stopped": bool(lim is not None and h["forward_stats"].get("max_dd", 0.0) > lim)}
        h["now"] = {"gross_exp": round(float(sim["gross_exp"][-1]), 3), "net_exp": round(float(sim["net_exp"][-1]), 3),
                    "positions": int(sim["positions"][-1]), "data_to": day_str(int(t[-1]))}
    rec["format"] = FORMAT
    rec["updated"] = datetime.fromtimestamp(now_ms / 1000, UTC).isoformat(timespec="seconds")
    rec["data"] = {"coins": len(pairs), "closed": sum(s != "Trading" for s in panel["status"]),
                   "from": day_str(int(t[0])), "to": day_str(int(t[-1])), "refresh": panel.get("refresh") or {}}
    return rec


# ------------------------------------------------------------------ report
def _pct(v) -> str:
    return "–" if v is None else f"{v * 100:+.1f} %"


def _num(v) -> str:
    return "–" if v is None else f"{v}"


def report(rec: dict, diag: dict | None = None) -> str:
    L = ["# Portfolio hypotheses — forward book", "",
         f"Updated {rec.get('updated')}. Data: {rec['data']['coins']} coins ({rec['data']['closed']} closed contracts), "
         f"{rec['data']['from']} → {rec['data']['to']}. Shadow only: nothing here trades.", "",
         "Only the forward columns are clean evidence. Before 90 valid days they are a direction, not a verdict.", "",
         "| Hypothesis | Sealed year: return / Sharpe / max DD / β BTC / α t | Forward: days / return / max DD / α t | Stop limit (99 %) | Now: gross / net |",
         "|---|---|---|---|---|"]
    for hid, h in sorted(rec["hypotheses"].items()):
        s = (h.get("registration") or {}).get("sealed") or {}
        f = h.get("forward_stats") or {}
        st = h.get("stop") or {}
        now = h.get("now") or {}
        flag = " **STOPPED**" if st.get("stopped") else (" **spec changed**" if h.get("spec_changed") else "")
        L.append(f"| {hid} {h.get('title', '')}{flag} | {_pct(s.get('total'))} / {_num(s.get('sharpe'))} / {_pct(s.get('max_dd'))} / "
                 f"{_num(s.get('beta_btc'))} / {_num(s.get('alpha_t'))} | {f.get('days', 0)} / {_pct(f.get('total'))} / "
                 f"{_pct(f.get('max_dd'))} / {_num(f.get('alpha_t'))} | {_pct(st.get('dd_limit_99'))} | "
                 f"{_num(now.get('gross_exp'))} / {_num(now.get('net_exp'))} |")
    L += ["", "Sealed year = the 365 days before registration, opened once. For H1p it is a replication "
          "(TSMOM was chosen on this history). History before it is in `record.json` for reference."]
    if diag:
        L += ["", diagnostics_md(diag)]
    return "\n".join(L) + "\n"


def diagnostics_md(d: dict) -> str:
    s = d.get("summary") or {}
    L = ["## Desk diagnostic: what the experiment-2 desks earn on (their own history)", "",
         f"{s.get('desks', 0)} desks (rank 1 per coin) of the universe screen {d.get('screen_run', '')}. "
         "Profit on the bar path = coin drift × average position + timing.", "",
         f"- Drift explains ≥ half of the profit: {s.get('drift_led', 0)}; timing ≥ half: {s.get('timing_led', 0)}; "
         f"timing loses money: {s.get('timing_negative', 0)}.",
         f"- Median drift share: {_num(s.get('median_drift_share'))}. Time in a position: long {_pct(s.get('time_long'))}, "
         f"short {_pct(s.get('time_short'))}.",
         f"- Desk P&L from longs {_num(s.get('pnl_long'))} vs shorts {_num(s.get('pnl_short'))} (engine %, all desks).", "",
         "| Liquidity (median quote turnover per day) | Desks | Beat the decoys | Median drift share | Timing loses |",
         "|---|---|---|---|---|"]
    for b in d.get("buckets") or []:
        L.append(f"| {b['bucket']} | {b['desks']} | {b['beats_luck']} | {_num(b['median_drift_share'])} | {b['timing_negative']} |")
    return "\n".join(L)


def save(rec: dict, out: Path, diag: dict | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "record.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    (out / "REPORT.md").write_text(report(rec, diag))

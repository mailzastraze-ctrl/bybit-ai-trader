"""The report (research/search3/REPORT.md) and the control-room export of «Поиск v3»."""

from __future__ import annotations

import time

import numpy as np

from intraday import stats as IS

DAY_MS = 86_400_000


def clean(x):
    """NaN / ±inf → None, numpy scalars → Python (JSON for browsers and the repo)."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (np.floating, float)):
        x = float(x)
        return x if np.isfinite(x) else None
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def day(ms: int | None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000)) if ms else "–"


def detail_from_trades(pairs: list[str], trades: list[list], curve: list | None, periods: dict | None, n_all: int | None = None,
                       keep: int = 3000) -> dict:
    """Trades in the event lab's row format → the drawer's detail (curve, per coin with the empirical-Bayes estimate,
    the last `keep` trades)."""
    coins = []
    if trades:
        arr = np.array([[t[2], t[9], t[9] > 0] for t in trades], dtype=float)
        ys, s2 = [], []
        for j in np.unique(arr[:, 0]).astype(int):
            m = arr[:, 0] == j
            net = arr[m, 1]
            ys.append(float(net.mean()))
            s2.append(float(net.var(ddof=1) / len(net)) if len(net) > 1 else 1e6)
            coins.append([pairs[j], int(m.sum()), round(float(net.mean()), 1), round(float(net.sum()), 1), round(float(arr[m, 2].mean()), 3)])
        post, _, _ = IS.shrink(np.array(ys), np.array(s2))
        for row, v in zip(coins, post.tolist(), strict=True):
            row.append(round(float(v), 1))
        coins.sort(key=lambda r: -r[3])
    shown = trades[-keep:]
    used = sorted({t[2] for t in shown})
    loc = {c: i for i, c in enumerate(used)}
    return {"curve": curve or [], "periods": periods or {}, "coins": coins, "pairs": [pairs[c] for c in used],
            "trades": [[t[0], t[1], loc[t[2]], *t[3:]] for t in shown], "n_trades": n_all if n_all is not None else len(trades),
            "shown": len(shown), "from": trades[0][0] if trades else None, "to": trades[-1][1] if trades else None}


def _f(x, d=2):
    return "–" if x is None else f"{x:+.{d}f}" if isinstance(x, (int, float)) else str(x)


def markdown(exp: dict) -> str:
    L = ["# «Поиск v3» — selection exam and market-wide grid", "",
         f"Updated {exp['created']}. Protocol `research/search3/protocol.json` (hash `{(exp.get('protocol') or {}).get('spec_hash', '')[:12]}`). "
         "Research only: nothing here trades.", ""]
    inv = exp.get("inventory") or []
    if inv:
        L += ["## Step 0 — data inventory", "", "| Date | contracts with ≥ 900 days | with ≥ 180 days |", "|---|---|---|"]
        L += [f"| {day(r['date'])} | {r['coins_900d']} | {r['coins_180d']} |" for r in inv]
        L.append("")
    ex = exp.get("exam") or {}
    if ex.get("stages"):
        L += ["## Stage 1 — selection exam (the frozen universe screen every 21 days)", "",
              "Daily P&L in bp of capital (equal notional 1/80, the bot's limits). t = Newey–West. «vs base» = minus one random passer "
              "per coin (100 runs).", "",
              "| Stage | Rule | P&L bp | base bp | t vs base | t vs cash | net bp/trade (95 % CI) | ×1.5 costs | trades | entries/day | empty days | MDE bp/trade |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for st, o in ex["stages"].items():
            if not o.get("opened"):
                L.append(f"| {st} | – | closed until complete ({'complete' if o.get('complete') else 'not complete'}) | | | | | | | | | |")
                continue
            for r in ("S0", "S3"):
                x = o[r]
                ci = x["bp_per_trade"]
                L.append(f"| {st} | {r} | {_f(x['pnl_bp'])} | {_f(x['base_bp'])} | {x['vs_base']['t']:.2f} | {x['vs_cash']['t']:.2f} | "
                         f"{ci[0]:+.1f} ({ci[1]:+.1f} … {ci[2]:+.1f}) | {x['bp_per_trade_stress']:+.1f} | {x['trades']} | {x['entries_per_day']} | "
                         f"{x['empty_days']:.0%} | {x['mde_bp_trade'] if x['mde_bp_trade'] is not None else '–'} |")
        L.append("")
        for r, v in (ex.get("verdict") or {}).items():
            L.append(f"- **{r}**: open stage {'passes' if v['open'] else 'fails'} (Holm p {v['holm']['p_holm']:.3f}); sealed "
                     f"{'pending' if v['sealed'] is None else 'passes' if v['sealed'] else 'fails'} → "
                     f"{'**can select**' if v['can_select'] else 'cannot select' if v['can_select'] is False else 'verdict pending'}.")
        L.append("")
    g = exp.get("grid") or {}
    if g.get("chosen"):
        c, n = g["chosen"], g["null"]
        L += ["## Stage 2 — market-wide grid (2 000 configurations, one on every coin)", "",
              f"Null worlds: {n['worlds']} full searches, best t median {n.get('median_best_t')}, 95th percentile **{n.get('q95_best_t')}**.",
              f"Chosen on the search period: **{c.get('label')}** — t {c['search']['t']}, {c['search']['bp_per_trade']:+.1f} bp/trade, "
              f"{c['search']['trades']} trades.", "",
              "| Gate | Result |", "|---|---|"]
        for k, v in (c.get("gates") or {}).items():
            L.append(f"| {k} | {'✓' if v else '✗'} |")
        L += ["", f"Validation: t {c['validation']['t']}, {c['validation']['bp_per_trade']:+.1f} bp/trade (×1.5 costs "
              f"{c['validation']['bp_per_trade_stress']:+.1f}), {c['validation']['trades']} trades. Sealed: {c['sealed']['pnl_bp']:+.1f} bp, "
              f"{c['sealed']['trades']} trades. External (before 2023-08-01): {c['external']['pnl_bp']:+.1f} bp, {c['external']['trades']} trades.",
              f"SPA p {c['spa']['p']}, DSR {c.get('dsr')} / {c.get('dsr_boot')}. **{'Confirmed' if c.get('confirmed') else 'Not confirmed'}.**", ""]
    cal = g.get("calibration") or {}
    if cal:
        L += ["### Calibration (planted worlds, the whole gate chain)", "", "| Planted net bp | worlds | confirmed | power (95 % CI) | G1 | chosen = planted | realized net bp |",
              "|---|---|---|---|---|---|---|"]
        for bp, r in cal.items():
            L.append(f"| {bp} | {r['worlds']} | {r['confirmed']} | {r['power']} ({r['ci95'][0]}–{r['ci95'][1]}) | {r['g1']} | {r['chosen_is_planted']} | {r['realized_net_bp']} |")
        L.append("")
    fw = exp.get("forward") or {}
    L += ["## Forward (shadow)", "", f"Start {day(fw.get('start'))}, evaluation {day(fw.get('evaluation'))}; frozen dates: "
          f"{', '.join(day(int(a)) for a in fw.get('frozen') or []) or 'none yet'}. {fw.get('verdict_text') or ''}", ""]
    return "\n".join(L) + "\n"

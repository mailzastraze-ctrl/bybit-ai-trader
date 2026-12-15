"""Learning loop.

From **live** demo trades:
  * sync closed trades into the registry and attribute them to sleeves (enter_tag),
  * per-sleeve live metrics (used by the lifecycle manager for promotion/retirement),
  * failure analysis → concrete, testable adjustments:
      - pairs that keep losing are excluded for a while,
      - "winners turned into losers" (high MFE before stop) → earlier trailing,
      - time exits dominate with ~0 PnL → shorter holding window,
      - one side (long/short) persistently losing → research that family one-sided.
From **research** results:
  * which validation gates a family keeps failing → search-space/universe adjustments.
Every adjustment is A/B-tested by the generator and deactivated if it doesn't help.

Evidence rule (2026-11-21): the learner stays autonomous, but a pattern must be statistically
distinguishable from noise before it becomes a learning – a pair excluded after 6 trades or
a side dropped after 10 is mostly reacting to luck. Thresholds:
  * pair exclusion: ≥ 15 trades, PF < 0.7 and a one-sided t ≤ −2 on realistic returns;
  * family exit/holding patterns: ≥ 30 trades (≥ 12 losing trades with an MFE);
  * long/short asymmetry: ≥ 20 trades per side and a Welch t ≥ 2 for the difference;
  * A/B pruning: ≥ 8 experiments with and without the learning;
  * research-gate patterns: the 8 most recent experiments of a family (was 4).
Learnings remain hypotheses: live exclusions expire, search-space changes are A/B-tested.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import timedelta

import numpy as np

from aitrader import demo_approvals
from aitrader.realism import real_pnl, real_ratio
from aitrader.reconcile import (
    MANUAL_PREFIX,
    exchange_split_exit,
    full_profit_abs,
    is_manual,
    split_exit_reason,
    strategy_of,
)
from aitrader.registry import Registry
from aitrader.research.metrics import max_drawdown_from_pnl, profit_factor
from aitrader.settings import Settings
from aitrader.util import iso, utcnow

log = logging.getLogger(__name__)
EVIDENCE = {"pair_trades": 15, "pair_pf": 0.7, "pair_t": -2.0, "family_trades": 30, "family_mfe": 12,
            "side_trades": 20, "side_t": 2.0, "ab_min": 8, "research_min": 8}


def _t1(x: np.ndarray) -> float:
    """One-sample t of the mean (0 if undefined)."""
    if len(x) < 3:
        return 0.0
    sd = float(x.std(ddof=1))
    return float(x.mean() / sd * np.sqrt(len(x))) if sd > 0 else 0.0


def _welch_t(a: np.ndarray, b: np.ndarray) -> float:
    """Welch t for mean(a) − mean(b)."""
    if len(a) < 3 or len(b) < 3:
        return 0.0
    se = float(np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b)))
    return float((a.mean() - b.mean()) / se) if se > 0 else 0.0


def _lid(*parts: str) -> str:
    return "L" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def live_metrics(trades: list[dict], equity: float) -> dict:
    """Live sleeve metrics on *realistic* PnL: demo fills haircut for slippage (realism.py),
    so promotion/retirement decisions are not flattered by the demo's perfect fills."""
    if not trades:
        return {"trades": 0}
    pnl = np.array([real_pnl(t) for t in trades])
    ratios = np.array([real_ratio(t) for t in trades])
    pf = profit_factor(pnl)
    return {
        "trades": len(trades),
        "pnl": round(float(pnl.sum()), 2),
        "pnl_demo": round(float(sum(float(t.get("profit_abs") or 0) for t in trades)), 2),
        "profit_factor": round(pf, 3) if np.isfinite(pf) else 99.0,
        "win_rate": round(float((pnl > 0).mean()), 3),
        "expectancy": round(float(ratios.mean()), 5),
        "max_drawdown": round(max_drawdown_from_pnl(pnl, max(equity, 1.0)), 4),
        "first": trades[0].get("close_date"),
        "last": trades[-1].get("close_date"),
    }


def mfe_r(t: dict) -> float | None:
    """Max favourable excursion in R (initial risk) units."""
    try:
        o, sl = float(t["open_rate"]), float(t.get("initial_stop_loss_abs") or 0)
        r = abs(o - sl)
        if r <= 0:
            return None
        best = float(t["min_rate"]) if t.get("is_short") else float(t["max_rate"])
        return (o - best) / r if t.get("is_short") else (best - o) / r
    except (KeyError, TypeError, ValueError):
        return None


class Learner:
    def __init__(self, settings: Settings, registry: Registry):
        self.s = settings
        self.reg = registry

    # ------------------------------------------------------------------ live trades
    def rebook_split_exits(self, manual: dict) -> int:
        """Stored trades booked as closed by hand that were Bybit's pieces of the bot's own exit
        (`reconcile.exchange_split_exit`): back to their strategy, with the bot's own exit reason."""
        n = 0
        for r in self.reg.q("SELECT trade_id, sleeve_id, pair, profit_abs, raw FROM live_trades "
                            "WHERE sleeve_id LIKE 'manual-%' AND exit_reason='sold_on_exchange'"):
            raw = r.get("raw")
            if not isinstance(raw, dict) or not exchange_split_exit(raw, manual):
                continue
            strategy, reason = strategy_of(r["sleeve_id"]), split_exit_reason(raw)
            self.reg.update("live_trades", r["trade_id"], {"sleeve_id": strategy, "exit_reason": reason},
                            key="trade_id")
            self.reg.event("learner", f"trade {r['trade_id']} {r.get('pair')}: Bybit filled the bot's {reason} in "
                           f"pieces – booked as {strategy}'s own exit ({float(r.get('profit_abs') or 0):+.2f}), "
                           "no longer as closed by hand", "warning",
                           data={"trade_id": r["trade_id"], "strategy": strategy, "exit_reason": reason})
            n += 1
        return n

    def restore_full_amounts(self) -> int:
        """Stored trades closed in several exit fills whose `profit_abs` is only the last fill's
        (`reconcile.full_profit_abs`): the whole trade's profit, once."""
        n = 0
        for r in self.reg.q("SELECT trade_id, pair, profit_abs, raw FROM live_trades"):
            raw = r.get("raw")
            if not isinstance(raw, dict):
                continue
            full, old = full_profit_abs(raw), r.get("profit_abs")
            if full is None or old is None or abs(float(full) - float(old)) < 0.01:
                continue
            self.reg.update("live_trades", r["trade_id"], {"profit_abs": full}, key="trade_id")
            self.reg.event("learner", f"trade {r['trade_id']} {r.get('pair')}: closed in several exit fills – the whole "
                           f"trade's result {float(full):+.2f} instead of the last fill's {float(old):+.2f}", "warning",
                           data={"trade_id": r["trade_id"], "profit_abs": full, "was": old})
            n += 1
        return n

    def sync_trades(self, trades: list[dict]) -> int:
        manual = self.reg.kv_get("manual_closes") or {}
        self.rebook_split_exits(manual)
        self.restore_full_amounts()
        known = {r["trade_id"] for r in self.reg.q("SELECT trade_id FROM live_trades")}
        n = 0
        for t in trades:
            tid = t.get("trade_id")
            if tid is None or tid in known or t.get("is_open"):
                continue
            if (t.get("enter_tag") or "").startswith("exec-test"):
                continue  # execution self-test trades are not strategy evidence
            # closed or changed by hand (on Bybit or through the bot): no strategy's result (owner, 30.11)
            tag = (MANUAL_PREFIX if is_manual(t, manual) else "") + (t.get("enter_tag") or "")
            # Bybit filled the bot's own stop / exit in pieces: the strategy's exit, under its own reason
            reason = split_exit_reason(t) if exchange_split_exit(t, manual) else t.get("exit_reason")
            self.reg.upsert("live_trades", {
                "trade_id": tid, "sleeve_id": tag, "pair": t.get("pair"),
                "is_short": int(bool(t.get("is_short"))), "open_date": t.get("open_date"),
                "close_date": t.get("close_date"), "open_rate": t.get("open_rate"),
                "close_rate": t.get("close_rate"), "profit_ratio": t.get("profit_ratio"),
                "profit_abs": full_profit_abs(t), "exit_reason": reason,
                "max_rate": t.get("max_rate"), "min_rate": t.get("min_rate"),
                "leverage": t.get("leverage"), "stake_amount": t.get("stake_amount"), "raw": t,
            }, key="trade_id")
            n += 1
        if n:
            self.reg.event("learner", f"synced {n} new closed demo trades")
        return n

    def trades_for(self, sleeve_id: str) -> list[dict]:
        return self.reg.q("SELECT * FROM live_trades WHERE sleeve_id=? ORDER BY close_date", (sleeve_id,))

    def _add(self, scope: str, key: str, insight: str, adjustment: dict, days: int = 30) -> None:
        lid = _lid(scope, key, str(sorted(adjustment.items())))
        if self.reg.one("SELECT id FROM learnings WHERE id=?", (lid,)):
            return
        self.reg.upsert("learnings", {
            "id": lid, "ts": iso(), "scope": scope, "key": key, "insight": insight,
            "adjustment": adjustment, "active": 1,
            "expires": iso(utcnow() + timedelta(days=days)),
        })
        self.reg.event("learner", f"new learning [{scope}:{key}] {insight}")

    def analyze_live(self) -> None:
        rows = self.reg.q("SELECT raw, sleeve_id, pair, profit_abs, profit_ratio, stake_amount, leverage, "
                          "exit_reason, is_short FROM live_trades WHERE sleeve_id NOT LIKE 'manual-%'")
        if not rows:
            return
        fam_of = {r["id"]: r["family"] for r in self.reg.q("SELECT id, family FROM strategies")}
        E = EVIDENCE
        roster = demo_approvals.roster_pairs(self.s.config_dir)
        # 1) persistently losing pairs (statistically, not by a short losing streak)
        by_pair: dict[str, list[dict]] = {}
        for r in rows:
            by_pair.setdefault(r["pair"], []).append(r)
        for pair, rs in by_pair.items():
            if len(rs) < E["pair_trades"]:
                continue
            pnl = np.array([real_pnl(r) for r in rs])
            t = _t1(np.array([real_ratio(r) for r in rs]))
            pf = profit_factor(pnl)
            if pf < E["pair_pf"] and t <= E["pair_t"]:
                if pair in roster:  # owner, 15.12.2026 (#181): the roster changes only by his word – reported, kept
                    self._add("pair", pair, f"{pair}: {len(rs)} demo trades, PF {pf:.2f}, t {t:.1f} (losing beyond "
                              "chance) – in the owner's demo roster: NOT excluded, his decision", {"roster_flag": pair},
                              days=21)
                    continue
                self._add("pair", pair, f"{pair}: {len(rs)} demo trades, PF {pf:.2f}, t {t:.1f} "
                          "(losing beyond chance) → excluded for 21 days", {"exclude_pair": pair}, days=21)
        # 2) per-family exit analysis
        by_fam: dict[str, list[dict]] = {}
        for r in rows:
            fam = fam_of.get(r["sleeve_id"]) or (r["sleeve_id"].split("-")[1] if r["sleeve_id"].startswith("boot-") else None)
            if fam:
                by_fam.setdefault(fam, []).append(r)
        for fam, rs in by_fam.items():
            if len(rs) < E["family_trades"]:
                continue
            losers = [r for r in rs if float(r["profit_abs"] or 0) < 0]
            mfes = [m for m in (mfe_r(r["raw"]) for r in losers if isinstance(r.get("raw"), dict)) if m is not None]
            if len(mfes) >= E["family_mfe"] and np.mean(np.array(mfes) >= 1.0) >= 0.4:
                self._add("family", fam, f"{fam}: {np.mean(np.array(mfes) >= 1.0):.0%} of losing trades were "
                          "≥1R in profit first → test earlier trailing / closer targets",
                          {"space": {"trail_rr": [0.5, 1.5], "tp_rr": [1.0, 3.0]}})
            time_exits = [r for r in rs if r["exit_reason"] == "time_exit"]
            if len(time_exits) / len(rs) > 0.4 and abs(np.mean([float(r["profit_abs"] or 0) for r in time_exits])) < 1.0:
                self._add("family", fam, f"{fam}: {len(time_exits) / len(rs):.0%} of trades end by time "
                          "with ~0 PnL → test shorter holding windows",
                          {"space": {"max_hold": [12, 72]}})
            shorts = np.array([float(r["profit_abs"] or 0) for r in rs if r["is_short"]])
            longs = np.array([float(r["profit_abs"] or 0) for r in rs if not r["is_short"]])
            if len(shorts) >= E["side_trades"] and len(longs) >= E["side_trades"] \
                    and abs(_welch_t(longs, shorts)) >= E["side_t"]:
                if profit_factor(shorts) < 0.7 and profit_factor(longs) > 1.1:
                    self._add("family", fam, f"{fam}: shorts PF {profit_factor(shorts):.2f} vs longs "
                              f"{profit_factor(longs):.2f} → test long-only variant", {"sides": ["long"]})
                elif profit_factor(longs) < 0.7 and profit_factor(shorts) > 1.1:
                    self._add("family", fam, f"{fam}: longs PF {profit_factor(longs):.2f} vs shorts "
                              f"{profit_factor(shorts):.2f} → test short-only variant", {"sides": ["short"]})

    # ------------------------------------------------------------------ research
    def learn_from_research(self) -> None:
        rows = self.reg.q("SELECT family, result, spec FROM experiments WHERE status='done' "
                          "ORDER BY finished DESC LIMIT 60")
        by_fam: dict[str, list[dict]] = {}
        for r in rows:
            if isinstance(r.get("result"), dict):
                by_fam.setdefault(r["family"], []).append(r)
        for fam, rs in by_fam.items():
            recent = rs[:EVIDENCE["research_min"]]
            if len(recent) < EVIDENCE["research_min"]:
                continue  # a gate failing in 2 of 4 experiments is not a pattern
            fails: dict[str, int] = {}
            for r in recent:
                for g, v in (r["result"].get("gates") or {}).items():
                    if not v.get("pass"):
                        fails[g] = fails.get(g, 0) + 1
            share = {g: n / len(recent) for g, n in fails.items()}
            if share.get("trades", 0) >= 0.5:
                self._add("research", fam, f"{fam}: too few OOS trades in {share['trades']:.0%} of recent "
                          "experiments → research on wider universes", {"extra_pairs": 4})
            if share.get("stress_pf", 0) >= 0.5 and share.get("profit_factor", 1) < 0.5:
                self._add("research", fam, f"{fam}: edge disappears under doubled costs → test longer holds "
                          "and larger targets", {"space": {"max_hold": [48, 168], "tp_rr": [2.0, 5.0]}})
            if share.get("max_drawdown", 0) >= 0.5:
                self._add("research", fam, f"{fam}: drawdown gate fails often → test tighter stops/earlier trailing",
                          {"space": {"sl_atr": [1.0, 2.5], "trail_rr": [0.5, 1.5]}})
        self.evaluate_learnings(rows)

    def evaluate_learnings(self, rows: list[dict]) -> None:
        """A/B: compare experiment scores with vs without each learning; prune losers."""
        for lr in self.reg.q("SELECT * FROM learnings WHERE active=1 AND scope IN ('family','research')"):
            fam = lr["key"]
            with_, without = [], []
            for r in rows:
                if r["family"] != fam or not isinstance(r.get("spec"), dict):
                    continue
                sc = float(r["result"].get("score", 0.0)) if isinstance(r.get("result"), dict) else 0.0
                (with_ if lr["id"] in r["spec"].get("used_learnings", []) else without).append(sc)
            if len(with_) >= EVIDENCE["ab_min"] and len(without) >= EVIDENCE["ab_min"]:
                gain = float(np.mean(with_) - np.mean(without))
                adj = dict(lr.get("adjustment") or {})
                adj["ab"] = {"with": round(float(np.mean(with_)), 4), "without": round(float(np.mean(without)), 4),
                             "n": [len(with_), len(without)],
                             "t": round(_welch_t(np.array(with_), np.array(without)), 2)}
                fields = {"adjustment": adj}
                if gain <= 0:
                    fields["active"] = 0
                    self.reg.event("learner", f"learning {lr['id']} deactivated (A/B gain {gain:+.3f})")
                self.reg.update("learnings", lr["id"], fields)

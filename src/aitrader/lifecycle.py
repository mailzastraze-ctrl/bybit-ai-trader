"""Strategy lifecycle: candidate → exploration/incubation (small risk, live demo) →
production → retired. Promotion requires *independent* evidence: forward demo trades
that the optimiser never saw. Builds the manifest the trading bot executes."""

from __future__ import annotations

import logging
from datetime import timedelta

from aitrader import adaptive, demo_approvals, tradfi
from aitrader import desks as D
from aitrader import evidence as EV
from aitrader.families import FAMILIES, get_family
from aitrader.learner import live_metrics
from aitrader.manifest import STAGE_PRIORITY, Manifest, Sleeve, write_pairlist
from aitrader.realism import real_pnl
from aitrader.registry import Registry
from aitrader.settings import Settings
from aitrader.util import iso, parse_dt, read_json, utcnow

log = logging.getLogger(__name__)
# bot candles = 15m (config/trade.json); higher timeframes are computed on their own candles
# and merged without look-ahead (informative pairs): 1h research and the 2h–12h autopilot
BOT_TIMEFRAMES = ("15m", "1h", "2h", "4h", "6h", "12h")

BOOT_PAIRS = ["BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT", "XRP/USDT:USDT",
              "DOGE/USDT:USDT", "BNB/USDT:USDT", "ADA/USDT:USDT", "LINK/USDT:USDT"]
DEPLOYED = ("production", "eligible", "incubation", "exploration")
OWNER_UMA_BB = "owner-uma-2h-bb20-275"
UMA_PAIR = "UMA/USDT:USDT"
OWNER_FLOKI_ADX = "owner-floki-6h-adaptive-adx"
FLOKI_PAIR = "1000FLOKI/USDT:USDT"
OWNER_DEMO = {
    OWNER_UMA_BB: (UMA_PAIR, "2h", "Bollinger 20 / 2,75σ"),
    OWNER_FLOKI_ADX: (FLOKI_PAIR, "6h", "MACD 24/72/6 + адаптивный ADX"),
}
# The owner's own strategies that may open new Demo trades. Owner, 06.12.2026 22:42: «Ставь новый состав»; 07.12 00:11:
# «Оставь только те стратегии в которых ты максимально уверен» – the demo trades only the single-asset strategies of
# config/demo-approvals.json; UMA Bollinger and FLOKI stay known (history, charts, their open trades end on their own
# rules) but open nothing new. Sizing: 1/N of the wallet at the demo leverage (7x since 07.12 02:38, owner; 2x before), N = the approved strategies.
OWNER_DEMO_ENTRIES: frozenset[str] = frozenset()


def _days_since(ts: str | None) -> float:
    dt = parse_dt(ts)
    return (utcnow() - dt).total_seconds() / 86400 if dt else 0.0


class Lifecycle:
    def __init__(self, settings: Settings, registry: Registry):
        self.s = settings
        self.lc = settings.lifecycle
        self.reg = registry

    def risk_for(self, stage: str) -> float:
        return {"production": self.lc.risk_production, "incubation": self.lc.risk_incubation,
                "eligible": self.lc.risk_incubation,
                "exploration": self.lc.risk_exploration}.get(stage, 0.0)

    # ------------------------------------------------------------------ bootstrap
    def bootstrap(self) -> None:
        """Day-0: run each family with default (unvalidated) parameters at exploration risk
        so the full execution pipeline is exercised while research produces candidates."""
        if self.reg.kv_get("bootstrapped"):
            return
        now = iso()
        for i, fam in enumerate(list(FAMILIES.values())[:4]):  # day-0 placeholders, 2 pairs each
            sid = f"boot-{fam.name}"
            self.reg.upsert("strategies", {
                "id": sid, "experiment_id": "", "family": fam.name, "params": fam.defaults(),
                "pairs": BOOT_PAIRS[2 * i: 2 * i + 2], "sides": ["long", "short"],
                "stage": "exploration", "score": 0.0, "oos": {}, "gates": {}, "live": {},
                "created": now, "updated": now, "stage_since": now,
                "history": [{"ts": now, "to": "exploration", "reason": "bootstrap defaults (unvalidated)"}],
                "note": "Unvalidated default parameters – pipeline check at minimum risk",
            })
        self.reg.kv_set("bootstrapped", now)
        self.reg.event("lifecycle", "bootstrapped exploration sleeves with default parameters")

    def import_offline_candidates(self, directory) -> int:
        """Import candidates from offline research batches (research/imports/*.json).
        They enter as validated/exploratory and must pass Bybit Demo forward tests."""
        import json
        from pathlib import Path
        n = 0
        for f in sorted(Path(directory).glob("*.json")):
            try:
                data = json.loads(f.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            n += self.import_batch(data, announce=False)
        if n:
            self.reg.event("lifecycle", f"imported {n} offline research candidates")
        return n

    def import_external(self, directory) -> int:
        """Strategies brought in from outside (research/external/*.json, e.g. the owner's own
        Strategy Lab). They are frozen at import and go through the same honest tests:
        walk-forward with the fixed configuration and the forward test on unseen data."""
        import json
        from pathlib import Path
        n = 0
        for f in sorted(Path(directory).glob("*.json")):
            try:
                d = json.loads(f.read_text())
                family = d["family"]
                sid = d["id"]
                owner_demo = OWNER_DEMO.get(sid)
                if owner_demo and (family != "external_frozen" or d.get("pairs") != [owner_demo[0]]
                                   or d.get("timeframe") != owner_demo[1]):
                    continue
                fam = get_family(family) if owner_demo else FAMILIES[family]
            except (OSError, ValueError, KeyError):
                continue
            old = d.get("supersedes")  # a corrected version of an earlier import (e.g. exact exits)
            if old and self.reg.one("SELECT id FROM strategies WHERE id=? AND stage != 'retired'", (old,)):
                self.reg.set_stage(old, "retired", f"superseded by {d['id']} ({d.get('supersede_reason', 'corrected import')})")
            existing = self.reg.one("SELECT family, params, pairs, oos FROM strategies WHERE id=?", (sid,))
            engine = d.get("engine") if owner_demo else None
            if existing:
                if (engine and existing["family"] == fam.name and existing["pairs"] == d["pairs"]
                        and existing["params"] == fam.normalize(d.get("params"))):
                    oos = existing.get("oos") or {}
                    if oos.get("engine") != engine:
                        with self.reg.conn() as conn:
                            conn.execute("UPDATE strategies SET oos=? WHERE id=?", (json.dumps({**oos, "engine": engine}), sid))
                continue
            now = iso()
            note = f"external: {d.get('source', 'outside')} – frozen at import, forward test from now"
            self.reg.upsert("strategies", {
                "id": d["id"], "experiment_id": "", "family": fam.name, "params": fam.normalize(d.get("params")),
                "pairs": d.get("pairs") or [], "sides": d.get("sides") or ["long", "short"], "stage": "exploratory",
                "score": 0.0, "oos": {"timeframe": d.get("timeframe") or "1h", "external": True,
                                      "benchmark": bool(d.get("benchmark")), "owner": bool(d.get("owner")),
                                      "claimed": d.get("claimed") or {}, "source": d.get("source"),
                                      **({"engine": engine} if engine else {}),
                                      "variant": f"{fam.name} (external, {', '.join(p.split('/')[0] for p in d.get('pairs') or [])} "
                                                 f"{d.get('timeframe') or '1h'})"},
                "gates": {}, "live": {}, "created": now, "updated": now, "stage_since": now,
                "history": [{"ts": now, "to": "exploratory", "reason": note}], "note": note})
            self.reg.event("lifecycle", f"{d['id']}: {note}", data={"strategy": d["id"]})
            n += 1
        return n

    # ------------------------------------------------------------------ the demo core
    CORE_SCORE = 10.0  # first among exploration sleeves on a shared coin

    def import_core(self, *directories) -> int:
        """The permanent demo core (owner's decision 2026-11-22: "the best strategies must always
        be in the market"): pre-registered configurations marked `"core": true` (the TSMOM
        benchmark and the H1 legs). They always trade their coins at exploration risk – no
        rotation, no retirement, not a research candidate. The forward book still judges the
        same configurations separately, so demo trading never touches that evidence. The files
        are the source of truth: rebuilt at every start."""
        import json
        from pathlib import Path
        core = {}
        for directory in directories:
            for f in sorted(Path(directory).glob("*.json")):
                try:
                    d = json.loads(f.read_text())
                    fam = FAMILIES[d["family"]]
                except (OSError, json.JSONDecodeError, KeyError):
                    continue
                if not d.get("core") or not d.get("core_id"):
                    continue
                core[d["core_id"]] = {"id": d["core_id"], "source": d.get("id"), "family": fam.name,
                                      "params": fam.normalize(d.get("params")), "pairs": d.get("pairs") or [],
                                      "sides": d.get("sides") or ["long", "short"],
                                      "timeframe": d.get("timeframe") or "1h"}
        if core != (self.reg.kv_get("core") or {}):
            self.reg.kv_set("core", core)
            self.reg.event("lifecycle", f"demo core: {', '.join(sorted(core)) or 'none'} – always trading their coins "
                           "at exploration risk", data={"core": sorted(core)})
        return len(core)

    def core_sleeves(self, excluded: set[str], scale: float = 1.0) -> list[Sleeve]:
        out = []
        if not self.lc.demo_core:  # off since 23.11 (owner); the configurations stay the forward book's benchmark
            return out
        for c in (self.reg.kv_get("core") or {}).values():
            pairs = [p for p in c.get("pairs") or [] if p not in excluded]
            if not pairs:
                continue
            out.append(Sleeve(id=c["id"], family=c["family"], params=c["params"], pairs=pairs, stage="exploration",
                              risk=round(self.risk_for("exploration") * scale, 6), leverage=self.lc.leverage,
                              sides=c.get("sides") or ["long", "short"], score=self.CORE_SCORE,
                              timeframe=c.get("timeframe") or "", note="core"))
        return out

    # ------------------------------------------------------------------ the TradFi lane (gold, S&P 500)
    TRADFI_SCORE = 9.0  # order among the lane's own sleeves on a shared instrument (minus 0.1 per rank)

    def import_tradfi(self, directory) -> int:
        """Pre-registered TradFi configurations (research/tradfi/*.json, owner's request of
        2026-11-23): gold and the S&P 500 perpetuals. An independent lane next to the crypto book:
        never a strategy row (no rotation, no promotion, no crypto slot), always on while the lane
        is enabled and the instrument is tradable on the account, at exploration risk scaled by the
        instrument's correlation with BTC. The files are the source of truth: rebuilt at every start."""
        import json
        from pathlib import Path

        from aitrader.families import get_family
        cfg = {}
        for f in sorted(Path(directory).glob("*.json")) if Path(directory).is_dir() else []:
            try:
                d = json.loads(f.read_text())
                fam = get_family(d["family"])
            except (OSError, json.JSONDecodeError, KeyError, ValueError):
                continue
            pairs = [p for p in d.get("pairs") or [] if tradfi.is_tradfi(p)]  # never a crypto pair (or SPX6900)
            if not d.get("id") or not pairs:
                continue
            # `pairs`: the configuration (and its forward-book hypothesis); `demo_pairs`: what it trades on
            # demo (owner, 23.11: gold on demo only with the best strategy found by the autopilot)
            demo = d.get("demo_pairs")
            demo = [p for p in (pairs if demo is None else demo) if tradfi.is_tradfi(p)]
            cfg[d["id"]] = {"id": d["id"], "family": fam.name, "params": fam.normalize(d.get("params")),
                            "pairs": pairs, "demo_pairs": demo, "sides": d.get("sides") or ["long", "short"],
                            # owner 29.11: every TradFi perpetual Bybit lists (stocks, ETFs, metals, oil)
                            "demo_all": bool(d.get("demo_all_tradfi")), "demo_exclude": list(d.get("demo_exclude") or []),
                            "timeframe": d.get("timeframe") or "4h", "rank": int(d.get("rank", 0)),
                            "hypothesis": d.get("hypothesis"), "title": d.get("title") or fam.title,
                            "registered": d.get("registered")}
        if cfg != (self.reg.kv_get("tradfi_cfg") or {}):
            self.reg.kv_set("tradfi_cfg", cfg)
            self.reg.event("lifecycle", f"TradFi lane: {', '.join(sorted(cfg)) or 'none'} – gold and S&P 500 "
                           "perpetuals, pre-registered, exploration risk", data={"tradfi": sorted(cfg)})
        return len(cfg)

    def tradfi_demo_pairs(self, c: dict) -> list[str]:
        """What a lane configuration trades on demo: its `demo_pairs`, or every TradFi perpetual
        Bybit lists except `demo_exclude` (owner, 29.11.2026: "crypto and stocks")."""
        if c.get("demo_all"):
            skip = set(c.get("demo_exclude") or [])
            # Bybit lists ~320 TradFi perpetuals (29.11): the bot follows at most `tradfi_max` of them
            # (memory: ≈ 8–10 MB per pair) – US stocks/ETFs and commodities first, oldest listings first
            pairs = sorted((p for p in tradfi.all_pairs() if p not in skip), key=tradfi.priority)
            return pairs[:max(0, int(getattr(self.lc, "tradfi_max", 60)))]
        return list(c.get("demo_pairs", c.get("pairs")) or [])

    def tradfi_pairs(self) -> list[str]:
        """Instruments the lane trades on demo (availability is checked for these)."""
        return sorted({p for c in (self.reg.kv_get("tradfi_cfg") or {}).values() for p in self.tradfi_demo_pairs(c)})

    def tradfi_sleeves(self, excluded: set[str], scale: float = 1.0) -> list[Sleeve]:
        """The lane's sleeves for the manifest (empty when the lane is off). Pairs Bybit does not
        list on the account are left out (re-probed daily, `tradfi.usable_pairs`); the per-trade
        risk is exploration risk × volatility targeting × the correlation scale (≤ 1)."""
        if not self.lc.tradfi_enabled:
            return []
        state = self.reg.kv_get(tradfi.K_STATE) or {}
        corr = state.get("scale") or {}
        out = []
        focus = self.focus()
        for c in (self.reg.kv_get("tradfi_cfg") or {}).values():
            demo = self.tradfi_demo_pairs(c)
            pairs = [p for p in tradfi.usable_pairs(state, demo) if p not in excluded and (focus is None or p in focus)]
            if not pairs:
                continue
            k = min(float(corr.get(p, 1.0) or 1.0) for p in pairs)
            out.append(Sleeve(id=c["id"], family=c["family"], params=c["params"], pairs=pairs, stage="exploration",
                              risk=round(self.risk_for("exploration") * scale * min(k, 1.0), 6),
                              leverage=self.lc.leverage, sides=c.get("sides") or ["long", "short"],
                              score=round(self.TRADFI_SCORE - 0.1 * int(c.get("rank", 0)), 2),
                              timeframe=c.get("timeframe") or "4h", note="tradfi"))
        return out

    def register_tradfi_hypotheses(self, state: dict) -> int:
        """The lane's configurations enter the forward book as pre-registered hypotheses (shadow
        only, like H1: frozen at the first registration, never promoted, reported apart from the
        research verdict) once every instrument they need is tradable – the lab can then fetch
        their Bybit candles. Demo results never replace that forward record."""
        known = self.reg.kv_get("hypotheses") or {}
        av = (state or {}).get("available") or {}
        n = 0
        for c in (self.reg.kv_get("tradfi_cfg") or {}).values():
            if not c.get("hypothesis") or c["id"] in known or not all(av.get(p) for p in c.get("pairs") or [None]):
                continue
            known[c["id"]] = {"id": c["id"], "hypothesis": c["hypothesis"], "family": c["family"], "params": c["params"],
                              "pairs": c["pairs"], "sides": c.get("sides") or ["long", "short"],
                              "timeframe": c.get("timeframe") or "4h", "freeze": iso(), "registered": c.get("registered"),
                              "source": "research/tradfi (TradFi lane)"}
            self.reg.event("research", f"{c['id']}: TradFi hypothesis {c['hypothesis']} enters the forward book "
                           "(shadow only)", data={"hypothesis": c["id"]})
            n += 1
        if n:
            self.reg.kv_set("hypotheses", known)
        return n

    def import_hypotheses(self, directory) -> int:
        """Pre-registered hypotheses (research/hypotheses/*.json, e.g. H1 TSMOM legs): shadow
        only. They go into the forward book from their first import (the freeze time is kept
        across restarts) and are never a strategy here – no walk-forward, no demo, no promotion."""
        import json
        from pathlib import Path
        known = self.reg.kv_get("hypotheses") or {}
        n = 0
        for f in sorted(Path(directory).glob("*.json")):
            try:
                d = json.loads(f.read_text())
                fam = FAMILIES[d["family"]]
            except (OSError, json.JSONDecodeError, KeyError):
                continue
            if not d.get("shadow_only") or not d.get("id") or d["id"] in known:
                continue
            known[d["id"]] = {"id": d["id"], "hypothesis": d.get("hypothesis") or d["id"], "family": fam.name,
                              "params": fam.normalize(d.get("params")), "pairs": d.get("pairs") or [],
                              "sides": d.get("sides") or ["long", "short"], "timeframe": d.get("timeframe") or "1h",
                              "freeze": iso(), "registered": d.get("registered"), "source": d.get("source")}
            self.reg.event("research", f"{d['id']}: pre-registered hypothesis {known[d['id']]['hypothesis']} enters the "
                           "forward book (shadow only, never traded)", data={"hypothesis": d["id"]})
            n += 1
        if n:
            self.reg.kv_set("hypotheses", known)
        return n

    def import_batch(self, data: dict, announce: bool = True) -> int:
        """One research batch (GitHub research lab or offline file) → candidates."""
        n = 0
        batch = data.get("batch_id")
        current = {c["id"] for c in data.get("candidates", [])}
        if batch:  # a re-filtered batch file also retracts candidates it no longer contains
            for r in self.reg.q("SELECT id FROM strategies WHERE id LIKE ? AND stage IN ('exploratory','validated')",
                                (f"{batch}-%",)):
                if r["id"] not in current:
                    self.reg.set_stage(r["id"], "rejected", "retracted by stricter re-filter of its batch")
        for c in data.get("candidates", []):
            if self.reg.one("SELECT id FROM strategies WHERE id=?", (c["id"],)):
                continue
            now = iso()
            note = (f"research batch {batch} ({data.get('exchange')} data, "
                    f"N={data.get('n_trials_for_dsr')} trials) – needs Bybit forward test")
            self.reg.upsert("strategies", {
                "id": c["id"], "experiment_id": c.get("experiment", ""), "family": c["family"],
                "params": c["params"], "pairs": c["pairs"], "sides": c.get("sides", ["long", "short"]),
                "stage": c["stage"], "score": c.get("score", 0.0), "oos": c.get("oos", {}),
                "gates": c.get("gates", {}), "live": {}, "created": now, "updated": now,
                "stage_since": now, "history": [{"ts": now, "to": c["stage"], "reason": note}],
                "note": note,
            })
            self.reg.event("research", f"{c['id']} ({c.get('variant', c['family'])}) imported as {c['stage']} — "
                           f"OOS PF {(c.get('oos') or {}).get('profit_factor')}, Sharpe {(c.get('oos') or {}).get('sharpe')}",
                           data={"strategy": c["id"]})
            n += 1
        if n and announce:
            self.reg.event("lifecycle", f"imported {n} candidates from research batch {batch}")
        return n

    # ------------------------------------------------------------------ evaluation
    def update_live(self, equity: float) -> None:
        btc = EV.btc_returns(self.reg.kv_get("btc_daily"))
        for st in self.reg.strategies(DEPLOYED + ("retired",)):
            trades = self.reg.q("SELECT * FROM live_trades WHERE sleeve_id=? AND close_date >= ? "
                                "ORDER BY close_date", (st["id"], (st.get("created") or "")[:10]))
            live = live_metrics(trades, equity)
            live["alpha"] = (self.market_split(trades, equity, btc) if st["stage"] in DEPLOYED
                             else (st.get("live") or {}).get("alpha"))  # retired: frozen, saves CPU
            self.reg.update("strategies", st["id"], {"live": live})

    @staticmethod
    def market_split(trades: list[dict], equity: float, btc) -> dict:
        """Beta to BTC and the alpha left after it, on calendar-day realistic returns.
        A short sleeve in a falling market earns money without any skill; alpha says how much
        of the result the market does not explain."""
        empty = {"days": 0, "alpha": None, "beta": None, "alpha_t": None, "alpha_ann": None}
        if not trades or btc is None or not len(btc):
            return empty | {"note": "нет данных BTC" if trades else "нет сделок"}
        try:  # analytics must never break the manager loop; unmeasurable alpha only makes promotion wait
            daily = EV.daily_returns(trades, equity, real_pnl, end=utcnow())
            return EV.alpha_beta(daily, btc)
        except Exception as e:  # noqa: BLE001
            log.warning("alpha for %d trades failed: %s", len(trades), e)
            return empty | {"note": "ошибка расчёта"}

    @staticmethod
    def alpha_state(live: dict) -> str:
        """'ok' – positive alpha estimate; 'none' – alpha not measurable (no BTC data yet, too
        few days); 'beta' – the market explains the result. Promotion to production needs 'ok'
        (slow to trust): profit fully explained by the market move is beta, which costs nothing."""
        a = (live or {}).get("alpha") or {}
        if a.get("alpha") is None:
            return "none"
        return "ok" if a["alpha"] > 0 else "beta"

    def evaluate(self, equity: float) -> None:
        lc = self.lc
        self.update_live(equity)
        if lc.demo_mode == "desks":
            return  # one frozen experiment (aitrader.desks): no promotion, retirement, queue or rotation
        strategies = {s["id"]: s for s in self.reg.strategies()}

        for s in [x for x in strategies.values() if x["stage"] in DEPLOYED]:
            live = s.get("live") or {}
            n, pf = live.get("trades", 0), live.get("profit_factor", 0.0)
            age = _days_since(s.get("stage_since"))
            pnl = live.get("pnl", 0.0)
            if s["stage"] == "exploration":
                if n >= lc.exploration_min_trades:
                    if pf >= 1.1 and pnl > 0:
                        self.reg.set_stage(s["id"], "incubation", f"exploration passed: {n} trades, PF {pf}")
                    else:
                        self.reg.set_stage(s["id"], "retired", f"exploration failed: {n} trades, PF {pf}")
                elif age > lc.exploration_max_days:
                    self.reg.set_stage(s["id"], "retired", f"exploration inconclusive after {age:.0f}d ({n} trades)")
            elif s["stage"] in ("incubation", "eligible"):
                passed = s["stage"] == "incubation" and n >= lc.incubation_min_trades \
                    and age >= lc.incubation_min_days and pf >= lc.promote_min_pf and pnl > 0 \
                    and live.get("max_drawdown", 1) <= lc.sleeve_max_dd
                alpha = self.alpha_state(live)
                if passed and alpha == "ok":
                    a = live["alpha"]
                    self.reg.set_stage(s["id"], "eligible", f"forward test passed: {n} trades, PF {pf}, "
                                       f"alpha over BTC {a.get('alpha_ann')}/yr (β {a.get('beta')})")
                elif n >= lc.incubation_min_trades and pf < lc.retire_max_pf:
                    self.reg.set_stage(s["id"], "retired", f"forward test failed: {n} trades, PF {pf}")
                elif passed and alpha == "none":
                    pass  # profitable and alpha not measurable yet (BTC data outage): wait, never retire for it
                elif s["stage"] == "incubation" and age > lc.incubation_max_days:
                    why = " – profitable, but the market (BTC beta) explains it: no alpha" if passed else ""
                    self.reg.set_stage(s["id"], "retired", f"incubation timed out ({n} trades, PF {pf}){why}")
            if s["stage"] in ("incubation", "eligible", "production") and self.diverges(s):
                self.reg.set_stage(s["id"], "retired", "live results diverge from out-of-sample expectation")
                continue
            if s["stage"] == "production":
                recent = self.reg.q("SELECT profit_abs FROM live_trades WHERE sleeve_id=? "
                                    "ORDER BY close_date DESC LIMIT ?", (s["id"], lc.production_window))
                if len(recent) >= lc.production_window:
                    import numpy as np

                    from aitrader.research.metrics import profit_factor
                    rpf = profit_factor(np.array([float(r["profit_abs"] or 0) for r in recent]))
                    if rpf < lc.production_retire_pf:
                        self.reg.set_stage(s["id"], "retired", f"rolling PF {rpf:.2f} over last {len(recent)} trades")
                        continue
                if live.get("max_drawdown", 0) > lc.sleeve_max_dd:
                    self.reg.set_stage(s["id"], "retired", f"sleeve drawdown {live['max_drawdown']:.1%}")

        self._promote()
        self._fill_slots()

    def diverges(self, s: dict, min_trades: int = 20) -> bool:
        """Live mean trade return significantly (2 SE) below the OOS expectation and negative."""
        import numpy as np
        oos_exp = (s.get("oos") or {}).get("expectancy")
        rows = self.reg.q("SELECT profit_ratio, profit_abs, stake_amount, leverage FROM live_trades WHERE sleeve_id=?",
                          (s["id"],))
        if oos_exp is None or oos_exp <= 0 or len(rows) < min_trades:
            return False
        from aitrader.realism import real_ratio
        r = np.array([real_ratio(x) for x in rows])
        se = r.std(ddof=1) / np.sqrt(len(r)) if len(r) > 1 else 0
        return bool(r.mean() < 0 and r.mean() < oos_exp - 2 * se)

    def risk_multiplier(self, s: dict, prior: int = 20) -> float:
        """Shift capital towards sleeves with proven live edge (shrunk towards PF=1)."""
        live = s.get("live") or {}
        n, pf = int(live.get("trades", 0)), float(live.get("profit_factor", 1.0) or 1.0)
        if n < 10:
            return 1.0
        shrunk = (n * min(pf, 3.0) + prior * 1.0) / (n + prior)
        return round(min(max(shrunk, 0.5), 1.5), 3)

    def _promote(self) -> None:
        lc = self.lc
        prod = self.reg.strategies(("production",))
        for cand in self.reg.strategies(("eligible",)):
            if len(prod) < lc.max_production:
                self.reg.set_stage(cand["id"], "production", "promoted: OOS + forward demo validation passed")
                prod.append(cand)
                continue
            weakest = min(prod, key=lambda x: x.get("score") or 0)
            if (cand.get("score") or 0) > 1.2 * (weakest.get("score") or 0):
                self.reg.set_stage(weakest["id"], "retired", f"replaced by stronger {cand['id']}")
                self.reg.set_stage(cand["id"], "production", f"promoted, replacing {weakest['id']}")
                prod = [p for p in prod if p["id"] != weakest["id"]] + [cand]

    def _fill_slots(self) -> None:
        lc = self.lc
        n_inc = len(self.reg.strategies(("incubation",)))
        for cand in sorted(self.reg.strategies(("validated",)), key=lambda c: self.evidence_rank(c), reverse=True):
            if n_inc >= lc.max_incubation:
                break
            if not self.tradable_tf(cand) or self._family_full(cand, proven=True):
                continue
            self.reg.set_stage(cand["id"], "incubation", "validated by research gates → forward test")
            n_inc += 1
        n_exp = len(self.reg.strategies(("exploration",)))
        # queue by evidence: forward-proven first, then autopilot, then research score – within each
        # frequency lane, so rare precise strategies and frequent active ones are tested side by side
        exploratory = sorted(self.reg.strategies(("exploratory",)), key=lambda c: self.evidence_rank(c), reverse=True)
        for cand in exploratory:
            if not self.tradable_tf(cand) or self._family_full(cand):
                continue
            lane = self.lane(cand)
            if n_exp >= lc.max_exploration and not self._displace_for(cand, lane):
                continue  # this lane is full of stronger or still-young sleeves; the other lane may still move
            self.reg.set_stage(cand["id"], "exploration", f"relaxed gates passed → tiny-risk live experiment ({lane} lane)")
            n_exp = len(self.reg.strategies(("exploration",)))
        # Always-on learning: keep the exploration lane busy with the best recent near-misses
        # (profitable out-of-sample but failed a strict gate) so live evidence keeps flowing.
        if n_exp < lc.max_exploration:
            for cand in self.near_misses(lc.max_exploration - n_exp):
                if self._family_full(cand):
                    continue
                self.reg.set_stage(cand["id"], "exploration",
                                   "always-on exploration: near-miss (positive OOS, failed a strict gate)")
                n_exp += 1
        self.ensure_activity()

    @staticmethod
    def strategy_tf(st: dict) -> str:
        return (st.get("oos") or {}).get("timeframe") or "1h"

    @staticmethod
    def tradable_tf(st: dict) -> bool:
        """One demo bot runs on 15m candles and also hosts strategies of higher timeframes
        (1h research, 2h–12h autopilot), each computed on its own candles and merged without
        look-ahead, so every research timeframe can trade."""
        return Lifecycle.strategy_tf(st) in BOT_TIMEFRAMES

    def _family_full(self, cand, cap: int | None = None, proven: bool = False) -> bool:
        """Diversification: at most `max_family_per_coin` sleeves of one family on the same coin;
        for unproven exploration also at most `max_family_sleeves` per family in total. Proven
        strategies of one family on *different* coins all trade (each proved itself on its own
        coin); their combined risk is handled by the proven budget and the side cap."""
        family = cand["family"] if isinstance(cand, dict) else cand
        cap = cap or self.lc.max_family_sleeves
        mine = [r for r in self.reg.strategies(DEPLOYED)
                if r["family"] == family and not str(r["id"]).startswith(("boot-", "rnd-"))]
        if not proven and sum(1 for r in mine if r["stage"] == "exploration") >= cap:
            return True
        if isinstance(cand, dict) and cand.get("pairs"):  # every one of its coins already taken by the family
            return all(sum(1 for r in mine if p in (r.get("pairs") or [])) >= self.lc.max_family_per_coin
                       for p in cand["pairs"])
        return False

    # ------------------------------------------------------------------ rotation by evidence
    @staticmethod
    def _near_miss(st: dict) -> bool:
        return any("near-miss" in str(h.get("reason", "")) for h in (st.get("history") or []))

    def evidence_rank(self, st: dict) -> tuple:
        """How much a strategy has shown, best first: 3 forward-proven on unseen data, 2 found by
        the autopilot (seven checks + decoys) or brought by the owner from his Strategy Lab,
        1 research candidate, 0 near-miss/placeholder."""
        o = st.get("oos") or {}
        fw = o.get("forward") or {}
        if str(st["id"]).startswith("fw-") or ((fw.get("trades") or 0) >= 20 and (fw.get("pf") or 0) >= 1.3):
            cls = 3
        elif self.autopilot(st) or o.get("owner"):
            cls = 2
        elif str(st["id"]).startswith(("boot-", "rnd-")) or self._near_miss(st):
            cls = 0
        else:
            cls = 1
        return (cls, float(st.get("score") or 0.0))

    ACTIVE_TF = ("15m", "1h")

    def lane(self, st: dict) -> str:
        """Frequency lane: `active` (15m/1h candles, frequent trades) or `precise` (2h–12h)."""
        return "active" if self.strategy_tf(st) in self.ACTIVE_TF else "precise"

    def lane_quota(self, lane: str) -> int:
        active = round(self.lc.max_exploration * self.lc.explore_active_share)
        return active if lane == "active" else self.lc.max_exploration - active

    def lane_room(self, lane: str, members: list[dict]) -> bool:
        """Does `lane` hold fewer sleeves than its share of the exploration lane?"""
        return sum(1 for r in members if self.lane(r) == lane) < self.lane_quota(lane)

    def _displace_for(self, cand: dict, lane: str | None = None) -> bool:
        """Rotation by evidence. A full exploration lane makes room for a stronger candidate by
        moving out a sleeve that holds its slot without evidence: a placeholder, a sleeve with
        < 3 trades after `rotate_idle_days`, or (for an autopilot candidate) an ordinary sleeve
        without a live edge. Sleeves that earned their place live (≥ 10 trades, PF ≥ 1.1) are
        never moved. A rotated research candidate goes back to the queue, it did not fail.

        Frequency lanes (2026-11-22): a candidate competes with sleeves of its own lane. A lane
        below its share may also take the slot of a sleeve from the other lane that is above its
        share and has not earned its place – so neither the rare precise strategies nor the
        frequent active ones can crowd the other out."""
        mine = self.evidence_rank(cand)
        members = self.reg.strategies(("exploration",))
        lane = lane or self.lane(cand)
        if self.lane_room(lane, members):
            other = "precise" if lane == "active" else "active"
            over = [r for r in members if self.lane(r) == other
                    and not (int((r.get("live") or {}).get("trades", 0) or 0) >= 10
                             and (r.get("live") or {}).get("profit_factor", 0) >= 1.1)]
            over_quota = sum(1 for r in members if self.lane(r) == other) > self.lane_quota(other)
            if over and over_quota:
                r = min(over, key=lambda x: (self.evidence_rank(x), -_days_since(x.get("stage_since"))))
                self.reg.set_stage(r["id"], "exploratory" if not self._near_miss(r) else "retired",
                                   f"rotated out: {other} lane above its share, slot given to {cand['id']} ({lane} lane)")
                return True
        victims = []
        for r in members:
            if self.lane(r) != lane:
                continue  # only sleeves of the candidate's own lane compete for its slot
            live = r.get("live") or {}
            n = int(live.get("trades", 0) or 0)
            if n >= 10 and live.get("profit_factor", 0) >= 1.1:
                continue  # earned its place with live evidence
            placeholder = str(r["id"]).startswith(("boot-", "rnd-"))
            age = _days_since(r.get("stage_since"))
            idle = age >= self.lc.rotate_idle_days and n < 3
            theirs = self.evidence_rank(r)
            autopilot_rule = mine[0] >= 2 and theirs[0] < 2 and n < 10
            outclassed = self.outclasses(mine, theirs) and n < 10  # best first: a clearly better candidate
            if not (placeholder or idle or autopilot_rule or outclassed):
                continue
            if not placeholder and theirs >= mine:
                continue  # only a stronger candidate may take the slot
            victims.append((0 if placeholder else 1 if idle else 2, theirs, n, -age, r))
        if not victims:
            return False
        victims.sort(key=lambda v: v[:4])  # placeholders, then sleeves that had their week and did not trade, then the weakest
        r = victims[0][4]
        n = int((r.get("live") or {}).get("trades", 0) or 0)
        why = f"rotated out: {n} trades in {_days_since(r.get('stage_since')):.0f} days, slot given to {cand['id']}"
        if str(r["id"]).startswith(("boot-", "rnd-")) or self._near_miss(r):
            self.reg.set_stage(r["id"], "retired", f"superseded by research candidate {cand['id']}" if not self._near_miss(r) else why)
        else:
            self.reg.set_stage(r["id"], "exploratory", why + " – back in the queue")
        return True

    @staticmethod
    def outclasses(mine: tuple, theirs: tuple) -> bool:
        """'Clearly better' with a margin, so slots do not flip back and forth on noise: a higher
        evidence class, or the same class with a research score ≥ 1.5× and ≥ 0.2 higher."""
        if mine[0] != theirs[0]:
            return mine[0] > theirs[0]
        return mine[1] >= max(1.5 * theirs[1], theirs[1] + 0.2)

    @staticmethod
    def autopilot(st: dict) -> bool:
        return bool((st.get("oos") or {}).get("autopilot"))

    def near_misses(self, k: int, days: int = 30) -> list[dict]:
        cutoff = iso(utcnow() - timedelta(days=days))
        out = []
        for r in self.reg.q("SELECT * FROM strategies WHERE stage='rejected' AND created >= ? "
                            "ORDER BY created DESC LIMIT 200", (cutoff,)):
            o = r.get("oos") or {}
            if r.get("pairs") and self.tradable_tf(r) and o.get("trades", 0) >= 15 and o.get("total_return", 0) > 0 \
                    and o.get("profit_factor", 0) >= 1.05 and o.get("sharpe", 0) >= 0.3 \
                    and not str(r["id"]).startswith("rnd-"):
                out.append(r)
        out.sort(key=lambda r: -(r["oos"].get("sharpe", 0)))
        return out[:k]

    def ensure_activity(self) -> None:
        """If nothing at all is trading, launch random-variant explorers on liquid pairs so the
        system keeps generating live evidence instead of going idle."""
        if self.reg.strategies(DEPLOYED):
            return
        import random
        uni = (self.reg.kv_get("universe") or {}).get("pairs") or BOOT_PAIRS
        rng = random.Random()
        for _ in range(2):
            fam = rng.choice(list(FAMILIES.values()))
            params = fam.perturb(fam.defaults(), 0.25, rng)
            pairs = rng.sample(uni, k=min(3, len(uni)))
            sid = f"rnd-{fam.name[:5]}-{rng.randrange(16**6):06x}"
            now = iso()
            self.reg.upsert("strategies", {
                "id": sid, "experiment_id": "", "family": fam.name, "params": params, "pairs": pairs,
                "sides": ["long", "short"], "stage": "exploration", "score": 0.0,
                "oos": {"variant": fam.variant(params)}, "gates": {}, "live": {}, "created": now,
                "updated": now, "stage_since": now,
                "history": [{"ts": now, "to": "exploration", "reason": "random explorer (nothing else trading)"}],
                "note": "Random variant at exploration risk – keeps live learning active",
            })
            self.reg.event("lifecycle", f"{sid}: random explorer launched ({fam.variant(params)}) on {pairs}")

    # ------------------------------------------------------------------ manifest
    def portfolio_scale(self, target_daily_vol: float = 0.015, days: int = 20) -> float:
        """Volatility targeting: if the account's realised daily volatility exceeds the
        target, every sleeve's risk is scaled down proportionally (never up, floor 0.5)."""
        import numpy as np
        rows = self.reg.q("SELECT ts, equity FROM equity ORDER BY ts DESC LIMIT ?", (days * 144 + 1,))
        if len(rows) < 3 * 144:
            return 1.0
        daily = {}
        for r in rows:  # last snapshot per day
            daily.setdefault(r["ts"][:10], float(r["equity"]))
        eq = np.array([v for _, v in sorted(daily.items())])
        if len(eq) < 4 or (eq <= 0).any():
            return 1.0
        vol = float(np.std(np.diff(np.log(eq)), ddof=1))
        scale = 1.0 if vol <= target_daily_vol else max(0.5, target_daily_vol / vol)
        self.reg.kv_set("risk_scale", {"scale": round(scale, 3), "daily_vol": round(vol, 5), "ts": iso()})
        return scale

    def proven_scale(self, rows: list[dict], concurrency: float = 0.5) -> float:
        """All proven strategies hunt for entries at the same time, each on its own coins. Their
        per-trade risk is scaled so that, with half of their coins in a trade at once, the open
        risk stays within `proven_risk_budget` – no strategy is shut out because others entered
        first. With a handful of proven sleeves this is 1.0 (nothing changes); it only shrinks
        sizes when many strategies have proven themselves."""
        proven = [r for r in rows if r["stage"] in ("production", "incubation", "eligible")]
        potential = sum(self.risk_for(r["stage"]) * self.risk_multiplier(r)
                        * min(len(r.get("pairs") or []), self.lc.max_pairs_per_sleeve) for r in proven)
        if potential <= 0:
            return 1.0
        k = min(1.0, self.lc.proven_risk_budget / (concurrency * potential))
        if proven:
            self.reg.kv_set("proven_scale", {"scale": round(k, 3), "sleeves": len(proven),
                                             "potential_risk": round(potential, 4), "ts": iso()})
        return k

    def correlation_penalty(self, ids: list[str], max_corr: float = 0.7, min_days: int = 20) -> dict[str, float]:
        """Two live sleeves whose daily P&L moves together are one bet: halve the weaker."""
        import pandas as pd
        series = {}
        for sid in ids:
            rows = self.reg.q("SELECT close_date, profit_abs FROM live_trades WHERE sleeve_id=?", (sid,))
            if len(rows) >= 10:
                s = pd.Series([float(r["profit_abs"] or 0) for r in rows],
                              index=pd.to_datetime([r["close_date"] for r in rows], utc=True, errors="coerce"))
                series[sid] = s[s.index.notna()].resample("1D").sum()
        out: dict[str, float] = {}
        if len(series) < 2:
            return out
        df = pd.DataFrame(series).fillna(0.0)
        if len(df) < min_days:
            return out
        corr = df.corr()
        score = {r["id"]: float(r.get("score") or 0) for r in self.reg.strategies(DEPLOYED)}
        cols = list(corr.columns)
        for i, a in enumerate(cols):
            for b in cols[i + 1:]:
                if corr.loc[a, b] > max_corr:
                    weaker = a if score.get(a, 0) < score.get(b, 0) else b
                    out[weaker] = 0.5
        return out

    def build_manifest(self, open_trades: list[dict], excluded: set[str], paused: bool) -> Manifest:
        scale = self.portfolio_scale()
        roster = None
        if self.lc.demo_mode == "desks":
            if self.lc.demo_passed_only:
                approved = demo_approvals.snapshot(self.s.config_dir)
                roster = adaptive.book(approved, read_json(self.s.config_dir / "trade.json", {}))
                if "adaptive" in approved and roster is None:
                    raise ValueError("Invalid adaptive Demo approvals")
            if roster:
                blocked = excluded | {t.get("pair") for t in open_trades if t.get("pair")}
                health = self.reg.kv_get("health") or {}
                versions = adaptive.resolve(self.reg, roster, self.s.manifest_path,
                                            paused=paused or not health or bool(health.get("no_exchange_stop")),
                                            blocked=blocked)
                sleeves = self.passed_desk_sleeves(excluded, scale, versions)
            else:
                sleeves = self.desk_sleeves(excluded, scale)
            if not self.lc.demo_passed_only:
                sleeves += self.tradfi_sleeves(excluded, scale)
        else:
            sleeves = self.lane_sleeves(excluded, scale)
            sleeves += self.tradfi_sleeves(excluded, scale)
            if self.lc.demo_passed_only:
                ok = self.passed_all_checks()
                sleeves = [x for x in sleeves if x.id in ok or (x.id in OWNER_DEMO and x.pairs == [OWNER_DEMO[x.id][0]])]
        # retired sleeves that still hold positions keep managing them (no new entries)
        live_ids = {s.id for s in sleeves}
        tf_cfg = self.reg.kv_get("tradfi_cfg") or {}
        core_cfg = self.reg.kv_get("core") or {}
        for t in open_trades:
            tag = t.get("enter_tag")
            if tag and tag not in live_ids and tag in tf_cfg:  # TradFi lane off or instrument gone: manage to the end
                c = tf_cfg[tag]
                sleeves.append(Sleeve(id=tag, family=c["family"], params=c["params"], pairs=[], stage="closing",
                                      risk=0.0, leverage=self.lc.leverage, sides=c.get("sides") or ["long", "short"],
                                      timeframe=c.get("timeframe") or "4h", note="tradfi"))
                live_ids.add(tag)
                continue
            if tag and tag not in live_ids and tag in core_cfg:  # the demo core is off: its trades end on its own rules
                c = core_cfg[tag]
                sleeves.append(Sleeve(id=tag, family=c["family"], params=c["params"], pairs=[], stage="closing",
                                      risk=0.0, leverage=self.lc.leverage, sides=c.get("sides") or ["long", "short"],
                                      timeframe=c.get("timeframe") or "4h", note="core"))
                live_ids.add(tag)
                continue
            if tag and tag not in live_ids:
                r = self.reg.one("SELECT * FROM strategies WHERE id=?", (tag,))
                if r:
                    sleeves.append(Sleeve(id=r["id"], family=r["family"], params=r["params"],
                                          pairs=[], stage="closing", risk=0.0, leverage=self.lc.leverage,
                                          sides=r.get("sides") or ["long", "short"], timeframe=self.strategy_tf(r)))
                    live_ids.add(tag)
        return Manifest(sleeves=sleeves, entries_paused=paused,
                        capital_slots=roster.capital_slots if roster else None)

    # ------------------------------------------------------------------ coin desks (owner, 2026-11-23)
    DESK_POOL = ("validated", "exploratory", "exploration", "incubation", "eligible", "production")

    def universe_evidence(self) -> dict[str, list[D.Option]]:
        """Epoch 2: the universe screen's accepted configurations per coin (`research/universe.py`),
        each with its stability × return (`desk_score`). Money figures as in the owner's Strategy Lab:
        USDT on 10 000 of capital at 1x over the ~3 years the configuration was found on."""
        out: dict[str, list[D.Option]] = {}
        for pair, xs in ((self.reg.kv_get("universe_screen") or {}).get("coins") or {}).items():
            if tradfi.is_tradfi(pair):
                continue
            for c in xs or []:
                a = c.get("A") or {}
                if not c.get("id") or c.get("timeframe") not in BOT_TIMEFRAMES:
                    continue
                out.setdefault(pair, []).append(D.Option(
                    strategy=c["id"], family=c.get("family") or "", timeframe=c["timeframe"],
                    pnl=float(a.get("net") or 0.0) * 100.0, trades=int(a.get("trades") or 0),
                    days=float(a.get("years") or 0.0) * 365.25 or 365.0, dd=float(a.get("dd") or 0.0) / 100.0,
                    rank=(2, float(c.get("desk_score") or 0.0)), fixed_score=float(c.get("desk_score") or 0.0), meta=c))
        return out

    def ensure_universe_strategy(self, c: dict) -> dict:
        """A universe configuration becomes a strategy row when it trades (or the owner picks it):
        the engine's rule with exactly its exits (`screen.to_params`, exit_mode 1)."""
        r = self.reg.one("SELECT * FROM strategies WHERE id=?", (c["id"],))
        if r:
            return r
        from aitrader.research import screen
        params = screen.to_params(c)
        if params is None:
            raise ValueError(f"{c.get('id')}: no twin family for {c.get('strategy')}")
        a, now = c.get("A") or {}, iso()
        note = (f"universe screen {c.get('name')} {c.get('timeframe')} on {D.coin_name(c['pair'])}: "
                f"{c.get('cagr')} %/yr, DD {a.get('dd')} %, R² {c.get('r2')} (seven checks + decoys)")
        if c.get("admission") == "owner_demo_experiment":
            note = "Owner-authorized Bybit Demo experiment; research exam failed"
        self.reg.upsert("strategies", {
            "id": c["id"], "experiment_id": "", "family": c["family"], "params": params, "pairs": [c["pair"]],
            "sides": ["long", "short"], "stage": "exploratory", "score": float(c.get("desk_score") or 0.0),
            "oos": {"timeframe": c["timeframe"], "autopilot": True, "universe": True, "variant": c["family"],
                    "trades": a.get("trades"), "profit_factor": a.get("pf"), "sharpe": a.get("sharpe"),
                    "max_drawdown": (float(a.get("dd") or 0) / 100.0), "win_rate": a.get("win"),
                    "engine": {k: c.get(k) for k in ("name", "strategy", "params", "exits", "A", "B", "r2", "robust",
                                                     "wf", "mc", "p", "luck_share", "cagr", "calmar", "desk_score")}},
            "gates": {}, "live": {}, "created": now, "updated": now, "stage_since": now,
            "history": [{"ts": now, "to": "exploratory", "reason": note}], "note": note})
        return self.reg.one("SELECT * FROM strategies WHERE id=?", (c["id"],))

    DESK_RULE = "best-profitable-of-all"  # 29.11 (owner): every profitable seven-check configuration, else walk-forward

    def _ensure_universe_desks(self, excluded: set[str]) -> dict:
        """Epoch 2 (owner, 29.11.2026): every coin the universe screen accepted a strategy on, each
        with its single best one by stability × return; frozen per epoch, open coins filled by later
        screens. Until the first screen arrives the previous experiment keeps its desks."""
        lc = self.lc
        st = self.reg.kv_get("desks") or {}
        uni = self.reg.kv_get("universe_screen") or {}
        if st.get("epoch") != lc.desk_epoch:
            if uni.get("ts") is None:
                if st.get("waiting_universe") != lc.desk_epoch:
                    st["waiting_universe"] = lc.desk_epoch
                    self.reg.kv_set("desks", st)
                    self.reg.event("lifecycle", f"coin desks: experiment {lc.desk_epoch} (every Bybit coin, best strategy "
                                   "by stability × return) starts with the first universe screen; until then the "
                                   f"desks of experiment {st.get('epoch')} keep trading")
                return st
            st = {"epoch": lc.desk_epoch, "created": iso(), "coins": {}, "cuts": None, "tried": None, "source": "universe"}
        coins = st.get("coins") or {}
        n = lc.desk_coins or lc.max_whitelist
        tried = f"{uni.get('ts')}|{self.DESK_RULE}"  # a new screen or a new selection rule fills open coins
        if st.get("tried") == tried or len(coins) >= n:
            return st
        evidence = self.desk_evidence()
        by_id = {o.strategy: o for xs in evidence.values() for o in xs}
        new = D.assign_best(evidence, n, frozen=coins, excluded=set(excluded))
        added = []
        for p in [p for p in new if p not in coins]:
            try:
                meta = by_id[new[p]["strategy"]].meta
                row = self.ensure_universe_strategy(meta) if meta else \
                    self.reg.one("SELECT * FROM strategies WHERE id=?", (new[p]["strategy"],))
                if not row:
                    raise KeyError(new[p]["strategy"])
            except (KeyError, ValueError) as e:
                log.warning("desk %s: %s", p, e)
                new.pop(p, None)
                continue
            new[p].update(params=row.get("params") or {}, sides=row.get("sides") or ["long", "short"],
                          assigned=iso(), stage_at_assignment=row.get("stage"))
            added.append(p)
        st.update(coins=new, tried=tried, updated=iso())
        self.reg.kv_set("desks", st)
        if added:
            sm = D.summary(new)
            top = ", ".join(f"{D.coin_name(p)}:{new[p]['family']} {new[p]['timeframe']} ({new[p]['score']})" for p in added[:12])
            log.info("DESKS epoch %s (universe): %d coins + %d new – %s%s", lc.desk_epoch, sm["coins"], len(added), top,
                     " …" if len(added) > 12 else "")
            self.reg.event("lifecycle", f"coin desks (experiment {lc.desk_epoch}, every Bybit coin): {len(added)} coins assigned, "
                           f"{sm['coins']} in total – on each coin its best strategy by stability × return", data={"desks": sm})
            self.sync_desk_stages(new)
        return st

    def desk_evidence(self) -> dict[str, list[D.Option]]:
        """Each tested strategy's out-of-sample record per coin (walk-forward `pair_stats`).
        Only strategies that passed the research tests: no near-misses, placeholders or random explorers.
        Epoch 2: the universe screen (`universe_evidence`); a coin it found nothing on keeps the
        tested strategies of the walk-forward record (owner, 29.11: every asset its best strategy if
        it is profitable)."""
        if self.lc.desk_source == "universe":
            uni = self.universe_evidence()
            for pair, xs in self.walkforward_evidence().items():
                if pair not in uni:
                    uni[pair] = xs
            return uni
        return self.walkforward_evidence()

    def walkforward_evidence(self) -> dict[str, list[D.Option]]:
        out: dict[str, list[D.Option]] = {}
        marks = ",".join("?" * len(self.DESK_POOL))
        for r in self.reg.q(f"SELECT * FROM strategies WHERE stage IN ({marks})", self.DESK_POOL):
            if not r.get("experiment_id") or not self.tradable_tf(r) or self._near_miss(r) \
                    or str(r["id"]).startswith(("boot-", "rnd-", "core-")):
                continue
            e = self.reg.one("SELECT result FROM experiments WHERE id=?", (r["experiment_id"],))
            res = (e or {}).get("result")
            if not isinstance(res, dict) or not isinstance(res.get("pair_stats"), dict):
                continue
            o = res.get("oos") or {}
            days = float(o.get("n_days") or o.get("days") or 0) or 360.0
            tf, rank = self.strategy_tf(r), self.evidence_rank(r)
            dd = float(o.get("max_drawdown") or (r.get("oos") or {}).get("max_drawdown") or 0.0)
            for pair, v in res["pair_stats"].items():
                if tradfi.is_tradfi(pair) or not isinstance(v, dict):
                    continue
                out.setdefault(pair, []).append(D.Option(
                    strategy=r["id"], family=r["family"], timeframe=tf, pnl=float(v.get("pnl") or 0.0),
                    trades=int(v.get("trades") or 0), days=days, dd=dd, rank=rank))
        return out

    def ensure_desks(self, excluded: set[str]) -> dict:
        """The frozen desk assignment; made once per `desk_epoch`. Open coins are filled when a new
        lab import may bring a qualifying strategy – desks already set are never changed."""
        lc = self.lc
        if lc.desk_source == "universe":
            return self._ensure_universe_desks(excluded)
        st = self.reg.kv_get("desks") or {}
        lab_ts = (self.reg.kv_get("lab") or {}).get("last_import") or "none"
        if st.get("epoch") != lc.desk_epoch:
            st = {"epoch": lc.desk_epoch, "created": iso(), "coins": {}, "cuts": None, "tried": None}
        coins = st.get("coins") or {}
        if len(coins) >= lc.desk_coins or st.get("tried") == lab_ts:
            self._fill_proven_coins(st)
            return st
        evidence = self.desk_evidence()
        universe = list((self.reg.kv_get("universe") or {}).get("pairs") or [])
        cuts = tuple(st["cuts"]) if st.get("cuts") else None
        new, cuts = D.assign(evidence, universe, lc.desk_coins, frozen=coins, cuts=cuts, excluded=set(excluded))
        added = [p for p in new if p not in coins]
        for p in added:  # freeze the strategy as it is now: later research changes never move a desk
            r = self.reg.one("SELECT * FROM strategies WHERE id=?", (new[p]["strategy"],)) or {}
            new[p].update(params=r.get("params") or {}, sides=r.get("sides") or ["long", "short"],
                          assigned=iso(), stage_at_assignment=r.get("stage"))
        st.update(coins=new, cuts=list(cuts), tried=lab_ts, updated=iso())
        self._fill_proven_coins(st, evidence, save=False)
        self.reg.kv_set("desks", st)
        if added:
            line = ", ".join(f"{D.coin_name(p)}:{new[p]['strategy']}({new[p]['family']} {new[p]['timeframe']}, "
                             f"{new[p]['bucket']} ~{new[p]['per_month']}/mo)" for p in added)
            sm = D.summary(new)
            log.info("DESKS epoch %s: %d coins (active %d, medium %d, rare %d) + %s", lc.desk_epoch, sm["coins"],
                     sm["active"], sm["medium"], sm["rare"], line)
            self.reg.event("lifecycle", f"coin desks (experiment {lc.desk_epoch}): {len(added)} coins assigned, "
                           f"{sm['coins']} of {lc.desk_coins} in total – {line}", data={"desks": sm})
            self.sync_desk_stages(new)
        return st

    def _fill_proven_coins(self, st: dict, evidence: dict | None = None, save: bool = True) -> None:
        """Every desk strategy also trades the other coins where it proved itself on history
        (owner, 23.11: "a strategy makes far more than one trade a month" – that is across its
        coins): each qualifying coin with its score there, frozen with the desk."""
        todo = [x for d in (st.get("coins") or {}).values() for x in D.picks(d) if "coin_scores" not in x]
        if not todo:
            return
        evidence = evidence if evidence is not None else self.desk_evidence()
        proven: dict[str, dict[str, float]] = {}
        for pair, xs in evidence.items():
            for o in xs:
                if o.qualifies():
                    proven.setdefault(o.strategy, {})[pair] = round(o.score, 2)
        for x in todo:
            x["coin_scores"] = proven.get(x["strategy"], {})
        if save:
            self.reg.kv_set("desks", st)

    def flatten_for_experiment(self, ft, open_trades: list[dict]) -> list[str]:
        """A desk experiment starts flat (owner, 23.11: "the previous stage was a failure, everything
        starts anew"): once per desk epoch every open trade that is not a current desk's own
        (strategy, coin) is closed at market. TradFi lane positions and execution tests are left
        alone. If a close fails, it is tried again on the next cycle."""
        st = self.reg.kv_get("desks") or {}
        epoch = st.get("epoch")
        if self.lc.demo_mode != "desks" or not st.get("coins") or self.reg.kv_get("desk_flat_epoch") == epoch:
            return []
        if not self.lc.desk_start_flat and epoch != 1:
            return []  # epoch 2+: open trades end on their own strategy's rules (owner, 23.11: strictly by strategy)
        mine = {(x["strategy"], p) for p, d in st["coins"].items() for x in D.picks(d)}
        lane = self.reg.kv_get("tradfi_cfg") or {}
        closed, failed = [], []
        for t in open_trades or []:
            tag, pair = t.get("enter_tag") or "", t.get("pair") or ""
            if (tag, pair) in mine or tag in lane or tag.startswith("exec-test") or tradfi.is_tradfi(pair):
                continue
            try:
                ft.forceexit(int(t["trade_id"]))
                closed.append(f"{D.coin_name(pair)} {'short' if t.get('is_short') else 'long'} ({tag or 'no tag'})")
            except Exception as e:  # noqa: BLE001 – try again next cycle
                failed.append(pair)
                log.warning("closing %s (trade %s) for the new desk experiment failed: %s", pair, t.get("trade_id"), e)
        if closed:
            self.reg.event("lifecycle", f"desk experiment {epoch} starts flat: closed at market {', '.join(closed)}",
                           "warning", data={"closed": closed})
            log.info("DESKS epoch %s starts flat: closed %s", epoch, ", ".join(closed))
        if not failed:
            self.reg.kv_set("desk_flat_epoch", epoch)
        return closed

    RESTART = "2026-12-01-mnt"  # owner 01.12.2026: «Закрой все демо сделки и позиции, обнови историю, начинаем всё заново … Первый подопытный mnt»

    def start_over(self, ft, open_trades: list[dict]) -> list[str]:
        """Once per `RESTART`: every open trade of the bot is closed at market (the TradFi lane and the desks' own
        trades included; positions of other projects on the account are not the bot's and stay), then the system's
        record starts again at that moment (`perf.since`, kv `system_since`). Failed closes are retried next cycle."""
        if self.reg.kv_get("restart_done") == self.RESTART:
            return []
        closed, failed = [], []
        for t in open_trades or []:
            tag, pair = t.get("enter_tag") or "", t.get("pair") or ""
            if tag.startswith("exec-test"):
                continue
            try:
                ft.forceexit(int(t["trade_id"]))
                closed.append(f"{D.coin_name(pair)} {'short' if t.get('is_short') else 'long'} ({tag or 'no tag'})")
            except Exception as e:  # noqa: BLE001 – try again next cycle
                failed.append(pair)
                log.warning("start over: closing %s (trade %s) failed: %s", pair, t.get("trade_id"), e)
        if closed:
            self.reg.event("lifecycle", f"start over (owner 01.12): closed at market {', '.join(closed)}", "warning",
                           data={"closed": closed})
            log.info("START OVER: closed %s", ", ".join(closed))
        if not failed:
            self.reg.kv_set("system_since", iso())
            self.reg.kv_set("restart_done", self.RESTART)
            self.reg.event("lifecycle", "start over (owner 01.12): the system's record starts now; demo opens trades "
                           "only for the strategies that passed every check", data={"restart": self.RESTART})
        return closed

    def sync_desk_stages(self, coins: dict) -> None:
        """Stages say what trades: the desk strategies are `exploration` (0.1 % risk), every other
        strategy that was trading goes back to the research shelf."""
        mine = {x["strategy"]: p for p, d in coins.items() for x in D.picks(d)}
        for r in self.reg.strategies(DEPLOYED):
            if r["id"] not in mine:
                back = "validated" if r["stage"] in ("incubation", "eligible", "production") else "exploratory"
                self.reg.set_stage(r["id"], back, "demo switched to coin desks (one strategy per coin, owner 23.11)")
        for sid, pair in mine.items():
            r = self.reg.one("SELECT stage FROM strategies WHERE id=?", (sid,))
            if r and r["stage"] in ("validated", "exploratory"):
                self.reg.set_stage(sid, "exploration", f"coin desk {D.coin_name(pair)}: the best tested strategy on this coin")

    def passed_all_checks(self) -> set[str]:
        """Strategies (universe configuration ids) that passed every check of the latest universe screen, the luck
        check against shuffled history included (`beats_luck`) – what «Монеты» marks «✓ прошла»."""
        coins = (self.reg.kv_get("universe_screen") or {}).get("coins") or {}
        return {c["id"] for xs in coins.values() for c in xs or [] if isinstance(c, dict) and c.get("id") and c.get("beats_luck")}

    def passed_desk_sleeves(self, excluded: set[str], scale: float,
                            versions: dict[str, dict] | None = None) -> list[Sleeve]:
        """Open Demo entries only for the deployed approvals and explicit owner assignments."""
        from aitrader.research import screen

        doc = demo_approvals.snapshot(self.s.config_dir)
        approved, uni = doc.get("approved"), doc.get("coins") or {}
        if not isinstance(approved, dict):
            raise ValueError("Missing or invalid config/demo-approvals.json")
        candidates = []
        experimental = doc.get("experimental") or {}
        exp_approved = experimental.get("approved") or {}
        demo_config = read_json(self.s.config_dir / "trade.json", {})
        from aitrader.families.atlas import NAME as ATLAS_NAME
        from aitrader.families.demo14 import NAME as DEMO14_NAME
        from aitrader.families.demo14 import to_params as exact_demo14_params
        from aitrader.families.demo_year import NAME as DEMO_YEAR_NAME

        for pair, sid in approved.items():
            c = next((r for r in uni.get(pair) or [] if isinstance(r, dict) and r.get("id") == sid), None)
            # Only the immutable owner-authorized Demo recipes have a separate route.
            is_experiment = (
                c is not None and c.get("family") == DEMO14_NAME
                and c.get("admission") == "owner_demo_experiment"
                and c.get("research_status") == "failed" and c.get("beats_luck") is False
                and experimental.get("status") == "failed_research_exam"
                and bool(experimental.get("owner_decision")) and exp_approved.get(pair) == sid
                and demo_config.get("exchange", {}).get("demo_trading") is True
                and exact_demo14_params(c) is not None
            )
            year_experiment = c is not None and (demo_approvals.year_experiment(c, doc, demo_config)
                                                 or demo_approvals.atlas_experiment(c, doc, demo_config))
            green = (c is not None and c.get("beats_luck") is True
                     and c.get("family") not in {DEMO14_NAME, DEMO_YEAR_NAME, ATLAS_NAME})
            if (c is None or c.get("pair") != pair or not (green or is_experiment or year_experiment)
                    or c.get("timeframe") not in BOT_TIMEFRAMES):
                raise ValueError(f"Invalid approval for {pair}: {sid}")
            if pair in excluded or tradfi.is_tradfi(pair) or not pair.endswith("/USDT:USDT"):
                continue
            candidates.append((pair, versions.get(pair, c) if versions is not None else c))
        candidates.sort(key=lambda pc: (-float(pc[1].get("desk_score") or 0), pc[0], pc[1]["id"]))
        by: dict[str, Sleeve] = {}
        active: dict[str, dict] = {}

        def admit(pair: str, row: dict, timeframe: str, note: str) -> None:
            sid = row["id"]
            by[sid] = Sleeve(id=sid, family=row["family"], params=row["params"], pairs=[pair], lead=[pair],
                             stage="exploration", risk=round(self.risk_for("exploration") * scale, 6),
                             leverage=self.lc.leverage, sides=row.get("sides") or ["long", "short"],
                             score=float(row.get("score") or 0), timeframe=timeframe, note=note)
            active[pair] = {"picks": [{"strategy": sid}]}

        # Explicit allocations approved by the owner are independent of the lab's green exam.
        for sid, (pair, timeframe, method) in OWNER_DEMO.items():
            if (versions is not None or sid not in OWNER_DEMO_ENTRIES or pair in excluded
                    or len(active) >= self.lc.max_whitelist):
                continue
            manual = self.reg.one("SELECT * FROM strategies WHERE id=? AND stage != 'retired'", (sid,))
            if (manual and manual["family"] == "external_frozen" and manual["pairs"] == [pair]
                    and self.strategy_tf(manual) == timeframe):
                admit(pair, manual, timeframe, f"owner demo: {method}")

        for pair, c in candidates:
            sid = c["id"]
            if sid in by or pair in active or len(active) >= self.lc.max_whitelist:
                continue
            try:
                params = screen.to_params(c)
                if params is None:
                    raise ValueError("no supported twin")
                r = self.ensure_universe_strategy(c)
                if (r["family"] != c["family"] or r.get("params") != params
                        or r.get("pairs") != [pair] or self.strategy_tf(r) != c["timeframe"]):
                    raise ValueError("frozen strategy identity does not match the approved configuration")
            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(f"Invalid approved Demo strategy {sid}: {e}") from e
            note = (f"owner demo experiment (exam failed): {D.coin_name(pair)}"
                    if c.get("admission") == "owner_demo_experiment" else f"approved exam: {D.coin_name(pair)}")
            admit(pair, {**r, "score": c.get("desk_score")}, c["timeframe"], note)
        self.sync_desk_stages(active)
        return list(by.values())

    def focus(self) -> set[str] | None:
        """Owner, 30.11.2026: new entries only on the flow lab's top-100 (+ the champions' coins); None = no limit."""
        if not self.lc.focus_top:
            return None
        try:
            from aitrader import flowlab
            return flowlab.focus_pairs(self.reg)
        except Exception:  # noqa: BLE001 – a broken list never stops the book
            return None

    def desk_sleeves(self, excluded: set[str], scale: float = 1.0) -> list[Sleeve]:
        """One sleeve per strategy. It goes first on its own coin desk(s) (`lead`) and, with
        `desk_all_coins`, also trades every other coin where it proved itself on history, as a
        guest: at most `desk_max_per_coin` strategies per coin (the desk owner and the guests
        with the best score there), the whitelist capped at `max_whitelist` coins. The first
        signal takes a free coin; per (strategy, coin) the statistics stay separate."""
        lc = self.lc
        st = self.ensure_desks(excluded)
        if lc.demo_passed_only:
            return self.passed_desk_sleeves(excluded, scale)
        by: dict[str, Sleeve] = {}
        picks: dict[str, dict] = {}
        focus = self.focus()
        for pair, d in (st.get("coins") or {}).items():
            if pair in excluded or (focus is not None and pair not in focus):
                continue  # e.g. a delisting or outside the top-100: no new entries, the open trade keeps its exits
            for x in D.picks(d):
                picks.setdefault(x["strategy"], x)
                sl = by.get(x["strategy"])
                if sl is None:
                    by[x["strategy"]] = Sleeve(
                        id=x["strategy"], family=x["family"], params=x.get("params") or {}, pairs=[pair], lead=[pair],
                        stage="exploration", risk=round(self.risk_for("exploration") * scale, 6),
                        leverage=lc.leverage, sides=x.get("sides") or ["long", "short"], score=1.0,
                        timeframe=x.get("timeframe") or "",
                        note=f"desk {D.coin_name(pair)}: {x.get('bucket')}, ~{x.get('per_month')} trades/month")
                elif pair not in sl.pairs:
                    sl.pairs.append(pair)
                    sl.lead.append(pair)
        if lc.desk_all_coins:
            per_coin: dict[str, int] = {}
            for sl in by.values():
                for p in sl.pairs:
                    per_coin[p] = per_coin.get(p, 0) + 1
            union = set(per_coin)
            guests = sorted(((score, sid, p) for sid, x in picks.items() for p, score in (x.get("coin_scores") or {}).items()
                             if p not in by[sid].pairs and p not in excluded and not tradfi.is_tradfi(p)
                             and (focus is None or p in focus)), reverse=True)
            for _score, sid, p in guests:
                if per_coin.get(p, 0) >= lc.desk_max_per_coin:
                    continue
                if p not in union and len(union) >= lc.max_whitelist:
                    continue
                by[sid].pairs.append(p)
                per_coin[p] = per_coin.get(p, 0) + 1
                union.add(p)
        return list(by.values())

    def desk_options(self, pair: str) -> list[dict]:
        """The coin's list of best tested strategies (owner's choice in the control room), best first."""
        st = self.reg.kv_get("desks") or {}
        cuts = tuple(st.get("cuts") or ()) or None
        opts = [o for o in self.desk_evidence().get(pair, []) if o.qualifies()]
        if cuts is None:
            cuts = D.bucket_cuts(opts)
        opts.sort(key=lambda o: (-o.score, tuple(-x for x in o.rank)))
        return [{"strategy": o.strategy, "family": o.family, "timeframe": o.timeframe, "bucket": D.bucket(o.per_month, cuts),
                 "per_month": round(o.per_month, 2), "pnl_month": round(o.pnl_month, 2), "max_dd": round(o.dd, 4),
                 "score": round(o.score, 2), "oos_trades": o.trades, "oos_days": round(o.days)} for o in opts]

    def set_desk(self, pair: str, strategy_ids: list[str]) -> dict:
        """The owner's choice for one coin: any strategies from its list of best (none = the coin
        stops taking entries). Kept until he changes it; automatic filling never overrides it."""
        options = {o["strategy"]: o for o in self.desk_options(pair)}
        unknown = [s for s in strategy_ids if s not in options]
        if unknown:
            raise ValueError(f"not in the list of best strategies for {pair}: {', '.join(unknown)}")
        if self.lc.desk_source == "universe":  # the owner may pick any of the coin's accepted configurations
            metas = {o.strategy: o.meta for o in self.universe_evidence().get(pair, [])}
            for sid in strategy_ids:
                if metas.get(sid):
                    self.ensure_universe_strategy(metas[sid])
        st = self.reg.kv_get("desks") or {"epoch": self.lc.desk_epoch, "created": iso(), "coins": {}, "cuts": None}
        coins = st.setdefault("coins", {})
        chosen = []
        for sid in dict.fromkeys(strategy_ids):
            r = self.reg.one("SELECT params, sides FROM strategies WHERE id=?", (sid,)) or {}
            chosen.append({**options[sid], "pair": pair, "params": r.get("params") or {},
                           "sides": r.get("sides") or ["long", "short"], "assigned": iso(), "manual": True})
        old = [x["strategy"] for x in D.picks(coins.get(pair) or {})]
        coins[pair] = {"pair": pair, "picks": chosen, "manual": True, "updated": iso()}
        st["updated"] = iso()
        self.reg.kv_set("desks", st)
        names = ", ".join(x["strategy"] for x in chosen) or "none – no new entries"
        self.reg.event("lifecycle", f"coin desk {D.coin_name(pair)} set by the owner: {names} (was: {', '.join(old) or 'none'})",
                       data={"desk": pair, "strategies": [x["strategy"] for x in chosen]})
        self.sync_desk_stages(coins)
        return coins[pair]

    def lane_sleeves(self, excluded: set[str], scale: float) -> list[Sleeve]:
        """The exploration lanes (until 23.11): queue, rotation, up to 4 strategies per coin."""
        rows = self.reg.strategies(DEPLOYED)
        pscale = self.proven_scale(rows)
        penalty = self.correlation_penalty([r["id"] for r in rows if r["stage"] in ("production", "incubation", "eligible")])
        # within a stage the strongest evidence gets its coins first (forward-proven, autopilot and
        # the owner's systems before plain research candidates), so a crowded coin (≤ 4 strategies)
        # or a full whitelist never leaves the best of them without anything to trade
        rows.sort(key=lambda r: (-STAGE_PRIORITY.get("incubation" if r["stage"] == "eligible" else r["stage"], 0),
                                 tuple(-x for x in self.evidence_rank(r))))
        # Pairs may be shared by up to `max_sleeves_per_pair` independent strategies (more
        # signals, more forward evidence); the whitelist is capped to protect the bot's memory.
        per_pair: dict[str, int] = {}
        core = self.core_sleeves(excluded, scale)
        union: set[str] = {p for c in core for p in c.pairs}  # the core's coins are always on the whitelist
        sleeves: list[Sleeve] = []
        for r in rows:
            mine: list[str] = []
            for p in r.get("pairs") or []:
                if p in excluded or per_pair.get(p, 0) >= self.lc.max_sleeves_per_pair:
                    continue
                if tradfi.is_tradfi(p):  # gold / S&P 500 belong to the TradFi lane only
                    continue
                if p not in union and len(union) >= self.lc.max_whitelist:
                    continue
                mine.append(p)
                if len(mine) >= self.lc.max_pairs_per_sleeve:
                    break
            if not mine:
                continue
            for p in mine:
                per_pair[p] = per_pair.get(p, 0) + 1
                union.add(p)
            stage = "incubation" if r["stage"] == "eligible" else r["stage"]
            sleeves.append(Sleeve(id=r["id"], family=r["family"], params=r["params"], pairs=mine,
                                  stage=stage,
                                  risk=round(self.risk_for(r["stage"]) * scale * penalty.get(r["id"], 1.0)
                                             * (self.risk_multiplier(r) * pscale
                                                if r["stage"] in ("production", "incubation", "eligible") else 1.0), 6),
                                  leverage=self.lc.leverage, sides=r.get("sides") or ["long", "short"],
                                  score=float(r.get("score") or 0.0), timeframe=self.strategy_tf(r)))
        sleeves += core
        return sleeves

    def write(self, manifest: Manifest, open_trades: list[dict]) -> bool:
        """Persist manifest + pairlist if the content changed. Returns True if changed."""
        old = Manifest.load(self.s.manifest_path)
        same = (old.to_dict()["sleeves"] == manifest.to_dict()["sleeves"]
                and old.entries_paused == manifest.entries_paused
                and old.capital_slots == manifest.capital_slots)
        pairs = manifest.all_pairs()
        for t in open_trades:
            if t.get("pair") and t["pair"] not in pairs:
                pairs.append(t["pair"])
        write_pairlist(self.s.pairlist_path, pairs or ["BTC/USDT:USDT"])
        if same and self.s.manifest_path.exists():
            return False
        manifest.version = old.version
        manifest.save(self.s.manifest_path)
        before = {(p, s.id) for s in old.sleeves if s.accept_entries for p in s.pairs}
        after = {(p, s.id) for s in manifest.sleeves if s.accept_entries for p in s.pairs}
        if before != after:
            added = ", ".join(f"{D.coin_name(p)} ({sid})" for p, sid in sorted(after - before))
            removed = ", ".join(f"{D.coin_name(p)} ({sid})" for p, sid in sorted(before - after))
            changes = ". ".join(msg for msg in (f"Добавлены {added}" if added else "",
                                                f"Сняты {removed}" if removed else "") if msg)
            message = f"Bybit Demo. Допуск к новым входам {len(before)} → {len(after)}. {changes}"
            log.info(message)
            self.reg.event("lifecycle", message)
        for sid, (pair, timeframe, _method) in OWNER_DEMO.items():
            active, previous = manifest.by_id(sid), old.by_id(sid)
            if (active and active.accept_entries and pair in active.pairs
                    and not (previous and previous.accept_entries and pair in previous.pairs)):
                log.info("Bybit Demo activated %s on %s (%s), entries_paused=%s",
                         sid, pair, timeframe, manifest.entries_paused)
        self.reg.event("lifecycle", f"manifest v{manifest.version}: "
                       + ", ".join(f"{s.id}[{s.stage}:{len(s.pairs)}]" for s in manifest.sleeves))
        return True

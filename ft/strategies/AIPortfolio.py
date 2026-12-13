"""Live multi-sleeve strategy. Configuration and risk remain in the manifest."""
import logging
import math

import pandas as pd
from freqtrade.exceptions import OperationalException
from freqtrade.exchange import timeframe_to_minutes
from freqtrade.strategy import merge_informative_pair

from aitrader.adaptive import VERSION_PREFIX
from aitrader.demo14_data import closed_frame
from aitrader.families import atlas, demo_year, get_family
from aitrader.families.demo14 import FROZEN, NAME
from aitrader.ftbase import EXEC_TEST_TAG, PortfolioBase
from aitrader.riskcore import signal_row

logger = logging.getLogger(__name__)
FROZEN_IDS = frozenset(x[2] for x in FROZEN) | frozenset(demo_year.APPROVED.values())
FROZEN_FAMILIES = {NAME, demo_year.NAME}


class AIPortfolio(PortfolioBase):
    def _atlas_signals(self, dataframe, pair, sleeve, cols):
        """Atlas 2.2 recipes (owner, 13.12.2026): 45m frames rebuilt from the bot's 15m candles, Bybit's own
        turnover live (aitrader.families.atlas); without it a candle uses volume × typical price."""
        if not atlas.matches(pair, self._tf(sleeve), sleeve.id, sleeve.params) or dataframe.empty:
            return None
        d = dataframe[cols].copy()
        if self._live():
            try:
                d["quote"] = atlas.native_quote(pair, d["date"]).to_numpy()
            except Exception as exc:  # noqa: BLE001 – the fallback turnover keeps the strategy running
                logger.warning("atlas: native turnover unavailable for %s: %s", pair, exc)
        return get_family(sleeve.family).populate(d, sleeve.params)

    def _sleeve_signals(self, dataframe, pair, sleeve, cols):
        if sleeve.family == atlas.NAME:
            return self._atlas_signals(dataframe, pair, sleeve, cols)
        # Never change the existing sleeves or the shared ftbase implementation.
        if sleeve.family not in FROZEN_FAMILIES:
            return super()._sleeve_signals(dataframe, pair, sleeve, cols)
        tf = self._tf(sleeve)
        if not self.dp or dataframe.empty:
            return None
        if sleeve.family == NAME:
            variant = int(sleeve.params["d14_variant"])
            if (pair, tf, sleeve.id) != FROZEN[variant][:3]:
                return None
        elif not demo_year.matches(pair, tf, sleeve.id, sleeve.params):
            return None
        ready = True
        if self._live() and sleeve.family == NAME:
            try:
                cut = pd.Timestamp(dataframe.date.iloc[-1]) + pd.Timedelta(
                    minutes=timeframe_to_minutes(self.timeframe))
                cut = min(cut, pd.Timestamp.now(tz="UTC"))
                inf = closed_frame(pair, tf, int(cut.timestamp() * 1000))
            except Exception as exc:  # noqa: BLE001
                # Keep the position's price-based exits alive; no new entries with bad data.
                logger.warning("demo14 native data unavailable for %s: %s", pair, exc)
                inf = self.dp.get_pair_dataframe(pair, tf)
                ready = False
        else:
            inf = self.dp.get_pair_dataframe(pair, tf)
        if inf is None or inf.empty:
            return None
        inf = inf.copy()
        if self._live() and sleeve.family == demo_year.NAME:
            inf = self._with_base_candles(inf, dataframe, tf, pair)
        res = get_family(sleeve.family).populate(inf, sleeve.params)
        if not ready:
            res[["long_sig", "short_sig"]] = False
        keep = res[["date", "atr", "long_sig", "short_sig", "exit_long_sig", "exit_short_sig", "conviction"]].copy()
        m = merge_informative_pair(dataframe[["date"]].copy(), keep, self.timeframe, tf, ffill=True)
        fresh = (m[f"date_{tf}"] != m[f"date_{tf}"].shift()).to_numpy()
        out = pd.DataFrame(index=dataframe.index)
        for col in ("long_sig", "short_sig"):
            out[col] = m[f"{col}_{tf}"].fillna(False).astype(bool).to_numpy() & fresh
        if self._live():
            self._htf_catch_up(out, m, tf, sleeve.id, pair)
        # A signal exit stays actionable during the next native candle, never beyond it.
        # Its true closing timestamp is needed to avoid exiting a newly opened position.
        due = pd.to_datetime(m[f"date_{tf}"], utc=True) + pd.Timedelta(tf)
        row_close = pd.to_datetime(m["date"], utc=True) + pd.Timedelta(self.timeframe)
        valid_exit = ((row_close >= due) & (row_close < due + pd.Timedelta(tf))).to_numpy()
        for col in ("exit_long_sig", "exit_short_sig"):
            out[col] = m[f"{col}_{tf}"].fillna(False).astype(bool).to_numpy() & valid_exit
        out["atr"] = m[f"atr_{tf}"].to_numpy()
        out["conviction"] = m[f"conviction_{tf}"].fillna(1.0).to_numpy()
        return out


    def _own_entry_rule(self, sleeve, ls, ss, xl, xs):
        if sleeve.family not in FROZEN_FAMILIES or sleeve.id not in FROZEN_IDS:
            return super()._own_entry_rule(sleeve, ls, ss, xl, xs)
        # JS engine: if flat, a same-side exit is irrelevant; entry wins.
        # If holding, the position-specific exit is resolved by should_exit below.
        off = pd.Series(False, index=ls.index)
        lo = ls if "long" in sleeve.sides else off
        sh = ss if "short" in sleeve.sides and self.can_short else off
        return lo & ~sh, sh & ~lo

    def populate_exit_trend(self, dataframe, metadata):
        out = super().populate_exit_trend(dataframe, metadata)
        # Freqtrade's entry parser reads generic exit flags even when FLAT.
        # Only mask that collision for one of our three exact tags. Raw per-sleeve
        # exit columns remain intact and are applied to an actual position below.
        if "enter_tag" not in out:
            return out
        for sid in FROZEN_IDS:
            tag = out["enter_tag"].eq(sid)
            for side in ("long", "short"):
                entry, exit_ = f"enter_{side}", f"exit_{side}"
                raw = f"{'xs' if side == 'short' else 'xl'}:{sid}"
                if entry in out and exit_ in out and raw in out:
                    out.loc[tag & out[entry].eq(1) & out[raw].fillna(False).astype(bool), exit_] = 0
        return out

    def _frozen_exit_due(self, trade, sleeve, current_time):
        """An exit belongs to the already-held position, not an entry on the same close."""
        try:
            df, _ = self.dp.get_analyzed_dataframe(trade.pair, self.timeframe)
            row = signal_row(df, current_time, timeframe_to_minutes(self.timeframe))
            if row is None:
                return None
            col = f"{'xs' if trade.is_short else 'xl'}:{sleeve.id}"
            if col not in row or pd.isna(row[col]):
                return None
            # Raw exits are valid only in the native candle immediately after their close.
            due = (pd.to_datetime(row["date"], utc=True) + pd.Timedelta(self.timeframe)).floor(self._tf(sleeve))
            opened = pd.to_datetime(trade.open_date_utc, utc=True)
            now = pd.to_datetime(current_time, utc=True)
            return bool(row[col]) and opened < due <= now
        except Exception as exc:  # noqa: BLE001
            logger.warning("demo14 exit input unavailable for %s: %s", trade.pair, exc)
            return None

    def should_exit(self, trade, rate, current_time, *, enter, exit_, **kwargs):
        if getattr(trade, "enter_tag", None) in FROZEN_IDS:
            sleeve = self.sleeve_for_trade(trade)
            if sleeve is not None and sleeve.family in FROZEN_FAMILIES:
                due = self._frozen_exit_due(trade, sleeve, current_time)
                if due is not None:
                    exit_ = due
                    if due:
                        # Exit of an existing trade takes precedence over a same-side
                        # entry flag. The base still evaluates exchange stops and ROI.
                        enter = False
        return super().should_exit(trade, rate, current_time, enter=enter, exit_=exit_, **kwargs)

    def _equal_margin_pair_count(self):
        count = super()._equal_margin_pair_count()
        return (self._watcher().manifest.capital_slots or count) if count else count

    def custom_stake_amount(self, pair, current_time, current_rate, proposed_stake, min_stake,
                            max_stake, leverage, entry_tag, side, **kwargs):
        stake = super().custom_stake_amount(pair, current_time, current_rate, proposed_stake, min_stake,
                                            max_stake, leverage, entry_tag, side, **kwargs)
        if (stake <= 0 or (entry_tag or "").startswith(EXEC_TEST_TAG)
                or self.config.get("exchange", {}).get("name") != "bybit"
                or not self._equal_margin_pair_count() or not 0 < current_rate < math.inf):
            return stake
        exchange = getattr(self.dp, "_exchange", None)
        if exchange is None:
            return stake
        try:
            ticker = self.dp.ticker(pair) or {}
            mark = float((ticker.get("info") or {}).get("markPrice") or 0)
            if not current_rate <= mark < math.inf:
                return stake
            cap_at_mark = exchange.get_max_pair_stake_amount(pair, mark, leverage)
        except (OperationalException, TypeError, ValueError):
            return stake
        # Freqtrade converts stake to quantity at the order price. Bybit applies the
        # tier to that quantity at mark price, so keep it strictly below the ceiling.
        cap_at_order = math.nextafter(cap_at_mark * (current_rate / mark), 0.0)
        stake = min(stake, cap_at_order)
        return stake if stake >= (min_stake or 0.0) else 0.0

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force,
                            current_time, entry_tag, side, **kwargs):
        if (entry_tag in FROZEN_IDS or (entry_tag or "").startswith(VERSION_PREFIX)) and (
            self.config.get("exchange", {}).get("demo_trading") is not True
        ):
            return False
        return super().confirm_trade_entry(pair, order_type, amount, rate, time_in_force,
                                           current_time, entry_tag, side, **kwargs)

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        reason = super().custom_exit(pair, trade, current_time, current_rate, current_profit, **kwargs)
        # Original candidate backtest has maxBars=0 (no time exit). Keep all stop/TP logic.
        if reason == "time_exit":
            sleeve = self.sleeve_for_trade(trade)
            if sleeve is not None and (sleeve.family == NAME or
                                       (sleeve.family == demo_year.NAME and demo_year.unlimited_hold(sleeve.id))):
                return None
        return reason

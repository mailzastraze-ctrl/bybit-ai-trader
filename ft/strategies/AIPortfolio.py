"""Live multi-sleeve strategy. Configuration and risk remain in the manifest."""
import logging

import pandas as pd
from freqtrade.exchange import timeframe_to_minutes
from freqtrade.strategy import merge_informative_pair

from aitrader.demo14_data import closed_frame
from aitrader.families import get_family
from aitrader.families.demo14 import FROZEN, NAME
from aitrader.ftbase import PortfolioBase

logger = logging.getLogger(__name__)


class AIPortfolio(PortfolioBase):
    def _sleeve_signals(self, dataframe, pair, sleeve, cols):
        # Never change the existing sleeves or the shared ftbase implementation.
        if sleeve.family != NAME:
            return super()._sleeve_signals(dataframe, pair, sleeve, cols)
        tf = self._tf(sleeve)
        variant = int(sleeve.params["d14_variant"])
        if (pair, tf, sleeve.id) != FROZEN[variant][:3] or not self.dp or dataframe.empty:
            return None
        ready = True
        if self._live():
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
        res = get_family(NAME).populate(inf, sleeve.params)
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
        for col in ("exit_long_sig", "exit_short_sig"):
            out[col] = m[f"{col}_{tf}"].fillna(False).astype(bool).to_numpy()
        out["atr"] = m[f"atr_{tf}"].to_numpy()
        out["conviction"] = m[f"conviction_{tf}"].fillna(1.0).to_numpy()
        return out

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        reason = super().custom_exit(pair, trade, current_time, current_rate, current_profit, **kwargs)
        # Original candidate backtest has maxBars=0 (no time exit). Keep all stop/TP logic.
        if reason == "time_exit":
            sleeve = self.sleeve_for_trade(trade)
            if sleeve is not None and sleeve.family == NAME:
                return None
        return reason

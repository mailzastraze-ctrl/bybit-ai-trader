"""Additional causal indicators. The original and GP feature slots keep their indices."""
from contextlib import suppress
from pathlib import Path
import json
import os
import re
import uuid

import numpy as np
import pandas as pd

from search_config import QUANTILES

INDICATOR_SCHEMA = "indicators-6.0"
OSC_WINDOWS = (7, 10, 14, 18, 21, 28, 36, 55)
EMA_WINDOWS = (5, 9, 14, 21, 34, 55, 89, 144)
CHANNEL_WINDOWS = (8, 13, 20, 34, 55, 89)
FLOW_WINDOWS = (8, 14, 21, 34, 55)
MACD_SETS = ((5, 13, 4), (8, 21, 5), (10, 30, 8), (16, 48, 12), (24, 72, 18))
EMA_PAIRS = ((5, 21), (9, 34), (14, 55), (21, 89), (34, 144))
STOCH_SETS = ((8, 3), (14, 3), (21, 5), (34, 5))
EPS = 1e-15


def columns(a, atr):
    o, h, l, c, v = (pd.Series(a[:, i]) for i in range(5))
    atr = pd.Series(atr).replace(0, np.nan)
    change = c.diff()
    gains, losses = change.clip(lower=0), -change.clip(upper=0)
    typical = (h + l + c) / 3
    flow = typical * v
    up_flow = flow.where(typical.diff() > 0, 0.)
    down_flow = flow.where(typical.diff() < 0, 0.)
    money = ((c - l) - (h - c)) / (h - l + EPS) * v
    rsv = (c - o) / (h - l + EPS)
    ema = {n: c.ewm(span=n, adjust=False).mean() for n in
           sorted(set(EMA_WINDOWS) | {n for triplet in MACD_SETS for n in triplet[:2]})}
    for n in OSC_WINDOWS:
        up = gains.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
        dn = losses.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
        yield f"RSI {n}", 100 * up / (up + dn + EPS)
        yield f"ROC ATR {n}", (c - c.shift(n)) / atr
    for n in EMA_WINDOWS:
        yield f"EMA distance {n}", (c - ema[n].where(np.arange(len(c)) >= n - 1)) / atr
        yield f"EMA slope {n}", (ema[n] - ema[n].shift(3)) / atr
    for fast, slow in EMA_PAIRS:
        yield f"EMA spread {fast}/{slow}", (ema[fast] - ema[slow]) / atr
    for fast, slow, signal in MACD_SETS:
        line = ema[fast] - ema[slow]
        yield f"MACD {fast}/{slow}", line / atr
        yield f"MACD histogram {fast}/{slow}/{signal}", (line - line.ewm(span=signal, adjust=False).mean()) / atr
    for n, smooth in STOCH_SETS:
        low, high = l.rolling(n).min(), h.rolling(n).max()
        k = 100 * (c - low) / (high - low + EPS)
        d = k.rolling(smooth).mean()
        yield f"Stochastic K {n}", k
        yield f"Stochastic spread {n}/{smooth}", k - d
    for n in CHANNEL_WINDOWS:
        low, high = l.shift().rolling(n).min(), h.shift().rolling(n).max()
        yield f"Donchian position {n}", (c - low) / (high - low + EPS) - .5
        yield f"Donchian width {n}", (high - low) / (n * atr)
    for n in FLOW_WINDOWS:
        up, dn = up_flow.rolling(n).sum(), down_flow.rolling(n).sum()
        volume = v.rolling(n).sum() + EPS
        yield f"MFI {n}", 100 * up / (up + dn + EPS)
        yield f"CMF {n}", money.rolling(n).sum() / volume
        yield f"Volume pressure {n}", (rsv * v).rolling(n).sum() / volume
    # Kaufman efficiency separates directional movement from choppy conditions.
    noise = change.abs()
    for n in (8, 13, 21, 34, 55):
        yield f"Directional efficiency {n}", (c - c.shift(n)) / (noise.rolling(n).sum() + EPS)


def pine_expression(name):
    """Pine formulas for appended chart-derived features."""
    patterns = (
        (r"ROC ATR (\d+)", lambda n: f"(close-close[{n}])/atr0"),
        (r"EMA slope (\d+)", lambda n: f"ema_slope({n})/atr0"),
        (r"EMA spread (\d+)/(\d+)", lambda f, s: f"(ta.ema(close,{f})-ta.ema(close,{s}))/atr0"),
        (r"MACD (\d+)/(\d+)", lambda f, s: f"(ta.ema(close,{f})-ta.ema(close,{s}))/atr0"),
        (r"MACD histogram (\d+)/(\d+)/(\d+)", lambda f, s, n: f"macd_hist({f},{s},{n})/atr0"),
        (r"Stochastic K (\d+)", lambda n: f"stoch_k({n})"),
        (r"Stochastic spread (\d+)/(\d+)", lambda n, s: f"stoch_spread({n},{s})"),
        (r"Donchian position (\d+)", lambda n: f"donchian_pos({n})"),
        (r"Donchian width (\d+)", lambda n: f"(ta.highest(high[1],{n})-ta.lowest(low[1],{n}))/(atr0*{n})"),
        (r"MFI (\d+)", lambda n: f"mfi_pd({n})"),
        (r"CMF (\d+)", lambda n: f"math.sum(volume*((close-low)-(high-close))/(high-low+1e-15),{n})/(math.sum(volume,{n})+1e-15)"),
        (r"Volume pressure (\d+)", lambda n: f"math.sum(volume*(close-open)/(high-low+1e-15),{n})/(math.sum(volume,{n})+1e-15)"),
        (r"Directional efficiency (\d+)", lambda n: f"(close-close[{n}])/(math.sum(math.abs(ta.change(close)),{n})+1e-15)"),
    )
    for pattern, formula in patterns:
        match = re.fullmatch(pattern, name)
        if match:
            return formula(*match.groups())
    return None


def append_indicators(folder, digest, train, a, names, X, Q, atr, log):
    path = Path(folder) / f"{INDICATOR_SCHEMA}_{digest}_{train}"
    path.mkdir(exist_ok=True)
    manifest = path / "manifest.json"
    def read():
        meta = json.loads(manifest.read_text(encoding="utf-8"))
        x = np.load(path / meta["X"], mmap_mode="r", allow_pickle=False)
        q = np.load(path / meta["Q"], mmap_mode="r", allow_pickle=False)
        new_names = meta["names"]
        if (new_names[:len(names)] != names or x.shape != (len(new_names), len(a)) or
                q.shape != (len(new_names), Q.shape[1]) or x.dtype != np.float64 or q.dtype != np.float64):
            raise ValueError("Кэш индикаторов повреждён.")
        return new_names, x, q
    try:
        return read()
    except (OSError, ValueError, EOFError, KeyError, TypeError):
        pass

    # Build a column at a time so 5-minute histories do not require two dense
    # arrays in RAM in addition to the memory-mapped legacy matrix.
    token = uuid.uuid4().hex
    x_file, q_file, temp = (path / (token + suffix) for suffix in ("-X.npy", "-Q.npy", ".json"))
    prefix = list(names)
    extra_count = 2 * len(OSC_WINDOWS) + 2 * len(EMA_WINDOWS) + len(EMA_PAIRS) + 2 * len(MACD_SETS)
    extra_count += 2 * len(STOCH_SETS) + 2 * len(CHANNEL_WINDOWS) + 3 * len(FLOW_WINDOWS) + 5
    x = q = None
    try:
        x = np.lib.format.open_memmap(x_file, mode="w+", dtype=np.float64, shape=(len(names) + extra_count, len(a)))
        q = np.lib.format.open_memmap(q_file, mode="w+", dtype=np.float64, shape=(len(names) + extra_count, Q.shape[1]))
        x[:len(names)], q[:len(names)] = X, Q
        for i, (name, values) in enumerate(columns(a, atr), len(names)):
            prefix.append(name)
            values = values.to_numpy(float, copy=True)
            values[~np.isfinite(values)] = np.nan
            x[i] = values
            calibration = values[200:train]
            good = calibration[np.isfinite(calibration)]
            q[i] = np.r_[np.quantile(good, QUANTILES), 0.] if len(good) >= 100 and np.ptp(good) > 0 else np.nan
        if len(prefix) != x.shape[0] or len(set(prefix)) != len(prefix):
            raise ValueError("Ошибочная схема новых индикаторов.")
        x.flush()
        q.flush()
        x = q = None
        temp.write_text(json.dumps({"names": prefix, "X": x_file.name, "Q": q_file.name}), encoding="utf-8")
        os.replace(temp, manifest)
        log(f"Индикаторы: добавлено {extra_count} конфигураций, пороги рассчитаны на обучении")
        return read()
    except Exception:
        x = q = None
        for file in (x_file, q_file, temp):
            with suppress(OSError):
                file.unlink(missing_ok=True)
        raise

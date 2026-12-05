"""Frozen external strategies, never selected by the ordinary parameter generator.

Signals mirror the native JS adapter; no new risk or execution logic.
"""
from dataclasses import replace

import numpy as np
import pandas as pd

from aitrader import indicators as ta
from aitrader.families import BB_REVERT
from aitrader.families.base import Family, Param

MODELS = ["macd_adx","macd","macd_ema","false","grok_macd","grok_don","grok_rsi","grok_ema","bb_revert_275","macd_adaptive_adx"]

def _seeded(s: pd.Series, n: int, alpha: float) -> pd.Series:
    """Native engine EMA/Wilder: SMA seed, then recursive update."""
    v = s.to_numpy(dtype=float)
    out = np.full(len(v), np.nan)
    idx = np.flatnonzero(np.isfinite(v))
    if len(idx) == 0 or idx[0] + n > len(v):
        return pd.Series(out, index=s.index)
    i = int(idx[0])
    prev = float(np.nan_to_num(v[i:i+n], nan=0.0).sum() / n)
    out[i+n-1] = prev
    for j in range(i+n, len(v)):
        if np.isfinite(v[j]):
            prev = alpha*v[j] + (1-alpha)*prev
        out[j] = prev
    return pd.Series(out, index=s.index)

def _ema(s, n):
    return _seeded(s, n, 2/(n+1))

def _rma(s, n):
    return _seeded(s, n, 1/n)

def _adx(df, n=14):
    u, d = df.high.diff(), -df.low.diff()
    plus = pd.Series(np.where((u>d)&(u>0), u, 0.0), index=df.index)
    minus = pd.Series(np.where((d>u)&(d>0), d, 0.0), index=df.index)
    tr = ta.true_range(df).copy()
    if len(df):
        plus.iloc[0] = minus.iloc[0] = tr.iloc[0] = np.nan
    a = _rma(tr, n)
    p, m = 100*_rma(plus,n)/a, 100*_rma(minus,n)/a
    den = p+m
    dx = (100*(p-m).abs()/den).where(den>0, 0.0).where(a>0)
    return _rma(dx,n)

def _rsi(c, n):
    d = c.diff()
    u, v = _rma(d.clip(lower=0),n), _rma((-d).clip(lower=0),n)
    return (100-100/(1+u/v.replace(0,np.nan))).where(v!=0,100).where(u.notna())

def signals(df, p):
    model = MODELS[int(p["ext_model"])]
    if model == "bb_revert_275":
        return BB_REVERT.signal_fn(df, {"br_len": p["ext_n"], "br_mult": 2.75})
    c = df.close
    no = pd.Series(False,index=df.index)
    le, se, lx, sx = no.copy(), no.copy(), no.copy(), no.copy()
    if model == "macd_adaptive_adx":
        # Exact frozen entry convention: six-hour candles, no opposite-signal exit.
        fast, slow, signal = (int(p["ext_"+k]) for k in ("fast","slow","signal"))
        m = c.ewm(span=fast,adjust=False,min_periods=slow).mean() - c.ewm(span=slow,adjust=False,min_periods=slow).mean()
        sig = m.ewm(span=signal,adjust=False,min_periods=signal).mean()
        u, d = df.high.diff(), -df.low.diff()
        tr = pd.concat([df.high-df.low,(df.high-c.shift()).abs(),(df.low-c.shift()).abs()],axis=1).max(axis=1)

        def wilder(series: pd.Series) -> pd.Series:
            return series.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()

        atr = wilder(tr)
        plus = 100*wilder(u.where((u>d)&(u>0),0))/atr
        minus = 100*wilder(d.where((d>u)&(d>0),0))/atr
        adx = wilder(100*(plus-minus).abs()/(plus+minus))
        days = int(p["ext_n"])
        threshold = adx.rolling(days*4,min_periods=days*2).quantile(p["ext_adx"]/100)
        liquid = (c*df.volume).rolling(120,min_periods=60).mean()*4 >= 1e6
        ok = (adx>threshold) & liquid
        le = ta.crossed_above(m,sig) & ((m>0) | (not p["ext_zero"])) & ok
        se = ta.crossed_below(m,sig) & ((m<0) | (not p["ext_zero"])) & ok
    elif model.startswith("macd") or model == "grok_macd":
        m = _ema(c,int(p["ext_fast"]))-_ema(c,int(p["ext_slow"]))
        sig = _ema(m,int(p["ext_signal"]))
        up, dn = ta.crossed_above(m,sig), ta.crossed_below(m,sig)
        le, se = up & ((m>0) | (not p["ext_zero"])), dn & ((m<0) | (not p["ext_zero"]))
        if model == "macd_adx":
            ok = _adx(df)>p["ext_adx"]
            le, se = le & ok, se & ok
        elif model == "macd_ema":
            em = _ema(c,int(p["ext_ema"]))
            le, se = le & (c>em), se & (c<em)
        if model != "grok_macd":
            lx, sx = dn, up
    elif model == "false":
        n = int(p["ext_lookback"])
        hi, lo = df.high.shift(1).rolling(n).max(), df.low.shift(1).rolling(n).min()
        v = _ema(df.volume,int(p["ext_volume_ema"])).shift(1)
        le = (df.low<lo)&(c>lo)&(c>df.open)&(df.volume>v)
        se = (df.high>hi)&(c<hi)&(c<df.open)&(df.volume>v)
        lx, sx = se, le
    elif model == "grok_don":
        n = int(p["ext_n"])
        hi, lo = df.high.shift(1).rolling(n).max(), df.low.shift(1).rolling(n).min()
        above, below = c>hi, c<lo
        le, se = above & ~above.shift(1,fill_value=False), below & ~below.shift(1,fill_value=False)
    elif model == "grok_ema":
        a,b = _ema(c,int(p["ext_fast"])), _ema(c,int(p["ext_slow"]))
        le,se = ta.crossed_above(a,b), ta.crossed_below(a,b)
    elif model == "grok_rsi":
        r = _rsi(c,int(p["ext_n"]))
        le,se = ta.crossed_below(r,p["ext_lo"]), ta.crossed_above(r,p["ext_hi"])
    return pd.DataFrame({"long_sig":le,"short_sig":se,"exit_long_sig":lx,"exit_short_sig":sx,
                         "conviction":1.0},index=df.index)

def _param(name, lo, hi, default):
    return Param("ext_"+name,"int",lo,hi,default,"buy")

EXTERNAL = Family(name="external_frozen",title="Frozen external candidate",
                  description="Fixed native execution variant, entry rules from external candidate registry.",
                  entry_params=(_param("model",0,len(MODELS)-1,0),
                                _param("fast",1,100,14),_param("slow",2,300,34),
                                _param("signal",1,100,9),_param("zero",0,1,1),
                                _param("adx",1,100,20),_param("ema",1,500,200),
                                _param("lookback",2,500,10),_param("volume_ema",1,500,20),
                                _param("n",2,500,55),_param("lo",1,99,25),_param("hi",1,99,75)),
                  signal_fn=signals)
# These are fixed configurations, not hyperoptable; keep full imported stop/target precision.
object.__setattr__(EXTERNAL, "params", tuple(
    replace(p, low=1, high=1000) if p.name == "max_hold"
    else replace(p, decimals=6) if p.name in {"sl_atr", "lab_tp", "lab_trail"}
    else p for p in EXTERNAL.params
))

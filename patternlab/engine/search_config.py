"""Search policy. Changes to feature semantics require a new FEATURE_SCHEMA. QUANTILES/HORIZONS must match settings.py."""
FEATURE_SCHEMA='3.0-f64-3'
BATCH=512
SLICE=8192
PARENT_REFRESH=4096
SIBLINGS=4
HORIZONS=(2,3,4,6,8,12,18,24,36,48,72,96)
QUANTILES=(.05,.10,.20,.30,.40,.50,.60,.70,.80,.90,.95)
FAMILIES={'All':(), 'Pine compatible':(), 'Z-score / mean reversion':('zscore','RSI','bollinger','return','body'), 'MACD / zero-side':('MACD','EMA distance'), 'RSI':('RSI',), 'Bollinger':('bollinger','zscore','volatility'), 'Breakout':('breakout','compression','range','volume'), 'Market regimes':('volatility','path efficiency','lag1 autocorrelation','entropy','mutual information','relative BTC','OI','funding'), 'Price action':('body','wick','close location','return','compression')}
OPS=('<','>','cross above','cross below')

FAMILIES['Symbolic GP']=('GP:',)

FAMILIES.update({
    "Trend / EMA": ("EMA", "MACD", "Directional efficiency", "ROC ATR"),
    "Volume and flows": ("volume", "CMF", "MFI"),
    "Channels / compression": ("Donchian", "Stochastic", "compression", "breakout", "volatility regime"),
})

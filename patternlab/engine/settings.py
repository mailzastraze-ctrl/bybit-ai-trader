"""Versioned research defaults shared by GP discovery and statistical audit.

Search policy (families, ops, batch size for the main loop) lives in search_config.py.
Keep QUANTILES / HORIZONS bit-identical to search_config so feature thresholds stay stable.
"""
# Quantile grid used for both base features and GP-derived columns (12 slots: 11 quantiles + fixed 0).
QUANTILES = (.05, .10, .20, .30, .40, .50, .60, .70, .80, .90, .95)
HORIZONS = (2, 3, 4, 6, 8, 12, 18, 24, 36, 48, 72, 96)

# Symbolic GP budget: unique expressions tried / kept as extra features (train-only discovery).
FORMULA_BUDGET = 256
FORMULA_KEEP = 32

# DSR / PBO / bootstrap audit modes: (cohort sample size, CSCV blocks, max-t bootstrap repeats).
# Full cohort still re-simulates every saved rule; the sample size only bounds the DSR cohort.
MODES = {
    'Fast': (64, 0, 0),
    'Balanced': (128, 8, 199),
    'Scientific': (256, 12, 999),
    'Full cohort': (256, 8, 999),
}

# Execution defaults (ATR proxy per fill, 1x maintenance-margin proxy).
slippage_atr_mult: float = 0.20
liq_threshold: float = 0.009

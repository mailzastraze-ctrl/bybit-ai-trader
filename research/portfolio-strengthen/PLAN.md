# Portfolio strengthen — staged only

08.12.2026 (Oslo): «Сделай этот патч и залей изменения сразу на сервер. Пусть торгует новый усиленный портфель — Убрать: SUI, ARPA, UMA, OG. Добавить после проверки: 1INCH, IOST. Оставить в резерве: XMR, KAVA, LTC. Отдельно устранить риск ликвидации ZEC.»

Do not merge removal-only config: 1/7 at 7x increases per-position size by 57.1% versus 1/11; ZEC unsafe liquidation geometry unresolved. All definitions preserved, existing trades untouched. 1INCH/IOST pending native Bybit exam; XMR/KAVA/LTC reserve. No real funds. Claude PR #130 owns ftbase.py/riskcore.py/settings.py; #145 owns pooled.js/leverage.yml. No edits there. Baseline HEALTH 15:51 UTC: 2 positions, no_exchange_stop=0, risk=12.86%, flags=['lab import > 24h']. Resolve flag, CI and changelog before deployment.

ZEC: new entries only. Derive actual ATR stop, leverage, tier maintenance and exchange liquidation buffer, for both directions. Preserve stop and signals; lower ZEC leverage only within authorized risk correction, or skip unsafe entries or missing metadata. Test rounding, tier boundaries, gaps, missing/stale metadata, minimum stake, simultaneous positions and engine parity. Existing positions unchanged. No guarantee against gap liquidation.

Required: native Bybit 15m 1INCH and 6h IOST; same window and costs, funding, tier limits; 11 vs 7 vs each candidate vs both at 2/3/5/7x. Additional yearly, last12, double costs, 2.5% cap, delayed entries, MC missed signals, CPCV/DSR, parameter stability, multiple testing, correlation, intratrade DD and simultaneous shock. Candidate-specific no liquidations or stops beyond buffer. Reproduce ZEC guard in engine; both CI jobs green and changelog before merge; post-deploy HEALTH/self-test/logs per COLLAB. Protocol is input for runner after native 15m and risk capabilities, not an executed result.

Validation:
{
  "approvedCount": 7,
  "removed": [
    "OG/USDT:USDT",
    "ARPA/USDT:USDT",
    "UMA/USDT:USDT",
    "SUI/USDT:USDT"
  ],
  "retainedDefinitionsIdentical": true,
  "retainedIdsIdentical": true,
  "researchRuns": 20,
  "allCandidatesNotApproved": true
}

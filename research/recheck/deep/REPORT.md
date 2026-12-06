# Luck recheck of the coin desks — null markets

Updated 2026-12-06T12:45:49+00:00. Protocol: `research/recheck/protocol.json`. Coins rechecked: 5. Confirmed: **none**.

Rule: these coins were picked among the 225 coins the universe screen searched → a coin is confirmed only if p × 225 ≤ 0.05 (BH over the picked coins alone is shown for information: they were picked because they looked good).

| Coin | Real best score | Best configuration (real search) | Null searches | ≥ real | p (emp / tail) | ×225 | BH q 0.10 | Confirmed |
|---|---|---|---|---|---|---|---|---|
| MNT | 2.686 | MACD 2h | 200 | 0 | 0.00498 / 0.00763 | 1 | ✓ | no |
| CAKE | 2.378 | MACD 6h | 200 | 1 | 0.00995 / – | 1 | ✓ | no |
| RAYDIUM | 2.474 | RSI: возврат к среднему 6h | 200 | 2 | 0.01493 / – | 1 | ✓ | no |
| JUP | 2.325 | Z-score: возврат к среднему 4h | 200 | 3 | 0.0199 / – | 1 | ✓ | no |
| 1000000MOG | 2.407 | Пересечение EMA 6h | 140 (stopped) | 5 | 0.04255 / – | 1 | ✓ | no |

A null history is the same coin with every 2h candle's move mirrored around its average at random: the same volatility, tails and drift, no predictability. The same whole search runs on it.

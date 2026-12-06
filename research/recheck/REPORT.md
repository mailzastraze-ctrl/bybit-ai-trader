# Luck recheck of the coin desks — null markets

Updated 2026-12-06T10:03:39+00:00. Protocol: `research/recheck/protocol.json`. Coins rechecked: 8. Confirmed: **none**.

Rule: these coins were picked among the 225 coins the universe screen searched → a coin is confirmed only if p × 225 ≤ 0.05 (BH over the picked coins alone is shown for information: they were picked because they looked good).

| Coin | Real best score | Best configuration (real search) | Null searches | ≥ real | p (emp / tail) | ×225 | BH q 0.10 | Confirmed |
|---|---|---|---|---|---|---|---|---|
| MNT | 2.600 | MACD 2h | 200 | 0 | 0.00498 / 0.00572 | 1 | ✓ | no |
| UMA | 2.143 | Z-score: возврат к среднему 4h | 200 | 1 | 0.00995 / – | 1 | ✓ | no |
| CAKE | 2.207 | Z-score: возврат к среднему 12h | 200 | 1 | 0.00995 / – | 1 | ✓ | no |
| ARB | 2.172 | Пересечение EMA 4h | 200 | 1 | 0.00995 / – | 1 | ✓ | no |
| ATH | 2.169 | Z-score: возврат к среднему 4h | 200 | 4 | 0.02488 / – | 1 | ✓ | no |
| ETHFI | 2.191 | nothing passes the seven checks | 200 | 4 | 0.02488 / – | 1 | ✓ | no |
| 1000000MOG | 1.851 | Полосы Боллинджера: возврат 2h | 80 (stopped) | 5 | 0.07407 / – | 1 | ✓ | no |
| MEW | 1.313 | nothing passes the seven checks | 40 (stopped) | 10 | 0.26829 / – | 1 | ✗ | no |

A null history is the same coin with every 2h candle's move mirrored around its average at random: the same volatility, tails and drift, no predictability. The same whole search runs on it.

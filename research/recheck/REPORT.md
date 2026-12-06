# Luck recheck of the coin desks — null markets

Updated 2026-12-06T09:56:52+00:00. Protocol: `research/recheck/protocol.json`. Coins rechecked: 8. Confirmed: **MNT, UMA, CAKE, ARB, ATH, ETHFI, 1000000MOG**.

| Coin | Real best score | Best configuration (real search) | Null searches | ≥ real | p (emp / tail) | ×223 | BH q 0.10 | Confirmed |
|---|---|---|---|---|---|---|---|---|
| MNT | 2.600 | MACD 2h | 200 | 0 | 0.00498 / 0.00572 | 1 | ✓ | **yes** |
| UMA | 2.143 | Z-score: возврат к среднему 4h | 200 | 1 | 0.00995 / – | 1 | ✓ | **yes** |
| CAKE | 2.207 | Z-score: возврат к среднему 12h | 200 | 1 | 0.00995 / – | 1 | ✓ | **yes** |
| ARB | 2.172 | Пересечение EMA 4h | 200 | 1 | 0.00995 / – | 1 | ✓ | **yes** |
| ATH | 2.169 | Z-score: возврат к среднему 4h | 200 | 4 | 0.02488 / – | 1 | ✓ | **yes** |
| ETHFI | 2.191 | nothing passes the seven checks | 200 | 4 | 0.02488 / – | 1 | ✓ | **yes** |
| 1000000MOG | 1.851 | Полосы Боллинджера: возврат 2h | 80 (stopped) | 5 | 0.07407 / – | 1 | ✓ | **yes** |
| MEW | 1.313 | nothing passes the seven checks | 40 (stopped) | 10 | 0.26829 / – | 1 | ✗ | no |

A null history is the same coin with every 2h candle's move mirrored around its average at random: the same volatility, tails and drift, no predictability. The same whole search runs on it.

# Rules for every Claude session in this repository

The owner runs several Claude sessions on this project (trading system, 3D office) and ChatGPT works on it too. These
rules keep them from breaking each other and the live demo bot. History of every decision: `CHANGELOG.md`.

## Map (where things are)
- `src/aitrader/` – the server: Freqtrade strategy `ftbase.py` (signals, sizing, exits), `manager.py`, `lifecycle.py`,
  `supervisor.py`, `observe.py` (HEALTH, SIGCHECK), `web/` (control room; `static/hq*` = 3D office). `ft/` – Freqtrade
  strategy shells. `config/` – trading configuration, `config/demo-approvals.json` = what trades on demo.
- `screener/` – the JS backtest engine (`engine.js`, rules and costs `screen.js`, filters `combo.js`) and its searches;
  `screener/auto/` – Autolab, the continuous self-learning search (`docs/AUTOLAB.md`).
- `research/` – results committed by the GitHub workflows (`.github/workflows/`); the server reads only
  `research/{imports,external,hypotheses,tradfi}` and `owner-demo-history.json`.
- Lab packages at the top level (`intraday/`, `search3/`, `flow/`, `classic/`, `portfolio/`, `cameron/`, `patternlab/` –
  the owner's Pattern Engine 6.0, `docs/PATTERNLAB.md`) – research only.
- State: `PROJECT_STATUS.md` (one screen), forward-test rules `docs/DECISIONS.md`, joint work `docs/COLLAB.md`.

## Economic case for new research

For a change intended to earn a return, record the source of the gross P&L, who bears the offsetting payment or risk, and what observation would invalidate the hypothesis after costs. Report closed Demo P&L and PF with and without the largest winner. For a funding hedge, show funding receipts, the change in the spot/perpetual price difference, fees and slippage separately. The first dated analysis is in `research/funding-economics/`.

## Deploys and the owner's word
- **A push to `main` that touches `src/**`, `ft/**`, `config/**`, `Dockerfile`, `pyproject.toml`, `.dockerignore` or
  `railway.json` redeploys Railway and restarts the trading bot** (`static/hq*` excepted, `railway.json` `watchPatterns`).
- **Owner, 06.12.2026:** «Не спрашивай у меня когда речь идет об улучшениях не меняющих текущую демо торговлю, всегда
  деплой сразу в таком случае»; **07.12:** «Без да делай всё, только что касается демо торговли ты спрашиваешь да».
  What does not change what or how the demo trades (control room, reports, research, docs, monitoring) is done, checked
  and deployed right away – also by the scheduled cycles. It still needs green CI, a `CHANGELOG.md` entry, the checks
  «After a deploy» and the spacing of `docs/COLLAB.md` (not within 60 minutes of the other agent's deploy).
- Anything that changes demo trading (entries, exits, roster, sizing, leverage, risk limits) needs his explicit OK in that
  conversation. Fixes for defects that distort trades or evidence, or threaten operation, are allowed with his OK; each
  is its own PR with a `CHANGELOG.md` entry.
- A patch whose prompt says «не разворачивай без разрешения» is deployed only after his permission.

## Joint work with ChatGPT (owner, 06.12.2026)
- A scheduled Claude cycle runs every 5 hours (00:55, 05:55, 10:55, 15:55, 20:55 Oslo); ChatGPT (Codex, branches
  `codex/*`, commits as `mailzastraze-ctrl`) works between the cycles: «Вы должны работать в симбиозе и не мешать друг другу».
- **Every session reads and follows `docs/COLLAB.md` first**: the «Сейчас работает» mark, the other agent's branches and
  PRs are off limits, one deploy per session, no deploy within 60 minutes of the other agent's, the journal entry at the end.

## Never
- Weaken a research gate (gates only get stricter).
- Change demo-only, exchange stops or the kill-switch.
- Change leverage or sizing without the owner. **Demo, owner 07.12.2026 02:38 Oslo:** «Вот и ставь 7 плечо на демо
  торговлю и не спорь со мной» – each admitted strategy gets 1/N of the wallet (N = strategies admitted to new entries)
  at 7x (the equal-margin mode of #75/#76; the 8 % / 4 % stop-risk caps of the risk-sized mode do not apply in it).
  **Real money:** 1x, 8 % total / 4 % per side and the daily loss limit stay required unless he decides otherwise.
- Switch the daily loss limit back on during the demo, or leave it off for real money (off on demo since 22.11).
- Change what trades on demo without the owner. **Since 07.12.2026 13:40 Oslo** («Исключить BEL из новых входов. Оставить
  остальные 11 стратегий без изменений. Распределять маржу по 1/11 общего капитала») new entries only for
  `config/demo-approvals.json`, 11 strategies: UMA Z-score 4h, SKL Z-score 1h, JST Bollinger 2h, VET RSI 1h, OG RSI 1h,
  ARPA Z-score 1h, CHZ MACD 4h, ZEC MACD 6h, BNB MACD 12h and ChatGPT's MNT MACD 2h + ADX (`uni-eb93b51347` since 07.12
  ≈ 17:40 Oslo, owner 16:48: «Заменить только MNT на новую конфигурацию», after research/portfolio-audit) and SUI RSI 12h (the 12 of 07.12
  00:29 without BEL RSI 1h). **The roster is stable:** new strategies are added on top after the same exam and his word,
  never swapped in; a strategy leaves only by his word (BEL, 07.12 13:40) or for a proven data error (LIT, 07.12).
  **Owner's explicit experimental exception, 09.12.2026:** the deployed roster is now 14 (the same 11 plus SOL
  `demo14-sol-rsi5-v1`, ETHFI `demo14-ethfi-climax-v1`, XRP `demo14-xrp-z52-v1`), 7x and 1/14. These three are
  Demo-only owner experiments with `beats_luck=false` and `research_status=failed`, not research passes. The normal
  research gates stay unchanged; no other exception, automatic promotion, or roster change without the owner's word.
  **Superseding owner decision 09.12 21:19 Oslo:** «SOL, ETHFI, XRP и SUI убрать из демо торговли. Добавть только самых сильных несколько стратегий.» SOL/ETHFI/XRP/SUI are removed from new entries. Ten retained immutable strategies, pooled 1/10 at 7x; preserve open positions and history. No new candidate admitted without the original exam. The prior experimental entry allocation is revoked. The owner's `OWNER_DEMO` (UMA Bollinger, FLOKI) open nothing new; a new screen or search
  updates the evidence, never the roster. Earlier rosters (desks, top-100, core): `CHANGELOG.md`.
  **Owner decision 12.12.2026:** «Добавь к этой пятерке сильнейших ещё одну пятерку которая проявила себя на
  последнем году очень хорошо, сразу деплой и запускай новую конфигурацию компании на демо торговлю».
  New entries: the original MNT, VET, ARPA, BNB, 1000000MOG, plus the exact SIGN, RAYDIUM, CORE, DEXE, WAL
  recipes approved by the owner as Demo experiments. 10 shares of the realised wallet at 7x. The removed
  configurations continue their open trades on their own rules. Only parameters of the original five
  can be updated through the monthly walk-forward and current-risk gates. Booking any other change
  requires the owner. The five new exact recipes keep their failed research status.
  **Owner decision 12.12.2026:** «В дополнение к этому убери vet.» VET is removed from new entries only;
  the nine active strategies each retain 10% of realised collateral at 7x. Existing VET trades keep their own exits.
  Only the four remaining original strategies are eligible for monthly parameter review.
  **Owner decision 13.12.2026 10:14 Oslo** («Даю разрешения делаю всё»): liquidation always beyond the stop – an entry
  keeps its share's position size (1/10 × 7x) but its leverage is lowered until 1/lev ≥ 1.25 × stop distance + maintenance
  margin + 0.5 % (`AIBase._liquidation_safe_leverage`); the margin grows instead. #161 (SIGN mark-price ceiling) released.
  **Owner decision 13.12.2026 11:10 Oslo:** «Также верни uma, на долгосрок это очень доходная стратегия.» UMA Z-score 4h
  (`uni-5f012907f0`) trades again in the tenth share – ten strategies at 1/10; fixed recipe, outside the monthly review.
  **Owner decision 13.12.2026 ≈ 14:00 Oslo:** «основной движок будет вот этот [Bybit Atlas 2.2] … sol добавь в торговлю».
  Atlas' SOL strategy (`atlas-sol-eff8-v1` = Atlas `173183c8917dcd`, Kaufman efficiency 45m short, `aitrader.families.atlas`,
  45m bars rebuilt from 15m candles, Bybit's own turnover) is the eleventh – eleven strategies at 1/11 × 7x; fixed recipe,
  its own admission route (`atlas_experiment`), outside the monthly review. Its whole history is red by the owner's
  criteria (`research/atlas/EXAM.md`) – he was told. The new MNT from Atlas is compared, not traded.
- Add strategy families or genes to what trades during the observation period (22.11 → ≈ 13.12.2026). The owner's
  exceptions are research or shadow only – outside the search that feeds the desks, outside `src/**` except their
  read-only control-room pages, nothing of them trades on demo without his explicit OK; each with his words in its doc:
  TradFi lane (23.11, `docs/TRADFI.md`), portfolio lab H1p/H4/H5/H8 (29.11, `docs/PORTFOLIO.md`), Cameron event lab
  H9–H11 (29.11, `docs/ROSS_CAMERON.md`), intraday lab «Отбор v2» (29.11, `docs/INTRADAY.md`), search3 «Поиск v3»
  (30.11, `docs/SEARCH3.md`), flow lab «Поток и стакан» with the liquidation recorder (30.11, `docs/FLOW.md`), Autolab
  (07.12, `docs/AUTOLAB.md`; its state branches `autolab-state` / `autolab-state-dev` are the lab's own – no agent pushes there).
  Pattern lab (13.12, `docs/PATTERNLAB.md`; its per-pair state caches `pl-state-v1-…` are the lab's own).
  Atlas 2.2 – the owner's main engine since 13.12 (`docs/ATLAS.md`): the Railway service «atlas» (root directory
  `/atlas`, watch `/atlas/**`, its own volume) searches continuously; its state is the service's own – no agent edits it.

## Before merging
- `ruff check src ft tests` and `pytest -q` locally.
- Both CI jobs green: `Unit tests (framework stub)` and `Tests inside the real Freqtrade image` (the one that matters for live code).
- A one-paragraph entry in `CHANGELOG.md`; `PROJECT_STATUS.md` stays one screen of current state.

## After a deploy
- Self-test in the logs (6 checks ok).
- No `Traceback` or `User denied exit` loops for 30 minutes.
- The `HEALTH` line shows `no_exchange_stop=0` and `flags=none`.

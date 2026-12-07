# Rules for every Claude session in this repository

The owner runs several Claude sessions on this project (trading system, 3D office). These rules keep them from breaking each other and the live demo bot.

## Observation period: 22.11.2026 → ≈ 13.12.2026
- The owner observes the system without changes to its trading logic. Decisions and dates: project doc `claude/PLAN.md` (§6) and `PROJECT_STATUS.md`.
- **A push to `main` that touches `src/**`, `ft/**`, `config/**`, `Dockerfile` or `pyproject.toml` redeploys Railway and restarts the trading bot.** Do not push such a change without the owner's explicit OK in that conversation.
- **Owner, 06.12.2026:** «Не спрашивай у меня когда речь идет об улучшениях не меняющих текущую демо торговлю, всегда деплой
  сразу в таком случае». A change that does not change what or how the demo trades (control room, reports, research,
  docs, monitoring) is deployed right away without asking – also by the scheduled cycles. It still needs green CI, a
  `CHANGELOG.md` entry, the checks «After a deploy» and the spacing of `docs/COLLAB.md` (not within 60 minutes of the
  other agent's deploy). Anything that changes demo trading (entries, exits, roster, sizing, leverage, risk limits)
  still needs his explicit OK.
- Exception: the 3D office files `src/aitrader/web/static/hq*`. They do not trigger a deploy (`railway.json` `watchPatterns`), so the 3D office can be worked on freely. Changes go live with the next approved deploy.
- Only fixes for defects that distort trades or evidence, or threaten operation, may change trading behaviour during the period. Each is its own PR with a `CHANGELOG.md` entry.

## Joint work with ChatGPT (owner, 06.12.2026)
- Owner: «Измени задание на каждые 5 часов дорабатывать и контролировать проект вместе с chat gpt … Вы должны работать в симбиозе и не мешать друг другу». A scheduled Claude cycle runs every 5 hours (00:55, 05:55, 10:55, 15:55, 20:55 Oslo); ChatGPT (Codex, branches `codex/*`, commits as `mailzastraze-ctrl`) works between the cycles.
- **Every session — scheduled or not — reads and follows `docs/COLLAB.md` first**: the «Сейчас работает» mark, the other agent's branches and PRs are off limits, one deploy per session, no deploy within 60 minutes of the other agent's, the journal entry at the end.
- The rules above in «Observation period» and below in «Never» are unchanged by this section.

## Never
- Weaken a research gate (gates only get stricter).
- Change demo-only, exchange stops or the kill-switch.
- Change leverage or sizing without the owner. **Demo, owner 07.12.2026 02:38 Oslo:** «Вот и ставь 7 плечо на демо торговлю и не спорь со мной» – 7x since then (each admitted
  strategy 1/N of the wallet at 7x). Earlier, **owner 06.12.2026:** «Оставить 2x и правила о размере ордеров»; «Пусть всё так и будет работать, все надёжные стратегии нашей торговой демо компании пусть торгуют депозитом 1/количество торгующих стратегий умножить на 2 плечо». Each admitted strategy
  gets 1/N of the wallet (N = the strategies admitted to new entries) at the demo leverage – the equal-margin mode of #75/#76; the 8 % /
  4 % stop-risk caps of the risk-sized mode do not apply in it. Real money: 1x, 8 % total / 4 % per side and the daily
  loss limit stay required unless he decides otherwise.
- Switch the daily loss limit back on during the demo, or leave it off for real money. The owner switched it off on demo on 22.11; it is required before real money.
- Change what trades on demo without the owner. **Since 07.12.2026 00:29 Oslo** (owner: «Сделай уже нормальную систему сохрани
  и количество монет чтобы торговля не была редкой … К 10 имеющимся нашим добавь минимум 2 стратегии от chat gpt») new
  entries only for `config/demo-approvals.json`, 12 strategies: our 10 (UMA Z-score 4h, SKL Z-score 1h, JST Bollinger 2h,
  VET, OG, BEL RSI 1h, ARPA Z-score 1h, CHZ MACD 4h, ZEC MACD 6h, BNB MACD 12h) and ChatGPT's MNT MACD 2h and SUI RSI 12h.
  **Roster policy (same decision): the roster is stable.** New strategies are added on top after the same exam and the
  owner's word, never swapped in; a strategy leaves only by the owner's word or for a proven data error (LIT, 07.12:
  another coin's candles). Earlier: 07.12 00:11 three strategies; 06.12 22:42 the 11 incl. LIT. The owner's `OWNER_DEMO`
  (UMA Bollinger, FLOKI) open nothing new (`OWNER_DEMO_ENTRIES` empty). A new screen or search updates the evidence, never
  the roster. Before (06.12, «б) Закрепить вчерашний состав»): CAKE, MNT, ATH, ETHFI plus UMA and FLOKI. Earlier: since 29.11 the coin desks of experiment 2 (`aitrader/desks.py`,
  every Bybit coin with its best strategy from the universe screen, frozen; a new choice = `DESK_EPOCH`, only with his OK). The monthly core (`core-*`) is off on demo by his
  decision of 23.11; it stays the forward benchmark and H1. Since 01.12.2026 (owner, 30.11: «оставим только топ 100 активов»)
  new entries only on the flow lab's top-100 + the four champions' coins (`aitrader/flowlab.py`, `FOCUS_TOP`).
- Add strategy families or genes during the observation period. (Owner's exception, 23.11.2026: the TradFi
  lane – gold and S&P 500, `docs/TRADFI.md`; its families are outside the lab's search.)
  (Owner's exception, 29.11.2026, given in the chat that made the patch: the portfolio lab – pre-registered
  hypotheses H1p/H4/H5/H8, `docs/PORTFOLIO.md`; shadow only, outside the lab's search and outside `src/**`;
  they never trade on demo without his decision.)
  (Owner's exception, 29.11.2026, in the chat that ran his Ross Cameron plan: «Выполни план из проектного
  документа claude/prompts/ROSS_CAMERON_PLAN.md — проверка принципов Росса Камерона на Bybit»: the Cameron
  event lab – pre-registered hypotheses H9–H11, `docs/ROSS_CAMERON.md`; history and shadow only, outside the
  lab's search and outside `src/**`; a demo sleeve «cameron» only after his explicit OK in that chat.)
  (Owner's exception, 29.11.2026, in the chat that made the «Отбор v2» plan: «давай сделаем патч … значительно
  усилив отбор стратегий, давай добавим больше информации для поиска стратегий, больше инструментов»: the
  intraday lab – entry filters for the search (twins of the bot's genes; ADX and BTC regime lab-only), intraday
  data, the pooled 15m–1h search, `docs/INTRADAY.md`; research only, outside `src/**`; nothing of it trades
  on demo or changes the bot without his explicit OK in that chat.)
  (Owner's exception, 30.11.2026, in the chat that made the «Поиск v3» plan with ChatGPT: «Делай весь патч и сразу
  деплой»: the search3 lab – the selection exam (the frozen universe screen replayed every 21 days) and the
  market-wide 2h–12h grid of 2 000 configurations with the bot's entry genes as filters and a stand-alone trend
  entry, null worlds, calibration, `docs/SEARCH3.md`; research and shadow forward only, outside the lab's search
  that feeds the desks and outside `src/**` except its read-only control-room page; nothing of it trades on demo
  without his explicit OK.)
  (Owner's exception, 30.11.2026, in the chat «Прочти результаты нашего эксперимента…»: «исправляй это немедленно и
  запускай глобальный пересчёт всего вообще заново (только не испорти ничего)» after «давай добавим индикаторов (реальных):
  стакан, объёмы, всё что только можно»: the flow lab «Поток и стакан» – the top-100 universe, Bybit's trade and
  order-book archives, volume / order-flow / order-book / OI / funding features, registered rules and price rules with
  those confirmations, fresh windows and a weekly rolling exam, `docs/FLOW.md`; research and shadow forward only,
  outside the lab's search that feeds the desks and outside `src/**` except its read-only control-room page and the
  liquidation recorder; nothing of it trades on demo without his explicit OK.)
  (Owner's exception, 07.12.2026, in the chat that ran his global patch «AUTONOMOUS RESEARCH & SELF-LEARNING ENGINE»:
  «Прочти патч, проанализируй всё, составь план работы. Оптимизируй работу и приступай рационально по использованию.» –
  the patch asks to «генерировать новые торговые логики»: Autolab – entries built from 16 conditions, the bot-twin
  filters, a learner that steers the search, `docs/AUTOLAB.md`, `research/auto/protocol.json`; research only, outside the
  lab's search that feeds the desks and outside `src/**` except its read-only control-room page; its state lives on the
  branches `autolab-state` / `autolab-state-dev` (the lab's own, no agent pushes there); nothing of it trades on demo
  without his explicit OK.)

## Before merging
- `ruff check src ft tests` and `pytest -q` locally.
- Both CI jobs green: `Unit tests (framework stub)` and `Tests inside the real Freqtrade image`. The second is the one that matters for live code.
- A one-paragraph entry in `CHANGELOG.md`.
- `PROJECT_STATUS.md` stays one screen of current state. History goes in `CHANGELOG.md`.

## After a deploy
- Self-test in the logs (6 checks ok).
- No `Traceback` or `User denied exit` loops for 30 minutes.
- The `HEALTH` line shows `no_exchange_stop=0` and `flags=none`.

# Atlas 2.2 — research archive

25.12.2026. The Railway Atlas service opens the saved reports and exams in read-only mode. The `/data` volume holds the
original results. The standalone CLI and the fixed-recipe exam are available for reproducibility.

Owner, 13.12.2026 ≈ 14:00 Oslo: «Продолжай работу, я передумал, основной движок будет вот этот. Пусть он считает у меня
на сервере огромное количество вариантов и очищает всё лишнее (и заново не считает) постепенно в процессе работы. Он уже
нашёл 2 очень перспективные стратегии … протестируй их и сравни новую mnt с той что сейчас торгует, sol добавь в торговлю.»

## Original search setup
- `atlas/` — the owner's Bybit Atlas 2.2 (Go 1.24) unchanged, plus: `server.go` (headless mode), `exam.go` (whole-history
  exam), `data.go` reads `ATLAS_BYBIT_BASE` / `ATLAS_BYBIT_TOKEN` (the lab relay for GitHub runners that Bybit blocks).
- **Railway service «atlas»** (project bybit-ai-trader, EU West like the bot): root directory `/atlas`, `atlas/Dockerfile`,
  watch pattern `/atlas/**`, volume `atlas-data` at `/data`, 2 vCPU / 2 GB, `ATLAS_WORKERS=2`, private network only
  (`atlas.railway.internal:8080`). Variables: `ATLAS_TOKEN` (also on the bot service), `ATLAS_SYMBOLS` (24 contracts),
  `ATLAS_ROLL_DAYS=30`. Cost ≈ 2 vCPU continuously (Railway bills usage); more threads = `ATLAS_WORKERS` + the service limit.
- **Nothing is computed twice:** Atlas walks one fixed catalogue (24 families × 9 frames × 304 filters × 2,304 exits,
  45.5 billion per contract) with a cursor saved on the volume; a restart continues from it; duplicates and early-pruned
  variants are counted, never recomputed; candidate groups are bounded, so the state stays a few MB per contract. A new
  market snapshot (every 30 days, or when every variant of the snapshot was tried) starts a fresh search on fresh data; the
  findings of the old snapshot stay in a small archive (`owner-exams-v1.json`, at most 400).
- **Every finding that reaches Atlas' Q4 exam is replayed on its whole Bybit history** in 3-month blocks by the owner's
  criteria (rule v2 of `research/stability`): Atlas chooses on the last year only.
- Control room: «Автолаб» → «Atlas — основной движок» (`/api/atlas`); the program's own interface behind the control
  room's login at `/atlas/` (start/stop, tickers, results, Pine export).
- The bot watches it (`aitrader.atlaswatch`, every 15 min): `atlas=[…]` in the `HEALTH` line, red flag
  `atlas silent > 6h` when the engine neither answers nor moves for 6 hours (a finished snapshot or a pause is normal).

## The two strategies of the screenshot (`research/atlas/EXAM.md`, workflow `atlas-exam.yml`)
- The harness repeats Atlas' own year exactly (all four quarters: same trades, returns, PF).
- **SOL** (`173183c8917dcd`, Kaufman efficiency 45m short): last year +161 %, last 3 months +36.8 %; whole history since
  10.2021: +35 %/yr, PF 1.25, drawdown 72 % at 1x, 12 of 20 quarters positive, worst −39 % → **red**. Traded on the demo
  by the owner's word (`atlas-sol-eff8-v1`).
- **New MNT** (`f31fe013050a83`, squeeze breakout 45m short): last year +314 %; whole history since 10.2023: +54 %/yr,
  drawdown 43 %, 8 of 12 quarters positive → **red**. The MNT that trades (MACD+ADX 2h): +103 %/yr, drawdown 15.5 %,
  12 of 12 quarters. Not swapped.
- The bot's family (`aitrader.families.atlas`) reproduces the engine's signals exactly: 955 SOL and 799 MNT signals of the
  whole history, the bot's 720/1000-candle window included (`research/atlas/parity.json`).

## Archive mode

The server displays the saved report, exams and exports. Its background runner is dormant and the old run controls are
disabled. A deliberate server deployment with `ATLAS_ENABLE_SERVER_SEARCH=1` restores the former behavior. The Atlas
strategy family used by the frozen SOL recipe lives in the trading service independently of the Atlas worker.

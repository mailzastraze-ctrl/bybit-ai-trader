# PROJECT_STATUS

_Last updated: 2026-12-09. One screen of current state; history in `CHANGELOG.md`, forward-test rules `docs/DECISIONS.md`,
rules for sessions `CLAUDE.md`, joint work `docs/COLLAB.md`._

## What runs
- **Railway** (one container, volume `/data`, EU West, Hobby plan): Freqtrade on **Bybit Demo only** (`demo_trading` is
  hard-required), the manager (lifecycle, learning, manifest) and the web control room. No research on the server.
- **GitHub Actions** (public repo): `research-lab` (8 runs a day: forward test of the frozen book → server, daily labs
  via `scripts/daily_labs.py`, registry backup; its walk-forward search only by hand, `search=true`, since 07.12),
  `autolab` (the search, every 2 h, `docs/AUTOLAB.md`), daily labs
  (`universe-screen`, `search3`, `flow-lab`, `classic-lab`, `intraday-lab`, `portfolio-lab`, `shadow`, `shadow-stocks`).
- Web: https://aitrader-production-cf456409.up.railway.app (basic auth `WEB_USER` / `WEB_PASSWORD` in Railway): `/` control
  room, `/explorer` the strategy base, `/hq` 3D office.
- No profitability is claimed. **The system's result** = its own trades since 23.11 15:57 UTC (`aitrader.perf`,
  `SYSTEM_SINCE`), never the account balance (other projects use the same demo key); the owner's manual closes are kept out.

## What trades on demo
- **Roster** (owner 07.12 13:40, BEL off new entries): new entries only for `config/demo-approvals.json` – 14 single-asset
  strategies (our 9: UMA Z-score 4h, SKL Z-score 1h, JST Bollinger 2h, VET / OG RSI 1h, ARPA Z-score 1h, CHZ MACD 4h,
  ZEC MACD 6h, BNB MACD 12h; ChatGPT's MNT MACD 2h + ADX `uni-eb93b51347` since 07.12 (owner 16:48; research/portfolio-audit) and SUI RSI 12h). Plus the owner's three explicitly experimental, failed-exam frozen recipes SOL RSI 6h, ETHFI Z-score/quote-turnover 4h, XRP Z-score 2h (09.12). The eleven incumbents remain unchanged; regular research gates remain unchanged. Desks,
  TradFi lane, core, `OWNER_DEMO` open nothing new; open trades end on their own rules.
- **Size and leverage** (owner 07.12 02:38, 13:40): each admitted strategy 1/N of the wallet (N = 14) at 7x (equal margin, one
  wallet: every result is shared and reinvested); open trades keep
  their leverage; real money stays 1x. Research behind it: `research/portfolio-pooled/RECHECK.md`.
- **Strictly by strategy:** every entry is a strategy's signal, every exit its own stop, target, trail, time or exit
  signal; one trade per coin; a restart never repeats a signal. Higher-timeframe candles are rebuilt from the bot's 15m
  candles when the exchange's are missing or not final (#138, 07.12).
- **Limits:** exchange stops, 25 % kill-switch, no daily loss limit on demo (owner), up to 80 open trades / 40 per side.

## Research (nothing of it trades without the owner)
- **Autolab** (07.12, `docs/AUTOLAB.md`): continuous self-learning search; report `research/auto/REPORT.md`, control room
  «Лаборатория» → «Автолаб». First cycles: no strategy passed the sealed holdout.
- **Labs** (owner's exceptions, see `CLAUDE.md`): «Классика» `classic/`, intraday «Отбор v2», «Поиск v3», flow «Поток и
  стакан», portfolio H1p/H4/H5/H8, Cameron H9–H11, TradFi lane – each with its doc in `docs/`; summary of all finds:
  project doc `claude/reports/2026-12-07-top-all.md`.
- **Forward v3** (`docs/DECISIONS.md`): per-day values of frozen strategies, record now, judge later (90 / 180 valid days
  ≈ 23.02 / 24.05.2027); H1 (TSMOM benchmark) judged in the forward book; H6/H7 pre-registered, not coded.

## What to watch
- `HEALTH` every 5 min: positions, `no_exchange_stop`, risk at stops, `entries_24h`, lab import age, disk, forward, `v3=[…]`,
  `flags=`. `SIGNALS` hourly (signal journal) and `SIGCHECK` (signals on the bot's own candles: taken / busy / missed).
- **Red flags:** `no entry > 6h`; `signals not acted on N` (≥ 3); manager silent > 15 min; a position without an exchange
  stop; lab import > 24 h or > 20 % failed; `forward > 24h`, `v3 error`, `v3 partial F/N`; disk < 20 % or full in < 14 days;
  kill-switch; `PARITY ALARM`; `closed outside the bot, still open: …`, `position bigger than the bot's trade: …`.
- **Closed by hand** (`aitrader/reconcile.py`): found within ~10 min, settled from the exchange, kept out of statistics.

## Runs by itself
- Janitor (`storage.py`): hourly logs / temp / WAL, daily old events and VACUUM, harder on a low disk; `DISK` line hourly.
- `research-lab` keeps 3 days of batch files in the repo (older: git history and the live registry).
- `desk-history.yml` after every universe screen: backtest charts. 3D office files (`static/hq*`) do not redeploy the bot.

## Needs the owner
- A Railway usage limit.

## Known limitations
- Survivorship: coins chosen by today's volume. Backtest take profits fill at the candle close (live waits 90 s at the
  level). Demo fills are kinder than a real book (a haircut of 0.05 % per side is applied). The repo is public.
- Deferred after the observation period (project doc `claude/AUDIT_2026-11-22.md`): production gate without clean OOS,
  coin choice on the same OOS, drawdown from closed trades only, core legs sharing one trade per coin.

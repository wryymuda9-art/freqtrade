# TrendMomentumBot — a Freqtrade trading bot

A ready-to-run [Freqtrade](https://www.freqtrade.io) bot: a trend-following /
momentum strategy with tight risk management, packaged with a safe **dry-run**
(paper-trading) config.

> ⚠️ **Read this first.** This is for **educational use**. Crypto trading is
> risky and you can lose money. **Always** run in dry-run first, and never trade
> money you can't afford to lose. Past/backtested performance does **not**
> predict future results. You are responsible for anything this bot does with
> real funds.

---

## What's in the box

| File | Purpose |
|------|---------|
| `user_data/strategies/TrendMomentumStrategy.py` | The trading logic (indicators, entry/exit rules, risk management). |
| `user_data/config.json` | Multi-pair config — **dry-run by default**, 10 Binance USDT spot pairs, no API keys. |
| `user_data/config_btc.json` | **BTC-only** config — **dry-run by default**, Kraken `BTC/USD` spot, no API keys. |
| `user_data/BOT_GUIDE.md` | This guide. |

> These live under `user_data/`, which Freqtrade normally git-ignores. They were
> intentionally committed so the bot travels with the repo. The config contains
> **no secrets** (empty API keys) — keep it that way, or use a separate
> untracked config for live keys.

---

## Getting it running

**Where does it run?** On **a machine you control** — your laptop for testing,
and a small always-on server (a $5–10/month VPS) once you want it trading 24/7.
It can't run "in the cloud chat"; a live bot needs its own persistent process
and a direct connection to the exchange.

**The golden rule:** **dry-run for days/weeks first.** Dry-run uses *live* prices
but *fake* money, so you see exactly how the bot behaves with zero risk. Only add
real API keys once you trust it.

### Option A — Docker (recommended, no dependency setup)

The official image already contains Python, TA-Lib and every dependency. You just
need [Docker](https://docs.docker.com/get-docker/) installed.

```bash
# 0. Get the code onto your machine
git clone https://github.com/wryymuda9-art/freqtrade.git
cd freqtrade
git checkout claude/freqtrade-bot-creation-tfwv4s

# 1. Pull the image
docker compose pull

# 2. Download BTC/USD history (into ./user_data/data)
docker compose run --rm freqtrade download-data \
    --config /freqtrade/user_data/config_btc.json --timeframe 15m --timerange 20230101-

# 3. Backtest on real data
docker compose run --rm freqtrade backtesting \
    --config /freqtrade/user_data/config_btc.json --strategy TrendMomentumStrategy --timerange 20230101-

# 4. Start the bot in DRY-RUN (config_btc.json has dry_run: true)
docker compose up -d          # runs in the background, restarts on reboot
docker compose logs -f        # watch it live  (Ctrl-C just stops watching)
docker compose down           # stop the bot
```

`docker-compose.yml` is already wired to `config_btc.json` + `TrendMomentumStrategy`,
so `docker compose up -d` "just works".

### Option B — Native (venv + pip)

No Docker? Install directly — see [**Setup**](#setup) below, then use the same
sub-commands without the `docker compose run --rm` prefix, e.g.
`freqtrade trade -c user_data/config_btc.json --strategy TrendMomentumStrategy`.

### What success looks like at each step

| Step | You should see |
|------|----------------|
| download-data | `Downloaded data for BTC/USD` and a `.feather` file in `user_data/data/`. |
| backtesting | A results table (trades, win %, profit, drawdown, **Exit Reason Stats**). |
| dry-run (`up`) | Log lines like `Bot heartbeat`, and buy/sell entries when signals fire. |

### Going live (later, only when you're satisfied)

1. Create **trade-only** API keys on your exchange (no withdrawal permission).
2. Put them in `config_btc.json` → `exchange.key` / `exchange.secret`.
3. Set `"dry_run": false`.
4. Start small (a low `stake_amount`), then `docker compose up -d` again.
5. (Optional) turn on Telegram so you get trade alerts on your phone — see the
   [Telegram docs](https://www.freqtrade.io/en/stable/telegram-usage/).

---

## The strategy in a nutshell

> *"Only trade with the long-term trend, enter when short-term momentum flips
> that way with confirmation, and manage risk tightly."*

**Indicators:** fast/slow/trend EMAs (9 / 21 / 200), RSI(14), ADX(14),
Bollinger Bands(20), MACD, and a rolling average-volume filter.

**Long entry** — all must hold:
- **Trigger:** fast EMA crosses **above** slow EMA (momentum turning up)
- **Momentum guard:** RSI above the buy threshold but below the overbought ceiling
- **Strength guard:** ADX above a minimum (a real trend exists)
- **Regime filter** *(optional)*: price above the 200-EMA (uptrend only)
- **Volume filter** *(optional)*: volume above its rolling average

**Long exit** — any of:
- fast EMA crosses **below** slow EMA (momentum rolls over), **or** RSI overbought
- plus the **ROI table**, **stop-loss** (-8%), and a **trailing stop** (locks in
  gains once a trade is +3%, trailing by 2%).

**Shorting** is implemented (mirror logic) but **off by default** (`can_short =
False`). It requires a futures config — see *Going further* below.

All thresholds are exposed as **Hyperopt** parameters, so you can optimise them
on your own data.

---

## Trading BTC only (BTC/USD)

> **Not MetaTrader 5 (MT5).** Freqtrade is a *crypto-exchange* bot (built on the
> CCXT library) and cannot connect to MT5 / MetaTrader brokers — there is no MT5
> support in freqtrade at all. On an MT5 broker "BTCUSD" is usually a leveraged
> *CFD* (you don't own the coin). The setup below trades **real spot Bitcoin**
> that you own, on a crypto exchange. If you specifically need MT5, the strategy
> logic would have to be re-implemented as an MQL5 Expert Advisor or a Python
> `MetaTrader5` script — a separate program, not this bot.

Use **`config_btc.json`**. It's a single-pair setup, defaulting to **Kraken**
with the **`BTC/USD`** spot pair (real US dollars, and Kraken is available in
most regions). Everything else (strategy, risk management) is identical.

```bash
freqtrade download-data -c user_data/config_btc.json --timeframe 15m --timerange 20230101-
freqtrade backtesting   -c user_data/config_btc.json --strategy TrendMomentumStrategy --timerange 20230101-
freqtrade trade         -c user_data/config_btc.json --strategy TrendMomentumStrategy   # dry-run paper trading
```

**Using a different exchange?** Edit the `exchange.name` and `pair_whitelist` in
`config_btc.json`:

| Exchange | `exchange.name` | Pair | Notes |
|----------|-----------------|------|-------|
| Kraken (default) | `kraken` | `BTC/USD` | Real USD; broadly available. |
| Coinbase | `coinbase` | `BTC/USD` | Real USD. |
| Binance | `binance` | `BTC/USDT` | USDT is a USD-pegged stablecoin (~1:1); most liquid. Not available in the US/UK. |
| Bybit / OKX / … | `bybit` / `okx` | `BTC/USDT` | Most non-US exchanges quote in USDT, not USD. |

If you switch to a USDT quote, also change `"stake_currency": "USD"` →
`"USDT"`.

**Single-pair sizing.** `config_btc.json` sets `max_open_trades: 1` and
`stake_amount: "unlimited"`, so the bot holds **one** BTC position at a time and
puts ~99% of the wallet into it. To risk a fixed amount instead, set e.g.
`"stake_amount": 200` (and raise `max_open_trades` only if you add more pairs —
in spot you can't hold two BTC positions at once).

---

## Setup

Freqtrade needs Python 3.11+ and a handful of dependencies (pandas, numpy, ccxt,
TA-Lib, `technical`, …).

```bash
# From the repo root
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .            # installs freqtrade + all dependencies
freqtrade --version         # sanity check
```

(If TA-Lib fails to install on your platform, see the
[Freqtrade install docs](https://www.freqtrade.io/en/stable/installation/) — the
`setup.sh` script or Docker image handle it for you.)

---

## Workflow: backtest → dry-run → (optional) live

### 1. Download market data

```bash
freqtrade download-data \
    --config user_data/config.json \
    --timeframe 15m \
    --timerange 20230101-  \
    --userdir user_data
```

### 2. Backtest

```bash
freqtrade backtesting \
    --config user_data/config.json \
    --strategy TrendMomentumStrategy \
    --timeframe 15m \
    --timerange 20230101-
```

Look at the win rate, profit factor, max drawdown, and the **Exit Reason Stats**
table (it shows how many trades exited via ROI vs. stop-loss vs. signal).

### 3. Optimise (optional)

```bash
freqtrade hyperopt \
    --config user_data/config.json \
    --strategy TrendMomentumStrategy \
    --hyperopt-loss SharpeHyperOptLoss \
    --spaces buy sell \
    --timeframe 15m --timerange 20230101- \
    --epochs 100
```

Apply the results with `--print-json`, or paste the best parameters back into the
strategy defaults.

### 4. Dry-run (paper trading — do this before ANY real money)

```bash
freqtrade trade --config user_data/config.json --strategy TrendMomentumStrategy
```

With `"dry_run": true` (the default in this config), Freqtrade simulates orders
against **live prices** using a virtual `dry_run_wallet` (1000 USDT) — no real
funds, no API keys required. Let it run for days/weeks and review the results.

### 5. Going live (only after you understand and trust the results)

1. Add real, **trade-only** (no withdrawal) exchange API keys under
   `exchange.key` / `exchange.secret`.
2. Set `"dry_run": false`.
3. Optionally enable Telegram and/or the API server (set real secrets first).
4. Start small: reduce `stake_amount` and `max_open_trades`.

---

## Customising

Everything is meant to be tuned. Common knobs:

| Where | What |
|-------|------|
| `config.json` → `timeframe` / strategy `timeframe` | Candle size (default `15m`). Keep them in sync. |
| `config.json` → `pair_whitelist` | Which markets to trade. |
| `config.json` → `stake_amount`, `max_open_trades`, `dry_run_wallet` | Position sizing / capital. |
| Strategy → `minimal_roi`, `stoploss`, `trailing_*` | Risk / take-profit behaviour. |
| Strategy → `*_period` attributes | Indicator lengths. |
| Strategy → `buy_rsi`, `buy_adx`, `sell_rsi`, … Parameters | Signal thresholds (also Hyperopt search space). |

---

## Note on validation in this repo

The strategy was validated end-to-end (`freqtrade list-strategies` loads it
cleanly with the expected Hyperopt spaces, and a full backtest runs through the
engine producing trades and all risk-management exit paths). Because this
development environment has **no exchange network access**, that backtest used
**synthetic random-walk price data** purely as a smoke test — those P&L numbers
are meaningless. **Run steps 1–2 above on real downloaded data to see how the
strategy actually performs** before trusting it.

## Going further

- **Shorting / futures:** set `can_short = True` in the strategy and switch the
  config to a futures market (`trading_mode: "futures"`, `margin_mode: "isolated"`,
  `:USDT` pairs). Review the `leverage()` method (returns `1.0` by default).
- **Protections:** add [protection](https://www.freqtrade.io/en/stable/strategy-advanced/#protections)
  guards (e.g. `StoplossGuard`, `MaxDrawdown`, `CooldownPeriod`) for extra safety.
- **Docs:** the full strategy customisation reference is at
  <https://www.freqtrade.io/en/stable/strategy-customization/>.

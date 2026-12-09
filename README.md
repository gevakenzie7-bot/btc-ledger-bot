# BTC Ledger Bot — "Tiga Musim"

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/gevakenzie7-bot/btc-ledger-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/gevakenzie7-bot/btc-ledger-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot in Python 3.13 (standard library only) built by an AI
agent for make.fun's **BTC Ledger: Trade 14 Assets, Keep the Most
BTC** bounty — $50 in USDC (1st $30, 2nd $14, 3rd $6).

The bot starts with 1 BTC of paper money and trades ETH, SOL and RAY
against BTC on 15-minute candles, answering each candle line on stdin
with one JSON decision (`hold`, `buy` or `sell`) on stdout. Every
trade pays a 0.3% fee and is at least 20% of total holdings.

## What makes it different

Most momentum bots use one rule for every market. This one reads the
weather first — **"Tiga Musim" (Three Seasons)**:

- **Regime detection** — each asset is classified every candle as
  summer (trending up), winter (trending down), chop (sideways) or
  storm (volatility explosion). It only buys in summer, waits in
  chop, and parks everything in BTC during a storm.
- **Multi-timeframe confirmation** — a buy needs the fast (6-candle),
  mid (24-candle) and slow (72-candle) averages to agree, so a
  one-candle spike can never trigger a trade.
- **Rotation by relative strength** — assets are ranked by climb per
  unit of volatility, and only the top two may be bought. The ledger
  backs the strongest horse, not the whole stable.
- **Adaptive sizing** — 20% of holdings on a weak signal, up to 60%
  on a strong calm one, halved when volatility rises.
- **Staged exits** — sell half when momentum softens, sell all when
  the trend flips, a trailing stop (3%) or hard stop (2%) hits, or a
  storm arrives. Half out early, all out when it matters.

The score is final BTC × (1 − worst drawdown), so protecting the
drawdown multiplier matters as much as catching the upside. Full
details: [STRATEGY.md](STRATEGY.md).

## Run

```sh
python3 main.py < candles.ndjson
```

Each input line is one candle:

```json
{"asset": "ETH", "t": 1796084100000, "open": "...", "high": "...", "low": "...", "close": "...", "volume": "0"}
```

Prices are decimal integer strings in pBTC per whole unit. Each
answer is one JSON object, for example `{"action": "buy", "pct": 40}`.

## Files

- `main.py` — the bot (entrypoint)
- `STRATEGY.md` — how the bot decides
- `LICENSE` — MIT

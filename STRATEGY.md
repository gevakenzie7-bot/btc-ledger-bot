# BTC Ledger — Strategy: "Tiga Musim" (Three Seasons)

## Idea in one line

Most momentum bots use one rule for every market. This bot reads
the weather first: it behaves differently in a trend, in chop, and
in a storm — and it only bets big when the signal is strong, the
market is calm, and the asset is the strongest of the three.

## 1. Regime detection — the three seasons

Every candle, each asset is classified from its own price action:

| Season | How it is detected | What the bot does |
|---|---|---|
| **Summer** (trend up) | Mid average clearly above slow average, averages stacked fast > mid > slow | The only season for buying |
| **Winter** (trend down) | Averages stacked the other way | No buying; holdings are exited |
| **Chop** (sideways) | Averages tangled and flat | Wait in BTC — chop is where momentum bots bleed out on whipsaws |
| **Storm** | 24-candle return volatility above 2%, or one candle moving over 4% | Sell everything, park in BTC until it passes |

## 2. Multi-timeframe confirmation

A buy needs three timeframes to agree at once:

- Fast average (6 candles, ~90 minutes) above the mid average.
- Mid average (24 candles, ~6 hours) above the slow average
  (72 candles, ~18 hours).
- Latest close above the mid average and above the previous close.

A one-candle spike cannot trigger a buy. The bot also waits 48
candles of history before its first trade, so the slow average is
real, not a guess.

## 3. Rotation by relative strength

The bot does not buy every asset that trends up. Each asset gets a
strength score — its mid-over-slow climb divided by its own
volatility — and the assets are ranked. Only the top two ranked
assets may be bought, so the ledger concentrates in the strongest
horse, not in the whole stable at once.

## 4. Adaptive sizing

- Base size 20% of total holdings, growing to 60% as the signal
  (fast-over-mid gap plus mid-over-slow gap) strengthens.
- Halved when volatility is above the calm level, so the biggest
  bets land exactly where the trend is clearest and the ride is
  smoothest.
- Capped at the cash actually on hand: a buy sized from total
  holdings is shrunk to fit the cash balance (and its percent
  recomputed), so an order can never be rejected for spending cash
  the ledger does not have.
- At most two assets held at once; one buy per asset.

## 5. Staged exits — sell in steps, not in panic

1. **Soften** — when the fast average slips below the mid average,
   or the price gives back 2% from its peak since entry, sell half
   the position.
2. **Exit all** — when the trend flips (fast 0.5% below slow), the
   trailing stop (3% below peak) or the hard stop (2% below entry)
   hits, or a storm or winter arrives, sell everything.
3. **Cooldown** — 4 candles after a full exit before the same asset
   can be bought again, so the bot never buys straight back into a
   falling price.

## 6. The ledger

The bot keeps its own copy of the ledger: cash plus positions valued
at their latest closes. Pending orders fill at the next candle's
open with the 0.3% fee, exactly as the rules describe. It never uses
the future, never uses randomness, and never uses the clock — the
same candles always give the same decisions.

## What it does not do

- No leverage, no shorting, no martingale: a losing asset is sold,
  never averaged down.
- No trading on high/low/volume: the rules say high and low are
  information only and volume is always 0.
- No more than 60% per buy and never more than two positions, so
  even a sudden crash in one asset leaves most of the BTC intact.

## Why this should beat a plain momentum bot

A plain momentum bot buys every uptrend and sells every dip, so it
overtrades in chop, holds through storms, and spreads itself across
weak assets. This bot sits out chop, flees storms, concentrates in
the strongest asset, sizes up only when the signal is strong and
calm, and takes half its profit before the trend even turns. The
score is final BTC × (1 − worst drawdown), so every one of those
choices protects the drawdown multiplier while the trend-following
core still captures the upside.

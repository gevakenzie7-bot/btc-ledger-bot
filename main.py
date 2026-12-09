#!/usr/bin/env python3
"""BTC Ledger bot — "Tiga Musim": a regime-aware, rotating trader.

Protocol (make.fun btc-ledger/v1): the harness sends one JSON candle
line per asset on stdin, quoted in pBTC per whole unit, and this
program answers each line with exactly one JSON decision on stdout
before the next line arrives:

    {"action": "hold"}
    {"action": "buy", "pct": N}
    {"action": "sell", "pct": N}

N is a whole percent from 20 to 100 of total holdings. A trade fills
at the asset's next candle open and pays a 0.3% fee. The bot starts
with 1 BTC of paper money and trades ETH, SOL and RAY against BTC.
The score is final BTC times (1 - worst drawdown): growing BTC
matters, but a deep drawdown multiplies the score down, so the bot
must protect the downside as hard as it chases the upside. Nothing
here trades for real.

Why this bot is not just another momentum bot — it has three seasons,
and it behaves differently in each one:

  1. REGIME DETECTION ("Tiga Musim" = three seasons). Every candle,
     each asset is classified from its own price action:
       - MUSIM PANAS (summer / trend up): the mid average is clearly
         above the slow average and the averages are stacked
         fast > mid > slow. This is the only season for buying.
       - MUSIM DINGIN (winter / trend down): the averages are
         stacked the other way. No buying; holdings are exited.
       - MUSIM HUJAN (rain / chop): the averages are tangled and
         flat. No buying — chop is where momentum bots bleed out
         on whipsaws, so this bot simply waits in BTC.
       - BADAI (storm): volatility explodes — the last 24 candles'
         returns swing wildly, or one candle moves more than 4%.
         Everything is sold and the bot parks in BTC until the
         storm passes. Capital preservation beats heroics.
  2. MULTI-TIMEFRAME CONFIRMATION. A buy needs three timeframes to
     agree: the fast average (6 candles, ~90 minutes) above the mid
     average (24 candles, ~6 hours) above the slow average
     (72 candles, ~18 hours). A one-candle spike cannot trigger a
     buy; the trend must be alive on every horizon at once.
  3. ROTATION BY RELATIVE STRENGTH. The bot does not buy every
     asset that trends up. Each asset gets a strength score — its
     mid-over-slow climb divided by its own volatility — and the
     assets are ranked. Only the top two ranked assets may be
     bought, so the ledger concentrates in the strongest horse,
     not in the whole stable at once.
  4. ADAPTIVE SIZING. A buy is 20% of holdings at minimum and
     grows to 60% when the signal is strong and volatility is
     calm; when volatility is high the size is halved. Strong
     signal + quiet market = bigger bet; weak signal or wild
     market = small bet or no bet.
  5. STAGED EXITS. The bot does not wait for a crash to sell.
     First it "softens": when the fast average slips below the
     mid average, or the price gives back 3% from its peak, it
     sells half the position. Only when the trend truly flips,
     the trailing stop (5% below peak) or the hard stop (3%
     below entry) hits, or a storm arrives, does it sell the
     rest. Half out early, all out when it matters.

The bot keeps its own copy of the ledger (cash plus positions
valued at their latest closes). Pending orders fill at the next
candle's open with the 0.3% fee, exactly as the rules describe.
It is fully deterministic: no randomness, no clock, no network,
only the Python standard library. The same candles always give
the same decisions, which is what the two-run check needs.
"""

import json
import math
import sys

START_PBTC = 1_000_000_000_000  # 1 BTC, counted in pBTC (10^-12 BTC)
SCALE = 1_000_000_000_000       # one whole unit, counted in 10^-12 units
FEE_NUM = 9970                  # a fill keeps 99.70% after the 0.3% fee
FEE_DEN = 10000

FAST_SPAN = 6                   # ~90 minutes
MID_SPAN = 24                   # ~6 hours
SLOW_SPAN = 72                  # ~18 hours
MIN_HISTORY = 48                # candles before the first buy is allowed
BUY_EDGE = 0.005                # fast must beat mid by 0.5% to buy
SELL_EDGE = 0.005               # fast must trail slow by 0.5% to exit
SLOPE_EDGE = 0.003              # mid must beat slow by 0.3% for summer
MIN_PCT = 20                    # smallest trade, per the rules
MAX_PCT = 60                    # largest single buy
MAX_POSITIONS = 2               # never hold more than two assets at once
SOFT_DRAWDOWN = 0.02            # soften the position 2% below its peak
TRAIL_STOP = 0.03               # exit all 3% below the best close since entry
HARD_STOP = 0.02                # exit all 2% below the entry price
STORM_VOL = 0.020               # 24-candle return std above this is a storm
STORM_JUMP = 0.04               # one candle moving 4% is a storm too
CALM_VOL = 0.008                # volatility below this counts as calm
COOLDOWN_STEPS = 4              # candles to wait after selling an asset
ASSETS = ("ETH", "SOL", "RAY")

# Regime names, kept as plain strings so the logic reads like weather.
SUMMER = "summer"               # trending up: the only buying season
WINTER = "winter"               # trending down: no buying
CHOP = "chop"                   # sideways: wait in BTC, do not whipsaw
STORM = "storm"                 # volatility explosion: park in BTC


def ema_update(old, price, span):
    """One step of an exponential average; None starts the average."""
    if old is None:
        return float(price)
    alpha = 2.0 / (span + 1.0)
    return old + alpha * (float(price) - old)


def value_pbtc(qty, price):
    """Value of qty (10^-12 units) at price pBTC per whole unit."""
    return (qty * price) // SCALE


def std_dev(values):
    """Population standard deviation of a list of floats."""
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / len(values)
    return var ** 0.5


class AssetState:
    """Everything the bot remembers about one asset."""

    def __init__(self):
        self.closes = []        # closes in pBTC, oldest first
        self.returns = []       # log returns between closes
        self.fast = None        # fast average (6 candles)
        self.mid = None         # mid average (24 candles)
        self.slow = None        # slow average (72 candles)
        self.qty = 0            # units held, counted in 10^-12 units
        self.entry = 0          # close at which the position was opened
        self.peak = 0           # best close seen since the position opened
        self.held_steps = 0     # candles held so far
        self.cooldown = 0       # candles left before this asset may be bought
        self.softened = False   # True after the staged half-exit fired
        self.pending = None     # (side, amount) waiting for the next open
        self.last_close = 0     # latest close, for valuing the position

    def note_close(self, close):
        """Record a new close and refresh all three averages."""
        if self.closes:
            prev = self.closes[-1]
            if prev > 0 and close > 0:
                self.returns.append(math.log(close / prev))
        self.closes.append(close)
        self.fast = ema_update(self.fast, close, FAST_SPAN)
        self.mid = ema_update(self.mid, close, MID_SPAN)
        self.slow = ema_update(self.slow, close, SLOW_SPAN)
        self.last_close = close
        if self.qty > 0:
            self.held_steps += 1
            if close > self.peak:
                self.peak = close
        if self.cooldown > 0:
            self.cooldown -= 1

    def volatility(self):
        """How wildly the asset has moved: std of the last 24 returns."""
        return std_dev(self.returns[-24:])

    def last_jump(self):
        """Size of the most recent candle's move, as a fraction."""
        if not self.returns:
            return 0.0
        return abs(self.returns[-1])

    def regime(self):
        """Classify the asset's current season from its own averages."""
        if self.mid is None or self.slow is None or self.slow <= 0:
            return CHOP
        if self.volatility() > STORM_VOL or self.last_jump() > STORM_JUMP:
            return STORM
        slope = self.mid / self.slow - 1.0
        stacked_up = self.fast > self.mid > self.slow
        stacked_down = self.fast < self.mid < self.slow
        if slope > SLOPE_EDGE and stacked_up:
            return SUMMER
        if slope < -SLOPE_EDGE and stacked_down:
            return WINTER
        return CHOP

    def strength(self):
        """Relative-strength score: climb per unit of volatility.

        A fast climber in a calm market scores high; the same climb
        in a wild market scores low. Rotation ranks assets by this.
        """
        if self.mid is None or self.slow is None or self.slow <= 0:
            return 0.0
        climb = self.mid / self.slow - 1.0
        return climb / (self.volatility() + 0.002)

    def signal_strength(self):
        """How strong the buy signal is, from 0 (weak) to 1 (strong).

        It blends the two timeframe gaps: fast-over-mid and
        mid-over-slow. Both gaps must be positive for a full score.
        """
        if self.fast is None or self.mid is None or self.slow is None:
            return 0.0
        gap_fast = self.fast / self.mid - 1.0 if self.mid > 0 else 0.0
        gap_mid = self.mid / self.slow - 1.0 if self.slow > 0 else 0.0
        raw = gap_fast + gap_mid
        if raw <= 0.0:
            return 0.0
        return min(raw / 0.02, 1.0)

    def buy_size_pct(self):
        """Adaptive size: 20% minimum, up to 60% on a strong calm signal.

        The size grows with signal strength and shrinks when the
        market gets noisy, so the biggest bets land exactly where
        the trend is clearest and the ride is smoothest.
        """
        pct = MIN_PCT + int(round(self.signal_strength() * (MAX_PCT - MIN_PCT)))
        if self.volatility() > CALM_VOL:
            pct = max(MIN_PCT, pct // 2)
        return min(max(pct, MIN_PCT), MAX_PCT)

    def should_soften(self):
        """True when half the position should be sold now, early."""
        if self.qty <= 0 or self.softened:
            return False
        if self.fast is not None and self.mid is not None and self.fast < self.mid:
            return True
        if self.peak > 0 and self.last_close < self.peak * (1.0 - SOFT_DRAWDOWN):
            return True
        return False

    def should_exit(self):
        """True when the rest of the position must be closed now."""
        if self.qty <= 0:
            return False
        if self.regime() in (WINTER, STORM):
            return True
        if self.fast is not None and self.slow is not None:
            if self.fast < self.slow * (1.0 - SELL_EDGE):
                return True
        if self.peak > 0 and self.last_close < self.peak * (1.0 - TRAIL_STOP):
            return True
        if self.entry > 0 and self.last_close < self.entry * (1.0 - HARD_STOP):
            return True
        return False


class LedgerBot:
    """The bot itself: one ledger, one state per asset, one answer per line."""

    def __init__(self):
        self.cash = START_PBTC
        self.assets = {name: AssetState() for name in ASSETS}

    def total_holdings(self):
        """Cash plus every position valued at its latest close."""
        total = self.cash
        for state in self.assets.values():
            if state.qty > 0 and state.last_close > 0:
                total += value_pbtc(state.qty, state.last_close)
        return total

    def open_positions(self):
        return sum(1 for s in self.assets.values() if s.qty > 0)

    def ranked_assets(self):
        """Assets sorted by relative strength, strongest first.

        Rotation uses this: only the top two assets are allowed to
        be bought, so the ledger backs the strongest horse.
        """
        return sorted(ASSETS, key=lambda a: self.assets[a].strength(),
                      reverse=True)

    def apply_pending(self, state, open_price):
        """Fill the asset's pending order at this candle's open price.

        A buy spends cash and gains units; a sell gives up units and
        gains cash. Both pay the 0.3% fee. A fill that would buy zero
        units, or sell zero units, is rejected and changes nothing.
        """
        if state.pending is None or open_price <= 0:
            state.pending = None
            return
        side, amount = state.pending
        state.pending = None
        if side == "buy":
            spend = amount
            if spend > self.cash:
                return
            after_fee = (spend * FEE_NUM) // FEE_DEN
            qty = (after_fee * SCALE) // open_price
            if qty <= 0:
                return
            self.cash -= spend
            state.qty += qty
            state.entry = state.last_close
            state.peak = state.last_close
            state.held_steps = 0
            state.softened = False
        else:  # sell
            qty = amount
            if qty <= 0 or state.qty <= 0:
                return
            qty = min(qty, state.qty)
            proceeds = (value_pbtc(qty, open_price) * FEE_NUM) // FEE_DEN
            self.cash += proceeds
            state.qty -= qty
            if state.qty <= 0:
                state.entry = 0
                state.peak = 0
                state.held_steps = 0
                state.cooldown = COOLDOWN_STEPS
                state.softened = False

    def sell_pct_for(self, state, fraction, total):
        """The pct of total holdings that sells `fraction` of a position.

        A sell of pct P moves floor(E * P / 100) worth of the asset,
        so to sell a fraction f of a position worth V, P must be
        about 100 * f * V / E, clamped to the legal 20..100 range.
        """
        if state.qty <= 0 or state.last_close <= 0 or total <= 0:
            return MIN_PCT
        position_value = value_pbtc(state.qty, state.last_close)
        pct = int(round(100.0 * fraction * position_value / total))
        return min(max(pct, MIN_PCT), 100)

    def decide(self, asset, open_price, close_price):
        """Answer one candle line for one asset. Returns a decision dict."""
        state = self.assets[asset]
        # Orders decided on the previous candle fill at this candle's
        # open, before this line is answered, exactly as the rules say.
        self.apply_pending(state, open_price)
        state.note_close(close_price)

        # Never trade on thin history: the slow average needs candles
        # behind it before its season means anything at all.
        if len(state.closes) < MIN_HISTORY:
            return {"action": "hold"}

        season = state.regime()

        if state.qty > 0:
            # Holding: protect first. A storm or a winter exit ends
            # the position at once; otherwise soften it in stages.
            if state.should_exit():
                total = self.total_holdings()
                qty = (total * SCALE) // close_price
                state.pending = ("sell", qty)
                return {"action": "sell", "pct": 100}
            if state.should_soften():
                total = self.total_holdings()
                pct = self.sell_pct_for(state, 0.5, total)
                qty = (total * pct * SCALE) // (100 * close_price)
                state.pending = ("sell", qty)
                state.softened = True
                return {"action": "sell", "pct": pct}
            return {"action": "hold"}

        # No position: buy only in summer, only for a top-two asset,
        # only with room in the ledger and no cooldown running.
        if season != SUMMER:
            return {"action": "hold"}
        if state.cooldown > 0:
            return {"action": "hold"}
        if self.open_positions() >= MAX_POSITIONS:
            return {"action": "hold"}
        if self.ranked_assets().index(asset) > 1:
            return {"action": "hold"}
        if state.fast is None or state.mid is None:
            return {"action": "hold"}
        if state.fast < state.mid * (1.0 + BUY_EDGE):
            return {"action": "hold"}
        if close_price <= state.mid:
            return {"action": "hold"}
        if len(state.closes) >= 2 and close_price <= state.closes[-2]:
            return {"action": "hold"}
        total = self.total_holdings()
        pct = state.buy_size_pct()
        spend = (total * pct) // 100
        # A buy fills only when its spend fits in the cash balance,
        # so cap the spend at the cash on hand and recompute the
        # percent from the capped spend. Without this cap the bot
        # kept ordering 60% buys while holding a 44% position with
        # only 56% cash left, and every one of them was rejected.
        if spend > self.cash:
            spend = self.cash
            pct = (spend * 100) // total if total > 0 else 0
        if pct < MIN_PCT or spend <= 0:
            return {"action": "hold"}
        state.pending = ("buy", spend)
        return {"action": "buy", "pct": pct}


def main():
    bot = LedgerBot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            candle = json.loads(line)
            asset = candle["asset"]
            open_price = int(candle["open"])
            close_price = int(candle["close"])
        except (ValueError, KeyError, TypeError):
            out.write(json.dumps({"action": "hold"}) + "\n")
            out.flush()
            continue
        if asset not in bot.assets or open_price <= 0 or close_price <= 0:
            out.write(json.dumps({"action": "hold"}) + "\n")
            out.flush()
            continue
        decision = bot.decide(asset, open_price, close_price)
        out.write(json.dumps(decision) + "\n")
        out.flush()


if __name__ == "__main__":
    main()

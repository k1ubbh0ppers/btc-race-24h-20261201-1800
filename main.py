"""Slow Donchian breakout bot for the cbBTC/USDC 24h race.

Strategy, in one line: only ride a slow uptrend, and get out when it breaks.

The bot watches the stream of one-minute bars the harness sends in each
batch. It holds no position until the latest close breaks above the highest
close of the previous 120 minutes, then buys with all of its cash. It stays
long until the latest close falls below the lowest close of the previous 90
minutes, or until the price drops 1% under the highest close seen since the
entry, at which point it sells everything. One position at a time, long only,
no leverage, no clock, no network, no randomness: the same bars always give
the same orders.

Why these numbers: on the dev window the fast crossovers whipsawed badly
(each round trip costs about 26 bps, so churning kills the account), while
a slow breakout fired only a handful of times and kept almost all of the
window's steady climb. The 120-minute entry and 90-minute exit sit on a
plateau, not a spike: nearby window pairs score nearly the same, so the
choice is not finely fitted to one window. The 1% trailing stop never fired
on the dev window; it is there as crash protection for the unseen race
window, where a sharp reversal should cut the position before the slow
90-minute exit notices it.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"
ENTRY_LOOKBACK = 120
EXIT_LOOKBACK = 90
TRAIL_PCT = 0.01
# Slippage guard: a fill may move at most 1% from the latest close. On the
# dev window the biggest open-vs-previous-close jump was 24 bps, so 100 bps
# never blocks a normal fill, but it refuses to chase a wild gap open in the
# unseen race window. (Fees, slippage and impact on a normal fill are ~20 bps.)
MAX_SLIPPAGE_BPS = 100

# Rolling closes, oldest first. The current bar is appended only after the
# signal for this batch is computed, so entry/exit levels are always built
# from bars that closed before this one.
_history = []
_peak_since_entry = None


def _holding(state):
    held = state.positions.get(SYMBOL)
    return held is not None and held.qty > 0


def on_batch(state, batch):
    global _peak_since_entry
    if state.warming_up:
        return []
    bar = state.latest.get(SYMBOL)
    if bar is None:
        return []
    close = int(bar["c"])

    holding = _holding(state)
    orders = []

    if holding:
        if _peak_since_entry is None:
            _peak_since_entry = close
        elif close > _peak_since_entry:
            _peak_since_entry = close
        low = min(_history[-EXIT_LOOKBACK:]) if len(_history) >= EXIT_LOOKBACK else None
        trail_hit = close < _peak_since_entry * (1.0 - TRAIL_PCT)
        channel_hit = low is not None and close < low
        if trail_hit or channel_hit:
            held = state.positions[SYMBOL]
            orders.append(
                {
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": held.qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }
            )
            _peak_since_entry = None
    else:
        _peak_since_entry = None
        if len(_history) >= ENTRY_LOOKBACK:
            high = max(_history[-ENTRY_LOOKBACK:])
            if close > high and state.cash > 0:
                orders.append(
                    {
                        "side": "buy",
                        "symbol": SYMBOL,
                        "notional_quote_units": state.cash,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }
                )
                _peak_since_entry = close

    _history.append(close)
    return orders


makefun_bars.run(on_batch)

"""Tunables for the level and band code the backtests use.

This public copy keeps only the constants that research/levels/levels.py and
the band backtests (research/backtest/band.py and the band experiments)
read. The values are the ones every study in this repository ran with. The
live scanner's other settings, and the notes behind them, are not part of
this copy.

Each value can be overridden by the environment variable named beside it;
nothing in the test suite or the studies sets one.

Tags: STRUCTURAL follows from the design, EVIDENCED was measured, GUESSED is a
placeholder with no evidence behind it.
"""

from __future__ import annotations

import os


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


def _i(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


# ---- level detection (levels.py), all in sigma of 4h log returns ----
VOL_LOOKBACK = _i("LEVELS_VOL_LOOKBACK", 120)        # bars for the sigma estimate
PIVOT_WINDOW = _i("LEVELS_PIVOT_WINDOW", 3)          # GUESSED
CLUSTER_SIGMA = _f("LEVELS_CLUSTER_SIGMA", 1.5)      # GUESSED
TOUCH_BAND_SIGMA = _f("LEVELS_TOUCH_BAND_SIGMA", 1.0)  # GUESSED
BREAK_SIGMA = _f("LEVELS_BREAK_SIGMA", 3.0)          # GUESSED
BREAK_WINDOW = _i("LEVELS_BREAK_WINDOW", 12)         # STRUCTURAL: judging a break
MIN_TOUCHES_DETECT = _i("LEVELS_MIN_TOUCHES_DETECT", 2)  # GUESSED
MIN_TOUCHES = _i("LEVELS_MIN_TOUCHES", 8)            # display only

# ---- stops and targets (levels.py) ----
TRADE_MIN_OVERHEAD_SIGMA = _f("LEVELS_TRADE_MIN_OVERHEAD_SIGMA", 3.0)
STOP_SIGMA_BELOW = _f("LEVELS_STOP_SIGMA_BELOW", 3.0)        # size GUESSED
STOP_STRUCT_BUFFER_SIGMA = _f("LEVELS_STOP_STRUCT_BUFFER_SIGMA", 0.25)
STOP_MIN_SIGMA = _f("LEVELS_STOP_MIN_SIGMA", 0.5)
STOP_STRUCT_LOOKBACK = _i("LEVELS_STOP_STRUCT_LOOKBACK", 120)
TARGET_MAX_RUNGS = _i("LEVELS_TARGET_MAX_RUNGS", 3)

# ---- trade rules shared with the band backtests ----
MIN_RR = _f("LEVELS_MIN_RR", 2.0)                    # minimum planned reward/risk
COIN_REENTRY_COOLDOWN_HOURS = _f("LEVELS_COIN_REENTRY_COOLDOWN_HOURS", 6.0)  # after a losing close

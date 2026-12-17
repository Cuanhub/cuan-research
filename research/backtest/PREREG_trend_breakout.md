# Pre-registration: a breakout sleeve beside the trend book

Written BEFORE any breakout book is run. Idea #9 under
research/program/PROGRAM.md: discovery on P&L days up to 2025-11-30; the
year from 2025-12-01 is locked for one final exam. Nothing below changes
after results exist; a change made after the null calibration is a dated
amendment made before the real run.

## Grounding

- 2026-12-08: round 2's second idea. Trend-following is the one family
  with evidence in this ledger; channel breakouts (the 55/20-day rule) are
  the other classic way to follow trends. If the two signals enter and
  exit at different times, a 50/50 blend could be smoother than either.
- Disclosed doubts: H-WIDE (#23) found more of the same trend adds little,
  and two trend signals on the same ten coins are likely 0.7-0.9
  correlated. Expectation, stated in advance: not established.

## Data and books

The H-WIDE archive, unchanged. BASE: the live rule on the ten live coins,
as in PREREG_trend_volman.md.

**BO (breakout)**, on the same coins, from closes up to and including the
decision day t. Per coin a state in {-1, 0, +1}:
- flat or short -> long when C_t is above the highest close of the 55 days
  before t; flat or long -> short when C_t is below the lowest of those 55;
- long -> flat when C_t is below the lowest close of the 20 days before t;
  short -> flat when C_t is above the highest of those 20.
Weight = state x (50% / the coin's 30-day volatility) / the number of
eligible coins, capped at 2 / that number: the live rule's sizing and
eligibility (trend_daily.features), with the breakout state in place of
the mean of signs. Same engine as BASE (trend_exits.run with BASE).

**MIX** = 0.5 x BASE's daily net + 0.5 x BO's daily net.

## The test

Statistic: Sharpe(MIX) - Sharpe(BASE), annualised, on BASE's discovery days
(from 2020-01-01 to 2025-11-30). p: a paired circular block bootstrap
(28-day blocks, B = 10,000, seed 20261223), two-sided, centred on the
observed difference. One hypothesis, alpha 0.05.

**Better** only with all of: p < 0.05 and a positive difference; positive
in both halves; positive with harsh fills (14.32 bps a trade, stop
slippage doubled, in both books); both neighbours positive (BO with
40/20 and 80/40 channels); positive on the point-in-time top-25 universe
(H-WIDE's WIDE as BASE, and BO on the same universe); MIX's mean return
positive. **Worse** if p < 0.05 and negative. Otherwise
**not established**.

If better: the final exam, once: the same statistic on the locked year must
be positive with one-sided p < 0.05.

## Null calibration, first

20 trend-free versions (trend_exits.null_ohlc, seed 20261224). At most 2 of
20 may produce a "better".

## Reported beside the test (descriptive)

BO's own return, volatility, Sharpe and worst drawdown; the correlation of
BO and BASE; MIX's figures; the share of days BO is flat; results by year.

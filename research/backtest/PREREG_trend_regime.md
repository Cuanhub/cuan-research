# Pre-registration: regime filters on the trend book

Written BEFORE any filtered book is run. Idea #6 under
research/program/PROGRAM.md: discovery on P&L days up to 2025-11-30; the
year from 2025-12-01 is locked for one final exam. Nothing below changes
after results exist; a change made after the null calibration is a dated
amendment made before the real run.

## Grounding

- 2026-12-08: the queue's next idea, ranked last on prior evidence and
  cheap to test. Two common beliefs: trade with the big trend only (BTC
  above or below its 200-day average), and stay out of choppy markets.
- Disclosed doubts: (1) the trend book's own 14/28/56-day signal already
  follows trend, so a slower trend filter mostly removes early entries
  near turns, which is where a trend book makes its money; (2) a chop
  filter removes days before knowing they were choppy; (3) the queue ranks
  this idea's prior as weak. Expectation, stated in advance: not
  established.

## Data and the base book

The H-WIDE archive, unchanged. BASE: the live rule on the ten live coins,
exactly as in PREREG_trend_volman.md (trend_wide.fixed with TEN,
trend_wide.targets, trend_exits.run with BASE: 25% band, 25% disaster stop
reset each pass, 9.32 bps a trade, longs pay 3 bps a day).

## The two filters

Both use BTC's closes up to and including the decision day t only, and
multiply BASE's targets before the engine, so the band, the stop and
costs act on the filtered positions.

- **RF1 (direction)**: the regime is +1 when BTC's close is above its
  200-day simple average (200 closes ending at t), -1 when below. A target
  whose sign differs from the regime is set to 0. Before 200 closes exist,
  no filter.
- **RF2 (choppiness)**: BTC's efficiency ratio over 30 days,
  ER_t = |C_t - C_{t-30}| / (the sum of |C_i - C_{i-1}| for i = t-29..t).
  All targets are set to 0 on a day when ER_t is below the median of every
  earlier ER (expanding). Before 90 earlier ER values exist, no filter.

## The test

Statistic for each of RF1, RF2: Sharpe(RFk) - Sharpe(BASE), annualised, on
the same discovery days (BASE's first P&L day, from 2020-01-01, to
2025-11-30). p: a paired circular block bootstrap (28-day blocks,
B = 10,000, seed 20261218), two-sided, centred on the observed difference.
Holm across the two.

**Better** only with all of: Holm p < 0.05 and a positive difference;
positive in both halves; positive with harsh fills (14.32 bps a trade,
stop slippage doubled); both neighbours positive (RF1: 150- and 250-day
averages; RF2: 20- and 60-day ratios); positive on the point-in-time
top-25 universe of H-WIDE (the hindsight check); the filtered book's mean
return positive. **Worse** if Holm p < 0.05 and negative. Otherwise
**not established**.

If better: the final exam, once: the same statistic on the locked year must
be positive with one-sided p < 0.05.

## Null calibration, first

20 trend-free versions (trend_exits.null_ohlc, seed 20261219); the filters
are computed from each version's own BTC. At most 2 of 20 may produce a
"better" for either hypothesis.

## Reported beside the test (descriptive)

Each book's return, volatility, Sharpe and worst drawdown; the share of
days each filter is active and the share of BASE's gross exposure it
removes; results by year.

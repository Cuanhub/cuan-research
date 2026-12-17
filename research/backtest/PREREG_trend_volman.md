# Pre-registration: volatility-managed trend

Written BEFORE any volatility-managed book is run. Idea #2 under
research/program/PROGRAM.md: discovery on P&L days up to 2025-11-30; the
year from 2025-12-01 is locked for one final exam. Nothing below changes
after results exist; a change made after the null calibration is a dated
amendment made before the real run.

## Grounding

- 2026-12-05: H-WIDE (ledger #23) found more coins worse, not better. The
  next cheapest lever on the one edge we have is timing its size.
- Prior evidence: scaling a momentum or trend factor by the inverse of its
  own recent volatility raised its Sharpe in equities and futures (Barroso &
  Santa-Clara 2015; Moreira & Muir 2017), because volatility clusters and
  high volatility does not bring proportionately higher returns. Disclosed
  doubts: (1) the live rule already scales each coin by its own 30-day
  volatility, so part of the effect is already in; (2) later work (Cederburg
  et al. 2020) finds the gain fragile out of sample; (3) crypto trend often
  pays most in its most volatile weeks, which this would shrink.
  Expectation, stated in advance: not established.

## Data

The H-WIDE archive (research/backtest/experiments/trend_wide, Binance USD-M
daily, checksummed, Amendment 1 holes filled), unchanged.

## The books

- **BASE**: the live rule on the ten live coins (trend_wide.fixed with TEN,
  trend_wide.targets, trend_exits.run with BASE: 25% band, 25% disaster
  stop reset each pass, 9.32 bps a trade, longs pay 3 bps a day).
- The scale: on each decision day t, s_t = the standard deviation of BASE's
  daily net returns over the 30 P&L days ending at t's close, annualised by
  sqrt(365); the target s*_t = the median of s over every earlier day
  (expanding, from the first s). Before 90 values of s exist, m_t = 1.
- **VM1** (Barroso-style): BASE's targets x m_t, m_t = min(2, s*_t / s_t).
- **VM2** (Moreira-Muir-style): BASE's targets x m_t, m_t = min(2, (s*_t / s_t)^2).

The scaled targets go through the same engine, so the band, the stop and
costs act on the scaled positions. m_t uses returns up to t's close only.

## The test

Statistic for each of VM1, VM2: Sharpe(VMk) - Sharpe(BASE), annualised, on
the same discovery days (BASE's first P&L day, from 2020-01-01, to
2025-11-30). p: a paired circular block bootstrap (28-day blocks,
B = 10,000, seed 20261210), two-sided, centred on the observed difference.
Holm across the two.

**Better** only with all of: Holm p < 0.05 and a positive difference;
positive in both halves of the discovery days; positive with harsh fills
(14.32 bps a trade, stop slippage doubled); both neighbours positive (20-
and 60-day volatility windows); positive on the point-in-time top-25
universe of H-WIDE (the hindsight check); the managed book's mean return
positive. **Worse** if Holm p < 0.05 and negative. Otherwise
**not established**.

If better: the final exam, once: the same statistic on the locked year must
be positive with one-sided p < 0.05.

## Null calibration, first

20 trend-free versions (trend_exits.null_ohlc, seed 20261211). At most 2 of
20 may produce a "better" for either hypothesis.

## Reported beside the test (descriptive)

Each book's return, volatility, Sharpe, worst drawdown, the average and
range of m, the share of days m was at its cap of 2, cost a year, and
results by year.

# Pre-registration: cross-sectional momentum on Binance perps

Written BEFORE any cross-sectional book is run. Idea #3 under
research/program/PROGRAM.md: discovery on P&L days up to 2025-11-30; the
year from 2025-12-01 is locked for one final exam. Nothing below changes
after results exist; a change made after the null calibration is a dated
amendment made before the real run.

## Grounding

- 2026-12-05: two trend refinements failed (ledger #23-25). A second,
  different edge is what raises the system's Sharpe; the useful question is
  whether ranking coins against each other earns money that the time-series
  trend book does not.
- Prior evidence: Liu, Tsyvinski & Wu (2022, J. Finance) find 1-4 week
  cross-sectional momentum in coins. Disclosed doubts: (1) their universe is
  spot with many illiquid coins, and the effect concentrates in small ones;
  (2) other work finds short-horizon reversal, not momentum, among large
  coins; (3) a long-short book on perps pays funding on crowded longs and
  carries squeeze risk on shorts. Expectation, stated in advance: not
  established.

## Data

The H-WIDE archive (Binance USD-M daily, 930 USDT contracts incl.
delisted, checksummed, Amendment 1 holes filled), unchanged.

## The universe

Point-in-time, no hindsight: trend_wide.universe with n = 50 (the 50
highest 30-day median quote volumes among contracts with a bar on t and
t+1), read on each rebalance day.

## The books

Rebalance at the close of every Sunday (UTC). On a rebalance day t, rank
the universe's contracts with a close L days earlier by their L-day return
C_t / C_{t-L} - 1. Long the top fifth, short the bottom fifth (rounded
down), equal weights: +0.5/k each long, -0.5/k each short (gross 1,
dollar-neutral). The weights are the targets until the next rebalance; a
contract with no bar on the next day has target 0 from that day.
The engine is trend_exits.run with BASE: the 25% band, the 25% disaster
stop reset at each daily pass, 9.32 bps a trade, longs pay 3 bps a day of
funding and shorts receive nothing. Capital fixed.

- **XS1**: L = 28 days.
- **XS2**: L = 7 days.

## The test

For each of XS1, XS2: the annualised Sharpe of its daily net on discovery
days (from its first P&L day, 2020-01-01 at the earliest, to 2025-11-30).
p: circular block bootstrap (28-day blocks, B = 10,000, seed 20261212),
two-sided, the distribution centred on the observed Sharpe. Holm across the
two.

**Edge** only with all of: Holm p < 0.05 and a positive Sharpe; positive in
both halves; positive with harsh fills (14.32 bps a trade, stop slippage
doubled); all four neighbours positive (L halved and doubled: 14 and 56
for XS1, 3 and 14 for XS2; and universes of 30 and 100); positive with the contract that made the most money excluded from
the universe. **Loses** if Holm p < 0.05 and negative. Otherwise
**not established**.

If edge: the final exam, once: the same Sharpe on the locked year must be
positive with one-sided p < 0.05.

## Null calibration, first

20 trend-free versions (trend_exits.null_ohlc, seed 20261213). At most 2 of
20 may produce an "edge" for either hypothesis.

## Reported beside the test (descriptive)

Each book's return, volatility, Sharpe, worst drawdown, the long and short
legs' P&L, cost and funding a year, stops a year, correlation with the
live-rule trend book on the ten coins and on the top-25 universe (H-WIDE's
WIDE), the Sharpe of a 50/50 mix with each, and results by year.

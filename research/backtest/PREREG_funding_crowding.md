# Pre-registration: short the crowded longs (funding)

Written BEFORE the funding data is fetched and before any result exists.
Idea #5 under research/program/PROGRAM.md: discovery on P&L days up to
2025-11-30; the year from 2025-12-01 is locked for one final exam. Nothing
below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run.

## Grounding

- 2026-12-06: the queue's next idea. A perp's funding rate is what longs pay
  shorts to keep the price near spot; persistently high funding means
  crowded, leveraged longs. Two reasons a short of the most crowded coins
  (and a long of the least) might pay: the crowd unwinds (price), and the
  short collects the funding (carry).
- Disclosed priors. (1) This project's 60-day Hyperliquid scan found that
  premium predicted nothing for price (not a registered test). (2) The
  carry measurement (results/carry) found real but small funding yields,
  1-28% a year by coin. (3) High funding often comes with strong momentum,
  which a short fights. Expectation, stated in advance: FC1 (with funding)
  not established; FC2 (price only) not established.

## Data

- Prices: the H-WIDE archive (Binance USD-M daily, 930 USDT contracts incl.
  delisted, checksummed, Amendment 1 holes filled), unchanged.
- Funding: Binance's monthly fundingRate archives
  (data/futures/um/monthly/fundingRate/), each file checked against its
  published SHA-256, for every contract that is ever in the point-in-time
  top-100 universe (trend_wide.universe, n = 100), from 2020-01 to 2026-11.
- F[d, j], a contract's funding for day d, is the sum of its settled rates
  whose time (rounded to the minute) is after day d's open and at or
  before the next day's open: the funding paid for holding through day d.

## The books

Rebalance at the close of every Sunday (UTC). The signal S_tj is the mean
of F over the 7 days ending at t (all 7 present). Among the point-in-time
top-50 universe on t with a signal, short the fifth with the highest S and
long the fifth with the lowest (rounded down), equal weights -0.5/k and
+0.5/k (gross 1, dollar-neutral). The weights are the targets until the
next rebalance; a contract with no bar on the next day has target 0 from
that day.

The engine is trend_exits.run with BASE (25% band, 25% disaster stop reset
at each daily pass, 9.32 bps a trade), with its flat long-funding charge
set to zero. Actual funding is applied instead: on P&L day t+1 a position
with notional x (positive long, negative short) after the pass at t pays
x * F[t+1] (a short with positive funding receives it).

- **FC1**: price P&L + actual funding - costs.
- **FC2**: price P&L - costs (funding left out): does the crowd unwind?

## The test

For each of FC1, FC2: the annualised Sharpe of the daily net on discovery
days (from the first P&L day with a position, 2020-01-01 at the earliest,
to 2025-11-30). p: circular block bootstrap (28-day blocks, B = 10,000,
seed 20261216), two-sided, centred on the observed Sharpe. Holm across the
two.

**Edge** only with all of: Holm p < 0.05 and a positive Sharpe; positive in
both halves; positive with harsh fills (14.32 bps a trade, stop slippage
doubled); all four neighbours positive (a 3- and a 14-day signal;
universes of 30 and 100); positive with the contract that made the most
excluded from the universe. **Loses** if Holm p < 0.05 and negative.
Otherwise **not established**.

If edge: the final exam, once: the same Sharpe on the locked year must be
positive with one-sided p < 0.05.

## Null calibration, first

20 null versions (seed 20261217): prices made trend-free by
trend_exits.null_ohlc, and on each day the funding rates permuted at
random across the contracts that have one, which breaks both the link to
price and the persistence that carry needs. At most 2 of 20 may produce an
"edge" for either hypothesis.

## Reported beside the test (descriptive)

Each book's return, volatility, Sharpe, worst drawdown; FC1's split into
price, funding and costs a year; correlation with the live-rule trend book
on the ten coins and on the top-25 universe, and the Sharpe of a 50/50 mix
with each; results by year; the average funding of the short and long
fifths.

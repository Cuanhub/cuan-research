# Pre-registration: taker-flow imbalance

Written BEFORE the taker data is fetched and before any result exists.
Idea #11 under research/program/PROGRAM.md: discovery on P&L days up to
2025-11-30; the year from 2025-12-01 is locked for one final exam. Nothing
below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run.

## Grounding

- 2026-12-09: round 2's fourth idea. A taker crosses the spread, so the
  taker side of a trade shows who was in a hurry. In microstructure work,
  order-flow imbalance (more aggressive buying than selling) predicts
  returns over seconds to hours, partly through price impact that persists.
- Disclosed priors. (1) The published evidence is for short horizons; at a
  weekly horizon it is weaker and could reverse (impact that fades).
  (2) This ledger's other weekly long/short books on the top 50 (cross-
  sectional momentum, funding) were not established, and such books show
  mechanical drag on null data. (3) Some contracts have a lasting
  different taker share (market-maker programmes, listing venue), which is
  why TF2 measures each contract against its own history. Expectation,
  stated in advance: not established for both.

## Data

- Prices: the H-WIDE archive (Binance USD-M daily, 930 USDT contracts incl.
  delisted, checksummed, Amendment 1 holes filled), unchanged.
- Taker flow: Binance's monthly 1d kline archives
  (data/futures/um/monthly/klines/{SYM}/1d/), each file checked against its
  published SHA-256, refetched for every contract ever in the
  point-in-time top-100 universe (trend_wide.universe, n = 100), months
  2020-01 to 2026-11 that the archive lists. From each day's bar: quote
  volume and taker-buy quote volume (columns 8 and 11). Days missing here
  (e.g. the Amendment 1 holes) have no taker data.
- Q[d, j] = taker-buy quote volume / quote volume (the taker buy share,
  0.5 = balanced); NaN where quote volume is zero or the day is missing.

## The books

Rebalance at the close of every Sunday (UTC). Signals at day t, each
needing all 7 days present:

- **TF1 (raw)**: S = sum of taker-buy quote volume / sum of quote volume
  over the 7 days ending at t.
- **TF2 (against its own history)**: the TF1 share minus the same share
  over the 90 days ending at t (at least 60 of the 90 present).

Among the point-in-time top-50 universe on t with a signal, long the fifth
with the highest S (heavy buying) and short the fifth with the lowest
(heavy selling), rounded down, equal weights +0.5/k and -0.5/k (gross 1,
dollar-neutral). The weights are the targets until the next rebalance; a
contract with no bar on the next day has target 0 from that day.

The engine is trend_exits.run with BASE (25% band, 25% disaster stop reset
at each daily pass, 9.32 bps a trade), its flat long-funding charge set to
zero and the actual funding from the funding_crowding archive applied as
there (on P&L day t+1 a position x pays x * F[t+1]; missing funding counts
as zero).

## The test

For each of TF1, TF2: the annualised Sharpe of the daily net on discovery
days (from the first P&L day with a position, 2020-01-01 at the earliest,
to 2025-11-30). p: circular block bootstrap (28-day blocks, B = 10,000,
seed 20261227), two-sided, centred on the observed Sharpe. Holm across the
two.

**Edge** only with all of: Holm p < 0.05 and a positive Sharpe; positive in
both halves; positive with harsh fills (14.32 bps a trade, stop slippage
doubled); all four neighbours positive (a 3- and a 14-day signal;
universes of 30 and 100); positive with the contract that made the most
excluded from the universe. **Wrong way** if Holm p < 0.05 and negative (a
weekly reversal: recorded, and a new hypothesis for new data only, never
traded from this run). Otherwise **not established**.

If edge: the final exam, once: the same Sharpe on the locked year must be
positive with one-sided p < 0.05.

## Null calibration, first

20 null versions (seed 20261228): prices made trend-free by
trend_exits.null_ohlc, and on each day the taker shares (Q, and with them
the 90-day baselines, recomputed from the permuted Q) permuted at random
across the contracts that have one, which breaks the link to price. At
most 2 of 20 may produce an "edge" for either hypothesis. The mean null
Sharpe is reported as the book's mechanical drag.

## Reported beside the test (descriptive)

Each book's return, volatility, Sharpe, worst drawdown; split into price,
funding and costs a year; correlation with the live-rule trend book on the
ten coins and the Sharpe of a 50/50 mix; results by year; the average
taker share of the long and short fifths; the share's spread across
contracts (how much there is to sort on).

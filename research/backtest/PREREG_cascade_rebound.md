# Pre-registration: rebound after a liquidation cascade

Written BEFORE any event is measured. Idea #4 under
research/program/PROGRAM.md: discovery on days up to 2025-11-30; the year
from 2025-12-01 is locked for one final exam. Nothing below changes after
results exist; a change made after the null calibration is a dated
amendment made before the real run.

## Grounding

- 2026-12-06: the queue's next idea. Crypto perps liquidate leveraged longs
  in cascades; forced selling may push prices below where willing buyers
  would trade, and the price may recover over the next days.
- Disclosed doubts: (1) careful evidence for this in crypto is thin;
  (2) the live trend book is short after falls, so this would trade against
  it; (3) worst days cluster in bear markets, where "cheap" kept getting
  cheaper (2022); (4) market-wide events are rare (a few a year), so LC2
  has little power. Expectation, stated in advance: not established.

## Data

The H-WIDE archive (Binance USD-M daily, 930 USDT contracts incl.
delisted, checksummed, Amendment 1 holes filled), unchanged. r_t is the
daily log return log(C_t / C_{t-1}).

## The two hypotheses

**LC1, one coin, hedged.** An event is a contract j and a day t where j is
in the point-in-time top-50 universe (trend_wide.universe, n = 50), its 90
daily returns ending at t all exist, r_jt is the lowest of them, and
r_jt < 0. Enter at the close of t: long j, short an equal-weight basket of
the other universe members of day t, equal notional. Exit both at the close
of t + H, H = 3 (a contract with no bar by then exits at its last close).
Event value = log(1 + R_j) - log(1 + mean of the members' R), minus costs:
4 trades at 9.32 bps and 3 bps a day of long funding for H days.

**LC2, market-wide.** An event is a day t where BTC's r_t is the lowest of
its last 90 and negative. Enter at the close of t: long an equal-weight
basket of the 10 highest 30-day median quote volumes on t; exit at the
close of t + H, H = 3. Event value = the basket's H-day log return minus
the mean H-day log return of the same basket over every discovery day (its
drift), minus 2 trades at 9.32 bps and 3 bps a day of funding.

## The test

Events are grouped by day (the mean of a day's event values), then the
statistic is the mean over event days, in bps. Only events whose exit day
is on or before 2025-11-30 count. p: a circular block bootstrap over the
time-ordered event days (blocks of 5, B = 10,000, seed 20261214),
two-sided, the distribution centred on the observed mean. Holm across LC1
and LC2.

**Edge** only with all of: Holm p < 0.05 and a positive mean; positive in
both halves of the event days; positive with harsh fills (14.32 bps a
trade); every neighbour positive (H = 1 and 5; a 60- and 120-day "worst";
universes of 30 and 100 for LC1, baskets of 5 and 20 for LC2); positive
when entering one day late (close of t + 1); positive without the
contract that made the most (LC1) or the single best event day (LC2).
**Loses** if Holm p < 0.05 and negative. Otherwise **not established**.

If edge: the final exam, once: the same statistic on the locked year must
be positive with one-sided p < 0.05.

## Null calibration, first

20 trend-free versions (trend_exits.null_ohlc, seed 20261215). At most 2 of
20 may produce an "edge" for either hypothesis.

## Reported beside the test (descriptive)

Event counts, event days, the share of positive events, the mean before
costs, results by year, the contracts with the most events, and the worst
single event.

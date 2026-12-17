# Pre-registration: sweep-and-reclaim entries at demand bands

Written and committed BEFORE any sweep-and-reclaim trade is computed on
real bars. Idea #14 under research/program/PROGRAM.md: discovery on trades
closed before 2025-12-01; the year from 2025-12-01 is locked for one final
exam. Nothing below changes after results exist; a change made after the
null calibration is a dated amendment made before the real run.

## Grounding

- 2026-12-10: the operator asked for this after the band anatomy.
- Mechanism (outside this project's data): Osler (FRBNY Staff Reports
  125 and 150; Journal of Finance 2003) found stop-loss sell orders cluster
  just below support and round numbers, and that when price reaches them
  the move accelerates for hours (a cascade). A buyer at the band with a
  stop just under it sits inside that cluster. The alternative is to wait
  until the cluster has been triggered and price has come back: buy the
  first close back inside the band after a trade through the live stop
  level, with the stop under the sweep's low.
- Disclosed: the band anatomy (exploration on band trades closed before
  2024, results/band_anatomy/NOTES.md) found that trades with stops under
  1.86% lost -0.30R; that motivated looking at the stop, and is not a test
  of this rule. The band strategy's own trades 2020-2025 have been seen in
  aggregate (ledger #42) and 2020-2023 sliced by feature. No sweep event has
  been computed on any real bars. Expectation, stated in advance: not
  established.

## Data

As PREREG_band_uptrend.md, unchanged: the same 30 coins, Binance 1h bars
before 2025-12-01, gap-split segments, the measured costs.

## The rule (SR)

At the close of bar i, with the live planner's view (the trailing 1,200
bars; demand and supply bands from research.levels.zones, recency of 240
bars, stop buffer zones.stop_buffer_pct):

1. For each recent demand band z whose impulse was confirmed (bos) before
   the sweep bar: a **sweep** is a bar s in the last K = 6 bars (i-5 to i)
   whose low is below z's live stop level (z.lo minus the buffer).
2. A **reclaim** is bar i closing at or above z.lo, with every close from
   s to i-1 below z.lo (bar i is the first close back; s = i is a one-bar
   wick).
3. Of the bands that qualify, the most recent (latest base). Entry at bar
   i's close (taker, with the measured slippage). Stop: the lowest low from
   s to i, minus the same buffer. Target: the low of the nearest supply
   band above the entry. Trade only if reward/risk >= 2.0.
4. As the live strategy: one position per coin, a 6-hour cooldown after a
   loss, only resolved trades count.

## The test

**SR1**: the mean excess net R of SR trades over random market entries of
the same geometry placed after each entry (common.same_order_control: 200
draws within 240 bars, at least 50 resolved). Direction: positive. One
hypothesis. p: cluster bootstrap by ISO week (B = 10,000), two-sided, and
the two-way (week x coin) standard error.

**Edge** only with all of:
1. p (week) < 0.05 and p (two-way) < 0.05, estimate positive;
2. positive in both halves (by entry time);
3. absolute mean net R positive, and still positive with funding at 0.01%
   per 8 hours paid by longs;
4. the excess positive with both neighbours K = 3 and K = 12;
5. the excess positive with the coin that contributes most left out.
**Wrong way** if p (week) < 0.05 and negative. Otherwise **not
established**.

If edge: the final exam, once, on trades decided 2025-12-01 to 2026-11-30
(no sweep trade has been computed there): excess positive with one-sided
p < 0.05 and absolute net R positive.

## Null calibration, first

20 random-walk archives (common.random_walks, 12 coins x 5,000 hourly bars,
seeds 20270201 + k), the full test on each. At most 2 of 20 may produce an
"edge", and the mean excess must be within 2.5 standard errors of zero.

## Reported beside the test (descriptive)

Trades a week; win rate against the random-walk rate 1 / (1 + rr); median
stop; mean net R by trend regime (signal +1, other up, down) and by year;
how many SR trades fall on bars where the live band strategy was also in a
position on that coin.

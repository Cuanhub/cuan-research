# Pre-registration: liquidation bands from price and volume, on every coin

Written and committed BEFORE any liquidation level, sweep or pull trade is
computed on real bars. Idea #28 under research/program/PROGRAM.md: discovery
on trades decided before 2025-12-01; the year 2025-12-01 to 2026-11-30 is
locked for one final exam. Nothing below changes after results exist; a
change made after the null calibration is a dated amendment made before the
real run. The code is `research/backtest/experiments/liquidation_bands.py`,
tested on synthetic bars in `test_backtest_liquidation_bands.py`.

## Grounding

- 2026-12-17: the operator asked to test liquidation bands after
  sweep-and-reclaim. On 2026-12-19 they chose bands estimated from price and
  volume on all coins, over an open-interest model on ten coins.
- What liquidation bands are: heatmap services (Coinglass, Hyblock) estimate
  where leveraged positions would be force-closed, from where positions were
  likely opened and the leverage commonly used. Traders read them two ways:
  - a sweep of a band fires the liquidations (a cascade); a reclaim after it
    marks the end of the forced selling (or buying), so price reverses;
  - bands pull price toward them: price goes where the liquidity is.
- Data limits:
  - Binance's public archive has no liquidation history.
  - Its open-interest files would need a long download, for ten coins only.
  - So the bands here use the free-indicator construction (volume-based
    "liquidation levels" scripts). A high-volume hour is where many
    positions opened; positions opened at its close at 25x, 50x and 100x
    are liquidated 4%, 2% and 1% away.
  - Maintenance margin and fees are ignored, which places each level a
    fraction of a percent further from the anchor than a real liquidation.
- Prior evidence in this program, all against:
  - #76-78 (2026-12-19), sweeps of day, week and swing levels on these same
    coins: not established; they won as often as a random 2:1 bracket, and
    every version lost after costs;
  - #47-48, sweeps of demand bands; #49, buying market-wide hourly drops;
    #28-29, buying a coin's worst day in 90 (a liquidation cascade): lost or
    not established.
- What has been seen: the same 1h bars as #76-78 and #42-49. For this file
  only data-health counts were read: how often an hour's volume is at least
  2x, 3x or 4x the previous week's median (18.5%, 10.2% and 7.1% of hours on
  158 coins), and that 2.7% of hours have zero volume. No liquidation level,
  sweep or pull trade has been computed on any real bar.
- The machinery was run on null archives with seeds other than the
  registered ones (null_archive j = 100-109): the mean excess of every cell
  (two tests x three thresholds) was within 1.5 standard errors of zero. The
  unit tests first ran on archives j = 0-3, which are registered ones. Those
  were structure checks only, with no statistic printed or read. The tests
  now use j = 50-53.
- Expectation, stated in advance: not established.

## Data

As PREREG_sweep_reclaim.md, unchanged:

- the two Binance USD-M 1h archives (research/backtest/cache/binance_1h and
  binance_1h_rep, 162 coins), each file checked against its manifest;
- every coin with a gap-free run of at least 2,000 consecutive hours in the
  window, each run a segment;
- discovery bars with t + 1h <= 2025-12-01 00:00 UTC;
- costs.MEASURED.

## The bands

- **High-volume hour (anchor)**: a bar whose volume is at least 3x the
  median volume of the previous 168 bars, with that median and the volume
  both positive. Its weight is volume / median.
- **Levels**: at the anchor's close P, long-liquidation levels at
  P x (1 - 1/L) and short-liquidation levels at P x (1 + 1/L), for L = 25,
  50 and 100 (4%, 2% and 1% away). Each carries the anchor's weight.
- **Life**: a level is live from the bar after its anchor until a bar trades
  through it, or for 720 bars (30 days), whichever comes first. Trading
  through means a low below a long-liquidation level or a high above a
  short-liquidation level: those positions are liquidated.

## LB1: sweep and reclaim of a liquidation level

The mechanics of SR_S in PREREG_sweep_reclaim.md, with the live liquidation
levels as the levels. Longs; shorts mirror:

1. A bar whose low trades below one or more live long-liquidation levels
   sweeps them all, and they are removed. The reference is the highest of
   them (the nearest). Levels taken out while a sweep waits for its reclaim
   are absorbed into it.
2. The reclaim is the first close above the reference, at a bar i with
   i - s <= K - 1 (K = 6), where s is the sweep bar. A close above on the
   sweep bar itself counts.
3. If a long and a short fire on the same bar, neither is traded.
4. **Entry** market at bar i's close; **stop** the sweep's extreme minus
   max(0.25%, 1.5 x ATR(14)) (zones.stop_buffer_pct); **target** 2R.

## LB2: the pull

At the close of each UTC day's last hour (the bar that opens at 23:00):

1. Over live levels 1% to 6% from the close, W_up is the summed weight of
   the short-liquidation levels above and W_dn that of the long-liquidation
   levels below. Levels born at that same close are not counted.
2. If W_up > 0 and W_up >= 2 x W_dn, buy. **Target**: the weighted average
   price of those levels above. **Stop**: the same distance below the entry
   (reward:risk 1:1).
3. If W_dn > 0 and W_dn >= 2 x W_up, sell, mirrored.
4. Otherwise, no trade.

For both tests:
- one position per coin at a time, for each test separately;
- after a losing close, no entry on that coin for 6 hours;
- only resolved trades count;
- stop and target exit as market (taker) orders, under the engine's
  conservative rules (research/backtest/engine.py).

## The test

As PREREG_sweep_reclaim.md:

- for each test, the mean excess net R of its trades over random market
  entries with the same geometry, placed after each entry
  (common.same_order_control: 200 draws within 240 bars, at least 50
  resolved);
- p from a cluster bootstrap by ISO week (B = 10,000), two-sided, and the
  two-way (week x coin) standard error;
- Holm across LB1 and LB2, separately for the two p's.

**Edge** only with all of:
1. Holm-adjusted p (week) < 0.05 and Holm-adjusted p (two-way) < 0.05, with
   a positive estimate;
2. positive in both halves (split by entry time);
3. absolute mean net R positive, and still positive with funding at 0.01%
   per 8 hours charged to either side;
4. the excess positive with the anchor threshold at 2x and at 4x (the
   neighbours);
5. the excess positive with the coin that contributes most left out.

**Wrong way** if Holm p (week) < 0.05 and the estimate is negative.
Otherwise **not established**.

## The final exam

As #27. A test that is an edge sits the locked year at once, in the same
run, once (holdout.final_exam):

- trades decided 2025-12-01 to 2026-11-30, the rule unchanged, on bars from
  2025-10-17 (45 days, for the 30-day level life and the week's median);
- **pass**: excess positive with one-sided p (week) < 0.05, and absolute
  mean net R positive.

A pass goes to paper trading (gate 4) under its own pre-registration. A
fail ends the idea.

## Null calibration, first

- 20 null archives (liquidation_bands.null_archive, j = 0..19):
  common.random_walks(20270801 + j), 12 coins x 5,000 hourly bars.
- Each bar's volume is exp(N(0, 0.5)) x (1 + |r| / sd(r)), where r is the
  bar's log return: larger on bigger moves, as real volume is, and carrying
  no information about what follows.
- The full test on each archive (B = 2,000). For each test, at most 2 of 20
  may produce an "edge", and the mean excess must be within 2.5 standard
  errors of zero. Otherwise the test is fixed, by a dated amendment, before
  any real data runs through it.

## Reported beside the test (descriptive, decides nothing)

- trades a week;
- the win rate against the random-walk rate (1/3 for LB1, 1/2 for LB2);
- mean gross R and cost in R;
- median stop % and median hours held;
- longs and shorts apart, and each year.

## What a result would and would not mean

- **Edge, then a passed exam**: trading these levels this way beat random
  timing with the same stop and target, and made money after costs, out of
  sample. It would still need 60 days of paper trading before the operator
  decides.
- **Not established**: these data give no evidence that liquidation levels
  built this way, traded this way, beat random timing. That says nothing
  about a paid heatmap's own estimate, open-interest bands, or real
  liquidation data, none of which is available here.
- **Wrong way**: for LB1, after a liquidation level is swept and reclaimed,
  price keeps going (the cascade continues). For LB2, price moves away from
  the heavier side.

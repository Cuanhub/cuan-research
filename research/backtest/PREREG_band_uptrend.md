# Pre-registration: the band strategy's longs in uptrends

Written and committed BEFORE the hourly data for this test is fetched and
before any band trade is simulated on it. Idea #13 under
research/program/PROGRAM.md: discovery on trades decided and closed before
2025-12-01; the locked year's use is restricted below. Nothing below
changes after results exist; a change made after the null calibration is a
dated amendment made before the real run.

## Grounding

- 2026-12-10: the operator expects the band strategy (long-only; buys at a
  demand band with a 1.5x ATR stop and the nearest band above as target)
  to do well in a bull market, and asked to revisit it. A long strategy
  earns from rising prices whatever its timing, so the question that
  decides whether it is worth running is whether its entries beat random
  long entries with the same geometry WHEN THE MARKET IS RISING. If so, it
  could run as a sleeve armed only while the trend book is long.
- Disclosed priors, all against: (1) on the Hyperliquid archive
  2026-04-02 to 2026-10-27, a rising market (BTC +20.6%, median coin +36%),
  the long side made -0.090R per trade after costs (876 trades) and +0.055R
  over same-geometry random entries (95% CI -0.145 to +0.273, p 0.60); not
  split by regime. (2) Live, the band bot lost money over 32 trades
  (2026-10-18 to 2026-11-13). (3) The scanner gate scored -0.041R against
  random entry over 688 backfill trades. (4) Every filter tried on it
  (ledger #1, #6, #10) found nothing. Expectation, stated in advance: not
  established.

## Data

- Coins: the 44 coins of the live band universe snapshot
  (cache/snapshot_1h_fresh.json), each mapped to its Binance USD-M perp
  NAMEUSDT, or 1000NAMEUSDT when only that exists. Coins with neither, or
  with fewer than 365 days of bars before 2025-12-01, are left out and
  listed. Survivorship: these are coins that exist today; the test compares
  each trade with random entries on the same coin at nearby times, which
  removes a coin's own drift to first order.
- Bars: Binance's monthly 1h kline archives
  (data/futures/um/monthly/klines/{SYM}/1h/), each file checked against its
  published SHA-256, every month the archive lists from 2020-01 to 2026-11,
  as {t, o, h, l, c, v, n}. Gaps are left as gaps: the replay runs on each
  maximal run of consecutive hours of at least 2,000 bars, separately.
- Funding sensitivity as in the short-mirror study: 0.01% per 8 hours paid
  by longs (common.funding_r).

## The strategy, unchanged

`band.run(coin, bars, MEASURED, min_rr=MIN_RR)`, side LONG: the live
planner (zones, recency, reach, 1.5x ATR stop, nearest-band target,
MIN_RR 2.0, in-band market entry or a 12-bar resting bid, one position per
coin, the 6h cooldown after a loss), with the measured costs. Only
resolved trades count.

## Regime

At a trade's decision bar, the coin's trend-book signal from daily closes
(UTC day = 24 hourly bars; a day's close is its last hour's close) up to
and including the last fully completed UTC day: the mean sign of its 14-,
28- and 56-day returns. **Uptrend** if the mean is > 0 (the trend book
would be long). Trades without 56 days of history are left out.

## The hypothesis

**BU1**: among band longs decided in an uptrend, the mean excess net R,
where a trade's excess = its net R minus the mean net R of random orders
of its own type placed after its entry with its geometry
(common.same_order_control: 200 draws within 240 bars, at least 50
resolved). Direction: positive. One hypothesis, so no Holm step.

p: cluster bootstrap by ISO week (B = 10,000), two-sided; also the
two-way (week x coin) standard error of the short-mirror study.

**Edge** only with all of:
1. p (week-cluster) < 0.05 and p (two-way) < 0.05, estimate positive;
2. positive in both halves (by entry time);
3. the absolute mean net R of the uptrend trades positive, and still
   positive with the funding sensitivity (a sleeve must make money, not
   only beat random entries);
4. the excess positive with the neighbour regime (daily close above its
   200-day simple average);
5. the excess positive with the coin that contributes most left out.
**Wrong way** if p (week-cluster) < 0.05 and the estimate negative.
Otherwise **not established**.

If edge: the final exam, once, on trades decided from 2025-12-01 to
2026-11-30 EXCLUDING 2026-04-02 to 2026-10-27 (already seen in the
short-mirror study, though not by regime): the excess in uptrends must be
positive with one-sided p < 0.05 and the absolute mean net R positive.

## Null calibration, first

20 synthetic random-walk archives (common.random_walks, 12 coins x 5,000
hourly bars each, seeds 20261231 + k,
long enough for the 56-day signal and the 800-bar warm-up): the full test
on each. At most 2 of 20 may produce an "edge", and the mean excess across
the 20 must be within 2.5 standard errors of zero (common.null_summary).

## Reported beside the test (descriptive)

The same statistics for downtrend trades and for all trades; trades per
week in each regime; win rate, mean hold, median stop; results by year;
the uptrend trades' weekly P&L correlation with the market.

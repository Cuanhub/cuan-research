# Pre-registration: buying market-wide hourly flushes

Written and committed BEFORE any hourly return from 2024-01-01 onward is
examined for this signal. Idea #15 under research/program/PROGRAM.md.
Confirmation on 2024-01-01 to 2025-11-30; the year from 2025-12-01 is
locked for one final exam. Nothing below changes after results exist; a
change made after the null calibration is a dated amendment made before
the real run.

## Grounding

- Published: Miralles-Quirós & Miralles-Quirós (2022, Journal of Applied
  Economics, "Intraday Bitcoin price shocks: when bad news is good news")
  report overreaction after negative hourly shocks in Bitcoin, larger after
  larger shocks, concentrated 6 to 24 hours after the event.
- Found here by EXPLORATION (2026-12-10) on 23 coins' Binance 1h bars from
  2020 to 2023, while looking for the band strategy's edge
  (results/band_events, results/band_anatomy):
  - band touches add nothing beyond the size of the hourly drop that made
    them (pierce events vs same-drop bars: -0.6 bps over 24h);
  - after a 1h drop of 3% or more, the coin's next 24h beat its own drift
    by about +130 bps (week-clustered SE about 21), +109 bps entering one
    hour later, positive in each of 2020-2023 and on 23 of 23 coins;
  - it is a market-wide effect: when 5 or more coins dropped 3% in the
    same hour, +182 bps; a lone coin's drop, +30 bps (SE 27); relative to
    the other coins, about +5 to +27 bps.
  The thresholds below are taken from that exploration; about 20 cells were
  looked at. Expect shrinkage.
- Disclosed tension: this project's predictability scan (Hyperliquid 1h
  bars, 2026, not registered) saw continuation rather than reversal after
  shocks at 24h (+14 bps, z 1.1), and LC1 (ledger #28) found a coin's lone
  worst DAY keeps falling. Expectation, stated in advance: positive but
  smaller than in exploration; a pass is not expected with confidence.

## Data

Binance USD-M monthly 1h klines (checksummed): the 30 band-test coins
(cache/binance_1h) and the replication coins (cache/binance_1h_rep, as
listed in PREREG_band_sweep_replication.md), every coin that has bars.
Hours from 2024-01-01 00:00 to 2025-11-30 23:00 UTC for the test; bars
from 2023-12-01 used only to compute the first returns.

## The rule (FR)

- A coin's hourly return r_t = close_t / close_{t-1} - 1 (both bars present).
- Hour t is a **flush** if at least 10 coins have r_t and at least 20% of
  them have r_t <= -3%.
- **Trade**: buy, equal weight, the coins with r_t <= -3% at the close of
  hour t+1 (one hour after the flush closes); sell at the close of hour
  t+25 (24 hours later). A coin with no bar at t+1 or t+25 is left out of
  that trade. One trade at a time: a flush whose entry hour falls inside an
  open trade is skipped. Trades must exit by 2025-11-30 23:00.
- Net per trade = mean simple return of the coins bought - 8.64 bps
  (taker in and out, 4.32 bps each) - 3 bps (one day of funding).

## The test

**FR1**: the mean net return per trade. Direction: positive.
p: bootstrap of trades clustered by ISO week (B = 10,000), one-sided for
mean > 0 (the direction is set by the published result and the
exploration).

**Edge** only with all of:
1. one-sided p < 0.05 and the mean positive;
2. positive in both halves (by trade order);
3. positive with harsh costs (14.32 bps each way);
4. every neighbour positive: drop thresholds of -2% and -4% (breadth 20%);
   holds of 12h and 48h; BTC alone as the instrument (bought at the same
   hours, whether or not BTC itself dropped 3%);
5. positive without its single best ISO week.
**Wrong way** if the two-sided p < 0.05 and the mean negative. Otherwise
**not established**.

If edge: the final exam, once, on 2025-12-01 to 2026-11-30, same coins and
rule: mean net positive with one-sided p < 0.05. Only after a pass could
it go to paper trading, sized as its own book.

## Null calibration, first

20 synthetic panels (seed 20270301 + k), each 150 coins x 16,800 hours:
r = beta x m_t + e, with m_t and e independent Student-t (3 degrees of
freedom) scaled to 0.7% and 0.6% an hour, beta uniform 0.6 to 1.4 per coin.
Fat tails and common crashes, but no reversal by construction. The full
test on each. At most 2 of 20 may produce an "edge", and the mean net
across the 20 must be within 2.5 standard errors of -11.64 bps (the cost).

## Reported beside the test (descriptive)

Number of flushes and trades, trades per month, the coins per trade, gross
and net by half-year, the worst trade, hit rate, the exploration window's
numbers under this exact rule (2020-2023, for comparison only), and the
correlation of trade days with the live trend book's daily return.

# Pre-registration: sweep-and-reclaim, replication on unseen coins

Written and committed BEFORE the hourly bars for these coins are fetched
and before any trade is computed on them. Idea #14r under
research/program/PROGRAM.md. Nothing below changes after results exist.

## Grounding

- SR1 (PREREG_band_sweep.md, ledger #47) on the 30 band-universe coins:
  +0.393R excess over same-geometry random entries (p 0.057 week-cluster,
  0.086 two-way), every other check passed, 85 trades. Not established. The
  rule is not changed in any way after seeing that result.
- A replication on data the rule has never touched is the honest next
  test: other coins over the same years. The locked year stays reserved.
- Expectation, stated in advance: the excess shrinks; not replicated is the
  more likely outcome.

## Coins

Every contract in the H-WIDE daily archive (Binance USD-M USDT perps,
delisted included) that was in the point-in-time top-50 universe
(trend_wide.universe, n = 50) on at least 90 days from 2020-01-01 to
2025-11-30, has at least 365 days of daily bars in that span, and is not
one of the 44 band-universe coins (nor its 1000-prefixed form). As listed
on 2026-12-10 that is 119 contracts. Their Binance monthly 1h klines
(checksummed, 2020-01 to 2026-11 fetched; bars before 2025-12-01 loaded),
under the same loading rules as PREREG_band_uptrend.md: coins with fewer
than 365 days of 1h bars before 2025-12-01 are left out and listed;
gap-split segments of at least 2,000 bars.

## The rule

band_sweep.py exactly as run for SR1 (commit of this file's parent): K = 6,
the live planner's bands and buffer, entry at the reclaim close, stop under
the sweep low, target the nearest supply band, reward/risk >= 2.0, one
position per coin, 6-hour cooldown after a loss, measured costs.

## The test (one hypothesis, direction fixed by SR1)

**SR-R**: mean excess net R over same-geometry random market entries
(common.same_order_control), these coins only.

**Replicated** only with all of:
1. one-sided p < 0.05 for excess > 0 from the week-cluster bootstrap
   (B = 10,000), and one-sided p < 0.05 from the two-way standard error;
2. positive in both halves (by entry time);
3. absolute mean net R positive, and still positive with funding at 0.01%
   per 8 hours paid by longs.
Otherwise **not replicated**. The null calibration of SR1 covers the rule
(unchanged); none is rerun.

Reported beside it (descriptive): the pooled result over both coin sets
(30 + these); trades a week; win rate against the random-walk rate; by
year; by trend regime.

## If replicated

The final exam, once, on the locked year (2025-12-01 to 2026-11-30) over
both coin sets pooled: excess positive with one-sided p < 0.05 and
absolute net R positive. Only a pass there sends it to paper trading.

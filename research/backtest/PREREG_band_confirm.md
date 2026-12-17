# Pre-registration: confirming two band-strategy filters (C1, C2)

Written and committed BEFORE any band trade from 2024-01-01 onward is
sliced by feature. Idea #13b under research/program/PROGRAM.md. Nothing
below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run.

## Where the filters come from (disclosed in full)

- They were found by EXPLORATION on band longs closed before 2024-01-01
  (results/band_anatomy/NOTES.md, commit f895c6a): 11 features in fifths,
  plus entry kind, trend signal and hour, then 5 candidate subsets, about
  60 cells in all. The two below were the strongest; they are expected to
  shrink.
  - Strong uptrend (signal +1): 932 trades, +0.058R a trade, excess
    +0.142R.
  - Strong uptrend and stop >= 1.86%: 816 trades, +0.102R (SE 0.057),
    excess +0.171R; -0.35R in 2022.
- What is already known about the confirmation window: results/band_uptrend
  (ledger #42) reported by year that trades with signal > 0 (which
  includes +1/3, not only +1) made -0.068R (2024) and -0.066R (2025) in
  excess. Nothing else about 2024-2025 trades has been looked at. This
  makes a pass harder, not easier.
- Expectation, stated in advance: not established.

## Data and strategy

As PREREG_band_uptrend.md, unchanged: the 30 coins used there (Binance 1h
archive, bars before 2025-12-01, gap-split segments), `band.run` with
MIN_RR 2.0 and the measured costs, resolved trades only, excess against
common.same_order_control, the trend signal from completed UTC days.

Confirmation set: trades whose ENTRY is on or after 2024-01-01 and that
closed before 2025-12-01 (earlier bars are used only as warm-up).

## The hypotheses

- **C1**: band longs decided when the coin's trend signal is +1 (14-, 28-
  and 56-day returns all up). Statistic: mean excess R.
- **C2**: C1, and the trade's stop is at least 1.86% below its entry
  (risk_pct >= 1.86).

Direction: positive for both. Holm across the two.

p: cluster bootstrap by ISO week (B = 10,000), two-sided, and the two-way
(week x coin) standard error, as in PREREG_band_uptrend.md.

**Confirmed** only with all of:
1. Holm-adjusted p (week-cluster) < 0.05 and p (two-way) < 0.05, estimate
   positive;
2. positive in both halves (by entry time);
3. absolute mean net R positive, and still positive with funding at 0.01%
   per 8 hours paid by longs;
4. positive with the coin that contributes most left out.
**Wrong way** if the Holm-adjusted p (week-cluster) < 0.05 and negative.
Otherwise **not confirmed**.

If confirmed: the final exam, once, on trades decided 2025-12-01 to
2026-11-30 excluding 2026-04-02 to 2026-10-27 (seen in the short-mirror
study): excess positive with one-sided p < 0.05 and absolute net R
positive. Only after that could a band sleeve go to paper trading.

## Null calibration, first

20 random-walk archives (common.random_walks, 12 coins x 5,000 hourly bars,
seeds 20270101 + k); the same two filters on every trade of each walk (no
date window, since the walks have none). At most 2 of 20 may confirm
either hypothesis, and each hypothesis's mean excess across the 20 must be
within 2.5 standard errors of zero.

## Reported beside the test (descriptive)

Each filter's numbers in the exploration window again, next to the
confirmation window's; by half-year; win rate against the random-walk
rate 1 / (1 + rr); trades a week.

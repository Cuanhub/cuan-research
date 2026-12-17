# Band anatomy -- exploration log (2026-12-10). NOT evidence.

Hypothesis generation on band longs that closed before 2024-01-01 (3,373
trades, 23 coins, Binance 1h). 2024-01-01 to 2025-11-30 has NOT been sliced
by any feature here (its by-year uptrend totals were seen in
results/band_uptrend: signal > 0 trades lost in 2024 and 2025). Anything
below must be pre-registered and confirmed on unseen data before use.

## What was looked at (the multiplicity to discount for)

Quintile slices of 11 features (rr, risk_pct, stop_atr_x, zone_width_pct,
zone_age_h, dist_to_band_pct, fill_wait_h, ret_24h, ret_7d, vol_z,
atr_pct), plus entry kind, trend signal, hour of day (4 bins); then 5
candidate subsets by year and by coin. Roughly 60 cells were inspected; at
~0.05R standard error per cell, several 2-SE cells are expected by chance.

## Findings

1. The level carries no information on its own. Win rate 28.2% against
   28.5% for a random walk with the same stop and target (1 / (1 + rr)).
   Costs are small (0.026R a trade); the gross result is already about
   zero (-0.049R).
2. Tight stops lose. The lowest fifth of stop distance (below 1.86%) and of
   ATR (below 0.85%) made about -0.30R a trade and won 22% against 27%
   expected: the stop sits inside ordinary noise just below the band, where
   stop orders cluster (Osler 2003, 2005).
3. Far targets are hit less than chance. rr above 2.5 won 24% and 20%
   against 27% and 21% expected.
4. Context, not the level, is where the trades differ. Bought in a strong
   uptrend (all of 14/28/56-day returns up): +0.058R, excess +0.142R, win
   32.8% vs 29.4%. After a 24h rise above 3%: +0.109R, excess +0.200R. On
   a volume spike (top fifth): +0.095R. These are pullbacks inside strong
   moves, i.e. momentum, which this ledger already knows works at the daily
   horizon.
5. Strong uptrend and stop >= 1.86%: 816 trades, +0.102R (SE 0.057),
   excess +0.171R, win 34.1% vs 29.6%; positive in 2020, 2021 and 2023,
   -0.35R in 2022; positive on 11 of 23 coins. Under 2 SE, and the best
   of many cuts: expect it to shrink.

## Candidates for a pre-registered confirmation

- C1: band longs only when the coin's trend signal is +1 (all three
  look-backs up).
- C2: C1 and skip any trade whose stop is closer than 1.86% (the
  exploration's 20th percentile, fixed now).
- Not testable from these trades (needs a planner change): a sweep-and-
  reclaim entry (buy after price trades through the band's low and closes
  back above, stop under the sweep), from the stop-cluster mechanism.

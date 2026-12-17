# Pre-registration: calendar seasonality in BTC and ETH

Written BEFORE any calendar statistic is computed on this project's data.
Idea #10 under research/program/PROGRAM.md: discovery on days up to
2025-11-30; the year from 2025-12-01 is locked for one final exam. Nothing
below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run.

## Grounding

- 2026-12-08: round 2's third idea. Calendar effects are cheap to test and
  would be uncorrelated with the trend book. To avoid mining our own data,
  every hypothesis comes from outside it, with its direction fixed here.
- Sources, cited from memory and to be checked before being quoted:
  a Monday effect in Bitcoin (higher Monday returns) reported in finance
  journals around 2019 (e.g. Aharon & Qadan; Caporale & Plastun); the
  turn-of-the-month effect from equities (Ariel 1987); and the common
  trader belief that weekends behave differently from weekdays (direction
  not agreed, so tested two-sided).
- Disclosed doubts: published calendar effects often vanish after
  publication; daily crypto volatility (~3-4%) needs an effect of roughly
  40 bps a day to be visible over ~300 Mondays. Expectation, stated in
  advance: not established.

## Data

The H-WIDE archive's BTC and ETH perps (Binance USD-M daily, UTC days),
unchanged. A day's return is close over the previous close; the basket is
the average of BTC's and ETH's. Days from 2020-01-01 to 2025-11-30.

## The three hypotheses

Each compares the basket's mean daily return on the effect's days with its
mean on all other days (the difference, in bps):

- **SZ1 (Monday)**: Mondays (UTC) against the rest. Direction: positive.
- **SZ2 (weekend)**: Saturdays and Sundays against weekdays. Direction:
  either (two-sided); the trade follows the sign found.
- **SZ3 (turn of the month)**: the last day of a month and the first three
  of the next against the rest. Direction: positive.

Each must also be tradable. The trade holds the basket only on the effect's
days, entered at the previous close and exited at the last effect day's
close: SZ1 long each Monday; SZ2 long or short each weekend (the sign of
the difference); SZ3 long each turn of the month. Per trade: 2 trades of
each coin at 9.32 bps, and longs pay 3 bps a day of funding (shorts
receive nothing).

## The test

The difference of means; p from a circular block bootstrap of the days
(28-day blocks, keeping each day's calendar label; B = 10,000, seed
20261225), two-sided, centred on the observed difference. Holm across the
three.

**Edge** only with all of: Holm p < 0.05 with the registered direction
(SZ2: either); the difference has the same sign in both halves; the same
sign in BTC alone and in ETH alone; the trade's mean net return per trade
positive, and still positive with harsh fills (14.32 bps a trade);
the difference has the same sign without its best calendar year.
**Wrong way** if Holm p < 0.05 against a registered direction (SZ1, SZ3).
Otherwise **not established**.

If edge: the final exam, once: the same difference on the locked year must
have the same sign with one-sided p < 0.05, and the trade must be net
positive.

## Null calibration, first

20 trend-free versions (trend_exits.null_ohlc, seed 20261226): each day's
sign is random, which removes any calendar pattern. At most 2 of 20 may
produce an "edge" for any hypothesis.

## Reported beside the test (descriptive)

Mean return by weekday and by calendar year for each effect, the number of
effect days and trades, and each trade's mean before and after costs.

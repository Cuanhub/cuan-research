# Pre-registration: intraday time-series momentum in BTC and ETH

Written BEFORE any intraday statistic of this kind is computed on the
data below. Idea #16 under research/program/PROGRAM.md: discovery on days
up to 2025-11-30; the year from 2025-12-01 is locked for one final exam.
Nothing below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run.

## Grounding

- 2026-12-13: the round-2 queue is exhausted. #7 (short lone crashes) was
  sized first and set aside: about 20 events a year with a per-event sd of
  ~1,700 bps gives a one-year exam roughly 10% power, and its discovery
  mean was only t ~ 1.4. Carry is already measured (results/carry: real but
  small in dollars).
- Published: Gao, Han, Li & Zhou (2018, JFE) find the S&P 500 ETF's first
  half-hour return predicts its last half-hour; Shen, Urquhart & Wang
  (2022, Financial Review) report the same in Bitcoin, using a volume
  clock because crypto trades around the clock.
- Disclosed priors against: a 2026 replication literature finds most crypto
  anomalies fail after costs; this ledger's NY-open intraday rules lost
  (#19, #20); the 1h predictability scan found nothing usable in the market
  direction at 1h (results/predictability_scan, -1.5 bps). A one-hour hold
  must beat 8.64 bps of round-trip taker costs. Expectation, stated in
  advance: not established (the gross effect may exist; the net one is
  unlikely to).

## Data

Binance USD-M 1h bars for BTCUSDT and ETHUSDT (cache/binance_1h, as
fetched for PREREG_band_uptrend.md, checksummed), UTC days from 2020-01-01
to 2025-11-30. A day counts only if all 24 hourly bars are present.

## The hypotheses

The UTC day starts at 00:00 (Binance's daily candle and funding clock).
"Hour k" is the bar opening at k:00. r(a..b) is the log return from the
open of hour a to the close of hour b.

- **IT1 (first hour -> last hour)**: at the close of hour 22, take a
  position of sign r(0..0) in the coin for hour 23 (exit at its close).
- **IT2 (rest of day -> last hour)**: the same, with sign r(0..22).

Per coin and day, net = sign x r(23..23) - 8.64 bps (taker in and out);
funding over one hour is ignored (< 0.2 bps). A zero signal is no trade.
The statistic is the mean net per trade over both coins (each day
contributes the mean of its coins' trades).

## The test

p: circular block bootstrap over days (7-day blocks, B = 10,000, seed
20270401), two-sided, centred on the observed mean. Holm across IT1, IT2.

**Edge** only with all of: Holm p < 0.05 and a positive mean; positive in
both halves; positive with harsh costs (14.32 bps each way); positive for
BTC alone and for ETH alone; positive without its best calendar year.
**Wrong way** if Holm p < 0.05 and negative. Otherwise **not
established**.

If edge: the final exam, once, on the locked year: mean net positive with
one-sided p < 0.05.

## Null calibration, first

20 synthetic pairs (common.random_walks, 2 coins x 52,000 hourly bars,
seeds 20270402 + k), no predictability by construction. At most 2 of 20
may produce an "edge" for either hypothesis; the mean net must be within
2.5 standard errors of -8.64 bps.

## Reported beside the test (descriptive)

The gross mean (before costs) and hit rate for each, by coin and by year.

# Pre-registration: two intraday rules at the New York session

Written BEFORE any 5-minute data is downloaded and before any result exists.
Nothing below changes after results exist; a change made after the null
calibration is a dated amendment, with its reason, made before the real run.
The code refuses the real run unless the calibration passed against this
file's exact SHA-256.

## Grounding

- 2026-12-04: the operator brought two day-trading rules seen elsewhere and
  asked whether either has an edge:
  1. "Mark the first 15 min of the NY session open; if a 5 min candle crosses
     above the high, long; below, short; stop in the middle of the range;
     target 2x your risk."
  2. "Read VWAP/trend, wait for a pullback, then enter on the continuation
     candle."
- Disclosed priors. (1) Every intraday rule tested here so far on this
  universe's bars came out at random timing minus costs (level gate,
  trendline breakout, 15m confirmation, Kronos, the band strategy both ways
  up), and the predictability scan found nothing at 1h to 4h beyond the
  bid-ask bounce (results/predictability_scan). (2) Opening-range breakouts
  have published support in equity index futures, mostly before about 2010,
  and weaker evidence since; there is little careful work on crypto at the US
  equity open. (3) The NY open is when US spot-ETF and equity flows arrive,
  which is a reason the hour could be different, not evidence that it is.
  Expectation, stated in advance: neither rule shows an edge after costs.

## Data

Binance USD-M perpetual 5-minute klines, from data.binance.vision monthly
archives, each file checked against its published SHA-256 (.CHECKSUM); a file
that fails is refused. Coins: the trend book's ten (BTC, ETH, BNB, SOL, XRP,
ADA, DOGE, AVAX, LINK, DOT), USDT-margined. Months 2020-01 to 2026-11, or
from each coin's first listed month. Integrity pass before any rule runs:
bar count and gaps per month, high below open/close, low above open/close,
non-positive prices. Days with a missing bar inside the session are dropped
for that coin and counted.

Binance futures, not Hyperliquid: Hyperliquid serves at most 5000 bars per
interval, about 17 days of 5m. Prices on the two track each other closely at
5m for these coins; fills and fees below are Hyperliquid's.

## Sessions

New York regular session, 09:30 to 16:00 America/New_York, daylight saving
handled by the timezone database. Monday to Friday; exchange holidays are not
removed (about nine a year), as a trader reading the clock would not remove
them. A 5m bar is named by its open time.

## H-ORB, the opening-range breakout

- The range: the high and low of the 09:30, 09:35 and 09:40 bars.
- The signal: from the 09:45 bar on, the first bar that CLOSES above the
  range high (long) or below the range low (short). One signal per coin per
  day; the first one counts, whichever side.
- Entry: at the open of the next bar, at market. No entry after the bar that
  opens at 15:00. If the entry price is already at or beyond the stop, no
  trade (counted).
- Stop: the middle of the range. R = |entry - stop|.
- Target: entry +/- 2R.
- Time exit: the open of the 16:00 bar, at market.

## H-VWAP, the VWAP pullback continuation

- VWAP: anchored at 09:30, on each bar's (high + low + close) / 3 and volume,
  updated at each bar's close.
- Up-trend at bar t: the six bars before t all closed above their own VWAP,
  and VWAP at t-1 is above VWAP at t-7. Down-trend: the mirror. The first
  bar for which this exists is 10:05 (with an n-bar trend, bar n+1).
- Pullback: in an up-trend, bar t's low reaches VWAP (low <= VWAP x 1.0005 at
  bar t). Mirror for a down-trend (high >= VWAP x 0.9995).
- Continuation: bar t+1 closes above bar t's high (long) or below bar t's low
  (short).
- Entry: the open of bar t+2, at market. No entry after the bar that opens at
  15:00. One trade per coin per day, the first.
- Stop: the lower of the lows of bars t and t+1 (long); the higher of the
  highs (short). If the entry is at or beyond it, no trade (counted).
- Target 2R; time exit at the open of the 16:00 bar.

## Fills and costs (both rules)

- A market entry or exit pays the 4.32 bps taker fee and s bps of slippage:
  s = 2 for BTC and ETH, 5 for the others.
- The stop fills at its level, or at the bar's open if the open is already
  beyond it, then s bps worse, plus 4.32 bps.
- The target is a resting limit: it fills at its level only if the bar trades
  at least 1 bp through it, and pays the 1.44 bps maker fee.
- A bar that reaches both the stop and the target is taken as the stop.
- Net R of a trade = (price P&L - all costs) / R, all in price units.
  Also reported: net P&L in bps of notional.

Harsh fills (a check): s doubled, and the target needs 5 bps through.

## The statistic and the test

For each rule, the trades are summed into one number per session day: the
mean net R of that day's trades, over the days with at least one trade.
Statistic: the mean of that daily series. p: two-sided, from a circular block
bootstrap of the daily series centred on zero (20-day blocks, B = 10,000,
seed 20261204, +1 correction). Holm across the two rules, alpha 0.05.

## Decision rule

A rule has an **edge** only with all of:
1. Holm p < 0.05 and a positive mean;
2. positive in both halves of the session days;
3. positive over the last 12 months of the data;
4. positive under harsh fills;
5. both neighbours positive (below);
6. positive mean net R in at least 6 of the 10 coins.

**Loses** if Holm p < 0.05 with a negative mean. Otherwise **not
established**.

Neighbours (plateau check only): H-ORB with a 30-minute range (six bars), and
H-ORB with a 1.5R target. H-VWAP with a 3-bar and a 12-bar trend.

## Null calibration, first

20 trend-free versions of the archive: each 5m bar, as its open, high, low
and close in log terms relative to the previous bar's close, is kept or
mirrored by one random sign per bar (mirrored, the high becomes the mirrored
low and the low the mirrored high), the same sign for every coin at that bar,
as the trend study's daily null; no drift is added back. Volume is
unchanged. Fat tails, volatility clustering, the time-of-day volatility
pattern and the cross-coin correlation survive; direction becomes
unpredictable. Each rule runs on each; the full test runs on each. The real
run is allowed only if at most 2 of the 20 produce an "edge" on either rule.
The mean net R on the nulls is reported as each rule's mechanical result
(expected: about minus the costs).

## Reported beside the test (descriptive, decides nothing)

Per rule: trades, win rate, mean net R and bps, by coin, by year, long
against short, by opening-range width (quintiles), and the same H-ORB run at
00:00 and 08:00 UTC instead of 09:30 New York, to see whether the New York
open is different from any other hour.

## What a result would and would not mean

An edge here would be a lead for a forward test: paper trading for at least
60 session days on Hyperliquid's own bars before any money, under its own
pre-registration. It would not be traded from this test.

## Amendment 1 (2026-12-04, after the null calibration, before any real run)

The first calibration (0 of 20 nulls an "edge") showed per-day means of
-2.9e9 R on two nulls: trades whose stop sat a hair from the entry (a flat
opening range, or a pullback low equal to the entry), where R is near zero
and net R = cost / R explodes. Real data has flat stretches too, so the
statistic as written is dominated by such trades. Added to both rules, for
every variant: **a trade whose risk |entry - stop| is under 10 bps of the
entry price is not taken** (counted with the skipped trades). A stop inside
the round-trip cost (13 to 19 bps here) is not a trade anyone would place.
The calibration is re-run against this file; nothing else changes. No real
data has been run through either rule.

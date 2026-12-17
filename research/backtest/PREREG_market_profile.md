# Pre-registration: the value-area "80% rule" and the initial-balance fade

Written BEFORE any value-area or initial-balance statistic is computed on
the bars below. Idea #21 under research/program/PROGRAM.md: discovery on
sessions up to 2025-11-30; the year from 2025-12-01 is locked for one
final exam. Nothing below changes after results exist; a change made after
the null calibration is a dated amendment made before the real run. The
code refuses the real run unless the calibration passed against this
file's exact SHA-256.

## Grounding

- 2026-12-13: the operator brought a social-media post about a futures day
  trader who trades two setups:
  1. "If price opens outside of [the previous day's] value area and it
     moves into that value area, on a five minute chart I wait until a
     candle establishes in that value. If it establishes in that value,
     there's an 80% rule that it's going to fill value."
  2. "The initial balance is the first hour of trading... There's a 90%
     chance that we're rejected on the first test. Not second test, first
     test."
- The rule comes from Market Profile (Steidlmayer; Dalton's Profile
  Reports, 1987-91, and *Mind Over Markets*). Dalton's classic version
  asks for two 30-minute periods inside value; the post's version asks for
  one 5-minute close.
- Public counts, none peer-reviewed. pitmate.io, QQQ and SPY as NQ and ES
  stand-ins, about two years: the far side reached 45% (49 of 108) and 57%
  (58 of 102) after two 30-minute closes inside value. tick-stream.xyz,
  NQ 2019-2026: about 45-50%, and a random band of the same width filled
  47% against the value area's 45%. tradingstats.net, ES and NQ 2015-2025:
  the initial balance is broken on 96-98% of days, and the first break
  holds to the close about 65% of the time. Nobody publishes a first-test
  rejection rate.
- A large payout is selected from many traders' accounts. It says the
  trader was paid, not that the setups have an edge.
- Disclosed priors against: every intraday and level rule in this ledger
  failed: ORB and VWAP at the New York open (#19-20), band levels (#13,
  #42, #45-46), sweep-and-reclaim (#47-48), the hourly flush (#49) and
  intraday momentum (#50-51). In #19 the real ORB breakouts did slightly
  better than random ones (-0.255 against -0.301 R a day on the nulls),
  which leans against fading the initial balance. Expectation, stated in
  advance: no edge in any of the four. The fill and rejection rates will
  sit near the nulls' rates, far below 80% and 90%.

## Data

Binance USD-M perpetual 5-minute klines for the trend book's ten coins
(BTC, ETH, BNB, SOL, XRP, ADA, DOGE, AVAX, LINK, DOT), cache/klines_5m. The
archive was fetched for PREREG_session_intraday.md and each monthly file
was checked against its published SHA-256; the code verifies every coin's
file against the manifest on load. Only bars opening before 2025-12-01
00:00 UTC are read; the code refuses any later bar (holdout.py). Sessions
run from 2020-01-01. A coin enters when its listing begins.

Binance, not Hyperliquid: Hyperliquid serves about 17 days of 5m history.
Fees below are Hyperliquid's.

## Sessions (two clocks, each its own hypothesis)

- **NY**: weekdays, 09:30-16:00 America/New_York (the US cash session the
  post's trader uses), 78 five-minute bars. The prior session is the
  previous weekday's. Holidays are not removed.
- **UTC**: every day, 00:00-24:00 UTC (crypto's daily candle), 288 bars.
  The prior session is the previous day.

A bar is named by its open time. A coin's session counts only if every bar
is present (and, for the value-area rules, every bar of its prior session).
The last entry is at the bar opening one hour before the session ends
(15:00 New York; 23:00 UTC). The time exit is the close of the session's
last bar.

## The value area (of the prior session)

- Price bins 2 bps of the prior session's last close wide, from its low.
- Each 5m bar's volume is spread equally over every bin its low-high range
  touches.
- POC: the bin with the most volume; a tie goes to the bin nearest the
  middle of the session's range, then the lower one.
- From the POC, repeatedly add the adjacent bin, above or below, with more
  volume (on a tie add both; at the range's edge add the other side) until
  the included volume is at least 70% of the session's.
- VAH is the top of the highest bin included; VAL is the bottom of the
  lowest bin included. A session with zero volume has no value area.

## VA, the value-area fill ("80% rule"), as the post states it

- Opened above value: the session's first open > VAH. The trade is short,
  and its target is VAL. Opened below (open < VAL): long, target VAH.
  Opened inside: no trade.
- Scan the session's bars in order. If a bar trades at or beyond the
  target before the trigger, or in the trigger bar itself, value filled
  without acceptance: no trade (counted). Otherwise the trigger is the
  first bar that CLOSES strictly inside (VAL, VAH).
- Entry at the next bar's open, at market, no later than the last entry
  bar. If that open is at or beyond the target, no trade (counted).
- Stop: the session's extreme on the side it opened, through the trigger
  bar (the highest high for a short, the lowest low for a long); the
  failed excursion outside value. If the entry is at or beyond the stop,
  no trade.
- Target: the far edge of value. Time exit at the session's end.

## IB, the initial-balance first-test fade

- IB: the high and low of the session's first hour (12 bars); IBR = IBH -
  IBL, mid M = (IBH + IBL) / 2.
- The first test: from bar 12 (the first bar after the IB), the first bar
  that trades at least 1 bp through IBH or IBL. If one bar goes through
  both, no trade (counted). If the first test comes after the last entry
  bar, no trade.
- At IBH: short, a resting limit at IBH, filled at IBH, or at the bar's
  open if the bar opened above it. At IBL: the mirror, long.
- Stop: IBH + 0.5 x IBR for a short (IBL - 0.5 x IBR for a long). Target: M.
  1:1 by design: on a random walk, the target comes first half the time,
  so the post's 90% has a clean baseline. If the fill is at or beyond the
  stop, no trade.
- On the entry bar, only the stop is checked. If that bar reaches the stop,
  the trade is stopped. The target counts only from the next bar.
- Time exit at the session's end.

## Fills and costs (every rule)

- Every trade whose risk |entry - stop| is under 10 bps of the entry is
  not taken (counted), as in PREREG_session_intraday.md's Amendment 1.
- A market entry or exit pays the 4.32 bps taker fee plus s bps slippage.
  s = 2 for BTC and ETH, 5 for the others.
- The stop fills at its level, or at the bar's open if the open is already
  beyond it. It is then s bps worse, plus the taker fee.
- A target is a resting limit. It fills at its level only if the bar trades
  at least 1 bp through it, and pays the 1.44 bps maker fee. The IB entry
  limit is filled under the same rule and also pays the maker fee.
- A bar that reaches both the stop and the target is taken as the stop.
- Net R = (price P&L after slippage - fees) / |entry - stop|, prices
  before slippage in the denominator. Funding is ignored (under 1 bp over
  a session).
- Harsh fills (a check): s doubled; targets and IB entries need 5 bps
  through. The IB first test is still the first bar 1 bp through; if that
  bar does not trade 5 bps through, the entry does not fill and there is
  no trade.

## The four hypotheses

| id | rule | clock |
|---|---|---|
| VA-NY | VA | NY |
| VA-UTC | VA | UTC |
| IB-NY | IB | NY |
| IB-UTC | IB | UTC |

Neighbours (plateau checks only):
- VA: VA30, with Dalton's acceptance. The trigger is the second of two
  consecutive 30-minute closes inside value (the closes of bars 5, 11, 17,
  ... counted from the session's start), with no bar reaching the target
  through the trigger bar. VA_EDGE, with a stop just outside value: VAH + 0.25 x (VAH -
  VAL) for a short, mirrored for a long.
- IB: IB_S25, with the stop at 0.25 x IBR beyond the tested side (the
  target is then 2R away). IB_S100, with the stop at 1.0 x IBR beyond
  (the target 0.5R away).

## The statistic and the test

For each hypothesis, trades are averaged into one number per session day:
the mean net R of that day's trades over the coins, on days with at least
one trade. Statistic: the mean of that daily series. p: two-sided, from a
circular block bootstrap of the daily series centred on zero (20-day
blocks, B = 10,000, seed 20270701, +1 correction). Holm across the four
hypotheses, alpha 0.05.

## Decision rule

A hypothesis has an **edge** only with all of:
1. Holm p < 0.05 and a positive mean;
2. positive in both halves of its trade days;
3. positive over the last 12 months of discovery (sessions from
   2024-12-01);
4. positive under harsh fills;
5. both neighbours positive (same clock);
6. positive mean net R in at least 6 of the 10 coins.

**Loses** if Holm p < 0.05 with a negative mean. Otherwise **not
established**.

If edge: the final exam, once (holdout.final_exam), on the locked year
with the rule unchanged. It must have a positive mean with one-sided
p < 0.05. Then paper on Hyperliquid's own prices.

## Null calibration, first

20 versions of the discovery archive with no predictable direction, built
as in PREREG_session_intraday.md. Each 5m bar is kept or mirrored about
the previous close by one random sign per timestamp, the same sign for
every coin. Volume is unchanged. Fat tails, volatility clustering, the
time-of-day pattern and the cross-coin correlation survive. Value areas
and initial balances still form, but price has no reason to respect them.
Seed 20270702. Every rule runs on every null, and so does the full
decision. The real run is allowed only if at most 2 of the 20 produce an
"edge" on any hypothesis. The nulls' mean net R is reported as each rule's
mechanical result (about minus the costs).

## Reported beside the test (descriptive, decides nothing)

- **The post's claims as probabilities**, each real rate with a 95%
  day-block bootstrap CI, beside the 20 nulls' mean and range and the
  claimed figure:
  - fill (claim 80%): of VA triggers, and of VA30 triggers, the share in
    which the far edge is touched by the session's end, stop ignored;
  - first-test rejection (claim 90%): of IB first tests, the share in
    which the midpoint is touched before price extends k x IBR beyond the
    tested side, for k = 0.25, 0.5 and 1.0. The first-test bar can only
    extend, and a bar that does both counts as extended. Also the share
    with neither by the session's end.
- Per rule: trades and skips, win rate, mean net and gross R, mean net
  bps, exits by kind, long against short, by coin, by year.

## What a result would and would not mean

The post's trader trades ES and NQ futures. This test asks whether the
setups work where this program trades: crypto perpetuals, on either clock.
A failure here says nothing certain about ES. The public counts above
cover that. An edge here would only earn the final exam, then paper
trading; it would not be traded from this test.

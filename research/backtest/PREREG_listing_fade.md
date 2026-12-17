# Pre-registration: fade new perp listings

Written BEFORE any listing event is measured. Idea #8 under
research/program/PROGRAM.md: discovery on events that exit on or before
2025-11-30; the year from 2025-12-01 is locked for one final exam. Nothing
below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run.

## Grounding

- 2026-12-08: round 2's first idea. Many tokens list with a small float, a
  high fully diluted valuation and scheduled unlocks; the common
  observation (2023-25) is that new listings drift down against BTC over
  their first weeks.
- Disclosed doubts: (1) in hype years (2021) listings often pumped;
  (2) shorts of new listings pay heavy funding when the crowd is short;
  (3) a short can lose several times its stake in a squeeze; (4) the
  observation is anecdotal, and survivorship cuts both ways (delisted
  coins are in the archive). Expectation, stated in advance: not
  established.

## Data

- Prices: the H-WIDE archive (Binance USD-M daily, 930 USDT contracts incl.
  delisted, checksummed, Amendment 1 holes filled), unchanged.
- Funding: the funding_crowding archive (Binance fundingRate, checksummed),
  extended by the same fetch to every event contract it lacks.
  funding_crowding.daily_funding gives F[d, j]; a missing day counts as
  zero funding.

## The events

A listing is a contract whose first daily bar is on or after 2020-01-01
(contracts already trading when the archive starts are not new). Day f is
its first bar. Enter at the close of f + 1 (the second daily close): short
the contract, long BTC, equal notional. Exit both at the close of
f + 1 + H, H = 30 (a contract with no bar by then exits at its last
close). Only events whose exit day is on or before 2025-11-30 count.

Event value, in simple returns per unit of notional on each leg:
BTC's return - the contract's return, + the funding the short receives
(the sum of the contract's F over the held days) - the funding the BTC long
pays, - costs: 4 trades at 9.32 bps.

- **LF1**: as above.
- **LF2**: the same with a squeeze stop. If a day's high reaches 1.5x the
  entry price, the short closes at max(1.5 x entry, that day's open) plus
  25 bps of slippage, and the BTC leg closes at that day's close.

## The test

Events are grouped by entry day (the mean of a day's event values); the
statistic is the mean over entry days, in bps. p: a circular block
bootstrap over the time-ordered entry days (blocks of 5, B = 10,000, seed
20261220), two-sided, centred on the observed mean. Holm across LF1 and
LF2.

**Edge** only with all of: Holm p < 0.05 and a positive mean; positive in
both halves of the entry days; positive with harsh fills (14.32 bps a
trade); both holding neighbours positive (H = 14 and 60); positive
entering at the fifth daily close instead of the second; positive without
the contract that made the most. **Loses** if Holm p < 0.05 and negative.
Otherwise **not established**.

If edge: the final exam, once: the same statistic on events exiting in
the locked year must be positive with one-sided p < 0.05.

## Null calibration, first

The usual trend-free null keeps each contract's own average drift, which
for new listings is the effect under test. So the null here removes trend
AND drift: trend_exits.null_ohlc with drift=False (seed 20261221); the
funding is shuffled across contracts each day
(funding_crowding.permute_funding). At most 2 of 20 may produce an "edge"
for either hypothesis.

## Reported beside the test (descriptive)

Event counts by year, the share of positive events, the mean before costs,
the funding leg's mean, the worst single event, the stop's hit rate (LF2),
and results by listing year.

## Addendum 1 (2026-12-08, after the discovery run, BEFORE the final exam)

LF2 was an edge on discovery. A descriptive check, not registered, showed
that the same trade on established coins also earned money on the same
dates (+226 bps per event against the listings' +600), so part of the edge
is BTC outperforming alts in general. To make the exam answer "new listings
specifically", it gains a second condition. Fixed now, before any
locked-year price is read:

- **Exam events**: LF2 events (the rule above, unchanged) whose exit day is
  in the locked year, 2025-12-01 to 2026-11-30.
- **Condition 1 (as registered)**: the mean net value per entry day is
  positive with one-sided p < 0.05 (the same circular block bootstrap,
  blocks of 5, B = 10,000, seed 20261222, centred on the observed mean).
- **Condition 2 (new)**: the listing-specific spread is positive. For each
  exam event, the placebo is the mean LF2 value, entered on the same day
  and held the same way, of every established contract: in the
  point-in-time top-100 universe on the entry day, first bar at least 365
  days earlier, not BTC. The spread is the event's value minus its
  placebo; the statistic is the mean spread over exam events (events with
  no placebo are left out), and it must be above zero.

**Passed** only if both hold; otherwise **failed**, and LF2 does not go to
paper trading. One sitting, recorded by research/program/holdout.py.

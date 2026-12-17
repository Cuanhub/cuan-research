# Pre-registration: the pre-FOMC drift in BTC and ETH

Written BEFORE any FOMC-window statistic is computed on the bars below.
Idea #23 under research/program/PROGRAM.md: discovery on events up to
2025-11-30; the year from 2025-12-01 is locked for one final exam. Nothing
below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run. The code
refuses the real run unless the calibration passed against this file's
exact SHA-256.

## Grounding

- 2026-12-15: round 4, next in the queue. If real, this would be an
  overlay. It holds positions about 8 days a year, so it can share capital
  with the trend book.
- Published. Lucca & Moench (2015, Journal of Finance) found US equities
  rose sharply in the 24 hours before scheduled FOMC statements, 1994-2011.
  Kurov, Wolfe & Gilbert (2021, Finance Research Letters) found that drift
  disappeared after 2015, while Ben Dor & Rosa (2019) found no change.
  Crypto evidence is thin and mixed: one study reports about +1% for
  Bitcoin on the day before the announcement and about -1% on the day
  itself; another, of 43 announcements from 2021 to 2026, finds nothing
  systematic.
- Disclosed priors against: the equity effect faded once published, and
  #10 found no calendar effect in BTC/ETH (#37-39). There are about 46
  events, so power is low. Expectation, stated in advance: not
  established.

## Events

Scheduled FOMC statement days, from the Federal Reserve's calendar pages
(federalreserve.gov/monetarypolicy/fomccalendars.htm and
fomchistorical2020.htm, read 2026-12-15). Statements are released at
14:00 America/New_York. Unscheduled meetings (2020-03-03, 2020-03-15) and
the cancelled 2020-03-18 meeting are excluded.

Discovery (46):
2020-01-29, 2020-04-29, 2020-06-10, 2020-07-29, 2020-09-16, 2020-11-05,
2020-12-16; 2021-01-27, 2021-03-17, 2021-04-28, 2021-06-16, 2021-07-28,
2021-09-22, 2021-11-03, 2021-12-15; 2022-01-26, 2022-03-16, 2022-05-04,
2022-06-15, 2022-07-27, 2022-09-21, 2022-11-02, 2022-12-14; 2023-02-01,
2023-03-22, 2023-05-03, 2023-06-14, 2023-07-26, 2023-09-20, 2023-11-01,
2023-12-13; 2024-01-31, 2024-03-20, 2024-05-01, 2024-06-12, 2024-07-31,
2024-09-18, 2024-11-07, 2024-12-18; 2025-01-29, 2025-03-19, 2025-05-07,
2025-06-18, 2025-07-30, 2025-09-17, 2025-10-29.

Locked year, for the final exam only (8): 2025-12-10, 2026-01-28,
2026-03-18, 2026-04-29, 2026-06-17, 2026-07-29, 2026-09-16, 2026-10-28.

## Data

Binance USD-M 5-minute klines for BTC and ETH (cache/klines_5m, checked
against its manifest on load; fetched for PREREG_session_intraday.md, each
monthly file checked against its published SHA-256). No bar opening on or
after 2025-12-01 is read in discovery. A window with any 5m bar missing is
dropped for that coin, and the drop is counted.

## FD1, the trade

- Window: from the open of the 5m bar at 14:00 New York on the day before
  the statement, to the close of the 13:55 bar on the statement day. That
  is 24 hours, ending before the release.
- Long BTC and ETH, equal notional.
- Event net = the mean over the two coins of (exit / entry - 1), minus
  costs: 4.32 bps taker fee plus 2 bps slippage on each side, plus 3 bps
  of long funding for the day, so 15.64 bps.
- Harsh (a check): slippage of 4 bps a side, so 19.64 bps.

## The test

The question is whether the pre-FOMC window beats ordinary 24-hour
windows.

- **Ordinary windows**: the same 14:00-to-13:55 window ending on any
  discovery day with the same weekday as the event, excluding statement
  days, the days after them, and the unscheduled and cancelled meeting
  days.
- **Null distribution**: 10,000 draws (seed 20270901). Each draw takes,
  for every event, one random ordinary window with that event's weekday,
  and records the mean event net over the draw.
- **p**: (1 + the number of draws whose |mean - C| >= |observed - C|) /
  10,001, two-sided. C is the mean over the draws.

## Decision rule

FD1 is an **edge** only with all of:
1. p < 0.05 and a mean event net above C and above zero;
2. a positive mean net in both halves of the events (the first 23 and the
   last 23);
3. positive for BTC alone and for ETH alone;
4. positive under harsh costs;
5. positive for both neighbour windows: 12 hours (02:00 to 13:55 New York
   on the statement day) and 48 hours (from 14:00 two days before);
6. positive without the best calendar year.

It **drifts down** if p < 0.05 with the mean below C; that is recorded,
not traded. Otherwise **not established**.

If edge: the final exam, once (holdout.final_exam), on the 8 locked-year
events with the rule unchanged. The mean net must be positive, with
one-sided p < 0.05 against that year's ordinary windows. Eight events
give very low power (disclosed): a pass would need a large effect.

## Null calibration, first

20 pseudo-event sets (seed 20270902). Each replaces every real event with
a random ordinary day of the same weekday, and the real events stay
excluded. Each set runs through the full decision, with its ordinary
windows drawn from the days left (B = 2,000). The real run is allowed only
if at most 2 of the 20 produce an "edge".

## Reported beside the test (descriptive, decides nothing)

- Every event's gross return per coin.
- Mean gross and net by year.
- The post-announcement window, from 14:00 on the statement day to 14:00
  the next day (one study reported about -1%).
- The ten-coin basket over the same pre-FOMC window.
- The ordinary windows' mean and spread.

## What a result would and would not mean

An edge here would only earn the final exam, and then paper trading as an
overlay on the trend book's capital. A failure closes the idea for crypto
on this evidence. It says nothing about equities.

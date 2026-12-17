# Pre-registration: open interest and price (squeezes and crowded longs)

Written BEFORE the open-interest data is fetched and before any result
exists (one day's file, BTCUSDT 2022-06-01, was opened to read its columns;
no statistic was computed). Idea #12 under research/program/PROGRAM.md:
discovery on weeks ending up to 2025-11-30; the year from 2025-12-01 is
locked for one final exam. Nothing below changes after results exist; a
change made after the null calibration is a dated amendment made before
the real run.

## Grounding

- 2026-12-10: round 2's fifth idea. Open interest (OI) is the number of
  perp contracts outstanding. The trader's reading: a price fall while OI
  rises means new shorts are piling in, who must later buy back (a squeeze);
  a price rise while OI rises means new leveraged longs, who are forced out
  on the next dip (crowded longs).
- Disclosed priors. (1) Positioning and crowding studies for crypto are
  thin and mixed. (2) This ledger's funding test (#30, #31) found crowded
  longs kept rising rather than unwinding. (3) Ten coins over about five
  years is a small sample. Expectation, stated in advance: not established
  for both.
- Design choice made to isolate OI from price: each hypothesis compares
  coins with the SAME sign of past return, split only by the sign of the OI
  change, so a plain short-term reversal or momentum in price cannot pass
  as an OI effect.

## Data

- Prices: the H-WIDE archive (Binance USD-M daily, UTC days), unchanged,
  for the ten coins BTC ETH BNB SOL XRP ADA DOGE AVAX LINK DOT (USDT perps).
- Open interest: Binance's daily metrics archives
  (data/futures/um/daily/metrics/{SYM}/), each file checked against its
  published SHA-256, every day the archive lists from 2020-09-01 to
  2026-11-30. A day's OI is sum_open_interest (in coins, so it does not
  move with price) at the day's last 5-minute row at or after 23:00 UTC;
  without such a row the day has no OI.
- Funding: the funding_crowding archive, as there.

## Weeks and signals

Weeks run from one Sunday close (UTC) to the next. At Sunday close t, for
each coin with a price at t and t-7 and OI at t and t-7:
R = C_t / C_{t-7} - 1 (past week's return) and G = OI_t / OI_{t-7} - 1.
The outcome is the coin's next-week return minus the equal-weight mean of
the ten coins' next-week returns (excess return; coins without a price at
t+7 are left out of that week).

- **OI1 (squeeze)**: among coin-weeks with R < 0, mean excess return of
  those with G > 0 minus mean excess return of those with G <= 0.
  Direction: positive.
- **OI2 (crowded longs)**: among coin-weeks with R > 0, the same difference
  (G > 0 minus G <= 0). Direction: negative.

Each week's difference is formed within the week (mean of the G > 0 group
minus mean of the G <= 0 group, both needing at least one coin); the
statistic is the mean over weeks that have both groups.

## The test

p: circular block bootstrap over weeks (4-week blocks, B = 10,000, seed
20261229), two-sided, centred on the observed mean. Holm across the two.

The trade, for each: every week with both groups, long the group in the
registered winning direction and short the other, each side equal-weight
with gross 1 (+0.5 and -0.5); OI1 longs G > 0, OI2 shorts G > 0. Net per
week = the difference in the registered direction - 18.64 bps of costs
(each side in and out at 9.32 bps per unit of gross) - the week's funding
paid net (long side pays its funding, short side receives its own;
missing funding counts as zero).

**Edge** only with all of: Holm p < 0.05 in the registered direction; the
same sign in both halves (by week count); the trade's mean net per week
positive, and still positive with harsh fills (14.32 bps a trade, 28.64 a
week); the same sign with 3-day and 14-day look-backs for R and G (both
neighbours); the same sign without the coin that contributes most.
**Wrong way** if Holm p < 0.05 against the registered direction.
Otherwise **not established**.

If edge: the final exam, once: the same statistic on weeks ending in the
locked year must have the registered sign with one-sided p < 0.05, and the
trade's net must be positive.

## Null calibration, first

20 null versions (seed 20261230): in each week, the G values shuffled at
random across the coins that have one, which keeps price behaviour and the
number of rising-OI coins but breaks the link between them. At most 2 of 20
may produce an "edge" for either hypothesis.

## Reported beside the test (descriptive)

The number of coin-weeks in each cell (R sign x G sign) and their mean
excess return; results by year; the trade's mean before and after costs
and funding; the OI archive's first day per coin and its missing days.

## Amendment 1 (2026-12-10, before any OI data was read or any result existed)

Clarifications only, made while writing the code; the download was running
and nothing had been loaded:
- The trade's price P&L is that of the +0.5 / -0.5 book: half the
  difference, in the registered direction. Net per week = 0.5 x difference
  - 18.64 bps - net funding, where net funding = 0.5 x (mean funding of the
  long group) - 0.5 x (mean funding of the short group) over the week's 7
  P&L days. (The sentence "the difference ... - 18.64 bps" would have
  counted the price P&L twice; the stricter reading is taken.)
- "Without the coin that contributes most": the statistic is recomputed
  with each coin left out in turn; the condition holds only if every one of
  the ten keeps the registered sign (the coin whose removal hurts most is
  the binding one, and it is reported).
- A week enters the discovery set when its outcome week ends on or before
  2025-11-30 (bar t+7 opens before 2025-12-01).

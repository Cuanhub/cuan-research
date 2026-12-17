# The research program: how a new idea becomes money

Started 2026-12-04. The goal is a second and third source of return that is
real, and independent of the trend book, so that the whole system's Sharpe
rises toward ~2 (at half-Kelly leverage that compounds about x4.5 a year;
the trend book alone, ~x1.6). Many ideas will be tried. Trying many ideas
manufactures false winners -- about one in twenty at the 5% level, each
looking exactly like a real one -- so the program has rules that do not bend.

## The four gates

1. **Written first.** Every idea gets a pre-registration (rules, data, costs,
   statistic, decision) before its data is fetched or read. Changes after the
   null calibration are dated amendments made before the real run.
2. **Calibrated.** The test runs on 20 trend-free versions of the data
   first; at most 2 may produce a false "edge", or the test is fixed before
   any real data runs through it.
3. **Discovery, then one final exam.** New ideas are tested on data up to
   2025-11-30 only. The year 2025-12-01 to 2026-11-30 is locked
   (`research/program/holdout.py` refuses it). An idea that passes discovery
   is run on the locked year exactly once, with the rule unchanged; it must
   be positive there and its p must be below 0.05 one-sided for the same
   direction. Fail, and the idea is dead -- no retakes, no "small tweak".
4. **Paper, then the operator.** A survivor trades on paper for at least 60
   days on Hyperliquid's own prices, under its own pre-registration. Only
   then does it go to the operator for money, as a dated amendment.

## The ledger

`LEDGER.md` lists every hypothesis ever registered, including every one
that failed. Its running count is the denominator: with N hypotheses tested
at alpha 0.05, about N/20 false edges are expected from chance, and a
discovery is read against that number, not alone.

## Daily cadence

Each research session takes the top 1-3 ideas from `QUEUE.md`, runs them
through the gates, adds them to the ledger and reports: what was tested, the
verdict, the ledger count. Ideas are ranked by prior evidence, not by hope.

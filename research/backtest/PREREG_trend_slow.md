# Pre-registration: a slow-trend sleeve beside the trend book

Written BEFORE any slow-trend book is run. Idea #17 under
research/program/PROGRAM.md: discovery on P&L days up to 2025-11-30; the
year from 2025-12-01 is locked for one final exam. Nothing below changes
after results exist; a change made after the null calibration is a dated
amendment made before the real run.

## Grounding

- 2026-12-13: the trend family is the only one with evidence in this
  ledger (two edges, and the live book's forward trial and live record).
  The classic time-series momentum horizon is 1 to 12 months (Moskowitz,
  Ooi & Pedersen 2012, Journal of Financial Economics), far slower than the
  live rule's 14/28/56 days. A slower signal should enter and exit at
  different times, so a blend could be smoother than the live rule alone.
- Disclosed priors against: the breakout sleeve (#36) was 0.92 correlated
  with the live rule and lowered the blend's Sharpe; H-WIDE (#23) found
  more of the same trend adds little; RF1 (#32), a 200-day direction
  filter, was not established. The live rule's parameters were chosen on
  data through 2026-11-11, so the locked year is not clean for BASE; it is
  clean for this blend, which has never been run. Expectation, stated in
  advance: not established.

## Data and books

The H-WIDE archive, unchanged. BASE: the live rule on the ten live coins,
as in PREREG_trend_breakout.md.

**SLOW**: the live rule's sizing (trend_wide.targets: weight = signal x
50% / the coin's 30-day volatility / the number of eligible coins, capped
at 2/N) with the signal changed to the mean sign of the 90-, 180- and
365-day returns (trend_daily.features with those look-backs). A coin is
eligible once all three returns and its volatility exist and it has 120
days of history (as BASE). The engine is the same (25% band, 25% disaster
stop, 9.32 bps a trade).

**MIX** = 0.5 x BASE's daily net + 0.5 x SLOW's daily net.

## The test

Statistic: Sharpe(MIX) - Sharpe(BASE), annualised, on BASE's discovery
days (2020-01-01 to 2025-11-30). p: paired circular block bootstrap (28-day
blocks, B = 10,000, seed 20270501), two-sided, centred on the observed
difference. One hypothesis, alpha 0.05.

**Better** only with all of: p < 0.05 and a positive difference; positive
in both halves; positive with harsh fills (14.32 bps a trade, stop slippage
doubled, in both books); both neighbours positive (SLOW with 60/120/240
and with 120/240/365 look-backs); positive on the point-in-time top-25
universe (H-WIDE's WIDE as BASE, and SLOW on the same universe); MIX's
mean return positive. **Worse** if p < 0.05 and negative. Otherwise
**not established**.

If better: the final exam, once: the same statistic on the locked year must
be positive with one-sided p < 0.05.

## Null calibration, first

20 trend-free versions (trend_exits.null_ohlc, seed 20270502). At most 2 of
20 may produce a "better".

## Reported beside the test (descriptive)

SLOW's own return, volatility, Sharpe and worst drawdown; the correlation
of SLOW and BASE; MIX's figures; the share of days SLOW is flat; results by
year.

## Amendment 1 (2026-12-13, after the null calibration, before any real run)

The calibration (seed 20270502) FAILED: 3 of 20 trend-free archives gave
"better", and the mean Sharpe difference on them was +0.172 (SE 0.052,
range -0.125 to +0.711). The blend has a mechanical head start: the slow
sleeve trades far less, so on data with no trend the mix pays less cost
than BASE. The test as written would credit the slow signal with that.

Amended test: the null hypothesis is that the difference equals the
mechanical head start, OFFSET = +0.172. p comes from the same paired
bootstrap, centred on the observed difference: the share of resampled
differences at least |observed - OFFSET| from the observed. **Better**
needs p < 0.05 with observed > OFFSET, and all the other conditions as
before (each still against zero). **Worse** needs p < 0.05 with observed <
OFFSET. A fresh calibration on 20 new trend-free archives (seed 20270503),
with the same rule and OFFSET, must again produce at most 2 "better" before
the real run.

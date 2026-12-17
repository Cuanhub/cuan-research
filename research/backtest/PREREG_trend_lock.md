# Pre-registration: lock in half the profit once a trend trade is well up

Written BEFORE any return, P&L or exit of the rules below is computed. The
archive, the book, the fills, the statistic and the decision rule are those of
PREREG_trend_exits.md (2026-11-15), which this file reuses unchanged unless it
says otherwise. Nothing below changes after results exist; the code refuses the
real run unless the null calibration passed against this file's exact SHA-256.

## Grounding

- 2026-11-24: the live trend book is short all ten coins and in profit, and
  the venue shows returns on margin of +12% to +83% a coin at the 5x
  margin setting. The operator proposed: "if we are 100% up on a trade we
  should reset the SL to 50% P so we don't lose all of our P, especially if we
  are holding positions for days and then things reverse", and asked for the
  data on whether that beats the live rule.
- "100% up" is read as the venue's return on margin; at 5x that is a 20% price
  move from the average entry. "Reset the SL to 50% P" is read as a stop that
  keeps half of that: 10% beyond the average entry, on the profit side.
- Disclosed priors. (1) The question was asked during a winning trade, as the
  last one was. (2) The exit study (results/trend_exits) already tested a
  stop moved to entry once a trade is 10% up (BE10): -2.45 bps a day, not
  established; its neighbour BE20 (moved to entry at 20%) was -0.84 bps a
  day. This rule sits between BE20 and no change, so it is not a fresh idea
  for this archive; it is a different level on the same mechanism. (3) Same
  archive and window as H-TREND and the exit study, so not a fresh test of
  the trend edge. Expectation, stated in advance: neither rule beats the live
  rule; both are within noise of it or worse.

## The rules

As in the exit study, "entry" is the average entry price as the venue shows
it, a trade starts when a coin opens or flips sign and ends when it is flat,
and profit is read only at the daily pass (the close), because the live book
acts only there. The live 25% daily stop still rests whenever it is nearer.

**BASE**, the live rule, as in the exit study.

Two hypotheses, each one change to BASE:

- **LOCK20** (the operator's rule): once a pass finds the trade 20% in profit
  from its average entry, a stop rests 10% in profit from the average entry
  (half of 20%) for the rest of the trade. It does not move again.
- **TRAIL20** (the same idea, ratcheting): once a pass finds the trade 20% in
  profit, a stop rests at half of the best profit any pass of this trade has
  seen, from the average entry, and moves up with it at each pass. If a pass
  closes already beyond that level, the stop fills on the next day's bar (at
  its open when the open is beyond it), with the exit study's stop fills.

After either stop fills, the coin stays flat until its target changes sign
(as BE10, SL10). The average entry moves when the position is added to,
which can move the locked level; that is how the venue's own number moves.

Neighbours, used only by the plateau check: LOCK15 and LOCK30 (trigger at 15%
or 30%, keep half of it); TRAIL15 and TRAIL30.

## The statistic, test and decision

Exactly as the exit study: d = the rule's daily net minus BASE's on the same
days; mean of d; two-sided p from a circular block bootstrap centred on zero
(28-day blocks, B = 10,000, seed 20261124, +1 correction); Holm across the two
hypotheses, alpha 0.05.

A hypothesis is **better** only with all five of the exit study's checks
(Holm p < 0.05 with a positive mean; positive in both halves; worst drawdown
no deeper than BASE's; both neighbours positive; positive under harsh fills).
**Worse** if Holm p < 0.05 with a negative mean. Otherwise **not
established**, and the live rule stays.

## Null calibration, first

20 trend-free archives made by the exit study's null (each day's bars, all
coins together, kept or mirrored by one random sign, drift added back), seed
20261125. The real run is allowed only if at most 2 of the 20 produce a
"better". The mean difference of each rule on the nulls is reported as its
mechanical effect.

## What is reported beside the test (descriptive, decides nothing)

Per rule: return a year, volatility, Sharpe, worst drawdown, dollars a year
per $1,000, lock stops a year, how many trades ever reached the trigger, and
P&L by year. What the lock stops gave up: for each lock-stop exit, the P&L
BASE made on that coin from the exit to the end of BASE's trade.

## What a "better" would and would not mean

A better here would justify a dated amendment to PREREG_live.md that starts a
new run; it would not be applied to the running book mid-run. A "not
established" means the data give no reason to change the live exit.

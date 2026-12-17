# Pre-registration: relative trend, altcoins priced in BTC

Written BEFORE any relative-trend statistic is computed on the data below.
Idea #22 under research/program/PROGRAM.md: discovery on P&L days up to
2025-11-30; the year from 2025-12-01 is locked for one final exam. Nothing
below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run. The code
refuses the real run unless the calibration passed against this file's
exact SHA-256.

## Grounding

- 2026-12-14: round 3 is exhausted, and the operator asked for the next
  test and for more edges. Daily trend is the program's only edge (#11-12).
  It trades the market's direction: it is long or short each coin in
  dollars, and its long leg earned nearly all of its gross return (+44%/yr
  against +1%/yr for the short leg, results/trend_daily). It has no view
  on rotation between BTC and the altcoins: the alt seasons, and the long
  stretches when altcoins bleed against BTC.
- This test applies the live rule's own signal to each altcoin's price in
  BTC: long the altcoin and short BTC when the ratio trends up, the
  reverse when it trends down. Time-series momentum works on currency
  crosses (Moskowitz, Ooi & Pedersen 2012; Menkhoff, Sarno, Schmeling &
  Schrimpf 2012), and an altcoin/BTC ratio is a cross.
- Disclosed priors against: cross-sectional momentum on the top 50 found
  no persistence in relative performance (#26-27: Sharpe -0.21 and -0.00,
  drawdowns of -72%). The ten coins' trend results are partly hindsight
  (#23: the same rule on a point-in-time top 25 earned Sharpe 0.50 against
  1.15), so this test uses the point-in-time universe. A pair carries two
  legs of costs. Rotation may also be mostly the market factor in another
  form: altcoins fall harder than BTC when everything falls. Expectation,
  stated in advance: not established, and no improvement to the live book.

## Data

- Prices and volumes: Binance USD-M perpetual daily klines (cache/
  futures_1d, fetched for PREREG_trend_wide.md): every USDT contract the
  archive lists, delisted ones included, each monthly file checked
  against its published SHA-256 and the archive against its manifest.
  Exclusions are as in PREREG_trend_wide.md (dated contracts; stablecoin
  and index bases).
- Funding: Binance's settled funding rates per contract (cache/funding,
  fetched for PREREG_funding_crowding.md, each file checked against its
  SHA-256), summed per UTC day.
- P&L days from 2020-01-01 to 2025-11-30. The code refuses any later day
  (holdout.py).

## The universe, day by day

On day t: the 25 contracts other than BTC with the highest median daily
quote volume over days t-29..t, among contracts with a bar on t and on t+1
(H-WIDE's universe with BTC removed). It is decided from data up to t.

## RT, the relative-trend book

- For each altcoin, the ratio series R = its close / BTC's close.
- The live rule's features on R (research/backtest/experiments/
  trend_daily): the mean sign of the 14-, 28- and 56-day changes of R, the
  30-day volatility of R's daily log changes (annualised), and 120 days of
  history.
- Altcoin weight = signal x (50% / R's volatility) / n, capped at 2 / n.
  Here n is the number of eligible altcoins in the day's universe. The BTC
  weight is minus the sum of the altcoin weights: each pair's dollar legs
  match, and the BTC legs net into one position.
- The engine is the live book's (trend_exits.run, BASE): the 25% band per
  position, the 25% disaster stop reset at each pass, capital fixed.
- Costs: 9.32 bps a trade on every leg.
- Funding: actual. A long pays the day's settled Binance rates for its
  contract and a short receives them, on the notional held into the day.
  Where a held contract has no funding record for a day, a long pays
  3 bps and a short receives nothing (the live study's convention). Those
  coin-days are counted.

**TEN**, the baseline, is the live rule on BTC, ETH, BNB, SOL, XRP, ADA,
DOGE, AVAX, LINK and DOT from this archive, with the same costs and the
same actual funding.

## The two hypotheses

- **RT1, is relative trend an edge?** Statistic: the Sharpe of RT's daily
  net (annualised x sqrt(365)), tested against OFFSET_RT1.
- **RT2, does it improve the live book?** The MIX is the average of RT's
  and TEN's daily nets (half the capital each). Statistic: Sharpe(MIX) -
  Sharpe(TEN), tested against OFFSET_RT2.

Both run on the same P&L days: from the first day both RT and TEN hold
something, to 2025-11-30.

p for RT1: a circular block bootstrap of RT's daily net (28-day blocks,
B = 10,000, seed 20270801), two-sided, with the distribution centred on
the observed Sharpe and the deviation measured from the offset. For RT2: a
paired circular block bootstrap of the two daily series, the same way.
Holm across the two, alpha 0.05.

## Decision rule

RT1 is an **edge** only with all of:
1. Holm p < 0.05, Sharpe above OFFSET_RT1, and Sharpe above zero;
2. Sharpe above zero in both halves of the P&L days;
3. Sharpe above zero at 14.32 bps a trade;
4. Sharpe above zero for both look-back neighbours (10/21/42 and
   21/42/84) and both universe neighbours (15 and 40 altcoins);
5. Sharpe above zero without its best altcoin. The best altcoin is the one
   whose leg earned the most; it is removed from the universe, and the
   next one by volume takes its place.

RT1 is **worse** if Holm p < 0.05 with the Sharpe below the offset.
Otherwise it is **not established**.

RT2 is **better** only with all of:
1. Holm p < 0.05, the difference above OFFSET_RT2, and the difference
   above zero;
2. the difference above zero in both halves;
3. the difference above zero at 14.32 bps a trade for both books;
4. the difference above zero with each look-back neighbour of RT in the
   mix.

RT2 is **worse** if Holm p < 0.05 below the offset. Otherwise it is **not
established**.

If RT1 is an edge and RT2 is better: the final exam, once (holdout.
final_exam), on the locked year with the rules unchanged. RT2's difference
must be positive with one-sided p < 0.05 against its offset. A single year
gives this low power (disclosed); a pass leads to paper trading, and a
failure ends the idea. If RT1 is an edge but RT2 is not better, the sleeve
does not help the book. It is recorded and not traded.

## Null calibration, first (two stages, fixed here)

Null archives come from trend_exits.null_ohlc with drift, applied to the
whole discovery panel. Each day, all contracts together are kept or
mirrored about the previous close by one random sign. Each contract's own
mean daily log return is then added back. Trends die, in dollars and
relative to BTC. Drift and relative drift survive (altcoins that bleed
against BTC still bleed), as do volatility, the cross-section and the
volume ranks. Funding is the real record.

- **Stage A** (seed 20270802): 20 null archives. OFFSET_RT1 is RT's mean
  Sharpe over them, and OFFSET_RT2 is the mean difference. A drift-only
  head start is therefore not credited as skill.
- **Stage B** (seed 20270803): 20 fresh null archives, each through the
  full decision above against the stage-A offsets (bootstrap B = 2,000).
  The real run is allowed only if at most 2 of the 20 produce an "edge"
  for RT1 or a "better" for RT2.

## Reported beside the test (descriptive, decides nothing)

RT's return, volatility and worst drawdown. Gross return, costs and
funding. Turnover. The altcoin legs against the BTC leg. Long-altcoin
pairs against short-altcoin pairs. By year, and the top altcoins by
contribution. Its daily correlation with TEN. The same rule on the ten
coins' altcoins (the hindsight universe), for comparison only. The share
of RT's return that the stage-A nulls (drift alone) already give.

## What a result would and would not mean

An edge here is a lead only. It sits the final exam and then paper
trading; it would not be traded from this test. A failure says that
rotation between BTC and the altcoins is not a second trend this rule can
harvest after costs. It says nothing against the live book.

## Amendment 1 (2026-12-14, after the failed null calibration, before any real run)

The calibration failed. Stage B gave 3 of 20 fresh trend-free archives an
"edge" for RT1 or a "better" for RT2, where at most 2 are allowed (nulls 6,
8 and 17). No real data has been run through either test. The failed
calibration file is kept as results/relative_trend/null_calibration_failed.json.

Why: the 28-day-block bootstrap understates how much a relative-trend
book's Sharpe varies between trend-free worlds. A long/short pair book
rides chance relative trends that last months, and 28-day blocks cut them
apart. Across the 40 archives run, RT1's Sharpe ranged from -1.25 to
+0.57, and stage A's mean (-0.61, from 20 archives) sat 2 standard errors
below stage B's (-0.32). The offset was too imprecise and the bootstrap
too narrow.

The fix. Everything else is unchanged:
- **Stage A** grows to 200 trend-free archives (seed 20270802; its first
  20 are the archives already run). OFFSET is the mean statistic over the
  200.
- **p comes from the null distribution itself** (a Monte Carlo test), not
  from a bootstrap: p = (1 + the number of the 200 archives whose
  |statistic - OFFSET| >= |observed - OFFSET|) / 201, two-sided, for RT1's
  Sharpe and RT2's difference alike. Holm across the two. The report gives
  the 2.5-97.5% range of the 200 as where a trend-free world lands.
- **Stage B** is re-run on 20 fresh archives with a new seed, 20270804.
  The amendment is not tuned to the archives that fired. The pass rule is
  unchanged: at most 2 of 20.

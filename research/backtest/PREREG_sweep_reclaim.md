# Pre-registration: sweep-and-reclaim at liquidity levels, on every coin

Written and committed BEFORE any sweep-and-reclaim trade is computed on real
bars. Idea #27 under research/program/PROGRAM.md: discovery on trades decided
before 2025-12-01; the year 2025-12-01 to 2026-11-30 is locked for one final
exam. Nothing below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run. The code is
`research/backtest/experiments/sweep_reclaim.py`, tested on synthetic bars in
`test_backtest_sweep_reclaim.py`.

## Grounding

- 2026-12-17: the operator asked for "a proper test on sweep and reclaim
  across all our coins".
- The idea, in the operator's terms: stops and breakout orders rest beyond
  obvious highs and lows (liquidity). A move through them fills those orders
  (the sweep). If price then closes back on the near side (the reclaim), the
  move had no follow-through, and price should turn the other way.
- Mechanism outside this project's data: Osler (2003, 2005) found that
  stop-loss orders cluster just beyond recent extremes and round numbers in
  FX, and that triggered stops accelerate the move (a cascade). This trade
  waits for the cascade to finish and price to come back. Practitioner forms:
  "turtle soup" (Connors and Raschke 1995), the swing failure pattern.
- Prior evidence in this program, all against:
  - #47 SR1, this entry at demand bands: near miss (+0.39R excess, p 0.057,
    n 85);
  - #48, SR1 unchanged on 119 other coins: not replicated (-0.129R a trade);
  - the band event study (results/band_events, exploration 2020-2023): a
    band adds nothing over a same-size hourly drop;
  - #49, buying market-wide hourly drops: not established, 2025 negative;
  - every intraday session rule so far lost its costs (#19-20, #50-51,
    #55-58).
- What has been seen: these 1h bars (the 30 band coins and the 119
  replication coins, 2020-2025) were used by #42-49 for band trades, band
  events and the flush reversal. No sweep of a day, week or swing level has
  been computed on any real bar. For this file only data-health facts were
  read: coin counts, date ranges, locked-year coverage.
- The machinery was run on random walks before this file was written, as a
  check of the code, never of a market: seeds 3, 7, 11, 20270500,
  20270501-510, 20270601-620 and 20270701-703, none of them the registered
  null seeds. In two batches of archives of 12 coins x 5,000 bars (seeds
  20270501-510, then 20270601-620), every cell (three level kinds x three K)
  had a mean excess within 2 standard errors of zero (largest |t| 1.98).
- Expectation, stated in advance: not established.

## Data

- Binance USD-M perpetual 1h bars (data.binance.vision), the two archives
  already in hand, each file checked against its manifest's SHA-256:
  - research/backtest/cache/binance_1h: 43 coins (the band universe);
  - research/backtest/cache/binance_1h_rep: 119 coins (the replication set).
- **The universe** is every one of these 162 coins with at least one
  gap-free run of 2,000 consecutive hours (about 83 days) in the window.
  Each run is a segment; no rule looks across a gap.
- **Discovery**: bars with t + 1h <= 2025-12-01 00:00 UTC.
- **Why Binance**: Hyperliquid serves only the last 5,000 bars of an
  interval, and Binance's archive starts in 2020. A Binance ticker may be a
  different token from Hyperliquid's coin of the same name. For a pattern
  test that does not matter, since every Binance market is a real market.
- **Costs**: costs.MEASURED, as in every band study: taker 4.32 bps each way,
  11.93 bps adverse slippage on stop exits, market entries at the close.

## The rule

Three kinds of level, each its own hypothesis:

| test | levels (longs at lows, shorts at highs) |
|---|---|
| SR_D | the previous UTC day's low and high |
| SR_W | the previous ISO week's low and high (weeks start Monday 00:00 UTC) |
| SR_S | intact 1h swing lows and highs: bar j's low is below every low of the 12 bars before it and at or below every low of the 12 bars after it. It becomes a level at the close of bar j + 12 and stays one until a bar trades below it. Highs mirror this. |

At the close of each 1h bar i, per coin (longs; shorts mirror):

1. **SR_D and SR_W.**
   - The levels are used only if the previous period is complete in the
     segment (24 or 168 bars).
   - The first bar of the period whose low is below the previous period's
     low starts the sweep, at bar s.
   - The reclaim is the first close above that level, at a bar i with
     i - s <= K - 1 (K = 6), inside the same period. A close above on bar s
     itself counts (a one-bar wick).
   - With no reclaim by bar s + K - 1 or by the end of the period, the level
     is spent for the period. Each level fires at most once per period.
2. **SR_S.**
   - A bar whose low is below one or more intact swing lows sweeps all of
     them. The reference level is the highest of them (the nearest).
   - Swing lows taken out while a sweep is waiting for its reclaim are
     absorbed into it.
   - The reclaim is the first close above the reference within K bars, as
     above.
3. If a long and a short fire on the same bar, neither is traded.

The trade:

- **Entry**: market at bar i's close (taker).
- **Stop**: the sweep's extreme (the lowest low from s to i), minus
  max(0.25%, 1.5 x ATR(14) in percent of price), computed on bars up to i
  (zones.stop_buffer_pct, the band strategy's buffer and SR1's).
- **Target**: 2R, reward:risk 2:1.
- Stop and target exit as market orders (taker). Resolution follows the
  engine's conservative rules (research/backtest/engine.py): a bar that
  reaches both is a loss, and a bar that opens through the stop exits at
  its open.
- One position per coin at a time. After a losing close, no entry on that
  coin for 6 hours (as SR1 and the band rules). Only resolved trades count.

## The test

For each hypothesis, the statistic is the mean excess net R of its trades
over random market entries with the same geometry, placed after each entry
(common.same_order_control: 200 draws within the 240 bars after the entry,
same side, the trade's stop and target distances in percent, at least 50
resolved).

- p: cluster bootstrap by ISO week (B = 10,000), two-sided; and the two-way
  (week x coin) standard error (short_mirror.framing_stats).
- Holm across the three hypotheses, applied separately to the week p and
  the two-way p.

**Edge** only with all of:
1. Holm-adjusted p (week) < 0.05 and Holm-adjusted p (two-way) < 0.05, with
   a positive estimate;
2. positive in both halves (split by entry time);
3. absolute mean net R positive, and still positive with funding at 0.01%
   per 8 hours charged to either side;
4. the excess positive with K = 3 and with K = 12;
5. the excess positive with the coin that contributes most left out.

**Wrong way** if Holm p (week) < 0.05 and the estimate is negative.
Otherwise **not established**.

## The final exam

A hypothesis that is an edge sits the locked year at once, in the same run,
under this file, once (holdout.final_exam):

- trades decided 2025-12-01 to 2026-11-30, the rule unchanged, on bars from
  2025-11-10 (three weeks of warm-up) to 2026-11-30 23:00;
- **pass**: excess positive with one-sided p (week) < 0.05, and absolute
  mean net R positive.

A pass goes to paper trading (gate 4) under its own pre-registration. A
fail ends the idea: no retakes, no "small tweak".

## Null calibration, first

- 20 random-walk archives (common.random_walks: 12 coins x 5,000 hourly
  bars, seeds 20270401 + k for k = 0..19), the full test on each (B = 2,000).
- For each hypothesis, at most 2 of 20 may produce an "edge", and the mean
  excess must be within 2.5 standard errors of zero. Otherwise the test is
  fixed, by a dated amendment, before any real data runs through it.

## Reported beside the test (descriptive, decides nothing)

- trades a week;
- the win rate against the random-walk rate of 1/3;
- mean gross R and cost in R;
- median stop % and median hours held;
- longs and shorts apart, and each year;
- on which bar the reclaim came (0 is the sweep bar itself).

## What a result would and would not mean

- **Edge, then a passed exam**: after a sweep and reclaim of that kind of
  level, a 2R reversal trade beat random timing with the same geometry, and
  made money after costs, out of sample. It would still need 60 days of
  paper trading before the operator decides.
- **Not established**: these data give no evidence that this rule's timing
  beats random entries. It says nothing about other timeframes (5m, 15m),
  other stops or targets, or a discretionary trader's added judgement.
- **Wrong way**: the reversal entry is worse than random timing. In the
  operator's terms, the sweep tends to continue rather than reverse.

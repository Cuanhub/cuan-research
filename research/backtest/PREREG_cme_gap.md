# Pre-registration: do CME weekend "gaps" fill, and does fading them pay?

Written BEFORE any weekend-gap statistic is computed on the bars below.
Idea #24 under research/program/PROGRAM.md: discovery on weekends up to
2025-11-30; the year from 2025-12-01 is locked for one final exam. Nothing
below changes after results exist; a change made after the null
calibration is a dated amendment made before the real run. The code
refuses the real run unless the calibration passed against this file's
exact SHA-256.

## Grounding

- 2026-12-15: round 4, the last item. CME's bitcoin and ether futures
  stop trading from Friday 16:00 to Sunday 17:00 Chicago time while crypto
  trades on. The weekend move appears on CME charts as a "gap", and a
  popular claim says these gaps almost always "fill": price returns to
  Friday's CME close.
- No literature supports trading it. The likely explanation is geometry:
  a random walk revisits a nearby level with high probability, as the
  value-area "80% rule" showed (#55-58). Disclosed priors against: weekend
  returns showed nothing (#38), and every level rule in this ledger
  failed. Expectation, stated in advance: not established, with a fill
  rate near the nulls'.

## Data

Binance USD-M 5m klines for BTC and ETH (cache/klines_5m, checked against
its manifest on load; each monthly file checked against its published
SHA-256 when fetched). Binance prices stand in for CME's: the futures
basis barely moves over a weekend. Only bars opening before 2025-12-01
are read. A weekend whose window is missing any 5m bar is dropped for
that coin, and the drop is counted.

## The weekend and the trade (CG1)

For each weekend, with times on the America/Chicago clock (daylight saving
from the timezone database; CME holidays are not modelled):

- **Friday's close** P_F: the close of the 5m bar ending at Friday 16:00.
- **The reopen** P_S: the open of the 5m bar at Sunday 17:00.
- **The gap**: g = P_S / P_F - 1. A weekend counts only if |g| >= 0.5%.
- **Entry**: at P_S, at market, against the gap (short after a gap up,
  long after a gap down).
- **Target**: P_F, a resting limit (the fill).
- **Stop**: |g| beyond the entry on the other side, so 1:1 against the
  target: P_S x (1 + g) after a gap up, P_S x (1 - |g|) after a gap down.
- **Time exit**: the close of the bar ending at the next Friday's 16:00.

Fills and costs follow PREREG_market_profile.md:
- A market order pays 4.32 bps taker plus 2 bps slippage.
- The stop fills at its level, or at the bar's open if the open is
  beyond it, plus slippage and the taker fee.
- The target fills only if the bar trades 1 bp through it, at 1.44 bps
  maker.
- A bar that reaches both is the stop.
- Net R = net price P&L / |entry - stop|.
- Funding is ignored (under a week; both directions).

Harsh fills (a check): slippage doubled; the target needs 5 bps through.

## The test

For each weekend, the mean net R over the coins with a trade (ETH counts
only once CME listed ether futures, from 2021-02-08). Statistic: the mean
over weekends. p: a circular block bootstrap of the weekend series
centred on zero (4-weekend blocks, B = 10,000, seed 20271001), two-sided.
One hypothesis, alpha 0.05.

## Decision rule

CG1 is an **edge** only with all of:
1. p < 0.05 and a positive mean;
2. positive in both halves of the weekends;
3. positive over the last 12 months of discovery (weekends from
   2024-12-01);
4. positive under harsh fills;
5. both neighbours positive: the stop at 0.5 x |g| (2:1) and at
   2 x |g| (1:2);
6. positive for BTC alone and for ETH alone.

**Loses** if p < 0.05 with a negative mean. Otherwise **not
established**. If edge: the final exam on the locked year, once, rule
unchanged: a positive mean with one-sided p < 0.05.

## Null calibration, first

20 direction-free versions of the discovery bars, built as in
PREREG_session_intraday.md: each 5m bar is kept or mirrored about the
previous close by one random sign per timestamp, the same for both coins
(seed 20271002). The full decision runs on each. The real run is allowed
only if at most 2 of the 20 produce an "edge".

## Reported beside the test (descriptive, decides nothing)

- **The claim as a probability**: the share of gaps (|g| >= 0.5%) that
  fill, meaning price touches P_F, within the week and within four weeks,
  real against the nulls' mean and range. Also the same for all weekends,
  however small the gap.
- Per coin: trades, win rate, mean net and gross R, exits by kind, gap
  up against gap down, by year.

## What a result would and would not mean

A fill rate well above the nulls' would mean the gap level attracts
price beyond geometry. An edge would mean fading it pays after costs; it
would still need the final exam and paper trading. A fill rate near the
nulls' would mean "gaps fill" is mostly geometry: the same random walk
revisits a nearby level just as often.

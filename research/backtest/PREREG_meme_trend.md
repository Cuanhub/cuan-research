# Pre-registration: trend-following on Hyperliquid's meme and high-volatility perps

Written BEFORE any data for this universe is fetched and before any result
exists. Queued 2026-12-04 behind PREREG_session_intraday.md. Nothing below
changes after results exist; a change made after the null calibration is a
dated amendment, with its reason, made before the real run.

## Grounding

- 2026-12-04: the operator asked for a faster-growth idea, looked at as a
  meme-coin trader would rather than as a conservative
  investor. The proposal recorded here: the trend book's mechanism, buying
  strength and selling weakness, pointed at the coins where 10x moves happen,
  as a small sleeve whose loss is capped at the sleeve.
- Disclosed priors. (1) The trend book's edge (H-TREND) is on ten large coins;
  trend-following is among the best-documented effects in crypto, and it is
  usually stronger in more volatile assets before costs and weaker after.
  (2) Meme perps have wide spreads, thin books, high funding when crowded and
  frequent delistings. (3) The danger in this test is survivorship: the coins
  that come to mind (FARTCOIN, PUMP) come to mind because they rose. The
  universe below is fixed mechanically, includes delisted coins, and admits a
  coin only on information known on the day. (4) Hyperliquid's history is
  short (perps from 2023; most meme perps from 2024), so power is low and a
  "not established" is likely even if an effect exists. Expectation, stated
  in advance: no edge established after costs.

## Data

Hyperliquid daily candles (UTC days) for every perp in the venue's meta on
the fetch day, delisted ones included, from each coin's first day, through
the last complete day before the fetch. Fetched from a research machine, not the live host,
one request every 10 seconds. Integrity pass before any rule runs (gaps, high
below open/close, low above, non-positive). A coin with fewer than 60 days is
dropped. The trend book's ten coins are excluded (this must be a different
book from the one already live).

## The universe, day by day

A coin is eligible on day t if it has at least 60 days of history and its
annualised volatility of daily log returns over days t-29..t is at least
100%, and its median daily notional volume over t-29..t is at least $1
million. Decided at the close of t from data up to t. A delisted coin trades
until its last candle; an open position is closed at its last close with
the harsh slippage.

## The rules

**H-MT1, time-series trend, long and short** (the trend book's rule): signal
= the mean sign of the 14, 28 and 56-day returns; weight = signal x (40% /
the coin's 30-day annualised volatility) / the number of eligible coins,
capped at 1/eligible per coin; the 25% band; rebalanced at each daily close.
Gross is at most 1x the sleeve's capital.

**H-MT2, long-only breakout, the convex one**: buy at the close of a day that
closes at a new 28-day high, if the coin is eligible and fewer than 10
positions are open (ties broken by the 28-day return, largest first); each
position is 10% of the sleeve's capital at entry. Exit at the close of the
first day that closes 25% or more below the highest close since entry. No
other exit. Held positions do not need to stay eligible.

## Costs

Each trade pays 4.32 bps taker plus slippage of 30 bps (harsh: 60 bps).
Funding: longs pay 20% a year of notional and shorts receive nothing, in
place of the actual history (crowded meme longs pay far more than the 11%
interest floor; this leans against the longs).

## The test

Each rule's daily net return on the sleeve's capital, fixed (not compounded).
Statistic: the mean daily net return. p: two-sided, circular block bootstrap
centred on zero (28-day blocks, B = 10,000, seed 20261206). Holm across the
two rules, alpha 0.05.

## Decision rule

**Edge** only with all of: Holm p < 0.05 and a positive mean; positive in
both halves; positive under harsh slippage; both neighbours positive
(H-MT1: lookbacks 7/14/28 and 28/56/112; H-MT2: a 14-day and a 56-day
breakout); still positive with the single most profitable coin removed.
**Loses** if Holm p < 0.05 and negative. Otherwise **not established**.

## Null calibration, first

20 trend-free versions: each day's bars, all coins together, kept or
mirrored about the previous close by one random sign, each coin's mean daily
log return added back (the trend study's null). At most 2 of 20 may produce
an "edge" on either rule.

## Reported beside the test (descriptive)

Per rule: return a year, volatility, Sharpe, worst drawdown, skew of daily
returns, the five best and five worst trades or coin contributions, the share
of the total P&L from the best coin, time in market, correlation with the
trend book's daily returns, and the growth of $150 compounded.

## What a result would and would not mean

An edge would be a lead for a forward paper run of at least 60 days before
any money, under its own pre-registration, sized as a sleeve whose total loss
the operator accepts in advance. It would not be traded from this test.

## Clarification 1 (2026-12-04, before the fetch)

A metadata check (two requests, no prices read) found that the venue serves
daily candles for delisted perps (56 of 235 are delisted) and also serves
bars from before a coin traded on Hyperliquid, with zero trades. A coin's
history therefore starts at its first daily bar with a nonzero trade count;
earlier bars are dropped. Nothing else changes.

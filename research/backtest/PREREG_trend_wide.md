# Pre-registration: the trend book's rule on a wider, point-in-time universe

Written BEFORE the data is fetched and before any result exists. The first
idea under research/program/PROGRAM.md: discovery on P&L days up to
2025-11-30; the year from 2025-12-01 is locked for one final exam. Nothing
below changes after results exist; a change made after the null calibration
is a dated amendment made before the real run.

## Grounding

- 2026-12-04: the operator asked for a daily research program aimed at a
  system Sharpe near 2. The cheapest path to a higher Sharpe is more
  independent bets inside the one edge we have: the live trend book trades
  ten coins; trend-following's documented strength grows with the breadth of
  the universe.
- Disclosed priors. (1) Crypto coins are highly correlated (one market
  factor), so extra coins add less independence than their count suggests.
  (2) Smaller coins cost more to trade and trend less cleanly after costs.
  (3) The meme study (results/meme_trend) found the same rule on volatile
  small perps weak (+9.7%/yr, not established) and 0.63 correlated with the
  live book. Expectation, stated in advance: the wider book's Sharpe is
  within noise of the ten-coin book's; not established.

## Data

Binance USD-M perpetual daily klines (UTC days) from data.binance.vision
monthly archives, every file checked against its published SHA-256: every
USDT-margined contract the archive lists (935 on 2026-12-04, delisted ones
included), from its first month to 2026-11. Excluded by name before any
data is read: dated contracts (with "_"); index and stablecoin contracts
whose base is USDC, BUSD, TUSD, FDUSD, USDP, DAI, EUR, GBP, BTCDOM, DEFI,
BLUEBIRD or FOOTBALL. Integrity pass first (gaps, OHLC order, non-positive).

## The universe, day by day

On day t a contract is in the universe if it is among the 25 with the
highest median daily quote volume over days t-29..t, among contracts with a
bar on t and on t+1 (a contract with no next bar is closed at its last
close). Decided from data up to t.

## The books

- **TEN**: the live rule on BTC, ETH, BNB, SOL, XRP, ADA, DOGE, AVAX, LINK and
  DOT from this same archive -- the baseline.
- **WIDE**: the same rule on the day's universe of 25.

The rule is the live book's, unchanged: research/backtest/experiments/
trend_daily features (14/28/56-day signal, 30-day volatility, 120 days of
history), weight = signal x (50% / volatility) / the number of eligible
coins, capped at 2 / that number; the 25% band; the 25% disaster stop reset
at each pass; 9.32 bps a trade; longs pay 3 bps a day of funding. Capital
fixed. The engine is trend_exits.run with BASE.

## The test

Statistic: Sharpe(WIDE) - Sharpe(TEN), annualised, on the same discovery
days (both books' first eligible day, from 2020-01-01, to 2025-11-30). p: a
paired circular block bootstrap of the two daily series (28-day blocks,
B = 10,000, seed 20261208), two-sided, the bootstrap distribution of the
difference centred on the observed difference. One hypothesis, alpha 0.05.

**Better** only with all of: p < 0.05 and a positive difference; positive in
both halves of the discovery days; positive with slippage doubled (13.64 bps a
trade); both neighbours positive (15 and 40 coins); WIDE's own mean return
positive. **Worse** if p < 0.05 and negative. Otherwise **not established**.

If better: the final exam (gate 3), once: the same statistic on the locked
year must be positive with one-sided p < 0.05.

## Null calibration, first

20 trend-free versions (each day's bars, all contracts together, kept or
mirrored about the previous close by one random sign, each contract's own
mean daily log return added back). At most 2 of 20 may produce a "better".

## Reported beside the test (descriptive)

Each book's return, volatility, Sharpe, worst drawdown, correlation between
the two, average number of coins held, turnover and cost a year, and the
coins most often in WIDE's universe.

## Correction 1 (2026-12-04, during the fetch, before any data is read)

"Slippage doubled (13.64 bps a trade)" is an arithmetic slip: doubling the
5 bps slippage gives 4.32 + 10 = **14.32 bps** a trade, and the harsh run
also doubles the disaster stop's slippage (trend_exits.harsh). Nothing else
changes.

## Amendment 1 (2026-12-04, after the integrity pass, before the null calibration and before any book is run)

The integrity pass found 2,953 missing days inside contracts' histories.
Almost all are two archive holes shared by about 45 contracts
(2022-02-26..28 and 2022-04-01..02; SOL and XRP among them) and two relisted
tickers (NU 1,730 days, ANT 902). Left as is, a 5-day hole removes a coin
from the 30-day volume median and from the 56-day signal for weeks. Remedy,
fixed now: every run of missing days of at most 31 days inside a contract's
history is filled from Binance's per-day archive
(data/futures/um/daily/klines/{SYM}/1d/), each file checked against its
published SHA-256; a day the per-day archive does not have stays missing.
Longer runs (relistings) stay missing: the contract is closed and its
history restarts. Contracts whose download failed on network errors are
fetched again before the calibration.

# Pre-registration: a macro trend sleeve on Hyperliquid's traditional markets

Written BEFORE any of its price data is read. Idea #18 under
research/program/PROGRAM.md: discovery on P&L days up to 2025-11-30; the
year from 2025-12-01 is locked for one final exam. Nothing below changes
after results exist; a change made after the null calibration is a dated
amendment made before the real run.

## Grounding

- 2026-12-13: Hyperliquid's builder-deployed (HIP-3) exchanges now list
  traditional markets: equity indices, commodities, currencies and a
  Treasury bond fund (the `xyz` exchange alone lists 149 markets).
  Time-series momentum is the best-documented premium in these markets:
  Moskowitz, Ooi & Pedersen (2012, Journal of Financial Economics) across 58
  futures, and Hurst, Ooi & Pedersen (2017, "A Century of Evidence on
  Trend-Following Investing") over 1880-2016. It is the family of our only
  edge, applied to markets that should move independently of crypto. That
  independence is the program's stated goal.
- Disclosed priors against: trend-following was weak through 2010-2019
  (CTA indices near flat); the live rule's look-backs (14/28/56 days) were
  chosen on crypto and are short for these markets; seven markets is a
  thin portfolio, while the published Sharpe ratios come from dozens; and a
  long-biased trend book pays Hyperliquid's funding (about 5.5% a year on
  longs). Expectation, stated in advance: MT1 not established; MT2 at best
  marginal.
- Seen before writing this: Hyperliquid's market list, fee settings and 20
  days of hourly funding (2026-11-23 to 2026-12-13, after the locked year).
  One FRED series (NASDAQ100) was downloaded to confirm access; only its
  first two and last two rows were displayed. Yahoo Finance refused the
  request (rate limit), and Stooq now requires a browser check. Neither
  returned data, and neither is used.

## Markets and data

The universe rule includes every market on Hyperliquid's `xyz` exchange
on 2026-12-13 that meets both conditions:

- its underlying belongs to an asset class in Moskowitz, Ooi & Pedersen
  (2012): a developed-market equity index, a commodity, a developed
  currency or a government bond;
- a free, official daily history exists for it.

It excludes single stocks, sector and leveraged funds, emerging-market
funds and private-company markets. That leaves seven:

| market | series used | source | from |
|---|---|---|---|
| xyz:XYZ100 (Nasdaq-100) | NASDAQ100 | FRED | 1986 |
| xyz:EWJ (MSCI Japan fund) | NIKKEI225 / DEXJPUS: the Nikkei 225 in dollars | FRED | 1971 |
| xyz:EUR (EUR/USD) | DEXUSEU | FRED | 1999-01 |
| xyz:JPY (USD/JPY; Hyperliquid quotes it near 161) | DEXJPUS | FRED | 1971 |
| xyz:BRENTOIL | DCOILBRENTEU (Brent spot) | FRED | 1987-05 |
| xyz:TLT (20+ year Treasury fund) | the price of a 20-year par bond from DGS20; see below | FRED | 1993-10 |
| xyz:GOLD | PAXGUSDT daily klines (a gold-backed token) | Binance spot archive (data.vision, checksummed) | its first month there |

**TLT series.** Each day the price is a bond with coupon equal to the
previous day's yield, valued at today's yield, with semi-annual payments
and 20 years to maturity. Price changes only; no coupon income.

**Excluded, for want of a free official daily history:**

- SP500: FRED keeps only 10 years, so XYZ100 stands for US equity.
- SILVER, PLATINUM and COPPER.
- CL: WTI spot was negative on 2020-04-20.
- NATGAS: Henry Hub spot has spikes that the futures-based perp does not
  follow.

**Construction:**

- The panel is calendar-day. Each series' close is carried over days it has
  no value (weekends, holidays), so those days show no price change.
- FRED series give closes only (open = high = low = close), so a stop can
  trigger only at a close.
- The panel starts 1993-10-01.
- EWJ is NIKKEI225 / DEXJPUS, each carried forward first.
- A market is refused if its history holds any non-positive or non-numeric
  value; the build reports it.

**Limitations, stated now:**

- These are spot proxies, not the perps' own oracle prices. The oil and
  gold perps track front-month futures, with the roll paid through
  funding. The fund perps track fund prices, ex-dividend drops included.
- FRED's fixings are taken at different times of day.

## Books

**MT1: the live rule unchanged, on the seven markets.**

- Signal: the mean sign of the 14-, 28- and 56-day returns.
- Weight: signal × 50% / the market's 30-day volatility / the number of
  eligible markets, capped at 2/N.
- A market is eligible after 120 days of history.
- 25% band; 25% disaster stop (`trend_wide.targets` and `trend_exits.run`,
  rule BASE).

**MT2:** the same, with look-backs of 30, 91 and 365 days. These are 1, 3
and 12 months, the combination used in Hurst, Ooi & Pedersen (2017).

**Costs** are Hyperliquid's, not the crypto book's:

- A trade at the daily pass: 14 bps. That is 9 taker plus 5 slippage. The
  9 is HIP-3's fee: twice the core 4.5 bps, with the deployer's share at
  1.0, before any growth-mode discount.
- A stop fill: 9 bps fee plus the rule's stop slippage.
- Funding, every calendar day, on the notional held: longs pay 5.475% a
  year and shorts receive it. That is the base rate on `xyz` in 2026-12.
  EUR and JPY: 0, because their rates follow interest differentials that
  changed sign over the sample.

## The test

**Period and statistic.** P&L days are 2000-01-01 to 2025-11-30. The
statistic is each book's annualised Sharpe ratio of daily net returns
(√365).

**The null.** Drift alone gives a trend book a head start: a market that
drifts up spends more time with a positive trailing return, so the rule is
long more often. So the null for each book is its mean Sharpe on 20
drift-kept, trend-free archives. These come from `trend_exits.null_ohlc`
with drift=True: each day all markets together are kept or mirrored, and
each market's own mean daily log return is added back. The means are
OFFSET_MT1 and OFFSET_MT2.

**p-value.** A circular block bootstrap of the daily series (28-day blocks,
B = 10,000, seed 20270601), two-sided and centred on the observed value: the
share of resampled Sharpes at least |observed − OFFSET| from the observed.
Holm across MT1 and MT2.

**Edge.** A book is an edge only if all of these hold:

- Holm p < 0.05 and the Sharpe is above its OFFSET.
- The Sharpe is positive in both halves of the days.
- It is positive with harsh costs: 28 bps a trade, stop slippage doubled,
  longs pay 10.475% a year, shorts receive 5.475%, and EUR and JPY
  positions pay 2% a year on either side.
- Both neighbours are positive. These are the look-backs × 0.75 and × 1.5:
  MT1 10/21/42 and 21/42/84; MT2 22/68/274 and 45/137/548.
- It is positive without its best market. The best market is the one with
  the largest price P&L (the position after each pass × the next day's
  return); it is removed and the rule re-run on the rest.

**Worse:** Holm p < 0.05 and the Sharpe below its OFFSET.
**Otherwise:** not established.

## Null calibration, first (two stages)

Every archive is built from discovery data only, so each drift is estimated
from data up to 2025-11-30.

- **Stage A** sets OFFSET_MT1 and OFFSET_MT2 from 20 trend-free archives
  (seed 20270602).
- **Stage B** runs the whole decision on 20 fresh archives (seed 20270603),
  using those offsets.
- At most 2 of the 20 may produce an "edge" in either book. Otherwise the
  test is fixed, by a dated amendment, before any real run.

## Reported beside the test (descriptive)

- Each book's return, volatility, Sharpe and worst drawdown.
- Each market's P&L contribution and standalone Sharpe.
- Results by year.
- The share of days net long, and the funding paid.
- The correlation with the live crypto rule's daily book on common days
  (P&L 2020-04-29 to 2025-11-29), and the Sharpe of an equal-volatility
  mix of the two.

## If an edge: the final exam

**The exam.** The same statistic for the same book on the locked year (P&L
days 2025-12-01 to 2026-11-30), using the same series. The Sharpe must be
above its OFFSET with one-sided p < 0.05 (gate 3).

**Power, disclosed now.** For a book whose Sharpe beats its offset by 0.5,
one year gives about 13% power. The exam would most likely fail even if
the edge is real. Whether gate 3 should change for slow, diversifying
books, for example to a longer paper trial on Hyperliquid's own prices, is
the operator's decision. It must be made before this exam is opened, not
after.

**Gate 4.** At least 60 days of paper trading on Hyperliquid's own markets.

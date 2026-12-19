# Idea queue, ranked by prior evidence

Top of the list is tested next. An idea leaves the queue for the ledger.

| rank | idea | prior evidence | data | status |
|---|---|---|---|---|
| 1 | H-WIDE: the trend book's rule on the 25 most-traded coins, chosen day by day | trend is our one live edge; more independent coins should raise Sharpe | Binance USD-M daily, all 935 USDT contracts incl. delisted | **done 2026-12-05: worse** (ledger #23) |
| 2 | Volatility-managed trend: scale the book down when its own recent volatility is high | managed-volatility momentum (Moreira & Muir 2017; Barroso & Santa-Clara 2015) | existing trend archive | **done 2026-12-05: not established** (ledger #24-25) |
| 3 | Cross-sectional momentum: long the strongest, short the weakest, weekly | crypto factor studies (Liu, Tsyvinski & Wu 2022) find 1-4 week momentum | the H-WIDE archive | **done 2026-12-05: not established** (ledger #26-27) |
| 4 | After a liquidation cascade (a coin's worst day in 90), buy for 1-5 days | forced selling may overshoot; little careful evidence | the H-WIDE archive | **done 2026-12-06: loses / not established** (ledger #28-29) |
| 5 | Short the most crowded longs (highest funding), long the least | crowding reversal; the 60-day scan found premium predicted nothing | Binance funding archive, 650 contracts | **done 2026-12-07: not established** (ledger #30-31) |
| 6 | Regime filters on the trend book (BTC above its 200-day, dominance) | weak; cheap to test | existing | **done 2026-12-08: not established** (ledger #32-33) |
| 7 | Short a coin after its lone worst day in 90 (not a market-wide day), 3 days, hedged | POST-HOC: suggested by ledger #28's per-day result; discovery data has already been seen | the H-WIDE archive | queued; test only on the locked year or new data |

## Round 2 (drafted 2026-12-08, for the operator's review)

Round 1 (#1-6) is done: every refinement of the trend book and every new
family failed. Round 2 favours information the trend book does not use and
families likely to be uncorrelated with it. Ranked by prior evidence,
then by data in hand.

| rank | idea | prior evidence | data | correlation with the trend book | status |
|---|---|---|---|---|---|
| 8 | **New-listing fade**: short each new Binance perp from its 2nd daily close for 30 days, hedged with BTC (event study, all 633 discovery listings incl. delisted) | low-float / high-FDV listings and unlock schedules; IPO-style long-run underperformance; widely observed 2023-25 | in hand (H-WIDE archive) | likely low | **done 2026-12-08: LF2 edge on discovery, FAILED the final exam** (ledger #34-35) |
| 9 | **Second trend sleeve, different signal**: a 20/55-day breakout (channel) rule on the ten coins; does a 50/50 combination beat the live rule alone? | trend family has the strongest evidence in this ledger; H-WIDE warns more of the same adds little | in hand | high (that is the risk) | **done 2026-12-08: not established** (ledger #36; correlation 0.92) |
| 10 | **Weekend and day-of-week seasonality** on BTC/ETH, hypotheses taken from published crypto seasonality studies, not from our data | several published effects, mixed replication | in hand (5m cache) | low | **done 2026-12-08: not established** (ledger #37-39) |
| 11 | **Taker-flow imbalance**: rank the top 50 weekly by taker buy share of volume; long heavy buying, short heavy selling | order-flow imbalance predicts short-horizon returns in microstructure work; daily horizon weaker | refetch of klines (taker column) for the top 100, a few hours | low | **done 2026-12-09: not established** (ledger #40-41; TF1 Holm p 0.0504) |
| 12 | **Open interest**: price falling while open interest rises (shorts crowding in) -> squeeze long, on the ten coins | crowding/positioning studies; weak for crypto so far | Binance metrics, daily files from 2020-09; ten coins only (~38k files) | low to medium | **done 2026-12-10: not established** (ledger #43-44) |
| 13 | **Band longs in uptrends**: do the band strategy's long entries beat same-geometry random longs when the coin's trend signal is long? (a sleeve armed only while the trend book is long) | operator's view that it suits a bull market; priors against (Apr-Oct 2026 rising market: -0.09R/trade, excess +0.055 p 0.60) | Binance 1h for the band universe, 2020-2025 | low | **done 2026-12-10: not established** (ledger #42; -0.085R a trade in uptrends) |
| 13b | Band filters C1 (strong uptrend) / C2 (+ stop >= 1.86%), from the band anatomy | exploration on 2020-2023 | in hand | low | **done 2026-12-10: not confirmed** (ledger #45-46) |
| 14 | **Sweep-and-reclaim** at demand bands: buy the first close back inside a band after price trades through the live stop level | Osler: stop-loss clusters below support cascade | in hand | low | **done 2026-12-10: not established, near miss** (ledger #47; +0.39R, p 0.057, n 85) |
| 14r | Sweep-and-reclaim replication, rule unchanged, on 119 coins disjoint from the 30 | SR1 near miss | Binance 1h for the 119 (downloading) | low | **done 2026-12-11: not replicated** (ledger #48) |
| 15 | **Market-wide hourly flush reversal**: after an hour where >= 20% of coins fall 3%, buy them an hour later, hold 24h | Miralles-Quiros 2022; band-touch exploration (results/band_events/NOTES.md) | 1h for 30 + 119 coins, 2024-01 to 2025-11 | medium | **done 2026-12-11: not established** (ledger #49; 2024 +, 2025 -) |
| 7 | Short a coin after its lone worst day in 90 (from round 1) | POST-HOC | in hand | low | **deferred 2026-12-13**: ~10% power in one locked year (20 events/yr, sd ~1,700 bps); needs years of new data |
| 16 | **Intraday time-series momentum** (BTC/ETH): first hour / first 23 hours -> last UTC hour | Gao et al. 2018; Shen, Urquhart & Wang 2022 | in hand | low | **done 2026-12-13: wrong way after costs / not established** (ledger #50-51; gross decayed to ~1-5 bps) |
| 17 | **Slow-trend sleeve**: 90/180/365-day trend blended 50/50 with the live rule | Moskowitz, Ooi & Pedersen 2012 | in hand | medium (0.42) | **done 2026-12-13: worse** (ledger #52; mix Sharpe 0.80 vs 1.15) |
| 11b | TF1 exactly as registered (near miss, p 0.0504) | POST-HOC | forward data from 2026-12-01 (paper only) | low | new data only; needs months of weeks |

## Round 3 (drafted 2026-12-13)

Rounds 1-2 tested every crypto family with data in hand, and only the
daily trend held. Hyperliquid now lists traditional markets (HIP-3:
indices, commodities, currencies, a Treasury fund). That opens the one
family with a century of evidence to markets that move independently of
crypto.

| rank | idea | prior evidence | data | correlation with the trend book | status |
|---|---|---|---|---|---|
| 18 | **Macro trend sleeve**: the live rule (MT1) and a 1/3/12-month version (MT2) on seven of Hyperliquid's traditional markets (Nasdaq-100, Japan, EUR, JPY, Brent, long Treasuries, gold), with Hyperliquid's fees and funding | Moskowitz, Ooi & Pedersen 2012; Hurst, Ooi & Pedersen 2017; against: weak 2010s, thin set | FRED (official, free) from 1993; Binance PAXG from 2020 | expected low (measured +0.12) | **done 2026-12-13: not established** (ledger #53-54; -12%/yr and -5%/yr after Hyperliquid costs; gross Sharpe only +0.23/+0.45) |
| 19 | The same rule on silver, copper, platinum, WTI and natural gas | as #18 | needs a futures or fund history source; no free official one | low | blocked by data; deprioritised by #18 (costs, not the market list, bind) |
| 20 | Weekend pricing of Hyperliquid's traditional perps, which trade while their markets are shut: does the weekend move hold at Monday's open? | Hyperliquid-specific; no literature | Hyperliquid candles from 2025-10 only, almost all in the locked year | low | forward data only |
| 21 | **Market Profile levels** (a social-media post, 2026-12-13): the value-area "80% rule" and the initial-balance first-test fade, on the New York and UTC clocks | Market Profile lore (Steidlmayer, Dalton); public NQ/ES counts find 45-57% fills, and a random band fills as often | in hand (5m, ten coins) | low | **done 2026-12-13: all four lose** (ledger #55-58; fills 36-42% vs claimed 80%, nulls 41-48%; IB first-test midpoint 41-46% vs claimed 90%, nulls 46-48%) |

## Round 4 (drafted 2026-12-14)

Rounds 1-3 and the operator's requests (#13-14, #21) tested every family
with data in hand. Only the daily trend held. Round 4 starts with the one
exposure the live book does not take, rotation between BTC and the
altcoins, then the leftovers with weak priors.

| rank | idea | prior evidence | data | correlation with the trend book | status |
|---|---|---|---|---|---|
| 22 | **Relative trend**: the live rule on each altcoin priced in BTC (point-in-time top 25), long/short pairs; alone (RT1) and mixed 50/50 with the live book (RT2) | time-series momentum on currency crosses (MOP 2012; Menkhoff et al. 2012); against: #26-27 found no relative persistence | in hand (futures_1d, funding) | measured +0.35 | **done 2026-12-14: not established** (ledger #59-60; RT1 near miss, Sharpe +0.40, Holm p 0.0995; the mix does not improve the live book, 0.99 vs 1.09) |
| 23 | Pre-FOMC drift in BTC/ETH (long the 24h before each FOMC statement) | Lucca & Moench 2015 in equities, faded after 2015; thin in crypto | FOMC dates (Fed, official) + in hand | low | **done 2026-12-15: not established** (ledger #61; +91 bps vs +36 ordinary, p 0.28; 2020 carried it) |
| 24 | CME weekend gap "fills": fade the weekend move at the CME Sunday open | popular claim, no literature; #38 weekend returns not established | in hand (5m) | low | **done 2026-12-15: loses** (ledger #62; -0.216 R a weekend; fills 85.5% in four weeks, as the nulls' 85.3%) |

Not hypotheses, but worth building:
- **Maker execution for the trend book**: the live trader sends IOC
  orders. Fills sit within about 1 bp of the mid, so post-only limits would
  save about the fee difference (4.32 -> 1.44 bps), roughly 2%/yr at the
  backtest's turnover, less any adverse selection (Albers et al. 2025).
  Measure on 5m bars before changing the live trader.
- **Carry ballast**: short perp / long spot on majors, sized as a small
  steady sleeve. results/carry and #30 show the funding is real (+18%/yr
  gross on the crowded fifth); the question is cost and basis risk, which
  is a measurement, not a significance test.

Blocked by data: token-unlock calendars, options (volatility risk
premium), on-chain exchange flows, liquidation history (not in Binance's
archive).

Correction (2026-12-08): the live trend book cannot sit the locked-year
final exam. Its study (results/trend_daily) used data to 2026-11-11, which
includes the locked year. Its out-of-sample evidence is the forward trial
and live trading since 2026-11-13. The final exam remains valid for every
idea registered after 2026-12-04.

## Round 5: forward data (started 2026-12-15)

Ideas history cannot test, because their data exists only going forward.
Collected on the server, read once at the pre-registered date; nothing is
computed from them before then except data-health counts.

| rank | idea | prior evidence | data | correlation with the trend book | status |
|---|---|---|---|---|---|
| 25 | **Follow the top traders** (operator, 2026-12-15): copy the positions of Hyperliquid leaderboard cohorts (top 30-day P&L, top 30-day ROI, top all-time P&L; fade the biggest 30-day losers), and deposit in vaults (four hand-picked; our own five by trailing 180-day return) | against: copy trading raises risk more than return (Apesteguia, Oechssler & Weidenholzer 2020); leaderboards select variance (the $20k-to-$1M review); the 2026-11-04 vault audit | the venue's public positions, leaderboard and vault histories, hourly from 2026-12-15 | measured at the read | **running on history** (operator 2026-12-15: no year-long wait). Ledger #69-75 (PREREG_top_traders_history.md): the venue's account and vault histories from 2023-24, discovery to 2025-11, then the locked year. The forward collector (#63-68 withdrawn unread) is the 60-day paper stage for any pass. VAULTS (2026-12-15, Amendment 2 after a failed calibration): HV1-3 not established; every list lost 7-10%/month net, no better than all vaults, while HLP made +2%/month. TRADERS (2026-12-16): HT1-4 not established (Holm p 0.164; calibration 0/20); the +29-74%/month means are outlier-driven, median members +1-9% vs RANDOM +12%, and big accounts' months track HYPE (R2 0.76, exploration). All seven history hypotheses not established; no exam sat |
| 26 | **HLP as a carry position** (operator, 2026-12-16): deposit spare capital in HLP, the venue's market-making vault, for its yield | in-sample record, results/carry (time-weighted): 2023 +77.3%, 2024 +62.9%, 2025 +17.3%, 2026 to 11-05 +7.7%, the last six months +1.0%; up 18 of 19 months 2024-05..2025-11 (results/hl_persistence exploration) | HLP's own history; every month through 2026-11 is already measured, so only data after 2026-12-16 could test it | none needed: a deposit has no execution gap | **declined 2026-12-16** by the operator: the yield has decayed to about 2% a year, below cash, and its tail risk (manipulation losses in Mar and Nov 2025) is untested. Not tested, not counted in the ledger |

## Round 6: operator requests (2026-12-17)

| rank | idea | prior evidence | data | status |
|---|---|---|---|---|
| 27 | **Sweep-and-reclaim at liquidity levels, every coin**: after price trades through the previous day's or week's high or low, or an intact 1h swing point, take the first close back as a reversal entry (stop beyond the sweep, target 2R) | against: #47 near miss at bands, #48 not replicated; band events found nothing beyond hourly drops; Osler's stop cascades are the mechanism | in hand: Binance 1h, 162 coins (binance_1h + binance_1h_rep) | **done 2026-12-19: not established** (ledger #76-78): wins 32-33% = a random 2:1 bracket; -0.04 to -0.07R a trade after costs |
| 28 | **Liquidation bands**: price levels where leveraged positions opened earlier would be liquidated; do sweeps of them reverse, or do they attract price? | practitioner heatmaps (Coinglass, Hyblock) are model estimates, not data; Binance's archive has no liquidation history | price and volume, in hand (the operator chose it over open interest on ten coins, 2026-12-19) | **done 2026-12-19: not established** (ledger #79-80): the sweep and reclaim won the random 2:1 rate; trading toward the heavier side won 48.8% of 1:1 trades; both lost after costs |

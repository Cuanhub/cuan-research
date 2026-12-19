# Ledger: every registered hypothesis

Every hypothesis ever pre-registered in this repository, in order, with its
verdict. Nothing is removed. Before 2026-12-04 the locked final-exam year did
not exist; those studies used all the data they had.

| # | date | study | hypothesis | verdict | where |
|---|---|---|---|---|---|
| 1 | 2026-10-27 | trendline breakout | H1 filter on band entries | no edge | results/trendline_breakout |
| 2 | 2026-10-27 | trendline breakout | H2 confirmation entry | worse | results/trendline_breakout |
| 3 | 2026-10-27 | reward:risk floor | E_live | no edge | results/rr_floor |
| 4 | 2026-10-27 | reward:risk floor | E_mid | no edge | results/rr_floor |
| 5 | 2026-10-27 | reward:risk floor | E_low | no edge | results/rr_floor |
| 6 | 2026-10-27 | 15m confirmation | B1 band stop | no edge | results/ltf_15m |
| 7 | 2026-10-27 | 15m confirmation | B2 15m stop | no edge | results/ltf_15m |
| 8 | 2026-11-03 | Kronos filter | K1 | no edge | results/kronos |
| 9 | 2026-11-03 | Kronos filter | K2 | no edge | results/kronos |
| 10 | 2026-11-04 | short mirror | the band strategy upside down | no edge | results/short_mirror |
| 11 | 2026-11-12 | trend daily | T_all, ten coins | **edge** (live since 2026-11-13; its paper forward run was stopped at day 34, unevaluated) | results/trend_daily |
| 12 | 2026-11-12 | trend daily | T_majors, BTC and ETH | **edge** | results/trend_daily |
| 13 | 2026-11-17 | trend exits | DS10 tighter daily stop | worse | results/trend_exits |
| 14 | 2026-11-17 | trend exits | SL10 stop from entry | not established | results/trend_exits |
| 15 | 2026-11-17 | trend exits | BE10 breakeven stop | not established | results/trend_exits |
| 16 | 2026-11-17 | trend exits | TP10 half off at +10% | not established | results/trend_exits |
| 17 | 2026-11-24 | trend lock | LOCK20 | not established | results/trend_lock |
| 18 | 2026-11-24 | trend lock | TRAIL20 | not established | results/trend_lock |
| 19 | 2026-12-04 | NY-open intraday | ORB opening-range breakout | loses | results/session_intraday |
| 20 | 2026-12-04 | NY-open intraday | VWAP pullback continuation | loses | results/session_intraday |
| 21 | 2026-12-04 | meme perps | MT1 trend long/short | not established | results/meme_trend |
| 22 | 2026-12-04 | meme perps | MT2 long-only breakout | not established (-37%/yr) | results/meme_trend |
| 23 | 2026-12-05 | H-WIDE | trend rule on the daily top 25 by volume vs the ten | worse (Sharpe -0.65, p 0.0004) | results/trend_wide |
| 24 | 2026-12-05 | vol-managed trend | VM1 size x normal/recent book vol, cap 2 | not established (Sharpe -0.01) | results/trend_volman |
| 25 | 2026-12-05 | vol-managed trend | VM2 size x (normal/recent book vol)^2, cap 2 | not established (Sharpe -0.11) | results/trend_volman |
| 26 | 2026-12-05 | cross-sectional momentum | XS1 weekly long top / short bottom fifth of top 50 by 28-day return | not established (Sharpe -0.21, worst drawdown -72%) | results/xs_momentum |
| 27 | 2026-12-05 | cross-sectional momentum | XS2 the same by 7-day return | not established (Sharpe -0.00, worst drawdown -72%) | results/xs_momentum |
| 28 | 2026-12-06 | cascade rebound | LC1 a top-50 coin's worst day in 90: long it, short the rest, 3 days | loses (-306 bps per event day, Holm p 0.007) | results/cascade_rebound |
| 29 | 2026-12-06 | cascade rebound | LC2 BTC's worst day in 90: long the top-10 basket, 3 days | not established (+12 bps, 23 events) | results/cascade_rebound |
| 30 | 2026-12-07 | funding crowding | FC1 weekly short the highest-funding fifth of the top 50, long the lowest, funding included | not established (Sharpe +0.13) | results/funding_crowding |
| 31 | 2026-12-07 | funding crowding | FC2 the same, price only | not established (Sharpe -0.53) | results/funding_crowding |
| 32 | 2026-12-08 | trend regime | RF1 keep only positions agreeing with BTC's 200-day trend | not established (Sharpe +0.03) | results/trend_regime |
| 33 | 2026-12-08 | trend regime | RF2 stand aside when BTC's 30-day efficiency ratio is below its median | not established (Sharpe -0.15) | results/trend_regime |
| 34 | 2026-12-08 | listing fade | LF1 short each new perp from its 2nd close for 30 days, long BTC, actual funding | not established (+216 bps) | results/listing_fade |
| 35 | 2026-12-08 | listing fade | LF2 the same with a squeeze stop at 1.5x entry | edge on discovery (+733 bps per entry day, Holm p 0.0004); **FAILED the final exam** (+87 bps, one-sided p 0.38) | results/listing_fade |
| 36 | 2026-12-08 | breakout sleeve | 55/20-day channel breakout blended 50/50 with the live rule, vs the live rule | not established (Sharpe -0.14, p 0.08) | results/trend_breakout |
| 37 | 2026-12-08 | seasonality | SZ1 Monday vs other days, BTC/ETH | not established (+27 bps, Holm p 0.79) | results/seasonality |
| 38 | 2026-12-08 | seasonality | SZ2 weekend vs weekdays (two-sided) | not established (-4 bps) | results/seasonality |
| 39 | 2026-12-08 | seasonality | SZ3 turn of the month | not established (+10 bps) | results/seasonality |
| 40 | 2026-12-09 | taker flow | TF1 weekly long/short of the top 50 by 7-day taker buy share | not established (Sharpe +0.93, Holm p 0.0504; every other check passed) | results/taker_flow |
| 41 | 2026-12-09 | taker flow | TF2 the same, share minus its own 90-day share | not established (Sharpe +0.43, Holm p 0.26) | results/taker_flow |
| 42 | 2026-12-10 | band longs in uptrends | BU1 band-strategy longs decided while the coin's trend signal is long, excess R over same-geometry random longs | not established (+0.018R, p 0.70; absolute -0.085R per trade) | results/band_uptrend |
| 43 | 2026-12-10 | open interest | OI1 after a down week, rising-OI coins minus falling-OI coins (squeeze), ten coins | not established (+0.3 bps a week, Holm p 1.00) | results/open_interest |
| 44 | 2026-12-10 | open interest | OI2 the same after an up week (crowded longs, registered negative) | not established (-45 bps, Holm p 1.00) | results/open_interest |
| 45 | 2026-12-10 | band filters (confirmation) | C1 band longs only in a strong uptrend (signal +1), 2024-01 to 2025-11 | not confirmed (-0.019R excess, Holm p 0.84; -0.119R a trade) | results/band_confirm |
| 46 | 2026-12-10 | band filters (confirmation) | C2 C1 and stop >= 1.86% | not confirmed (-0.080R excess, Holm p 0.84; -0.191R a trade) | results/band_confirm |
| 47 | 2026-12-10 | sweep-and-reclaim | SR1 buy the first close back inside a demand band after a trade through the live stop level, stop under the sweep low | not established (+0.393R excess, p 0.057 week / 0.086 two-way; every other check passed; n 85) | results/band_sweep |
| 48 | 2026-12-11 | sweep-and-reclaim replication | SR1 rule unchanged on 119 coins disjoint from the 30, 2020-2025 | not replicated (+0.108R excess, one-sided p 0.17; -0.129R a trade) | results/band_sweep_rep |
| 49 | 2026-12-11 | flush reversal | FR1 after an hour where >= 20% of coins fell 3%, buy them an hour later, hold 24h; 2024-01 to 2025-11 | not established (+38.6 bps net a trade, one-sided p 0.21; 2025 negative) | results/flush_reversal |
| 50 | 2026-12-13 | intraday momentum | IT1 first UTC hour's sign -> trade the last hour, BTC/ETH | wrong way after costs (-7.8 bps net, Holm p 0.0004; gross +0.9) | results/intraday_tsmom |
| 51 | 2026-12-13 | intraday momentum | IT2 first 23 hours' sign -> trade the last hour | not established (-1.3 bps net, p 0.36; gross +7.3, fading) | results/intraday_tsmom |
| 52 | 2026-12-13 | slow-trend sleeve | 90/180/365-day trend blended 50/50 with the live rule, vs the live rule (Amendment 1: against the +0.172 mechanical head start) | worse (-0.351 Sharpe, p 0.016 vs the head start; CI -0.79 to +0.06 vs zero) | results/trend_slow |
| 53 | 2026-12-13 | macro trend sleeve | MT1 the live rule on seven of Hyperliquid's traditional markets (Nasdaq-100, Japan, EUR, JPY, Brent, long Treasuries, gold; FRED and PAXG series), Hyperliquid fees and funding, 2000-2025, against its drift offset | not established (Sharpe -0.91 vs offset -1.08, Holm p 0.43; -12%/yr) | results/macro_trend |
| 54 | 2026-12-13 | macro trend sleeve | MT2 the same with 1/3/12-month look-backs | not established (Sharpe -0.42 vs offset -0.72, Holm p 0.31; -5%/yr) | results/macro_trend |
| 55 | 2026-12-13 | Market Profile levels (a social-media post) | VA-NY: the session opens outside the prior New York session's value area; after the first 5m close inside, trade to the far edge, stop at the session's extreme; ten coins, 5m | loses (-0.208 R a day vs -0.195 on the nulls, Holm p 0.0004; value filled 41% vs 44% on the nulls, claimed 80%) | results/market_profile |
| 56 | 2026-12-13 | Market Profile levels | VA-UTC: the same on the UTC day | loses (-0.295 vs -0.222 on the nulls, Holm p 0.0004; filled 39% vs 45%) | results/market_profile |
| 57 | 2026-12-13 | Market Profile levels | IB-NY: fade the first test of the first hour's range (limit at the extreme, stop 0.5 x range beyond, target the midpoint) | loses (-0.220 vs -0.123 on the nulls, Holm p 0.0004; midpoint first 41% vs 46% on the nulls, claimed 90%; -0.13 R a trade before costs) | results/market_profile |
| 58 | 2026-12-13 | Market Profile levels | IB-UTC: the same on the UTC day | loses (-0.231 vs -0.178 on the nulls, Holm p 0.0004; midpoint first 46% vs 48%) | results/market_profile |
| 59 | 2026-12-14 | relative trend | RT1 the live rule on each altcoin priced in BTC (point-in-time top 25, BTC-hedged pairs, actual funding; Amendment 1: Monte Carlo p from 200 trend-free archives) | not established, near miss (Sharpe +0.40 vs offset -0.46, p 0.0498, Holm p 0.0995; every other check passed) | results/relative_trend |
| 60 | 2026-12-14 | relative trend | RT2 a 50/50 mix with the live ten-coin book vs the book alone | not established (Sharpe 0.99 vs 1.09: -0.10 vs offset -0.19, Holm p 0.69) | results/relative_trend |
| 61 | 2026-12-15 | pre-FOMC drift | FD1 long BTC/ETH for the 24 hours before each scheduled FOMC statement (46 events), against same-weekday ordinary windows by Monte Carlo | not established (+91 bps net per event vs +36 ordinary, p 0.28; 2020 alone +384, without it +39) | results/fomc_drift |
| 62 | 2026-12-15 | CME weekend gaps | CG1 fade the weekend move at CME's Sunday reopen toward Friday's CME close (gaps >= 0.5%, BTC and ETH), 1:1 stop, week time exit | loses (-0.216 R a weekend, p 0.0002; fills 75% in a week vs 68% on the nulls, 85.5% vs 85.3% in four weeks) | results/cme_gap |
| 63 | 2026-12-15 | top traders (forward) | CT1 copy the top 30 accounts by 30-day P&L, hourly, each trader capped at 1x of an equal slice, after costs and funding | withdrawn 2026-12-15 before any data was read (Amendment 1: superseded by the historical study, #69-75) | research/smartmoney/PREREG_top_traders.md |
| 64 | 2026-12-15 | top traders (forward) | CT2 copy the top 30 by 30-day ROI among accounts that made >= $100k in 30 days | withdrawn 2026-12-15 before any data was read (Amendment 1: superseded by the historical study, #69-75) | research/smartmoney/PREREG_top_traders.md |
| 65 | 2026-12-15 | top traders (forward) | CT3 copy the top 30 by all-time P&L | withdrawn 2026-12-15 before any data was read (Amendment 1: superseded by the historical study, #69-75) | research/smartmoney/PREREG_top_traders.md |
| 66 | 2026-12-15 | top traders (forward) | CT4 fade the 30 biggest 30-day losers | withdrawn 2026-12-15 before any data was read (Amendment 1: superseded by the historical study, #69-75) | research/smartmoney/PREREG_top_traders.md |
| 67 | 2026-12-15 | vaults (forward) | VT1 deposit equally in four hand-picked vaults and hold | withdrawn 2026-12-15 before any data was read (Amendment 1: superseded by the historical study, #69-75) | research/smartmoney/PREREG_top_traders.md |
| 68 | 2026-12-15 | vaults (forward) | VT2 deposit equally in the five vaults with the best trailing 180-day time-weighted return (TVL >= $250k, >= 180 days old), re-selected monthly | withdrawn 2026-12-15 before any data was read (Amendment 1: superseded by the historical study, #69-75) | research/smartmoney/PREREG_top_traders.md |
| 69 | 2026-12-15 | top traders (history) | HT1 copy the top 30 accounts by 30-day P&L, monthly, at their own leverage (no copier costs) | not established 2026-12-16: +41.6%/month over 19 months (RANDOM +22.9%), raw p 0.049, Holm p 0.164 at alpha 0.025 (calibration 0/20); the other four checks passed, but outliers carry the means: median member +9.0% vs RANDOM +12.2%, and big accounts' months track HYPE (exploration, decides nothing) | research/smartmoney/PREREG_top_traders_history.md |
| 70 | 2026-12-15 | top traders (history) | HT2 copy the top 30 by 30-day return among accounts that made >= $100k in 30 days | not established 2026-12-16: +73.5%/month over 19 months, raw p 0.041, Holm p 0.164; median member +1.0% (RANDOM +12.2%) | research/smartmoney/PREREG_top_traders_history.md |
| 71 | 2026-12-15 | top traders (history) | HT3 copy the top 30 by cumulative P&L | not established 2026-12-16: +29.5%/month over 19 months, raw p 0.060, Holm p 0.164; median member +4.2% (RANDOM +12.2%) | research/smartmoney/PREREG_top_traders_history.md |
| 72 | 2026-12-15 | top traders (history) | HT4 fade the 30 biggest 30-day losers | not established 2026-12-16: -0.03%/month over 19 months (fading RANDOM -10.7%), Holm p 0.996 | research/smartmoney/PREREG_top_traders_history.md |
| 73 | 2026-12-15 | vaults (history) | HV1 deposit in the 5 vaults with the best trailing 180-day return (TVL >= $250k, >= 180 days old), monthly, net of the 10% profit share. Amendment 2 (after the failed calibration, 4 qualifying months): TVL >= $100k, each list's vaults at least its lookback old, sign-flip test | not established 2026-12-15: -7.2%/month net over 10 months (all eligible vaults -3.0%), Holm p 0.45; power was stated in advance (only ~+14-19%/month could pass); no check passed | research/smartmoney/PREREG_top_traders_history.md |
| 74 | 2026-12-15 | vaults (history) | HV2 the same by trailing 90-day return | not established 2026-12-15: -7.8%/month over 15 months (all -7.6%), Holm p 0.45 | research/smartmoney/PREREG_top_traders_history.md |
| 75 | 2026-12-15 | vaults (history) | HV3 the same by trailing 30-day return (close to the displayed APR) | not established 2026-12-15: -10.1%/month over 19 months (all -10.5%), Holm p 0.45; rank persistence +0.09 (t 1.3, descriptive) | research/smartmoney/PREREG_top_traders_history.md |
| 76 | 2026-12-17 | sweep-and-reclaim (liquidity levels) | SR_D after a 1h trade through the previous UTC day's low (high), buy (sell) the first close back within 6 bars; stop beyond the sweep plus max(0.25%, 1.5 ATR), target 2R; every coin; excess R over same-geometry random entries | not established 2026-12-19: -0.006R over same-geometry random entries (Holm p 0.71); won 33.4% against 33.3% for a random 2:1 bracket; -0.044R a trade after costs; n 59,460, 158 coins | results/sweep_reclaim |
| 77 | 2026-12-17 | sweep-and-reclaim (liquidity levels) | SR_W the same at the previous ISO week's low and high | not established 2026-12-19: -0.035R (Holm p 0.67); -0.064R a trade; n 16,897 | results/sweep_reclaim |
| 78 | 2026-12-17 | sweep-and-reclaim (liquidity levels) | SR_S the same at intact 1h swing lows and highs (12 bars either side) | not established 2026-12-19: -0.034R (raw p 0.037, Holm p 0.11; leans to continuation, not significant); -0.073R a trade; n 51,131 | results/sweep_reclaim |
| 79 | 2026-12-19 | liquidation bands (price and volume) | LB1 levels 1%, 2% and 4% from each high-volume hour's close (volume >= 3x the week's median; 100x, 50x, 25x), live until traded through or 30 days; after a sweep of live long-liquidation levels (short mirror), the first close back above the nearest within 6 bars; stop beyond the sweep plus max(0.25%, 1.5 ATR), target 2R; every coin; excess R over same-geometry random entries | not established 2026-12-19: +0.005R over random entries (Holm p 0.64); won 33.4% against 33.3% for a random 2:1 bracket; -0.042R a trade after costs; n 64,993, 158 coins | results/liquidation_bands |
| 80 | 2026-12-19 | liquidation bands (price and volume) | LB2 the pull: at each UTC day's close, if the live liquidation weight 1-6% above is at least twice that below, buy toward its weighted centre with a stop the same distance below (shorts mirror) | not established 2026-12-19: -0.018R (raw p 0.13, Holm p 0.26); won 48.8% of 1:1 trades against 50%; -0.065R a trade; n 81,882 | results/liquidation_bands |

Not counted (measurements, decide nothing): the predictability scan, the
carry measurement, the 15m measurement A.

**Running count: 74 hypotheses tested, 2 edges** (a third passed discovery and failed its final
exam). #63-68 (forward) were withdrawn unread; #69-75 (history), #76-78 (sweeps of liquidity levels) and #79-80 (liquidation bands) are all not established, so none sat the exam. Expected false edges from chance at alpha 0.05: about 3.7. Both edges are the same family (daily trend).
T_all has traded live since 2026-11-13. Its paper forward run
(research/trend/PREREG_forward.md) was stopped by the operator on 2026-12-16
at day 34 of 90, without a verdict. So no forward result counts yet, and a
month of live trading cannot rule out chance.

Note from sweep-and-reclaim at liquidity levels (2026-12-19): on 158 coins,
2020 to 2025-11, about 200 trades a week for the day levels. After a trade
through the previous day's or week's high or low, or a 1h swing point, and
the first close back, a 2:1 trade won 32.4-33.4% of the time: what a random
2:1 bracket wins (33.3%). The reclaim timing added nothing over random
entries with the same stop and target, and costs (about 0.02R a trade) made
every version lose. 64% of reclaims came on the sweep bar's own close (a
wick). This matches #47-48 at demand bands. Descriptive only: day-level longs
+0.022R over random, shorts -0.034R; week levels lost in 2020-21 and 2024
and made money in 2022-23.

Note from liquidation bands (2026-12-19): levels 1%, 2% and 4% from each
high-volume hour (100x, 50x, 25x), on the same 158 coins. A sweep and reclaim
of a liquidation level won 33.4% of 2:1 trades, the random rate, as the
liquidity-level sweeps did (#76-78). Trading toward the side holding twice
the liquidation weight won 48.8% of 1:1 trades: no pull toward the levels,
if anything slightly the other way (not significant). Both lost about 0.02R
a trade to costs on top. These are estimated bands; real liquidation data
and open-interest bands were not available.

Note from H-WIDE (2026-12-05): the ten coins of T_all were named in 2026,
knowing which coins survived and grew (SOL, AVAX, DOGE, LINK, DOT). The same
rule on a universe chosen day by day without hindsight earned Sharpe 0.50
(top 25), 0.45 (top 15), 0.44 (top 40), against 1.15 for the ten, with 0.92
correlation. Part of the ten's backtest edge is likely that hindsight; plan
on the live book's Sharpe nearer 0.5-1.0 than 1.15.

Note from cross-sectional momentum (2026-12-05): its null calibration
passed for 'edge' (0 of 20) but called 'loses' on 5 of 20 trend-free
archives; the mechanical Sharpe on the nulls is -0.39 (XS1) and -0.56
(XS2) from costs, long funding and ~95 stops a year. A 'loses' from this
design would not have been evidence of reversal. The real books (-0.21,
-0.00) sit above that drag, so a small gross effect may exist, but not one
that survives trading it on liquid perps.

Note from the cascade rebound (2026-12-06): LC1's 'loses' carries a
mechanical drag (-108 bps per event on the trend-free nulls, of which 46 is
costs; the rest is the log measure on volatile coins) and fired 'loses' on
2 of 20 nulls. Descriptively, in simple returns and counting each event
equally (LUNA excluded), the 3-day excess is +8 bps before costs and -38
after: no rebound to buy. Averaged per event day it is -181 bps, because a
coin's lone worst day (its own bad news) keeps underperforming. Shorting
lone crashes is a post-hoc idea from this result; it is queued, and its
only honest tests are the locked year or data not yet seen.

Note from funding crowding (2026-12-07): the nulls (trend-free prices,
funding shuffled across contracts each day) gave a mechanical Sharpe of
-0.82 and fired 'loses' on 8 of 20, from weekly re-selection churn, so a
'loses' here would have meant nothing. Real FC1: funding +18.3% a year,
price -9.0%, costs -5.7%; the crowded longs kept rising. It was
uncorrelated with the trend book (-0.02) but too weak to help a mix
(1.13 -> 0.94), and lost 42% in 2025.

Note from the listing fade (2026-12-08): the drift-free null made a short
lose about 2,000 bps per event (zero log drift is a rising simple price for
volatile coins) and fired 'loses' on 18 of 20; LF2's edge cleared that.
Descriptive, not registered: the same trade on established top-100 coins
(listed a year or more earlier) on the same entry dates earned +226 bps per
event against the listings' +600; the listing-specific part is +374 bps
(95% CI +61 to +687, p 0.02). About 40% of the edge is BTC outperforming
alts in general; about 60% is specific to new listings.

Final exam, LF2 (2026-12-08, the first sitting of the locked year): 313
events exiting 2025-12-01 to 2026-11-30, 118 entry days. Mean +87 bps per
entry day (95% CI -506 to +689), one-sided p 0.38: condition 1 failed.
Listing-specific spread +84 bps (placebo -15): condition 2 held. FAILED;
LF2 does not go to paper trading. results/listing_fade/final_exam.json.

Note from taker flow (2026-12-09): the nulls (trend-free prices, taker
shares shuffled across contracts each day) gave a mechanical Sharpe of
-0.86 (TF1) and -0.71 (TF2) and fired 'wrong way' on 14 of 20, the same
weekly-churn drag as funding. Real TF1 missed the registered bar by a
hair (Holm p 0.0504) while passing every robustness check: both halves,
harsh fills, all four neighbours, without MYX. Correlation with the trend
book +0.06; a 50/50 mix had Sharpe 1.42 against 1.13 (descriptive). The
long fifth's share averaged 0.499 and the short fifth's 0.473: most of the
sort is picking contracts with heavy selling to short. 2024 lost 30%.
The verdict stands: not established; no rescue by re-reading the drag or
the threshold. TF1 exactly as registered is queued for a test on data not
yet seen (forward from 2026-12-01; the locked year is reserved for edges).

Note from band longs in uptrends (2026-12-10; asked for because the band
strategy "should do well in a bull market"): 30 coins on Binance 1h,
2020-01 to 2025-11. In uptrends the band longs lost -0.064R a trade after
costs (2,723 trades, win rate 29%); -0.085R on the 1,585 with matched
controls, -0.094R with funding. Their timing was no better than random
(+0.018R, p 0.70), and the margin vanished without BNB (-0.003R). By year
the uptrend trades made money only in 2021 (+0.18R) and roughly broke even
in 2020 and 2023; 2024, a bull year, lost -0.11R. Descriptive, not
registered: downtrend trades were worse (-0.136R; excess -0.111R), so a
trend filter cuts losses but does not make the strategy profitable. The
band strategy stays recording-only. Binance's LIT is the older Litentry
token, not Hyperliquid's LIT.

Note from open interest (2026-12-10): OI exists from 2020-09 for BTC and
2021-12 for the other nine, so 123 (OI1) and 109 (OI2) weeks had both
groups. The nulls were well centred (+5 and +14 bps) and fired nothing.
The year-by-year sign flipped every year for OI1 (+420, -108, +97, -131,
+100 bps). Descriptive: rising-OI coins trailed in both price states
(-20 and -18 bps a week against -4 and +5), which hints at a plain
"rising OI underperforms" effect; that is post-hoc, untested, and would
be a new hypothesis for unseen data only.

Note from the band filter confirmation (2026-12-10): C1 and C2 were the
best of about 60 cells explored on 2020-2023 band trades (excess +0.149R
and +0.172R there). On 2024-01 to 2025-11, never sliced, they made -0.019R
and -0.080R in excess and lost -0.12R and -0.19R a trade, winning 27-28%
against 29% for a random walk. The exploration result was selection, not
signal: the textbook case for confirming before trading.

Note from sweep-and-reclaim (2026-12-10): 85 trades on 30 coins over six
years (0.3 a week). +0.393R excess (95% CI -0.011 to +0.805), +0.341R a
trade absolute, win rate 38.8% against 28.0% for a random walk with the
same stop and target; positive in both halves, with K = 3 and 12, without
BCH, and in every calendar year. It missed only the significance bar
(p 0.057 week-cluster, 0.086 two-way), and the sample is small. 68 of the
85 came in downtrends (+0.506R): a capitulation reclaim, not a dip-buy in
an uptrend. The verdict stands. Its honest next test is a replication with
the rule unchanged on data it has never seen: other coins (disjoint from
these 30) over the same years, pre-registered, and forward data.

Note from the band dig's two confirmations (2026-12-11):
- Sweep-and-reclaim on 119 unseen coins: 321 trades, +0.108R over random
  entries but -0.129R a trade absolute (win 25.2% against 27.7% for a
  random walk). SR1's +0.39R on 30 coins did not carry over; pooled over
  both sets, -0.031R a trade.
- Flush reversal, 2024-01 to 2025-11, 156 coins: 132 trades, +38.6 bps net
  (95% CI -55 to +135), p 0.21. It worked in 2024 (+177 and +101 bps by
  half-year) and failed in 2025 (-78 and -101). The same rule made +86 bps
  on 2020-2023 (exploration): the effect is real in history and fading or
  regime-dependent since, which matches the 2026 Hyperliquid scan seeing
  continuation, not reversal. Holds of 12h and 48h were negative.
- Conclusion for the band strategy: no edge found in the level, its
  filters, a different entry, or the flush effect behind it. It stays
  recording-only.

Note from intraday momentum (2026-12-13): IT1's "wrong way" is the cost,
not a reversal: gross +0.9 bps a trade against 8.64 of round-trip taker
costs, so the net is reliably negative. IT2 did carry information: gross
+7.3 bps, +9 to +19 bps a trade in 2020-2022, then +1 to +5 in 2023-2025
(ETH -4 in 2025). The published effect was real here and has decayed below
the cost of one taker round trip; at maker fees (2.9 bps round trip) the
2023-2025 gross would still barely clear it. Not pursued.

#7 (short a coin's lone worst day) was sized on 2026-12-13 before using the
locked year: about 20 events a year, per-event sd ~1,700 bps, discovery
mean t ~ 1.4. A one-year sitting would have ~10% power, so it is deferred
until years of new data exist, not tested.

Note from the slow-trend sleeve (2026-12-13): the first calibration failed
(3 of 20 trend-free archives "better", mean +0.172): a slow sleeve trades
less, so a blend pays less cost even on noise. Amendment 1 tested against
that head start; the fresh calibration passed (2 of 20). Real: SLOW alone
+4.6% a year, Sharpe 0.16, worst drawdown -35%, correlation +0.42 with the
live rule; the 50/50 mix 0.80 against 1.15. Both halves, harsh fills, both
neighbours and the top-25 universe were all negative. In crypto the fast
horizon carries the trend premium; 3-12 month trend lost -19% in 2023 and
-32% in 2025. Three trend variants (breakout, slow, wide) now all fail to
improve the live rule.

Note from the macro trend sleeve (2026-12-13): Hyperliquid's HIP-3
exchanges now list indices, commodities, currencies and a Treasury fund,
which made the classic cross-asset trend testable as a second book. Seven
markets had free official histories: FRED from 1993, and gold through
Binance's PAXG from 2020. P&L ran 2000-2025.

- **Both books lost after Hyperliquid's costs**, and every check was
  negative. MT1 made -12%/yr (Sharpe -0.91); MT2 made -5%/yr (-0.42).
- **The calibration showed the drag before any real data ran.** On
  trend-free archives, fees and funding alone gave Sharpe -1.08 (MT1) and
  -0.72 (MT2). Neither real book beat that by a significant margin.
- **There was some trend, but it was small** (descriptive, added after the
  result). Sharpe before costs and funding was +0.23 (MT1) and +0.45
  (MT2). The gains came in the classic crisis years: 2008 +28-31%, 2020
  +16-18%, 2022 +14-17%. Most other years lost.
- **Costs did the damage.** The live rule's signals flip 15-30 times a year
  per market, so on these low-volatility markets it traded 63-99x capital
  a year. At 14 bps a trade that costs 9-14%/yr. Even at futures-like
  2 bps, MT2 would have earned Sharpe +0.20 and MT1 -0.01.
- **It would not have helped the crypto book.** Correlation with the crypto
  rule was +0.12-0.13, but on 2020-2025 an equal-volatility mix had Sharpe
  0.32-0.68 against 1.15 for crypto alone.
- **Conclusion:** no macro sleeve on Hyperliquid. #19 (more commodities)
  is deprioritised. The binding constraint is the premium's size against
  the cost of trading it, not the list of markets.

Note from Market Profile levels (2026-12-13): a social-media post claimed
two setups from a futures day trader. Value
"fills" 80% of the time once a 5m candle closes back inside the prior
session's value area; the first test of the first hour's range is
"rejected 90% of the time". Both were tested on the ten coins' 5m bars
(Binance, 2020 to 2025-11), on the New York and UTC clocks.

- **Every rule lost after costs.** All four hypotheses lost (Holm p
  0.0004), with every check negative and 0-1 coins of 10 positive. None
  beat the cost drag on direction-free data: VA-NY matched it (-0.208
  against -0.195), and the other three did worse.
- **The post's numbers did not hold.** Value filled 36-42% of the time
  after acceptance (claimed 80%), at or below the nulls' 41-48%. The
  initial balance's first test reached the midpoint before a half-range
  extension 41-46% of the time (claimed 90%), against 46-48% on the nulls.
  Even allowing a full range of extension, it was 52-63%.
- **In crypto, the first test leans toward a break.** The fades lost
  0.10-0.13 R a trade before costs, which matches the ORB's slight
  continuation in #19. The opposite trade is the ORB family, which already
  lost after costs (#19). This is not a rescue.
- **A high win rate is not an edge.** IB_S100, with its stop a full range
  away, won 56-63% of trades and still lost 0.11-0.14 R a trade.
- **The public counts on ES/NQ agree.** pitmate found 45% and 57% fills;
  tick-stream found a random band of the same width fills as often as
  value (47% vs 45%). No public count reproduces the 80% or the 90%.

Note from relative trend (2026-12-14): the live rule's signal on each
altcoin's price in BTC, long or short the altcoin against a BTC hedge.
This is the one exposure the live book does not take: rotation between
BTC and the altcoins.

- **RT1 was a near miss, like TF1 (#40).** It earned Sharpe +0.40 net
  (+7.7%/yr at 19% volatility) against -0.46 on trend-free archives, and
  passed every other check: halves +0.33 and +0.47, harsh +0.20, four
  neighbours +0.30 to +0.44, and +0.29 without ADA. Its Monte Carlo p
  was 0.0498 (9 of 200 trend-free worlds were as extreme), which Holm
  doubles to 0.0995. The first calibration failed: the 28-day bootstrap
  was too narrow for a pair book (Amendment 1).
- **It would not help the live book.** The 50/50 mix's Sharpe was 0.99
  against 1.09 for the book alone, with daily correlation +0.35. At that
  correlation a sleeve needs a Sharpe above about 0.38 to add anything at
  its best weight, and RT sits on that line (descriptive).
- **Where the money came from (descriptive).** The BTC hedge earned
  +26.9%/yr and the altcoin legs lost 9.1%/yr (short legs -17.0%/yr). RT
  was mostly short altcoins and long BTC while altcoins bled against BTC,
  and BTC's rise paid more than the altcoins' fall. Gross +14.3%/yr; costs
  -6.8%/yr at 73x turnover.
- **Survivorship again.** On the ten's altcoins (a hindsight universe)
  the same rule earned Sharpe 0.95, as H-WIDE (#23) found for the dollar
  rule.
- **Decision as registered:** recorded and not traded. It does not sit
  the final exam (RT1 did not pass discovery; RT2 is not better).

Note from the pre-FOMC drift (2026-12-15): long BTC and ETH for the 24
hours before each scheduled FOMC statement (Lucca & Moench 2015 in
equities), 46 events from 2020 to 2025-10.

- **The window looks good but is not special.** It made +91 bps net per
  event, but ordinary Tuesday-to-Wednesday windows made +36 bps, and the
  difference is well inside chance (p 0.28; 95% of ordinary draws land
  between -66 and +135 bps).
- **2020 carried it.** 2020 averaged +384 bps per event. Without it the
  mean is +39 bps, the same as an ordinary window, and the second half of
  the events averaged +24 bps. The other checks were positive, but they
  measure the level, not the difference from an ordinary day.
- **No post-statement reversal.** The day after the statement averaged
  +63 bps gross, not the -1% one study reported.
- Ordinary 24-hour windows over all weekdays averaged +1.8 bps net, so
  the Tuesday-to-Wednesday window's +36 bps is itself unusual. It is not
  a registered hypothesis (#37-39 found no weekday effect) and is not
  tested here.

Note from CME weekend gaps (2026-12-15): the popular claim that "CME gaps
always fill", tested as a fade of the weekend move at CME's Sunday reopen.

- **Fading the gap loses.** It lost -0.216 R a weekend (p 0.0002), and
  every check was negative. BTC's stops were hit 131 times against 85
  targets: price usually carried on past a 1:1 stop before any fill.
- **Gaps do fill, mostly by geometry.** Within four weeks 85.5% filled,
  the same as on direction-free archives (85.3%). Within one week the fill
  rate was 75% against the nulls' 68% (above all 20). Weekend moves partly
  revert within the week, but only after running further first, so the
  fade still loses (descriptive).
- This closes round 4. Every claim brought from outside the program
  (#13-14, #21, #24) and every new family since round 1 has failed. The
  daily trend book remains the only edge.


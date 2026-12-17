# Band touches -- exploration log (2026-12-10). NOT evidence.

Event study of demand-band touches on 23 coins' Binance 1h bars, 2020-2023
only (research/backtest/experiments/band_events.py; the 25 MB per-touch
CSV it writes is git-ignored and regenerates). Standard errors below are
clustered by coin-week unless stated.

## Findings

1. 75,508 first touches of a recent demand band from above. Drift-adjusted
   (coin x month) forward return: +1 bps at 1h, +1 at 4h, -3 at 12h, -0 at
   24h, -8 at 72h. With a coin x month x trend-regime baseline: +5 (1.8) at
   4h, +13 (5.5) at 24h.
2. Touches that traded below the band's low ("pierced", 7,783): +23 bps at
   4h, +78 (9.7) at 24h, +93 at 72h; deeper pierces more. BUT against bars
   of the same size of hourly drop on the same coin and month: -0.6 (8.7)
   bps. The band adds nothing; the drop is the effect.
3. Other features looked at (round numbers, 4h-band overlap, close inside
   the band, prior touches, band age, volume) differed by tens of bps in
   places; none was tested against the same-drop baseline. Treat as noise
   until they are.
4. The drop itself, no band (all bars): 24h drift-adjusted return after a
   1h move of <= -5%: +290 bps; -5 to -3%: +106; -3 to -2%: +48; -2 to -1%:
   +20; mirror image after rises. For drops <= -3%: +149 (8.6) coin-week,
   +130 (21) week-clustered; +109 entering one hour later; every year
   2020-2023 positive; 23 of 23 coins.
5. It is market-wide. 5+ coins down 3% in the same hour: +182 (27.6,
   week-clustered); a lone coin: +30 (27); market-neutral (vs all coins at
   that hour): +5 to +27.

## Consequence

The band strategy's candidate edge was never the band: it is the rebound
after market-wide hourly flushes, which the band strategy's resting bids
catch blindly and sweep-and-reclaim catches on purpose. Pre-registered as
idea #15 (PREREG_flush_reversal.md, commit 4c00dae) for confirmation on
2024-01 to 2025-11, a period this exploration did not touch.

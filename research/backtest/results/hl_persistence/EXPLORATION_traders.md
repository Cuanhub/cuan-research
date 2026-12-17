# Traders after the registered test: exploration (decides nothing)

Run on 2026-12-16, after the registered verdict (results_traders.json: HT1-4
not established, Holm p 0.164 for HT1-3 at alpha 0.025; ledger #69-72).
- **Data**: discovery months only (selections 2024-05..2025-11). Every
  history is cut at 2025-12-01, and the locked year is untouched.
- **Code**: research/backtest/experiments/hl_trader_explore.py, which writes
  exploration_traders.json.
- **Lists**: the registered ones, 30 members each. LOSERS is shown as a copy
  (HT4 fades it). RANDOM is 30 eligible accounts outside the top 60 of each
  ranking; "all eligible" is every account that met the rules that month.

## The registered means are not what a copier would see

| list | registered mean | median member | members up | $ P&L / start value | $ P&L / (start + half the flows) | mean without the best member | member-months above +100% |
|---|---|---|---|---|---|---|---|
| TOP_PNL (HT1) | +41.6% | +9.0% | 52% | +13.0% | +14.5% | +23.8% | 10.2% |
| TOP_ROI (HT2) | +73.5% | +1.0% | 45% | +15.0% | +24.8% | +23.3% | 15.3% |
| TOP_ALLTIME (HT3) | +29.5% | +4.2% | 48% | +4.6% | +6.2% | +17.6% | 7.4% |
| LOSERS (copied) | +20.9% | +4.3% | 46% | +0.3% | +8.0% | +8.3% | 11.9% |
| RANDOM | +22.9% | +12.2% | 57% | +29.8% | +30.9% | +16.2% | 7.5% |
| all eligible | +35.3% | +7.2% | 52% | +10.6% | +11.8% | +21.9% | 7.2% |

All figures are averages over the 19 months.

- **Outliers carry the means.** About 1-1.6% of the top lists'
  member-months exceed +1,000%. One such member adds more than 30 points to
  a 30-member mean.
- **The top lists did not beat random big accounts.** RANDOM beat every top
  list on the median member, the share of members up and the dollar-weighted
  return. The registered "beats RANDOM" check passed only on the means that
  the outliers carry.

## Why ordinary big accounts look so good: HYPE

| month | HYPE | BTC | median eligible account | median RANDOM member | eligible $ P&L / (start + half the flows) |
|---|---|---|---|---|---|
| 2024-05 | n/a | +16% | +6% | +4% | +5% |
| 2024-06 | n/a | -7% | +2% | +1% | +8% |
| 2024-07 | n/a | +4% | +3% | +4% | +13% |
| 2024-08 | n/a | -12% | -3% | +1% | -7% |
| 2024-09 | n/a | +6% | 0% | +1% | -4% |
| 2024-10 | n/a | +14% | +4% | +2% | +4% |
| 2024-11 | airdrop 11-29 | +40% | +41% | +91% | +49% |
| 2024-12 | +82% (from Dec 5) | -3% | +44% | +77% | +160% |
| 2025-01 | +12% | +6% | -5% | -4% | -7% |
| 2025-02 | -26% | -14% | -37% | -44% | -50% |
| 2025-03 | -35% | -1% | 0% | +5% | -2% |
| 2025-04 | +54% | +13% | +44% | +35% | +34% |
| 2025-05 | +63% | +9% | +50% | +65% | +46% |
| 2025-06 | +21% | 0% | +1% | +6% | +5% |
| 2025-07 | +3% | +7% | -1% | -2% | -14% |
| 2025-08 | +8% | -4% | +15% | +11% | +3% |
| 2025-09 | +2% | +9% | -5% | -1% | +8% |
| 2025-10 | -3% | -7% | -17% | -17% | -14% |
| 2025-11 | -27% | -18% | -6% | -6% | -11% |

- **Correlation.** Over the 12 months with HYPE candles, the median eligible
  account's month correlates +0.87 with HYPE and +0.55 with BTC.
- **Fit.** Median ≈ -0.4% + 0.58 × HYPE + 0.34 × BTC, with R² 0.76.
- **Exceptions.** March 2025 (HYPE -35%, median flat) and June 2025 (HYPE
  +21%, median +1%) do not fit.
- **Before HYPE existed** (May-Oct 2024), the median eligible account made
  +2.0% a month, while BTC made +3.5%.

## The largest member-months

- 10 of the 12 largest fall in November-December 2024. In November BTC rose
  40% and HYPE was airdropped; in December HYPE rallied.
- The venue reports P&L of $1.0M-$33.8M in each, on starting values of
  $0.23M-$8.5M.
- Some are compounded further by withdrawals during the month: the step
  returns chain on the reduced balance.

These are windfalls (the token and its rally), not repeatable trading.

## Survivorship (checked)

The frozen leaderboard keeps losers and dormant accounts:
- 57% hold under $1k now;
- 56% have negative all-time P&L;
- 60% had no volume in the 30 days before the freeze.

Survivorship in who is listed is not ruled out, but it does not explain the
pattern above.

## What this suggests (hypotheses only, nothing here is evidence)

- **History cannot separate trading skill from holding HYPE.** In 2024-25,
  most of the big accounts' gains track the venue's own token and BTC.
- **Ranking by recent P&L, ROI or all-time P&L found no better accounts.**
  By robust measures, the ranked lists did not beat a random big account.
- **No support for a copy rule.** Anything new (for example, copying only
  non-directional books) would need its own pre-registration. Nothing here
  points to one.

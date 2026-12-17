# Vaults after the registered test: exploration (decides nothing)

Run on 2026-12-15, after the registered verdict (results_vaults.json: HV1-3
not established, ledger #73-75).
- **Data**: discovery months only. Every history is cut at 2025-12-01, and
  the locked year is untouched.
- **Code**: research/backtest/experiments/hl_vault_explore.py, which writes
  exploration_vaults.json.
- **Lists and sets**: the same as the registered run (Amendment 2). Each
  list is the top 5 by trailing return, net of the 10% profit share. "All"
  is that list's eligible set: $100k+, not HLP, and at least the lookback
  old.

## Did the top vaults keep winning? No sign of it

| list | months | top 5 mean | all mean | top 5 median member | all median | top 5 $-weighted (gross) | all $-weighted (gross) | top 5 losing >50% in the month | all |
|---|---|---|---|---|---|---|---|---|---|
| HV1 (180-day) | 10 | -7.2% | -3.0% | -11.1% | -1.2% | -6.1% | -13.0% | 12% | 9% |
| HV2 (90-day) | 15 | -7.8% | -7.6% | -9.5% | -8.1% | -4.5% | -15.8% | 17% | 16% |
| HV3 (30-day) | 19 | -10.1% | -10.5% | -10.7% | -7.7% | -13.7% | -11.8% | 23% | 18% |

- **The loss is robust.** Every measure is negative:
  - the equal-weight mean;
  - the median member (robust to outliers);
  - the dollar-weighted return from the venue's own P&L (no return
    formula involved).
- **No persistence.** Top-5 members rose in 33-50% of cases, the same as
  all vaults. The rank correlation between trailing and next-month returns
  averaged +0.02 to +0.09 (t 0.4 to 1.3).
- **Blow-ups dominate.** Top picks lost more than half their value within
  the month slightly more often than vaults in general.
- **High turnover.** Only 14-40% of a month's top 5 were still there the
  next month.
- **Beta.** HV2 and HV3 correlate 0.6 with BTC monthly.

## Steadier vaults did not help either

HV2's eligible set, split by trailing 90-day volatility:

| third | mean | median member | months up |
|---|---|---|---|
| calmest | -6.5% | -4.2% | 40% |
| middle | -1.6% | -6.0% | 53% |
| wildest | -13.9% | -19.1% | 33% |

The top 5 by 90-day return inside the calmest third earned -5.6% a month,
with sd 19.3% and a worst month of -59.7%. "Calm" over the past 90 days (a
median of 8.8% a month) did not stay calm.

## Context

- **HLP** earned +2.0% a month gross over HV3's 19 months. Its worst month
  was -0.4%, and it rose in 18 of 19. Its depositors pay no profit share.
- **BTC** averaged +1.8% a month over the same months.

## Four hand-picked vaults (chosen with hindsight, so not testable on history)

Only months in which the vault held at least $100k are counted, net of the
share:

| vault | months >= $100k | mean | median | worst | compounded |
|---|---|---|---|---|---|
| V1 | 11 | +6.2% | +3.1% | -9.1% | +87% |
| V2 | 3 | +4.0% | +2.8% | -6.8% | +11% |
| V3 | 1 | +11.0% | | | +11% |
| V4 | 0 (inside the locked year) | | | | |

Names, addresses and creation dates are not part of this public copy.
Counting every month in which V1 held at least $1k gives +24.1% a month.
That figure comes from months with tiny balances, as the 2026-12-15
pre-sample check also found.

The four were picked from today's vault page, and that page already
reflects the locked year. So the locked year cannot test them. Only data
after 2026-12-15 can, and the forward collector records their histories.

## What this suggests (hypotheses only, nothing here is evidence)

- **The vault page shows survivors at their best.** Without survivorship,
  the typical $100k+ user vault lost money from month to month in 2024-25,
  and recent winners did no better than the rest.
- **Picking by track record cannot overcome the swings.** A 5-vault list
  swings 20-27% a month, mostly from leveraged directional books and
  blow-ups.
- **Only HLP-like carry looked steady here.** It was steady in these
  months, but it is a known yield with tail risk, and any use of it would
  need its own pre-registration. Vault picking does not look worth that.

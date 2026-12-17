# Pre-registration: do Hyperliquid's top traders and top vaults keep winning? (history)

Idea #25, historical study. Written 2026-12-15, BEFORE any account or vault
history below is downloaded. Nothing below changes after results exist. A
change made after the null calibration is a dated amendment made before the
real run. The code refuses the real run unless the calibration passed
against this file's exact SHA-256.

## Why this replaces the year-long forward test

- The operator does not want to wait a year (2026-12-15).
- The venue keeps the history we need, alive or dead:
  - every listed account's value and cumulative P&L;
  - every vault's, including the 6,462 that have closed.
- So the program's usual gates apply:
  - discovery on data before 2025-12-01;
  - one sitting of the locked year (2025-12-01 to 2026-11-30) as the final
    exam;
  - then paper.
- The forward collector (PREREG_top_traders.md, Amendment 1) supplies the
  paper stage.
- Design checks before this file were pre-sample shapes only, run on
  2026-12-15. No returns were computed.
  - **Leaderboard**: the file lists accounts by lifetime volume, alive or
    dead. 23,661 of its 47,835 accounts held under $100, and 4,308 held
    nothing.
  - **Account histories** start as early as 2024-01.
  - **Vault histories** start as early as 2023-03, and closed vaults keep
    theirs.
  - **Resolution**: histories hold about 100 samples each, so the spacing is
    1 to 11 days.
  - **Fills**: only the last 10,000 per account are available, which covers
    about a month for the most active accounts. Positions cannot be rebuilt
    historically.
- Priors against are in PREREG_top_traders.md. Expectation, stated in
  advance: not established for the trader lists; the vault lists follow the
  market.

## Data (fetched after this file is committed)

- **Universe**: the public leaderboard file and vault list, downloaded once
  when the fetch starts and stored with their SHA-256. Every listed account
  that is not a vault is included, and every listed vault, open or closed.
  - Disclosed gap: accounts never listed (lifetime volume below roughly
    $1M) are absent.
- **Account histories**: `portfolio`, all-time window. It gives the account
  value and cumulative P&L at each sample, plus lifetime volume. The
  perp-only window is stored for a descriptive check.
- **Vault histories**: `vaultDetails`, all-time window, plus the closed
  flag, relationship and creation time from the list.
- **Fetching**: from a research machine, not the live host, whose rate
  budget is reserved for trading. At most about 1,050 request weight a minute. Resumable; every
  file is checked to parse; failures are retried; the count of
  unrecoverable failures is reported.
- **Coverage gate**: if more than 1% of either set cannot be fetched, the
  study stops for an amendment.

## Returns from a history

- **Step return**: between consecutive samples, P&L change dP, value change
  dV and net flow F = dV - dP. The step return (Modified Dietz) is
  r = dP / (V_start + 0.5 F).
  - It is 0 when that denominator is below $1,000 (dust or cash).
  - It is clamped to [-1, +10].
- **Holding period** from t1 to t2: the step returns chained from the first
  sample at or after t1 to the first sample at or after t2. Consecutive
  periods tile with no gap or overlap, and no step that ends at or before
  t1 counts.
- **Trailing return** for ranking, over L days before t: the steps chained
  from the first sample at or after t - L to the last sample at or before
  t. A ranking never sees a sample after t.
- A history that has ended or stays below $1,000 earns 0 (cash).
- For discovery, every history is cut at 2025-12-01 before anything is
  computed. A period that would end past the cut ends at the last sample
  before it.

## Calendar

- Selections are made at 00:00 UTC on the first of each month; each is held
  to the next.
- **Vault discovery**: selections from 2024-01-01 to 2025-11-01, in months
  with at least 10 eligible vaults.
- **Trader discovery**: selections from 2024-03-01 to 2025-11-01, in months
  with at least 300 eligible accounts.
- Skipped months are counted.
- **Final exam**: selections from 2025-12-01 to 2026-11-01, with the rule
  unchanged, once per hypothesis.

## Accounts: eligibility and lists (at selection date t)

An account is **eligible** at t only if all of these hold:
- it is not a vault;
- its value at the last sample at or before t is >= $100,000;
- it has a sample at or before t - 30 days;
- it was active: its cumulative P&L moved by at least $100 over those 30
  days;
- it is not a market maker: lifetime volume <= 100 x its peak value x its
  months of history.
  - Lifetime volume is as of 2026-12-15, so this is a style label applied
    to the past. This is disclosed.

| list | rule |
|---|---|
| TOP_PNL | the 30 eligible accounts with the highest 30-day P&L: P(last sample <= t) - P(last sample <= t - 30 days) |
| TOP_ROI | the 30 with the highest 30-day return, chained over the 30 days, among eligible accounts with 30-day P&L >= $100,000 |
| TOP_ALLTIME | the 30 with the highest cumulative P&L at t |
| LOSERS | the 30 with the lowest 30-day P&L |
| RANDOM | 30 eligible accounts drawn at random, excluding the top 60 of the four rankings above, seeded with the date (e.g. 20250301) |

- Ties are broken by address.
- The neighbours are the first 15 and the first 60 of each ranking.
- A list earns the equal-weight mean of its members' holding-period returns.
- The fade (HT4) earns, member by member, the negative of the return,
  clamped to [-1, +10].

## Vaults: eligibility and lists (at selection date t)

A vault is **eligible** at t only if all of these hold:
- it is not in the HLP family;
- its value at the last sample at or before t is >= $250,000;
- it was created at least 180 days before t.

Whether a past vault accepted deposits is not recorded; a vault with
$250k+ in it is taken as open.

| list | rule |
|---|---|
| VAULT_TOP5_180 | the 5 eligible vaults with the highest trailing 180-day return (this is VT2's rule) |
| VAULT_TOP5_90 | the same, with a trailing 90-day return |
| VAULT_TOP5_30 | the same, with a trailing 30-day return (close to the app's displayed APR) |
| ALL | every eligible vault, equal weight (the control) |

- The neighbours are the top 3 and the top 10.
- Each member's period return pays the leader 10% of any gain:
  net = r - 0.1 x max(r, 0). This is conservative: the share is charged
  monthly, not at withdrawal.

## Hypotheses (seven)

| ID | list | series |
|---|---|---|
| HT1 | copy TOP_PNL | monthly return |
| HT2 | copy TOP_ROI | monthly return |
| HT3 | copy TOP_ALLTIME | monthly return |
| HT4 | fade LOSERS | monthly return |
| HV1 | deposit in VAULT_TOP5_180 | monthly net return |
| HV2 | deposit in VAULT_TOP5_90 | monthly net return |
| HV3 | deposit in VAULT_TOP5_30 | monthly net return |

The HT series measure mirroring the traders exactly and instantly, at their
own leverage. Their fees and funding are already in their P&L. A copier's
delay and costs are not, so an HT pass is necessary for copying, not
sufficient.

## The test (discovery)

- Statistic: the mean of the monthly series.
- p: a circular block bootstrap of the series centred on zero, two-sided:
  - 3-month blocks;
  - B = 10,000, seed 20270701.
- Holm's correction across the seven.

**HT edge**, only with all of:
1. Holm p < 0.05 and a positive mean;
2. positive in both halves of the discovery months;
3. both neighbours (15 and 60) positive;
4. beats RANDOM on the mean. For HT4, the fade beats the fade of RANDOM
   (LOSERS' mean is below RANDOM's);
5. still positive without its single best month.

**HV edge**, only with all of:
1. Holm p < 0.05 and a positive mean;
2. positive in both halves;
3. both neighbours (top 3 and top 10) positive;
4. beats ALL on the mean;
5. still positive without its single best month.

**Loses** if Holm p < 0.05 with a negative mean. Otherwise **not
established**. An edge sits the final exam once through
research/program/holdout.py: a positive mean and a one-sided p < 0.05 by
the same bootstrap on the 12 exam months.

## Null calibration, first

- 20 direction-free, skill-free versions of the discovery data, seed
  20270702.
- In each version and each month, the members' holding-period returns are
  shuffled across that month's eligible set. They are then multiplied by
  one random sign, the same for everyone that month.
- The rankings stay as they are.
- The full decision (all seven, with Holm) runs on each version. The real
  run is allowed only if at most 2 of the 20 produce any edge.

## Reported beside the test (descriptive, decides nothing)

- **Per list**:
  - mean, Sharpe, worst month, the share of months positive;
  - how many members' histories ended;
  - how many members stay from month to month.
- **Universe and benchmarks**: eligible counts by month; HLP's and BTC's
  monthly returns; each list's correlation with BTC.
- **Variants**:
  - HT lists with a 1% a month copying-cost haircut;
  - HT lists on perp-only P&L over total equity;
  - the operator's four vaults over the same months. These are not tested:
    they were chosen with hindsight.

## What a result would and would not mean

- **HV pass** (discovery and exam): depositing by that rule paid out of
  sample, and a depositor gets the vault's return minus the profit share.
  - It goes to the operator after the forward paper check.
  - That check is at least 60 days under gate 4, which the operator may
    choose to shorten for deposits: they have no execution gap.
- **HT pass**: those accounts' results persisted. Copying them must still
  survive delay and costs. PREREG_top_traders.md's copy rule runs on the
  forward position data for at least 60 days (paper) before any money.
- **Failure**: following that list does not pay, and the collector's
  matching rule is not pursued.

## Amendment 1 (2026-12-15, before any calibration or real run)

The vault histories finish downloading about 15 hours before the account
histories, and the operator asked for the vault verdict as soon as its data
is complete. So the two families are decided separately, each with half of
the error budget:

- **Vaults** (HV1-3):
  - Holm across the three at alpha 0.025.
  - Calibrated on their own 20 null versions (seed 20270702).
  - Allowed only if at most 1 of the 20 produces any vault edge.
- **Traders** (HT1-4):
  - Holm across the four at alpha 0.025.
  - Calibrated on their own 20 null versions (seed 20270703).
  - At most 1 of the 20.

Across all seven, the familywise error stays at or below 0.05
(0.025 + 0.025), and the calibration allowance at or below 2 of 20.
Everything else is unchanged, including the final exam: a positive mean
with a one-sided p < 0.05 for each hypothesis that reaches it.

## Amendment 2 (2026-12-15, after the failed vault calibration, before any real vault run)

This amendment covers the vault family only. The trader family, its test and
its seed are unchanged.

**The failure.**
- The vault calibration (seed 20270702) failed: 5 of 20 null versions
  produced a vault edge, where at most 1 is allowed. At least 14 of the 20
  were Holm-significant (5 edges, 9 "loses").
- No real vault return had been computed. The file is kept as
  results/hl_persistence/null_calibration_vaults_failed.json.

**Why.**
- Only 4 of the 23 discovery months (2025-08 to 2025-11) had the 10 eligible
  vaults a list needs.
- Through 2024, between 0 and 3 user vaults a month held $250k or more and
  were 180 days old: most big vaults were new.
- A 3-month-block bootstrap of 4 numbers has almost no distinct resamples, so
  its p-values were far too small.

**The changes.** The eligibility counts and the null spread below were
computed before this amendment. No real list return was.

1. **Eligibility, per list.** A vault is eligible for a list with lookback L
   at t when:
   - it is not in the HLP family;
   - its value at the last sample at or before t is >= $100,000 (was
     $250,000);
   - it was created at least L days before t, so its trailing return covers
     the whole window. This replaces "created at least 180 days before t"
     for every list.

   $100,000 is the account study's floor, and a deposit of up to $10,000
   stays a small share of such a vault.
2. **Control.** Each list's control (ALL) is its own eligible set.
3. **Months.** A list holds a month only when it has at least 10 eligible
   vaults. It skips the other months, and they are counted.
   - Starting before 2024-01 would add no months: no 2023 month had more than
     1 eligible vault. The calendar is unchanged.
   - Qualifying discovery months: HV1 10, HV2 15, HV3 19 (4 each before).
4. **The test.** An exact sign-flip randomization test replaces the
   bootstrap for the vault lists, in discovery and in the exam.
   - Each month's sign is flipped at random. p is the share of 10,000 draws
     (seed 20270701, +1 correction) whose mean is at least as far from zero
     as the observed one.
   - Discovery is two-sided, with Holm at alpha 0.025 (Amendment 1).
   - The exam needs a positive mean and a one-sided p < 0.05.
   - The test is exact when months are independent and symmetric about zero.
     That holds in the null versions by construction.
5. **Null calibration.**
   - 20 fresh null versions with seed 20270704, not the seed that failed.
   - The shuffle runs across the vaults eligible for any list that month.
   - The real run is allowed only if at most 1 of the 20 produces any vault
     edge.
6. **Unchanged.** The rest of the HV edge stands: both halves, both
   neighbours, beats ALL, and positive without its best month.

**What to expect, stated before the run.**
- **Vault returns are extremely volatile.** Among eligible vault-months, the
  median absolute move is 13% a month, and 21% of them move more than 50%.
  The largest moves are mostly real P&L on leveraged books, not artifacts of
  flows or tiny balances. Capping every move at 50% would still leave a
  single vault-month RMS of 28%.
- **Lists swing 20-27% a month.** That is the spread on 500 skill-free,
  direction-free versions (scratch seed 1, not the calibration seed).
- **Power.** A list would need to average roughly +14% to +19% a month to
  pass. An edge of a few percent a month cannot show in this history.
  "Not established" will mean history cannot tell, not that the rule loses.
- **False alarms.** The full vault decision fired in 0 of 200 of those
  versions.

**Disclosed limits.**
- The sign-flip test treats months as independent. Months that move together
  (a long rally) would make it too generous. The halves and best-month checks
  partly guard against this, and each list's lag-1 autocorrelation is
  reported.
- Whether a vault accepted deposits in the past is not recorded. At $100,000,
  more of the vaults may hold only the leader's money.

**Added to the description** (decides nothing). For each list:
- the months it held;
- its eligible counts;
- the lag-1 autocorrelation;
- the monthly rank correlation between trailing and next-month returns
  across its eligible set.

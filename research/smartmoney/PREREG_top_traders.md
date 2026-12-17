# Pre-registration: following Hyperliquid's top traders and vaults (forward data)

Idea #25 under research/program/PROGRAM.md, the first forward-data idea.
Written 2026-12-15, before collection starts: no position, price or vault
history in the test window exists yet. The cohort rules, the copy
rule, the tests and the decision rule below are frozen. A change is a dated
amendment made before the analysis it affects. The collector that gathers
the data is research/smartmoney/collect.py; the server runs a byte-identical
copy, and every file it writes records that copy's SHA-256.

## Grounding

- 2026-12-15: the operator asked to start collecting Hyperliquid's top
  traders, with four vaults they find interesting, plus a list of our own.
  It follows the review of a "$20k to $1M in six months" trading claim. A
  zero-edge simulation there showed that records like that come from
  leverage and survivorship (1 in 378 zero-edge accounts at 20% daily
  volatility reached 50x in six months; 73% were wiped out). The honest
  version of "do what the winners do" is to fix a selection rule first, then
  watch what the selected accounts do next.
- Hyperliquid is the only large venue where every account's positions are
  public. Its leaderboard (every account's 30-day and all-time P&L, ROI and
  volume) and its vault list are public files that the venue's app loads.
- Priors against: on social-trading platforms, copying leaders increases
  risk-taking more than returns (Apesteguia, Oechssler and Weidenholzer,
  Management Science 2020). Leaderboards select for variance (the review
  above). In our ledger, meme-perp trend is not established (#21-22), the
  listing fade failed its final exam (#34-35), and every intraday rule lost
  after costs. The vault audit of 2026-11-04 (memory: hl-vault-audits) found
  that displayed APR misleads, and that the profitable vaults were HYPE or
  market bets and slow grids. Expectation, stated in advance: the copy rules
  are not established. Vault returns follow their market exposure.
- Design checks made before this file, on 2026-12-15 (pre-sample; no returns
  were computed):
  - The leaderboard (47,835 accounts) and the vault list (9,482) were read
    once.
  - The current positions of the four vaults and of about 60 leaderboard
    accounts were read, to size the lists and filters.
  - Findings:
    - The leaderboard's account value includes spot holdings, while the
      perp account value can be only the margin. One top account showed
      $37.5M against $182k.
    - The 30-day ROI leaders (100-250x) were flat accounts holding spot
      cash.
    - The median monthly volume of $100k+ accounts was 0.3x their value,
      against 41x at the 90th percentile and 551x at the 99th (market
      makers).

## What is collected

Every hour at :40 UTC (clear of the other scheduled jobs):
1. **Positions**: `clearinghouseState` for every tracked account (the
   cohort lists below and the tracked vaults). For each account: the read
   time, the perp account value, the total notional, and every perp position
   (coin, signed size, entry, value, unrealised P&L, leverage, liquidation
   price). Main perp market only; not HIP-3 markets, not spot.
2. **Markets**, read after all the positions: `metaAndAssetCtxs`, which
   gives every perp's mid, mark, oracle, hourly funding, open interest,
   24-hour volume and impact prices.

In the first run of each UTC day (normally 00:40), before the hourly part:
3. **Leaderboard**: `stats-data.hyperliquid.xyz/Mainnet/leaderboard`. Every
   account with account value >= $10,000 is stored: address, account value,
   and P&L, ROI and volume for the day, week, month and all-time windows.
4. **Vault list**: `stats-data.hyperliquid.xyz/Mainnet/vaults`. Every vault
   is stored: address, leader, name, TVL, APR, creation time, relationship
   (the HLP family is "parent"/"child") and the closed flag.
5. **Vault histories**: `vaultDetails` for every tracked vault. It gives the
   account-value and P&L histories for the day, week and all-time windows
   (about 75-minute, 3-hour and weekly samples), plus the APR, the leader's
   share, followers, and whether deposits are open.
6. **The day's cohorts**, computed from (3) and (4) by the rules below and
   written last. The hourly runs poll the latest day's lists.

Pacing and limits:
- The collector makes at most about 240 request-weight units a minute. The
  venue allows 1200 per IP, shared with the live trader and the trend book.
- On a 429 it waits 30 s; three 429s in a row end the run.
- Every run stops asking 20 minutes after it starts, and only one run can
  be active at a time.

Storage:
- Data is written to a directory outside the repository.
- It is never committed, because it holds other accounts' public addresses.

Gaps: a missed hour or day is a gap. The analysis holds positions through
it and counts it.

## The trader cohorts (each day, from that day's leaderboard)

**Eligible** means a leaderboard account that:
- is not a vault (not in that day's vault list);
- has account value >= $100,000;
- has 30-day volume > 0 (active);
- has 30-day volume <= 100 x account value. This excludes market makers and
  high-frequency accounts, whose inventory is not a view.

| list | rule |
|---|---|
| TOP_PNL | the 60 eligible accounts with the highest 30-day P&L |
| TOP_ROI | the 60 with the highest 30-day ROI among eligible accounts with 30-day P&L >= $100,000 (the "small account that multiplied" profile; the floor removes dust and transfer artifacts) |
| TOP_ALLTIME | the 60 with the highest all-time P&L |
| LOSERS | the 60 with the lowest 30-day P&L |
| RANDOM | 60 eligible accounts drawn at random, excluding the four lists above, with the date as the seed (e.g. 20261215). Ordinary serious traders: the control |

Ties are broken by address. In each list, the first 30 accounts form the
cohort; the first 15 and all 60 are its neighbours.

## Vaults

- **OPERATOR_4**: four public vaults the operator named on 2026-12-15. Their
  names, addresses and figures are not part of this public copy.

- **VAULT_TOP5** (our own list):
  - Selected in the collection's first daily run, then in the first daily
    run of each calendar month (UTC).
  - It takes the 5 vaults with the highest trailing 180-day time-weighted
    return, among vaults that are:
    - open and accepting deposits;
    - not in the HLP family;
    - holding TVL >= $250,000;
    - at least 180 days old.
  - The return is chained from the vault's all-time history, one step per
    sample: r = (change in P&L) / (account value at the step's start).
    Deposits and withdrawals move the account value, not the P&L, so they
    do not count as performance. Steps that start below $1,000 are skipped.
  - Equal weight, held until the next selection.
- **HLP**, the protocol's vault, is recorded as a benchmark. It is not a
  hypothesis.
- Tracked every day: OPERATOR_4, HLP, and every vault that passes
  VAULT_TOP5's filters that day (35 on 2026-12-15). Hourly positions are
  read for OPERATOR_4, HLP and the current VAULT_TOP5 (descriptive only).

## The copy rule (CT hypotheses)

At each hourly snapshot t, for a cohort C (that day's first 30):
- **Position**: for account a and perp c, the signed notional is
  n = size x mid(c, t).
- **Equity**: E(a) = max(the leaderboard account value that day, the perp
  account value at t). The leaderboard figure includes spot holdings; the
  perp figure alone can overstate leverage many times.
- **Leverage**: l(a, c) = n / E(a). If an account's gross (the sum of
  |l| over its coins) exceeds 1, its whole vector is scaled down to gross 1.
  Each trader gets an equal slice of capital and at most 1x of it.
- **Weight**: w(c, t) is the mean of l(a, c) over the cohort accounts read
  at t. Accounts that could not be read are left out of the mean. If fewer
  than 20 of the 30 were read, the previous hour's weights are held.
- **Liquidity**: coins with 24-hour volume below $5M at t get weight 0.
- Gross exposure is at most 1 by construction. The fade (CT4) holds -w.
- **Return** from t to t+1:
  - The price change is the mid at t+1 over the mid at t, minus 1, for each
    held coin.
  - **Funding**: w times the hourly funding rate at t. Longs pay a positive
    rate, shorts receive it.
  - **Cost**: |w(t) - w(t-1)| times (4.32 bps taker + slippage).
    - Slippage is the larger of a floor (2 bps for BTC and ETH, 5 bps for
      other coins) and half the venue's impact spread at t.
    - Harsh costs (a check): slippage doubled.
- The mids are read after the positions, so the copy never trades before
  it could have seen them.

## Hypotheses (six)

| ID | rule | series |
|---|---|---|
| CT1 | copy TOP_PNL | hourly net return |
| CT2 | copy TOP_ROI | hourly net return |
| CT3 | copy TOP_ALLTIME | hourly net return |
| CT4 | fade LOSERS (hold the opposite) | hourly net return |
| VT1 | deposit equally in OPERATOR_4 and hold | daily return |
| VT2 | deposit equally in VAULT_TOP5, re-selected monthly | daily return |

**How vault returns are measured.** A vault's daily return is chained from
its day-window samples within the UTC day, by the same step rule as above.
A closed vault returns its deposit, which then earns nothing. The leader
takes 10% of a depositor's profit at withdrawal. Returns are counted
before that share, and the share is a decision condition below.

## Windows

- **Discovery**: from the first complete UTC day of collection to
  2027-06-15.
- **Final exam**: 2027-06-16 to 2027-12-15, the rule unchanged, once.
- Until 2027-06-16, only data-health counts are computed from the collected
  data: runs, gaps, accounts read, 429s and disk use. No return, P&L or
  performance of any cohort or vault is computed from it before then.
- The analysis code is written against synthetic data and refuses the real
  run unless the calibration below passed against this file's SHA-256.

## The test (discovery)

- Statistic: the mean of the series.
- p: a circular block bootstrap of the series centred on zero, two-sided:
  - 24-hour blocks for CT and 5-day blocks for VT;
  - B = 10,000, seed 20270617.
- Holm's correction across the six.

**CT edge**, only with all of:
1. Holm p < 0.05 and a positive mean;
2. positive in both halves of the discovery hours;
3. positive under harsh costs;
4. both neighbours positive (cohorts of 15 and of 60);
5. positive when rebalanced daily (the 00:40 weights held for 24 hours);
6. beats RANDOM: the cohort's copy earns more than RANDOM's copy by the same
   rule. For CT4 the fade must beat the fade of RANDOM. This is the check
   that the result is selection skill, not simply being in the market.

**VT edge**, only with all of:
1. Holm p < 0.05 and a positive mean;
2. positive in both halves;
3. positive after the leader's 10% profit share, per vault over the window;
4. VT1: at least 3 of the 4 vaults positive. VT2: the top 3 and the top 10
   by the same rule also positive.

**Loses** if Holm p < 0.05 with a negative mean. Otherwise **not
established**. An edge goes to the final exam: on 2027-06-16 to
2027-12-15, a positive mean with a one-sided p < 0.05 for the same
direction.

## Null calibration, first (at analysis time, before the real run)

Build 20 direction-free versions of the discovery data (seed 20270616):
- **CT**: each hour's price returns are multiplied by one random sign per
  hour, the same for every coin. Positions, funding and costs are
  unchanged.
- **VT**: each day's vault returns are multiplied by one random sign per
  day, the same for every vault.

The full discovery decision, all six with Holm, runs on each version. The
real run is allowed only if at most 2 of the 20 produce any edge.

## Reported beside the test (descriptive, decides nothing)

- **Per cohort**:
  - average gross and net exposure, and coins held;
  - turnover a day, hours flat, cost and funding drag;
  - how many of the 30 accounts stay in the list from day to day;
  - the correlation of daily returns with the trend book's paper run.
- **Per vault**: return, maximum drawdown, worst day, and BTC beta.
- **Benchmarks**: HLP and holding BTC.
- **Data health**: hours collected, accounts read, 429s, gaps.

## What a result would and would not mean

- **CT edge**: the selected traders' positions carried information that a
  follower could still earn after a delay, costs and funding, and more than
  random large accounts. It would still pass through the final exam, then
  go to the operator as a dated amendment, sized against the minimum order
  ($11).
- **VT edge**: depositing by that rule paid over the window. It does not
  show the leaders are skilled, since market exposure can produce it; the
  BTC beta is reported beside it.
- **Sample size**: six months detects only a large edge. With Holm across
  six tests, the first step needs p < 0.0083. A rule whose true Sharpe
  ratio is 1.5 a year clears that about 1 time in 20; at Sharpe 3, about 1
  in 3. A modest real edge needs years of forward data, or a historical
  reconstruction of the leaderboard from the venue's archive of every fill
  (not available free).

## Execution notes

- 2026-12-15, before the first scheduled run: the collector ran once against
  the live venue (06:13 UTC) to check it end to end.
  - Counts: 47,838 leaderboard rows (none malformed), 9,482 vaults, 36
    tracked vault histories (no failures), 270 accounts read (170 holding
    positions), 235 markets.
  - Load: 1,280 request weight in 5.6 minutes, no 429s, 74 MB peak memory.
  - Disk: about 2.2 MB of daily files and 64 kB an hourly file, about 1.3 GB
    a year.
  - Only shapes, counts, sizes and the rule's VAULT_TOP5 picks were read.
    Two of the five picks are among the operator's four. The files were
    then deleted.
- 2026-12-15 06:40:01 UTC: first scheduled run.
  - Code: the deployed collect.py, sha256 31a602f4..., identical to
    commit 1309dc9.
  - Daily part: 47,838 leaderboard rows (16,179 stored), 9,482 vaults, 36
    vault histories with no failures, and five lists of 60 (262 accounts in
    all).
  - Hourly part: all 270 accounts read, 235 markets.
  - Load: 1,280 request weight in 322 s with no 429s.
  - VAULT_TOP5 for December: five public vaults (names not part of this
    public copy). The order of #2 and #3 moved from the first check run as
    the vaults' live P&L changed.
  - Discovery therefore starts 2026-12-16 00:00 UTC.

## Amendment 1 (2026-12-15, before any forward data was read)

- The operator does not want to wait a year. The idea is now decided on
  history, by PREREG_top_traders_history.md: the venue's own account and
  vault histories from 2023-24, under the program's discovery and
  locked-year final exam.
- The six forward hypotheses (ledger #63-68) are withdrawn before any of
  their data was read. They are not counted.
- The collector keeps running, unchanged, and its data becomes the paper
  stage (gate 4). Any rule that passes the historical exam is run on at
  least 60 days of these forward data, under its own pre-registration,
  before the operator is asked to trade it:
  - for a trader list, this file's copy rule, with delay, costs and
    funding;
  - for a vault list, the deposits.
- VT1 (the operator's four vaults) cannot be tested on history without
  hindsight, because they were chosen for their past. It is not tested.
  Their data stays descriptive.

# Cuan research

A pre-registered research program for systematic crypto trading. Since
October 2026 it has tested 74 hypotheses and found 2 edges, and it records
every result, including the failures.

This repository is the research side of a private trading system: the
backtest engine, every experiment with its pre-registration, the results,
and the ledger. The execution code that trades live is not part of it.

## How an idea is tested

Trying many ideas manufactures false winners: about one in twenty at the 5%
level, each looking exactly like a real one. Since December 2026 every idea
passes the same four gates
([research/program/PROGRAM.md](research/program/PROGRAM.md)):

1. **Written first.**
   - A pre-registration fixes the rules, data, costs, statistic and decision
     before the data is fetched, and is committed before the run.
   - Any change is a dated amendment, made before the real run.
2. **Calibrated.**
   - The test first runs on 20 versions of the data with the effect removed
     (for example, returns shuffled across assets, or signs flipped at
     random).
   - If more than the allowed number produce a false "edge", the test is
     fixed before any real data runs through it.
3. **Discovery, then one final exam.**
   - Ideas are tested on data up to 2025-11-30.
   - The following year is locked: [holdout.py](research/program/holdout.py)
     refuses it until an idea that passed discovery sits it, once, with the
     rule unchanged.
4. **Paper, then money.** A survivor runs forward on paper before it trades.

Studies registered before 2026-12-04, when the locked year was introduced,
used all the data they had; the ledger notes this.

Within each study, Holm's method corrects for testing several hypotheses at
once. Across studies, every hypothesis counts in the ledger: at 74 tests,
about 3.7 false edges are expected from chance alone at the 5% level.

## Results

[research/program/LEDGER.md](research/program/LEDGER.md) lists every
registered hypothesis with its verdict.

- **2 edges, both in one family**
  ([results/trend_daily](research/backtest/results/trend_daily)): a daily
  trend rule on ten large coins (T_all) and on BTC and ETH alone (T_majors).
  - Both were found in November 2026, before the locked year existed, so
    neither sat a final exam.
  - T_all has traded live since November 2026. No forward result counts yet.
  - The ledger records a caveat: the ten coins were chosen in 2026, knowing
    which coins survived. On universes chosen day by day without hindsight,
    the same rule's Sharpe was about 0.44 to 0.50, against 1.15 for the ten.
- **1 discovery pass that failed its exam**
  ([results/listing_fade](research/backtest/results/listing_fade)): fading new
  exchange listings earned +733 bps per entry day in discovery (Holm p
  0.0004) and +87 bps in the locked year (one-sided p 0.38). It was dropped.
- **Everything else: no edge, or a significant loss.** For example:
  - [Market Profile's](research/backtest/results/market_profile) value-area
    "80% rule" and initial-balance fades all lost money;
  - [CME weekend-gap fills](research/backtest/results/cme_gap) lost money;
  - [sweep-and-reclaim](research/backtest/results/sweep_reclaim) at the
    previous day's or week's high or low, or a 1h swing point, won as often
    as a random 2:1 bracket and lost money after costs;
  - [liquidation bands](research/backtest/results/liquidation_bands)
    estimated from price and volume were not established: sweeps of them
    won at the random rate, and price did not move toward the heavier side;
  - [Kronos](research/backtest/results/kronos), a time-series foundation
    model, showed no edge as an entry filter;
  - [cross-sectional momentum](research/backtest/results/xs_momentum) was not
    established;
  - [copying Hyperliquid's top traders and vaults](research/backtest/results/hl_persistence)
    was not established. An exploratory follow-up (which decides nothing)
    found that large accounts' monthly returns tracked the venue's own token,
    and that random large accounts did at least as well as the top lists.

## Layout

| path | what is there |
|---|---|
| [research/program/](research/program/) | the protocol, the ledger, the queue of ideas, the locked-year guard |
| [research/backtest/](research/backtest/) | the engine, costs, statistics and data loaders; `experiments/` (one module per study), `PREREG_*.md` (the pre-registrations) and `results/` (reports and JSON records) |
| [research/smartmoney/](research/smartmoney/) | Hyperliquid leaderboard and vault histories, and their pre-registrations |
| [research/trend/](research/trend/) | the trend book's paper runner and the pre-registration of its forward paper run |
| [research/levels/](research/levels/) | the band definitions the band backtests use, and a read-only venue client |
| [research/kronos/](research/kronos/) | the Kronos study (vendored model code; its own environment) |
| `test_*.py`, [tests/fixtures/](tests/fixtures/) | the test suite: synthetic data, plus a few recorded public price bars |

## What this public copy leaves out

The research record is complete; personal and operational detail is not.

- **Left out:** the code that trades live, the live run's own
  pre-registration, account sizes and live results, the operator's
  hand-labelled trades and hand-drawn reference bands (and the tests built
  on them), server details, and the addresses and names of individual
  third-party accounts and vaults.
- **Dollar figures** in the trend studies are stated per $1,000 of capital.
- **Redactions:** a few pre-registrations were edited to remove such
  detail. The SHA-256 that a result records for its pre-registration refers
  to the unedited original, which is kept privately.

## Running it

With Python 3.13:

```sh
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q      # synthetic data, no network
.venv/bin/python -m mypy .
```

Re-running a study needs its market data (public Binance, Hyperliquid and
FRED data) in `research/backtest/cache/`, which is not committed. Each
pre-registration names its data source.

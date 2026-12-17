"""Idea #23: the pre-FOMC drift in BTC and ETH.

Pre-registered in research/backtest/PREREG_fomc_drift.md; read that first.

    python -m research.backtest.experiments.fomc_drift --calibrate
    python -m research.backtest.experiments.fomc_drift
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import numpy as np

from research.backtest.experiments import market_profile as MP
from research.backtest.experiments import session_intraday as SI
from research.backtest.experiments import trend_exits as X
from research.program import holdout as HO

ROOT = SI.ROOT
RESULTS = ROOT / "results" / "fomc_drift"
PREREG = ROOT / "PREREG_fomc_drift.md"
NY = ZoneInfo("America/New_York")
BAR_MS = SI.BAR_MS
COINS = ("BTC", "ETH")
BASKET = tuple(SI.COINS)
EVENTS = tuple(date.fromisoformat(d) for d in (
    "2020-01-29", "2020-04-29", "2020-06-10", "2020-07-29", "2020-09-16", "2020-11-05", "2020-12-16",
    "2021-01-27", "2021-03-17", "2021-04-28", "2021-06-16", "2021-07-28", "2021-09-22", "2021-11-03",
    "2021-12-15", "2022-01-26", "2022-03-16", "2022-05-04", "2022-06-15", "2022-07-27", "2022-09-21",
    "2022-11-02", "2022-12-14", "2023-02-01", "2023-03-22", "2023-05-03", "2023-06-14", "2023-07-26",
    "2023-09-20", "2023-11-01", "2023-12-13", "2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12",
    "2024-07-31", "2024-09-18", "2024-11-07", "2024-12-18", "2025-01-29", "2025-03-19", "2025-05-07",
    "2025-06-18", "2025-07-30", "2025-09-17", "2025-10-29"))
LOCKED_EVENTS = tuple(date.fromisoformat(d) for d in (
    "2025-12-10", "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29", "2026-09-16",
    "2026-10-28"))
OFF_CALENDAR = tuple(date.fromisoformat(d) for d in ("2020-03-03", "2020-03-15", "2020-03-18"))
FIRST_DAY, LAST_DAY = date(2020, 1, 2), date(2025, 11, 30)
FEE_BPS, SLIP_BPS, HARSH_SLIP_BPS, FUND_BPS_DAY = 4.32, 2.0, 4.0, 3.0
# window: (start day offset, start hour, start minute), always ending at the close of 13:55 on the day
WINDOWS: Dict[str, Tuple[int, int, int]] = {"24h": (-1, 14, 0), "12h": (0, 2, 0), "48h": (-2, 14, 0)}
SEED = 20270901
NULL_SEED = 20270902
B = 10_000
CAL_B = 2_000
NULLS = 20
ALPHA = 0.05


def cost_bps(window: str, harsh: bool = False) -> float:
    """Taker fee and slippage on both sides, plus long funding prorated by the
    window's length."""
    hours = {"24h": 24.0, "12h": 12.0, "48h": 48.0, "post": 24.0}[window]
    return 2 * (FEE_BPS + (HARSH_SLIP_BPS if harsh else SLIP_BPS)) + FUND_BPS_DAY * hours / 24.0


# ------------------------------------------------------------------ data --
def ny_ms(d: date, hh: int, mm: int) -> int:
    return int(datetime(d.year, d.month, d.day, hh, mm, tzinfo=NY).timestamp() * 1000)


def window_return(a: np.ndarray, start_ms: int, last_bar_ms: int) -> float:
    """Open of the bar at start_ms to the close of the bar at last_bar_ms;
    NaN unless every bar between is present."""
    t = a[:, 0].astype(np.int64)
    i, j = int(np.searchsorted(t, start_ms)), int(np.searchsorted(t, last_bar_ms))
    if j >= len(t) or i >= len(t) or t[i] != start_ms or t[j] != last_bar_ms:
        return float("nan")
    if j - i != (last_bar_ms - start_ms) // BAR_MS:
        return float("nan")
    return float(a[j, 4] / a[i, 1] - 1.0)


def window_bounds(d: date, window: str) -> Tuple[int, int]:
    if window == "post":
        return ny_ms(d, 14, 0), ny_ms(d + timedelta(days=1), 13, 55)
    off, hh, mm = WINDOWS[window]
    return ny_ms(d + timedelta(days=off), hh, mm), ny_ms(d, 13, 55)


def days_between(first: date = FIRST_DAY, last: date = LAST_DAY) -> List[date]:
    return [first + timedelta(days=k) for k in range((last - first).days + 1)]


def returns_table(bars: Dict[str, np.ndarray], days: Sequence[date], window: str) -> Dict[str, np.ndarray]:
    """coin -> gross window return ending on each day (NaN when incomplete)."""
    out = {}
    for c, a in bars.items():
        out[c] = np.asarray([window_return(a, *window_bounds(d, window)) for d in days])
    return out


def load_bars(coins: Sequence[str]) -> Dict[str, np.ndarray]:
    bars = MP.cut(SI.load(SI.ARCHIVE, coins))
    HO.check_discovery(np.concatenate([a[:, 0] for a in bars.values()]).astype(np.int64))
    return bars


def ordinary_days(days: Sequence[date], events: Sequence[date], exclude: Sequence[date] = ()) -> np.ndarray:
    """Mask of days whose window may serve as an ordinary one: not an event,
    not the day after one, not off-calendar, and not in `exclude` (or the day
    after it)."""
    gone = [*events, *exclude]
    bad = set(gone) | {e + timedelta(days=1) for e in gone} | set(OFF_CALENDAR)
    return np.asarray([d not in bad for d in days], dtype=bool)


# ------------------------------------------------------------------ test --
def event_net(r: Dict[str, np.ndarray], idx: np.ndarray, window: str, harsh: bool = False,
              coins: Sequence[str] = COINS) -> np.ndarray:
    """Per day in idx: the mean gross over the coins with a complete window,
    minus the costs; NaN when no coin is complete."""
    g = np.vstack([r[c][idx] for c in coins])
    ok = np.isfinite(g)
    cnt = ok.sum(axis=0)
    m = np.where(cnt > 0, np.where(ok, g, 0.0).sum(axis=0) / np.maximum(cnt, 1), np.nan)
    return m - cost_bps(window, harsh) / 1e4


def mc_draws(obs_days: Sequence[date], pool_nets: np.ndarray, pool_days: Sequence[date],
             B_: int, seed: int) -> np.ndarray:
    """B_ means: each draws, for every event, one ordinary day of its weekday."""
    rng = np.random.default_rng(seed)
    by_wd: Dict[int, np.ndarray] = {}
    wd = np.asarray([d.weekday() for d in pool_days])
    ok = np.isfinite(pool_nets)
    for w in set(d.weekday() for d in obs_days):
        by_wd[w] = pool_nets[(wd == w) & ok]
    tot = np.zeros(B_)
    for d in obs_days:
        g = by_wd[d.weekday()]
        tot += g[rng.integers(0, len(g), B_)]
    return tot / len(obs_days)


def mc_p(obs: float, draws: np.ndarray) -> float:
    c = float(draws.mean())
    return (1 + int((np.abs(draws - c) >= abs(obs - c)).sum())) / (len(draws) + 1)


def decide(tables: Dict[str, Dict[str, np.ndarray]], days: Sequence[date], events: Sequence[date],
           B_: int = B, seed: int = SEED, exclude: Sequence[date] = ()) -> Dict[str, Any]:
    """The registered test and decision for FD1 on the given events; days in
    `exclude` never serve as ordinary windows."""
    pos = {d: k for k, d in enumerate(days)}
    ev_idx = np.asarray([pos[e] for e in events], dtype=np.int64)
    net = event_net(tables["24h"], ev_idx, "24h")
    keep = np.isfinite(net)
    ev = [e for e, k in zip(events, keep) if k]
    ev_idx, net = ev_idx[keep], net[keep]
    pool = ordinary_days(days, events, exclude)
    pool_idx = np.flatnonzero(pool)
    pool_nets = event_net(tables["24h"], pool_idx, "24h")
    draws = mc_draws(ev, pool_nets, [days[int(i)] for i in pool_idx], B_, seed)
    obs = float(net.mean())
    c = float(draws.mean())
    p = mc_p(obs, draws)
    half = len(net) // 2
    yrs = np.asarray([e.year for e in ev])
    by_year = {int(y): float(net[yrs == y].mean()) for y in sorted(set(yrs.tolist()))}
    best = max(by_year, key=lambda y: by_year[y])
    single = {cn: _mean(event_net(tables["24h"], ev_idx, "24h", coins=(cn,))) for cn in COINS}
    harsh = _mean(event_net(tables["24h"], ev_idx, "24h", harsh=True))
    nb = {w: _mean(event_net(tables[w], ev_idx, w)) for w in ("12h", "48h")}
    checks = {"p_below_0.05_above_ordinary_and_zero": bool(p < ALPHA and obs > c and obs > 0),
              "positive_in_both_halves": bool(net[:half].mean() > 0 and net[half:].mean() > 0),
              "positive_for_btc_and_eth_alone": all(v > 0 for v in single.values()),
              "positive_under_harsh_costs": harsh > 0,
              "both_neighbour_windows_positive": all(v > 0 for v in nb.values()),
              "positive_without_best_year": bool(net[yrs != best].mean() > 0)}
    verdict = ("edge" if all(checks.values()) else
               "drifts down" if p < ALPHA and obs < c else "not established")
    return {"events": len(ev), "dropped": int((~keep).sum()), "mean_net_bps": obs * 1e4,
            "ordinary_mean_bps": c * 1e4, "ordinary_range_bps": [float(x) * 1e4 for x in np.percentile(draws, [2.5, 97.5])],
            "p": p, "halves_bps": [float(net[:half].mean()) * 1e4, float(net[half:].mean()) * 1e4],
            "single_coin_bps": {k: v * 1e4 for k, v in single.items()}, "harsh_bps": harsh * 1e4,
            "neighbours_bps": {k: v * 1e4 for k, v in nb.items()}, "by_year_bps": {k: v * 1e4 for k, v in by_year.items()},
            "best_year": best, "without_best_year_bps": float(net[yrs != best].mean()) * 1e4,
            "checks": checks, "verdict": verdict,
            "event_nets_bps": {e.isoformat(): float(x) * 1e4 for e, x in zip(ev, net)}}


def _mean(x: np.ndarray) -> float:
    ok = np.isfinite(x)
    return float(x[ok].mean()) if ok.any() else float("nan")


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def build_tables(bars: Dict[str, np.ndarray], days: Sequence[date]) -> Dict[str, Dict[str, np.ndarray]]:
    return {w: returns_table(bars, days, w) for w in ("24h", "12h", "48h")}


def calibrate(n: int = NULLS) -> Dict[str, Any]:
    days = days_between()
    tables = build_tables(load_bars(COINS), days)
    pool = ordinary_days(days, EVENTS)
    rng = np.random.default_rng(NULL_SEED)
    runs = []
    for k in range(n):
        pseudo = []
        for e in EVENTS:
            cands = [d for d, ok in zip(days, pool) if ok and d.weekday() == e.weekday() and d not in pseudo]
            pseudo.append(cands[int(rng.integers(0, len(cands)))])
        pseudo.sort()
        dec = decide(tables, days, pseudo, B_=CAL_B, seed=SEED + 100 + k, exclude=EVENTS)
        runs.append({"dataset": k, "verdict": dec["verdict"], "p": dec["p"],
                     "mean_net_bps": dec["mean_net_bps"], "ordinary_mean_bps": dec["ordinary_mean_bps"]})
        print(f"pseudo set {k}: {dec['verdict']} mean {dec['mean_net_bps']:+.1f} bps "
              f"(ordinary {dec['ordinary_mean_bps']:+.1f}) p {dec['p']:.3f}", flush=True)
    fired = sum(r["verdict"] == "edge" for r in runs)
    return {"datasets": n, "fired": int(fired),
            "fired_down": int(sum(r["verdict"] == "drifts down" for r in runs)),
            "passed": bool(fired <= 2), "runs": runs, "prereg_sha256": prereg_sha()}


def describe(days: Sequence[date]) -> Dict[str, Any]:
    pos = {d: k for k, d in enumerate(days)}
    ev_idx = np.asarray([pos[e] for e in EVENTS], dtype=np.int64)
    bars = load_bars(BASKET)
    r24 = returns_table({c: bars[c] for c in COINS}, days, "24h")
    post = returns_table({c: bars[c] for c in COINS}, days, "post")
    basket = returns_table(bars, days, "24h")
    pool = np.flatnonzero(ordinary_days(days, EVENTS))
    per_event = {e.isoformat(): {c: float(r24[c][k]) * 1e4 for c in COINS} for e, k in zip(EVENTS, ev_idx)}
    post_net = event_net(post, ev_idx, "post")
    basket_net = event_net(basket, ev_idx, "24h", coins=BASKET)
    ord_net = event_net(r24, pool, "24h")
    return {"per_event_gross_bps": per_event,
            "post_window_mean_gross_bps": (_mean(post_net) + cost_bps("post") / 1e4) * 1e4,
            "post_window_mean_net_bps": _mean(post_net) * 1e4,
            "basket_pre_window_mean_net_bps": _mean(basket_net) * 1e4,
            "ordinary_windows": {"count": int(np.isfinite(ord_net).sum()),
                                 "mean_net_bps": _mean(ord_net) * 1e4,
                                 "sd_bps": float(np.std(ord_net[np.isfinite(ord_net)], ddof=1)) * 1e4}}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_fomc_drift.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    days = days_between()
    tables = build_tables(load_bars(COINS), days)
    return {"prereg_sha256": prereg_sha(),
            "calibration": {k: cal[k] for k in ("datasets", "fired", "fired_down", "passed")},
            "FD1": decide(tables, days, EVENTS), "describe": describe(days)}


# ---------------------------------------------------------------- report --
def render(res: Dict[str, Any]) -> str:
    c, v, d = res["calibration"], res["FD1"], res["describe"]
    f = X._f
    L_ = ["# The pre-FOMC drift in BTC and ETH -- results", "",
          "Generated by `research/backtest/experiments/fomc_drift.py`. Pre-registration: "
          f"`PREREG_fomc_drift.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Idea #23; {v['events']} "
          f"scheduled statements 2020-01 to 2025-10 ({v['dropped']} dropped); the locked year untouched.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} pseudo-event sets (random ordinary days, same weekdays): {c['fired']} produced an "
          f"'edge' (pass needs <= 2), {c['fired_down']} a 'drifts down'. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test (FD1: long BTC/ETH for the 24 hours before the statement)", "",
          "| statistic | value |", "|---|---|",
          f"| mean net per event | {f(v['mean_net_bps'], 1)} bps |",
          f"| ordinary 24h windows, same weekdays (Monte Carlo mean) | {f(v['ordinary_mean_bps'], 1)} bps |",
          f"| where 95% of ordinary draws land | {f(v['ordinary_range_bps'][0], 1)} to {f(v['ordinary_range_bps'][1], 1)} bps |",
          f"| p (two-sided, Monte Carlo) | {v['p']:.4f} |",
          f"| halves | {f(v['halves_bps'][0], 1)}, {f(v['halves_bps'][1], 1)} bps |",
          f"| BTC alone / ETH alone | {f(v['single_coin_bps']['BTC'], 1)} / {f(v['single_coin_bps']['ETH'], 1)} bps |",
          f"| harsh costs | {f(v['harsh_bps'], 1)} bps |",
          f"| neighbour windows 12h / 48h | {f(v['neighbours_bps']['12h'], 1)} / {f(v['neighbours_bps']['48h'], 1)} bps |",
          f"| without the best year ({v['best_year']}) | {f(v['without_best_year_bps'], 1)} bps |",
          f"| **verdict** | **{v['verdict']}** |", "",
          "## Descriptive", "",
          "| year | mean net per event, bps |", "|---|---|"]
    for y, x in v["by_year_bps"].items():
        L_.append(f"| {y} | {f(x, 1)} |")
    o = d["ordinary_windows"]
    L_ += ["", f"- Ordinary 24h windows (all weekdays, net): {o['count']} windows, mean {f(o['mean_net_bps'], 1)} bps, "
           f"sd {o['sd_bps']:.0f} bps.",
           f"- After the statement (14:00 to 14:00 the next day), BTC/ETH: mean gross "
           f"{f(d['post_window_mean_gross_bps'], 1)} bps, net of a long {f(d['post_window_mean_net_bps'], 1)} bps.",
           f"- The ten-coin basket over the pre-FOMC window: mean net {f(d['basket_pre_window_mean_net_bps'], 1)} bps.",
           "", "| statement day | BTC gross bps | ETH gross bps |", "|---|---|---|"]
    for e, r in d["per_event_gross_bps"].items():
        L_.append(f"| {e} | {f(r['BTC'], 0)} | {f(r['ETH'], 0)} |")
    L_.append("")
    return "\n".join(L_)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired", "fired_down", "passed")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

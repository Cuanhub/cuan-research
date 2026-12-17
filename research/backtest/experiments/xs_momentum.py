"""Cross-sectional momentum on Binance perps (PREREG_xs_momentum.md): each
Sunday, long the top fifth and short the bottom fifth of the point-in-time
top-50 universe by L-day return. Discovery days only.

    python -m research.backtest.experiments.xs_momentum --calibrate
    python -m research.backtest.experiments.xs_momentum
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.backtest.experiments.trend_volman import holm

ROOT = T.ROOT
RESULTS = ROOT / "results" / "xs_momentum"
PREREG = ROOT / "PREREG_xs_momentum.md"
UNIVERSE_N = 50
NEIGHBOUR_N = (30, 100)
HYP = {"XS1": 28, "XS2": 7}
NEIGHBOUR_L = {"XS1": (14, 56), "XS2": (3, 14)}
SEED = 20261212
NULL_SEED = 20261213
NULLS = 20
ALPHA = 0.05
SUNDAY = 6


def sundays(times: np.ndarray) -> np.ndarray:
    return np.asarray([dt.datetime.fromtimestamp(int(t) / 1000, dt.timezone.utc).weekday() == SUNDAY
                       for t in times])


def weights(C: np.ndarray, mask: np.ndarray, lookback: int, rebalance: np.ndarray) -> np.ndarray:
    """[day x coin] targets: set on rebalance days, held, zeroed on a day the
    contract has no next bar (or before the first rebalance)."""
    D, N = C.shape
    alive = np.isfinite(C).copy()
    alive[:-1] &= np.isfinite(C[1:])
    alive[-1] = False
    W = np.zeros((D, N))
    cur = np.zeros(N)
    with np.errstate(invalid="ignore", divide="ignore"):
        for t in range(D):
            if rebalance[t] and t >= lookback:
                r = C[t] / C[t - lookback] - 1.0
                ok = mask[t] & np.isfinite(r)
                idx = np.where(ok)[0]
                k = len(idx) // 5
                cur = np.zeros(N)
                if k >= 1:
                    order = idx[np.argsort(r[idx], kind="stable")]
                    cur[order[-k:]] = 0.5 / k
                    cur[order[:k]] = -0.5 / k
            W[t] = np.where(alive[t], cur, 0.0)
    return W


def boot_sharpe(x: np.ndarray, B: int = WD.BOOT_B, block: int = WD.BLOCK, seed: int = SEED
                ) -> Dict[str, Any]:
    """Two-sided p for Sharpe = 0: circular block bootstrap centred on the
    observed Sharpe."""
    obs = T.sharpe(x)
    n = len(x)
    rng = np.random.default_rng(seed)
    nb = math.ceil(n / block)
    step = np.arange(block)
    d = np.empty(B)
    for i in range(B):
        idx = ((rng.integers(0, n, nb)[:, None] + step[None, :]) % n).ravel()[:n]
        d[i] = T.sharpe(x[idx])
    p = (1 + int((np.abs(d - obs) >= abs(obs)).sum())) / (B + 1)
    lo, hi = np.percentile(d, [2.5, 97.5])
    return {"sharpe": float(obs), "p": float(p), "ci": [float(lo), float(hi)]}


def pnl_rows(times: np.ndarray, W: np.ndarray) -> np.ndarray:
    rows = T.window(times, WD.START, WD.HO.DISCOVERY_END)
    held = np.abs(W[rows]).sum(axis=1) > 0
    rows = rows[int(np.argmax(held)):]
    WD.HO.check_discovery(times[rows] + WD.DAY_MS)
    return rows


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           times: np.ndarray, names: Sequence[str], seed: int, B: int = WD.BOOT_B
           ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    reb = sundays(times)
    masks = {n: WD.universe(C, QV, n) for n in (UNIVERSE_N, *NEIGHBOUR_N)}
    tests: Dict[str, Dict[str, Any]] = {}
    ctx: Dict[str, Any] = {"nets": {}, "runs": {}, "rows": {}}
    for h, lb in HYP.items():
        W = weights(C, masks[UNIVERSE_N], lb, reb)
        rows = pnl_rows(times, W)
        run = WD.book(O, H, L, C, W, rows)
        net = run["net"][0]
        ctx["nets"][h], ctx["runs"][h], ctx["rows"][h] = net, run, rows
        t = boot_sharpe(net, B=B, seed=seed + lb)
        half = len(rows) // 2
        halves = [T.sharpe(net[:half]), T.sharpe(net[half:])]
        hnet = WD.book(O, H, L, C, W, rows, harsh=True)["net"][0]
        ctx["nets"][f"{h}_harsh"] = hnet
        nb: Dict[str, float] = {}
        for lb2 in NEIGHBOUR_L[h]:
            x = WD.book(O, H, L, C, weights(C, masks[UNIVERSE_N], lb2, reb), rows)["net"][0]
            nb[f"L{lb2}"] = T.sharpe(x)
        for n in NEIGHBOUR_N:
            x = WD.book(O, H, L, C, weights(C, masks[n], lb, reb), rows)["net"][0]
            nb[f"N{n}"] = T.sharpe(x)
        coin_pnl = coin_contrib(O, H, L, C, W, rows)
        best = int(np.argmax(coin_pnl))
        m2 = masks[UNIVERSE_N].copy()
        m2[:, best] = False
        lbo = WD.book(O, H, L, C, weights(C, m2, lb, reb), rows)["net"][0]
        tests[h] = {**t, "halves": [float(x) for x in halves], "harsh": T.sharpe(hnet),
                    "neighbours": nb, "best_coin": names[best],
                    "best_coin_pnl_pct": float(coin_pnl[best] * 100),
                    "leave_best_out": T.sharpe(lbo)}
    hp = holm({k: v["p"] for k, v in tests.items()})
    for k, v in tests.items():
        v["p_holm"] = hp[k]
        checks = {"holm_p_below_0.05_and_positive": hp[k] < ALPHA and v["sharpe"] > 0,
                  "positive_in_both_halves": all(x > 0 for x in v["halves"]),
                  "positive_under_harsh_fills": v["harsh"] > 0,
                  "all_neighbours_positive": all(x > 0 for x in v["neighbours"].values()),
                  "positive_without_best_coin": v["leave_best_out"] > 0}
        v["checks"] = checks
        v["verdict"] = ("edge" if all(checks.values()) else
                        "loses" if hp[k] < ALPHA and v["sharpe"] < 0 else "not established")
    return tests, ctx


def coin_contrib(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, W: np.ndarray,
                 rows: np.ndarray) -> np.ndarray:
    """Each contract's gross P&L share: the book run on that contract's
    targets alone, so the stop and band act as in the whole book."""
    held = np.where(np.abs(W[rows]).sum(axis=0) > 0)[0]
    out = np.zeros(W.shape[1])
    if len(held) == 0:
        return out
    one = lambda A: np.ascontiguousarray(A[:, held].T[:, :, None])   # noqa: E731  [K x day x 1]
    g = X.run(X.BASE, rows, one(O), one(H), one(L), one(C), one(W))["gross"].sum(axis=1)
    out[held] = g
    return out


# -------------------------------------------------------------- the test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(archive: Path = WD.ARCHIVE, n: int = NULLS, seed: int = NULL_SEED,
              B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = WD.load(archive)
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        On, Hn, Ln, Cn = X.null_ohlc(O, H, L, C, rng)
        tests, _ = decide(On, Hn, Ln, Cn, QV, times, names, SEED + 100 + k, B=B)
        runs.append({"dataset": k, **{h: {"verdict": v["verdict"], "sharpe": v["sharpe"],
                                          "p_holm": v["p_holm"]} for h, v in tests.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['sharpe']:+.3f} p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in HYP) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_loses": int(sum(any(r[h]["verdict"] == "loses" for h in HYP) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_mean_sharpe": {h: float(np.mean([r[h]["sharpe"] for r in runs])) for h in HYP},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run(archive: Path = WD.ARCHIVE) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_xs_momentum.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = WD.load(archive)
    tests, ctx = decide(O, H, L, C, QV, times, names, SEED)
    feats = T.features(C)
    trend = {"TEN": WD.targets(feats, WD.fixed(C, names, WD.TEN)),
             "WIDE": WD.targets(feats, WD.universe(C, QV, WD.TOP_N))}
    books: Dict[str, Any] = {}
    mix: Dict[str, Any] = {}
    by_year: Dict[int, Dict[str, float]] = {}
    for h in HYP:
        rows, net, run = ctx["rows"][h], ctx["nets"][h], ctx["runs"][h]
        yrs = len(rows) / 365.0
        books[h] = {**X.describe(net), "long_leg_pct_yr": float(run["long"][0].sum() / yrs * 100),
                    "short_leg_pct_yr": float(run["short"][0].sum() / yrs * 100),
                    "cost_pct_yr": float(run["cost"][0].sum() / yrs * 100),
                    "funding_pct_yr": float(run["funding"][0].sum() / yrs * 100),
                    "stops_per_yr": float(run["events"]["daily_stops"][0] / yrs)}
        books[f"{h}_harsh"] = X.describe(ctx["nets"][f"{h}_harsh"])
        for k, W in trend.items():
            tn = WD.book(O, H, L, C, W, rows)["net"][0]
            mix[f"{h}+{k}"] = {"correlation": float(np.corrcoef(net, tn)[0, 1]),
                               "trend_sharpe": T.sharpe(tn), "mix_sharpe": T.sharpe(0.5 * net + 0.5 * tn)}
        years = np.asarray([int(T.iso(int(times[r]) + WD.DAY_MS)[:4]) for r in rows])
        for y in sorted(set(years)):
            by_year.setdefault(int(y), {})[h] = float(net[years == y].sum() * 100)
    rows = ctx["rows"]["XS1"]
    return {"prereg_sha256": prereg_sha(),
            "first_pnl_day": T.iso(int(times[rows[0]]) + WD.DAY_MS),
            "last_pnl_day": T.iso(int(times[rows[-1]]) + WD.DAY_MS), "days": int(len(rows)),
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                                "mechanical_mean_sharpe")},
            "tests": tests, "books": books, "mix": mix, "by_year_pnl_pct": by_year}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Cross-sectional momentum -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/xs_momentum.py`. Pre-registration: "
          f"`PREREG_xs_momentum.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_edge']} produced an 'edge' (pass needs <= 2), "
          f"{c['fired_loses']} a 'loses'. Mean Sharpe on the nulls: " +
          ", ".join(f"{k} {f(v, 3)}" for k, v in c["mechanical_mean_sharpe"].items()) +
          f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests: Sharpe of each book", "",
          "| | Sharpe | 95% CI | p (Holm) | halves | harsh | neighbours | without best coin | verdict |",
          "|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["tests"].items():
        nb = ", ".join(f"{n} {f(x, 2)}" for n, x in v["neighbours"].items())
        L_.append(f"| {k} | {f(v['sharpe'], 3)} | {f(v['ci'][0], 2)} to {f(v['ci'][1], 2)} "
                  f"| {v['p_holm']:.4f} | {f(v['halves'][0], 2)}, {f(v['halves'][1], 2)} "
                  f"| {f(v['harsh'], 2)} | {nb} | {f(v['leave_best_out'], 2)} ({v['best_coin']}) "
                  f"| **{v['verdict']}** |")
    L_ += ["", "## Every book (descriptive)", "",
           "| book | return %/yr | vol % | Sharpe | worst drawdown % |", "|---|---|---|---|---|"]
    for k, r in res["books"].items():
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} "
                  f"| {f(r['sharpe'])} | {f(r['max_drawdown_pct'], 1)} |")
    L_ += ["", "| book | long leg %/yr | short leg %/yr | cost %/yr | funding %/yr | stops/yr |",
           "|---|---|---|---|---|---|"]
    for k in HYP:
        r = res["books"][k]
        L_.append(f"| {k} | {f(r['long_leg_pct_yr'], 1)} | {f(r['short_leg_pct_yr'], 1)} "
                  f"| {f(r['cost_pct_yr'], 1)} | {f(r['funding_pct_yr'], 1)} | {r['stops_per_yr']:.1f} |")
    L_ += ["", "| with the trend book | correlation | trend Sharpe | 50/50 mix Sharpe |", "|---|---|---|---|"]
    for k, m in res["mix"].items():
        L_.append(f"| {k} | {f(m['correlation'])} | {f(m['trend_sharpe'])} | {f(m['mix_sharpe'])} |")
    L_ += ["", "| year | " + " | ".join(f"{k} %" for k in HYP) + " |", "|---|" + "---|" * len(HYP)]
    for y, row in res["by_year_pnl_pct"].items():
        L_.append(f"| {y} | " + " | ".join(f(row.get(k, 0.0), 1) for k in HYP) + " |")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                              "mechanical_mean_sharpe")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

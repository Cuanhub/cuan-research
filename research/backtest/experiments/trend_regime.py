"""Regime filters on the trend book (PREREG_trend_regime.md): RF1 keeps
only positions agreeing with BTC's 200-day trend; RF2 stands aside when
BTC's 30-day efficiency ratio is below its expanding median. Each against
the unfiltered live rule, discovery days only.

    python -m research.backtest.experiments.trend_regime --calibrate
    python -m research.backtest.experiments.trend_regime
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.backtest.experiments.trend_volman import holm

ROOT = T.ROOT
RESULTS = ROOT / "results" / "trend_regime"
PREREG = ROOT / "PREREG_trend_regime.md"
SMA = 200
SMA_NEIGHBOURS = (150, 250)
ER = 30
ER_NEIGHBOURS = (20, 60)
ER_MIN_HISTORY = 90
SEED = 20261218
NULL_SEED = 20261219
NULLS = 20
ALPHA = 0.05


def regime(btc: np.ndarray, n: int) -> np.ndarray:
    """+1 above the n-day simple average of closes ending at t, -1 below,
    0 before n closes exist (or exactly on it)."""
    import pandas as pd
    sma = pd.Series(btc).rolling(n, min_periods=n).mean().to_numpy()
    with np.errstate(invalid="ignore"):
        return np.where(np.isfinite(sma), np.sign(btc - sma), 0.0)


def direction_mult(W: np.ndarray, reg: np.ndarray) -> np.ndarray:
    """1 where a target agrees with the regime (or there is no regime), 0
    where it fights it."""
    fights = (reg[:, None] != 0) & (np.sign(W) == -reg[:, None])
    return np.where(fights, 0.0, 1.0)


def efficiency(btc: np.ndarray, n: int) -> np.ndarray:
    er = np.full(len(btc), np.nan)
    step = np.abs(np.diff(btc, prepend=np.nan))
    for t in range(n, len(btc)):
        path = step[t - n + 1:t + 1].sum()
        if np.isfinite(path) and path > 0:
            er[t] = abs(btc[t] - btc[t - n]) / path
    return er


def chop_mult(btc: np.ndarray, n: int, min_history: int = ER_MIN_HISTORY) -> np.ndarray:
    """1 on a day to trade, 0 on a choppy day: ER_t below the median of every
    earlier ER; 1 until min_history earlier values exist."""
    er = efficiency(btc, n)
    out = np.ones(len(btc))
    for t in range(len(btc)):
        earlier = er[:t][np.isfinite(er[:t])]
        if len(earlier) >= min_history and np.isfinite(er[t]) and er[t] < np.median(earlier):
            out[t] = 0.0
    return out


def filtered(W: np.ndarray, C: np.ndarray, names: Sequence[str], kind: str,
             n: Optional[int] = None) -> np.ndarray:
    btc = C[:, list(names).index("BTC")]
    if kind == "RF1":
        return W * direction_mult(W, regime(btc, n or SMA))
    return W * chop_mult(btc, n or ER)[:, None]


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           times: np.ndarray, names: Sequence[str], seed: int, B: int = WD.BOOT_B
           ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    feats = T.features(C)
    W = WD.targets(feats, WD.fixed(C, names, WD.TEN))
    Ww = WD.targets(feats, WD.universe(C, QV, WD.TOP_N))
    rows = WD.discovery_days(times, W, W)
    rows_w = WD.discovery_days(times, Ww, Ww)
    run = lambda w, r=rows, harsh=False: WD.book(O, H, L, C, w, r, harsh=harsh)["net"][0]  # noqa: E731
    base, base_h, base_w = run(W), run(W, harsh=True), run(Ww, rows_w)
    nets: Dict[str, np.ndarray] = {"BASE": base}
    tests: Dict[str, Dict[str, Any]] = {}
    neigh = {"RF1": SMA_NEIGHBOURS, "RF2": ER_NEIGHBOURS}
    for k in ("RF1", "RF2"):
        Wf = filtered(W, C, names, k)
        x = run(Wf)
        nets[k] = x
        t = WD.sharpe_diff(x, base, B=B, seed=seed + (1 if k == "RF1" else 2))
        half = len(rows) // 2
        nb = {f"n{n}": T.sharpe(run(filtered(W, C, names, k, n))) - T.sharpe(base) for n in neigh[k]}
        tests[k] = {**t,
                    "halves": [T.sharpe(x[:half]) - T.sharpe(base[:half]),
                               T.sharpe(x[half:]) - T.sharpe(base[half:])],
                    "harsh": T.sharpe(run(Wf, harsh=True)) - T.sharpe(base_h),
                    "neighbours": nb,
                    "wide": T.sharpe(run(filtered(Ww, C, names, k), rows_w)) - T.sharpe(base_w),
                    "mean": float(x.mean()),
                    "gross_removed": float(1 - np.abs(Wf[rows]).sum() / max(np.abs(W[rows]).sum(), 1e-12)),
                    "days_filtering": float((np.abs(Wf[rows] - W[rows]).sum(axis=1) > 0).mean())}
    hp = holm({k: v["p"] for k, v in tests.items()})
    for k, v in tests.items():
        v["p_holm"] = hp[k]
        checks = {"holm_p_below_0.05_and_positive": hp[k] < ALPHA and v["diff"] > 0,
                  "positive_in_both_halves": all(x > 0 for x in v["halves"]),
                  "positive_under_harsh_fills": v["harsh"] > 0,
                  "both_neighbours_positive": all(x > 0 for x in v["neighbours"].values()),
                  "positive_on_point_in_time_top25": v["wide"] > 0,
                  "filtered_mean_positive": v["mean"] > 0}
        v["checks"] = checks
        v["verdict"] = ("better" if all(checks.values()) else
                        "worse" if hp[k] < ALPHA and v["diff"] < 0 else "not established")
    return tests, {"rows": rows, "nets": nets}


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, seed: int = NULL_SEED, B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = WD.load()
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        On, Hn, Ln, Cn = X.null_ohlc(O, H, L, C, rng)
        tests, _ = decide(On, Hn, Ln, Cn, QV, times, names, SEED + 100 + k, B=B)
        runs.append({"dataset": k, **{h: {"verdict": v["verdict"], "diff": v["diff"],
                                          "p_holm": v["p_holm"]} for h, v in tests.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['diff']:+.3f} p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "better" for h in ("RF1", "RF2")) for r in runs)
    return {"datasets": n, "fired_better": int(fired),
            "fired_worse": int(sum(any(r[h]["verdict"] == "worse" for h in ("RF1", "RF2")) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_mean_diff": {h: float(np.mean([r[h]["diff"] for r in runs])) for h in ("RF1", "RF2")},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_trend_regime.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = WD.load()
    tests, ctx = decide(O, H, L, C, QV, times, names, SEED)
    rows, nets = ctx["rows"], ctx["nets"]
    years = np.asarray([int(T.iso(int(times[r]) + WD.DAY_MS)[:4]) for r in rows])
    return {"prereg_sha256": prereg_sha(),
            "first_pnl_day": T.iso(int(times[rows[0]]) + WD.DAY_MS),
            "last_pnl_day": T.iso(int(times[rows[-1]]) + WD.DAY_MS), "days": int(len(rows)),
            "calibration": {k: cal[k] for k in ("datasets", "fired_better", "fired_worse", "passed",
                                                "mechanical_mean_diff")},
            "tests": tests, "books": {k: X.describe(x) for k, x in nets.items()},
            "by_year_pnl_pct": {int(y): {k: float(x[years == y].sum() * 100) for k, x in nets.items()}
                                for y in sorted(set(years))}}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Regime filters on the trend book -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/trend_regime.py`. Pre-registration: "
          f"`PREREG_trend_regime.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_better']} produced a 'better' (pass needs <= 2), "
          f"{c['fired_worse']} a 'worse'. Mean Sharpe differences on the nulls: " +
          ", ".join(f"{k} {f(v, 3)}" for k, v in c["mechanical_mean_diff"].items()) +
          f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests: Sharpe(RFk) - Sharpe(BASE)", "",
          "| | difference | 95% CI | p (Holm) | halves | harsh | neighbours | top-25 | filtering days | gross removed | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["tests"].items():
        nb = " / ".join(f"{n} {f(x, 3)}" for n, x in v["neighbours"].items())
        L_.append(f"| {k} | {f(v['diff'], 3)} | {f(v['ci'][0], 3)} to {f(v['ci'][1], 3)} "
                  f"| {v['p_holm']:.4f} | {f(v['halves'][0], 3)}, {f(v['halves'][1], 3)} "
                  f"| {f(v['harsh'], 3)} | {nb} | {f(v['wide'], 3)} | {v['days_filtering'] * 100:.0f}% "
                  f"| {v['gross_removed'] * 100:.0f}% | **{v['verdict']}** |")
    L_ += ["", "## Every book (descriptive)", "",
           "| book | return %/yr | vol % | Sharpe | worst drawdown % |", "|---|---|---|---|---|"]
    for k, r in res["books"].items():
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} "
                  f"| {f(r['sharpe'])} | {f(r['max_drawdown_pct'], 1)} |")
    L_ += ["", "| year | BASE % | RF1 % | RF2 % |", "|---|---|---|---|"]
    for y, row in res["by_year_pnl_pct"].items():
        L_.append(f"| {y} | {f(row['BASE'], 1)} | {f(row['RF1'], 1)} | {f(row['RF2'], 1)} |")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_better", "fired_worse", "passed",
                                              "mechanical_mean_diff")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

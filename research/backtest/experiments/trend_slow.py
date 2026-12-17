"""A slow-trend sleeve beside the trend book (PREREG_trend_slow.md): the
live rule with 90/180/365-day look-backs, blended 50/50 with
the live rule. Does the mix beat the live rule alone? Discovery only.

    python -m research.backtest.experiments.trend_slow --calibrate
    python -m research.backtest.experiments.trend_slow
"""

from __future__ import annotations

import argparse
import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD

ROOT = T.ROOT
RESULTS = ROOT / "results" / "trend_slow"
PREREG = ROOT / "PREREG_trend_slow.md"
LOOKBACKS = (90, 180, 365)
NEIGHBOURS = ((60, 120, 240), (120, 240, 365))
SEED = 20270501
NULL_SEED = 20270503      # Amendment 1; the failed run used 20270502
OFFSET = 0.172             # Amendment 1: the mechanical head start on trend-free data
NULLS = 20
ALPHA = 0.05


def slow_targets(C: np.ndarray, mask: np.ndarray,
                 lookbacks: Sequence[int] = LOOKBACKS) -> np.ndarray:
    """The live rule's sizing on the slow signal: mean sign of the
    look-back returns, closes up to and including t."""
    return WD.targets(T.features(C, lookbacks), mask)


def offset_diff(a: np.ndarray, b: np.ndarray, B: int = WD.BOOT_B, block: int = WD.BLOCK,
                seed: int = SEED, offset: float = OFFSET) -> Dict[str, Any]:
    """WD.sharpe_diff, but testing difference = offset (Amendment 1)."""
    import math
    obs = T.sharpe(a) - T.sharpe(b)
    n = len(a)
    rng = np.random.default_rng(seed)
    nb = math.ceil(n / block)
    step = np.arange(block)
    diffs = np.empty(B)
    for i in range(B):
        idx = ((rng.integers(0, n, nb)[:, None] + step[None, :]) % n).ravel()[:n]
        diffs[i] = T.sharpe(a[idx]) - T.sharpe(b[idx])
    p = (1 + int((np.abs(diffs - obs) >= abs(obs - offset)).sum())) / (B + 1)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {"diff": float(obs), "p": float(p), "ci": [float(lo), float(hi)], "offset": offset}


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           times: np.ndarray, names: Sequence[str], seed: int, B: int = WD.BOOT_B
           ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    feats = T.features(C)
    ten = WD.fixed(C, names, WD.TEN)
    wide = WD.universe(C, QV, WD.TOP_N)
    W, Wbo = WD.targets(feats, ten), slow_targets(C, ten)
    rows = WD.discovery_days(times, W, W)
    run = lambda w, r=rows, harsh=False: WD.book(O, H, L, C, w, r, harsh=harsh)["net"][0]  # noqa: E731
    base, bo = run(W), run(Wbo)
    mix = 0.5 * base + 0.5 * bo
    t = offset_diff(mix, base, B=B, seed=seed)
    half = len(rows) // 2
    hb, hbo = run(W, harsh=True), run(Wbo, harsh=True)
    nb = {"SLOW" + "/".join(map(str, lb)): T.sharpe(0.5 * base + 0.5 * run(slow_targets(C, ten, lb))) - T.sharpe(base)
          for lb in NEIGHBOURS}
    Ww = WD.targets(feats, wide)
    rows_w = WD.discovery_days(times, Ww, Ww)
    bw = run(Ww, rows_w)
    wide_diff = T.sharpe(0.5 * bw + 0.5 * run(slow_targets(C, wide), rows_w)) - T.sharpe(bw)
    dec: Dict[str, Any] = {**t,
                           "halves": [T.sharpe(mix[:half]) - T.sharpe(base[:half]),
                                      T.sharpe(mix[half:]) - T.sharpe(base[half:])],
                           "harsh": T.sharpe(0.5 * hb + 0.5 * hbo) - T.sharpe(hb),
                           "neighbours": nb, "wide": wide_diff, "mean": float(mix.mean())}
    checks = {"p_below_0.05_and_above_offset": dec["p"] < ALPHA and dec["diff"] > OFFSET,
              "positive_in_both_halves": all(x > 0 for x in dec["halves"]),
              "positive_under_harsh_fills": dec["harsh"] > 0,
              "both_neighbours_positive": all(x > 0 for x in nb.values()),
              "positive_on_point_in_time_top25": wide_diff > 0,
              "mix_mean_positive": dec["mean"] > 0}
    dec["checks"] = checks
    dec["verdict"] = ("better" if all(checks.values()) else
                      "worse" if dec["p"] < ALPHA and dec["diff"] < OFFSET else "not established")
    return dec, {"rows": rows, "nets": {"BASE": base, "SLOW": bo, "MIX": mix}, "Wbo": Wbo}


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, seed: int = NULL_SEED, B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = WD.load()
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        On, Hn, Ln, Cn = X.null_ohlc(O, H, L, C, rng)
        dec, _ = decide(On, Hn, Ln, Cn, QV, times, names, SEED + 100 + k, B=B)
        runs.append({"dataset": k, "verdict": dec["verdict"], "diff": dec["diff"], "p": dec["p"]})
        print(f"null {k}: {dec['verdict']} diff {dec['diff']:+.3f} p {dec['p']:.3f}", flush=True)
    fired = sum(r["verdict"] == "better" for r in runs)
    return {"datasets": n, "fired_better": int(fired),
            "fired_worse": int(sum(r["verdict"] == "worse" for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_mean_diff": float(np.mean([r["diff"] for r in runs])),
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_trend_slow.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = WD.load()
    dec, ctx = decide(O, H, L, C, QV, times, names, SEED)
    rows, nets, Wbo = ctx["rows"], ctx["nets"], ctx["Wbo"]
    years = np.asarray([int(T.iso(int(times[r]) + WD.DAY_MS)[:4]) for r in rows])
    return {"prereg_sha256": prereg_sha(),
            "first_pnl_day": T.iso(int(times[rows[0]]) + WD.DAY_MS),
            "last_pnl_day": T.iso(int(times[rows[-1]]) + WD.DAY_MS), "days": int(len(rows)),
            "calibration": {k: cal[k] for k in ("datasets", "fired_better", "fired_worse", "passed",
                                                "mechanical_mean_diff")},
            "verdict": dec, "books": {k: X.describe(x) for k, x in nets.items()},
            "correlation_slow_base": float(np.corrcoef(nets["SLOW"], nets["BASE"])[0, 1]),
            "slow_flat_share": float((np.abs(Wbo[rows]).sum(axis=1) == 0).mean()),
            "by_year_pnl_pct": {int(y): {k: float(x[years == y].sum() * 100) for k, x in nets.items()}
                                for y in sorted(set(years))}}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c, v = res["calibration"], res["verdict"]
    L_ = ["# A slow-trend sleeve beside the trend book -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/trend_slow.py`. Pre-registration: "
          f"`PREREG_trend_slow.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_better']} produced a 'better' (pass needs <= 2), "
          f"{c['fired_worse']} a 'worse'. Mean Sharpe difference on the nulls "
          f"{f(c['mechanical_mean_diff'], 3)}. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test: Sharpe(MIX) - Sharpe(BASE), against the +0.172 head start (Amendment 1)", "",
          "| difference | 95% CI | p | halves | harsh | neighbours | top-25 | verdict |",
          "|---|---|---|---|---|---|---|---|",
          f"| {f(v['diff'], 3)} | {f(v['ci'][0], 3)} to {f(v['ci'][1], 3)} | {v['p']:.4f} "
          f"| {f(v['halves'][0], 3)}, {f(v['halves'][1], 3)} | {f(v['harsh'], 3)} "
          f"| " + " / ".join(f"{k} {f(x, 3)}" for k, x in v["neighbours"].items()) +
          f" | {f(v['wide'], 3)} | **{v['verdict']}** |", "",
          "## Every book (descriptive)", "",
          "| book | return %/yr | vol % | Sharpe | worst drawdown % |", "|---|---|---|---|---|"]
    for k, r in res["books"].items():
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} "
                  f"| {f(r['sharpe'])} | {f(r['max_drawdown_pct'], 1)} |")
    L_ += ["", f"Correlation of SLOW and BASE: {f(res['correlation_slow_base'])}. SLOW flat on "
               f"{res['slow_flat_share'] * 100:.0f}% of days.", "",
           "| year | BASE % | SLOW % | MIX % |", "|---|---|---|---|"]
    for y, row in res["by_year_pnl_pct"].items():
        L_.append(f"| {y} | {f(row['BASE'], 1)} | {f(row['SLOW'], 1)} | {f(row['MIX'], 1)} |")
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

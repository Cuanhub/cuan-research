"""A breakout sleeve beside the trend book (PREREG_trend_breakout.md): a
55/20-day channel breakout with the live rule's sizing, blended 50/50 with
the live rule. Does the mix beat the live rule alone? Discovery only.

    python -m research.backtest.experiments.trend_breakout --calibrate
    python -m research.backtest.experiments.trend_breakout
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
RESULTS = ROOT / "results" / "trend_breakout"
PREREG = ROOT / "PREREG_trend_breakout.md"
ENTRY, EXIT = 55, 20
NEIGHBOURS = ((40, 20), (80, 40))
SEED = 20261223
NULL_SEED = 20261224
NULLS = 20
ALPHA = 0.05


def breakout_state(C: np.ndarray, entry: int = ENTRY, exit_: int = EXIT) -> np.ndarray:
    """[day x coin] in {-1, 0, +1}, from closes up to and including t. The
    channels are the closes of the `entry` / `exit_` days BEFORE t."""
    import pandas as pd
    df = pd.DataFrame(C)
    hi_e = df.rolling(entry, min_periods=entry).max().shift(1).to_numpy()
    lo_e = df.rolling(entry, min_periods=entry).min().shift(1).to_numpy()
    hi_x = df.rolling(exit_, min_periods=exit_).max().shift(1).to_numpy()
    lo_x = df.rolling(exit_, min_periods=exit_).min().shift(1).to_numpy()
    D, N = C.shape
    S = np.zeros((D, N))
    cur = np.zeros(N)
    with np.errstate(invalid="ignore"):
        for t in range(D):
            c = C[t]
            ok = np.isfinite(c)
            up = ok & np.isfinite(hi_e[t]) & (c > hi_e[t])
            dn = ok & np.isfinite(lo_e[t]) & (c < lo_e[t])
            out_long = (cur > 0) & ok & np.isfinite(lo_x[t]) & (c < lo_x[t])
            out_short = (cur < 0) & ok & np.isfinite(hi_x[t]) & (c > hi_x[t])
            cur = np.where(out_long | out_short, 0.0, cur)
            cur = np.where(up, 1.0, np.where(dn, -1.0, cur))
            cur = np.where(ok, cur, 0.0)
            S[t] = cur
    return S


def bo_targets(C: np.ndarray, mask: np.ndarray, entry: int = ENTRY, exit_: int = EXIT) -> np.ndarray:
    _, v, elig = T.features(C)
    return WD.targets((breakout_state(C, entry, exit_), v, elig), mask)


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           times: np.ndarray, names: Sequence[str], seed: int, B: int = WD.BOOT_B
           ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    feats = T.features(C)
    ten = WD.fixed(C, names, WD.TEN)
    wide = WD.universe(C, QV, WD.TOP_N)
    W, Wbo = WD.targets(feats, ten), bo_targets(C, ten)
    rows = WD.discovery_days(times, W, W)
    run = lambda w, r=rows, harsh=False: WD.book(O, H, L, C, w, r, harsh=harsh)["net"][0]  # noqa: E731
    base, bo = run(W), run(Wbo)
    mix = 0.5 * base + 0.5 * bo
    t = WD.sharpe_diff(mix, base, B=B, seed=seed)
    half = len(rows) // 2
    hb, hbo = run(W, harsh=True), run(Wbo, harsh=True)
    nb = {f"BO{e}/{x}": T.sharpe(0.5 * base + 0.5 * run(bo_targets(C, ten, e, x))) - T.sharpe(base)
          for e, x in NEIGHBOURS}
    Ww = WD.targets(feats, wide)
    rows_w = WD.discovery_days(times, Ww, Ww)
    bw = run(Ww, rows_w)
    wide_diff = T.sharpe(0.5 * bw + 0.5 * run(bo_targets(C, wide), rows_w)) - T.sharpe(bw)
    dec: Dict[str, Any] = {**t,
                           "halves": [T.sharpe(mix[:half]) - T.sharpe(base[:half]),
                                      T.sharpe(mix[half:]) - T.sharpe(base[half:])],
                           "harsh": T.sharpe(0.5 * hb + 0.5 * hbo) - T.sharpe(hb),
                           "neighbours": nb, "wide": wide_diff, "mean": float(mix.mean())}
    checks = {"p_below_0.05_and_positive": dec["p"] < ALPHA and dec["diff"] > 0,
              "positive_in_both_halves": all(x > 0 for x in dec["halves"]),
              "positive_under_harsh_fills": dec["harsh"] > 0,
              "both_neighbours_positive": all(x > 0 for x in nb.values()),
              "positive_on_point_in_time_top25": wide_diff > 0,
              "mix_mean_positive": dec["mean"] > 0}
    dec["checks"] = checks
    dec["verdict"] = ("better" if all(checks.values()) else
                      "worse" if dec["p"] < ALPHA and dec["diff"] < 0 else "not established")
    return dec, {"rows": rows, "nets": {"BASE": base, "BO": bo, "MIX": mix}, "Wbo": Wbo}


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
        raise RuntimeError("run --calibrate first (PREREG_trend_breakout.md)")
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
            "correlation_bo_base": float(np.corrcoef(nets["BO"], nets["BASE"])[0, 1]),
            "bo_flat_share": float((np.abs(Wbo[rows]).sum(axis=1) == 0).mean()),
            "by_year_pnl_pct": {int(y): {k: float(x[years == y].sum() * 100) for k, x in nets.items()}
                                for y in sorted(set(years))}}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c, v = res["calibration"], res["verdict"]
    L_ = ["# A breakout sleeve beside the trend book -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/trend_breakout.py`. Pre-registration: "
          f"`PREREG_trend_breakout.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_better']} produced a 'better' (pass needs <= 2), "
          f"{c['fired_worse']} a 'worse'. Mean Sharpe difference on the nulls "
          f"{f(c['mechanical_mean_diff'], 3)}. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test: Sharpe(MIX) - Sharpe(BASE)", "",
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
    L_ += ["", f"Correlation of BO and BASE: {f(res['correlation_bo_base'])}. BO flat on "
               f"{res['bo_flat_share'] * 100:.0f}% of days.", "",
           "| year | BASE % | BO % | MIX % |", "|---|---|---|---|"]
    for y, row in res["by_year_pnl_pct"].items():
        L_.append(f"| {y} | {f(row['BASE'], 1)} | {f(row['BO'], 1)} | {f(row['MIX'], 1)} |")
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

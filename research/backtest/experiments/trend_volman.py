"""Volatility-managed trend (PREREG_trend_volman.md): the live trend book,
scaled each day by the inverse of its own recent volatility (VM1) or
variance (VM2), against the unscaled book. Discovery days only.

    python -m research.backtest.experiments.trend_volman --calibrate
    python -m research.backtest.experiments.trend_volman
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD

ROOT = T.ROOT
RESULTS = ROOT / "results" / "trend_volman"
PREREG = ROOT / "PREREG_trend_volman.md"
WINDOW = 30
NEIGHBOUR_WINDOWS = (20, 60)
MIN_HISTORY = 90
CAP = 2.0
SEED = 20261210
NULL_SEED = 20261211
NULLS = 20
ALPHA = 0.05
KINDS = {"VM1": 1, "VM2": 2}          # the power on s*/s


def scale(net: np.ndarray, power: int, window: int = WINDOW,
          min_history: int = MIN_HISTORY, cap: float = CAP) -> np.ndarray:
    """m[p] for decision p, from net[:p] only (net[p-1] is the P&L day that
    ends at decision p's close). s = rolling std of `window` returns,
    annualised; s* = median of every earlier s; m = min(cap, (s*/s)^power),
    and 1 until `min_history` earlier values of s exist."""
    D = len(net)
    m = np.ones(D)
    s = np.full(D, np.nan)
    for p in range(window, D):
        s[p] = net[p - window:p].std(ddof=1) * math.sqrt(365.0)
    for p in range(D):
        earlier = s[:p][np.isfinite(s[:p])]
        if len(earlier) < min_history or not np.isfinite(s[p]) or s[p] <= 0:
            continue
        m[p] = min(cap, (float(np.median(earlier)) / s[p]) ** power)
    return m


def scaled(W: np.ndarray, rows: np.ndarray, m: np.ndarray) -> np.ndarray:
    out = W.copy()
    out[rows] = W[rows] * m[:, None]
    return out


def holm(ps: Dict[str, float]) -> Dict[str, float]:
    order = sorted(ps, key=lambda k: ps[k])
    out, run = {}, 0.0
    for i, k in enumerate(order):
        run = max(run, min(1.0, ps[k] * (len(order) - i)))
        out[k] = run
    return out


def managed(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, W: np.ndarray,
            rows: np.ndarray, power: int, window: int = WINDOW, harsh: bool = False
            ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(base net, managed net, m) on `rows`."""
    base = WD.book(O, H, L, C, W, rows, harsh=harsh)["net"][0]
    m = scale(base, power, window)
    vm = WD.book(O, H, L, C, scaled(W, rows, m), rows, harsh=harsh)["net"][0]
    return base, vm, m


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           times: np.ndarray, names: Sequence[str], seed: int, B: int = WD.BOOT_B
           ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    feats = T.features(C)
    W = WD.targets(feats, WD.fixed(C, names, WD.TEN))
    Ww = WD.targets(feats, WD.universe(C, QV, WD.TOP_N))
    rows = WD.discovery_days(times, W, W)
    rows_w = WD.discovery_days(times, Ww, Ww)
    tests: Dict[str, Dict[str, Any]] = {}
    ctx: Dict[str, Any] = {"rows": rows, "nets": {}, "m": {}}
    for k, pw in KINDS.items():
        base, vm, m = managed(O, H, L, C, W, rows, pw)
        ctx["nets"]["BASE"], ctx["nets"][k], ctx["m"][k] = base, vm, m
        t = WD.sharpe_diff(vm, base, B=B, seed=seed + pw)
        half = len(rows) // 2
        halves = [T.sharpe(vm[:half]) - T.sharpe(base[:half]),
                  T.sharpe(vm[half:]) - T.sharpe(base[half:])]
        hb, hv, _ = managed(O, H, L, C, W, rows, pw, harsh=True)
        ctx["nets"]["BASE_harsh"], ctx["nets"][f"{k}_harsh"] = hb, hv
        nb = {}
        for w in NEIGHBOUR_WINDOWS:
            _, nv, _ = managed(O, H, L, C, W, rows, pw, window=w)
            ctx["nets"][f"{k}_w{w}"] = nv
            nb[f"window_{w}"] = T.sharpe(nv) - T.sharpe(base)
        wb, wv, _ = managed(O, H, L, C, Ww, rows_w, pw)
        ctx["nets"]["WIDE_BASE"], ctx["nets"][f"{k}_wide"] = wb, wv
        tests[k] = {**t, "halves": [float(x) for x in halves],
                    "harsh": T.sharpe(hv) - T.sharpe(hb), "neighbours": nb,
                    "wide": T.sharpe(wv) - T.sharpe(wb), "mean": float(vm.mean())}
    hp = holm({k: v["p"] for k, v in tests.items()})
    for k, v in tests.items():
        v["p_holm"] = hp[k]
        checks = {"holm_p_below_0.05_and_positive": hp[k] < ALPHA and v["diff"] > 0,
                  "positive_in_both_halves": all(x > 0 for x in v["halves"]),
                  "positive_under_harsh_fills": v["harsh"] > 0,
                  "both_neighbours_positive": all(x > 0 for x in v["neighbours"].values()),
                  "positive_on_point_in_time_top25": v["wide"] > 0,
                  "managed_mean_positive": v["mean"] > 0}
        v["checks"] = checks
        v["verdict"] = ("better" if all(checks.values()) else
                        "worse" if hp[k] < ALPHA and v["diff"] < 0 else "not established")
    return tests, ctx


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
        r = {"dataset": k, **{h: {"verdict": v["verdict"], "diff": v["diff"], "p_holm": v["p_holm"]}
                              for h, v in tests.items()}}
        runs.append(r)
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['diff']:+.3f} p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "better" for h in KINDS) for r in runs)
    mech = {h: float(np.mean([r[h]["diff"] for r in runs])) for h in KINDS}
    return {"datasets": n, "fired_better": int(fired),
            "fired_worse": int(sum(any(r[h]["verdict"] == "worse" for h in KINDS) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B, "mechanical_mean_diff": mech,
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run(archive: Path = WD.ARCHIVE) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_trend_volman.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = WD.load(archive)
    tests, ctx = decide(O, H, L, C, QV, times, names, SEED)
    rows, nets = ctx["rows"], ctx["nets"]
    books = {k: X.describe(x) for k, x in nets.items()}
    mstats = {k: {"mean": float(m.mean()), "min": float(m.min()), "max": float(m.max()),
                  "share_at_cap": float((m >= CAP).mean())} for k, m in ctx["m"].items()}
    years = np.asarray([int(T.iso(int(times[r]) + WD.DAY_MS)[:4]) for r in rows])
    by_year = {int(y): {k: float(nets[k][years == y].sum() * 100) for k in ("BASE", *KINDS)}
               for y in sorted(set(years))}
    return {"prereg_sha256": prereg_sha(),
            "first_pnl_day": T.iso(int(times[rows[0]]) + WD.DAY_MS),
            "last_pnl_day": T.iso(int(times[rows[-1]]) + WD.DAY_MS), "days": int(len(rows)),
            "calibration": {k: cal[k] for k in ("datasets", "fired_better", "fired_worse", "passed",
                                                "mechanical_mean_diff")},
            "tests": tests, "books": books, "m": mstats, "by_year_pnl_pct": by_year}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Volatility-managed trend -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/trend_volman.py`. Pre-registration: "
          f"`PREREG_trend_volman.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_better']} produced a 'better' (pass needs <= 2), "
          f"{c['fired_worse']} a 'worse'. Mean Sharpe differences on the nulls: " +
          ", ".join(f"{k} {f(v, 3)}" for k, v in c["mechanical_mean_diff"].items()) +
          f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests: Sharpe(VMk) - Sharpe(BASE)", "",
          "| | difference | 95% CI | p (Holm) | halves | harsh | windows 20 / 60 | top-25 | verdict |",
          "|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["tests"].items():
        nb = v["neighbours"]
        L_.append(f"| {k} | {f(v['diff'], 3)} | {f(v['ci'][0], 3)} to {f(v['ci'][1], 3)} "
                  f"| {v['p_holm']:.4f} | {f(v['halves'][0], 3)}, {f(v['halves'][1], 3)} "
                  f"| {f(v['harsh'], 3)} | {f(nb['window_20'], 3)} / {f(nb['window_60'], 3)} "
                  f"| {f(v['wide'], 3)} | **{v['verdict']}** |")
    L_ += ["", "## Every book (descriptive)", "",
           "| book | return %/yr | vol % | Sharpe | worst drawdown % |", "|---|---|---|---|---|"]
    for k, r in res["books"].items():
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} "
                  f"| {f(r['sharpe'])} | {f(r['max_drawdown_pct'], 1)} |")
    L_ += ["", "| scale | mean | min | max | days at the cap of 2 |", "|---|---|---|---|---|"]
    for k, m in res["m"].items():
        L_.append(f"| {k} | {m['mean']:.2f} | {m['min']:.2f} | {m['max']:.2f} "
                  f"| {m['share_at_cap'] * 100:.1f}% |")
    L_ += ["", "| year | BASE % | " + " | ".join(f"{k} %" for k in KINDS) + " |",
           "|---|---|" + "---|" * len(KINDS)]
    for y, row in res["by_year_pnl_pct"].items():
        L_.append(f"| {y} | {f(row['BASE'], 1)} | " + " | ".join(f(row[k], 1) for k in KINDS) + " |")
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

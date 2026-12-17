"""Calendar seasonality in BTC and ETH (PREREG_seasonality.md): the Monday
effect, weekend vs weekdays, and the turn of the month, each tested as a
difference of mean daily returns and as a trade after costs. Discovery only.

    python -m research.backtest.experiments.seasonality --calibrate
    python -m research.backtest.experiments.seasonality
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.backtest.experiments.trend_volman import holm
from research.program import holdout as HO

ROOT = T.ROOT
RESULTS = ROOT / "results" / "seasonality"
PREREG = ROOT / "PREREG_seasonality.md"
COINS = ("BTC", "ETH")
START = "2020-01-01"
COST_BPS = 9.32
HARSH_COST_BPS = 14.32
FUND_BPS = 3.0
BLOCK = 28
SEED = 20261225
NULL_SEED = 20261226
NULLS = 20
ALPHA = 0.05
DIRECTION = {"SZ1": 1, "SZ2": 0, "SZ3": 1}          # 0: either


def dates(times: np.ndarray) -> List[dt.date]:
    return [dt.datetime.fromtimestamp(int(t) / 1000, dt.timezone.utc).date() for t in times]


def labels(times: np.ndarray) -> Dict[str, np.ndarray]:
    ds = dates(times)
    mon = np.array([d.weekday() == 0 for d in ds])
    wkd = np.array([d.weekday() >= 5 for d in ds])
    tom = np.array([(d + dt.timedelta(days=1)).day == 1 or d.day <= 3 for d in ds])
    return {"SZ1": mon, "SZ2": wkd, "SZ3": tom}


def returns(C: np.ndarray, names: Sequence[str]) -> Tuple[np.ndarray, np.ndarray]:
    """(basket, per-coin) simple daily returns; row t is day t over day t-1."""
    idx = [list(names).index(c) for c in COINS]
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.full((len(C), len(idx)), np.nan)
        r[1:] = C[1:, idx] / C[:-1, idx] - 1.0
    return r.mean(axis=1), r


def window(times: np.ndarray, r: np.ndarray) -> np.ndarray:
    rows = np.where((times >= T.day_ms(START)) & (times < HO.HOLDOUT_START_MS) & np.isfinite(r))[0]
    HO.check_discovery(times[rows])
    return rows


def diff(r: np.ndarray, lab: np.ndarray) -> float:
    return float((r[lab].mean() - r[~lab].mean()) * 1e4)


def boot_diff(r: np.ndarray, lab: np.ndarray, B: int, seed: int) -> Dict[str, Any]:
    obs = diff(r, lab)
    n = len(r)
    rng = np.random.default_rng(seed)
    nb = math.ceil(n / BLOCK)
    step = np.arange(BLOCK)
    d = np.empty(B)
    for i in range(B):
        idx = ((rng.integers(0, n, nb)[:, None] + step[None, :]) % n).ravel()[:n]
        d[i] = diff(r[idx], lab[idx])
    p = (1 + int((np.abs(d - obs) >= abs(obs)).sum())) / (B + 1)
    lo, hi = np.percentile(d, [2.5, 97.5])
    return {"diff_bps": obs, "p": float(p), "ci": [float(lo), float(hi)]}


def trades(r: np.ndarray, lab: np.ndarray, side: int, cost_bps: float) -> np.ndarray:
    """Net return of each run of consecutive effect days held as one trade."""
    out: List[float] = []
    i, n = 0, len(r)
    while i < n:
        if not lab[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and lab[j + 1]:
            j += 1
        seg = r[i:j + 1]
        if np.isfinite(seg).all():
            g = side * (float(np.prod(1 + seg)) - 1.0)
            fund = FUND_BPS * len(seg) / 1e4 if side > 0 else 0.0
            out.append(g - 2 * cost_bps / 1e4 - fund)
        i = j + 1
    return np.asarray(out)


def decide(C: np.ndarray, times: np.ndarray, names: Sequence[str], seed: int, B: int = WD.BOOT_B
           ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    basket, per = returns(C, names)
    rows = window(times, basket)
    r, rc = basket[rows], per[rows]
    labs = {k: v[rows] for k, v in labels(times).items()}
    years = np.asarray([d.year for d in dates(times[rows])])
    tests: Dict[str, Dict[str, Any]] = {}
    for k, lab in labs.items():
        t = boot_diff(r, lab, B, seed + int(k[-1]))
        sign = DIRECTION[k] or (1 if t["diff_bps"] > 0 else -1)
        half = len(r) // 2
        by_year = {int(y): diff(r[years == y], lab[years == y]) for y in sorted(set(years))}
        best = max(by_year, key=lambda y: sign * by_year[y])
        keep = years != best
        tr = trades(r, lab, sign, COST_BPS)
        trh = trades(r, lab, sign, HARSH_COST_BPS)
        tests[k] = {**t, "direction_used": sign,
                    "halves": [diff(r[:half], lab[:half]), diff(r[half:], lab[half:])],
                    "per_coin": {c: diff(rc[:, i], lab) for i, c in enumerate(COINS)},
                    "without_best_year": diff(r[keep], lab[keep]), "best_year": best,
                    "trades": int(len(tr)), "trade_mean_net_bps": float(tr.mean() * 1e4) if len(tr) else 0.0,
                    "trade_mean_net_harsh_bps": float(trh.mean() * 1e4) if len(trh) else 0.0,
                    "effect_days": int(lab.sum()), "by_year_diff_bps": by_year}
    hp = holm({k: v["p"] for k, v in tests.items()})
    for k, v in tests.items():
        v["p_holm"] = hp[k]
        s = v["direction_used"]
        checks = {"holm_p_below_0.05_in_direction": hp[k] < ALPHA and s * v["diff_bps"] > 0,
                  "same_sign_both_halves": all(s * x > 0 for x in v["halves"]),
                  "same_sign_btc_and_eth": all(s * x > 0 for x in v["per_coin"].values()),
                  "trade_net_positive": v["trade_mean_net_bps"] > 0,
                  "trade_net_positive_harsh": v["trade_mean_net_harsh_bps"] > 0,
                  "same_sign_without_best_year": s * v["without_best_year"] > 0}
        v["checks"] = checks
        wrong = DIRECTION[k] != 0 and hp[k] < ALPHA and DIRECTION[k] * v["diff_bps"] < 0
        v["verdict"] = "edge" if all(checks.values()) else ("wrong way" if wrong else "not established")
    return tests, {"rows": rows, "r": r}


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, seed: int = NULL_SEED, B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = WD.load()
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        _, _, _, Cn = X.null_ohlc(O, H, L, C, rng)
        tests, _ = decide(Cn, times, names, SEED + 100 + k, B=B)
        runs.append({"dataset": k, **{h: {"verdict": v["verdict"], "diff_bps": v["diff_bps"],
                                          "p_holm": v["p_holm"]} for h, v in tests.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['diff_bps']:+.1f} p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in DIRECTION) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_wrong_way": int(sum(any(r[h]["verdict"] == "wrong way" for h in DIRECTION) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_mean_diff_bps": {h: float(np.mean([r[h]["diff_bps"] for r in runs])) for h in DIRECTION},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_seasonality.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = WD.load()
    tests, ctx = decide(C, times, names, SEED)
    r, rows = ctx["r"], ctx["rows"]
    wd = np.asarray([d.weekday() for d in dates(times[rows])])
    by_weekday = {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i]: float(r[wd == i].mean() * 1e4)
                  for i in range(7)}
    return {"prereg_sha256": prereg_sha(), "days": int(len(r)),
            "first_day": T.iso(int(times[rows[0]])), "last_day": T.iso(int(times[rows[-1]])),
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_wrong_way", "passed",
                                                "mechanical_mean_diff_bps")},
            "tests": tests, "mean_bps_by_weekday": by_weekday}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Calendar seasonality in BTC and ETH -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/seasonality.py`. Pre-registration: "
          f"`PREREG_seasonality.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"Days {res['first_day']} to {res['last_day']} ({res['days']}).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_edge']} produced an 'edge' (pass needs <= 2), "
          f"{c['fired_wrong_way']} a 'wrong way'. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests: mean daily return on effect days minus other days (bps)", "",
          "| | effect days | difference | 95% CI | p (Holm) | halves | BTC / ETH | without best year "
          "| trade net (harsh) bps | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["tests"].items():
        pc = v["per_coin"]
        L_.append(f"| {k} | {v['effect_days']} | {f(v['diff_bps'], 1)} | {f(v['ci'][0], 1)} to "
                  f"{f(v['ci'][1], 1)} | {v['p_holm']:.4f} | {f(v['halves'][0], 1)}, {f(v['halves'][1], 1)} "
                  f"| {f(pc['BTC'], 1)} / {f(pc['ETH'], 1)} | {f(v['without_best_year'], 1)} ({v['best_year']}) "
                  f"| {f(v['trade_mean_net_bps'], 1)} ({f(v['trade_mean_net_harsh_bps'], 1)}) "
                  f"| **{v['verdict']}** |")
    L_ += ["", "Mean daily return by weekday (bps): " +
           ", ".join(f"{k} {f(x, 1)}" for k, x in res["mean_bps_by_weekday"].items()), ""]
    for k, v in res["tests"].items():
        L_.append(f"{k} by year (difference, bps): " +
                  ", ".join(f"{y} {f(x, 1)}" for y, x in v["by_year_diff_bps"].items()))
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_wrong_way", "passed",
                                              "mechanical_mean_diff_bps")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

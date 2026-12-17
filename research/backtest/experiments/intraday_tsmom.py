"""Intraday time-series momentum in BTC and ETH (PREREG_intraday_tsmom.md):
does the day's first hour (IT1) or first 23 hours (IT2) predict the last
UTC hour? Discovery only.

    python -m research.backtest.experiments.intraday_tsmom --calibrate
    python -m research.backtest.experiments.intraday_tsmom
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest import common as C
from research.backtest.experiments import band_uptrend as BU
from research.backtest.experiments import cascade_rebound as CR
from research.backtest.experiments.trend_volman import holm
from research.program import holdout as HO

RESULTS = BU.ROOT / "results" / "intraday_tsmom"
PREREG = BU.ROOT / "PREREG_intraday_tsmom.md"
COINS = ("BTC", "ETH")
H_MS = 3_600_000
DAY_MS = 86_400_000
START_MS = 1_577_836_800_000          # 2020-01-01
COST_BPS = 4.32
HARSH_BPS = 14.32
SEED = 20270401
NULL_SEED = 20270402
NULLS = 20
ALPHA = 0.05
HYPS = ("IT1", "IT2")

Day = Tuple[int, float, float, float]     # (day, r_first_hour, r_first_23, r_last_hour)


def days_of(bars: List[Dict[str, Any]], start_ms: int = START_MS,
            end_ms: int = HO.HOLDOUT_START_MS) -> List[Day]:
    """Complete UTC days (all 24 hourly bars) in [start_ms, end_ms)."""
    by: Dict[int, Dict[int, Dict[str, Any]]] = {}
    for b in bars:
        if start_ms <= b["t"] and b["t"] + H_MS <= end_ms:
            by.setdefault(b["t"] // DAY_MS, {})[(b["t"] % DAY_MS) // H_MS] = b
    out: List[Day] = []
    for d in sorted(by):
        h = by[d]
        if len(h) != 24:
            continue
        o0 = h[0]["o"]
        out.append((d, math.log(h[0]["c"] / o0), math.log(h[22]["c"] / o0),
                    math.log(h[23]["c"] / h[22]["c"])))
    return out


def trades(days: List[Day], hyp: str, cost_bps: float = COST_BPS) -> Dict[int, float]:
    """day -> net log return of the last-hour trade (no entry on a zero signal)."""
    out = {}
    for d, r1, r23, last in days:
        s = np.sign(r1 if hyp == "IT1" else r23)
        if s != 0:
            out[d] = float(s * last - 2 * cost_bps * 1e-4)
    return out


def daily(per_coin: Dict[str, Dict[int, float]]) -> Tuple[np.ndarray, np.ndarray]:
    """(days, mean over coins that traded that day)."""
    alld = sorted({d for x in per_coin.values() for d in x})
    return (np.asarray(alld, dtype=np.int64),
            np.asarray([np.mean([x[d] for x in per_coin.values() if d in x]) for d in alld]))


def decide(days_by: Dict[str, List[Day]], seed: int, B: int = 10_000) -> Dict[str, Dict[str, Any]]:
    tests: Dict[str, Dict[str, Any]] = {}
    for i, h in enumerate(HYPS):
        per = {c: trades(dd, h) for c, dd in days_by.items()}
        ds, x = daily(per)
        t = CR.boot_mean(x, B=B, block=7, seed=seed + i)
        half = len(x) // 2
        _, xh = daily({c: trades(dd, h, HARSH_BPS) for c, dd in days_by.items()})
        coin_means = {c: float(np.mean(list(v.values()))) if v else float("nan") for c, v in per.items()}
        years = np.asarray([int(BU.T.iso(int(d * DAY_MS))[:4]) for d in ds])
        if len(x):
            sums = {y: x[years == y].sum() for y in np.unique(years)}
            best = max(sums, key=lambda y: sums[y])
            wo = float(x[years != best].mean()) if (years != best).any() else float("nan")
        else:
            wo = float("nan")
        _, xg = daily({c: trades(dd, h, 0.0) for c, dd in days_by.items()})
        hits = [v > 2 * COST_BPS * 1e-4 for v in np.concatenate([list(p.values()) for p in per.values()])]
        tests[h] = {"mean_bps": t["mean"] * 1e4, "p": t["p"], "ci_bps": [t["ci"][0] * 1e4, t["ci"][1] * 1e4],
                    "days": len(x), "halves_bps": [float(x[:half].mean() * 1e4) if half else float("nan"),
                                                   float(x[half:].mean() * 1e4) if len(x) > half else float("nan")],
                    "harsh_bps": float(xh.mean() * 1e4) if len(xh) else float("nan"),
                    "coin_bps": {c: v * 1e4 for c, v in coin_means.items()},
                    "without_best_year_bps": wo * 1e4,
                    "gross_bps": float(xg.mean() * 1e4) if len(xg) else float("nan"),
                    "hit_rate_gross": float(np.mean(hits)) if hits else float("nan")}
    hp = holm({k: v["p"] for k, v in tests.items()})
    fin = lambda v: isinstance(v, float) and math.isfinite(v)   # noqa: E731
    for k, v in tests.items():
        v["p_holm"] = hp[k]
        checks = {"holm_p_below_0.05_positive": hp[k] < ALPHA and v["mean_bps"] > 0,
                  "positive_both_halves": all(fin(x) and x > 0 for x in v["halves_bps"]),
                  "positive_harsh": fin(v["harsh_bps"]) and v["harsh_bps"] > 0,
                  "positive_each_coin": all(fin(x) and x > 0 for x in v["coin_bps"].values()),
                  "positive_without_best_year": fin(v["without_best_year_bps"]) and v["without_best_year_bps"] > 0}
        v["checks"] = checks
        v["verdict"] = ("edge" if all(checks.values()) else
                        "wrong way" if hp[k] < ALPHA and v["mean_bps"] < 0 else "not established")
    return tests


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, B: int = 2000) -> Dict[str, Any]:
    runs: List[Dict[str, Any]] = []
    per = []
    for k in range(n):
        walks = C.random_walks(NULL_SEED + k, coins=2, n=52_000)
        dd = {c: days_of(b, start_ms=0, end_ms=2**62) for c, b in walks.items()}
        res = decide(dd, SEED + 100 + k, B=B)
        per.append(res)
        runs.append({"dataset": k, **{h: {"mean_bps": v["mean_bps"], "verdict": v["verdict"]}
                                      for h, v in res.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['mean_bps']:+.2f} bps {v['verdict']}" for h, v in res.items()),
              flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in HYPS) for r in runs)
    summ = {}
    for h in HYPS:
        m = np.asarray([r[h]["mean_bps"] for r in runs])
        se = float(m.std(ddof=1) / math.sqrt(len(m)))
        summ[h] = {"mean_bps": float(m.mean()), "se_bps": se,
                   "centred": bool(abs(m.mean() + 2 * COST_BPS) <= 2.5 * se)}
    return {"datasets": n, "fired": int(fired), "summary": summ,
            "passed": bool(fired <= 2 and all(v["centred"] for v in summ.values())),
            "bootstrap_B": B, "prereg_sha256": prereg_sha(), "runs": runs}


def load_days() -> Dict[str, List[Day]]:
    man = json.loads((BU.ARCHIVE / "manifest.json").read_text())
    out = {}
    for c in COINS:
        p = BU.ARCHIVE / f"{c}.json"
        if hashlib.sha256(p.read_bytes()).hexdigest() != man["coins"][c]["json_sha256"]:
            raise ValueError(f"{c}: bars do not match the manifest")
        out[c] = days_of(json.loads(p.read_text()))
        HO.check_discovery(np.asarray([(d + 1) * DAY_MS - 1 for d, *_ in out[c]]))
    return out


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_intraday_tsmom.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    dd = load_days()
    tests = decide(dd, SEED)
    by_year: Dict[str, Dict[str, Dict[str, float]]] = {}
    for h in HYPS:
        for c, days in dd.items():
            g = trades(days, h, 0.0)
            for d, v in g.items():
                y = BU.T.iso(int(d * DAY_MS))[:4]
                by_year.setdefault(y, {}).setdefault(f"{h} {c}", {"n": 0, "sum": 0.0})
                cell = by_year[y][f"{h} {c}"]
                cell["n"] += 1
                cell["sum"] += v
    gy = {y: {k: v["sum"] / v["n"] * 1e4 for k, v in cells.items()} for y, cells in sorted(by_year.items())}
    return {"prereg_sha256": prereg_sha(), "days": {c: len(v) for c, v in dd.items()},
            "calibration": {k: cal[k] for k in ("datasets", "fired", "summary", "passed")},
            "tests": tests, "gross_bps_by_year": gy}


def render(res: Dict[str, Any]) -> str:
    def f(x: Any, nd: int = 2) -> str:
        return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:+.{nd}f}"
    c = res["calibration"]
    L_ = ["# Intraday time-series momentum (BTC, ETH) -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/intraday_tsmom.py`. Pre-registration: "
          f"`PREREG_intraday_tsmom.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Complete UTC days: "
          + ", ".join(f"{k} {v}" for k, v in res["days"].items()) + ". The locked year was not read.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} random-walk pairs: {c['fired']} 'edge' (pass needs <= 2); " +
          "; ".join(f"{h} mean {f(v['mean_bps'])} bps (SE {v['se_bps']:.2f}), centred {v['centred']}"
                    for h, v in c["summary"].items()) + f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests: mean net per trade-day (bps)", "",
          "| | days | net | 95% CI | p (Holm) | halves | harsh | BTC / ETH | without best year | gross | gross hit rate "
          "| verdict |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, v in res["tests"].items():
        L_.append(f"| {h} | {v['days']} | {f(v['mean_bps'])} | {f(v['ci_bps'][0])} to {f(v['ci_bps'][1])} "
                  f"| {v['p_holm']:.4f} | {f(v['halves_bps'][0])}, {f(v['halves_bps'][1])} | {f(v['harsh_bps'])} "
                  f"| {f(v['coin_bps']['BTC'])} / {f(v['coin_bps']['ETH'])} | {f(v['without_best_year_bps'])} "
                  f"| {f(v['gross_bps'])} | {v['hit_rate_gross']:.1%} | **{v['verdict']}** |")
    L_ += ["", "## Gross bps per trade by year (descriptive)", "",
           "| year | " + " | ".join(sorted(next(iter(res["gross_bps_by_year"].values())))) + " |",
           "|---|" + "---|" * len(next(iter(res["gross_bps_by_year"].values())))]
    for y, cells in res["gross_bps_by_year"].items():
        L_.append(f"| {y} | " + " | ".join(f(cells.get(k)) for k in sorted(cells)) + " |")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired", "summary", "passed")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

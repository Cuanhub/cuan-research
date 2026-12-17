"""Rebound after a liquidation cascade (PREREG_cascade_rebound.md).

LC1: a top-50 contract's worst day in 90 -> long it, short the rest of the
universe, for 3 days. LC2: BTC's worst day in 90 -> long the top-10 basket
for 3 days, against its own drift. Event-level, discovery days only.

    python -m research.backtest.experiments.cascade_rebound --calibrate
    python -m research.backtest.experiments.cascade_rebound
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.backtest.experiments.trend_volman import holm
from research.program import holdout as HO

ROOT = T.ROOT
RESULTS = ROOT / "results" / "cascade_rebound"
PREREG = ROOT / "PREREG_cascade_rebound.md"
HOLD = 3
LOOKBACK = 90
N_LC1 = 50
N_LC2 = 10
COST_BPS = 9.32
HARSH_COST_BPS = 14.32
FUND_BPS = 3.0
BLOCK = 5
SEED = 20261214
NULL_SEED = 20261215
NULLS = 20
ALPHA = 0.05
START = WD.START

Event = Tuple[int, str, float, float]          # (day t, contract, gross, net) in log units


def log_returns(C: np.ndarray) -> np.ndarray:
    r = np.full_like(C, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        r[1:] = np.log(C[1:] / C[:-1])
    return r


def worst_days(r: np.ndarray, lookback: int) -> np.ndarray:
    """[day x coin]: r_t is the lowest of the `lookback` returns ending at t,
    all present, and negative."""
    import pandas as pd
    df = pd.DataFrame(r)
    lo = df.rolling(lookback, min_periods=lookback).min().to_numpy()
    with np.errstate(invalid="ignore"):
        return np.isfinite(lo) & (r == lo) & (r < 0)


def exit_close(C: np.ndarray, j: int, t: int, hold: int) -> float:
    """The close at t + hold, or the last close before it if the contract
    stops trading (delisting)."""
    seg = C[t + 1:t + hold + 1, j]
    ok = np.where(np.isfinite(seg))[0]
    return float(seg[ok[-1]]) if len(ok) else float(C[t, j])


def last_day(times: np.ndarray) -> int:
    """The last row whose day is on or before DISCOVERY_END."""
    return int(np.where(times < HO.HOLDOUT_START_MS)[0][-1])


def lc1_events(C: np.ndarray, mask: np.ndarray, times: np.ndarray, names: Sequence[str],
               hold: int = HOLD, lookback: int = LOOKBACK, cost_bps: float = COST_BPS,
               delay: int = 0) -> List[Event]:
    r = log_returns(C)
    ev = worst_days(r, lookback) & mask
    end = last_day(times)
    start = T.window(times, START, HO.DISCOVERY_END)[0]
    cost = (4 * cost_bps + FUND_BPS * hold) / 1e4
    out: List[Event] = []
    for t, j in zip(*np.where(ev)):
        e = int(t) + delay
        if t < start or e + hold > end or not np.isfinite(C[e, j]):
            continue
        members = [k for k in np.where(mask[t])[0] if k != j and np.isfinite(C[e, k])]
        if not members:
            continue
        rj = exit_close(C, j, e, hold) / C[e, j] - 1.0
        rb = float(np.mean([exit_close(C, k, e, hold) / C[e, k] - 1.0 for k in members]))
        g = math.log1p(rj) - math.log1p(rb)
        out.append((int(t), names[j], g, g - cost))
    HO.check_discovery(times[[e[0] + delay + hold for e in out]] if out else np.array([]))
    return out


def basket_mask(C: np.ndarray, QV: np.ndarray, n: int) -> np.ndarray:
    return WD.universe(C, QV, n)


def lc2_events(C: np.ndarray, QV: np.ndarray, times: np.ndarray, names: Sequence[str],
               hold: int = HOLD, lookback: int = LOOKBACK, n: int = N_LC2,
               cost_bps: float = COST_BPS, delay: int = 0) -> List[Event]:
    b = names.index("BTC")
    r = log_returns(C)
    ev = worst_days(r[:, [b]], lookback)[:, 0]
    bm = basket_mask(C, QV, n)
    end = last_day(times)
    start = T.window(times, START, HO.DISCOVERY_END)[0]

    def basket(t: int) -> Optional[float]:
        m = [k for k in np.where(bm[t - delay])[0] if np.isfinite(C[t, k])]
        if not m:
            return None
        return math.log1p(float(np.mean([exit_close(C, k, t, hold) / C[t, k] - 1.0 for k in m])))

    drift_vals = [x for t in range(start + delay, end - hold + 1) if (x := basket(t)) is not None]
    drift = float(np.mean(drift_vals)) if drift_vals else 0.0
    cost = (2 * cost_bps + FUND_BPS * hold) / 1e4
    out: List[Event] = []
    for t in np.where(ev)[0]:
        e = int(t) + delay
        if t < start or e + hold > end:
            continue
        x = basket(e)
        if x is None:
            continue
        out.append((int(t), "BASKET", x - drift, x - drift - cost))
    HO.check_discovery(times[[e[0] + delay + hold for e in out]] if out else np.array([]))
    return out


def by_day(events: List[Event], net: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    """(event days ascending, mean value per day in bps)."""
    d: Dict[int, List[float]] = defaultdict(list)
    for t, _, g, n in events:
        d[t].append(n if net else g)
    days = np.asarray(sorted(d), dtype=np.int64)
    return days, np.asarray([np.mean(d[t]) * 1e4 for t in days])


def boot_mean(x: np.ndarray, B: int = WD.BOOT_B, block: int = BLOCK, seed: int = SEED
              ) -> Dict[str, Any]:
    n = len(x)
    if n < 2:
        return {"mean": float(x.mean()) if n else 0.0, "p": 1.0, "ci": [0.0, 0.0]}
    obs = float(x.mean())
    rng = np.random.default_rng(seed)
    nb = math.ceil(n / block)
    step = np.arange(block)
    d = np.empty(B)
    for i in range(B):
        idx = ((rng.integers(0, n, nb)[:, None] + step[None, :]) % n).ravel()[:n]
        d[i] = x[idx].mean()
    p = (1 + int((np.abs(d - obs) >= abs(obs)).sum())) / (B + 1)
    lo, hi = np.percentile(d, [2.5, 97.5])
    return {"mean": obs, "p": float(p), "ci": [float(lo), float(hi)]}


def stat(events: List[Event]) -> float:
    return float(by_day(events)[1].mean()) if events else 0.0


def decide(C: np.ndarray, QV: np.ndarray, times: np.ndarray, names: Sequence[str], seed: int,
           B: int = WD.BOOT_B) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Event]]]:
    masks = {n: WD.universe(C, QV, n) for n in (N_LC1, 30, 100)}
    lc1 = lambda **k: lc1_events(C, k.pop("mask", masks[N_LC1]), times, names, **k)  # noqa: E731
    lc2 = lambda **k: lc2_events(C, QV, times, names, **k)                          # noqa: E731
    base = {"LC1": lc1(), "LC2": lc2()}
    variants = {
        "LC1": {"harsh": lc1(cost_bps=HARSH_COST_BPS), "H1": lc1(hold=1), "H5": lc1(hold=5),
                "W60": lc1(lookback=60), "W120": lc1(lookback=120),
                "N30": lc1(mask=masks[30]), "N100": lc1(mask=masks[100]), "late": lc1(delay=1)},
        "LC2": {"harsh": lc2(cost_bps=HARSH_COST_BPS), "H1": lc2(hold=1), "H5": lc2(hold=5),
                "W60": lc2(lookback=60), "W120": lc2(lookback=120),
                "N5": lc2(n=5), "N20": lc2(n=20), "late": lc2(delay=1)},
    }
    tests: Dict[str, Dict[str, Any]] = {}
    for h, evs in base.items():
        days, vals = by_day(evs)
        t = boot_mean(vals, B=B, seed=seed + (1 if h == "LC1" else 2))
        half = len(vals) // 2
        if h == "LC1":
            tot: Dict[str, float] = defaultdict(float)
            for _, c, _, n in evs:
                tot[c] += n
            best = max(tot, key=lambda c: tot[c]) if tot else ""
            loo = stat([e for e in evs if e[1] != best])
        else:
            best = T.iso(int(times[days[int(np.argmax(vals))]])) if len(vals) else ""
            keep = days[days != days[int(np.argmax(vals))]] if len(vals) else days
            loo = float(np.mean(vals[np.isin(days, keep)])) if len(keep) else 0.0
        tests[h] = {**t, "events": len(evs), "event_days": int(len(days)),
                    "halves": [float(vals[:half].mean()) if half else 0.0,
                               float(vals[half:].mean()) if len(vals) else 0.0],
                    "variants": {k: stat(v) for k, v in variants[h].items()},
                    "best": best, "without_best": loo}
    hp = holm({k: v["p"] for k, v in tests.items()})
    for k, v in tests.items():
        v["p_holm"] = hp[k]
        vv = v["variants"]
        checks = {"holm_p_below_0.05_and_positive": hp[k] < ALPHA and v["mean"] > 0,
                  "positive_in_both_halves": all(x > 0 for x in v["halves"]),
                  "positive_under_harsh_fills": vv["harsh"] > 0,
                  "all_neighbours_positive": all(x > 0 for n, x in vv.items() if n not in ("harsh", "late")),
                  "positive_entering_a_day_late": vv["late"] > 0,
                  "positive_without_the_best": v["without_best"] > 0}
        v["checks"] = checks
        v["verdict"] = ("edge" if all(checks.values()) else
                        "loses" if hp[k] < ALPHA and v["mean"] < 0 else "not established")
    return tests, base


# -------------------------------------------------------------- the test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(archive: Path = WD.ARCHIVE, n: int = NULLS, seed: int = NULL_SEED,
              B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = WD.load(archive)
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        _, _, _, Cn = X.null_ohlc(O, H, L, C, rng)
        tests, _ = decide(Cn, QV, times, names, SEED + 100 + k, B=B)
        runs.append({"dataset": k, **{h: {"verdict": v["verdict"], "mean_bps": v["mean"],
                                          "p_holm": v["p_holm"]} for h, v in tests.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['mean']:+.1f} bps p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in ("LC1", "LC2")) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_loses": int(sum(any(r[h]["verdict"] == "loses" for h in ("LC1", "LC2")) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_mean_bps": {h: float(np.mean([r[h]["mean_bps"] for r in runs])) for h in ("LC1", "LC2")},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run(archive: Path = WD.ARCHIVE) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_cascade_rebound.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = WD.load(archive)
    tests, base = decide(C, QV, times, names, SEED)
    desc: Dict[str, Any] = {}
    for h, evs in base.items():
        _, vals = by_day(evs)
        _, gross = by_day(evs, net=False)
        years: Dict[int, List[float]] = defaultdict(list)
        for t, _, _, n in evs:
            years[int(T.iso(int(times[t]))[:4])].append(n * 1e4)
        counts: Dict[str, int] = defaultdict(int)
        for _, c, _, _ in evs:
            counts[c] += 1
        worst = min(evs, key=lambda e: e[3]) if evs else None
        desc[h] = {"share_positive_events": float(np.mean([e[3] > 0 for e in evs])) if evs else 0.0,
                   "mean_gross_bps": float(gross.mean()) if len(gross) else 0.0,
                   "by_year_mean_bps": {y: float(np.mean(v)) for y, v in sorted(years.items())},
                   "by_year_events": {y: len(v) for y, v in sorted(years.items())},
                   "most_events": sorted(counts.items(), key=lambda kv: -kv[1])[:10],
                   "worst_event": (T.iso(int(times[worst[0]])), worst[1], worst[3] * 1e4) if worst else None}
    return {"prereg_sha256": prereg_sha(),
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                                "mechanical_mean_bps")},
            "tests": tests, "describe": desc}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Rebound after a liquidation cascade -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/cascade_rebound.py`. Pre-registration: "
          f"`PREREG_cascade_rebound.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_edge']} produced an 'edge' (pass needs <= 2), "
          f"{c['fired_loses']} a 'loses'. Mean value on the nulls: " +
          ", ".join(f"{k} {f(v, 1)} bps" for k, v in c["mechanical_mean_bps"].items()) +
          f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests: mean net value per event day (bps)", "",
          "| | events (days) | mean | 95% CI | p (Holm) | halves | harsh | H1 / H5 | 60 / 120-day worst "
          "| universe neighbours | a day late | without the best | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["tests"].items():
        vv = v["variants"]
        nb = " / ".join(f(vv[n], 1) for n in vv if n.startswith("N"))
        L_.append(f"| {k} | {v['events']} ({v['event_days']}) | {f(v['mean'], 1)} "
                  f"| {f(v['ci'][0], 1)} to {f(v['ci'][1], 1)} | {v['p_holm']:.4f} "
                  f"| {f(v['halves'][0], 1)}, {f(v['halves'][1], 1)} | {f(vv['harsh'], 1)} "
                  f"| {f(vv['H1'], 1)} / {f(vv['H5'], 1)} | {f(vv['W60'], 1)} / {f(vv['W120'], 1)} "
                  f"| {nb} | {f(vv['late'], 1)} | {f(v['without_best'], 1)} ({v['best']}) "
                  f"| **{v['verdict']}** |")
    L_ += ["", "## Descriptive", ""]
    for k, d in res["describe"].items():
        L_ += [f"**{k}**: {d['share_positive_events'] * 100:.0f}% of events positive after costs; "
               f"mean before costs {f(d['mean_gross_bps'], 1)} bps. Worst event: {d['worst_event']}.",
               "", "| year | events | mean net bps |", "|---|---|---|"]
        for y, m in d["by_year_mean_bps"].items():
            L_.append(f"| {y} | {d['by_year_events'][y]} | {f(m, 1)} |")
        if k == "LC1":
            L_ += ["", "Most events: " + ", ".join(f"{n} {c_}" for n, c_ in d["most_events"])]
        L_.append("")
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
                                              "mechanical_mean_bps")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

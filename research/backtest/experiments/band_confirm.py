"""Confirmation of the band filters C1/C2 (PREREG_band_confirm.md) on trades
entered 2024-01-01 to 2025-11-30. Filters were found by exploration on
earlier trades (results/band_anatomy/NOTES.md).

    python -m research.backtest.experiments.band_confirm --calibrate
    python -m research.backtest.experiments.band_confirm
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
from typing import Any, Callable, Dict, List, Optional, Sequence

import numpy as np

from research.backtest import common as C
from research.backtest.experiments import band_uptrend as BU
from research.backtest.experiments import short_mirror as SM
from research.backtest.experiments.trend_volman import holm

RESULTS = BU.ROOT / "results" / "band_confirm"
PREREG = BU.ROOT / "PREREG_band_confirm.md"
CONFIRM_START_MS = int(dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
MIN_STOP_PCT = 1.86
NULL_SEED = 20270101
NULLS = 20
ALPHA = 0.05
HYPS = ("C1", "C2")

Row = Dict[str, Any]


def passes(h: str, r: Row) -> bool:
    if r["signal"] != 1.0:
        return False
    return h == "C1" or r["trade"].risk_pct >= MIN_STOP_PCT


def in_window(r: Row) -> bool:
    return bool(r["trade"].entry_t >= CONFIRM_START_MS)


def _fin(x: Any) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)


def evaluate(rows: List[Row], B: int = 10_000,
             keep: Callable[[Row], bool] = lambda r: True) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for h in HYPS:
        sel = [r for r in rows if keep(r) and passes(h, r)]
        ex = [r for r in sel if r["excess"] is not None]
        fr: Dict[str, Any] = (SM.framing_stats([(r["trade"], r["excess"]) for r in ex], B)
                              if len(ex) >= 2 else
                              {"n": len(ex), "estimate": float("nan"), "p": float("nan"),
                               "p_2way": float("nan"), "halves": [float("nan")] * 2})
        net = [r["trade"].r_net for r in ex]
        fund = [r["trade"].r_net + C.funding_r(r["trade"], BU.FUNDING_PCT_PER_HOUR) for r in ex]
        by_coin: Dict[str, float] = {}
        for r in ex:
            by_coin[r["trade"].coin] = by_coin.get(r["trade"].coin, 0.0) + r["excess"]
        best = max(by_coin, key=lambda k: by_coin[k]) if by_coin else None
        loo = [r["excess"] for r in ex if r["trade"].coin != best]
        wins = [r["trade"].outcome == "tp" for r in sel]
        rw = [1.0 / (1.0 + r["trade"].planned_rr) for r in sel if r["trade"].planned_rr > 0]
        out[h] = {**fr, "trades": len(sel),
                  "absolute_mean_net_r": float(np.mean(net)) if net else float("nan"),
                  "with_funding_mean_net_r": float(np.mean(fund)) if fund else float("nan"),
                  "best_coin": best, "without_best_coin": float(np.mean(loo)) if loo else float("nan"),
                  "win_rate": float(np.mean(wins)) if wins else float("nan"),
                  "random_walk_win": float(np.mean(rw)) if rw else float("nan")}
    hp = holm({h: v["p"] if _fin(v["p"]) else 1.0 for h, v in out.items()})
    h2 = holm({h: v["p_2way"] if _fin(v.get("p_2way")) else 1.0 for h, v in out.items()})
    for h, v in out.items():
        v["p_holm"], v["p_2way_holm"] = hp[h], h2[h]
        est = v["estimate"]
        checks = {"holm_p_week_and_two_way_below_0.05_positive":
                  hp[h] < ALPHA and h2[h] < ALPHA and _fin(est) and est > 0,
                  "positive_both_halves": all(_fin(x) and x > 0 for x in v["halves"]),
                  "absolute_net_positive": _fin(v["absolute_mean_net_r"]) and v["absolute_mean_net_r"] > 0,
                  "with_funding_positive": _fin(v["with_funding_mean_net_r"]) and v["with_funding_mean_net_r"] > 0,
                  "positive_without_best_coin": _fin(v["without_best_coin"]) and v["without_best_coin"] > 0}
        v["checks"] = checks
        v["verdict"] = ("confirmed" if all(checks.values()) else
                        "wrong way" if hp[h] < ALPHA and _fin(est) and est < 0 else "not confirmed")
        v["adds_edge"] = v["verdict"] == "confirmed"
    return out


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, B: int = 2000, workers: int = 8) -> Dict[str, Any]:
    per, runs = [], []
    for k in range(n):
        walks = C.random_walks(NULL_SEED + k)
        res = evaluate(BU.replay({f"{c}#0": b for c, b in walks.items()}, workers), B=B)
        per.append(res)
        runs.append({"dataset": k, **{h: {"n": v["n"], "estimate": v["estimate"], "verdict": v["verdict"]}
                                      for h, v in res.items()}})
        print(f"null {k}: " + "; ".join(f"{h} n {v['n']} {v['estimate']:+.3f} {v['verdict']}"
                                        for h, v in res.items()), flush=True)
    summ = C.null_summary(per)
    return {"datasets": n, "summary": summ,
            "passed": not any(v["miscalibrated"] for v in summ.values()),
            "bootstrap_B": B, "prereg_sha256": prereg_sha(), "runs": runs}


def real_run(workers: int = 8) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_band_confirm.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    bars_by, info = BU.load_discovery()
    rows = BU.replay(bars_by, workers)
    BU.HO.check_discovery(np.asarray([r["trade"].entry_t for r in rows]))
    tests = evaluate(rows, keep=in_window)
    explore = evaluate(rows, B=2000, keep=lambda r: r["trade"].entry_t < CONFIRM_START_MS)
    halfyears: Dict[str, Dict[str, Any]] = {}
    for h in HYPS:
        sel = [r for r in rows if in_window(r) and passes(h, r)]
        for r in sel:
            d = dt.datetime.fromtimestamp(r["trade"].entry_t / 1000, dt.timezone.utc)
            k = f"{d.year}H{1 if d.month <= 6 else 2}"
            cell = halfyears.setdefault(k, {}).setdefault(h, {"n": 0, "net": 0.0, "ex": [], })
            cell["n"] += 1
            cell["net"] += r["trade"].r_net
            if r["excess"] is not None:
                cell["ex"].append(r["excess"])
    hy = {k: {h: {"n": c["n"], "mean_net_r": c["net"] / c["n"],
                  "mean_excess_r": float(np.mean(c["ex"])) if c["ex"] else None}
              for h, c in v.items()} for k, v in sorted(halfyears.items())}
    weeks = (BU.HO.HOLDOUT_START_MS - CONFIRM_START_MS) / (7 * BU.DAY_MS)
    return {"prereg_sha256": prereg_sha(), "coins": len(info["used"]),
            "calibration": {"datasets": cal["datasets"], "passed": cal["passed"], "summary": cal["summary"]},
            "tests": tests,
            "exploration_window": {h: {k: v[k] for k in ("n", "estimate", "absolute_mean_net_r", "win_rate",
                                                         "random_walk_win")} for h, v in explore.items()},
            "by_half_year": hy,
            "trades_per_week": {h: tests[h]["trades"] / weeks for h in HYPS}}


def render(res: Dict[str, Any]) -> str:
    def f(x: Any, nd: int = 3) -> str:
        return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:+.{nd}f}"
    c = res["calibration"]
    L_ = ["# Band filters C1/C2 -- confirmation (2024-01-01 to 2025-11-30)", "",
          "Generated by `research/backtest/experiments/band_confirm.py`. Pre-registration: "
          f"`PREREG_band_confirm.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Filters found by "
          "exploration on earlier trades; bars after 2025-11-30 were not loaded.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} random-walk archives: " + "; ".join(
              f"{h} fired {v['fired']}, mean excess {f(v['mean'])}R (SE {f(v['se'])}), centred {v['centred']}"
              for h, v in c["summary"].items()) + f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests (excess R over same-geometry random orders)", "",
          "| | trades | with controls | excess R | 95% CI | p Holm (week) | p Holm (two-way) | halves "
          "| absolute net R | with funding | without best coin | win vs random walk | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, v in res["tests"].items():
        L_.append(f"| {h} | {v['trades']} | {v['n']} | {f(v['estimate'])} | {f(v.get('ci_lo'))} to "
                  f"{f(v.get('ci_hi'))} | {v['p_holm']:.4f} | {v['p_2way_holm']:.4f} "
                  f"| {f(v['halves'][0])}, {f(v['halves'][1])} | {f(v['absolute_mean_net_r'])} "
                  f"| {f(v['with_funding_mean_net_r'])} | {f(v['without_best_coin'])} ({v['best_coin']}) "
                  f"| {v['win_rate']:.1%} vs {v['random_walk_win']:.1%} | **{v['verdict']}** |")
    L_ += ["", "## Descriptive", "", "| | exploration (to 2023) excess | net | confirmation excess | net |",
           "|---|---|---|---|---|"]
    for h in HYPS:
        e, t = res["exploration_window"][h], res["tests"][h]
        L_.append(f"| {h} | {f(e['estimate'])} | {f(e['absolute_mean_net_r'])} | {f(t['estimate'])} "
                  f"| {f(t['absolute_mean_net_r'])} |")
    L_ += ["", "| half-year | C1 n | C1 net R | C1 excess R | C2 n | C2 net R | C2 excess R |",
           "|---|---|---|---|---|---|---|"]
    for k, v in res["by_half_year"].items():
        a, b = v.get("C1", {}), v.get("C2", {})
        L_.append(f"| {k} | {a.get('n', 0)} | {f(a.get('mean_net_r'))} | {f(a.get('mean_excess_r'))} "
                  f"| {b.get('n', 0)} | {f(b.get('mean_net_r'))} | {f(b.get('mean_excess_r'))} |")
    L_ += ["", "Trades a week: " + ", ".join(f"{h} {v:.1f}" for h, v in res["trades_per_week"].items()) + "."]
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1, default=str))
        print(json.dumps({"passed": cal["passed"], "summary": cal["summary"]}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

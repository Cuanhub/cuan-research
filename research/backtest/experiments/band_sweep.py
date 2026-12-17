"""Sweep-and-reclaim entries at demand bands (PREREG_band_sweep.md): buy the
first close back inside a band after price traded through the live stop
level, with the stop under the sweep low. Discovery only.

    python -m research.backtest.experiments.band_sweep --calibrate
    python -m research.backtest.experiments.band_sweep
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest import band
from research.backtest import common as C
from research.backtest.costs import MEASURED, Costs
from research.backtest.engine import MARKET_CLOSE, Order, Trade, simulate
from research.backtest.experiments import band_uptrend as BU
from research.backtest.experiments import short_mirror as SM
from research.levels import zones as Z
from research.levels.config import COIN_REENTRY_COOLDOWN_HOURS, MIN_RR

RESULTS = BU.ROOT / "results" / "band_sweep"
PREREG = BU.ROOT / "PREREG_band_sweep.md"
K = 6
NEIGHBOUR_K = (3, 12)
NULL_SEED = 20270201
NULLS = 20
ALPHA = 0.05


# --------------------------------------------------------------- planner --
def sweep_order_at(coin: str, bars: List[Dict[str, Any]], i: int, k: int = K,
                   min_rr: float = MIN_RR, window: int = band.WINDOW) -> Optional[Order]:
    """The SR order at the close of bar i, or None. Sees bars[..i] only."""
    lo_abs = max(0, i - window + 1)
    hist = bars[lo_abs:i + 1]
    if len(hist) < Z.ZONE_MIN_BARS:
        return None
    m = len(hist) - 1
    close = hist[m]["c"]
    zs = [z for z in Z.demand_zones(hist, coin=coin) if (len(hist) - z.base_i) <= Z.ZONE_RECENT_BARS]
    if not zs:
        return None
    buf = Z.stop_buffer_pct(hist)
    best: Optional[Tuple[Any, int]] = None
    for z in zs:
        if close < z.lo:
            continue
        level = z.stop_px(buffer_pct=buf)
        swept = [s for s in range(max(0, m - k + 1), m + 1) if hist[s]["l"] < level and z.bos_i < s]
        if not swept:
            continue
        s = swept[0]
        if any(hist[j]["c"] >= z.lo for j in range(s, m)):
            continue                       # not the first close back
        if best is None or z.base_i > best[0].base_i:
            best = (z, s)
    if best is None:
        return None
    z, s = best
    sweep_low = min(hist[j]["l"] for j in range(s, m + 1))
    stop = sweep_low * (1.0 - buf / 100.0)
    supply = Z.supply_zones(hist, coin=coin)
    t = Z.target_above(supply, close)
    if t is None or not close > stop > 0:
        return None
    rr = (t.lo - close) / (close - stop)
    if rr < min_rr:
        return None
    feats = {"rr": rr, "risk_pct": (close - stop) / close * 100.0, "atr_pct": Z.atr_pct(hist),
             "zone_lo": z.lo, "zone_hi": z.hi, "sweep_bars_ago": m - s,
             "sweep_depth_pct": (z.lo - sweep_low) / z.lo * 100.0}
    return Order(coin, i, MARKET_CLOSE, stop, t.lo, tag="sweep", features=feats)


def run(coin: str, bars: List[Dict[str, Any]], costs: Costs = MEASURED, k: int = K,
        cooldown_h: float = COIN_REENTRY_COOLDOWN_HOURS) -> List[Trade]:
    """Every SR trade on one coin, in time order: one position at a time, a
    cooldown after a losing close, as band.run."""
    trades: List[Trade] = []
    n = len(bars)
    i = Z.ZONE_MIN_BARS - 1
    cooled_until = -1
    while i < n - 1:
        if i < cooled_until:
            i += 1
            continue
        o = sweep_order_at(coin, bars, i, k)
        if o is None:
            i += 1
            continue
        tr = simulate(bars, o, costs)
        if tr is None:
            i += 1
            continue
        trades.append(tr)
        if tr.exit_i is None:
            break
        if tr.r_net <= 0 and cooldown_h > 0:
            cooled_until = tr.exit_i + int(round(cooldown_h))
        i = max(tr.exit_i, i + 1)
    return trades


# ---------------------------------------------------------------- replay --
def _replay(args: Tuple[str, int]) -> List[Dict[str, Any]]:
    key, k = args
    bars = C.BARS[key]
    coin = key.split("#")[0]
    closes = BU.daily_closes(bars)
    out = []
    for t in run(coin, bars, MEASURED, k):
        if not t.resolved:
            continue
        sig, _ = BU.regime(closes, bars[t.decided_i]["t"])
        m = C.same_order_control(bars, t)
        out.append({"trade": t, "key": key, "signal": sig, "k": k,
                    "excess": None if m is None else t.r_net - m})
    return out


def replay(bars_by: Dict[str, List[Dict[str, Any]]], ks: Sequence[int] = (K, *NEIGHBOUR_K),
           workers: int = 8) -> Dict[int, List[Dict[str, Any]]]:
    jobs = [(key, k) for k in ks for key in sorted(bars_by)]
    with C.pool(bars_by, workers=workers) as pool:
        res = list(pool.map(_replay, jobs, chunksize=1))
    out: Dict[int, List[Dict[str, Any]]] = {k: [] for k in ks}
    for (_, k), got in zip(jobs, res):
        out[k] += got
    return out


def _fin(x: Any) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)


def evaluate(by_k: Dict[int, List[Dict[str, Any]]], B: int = 10_000) -> Dict[str, Any]:
    rows = [r for r in by_k[K] if r["excess"] is not None]
    fr: Dict[str, Any] = (SM.framing_stats([(r["trade"], r["excess"]) for r in rows], B)
                          if len(rows) >= 2 else
                          {"n": len(rows), "estimate": float("nan"), "p": float("nan"),
                           "p_2way": float("nan"), "halves": [float("nan")] * 2})
    net = [r["trade"].r_net for r in rows]
    fund = [r["trade"].r_net + C.funding_r(r["trade"], BU.FUNDING_PCT_PER_HOUR) for r in rows]
    nb = {}
    for k in NEIGHBOUR_K:
        ex = [r["excess"] for r in by_k.get(k, []) if r["excess"] is not None]
        nb[f"K{k}"] = float(np.mean(ex)) if ex else float("nan")
    by_coin: Dict[str, float] = {}
    for r in rows:
        by_coin[r["trade"].coin] = by_coin.get(r["trade"].coin, 0.0) + r["excess"]
    best = max(by_coin, key=lambda c: by_coin[c]) if by_coin else None
    loo = [r["excess"] for r in rows if r["trade"].coin != best]
    est = fr["estimate"]
    absolute = float(np.mean(net)) if net else float("nan")
    with_f = float(np.mean(fund)) if fund else float("nan")
    checks = {"p_week_and_two_way_below_0.05_positive":
              _fin(fr.get("p")) and fr["p"] < ALPHA and _fin(fr.get("p_2way")) and fr["p_2way"] < ALPHA
              and _fin(est) and est > 0,
              "positive_both_halves": all(_fin(h) and h > 0 for h in fr["halves"]),
              "absolute_net_positive": _fin(absolute) and absolute > 0,
              "with_funding_positive": _fin(with_f) and with_f > 0,
              "neighbours_positive": all(_fin(v) and v > 0 for v in nb.values()),
              "positive_without_best_coin": bool(loo) and float(np.mean(loo)) > 0}
    verdict = ("edge" if all(checks.values()) else
               "wrong way" if _fin(fr.get("p")) and fr["p"] < ALPHA and _fin(est) and est < 0
               else "not established")
    return {**fr, "absolute_mean_net_r": absolute, "with_funding_mean_net_r": with_f,
            "neighbours": nb, "best_coin": best,
            "without_best_coin": float(np.mean(loo)) if loo else float("nan"),
            "checks": checks, "verdict": verdict, "adds_edge": verdict == "edge"}


def describe(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {"n": 0}
    ts = [r["trade"] for r in rows]
    ex = [r["excess"] for r in rows if r["excess"] is not None]
    return {"n": len(ts), "mean_net_r": float(np.mean([t.r_net for t in ts])),
            "mean_excess_r": float(np.mean(ex)) if ex else None,
            "win_rate": float(np.mean([t.outcome == "tp" for t in ts])),
            "random_walk_win": float(np.mean([1 / (1 + t.planned_rr) for t in ts if t.planned_rr > 0])),
            "median_stop_pct": float(np.median([t.risk_pct for t in ts]))}


# -------------------------------------------------------------- the test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, B: int = 2000, workers: int = 8) -> Dict[str, Any]:
    per, runs = [], []
    for j in range(n):
        walks = C.random_walks(NULL_SEED + j)
        res = evaluate(replay({f"{c}#0": b for c, b in walks.items()}, workers=workers), B=B)
        per.append({"SR1": res})
        runs.append({"dataset": j, "n": res["n"], "estimate": res["estimate"], "verdict": res["verdict"]})
        print(f"null {j}: n {res['n']} excess {res['estimate']:+.3f} {res['verdict']}", flush=True)
    summ = C.null_summary(per)["SR1"]
    return {"datasets": n, **summ, "passed": not summ["miscalibrated"], "bootstrap_B": B,
            "prereg_sha256": prereg_sha(), "runs": runs}


def _band_busy(bars_by: Dict[str, List[Dict[str, Any]]], rows: List[Dict[str, Any]]) -> int:
    """SR entries that fall while the live band strategy held that coin."""
    busy: Dict[str, List[Tuple[int, int]]] = {}
    for key, bars in bars_by.items():
        busy[key] = [(int(bars[t.entry_i]["t"]), int(bars[t.exit_i]["t"]))
                     for t in band.run(key.split("#")[0], bars, MEASURED, min_rr=MIN_RR)
                     if t.exit_i is not None]
    return sum(any(a <= r["trade"].entry_t <= b for a, b in busy[r["key"]]) for r in rows)


def real_run(workers: int = 8) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_band_sweep.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    bars_by, info = BU.load_discovery()
    by_k = replay(bars_by, workers=workers)
    rows = by_k[K]
    BU.HO.check_discovery(np.asarray([r["trade"].entry_t for r in rows]))
    res = evaluate(by_k)
    first = min(int(r["trade"].entry_t) for r in rows) if rows else 0
    weeks = (BU.HO.HOLDOUT_START_MS - first) / (7 * BU.DAY_MS) if rows else 1
    years: Dict[int, Dict[str, Any]] = {}
    for y in sorted({int(BU.T.iso(r["trade"].entry_t)[:4]) for r in rows}):
        years[y] = describe([r for r in rows if int(BU.T.iso(r["trade"].entry_t)[:4]) == y])
    return {"prereg_sha256": prereg_sha(), "coins": len(info["used"]),
            "calibration": {k: cal[k] for k in ("datasets", "fired", "mean", "se", "centred", "passed")},
            "SR1": res, "all": describe(rows),
            "regime": {"strong_up": describe([r for r in rows if r["signal"] == 1.0]),
                       "other_up": describe([r for r in rows if r["signal"] is not None and 0 < r["signal"] < 1]),
                       "down": describe([r for r in rows if r["signal"] is not None and r["signal"] < 0])},
            "by_year": years, "trades_per_week": len(rows) / weeks,
            "during_band_position": _band_busy(bars_by, rows)}


def render(res: Dict[str, Any]) -> str:
    def f(x: Any, nd: int = 3) -> str:
        return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:+.{nd}f}"
    c, s = res["calibration"], res["SR1"]
    L_ = ["# Sweep-and-reclaim at demand bands -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/band_sweep.py`. Pre-registration: "
          f"`PREREG_band_sweep.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Bars after 2025-11-30 "
          f"were not loaded. {res['coins']} coins.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} random-walk archives: {c['fired']} 'edge' (pass needs <= 2); mean excess "
          f"{f(c['mean'])}R (SE {f(c['se'])}), centred: {c['centred']}. "
          f"**{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test: SR1, excess R over same-geometry random market entries", "",
          "| n | excess R | 95% CI | p (week) | p (two-way) | halves | absolute net R | with funding "
          "| K3 / K12 | without best coin | verdict |", "|---|---|---|---|---|---|---|---|---|---|---|",
          f"| {s['n']} | {f(s['estimate'])} | {f(s.get('ci_lo'))} to {f(s.get('ci_hi'))} | {s['p']:.4f} "
          f"| {s.get('p_2way', float('nan')):.4f} | {f(s['halves'][0])}, {f(s['halves'][1])} "
          f"| {f(s['absolute_mean_net_r'])} | {f(s['with_funding_mean_net_r'])} "
          f"| {f(s['neighbours']['K3'])} / {f(s['neighbours']['K12'])} "
          f"| {f(s['without_best_coin'])} ({s['best_coin']}) | **{s['verdict']}** |", "",
          "## Descriptive", "", "| trades | n | mean net R | mean excess R | win rate | random-walk win "
          "| median stop % |", "|---|---|---|---|---|---|---|"]
    def line(name: str, d: Dict[str, Any]) -> str:
        if not d["n"]:
            return f"| {name} | 0 | | | | | |"
        return (f"| {name} | {d['n']} | {f(d['mean_net_r'])} | {f(d['mean_excess_r'])} | {d['win_rate']:.1%} "
                f"| {d['random_walk_win']:.1%} | {d['median_stop_pct']:.2f} |")
    L_.append(line("all", res["all"]))
    for k, d in res["regime"].items():
        L_.append(line(k, d))
    for y, d in res["by_year"].items():
        L_.append(line(str(y), d))
    L_ += ["", f"Trades a week: {res['trades_per_week']:.1f}. SR entries made while the band strategy "
               f"held the same coin: {res['during_band_position']} of {res['all']['n']}."]
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1, default=str))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired", "mean", "se", "centred", "passed")},
                         indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

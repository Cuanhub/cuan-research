"""Buying market-wide hourly flushes (PREREG_flush_reversal.md): after an
hour in which at least 20% of coins fell 3% or more, buy those coins one
hour later and hold 24 hours. Confirmation 2024-01-01 to 2025-11-30.

    python -m research.backtest.experiments.flush_reversal --calibrate
    python -m research.backtest.experiments.flush_reversal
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

from research.backtest.experiments import band_uptrend as BU
from research.program import holdout as HO

ROOT = BU.ROOT
ARCHIVES = (ROOT / "cache" / "binance_1h", ROOT / "cache" / "binance_1h_rep")
RESULTS = ROOT / "results" / "flush_reversal"
PREREG = ROOT / "PREREG_flush_reversal.md"
H_MS = 3_600_000
WEEK_MS = 7 * 86_400_000


def _ms(s: str) -> int:
    return int(dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


TEST_START, TEST_END = _ms("2024-01-01"), HO.HOLDOUT_START_MS        # [start, end)
EXPLORE_START, EXPLORE_END = _ms("2020-01-01"), _ms("2024-01-01")
DROP = -0.03
BREADTH = 0.20
MIN_COINS = 10
HOLD = 24
TAKER_BPS = 4.32
HARSH_BPS = 14.32
FUNDING_BPS_DAY = 3.0
NEIGHBOURS: Dict[str, Dict[str, Any]] = {"drop2": {"drop": -0.02}, "drop4": {"drop": -0.04}, "hold12": {"hold": 12},
              "hold48": {"hold": 48}, "btc": {"instrument": "btc"}}
SEED = 20270300
NULL_SEED = 20270301
NULLS = 20
ALPHA = 0.05


# ------------------------------------------------------------------ data --
def load_panel(start_ms: int, end_ms: int, archives: Sequence[Path] = ARCHIVES
               ) -> Tuple[np.ndarray, List[str], np.ndarray]:
    """(hour times, coin names, closes [hour x coin]) on [start_ms, end_ms),
    every file checked against its manifest; NaN where a coin has no bar."""
    if end_ms > HO.HOLDOUT_START_MS:
        raise ValueError("the locked year is not loaded here")
    times = np.arange(start_ms, end_ms, H_MS, dtype=np.int64)
    cols: Dict[str, np.ndarray] = {}
    for arch in archives:
        man = json.loads((arch / "manifest.json").read_text())
        for coin, m in sorted(man["coins"].items()):
            if coin in cols:
                continue
            p = arch / f"{coin}.json"
            if hashlib.sha256(p.read_bytes()).hexdigest() != m["json_sha256"]:
                raise ValueError(f"{coin}: bars do not match the manifest")
            col = np.full(len(times), np.nan)
            for b in json.loads(p.read_text()):
                k = (b["t"] - start_ms) // H_MS
                if 0 <= k < len(times) and b["t"] == times[k]:
                    col[k] = b["c"]
            if np.isfinite(col).any():
                cols[coin] = col
    names = sorted(cols)
    return times, names, np.stack([cols[n] for n in names], axis=1)


# ---------------------------------------------------------------- trades --
def trades(times: np.ndarray, names: Sequence[str], C: np.ndarray, first_ms: int, end_ms: int,
           drop: float = DROP, breadth: float = BREADTH, min_coins: int = MIN_COINS, hold: int = HOLD,
           instrument: str = "flushed", cost_bps: float = TAKER_BPS) -> List[Dict[str, Any]]:
    """One row per trade: flush hour t (closing in [first_ms, end_ms)),
    entry at the close of t+1, exit at the close of t+1+hold."""
    with np.errstate(invalid="ignore", divide="ignore"):
        R = C[1:] / C[:-1] - 1.0
    R = np.vstack([np.full((1, C.shape[1]), np.nan), R])
    btc = list(names).index("BTC") if "BTC" in names else None
    out: List[Dict[str, Any]] = []
    busy_until = -1
    for t in range(1, len(times) - 1 - hold):
        if times[t] < first_ms or times[t + 1 + hold] >= end_ms:
            continue
        ok = np.isfinite(R[t])
        n = int(ok.sum())
        if n < min_coins:
            continue
        fl = ok & (R[t] <= drop)
        if fl.sum() < breadth * n:
            continue
        e = t + 1
        if e <= busy_until:
            continue
        x = e + hold
        cand = np.where(fl)[0].tolist() if instrument == "flushed" else ([btc] if btc is not None else [])
        pick = [j for j in cand if np.isfinite(C[e, j]) and np.isfinite(C[x, j])]
        if not pick:
            continue
        gross = float(np.mean([C[x, j] / C[e, j] - 1.0 for j in pick]))
        net = gross - 2 * cost_bps * 1e-4 - FUNDING_BPS_DAY * 1e-4 * hold / 24
        out.append({"t": int(times[t]), "entry_t": int(times[e]), "exit_t": int(times[x]),
                    "coins": len(pick), "breadth": float(fl.sum() / n), "gross": gross, "net": net})
        busy_until = x
    return out


def boot_one_sided(net: np.ndarray, weeks: np.ndarray, B: int = 10_000, seed: int = SEED
                   ) -> Dict[str, Any]:
    """Week-clustered bootstrap of the mean: one-sided p for mean > 0
    (centred on the observed mean) and the two-sided p."""
    if len(net) < 2:
        return {"mean": float(net.mean()) if len(net) else float("nan"), "p_one": 1.0, "p_two": 1.0,
                "ci": [float("nan"), float("nan")]}
    obs = float(net.mean())
    uw = np.unique(weeks)
    groups = [net[weeks == w] for w in uw]
    rng = np.random.default_rng(seed)
    d = np.empty(B)
    for b in range(B):
        pick = rng.integers(0, len(groups), len(groups))
        d[b] = np.concatenate([groups[i] for i in pick]).mean()
    c = d - obs
    p_one = (1 + int((c >= obs).sum())) / (B + 1)
    p_two = (1 + int((np.abs(c) >= abs(obs)).sum())) / (B + 1)
    lo, hi = np.percentile(d, [2.5, 97.5])
    return {"mean": obs, "p_one": float(p_one), "p_two": float(p_two), "ci": [float(lo), float(hi)]}


def decide(times: np.ndarray, names: Sequence[str], C: np.ndarray, first_ms: int, end_ms: int,
           B: int = 10_000, seed: int = SEED) -> Dict[str, Any]:
    tr = trades(times, names, C, first_ms, end_ms)
    net = np.asarray([x["net"] for x in tr])
    wk = np.asarray([x["t"] // WEEK_MS for x in tr])
    st = boot_one_sided(net, wk, B, seed)
    half = len(net) // 2
    harsh = trades(times, names, C, first_ms, end_ms, cost_bps=HARSH_BPS)
    nb = {k: trades(times, names, C, first_ms, end_ms, **kw) for k, kw in NEIGHBOURS.items()}
    nbm = {k: float(np.mean([x["net"] for x in v])) if v else float("nan") for k, v in nb.items()}
    if len(net):
        sums = {w: net[wk == w].sum() for w in np.unique(wk)}
        best = max(sums, key=lambda w: sums[w])
        wo = float(net[wk != best].mean()) if (wk != best).any() else float("nan")
    else:
        wo = float("nan")
    fin = lambda x: isinstance(x, float) and math.isfinite(x)   # noqa: E731
    m = st["mean"]
    checks = {"one_sided_p_below_0.05_positive": fin(m) and m > 0 and st["p_one"] < ALPHA,
              "positive_both_halves": half > 0 and bool(net[:half].mean() > 0) and bool(net[half:].mean() > 0),
              "positive_harsh": bool(harsh) and float(np.mean([x["net"] for x in harsh])) > 0,
              "neighbours_positive": all(fin(v) and v > 0 for v in nbm.values()),
              "positive_without_best_week": fin(wo) and wo > 0}
    verdict = ("edge" if all(checks.values()) else
               "wrong way" if fin(m) and m < 0 and st["p_two"] < ALPHA else "not established")
    return {"n": len(net), **st, "halves": [float(net[:half].mean()) if half else float("nan"),
                                            float(net[half:].mean()) if len(net) > half else float("nan")],
            "harsh_mean": float(np.mean([x["net"] for x in harsh])) if harsh else float("nan"),
            "neighbours": nbm, "without_best_week": wo, "checks": checks, "verdict": verdict,
            "trades": tr}


# ----------------------------------------------------------------- nulls --
def null_panel(seed: int, coins: int = 150, hours: int = 16_800) -> Tuple[np.ndarray, List[str], np.ndarray]:
    """Common-factor fat-tailed random walks: crashes hit many coins at once,
    and nothing reverses."""
    rng = np.random.default_rng(seed)
    def t3(size: Any, scale: float) -> np.ndarray:
        return np.asarray(rng.standard_t(3, size)) * scale / math.sqrt(3.0)
    m = t3(hours, 0.007)
    beta = rng.uniform(0.6, 1.4, coins)
    r = beta[None, :] * m[:, None] + t3((hours, coins), 0.006)
    r = np.clip(r, -0.5, 0.5)
    C = 100.0 * np.exp(np.cumsum(np.log1p(r), axis=0))
    names = ["BTC"] + [f"N{k}" for k in range(1, coins)]
    times = np.arange(hours, dtype=np.int64) * H_MS + TEST_START
    return times, names, C


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, B: int = 2000) -> Dict[str, Any]:
    runs = []
    for k in range(n):
        times, names, C = null_panel(NULL_SEED + k)
        res = decide(times, names, C, int(times[0]), int(times[-1]) + H_MS, B=B, seed=SEED + 100 + k)
        runs.append({"dataset": k, "n": res["n"], "mean_bps": res["mean"] * 1e4, "verdict": res["verdict"]})
        print(f"null {k}: n {res['n']} mean {res['mean'] * 1e4:+.1f} bps p1 {res['p_one']:.3f} "
              f"{res['verdict']}", flush=True)
    means = np.asarray([r["mean_bps"] for r in runs if math.isfinite(r["mean_bps"])])
    cost = -(2 * TAKER_BPS + FUNDING_BPS_DAY)
    se = float(means.std(ddof=1) / math.sqrt(len(means))) if len(means) > 1 else float("nan")
    centred = bool(math.isfinite(se) and abs(means.mean() - cost) <= 2.5 * se)
    fired = sum(r["verdict"] == "edge" for r in runs)
    return {"datasets": n, "fired": int(fired), "mean_bps": float(means.mean()), "se_bps": se,
            "expected_bps": cost, "centred": centred, "passed": bool(fired <= 2 and centred),
            "bootstrap_B": B, "prereg_sha256": prereg_sha(), "runs": runs}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_flush_reversal.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, C = load_panel(TEST_START - 31 * 86_400_000, TEST_END)
    res = decide(times, names, C, TEST_START, TEST_END)
    tr = res.pop("trades")
    HO.check_discovery(np.asarray([x["exit_t"] for x in tr]))
    et, en, EC = load_panel(EXPLORE_START, EXPLORE_END)
    ex = trades(et, en, EC, EXPLORE_START, EXPLORE_END)
    by_half: Dict[str, Dict[str, float]] = {}
    for x in tr:
        d = dt.datetime.fromtimestamp(x["t"] / 1000, dt.timezone.utc)
        k = f"{d.year}H{1 if d.month <= 6 else 2}"
        c = by_half.setdefault(k, {"n": 0, "gross": 0.0, "net": 0.0})
        c["n"] += 1
        c["gross"] += x["gross"]
        c["net"] += x["net"]
    for c in by_half.values():
        c["gross"] /= c["n"]
        c["net"] /= c["n"]
    months = (TEST_END - TEST_START) / (30.44 * 86_400_000)
    return {"prereg_sha256": prereg_sha(), "coins": len(names),
            "calibration": {k: cal[k] for k in ("datasets", "fired", "mean_bps", "se_bps", "expected_bps",
                                                "centred", "passed")},
            "FR1": res, "trades_per_month": len(tr) / months,
            "mean_coins_per_trade": float(np.mean([x["coins"] for x in tr])) if tr else None,
            "hit_rate": float(np.mean([x["net"] > 0 for x in tr])) if tr else None,
            "worst_trade": float(min(x["net"] for x in tr)) if tr else None,
            "by_half_year": by_half,
            "exploration_same_rule": {"n": len(ex), "mean_net": float(np.mean([x["net"] for x in ex])) if ex else None,
                                      "coins": len(en)},
            "trades": tr}


def render(res: Dict[str, Any]) -> str:
    def b(x: Any) -> str:
        return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x * 1e4:+.1f}"
    c, r = res["calibration"], res["FR1"]
    L_ = ["# Buying market-wide hourly flushes -- confirmation (2024-01-01 to 2025-11-30)", "",
          "Generated by `research/backtest/experiments/flush_reversal.py`. Pre-registration: "
          f"`PREREG_flush_reversal.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). {res['coins']} coins. "
          "The locked year was not loaded.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} synthetic common-factor fat-tailed panels: {c['fired']} 'edge' (pass needs <= 2); "
          f"mean net {c['mean_bps']:+.1f} bps (SE {c['se_bps']:.1f}) against {c['expected_bps']:+.1f} expected; "
          f"centred {c['centred']}. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test: FR1, mean net per trade (bps)", "",
          "| trades | mean net | 95% CI | one-sided p | halves | harsh | -2% / -4% | 12h / 48h | BTC only "
          "| without best week | verdict |", "|---|---|---|---|---|---|---|---|---|---|---|",
          f"| {r['n']} | {b(r['mean'])} | {b(r['ci'][0])} to {b(r['ci'][1])} | {r['p_one']:.4f} "
          f"| {b(r['halves'][0])}, {b(r['halves'][1])} | {b(r['harsh_mean'])} "
          f"| {b(r['neighbours']['drop2'])} / {b(r['neighbours']['drop4'])} "
          f"| {b(r['neighbours']['hold12'])} / {b(r['neighbours']['hold48'])} | {b(r['neighbours']['btc'])} "
          f"| {b(r['without_best_week'])} | **{r['verdict']}** |", "",
          "## Descriptive", "",
          f"Trades a month: {res['trades_per_month']:.1f}; coins per trade: {res['mean_coins_per_trade']}; "
          f"hit rate: {res['hit_rate']}; worst trade: {b(res['worst_trade'])} bps.", "",
          "| half-year | trades | gross bps | net bps |", "|---|---|---|---|"]
    for k, v in sorted(res["by_half_year"].items()):
        L_.append(f"| {k} | {v['n']} | {b(v['gross'])} | {b(v['net'])} |")
    e = res["exploration_same_rule"]
    L_ += ["", f"Exploration window (2020-2023), this exact rule, for comparison only: {e['n']} trades, "
               f"mean net {b(e['mean_net'])} bps ({e['coins']} coins)."]
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired", "mean_bps", "se_bps", "expected_bps",
                                              "centred", "passed")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

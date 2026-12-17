"""Idea #22: relative trend -- the live rule on each altcoin priced in BTC.

Pre-registered in research/backtest/PREREG_relative_trend.md; read that first.

    python -m research.backtest.experiments.relative_trend --calibrate
    python -m research.backtest.experiments.relative_trend
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import funding_crowding as FC
from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.program import holdout as HO

ROOT = T.ROOT
RESULTS = ROOT / "results" / "relative_trend"
PREREG = ROOT / "PREREG_relative_trend.md"
DAY_MS = T.DAY_MS
START = "2020-01-01"
HEDGE = "BTC"
TOP_N = 25
NEIGHBOUR_N = (15, 40)
LOOKBACKS = (14, 28, 56)
NEIGHBOUR_LB = ((10, 21, 42), (21, 42, 84))
HARSH_BPS = 14.32
MISSING_FUND_LONG = 3e-4          # a day, paid by a long with no funding record; shorts get 0
SEED = 20270801
NULL_SEED_A = 20270802
NULL_SEED_B = 20270804           # Amendment 1: 20270803's stage B failed; a fresh seed
NULLS_A = 200                    # Amendment 1: the null distribution the p-values come from
NULLS_B = 20
ALPHA = 0.05

Panel = Tuple[np.ndarray, List[str], np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]


# ------------------------------------------------------------------ data --
def discovery_panel(panel: Optional[Panel] = None) -> Panel:
    """The daily panel cut at 2025-11-30: no locked-year price is ever read."""
    times, names, O, H, L, C, QV = panel if panel is not None else WD.load()
    keep = times <= T.day_ms(HO.DISCOVERY_END)
    HO.check_discovery(times[keep][:-1] + DAY_MS)
    has = np.isfinite(C[keep]).any(axis=0)            # contracts listed only after the cut: gone
    cols = np.flatnonzero(has)
    return (times[keep], [names[j] for j in cols], O[keep][:, cols], H[keep][:, cols],
            L[keep][:, cols], C[keep][:, cols], QV[keep][:, cols])


# ----------------------------------------------------------------- books --
def ratio_features(C: np.ndarray, names: Sequence[str], lookbacks: Sequence[int] = LOOKBACKS
                   ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The live rule's features on each contract's close / BTC's close."""
    b = names.index(HEDGE)
    with np.errstate(invalid="ignore", divide="ignore"):
        R = C / C[:, [b]]
    R[:, b] = np.nan                                   # the hedge is never a pair
    return T.features(R, lookbacks)


def rt_weights(C: np.ndarray, QV: np.ndarray, names: Sequence[str],
               lookbacks: Sequence[int] = LOOKBACKS, n: int = TOP_N,
               drop: Sequence[str] = (), fixed: Optional[Sequence[str]] = None) -> np.ndarray:
    """Altcoin weights from the ratio signal over the day's universe (the n
    most-traded contracts other than BTC, or a fixed list), and BTC at minus
    their sum."""
    b = names.index(HEDGE)
    if fixed is not None:
        mask = WD.fixed(C, names, [c for c in fixed if c != HEDGE])
    else:
        q = QV.copy()
        for c in (HEDGE, *drop):
            q[:, names.index(c)] = np.nan
        mask = WD.universe(C, q, n)
    W = WD.targets(ratio_features(C, names, lookbacks), mask)
    W[:, b] = 0.0
    W[:, b] = -W.sum(axis=1)
    return W


def ten_weights(C: np.ndarray, names: Sequence[str]) -> np.ndarray:
    return WD.targets(T.features(C), WD.fixed(C, names, WD.TEN))


@contextmanager
def _costs(harsh: bool) -> Iterator[None]:
    old = (X.PASS_COST_BPS, X.FUND_LONG_BPS)
    try:
        X.PASS_COST_BPS = HARSH_BPS if harsh else T.COST_BPS
        X.FUND_LONG_BPS = 0.0                          # actual funding is booked below
        yield
    finally:
        X.PASS_COST_BPS, X.FUND_LONG_BPS = old


def paid_funding(expo: np.ndarray, f: np.ndarray) -> Tuple[np.ndarray, int]:
    """(funding paid per row, coin-days held without a record). A long pays
    the day's settled rate, a short receives it; with no record a long pays
    MISSING_FUND_LONG and a short gets nothing."""
    known = np.isfinite(f)
    paid = np.where(known, expo * np.nan_to_num(f),
                    np.where(expo > 0, expo * MISSING_FUND_LONG, 0.0))
    return paid.sum(axis=1), int(((expo != 0) & ~known).sum())


def run_book(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, W: np.ndarray,
             rows: np.ndarray, F: np.ndarray, harsh: bool = False) -> Dict[str, Any]:
    """The live engine on weights W over decision rows, with actual funding:
    row t's position is held through day t+1 and pays F[t+1]."""
    rule = X.harsh(X.BASE) if harsh else X.BASE
    with _costs(harsh):
        r = X.run(rule, rows, O[None], H[None], L[None], C[None], W[None], keep_expo=True)
    expo = r["expo"][0]
    fund, missing = paid_funding(expo, F[rows + 1])
    with np.errstate(invalid="ignore", divide="ignore"):
        nxt = C[rows + 1] / C[rows] - 1.0
    leg = np.nan_to_num(expo * nxt)
    return {"net": r["net"][0] - fund, "gross": r["gross"][0], "cost": r["cost"][0],
            "funding": -fund, "expo": expo, "leg_pnl": leg.sum(axis=0),
            "long_leg": np.where(expo > 0, leg, 0.0).sum(axis=0),
            "short_leg": np.where(expo < 0, leg, 0.0).sum(axis=0),
            "missing_funding_days": missing}


# ------------------------------------------------------------------ test --
def mc_p(obs: float, dist: Sequence[float]) -> float:
    """Two-sided Monte Carlo p against the trend-free distribution: the share
    of archives at least as far from its mean as the observation (+1)."""
    d = np.asarray(dist, dtype=float)
    m = float(d.mean())
    return (1 + int((np.abs(d - m) >= abs(obs - m)).sum())) / (len(d) + 1)


def null_range(dist: Sequence[float]) -> List[float]:
    return [float(x) for x in np.percentile(np.asarray(dist, dtype=float), [2.5, 97.5])]


def holm(ps: Dict[str, float]) -> Dict[str, float]:
    order = sorted(ps, key=lambda k: ps[k])
    m, run, out = len(order), 0.0, {}
    for i, k in enumerate(order):
        run = max(run, min(1.0, (m - i) * ps[k]))
        out[k] = run
    return out


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           F: np.ndarray, times: np.ndarray, names: Sequence[str],
           null_dist: Mapping[str, Sequence[float]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The registered tests (Amendment 1: Monte Carlo p against stage A's
    trend-free distribution) and decisions for RT1 and RT2."""
    W_rt, W_ten = rt_weights(C, QV, names), ten_weights(C, names)
    rows = WD.discovery_days(times, W_rt, W_ten)
    half = len(rows) // 2

    def book(W: np.ndarray, harsh: bool = False) -> Dict[str, Any]:
        return run_book(O, H, L, C, W, rows, F, harsh)

    rt, ten = book(W_rt), book(W_ten)
    mix = 0.5 * (rt["net"] + ten["net"])
    s1, d2 = T.sharpe(rt["net"]), T.sharpe(mix) - T.sharpe(ten["net"])
    t1: Dict[str, Any] = {"sharpe": s1, "offset": float(np.mean(null_dist["RT1"])), "p": mc_p(s1, null_dist["RT1"]),
          "null_range": null_range(null_dist["RT1"])}
    t2: Dict[str, Any] = {"diff": d2, "offset": float(np.mean(null_dist["RT2"])), "p": mc_p(d2, null_dist["RT2"]),
          "null_range": null_range(null_dist["RT2"])}
    adj = holm({"RT1": t1["p"], "RT2": t2["p"]})
    rt_h, ten_h = book(W_rt, True)["net"], book(W_ten, True)["net"]
    nb_lb = {"/".join(map(str, lb)): book(rt_weights(C, QV, names, lb))["net"] for lb in NEIGHBOUR_LB}
    nb_n = {f"N{n}": book(rt_weights(C, QV, names, n=n))["net"] for n in NEIGHBOUR_N}
    b = names.index(HEDGE)
    alt_pnl = rt["leg_pnl"].copy()
    alt_pnl[b] = -np.inf
    best = names[int(np.argmax(alt_pnl))]
    wo = book(rt_weights(C, QV, names, drop=(best,)))["net"]

    def sh(x: np.ndarray) -> float:
        return T.sharpe(x)

    def dsh(a: np.ndarray, c: np.ndarray) -> float:
        return T.sharpe(a) - T.sharpe(c)

    r1: Dict[str, Any] = {**t1, "p_holm": adj["RT1"],
                          "halves": [sh(rt["net"][:half]), sh(rt["net"][half:])],
                          "harsh": sh(rt_h), "neighbours": {**{k: sh(v) for k, v in nb_lb.items()},
                                                            **{k: sh(v) for k, v in nb_n.items()}},
                          "best_alt": best, "without_best": sh(wo)}
    r1["checks"] = {
        "holm_p_below_0.05_above_offset_and_zero": bool(adj["RT1"] < ALPHA and t1["sharpe"] > t1["offset"]
                                                         and t1["sharpe"] > 0),
        "positive_in_both_halves": all(x > 0 for x in r1["halves"]),
        "positive_under_harsh_costs": r1["harsh"] > 0,
        "all_four_neighbours_positive": all(x > 0 for x in r1["neighbours"].values()),
        "positive_without_best_alt": r1["without_best"] > 0}
    r1["verdict"] = ("edge" if all(r1["checks"].values()) else
                     "worse" if adj["RT1"] < ALPHA and t1["sharpe"] < t1["offset"] else "not established")
    r2: Dict[str, Any] = {**t2, "p_holm": adj["RT2"],
                          "sharpe_mix": sh(mix), "sharpe_ten": sh(ten["net"]),
                          "halves": [dsh(mix[:half], ten["net"][:half]), dsh(mix[half:], ten["net"][half:])],
                          "harsh": dsh(0.5 * (rt_h + ten_h), ten_h),
                          "neighbours": {k: dsh(0.5 * (v + ten["net"]), ten["net"]) for k, v in nb_lb.items()}}
    r2["checks"] = {
        "holm_p_below_0.05_above_offset_and_zero": bool(adj["RT2"] < ALPHA and t2["diff"] > t2["offset"]
                                                         and t2["diff"] > 0),
        "positive_in_both_halves": all(x > 0 for x in r2["halves"]),
        "positive_under_harsh_costs": r2["harsh"] > 0,
        "both_lookback_neighbours_positive": all(x > 0 for x in r2["neighbours"].values())}
    r2["verdict"] = ("better" if all(r2["checks"].values()) else
                     "worse" if adj["RT2"] < ALPHA and t2["diff"] < t2["offset"] else "not established")
    return {"RT1": r1, "RT2": r2}, {"rows": rows, "rt": rt, "ten": ten, "mix": mix, "W_rt": W_rt}


# ----------------------------------------------------------- calibration --
def null_stats(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
               F: np.ndarray, times: np.ndarray, names: Sequence[str]) -> Dict[str, float]:
    W_rt, W_ten = rt_weights(C, QV, names), ten_weights(C, names)
    rows = WD.discovery_days(times, W_rt, W_ten)
    rt = run_book(O, H, L, C, W_rt, rows, F)["net"]
    ten = run_book(O, H, L, C, W_ten, rows, F)["net"]
    return {"RT1": T.sharpe(rt), "RT2": T.sharpe(0.5 * (rt + ten)) - T.sharpe(ten),
            "TEN": T.sharpe(ten)}


def calibrate(n_a: int = NULLS_A, n_b: int = NULLS_B) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = discovery_panel()
    F = FC.daily_funding(times, names)
    rng_a = np.random.default_rng(NULL_SEED_A)
    stage_a: List[Dict[str, float]] = []
    for k in range(n_a):
        s = null_stats(*X.null_ohlc(O, H, L, C, rng_a), QV, F, times, names)
        stage_a.append(s)
        print(f"stage A null {k}: " + " ".join(f"{h} {v:+.3f}" for h, v in s.items()), flush=True)
    dist = {h: [s[h] for s in stage_a] for h in ("RT1", "RT2")}
    rng_b = np.random.default_rng(NULL_SEED_B)
    runs: List[Dict[str, Any]] = []
    for k in range(n_b):
        On, Hn, Ln, Cn = X.null_ohlc(O, H, L, C, rng_b)
        dec, _ = decide(On, Hn, Ln, Cn, QV, F, times, names, dist)
        runs.append({"dataset": k, "RT1": {"verdict": dec["RT1"]["verdict"], "sharpe": dec["RT1"]["sharpe"],
                                           "p_holm": dec["RT1"]["p_holm"]},
                     "RT2": {"verdict": dec["RT2"]["verdict"], "diff": dec["RT2"]["diff"],
                             "p_holm": dec["RT2"]["p_holm"]}})
        print(f"stage B null {k}: RT1 {dec['RT1']['verdict']} {dec['RT1']['sharpe']:+.3f} "
              f"p {dec['RT1']['p_holm']:.3f} | RT2 {dec['RT2']['verdict']} {dec['RT2']['diff']:+.3f} "
              f"p {dec['RT2']['p_holm']:.3f}", flush=True)
    fired = sum(r["RT1"]["verdict"] == "edge" or r["RT2"]["verdict"] == "better" for r in runs)
    worse = sum(r["RT1"]["verdict"] == "worse" or r["RT2"]["verdict"] == "worse" for r in runs)
    return {"datasets": n_b, "fired": int(fired), "fired_worse": int(worse), "passed": bool(fired <= 2),
            "offsets": {h: float(np.mean(v)) for h, v in dist.items()},
            "offset_se": {h: float(np.std(v, ddof=1) / math.sqrt(len(v))) for h, v in dist.items()},
            "null_range": {h: null_range(v) for h, v in dist.items()},
            "stage_a": {"seed": NULL_SEED_A, "archives": n_a, "stats": stage_a},
            "stage_b": {"seed": NULL_SEED_B, "runs": runs},
            "prereg_sha256": prereg_sha()}


# ------------------------------------------------------------- real run --
def stats(x: np.ndarray) -> Dict[str, float]:
    return {"return_pct_yr": float(x.mean() * 365 * 100), "vol_pct": float(x.std(ddof=1) * math.sqrt(365) * 100),
            "sharpe": T.sharpe(x), "worst_drawdown_pct": X.fixed_drawdown(x) * 100}


def describe(times: np.ndarray, names: Sequence[str], O: np.ndarray, H: np.ndarray, L: np.ndarray,
             C: np.ndarray, F: np.ndarray, ctx: Dict[str, Any]) -> Dict[str, Any]:
    rows, rt, ten, mix = ctx["rows"], ctx["rt"], ctx["ten"], ctx["mix"]
    yrs = (times[rows] + DAY_MS).astype("datetime64[ms]").astype("datetime64[Y]").astype(int) + 1970
    b = names.index(HEDGE)
    years = len(rows) / 365.0
    leg = rt["leg_pnl"]
    alts = [(names[j], float(leg[j])) for j in range(len(names)) if j != b and leg[j] != 0]
    alts.sort(key=lambda kv: kv[1], reverse=True)
    expo = rt["expo"]
    held = (expo[:, [j for j in range(len(names)) if j != b]] != 0).sum(axis=1)
    hind = run_book(O, H, L, C, rt_weights(C, np.ones_like(C), names, fixed=WD.TEN), rows, F)["net"]
    return {
        "days": int(len(rows)), "first_pnl_day": T.iso(int(times[rows[0]] + DAY_MS)),
        "RT": stats(rt["net"]), "TEN": stats(ten["net"]), "MIX": stats(mix),
        "RT_gross_pct_yr": float(rt["gross"].sum() / years * 100),
        "RT_cost_pct_yr": float(-rt["cost"].sum() / years * 100),
        "RT_funding_pct_yr": float(rt["funding"].sum() / years * 100),
        "RT_turnover_x_yr": float(rt["cost"].sum() / (T.COST_BPS / 1e4) / years),
        "RT_missing_funding_coin_days": rt["missing_funding_days"],
        "TEN_funding_pct_yr": float(ten["funding"].sum() / years * 100),
        "RT_btc_leg_pct_yr": float(leg[b] / years * 100),
        "RT_alt_legs_pct_yr": float((leg.sum() - leg[b]) / years * 100),
        "RT_alt_long_pct_yr": float((rt["long_leg"].sum() - rt["long_leg"][b]) / years * 100),
        "RT_alt_short_pct_yr": float((rt["short_leg"].sum() - rt["short_leg"][b]) / years * 100),
        "RT_mean_alts_held": float(held.mean()),
        "correlation_RT_TEN": float(np.corrcoef(rt["net"], ten["net"])[0, 1]),
        "by_year_pct": {int(y): {"RT": float(rt["net"][yrs == y].sum() * 100),
                                 "TEN": float(ten["net"][yrs == y].sum() * 100),
                                 "MIX": float(mix[yrs == y].sum() * 100)} for y in sorted(set(yrs.tolist()))},
        "top_alts_pct": alts[:5], "bottom_alts_pct": alts[-5:],
        "hindsight_ten_alts": stats(hind)}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_relative_trend.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = discovery_panel()
    F = FC.daily_funding(times, names)
    dist = {h: [st[h] for st in cal["stage_a"]["stats"]] for h in ("RT1", "RT2")}
    dec, ctx = decide(O, H, L, C, QV, F, times, names, dist)
    return {"prereg_sha256": prereg_sha(), "integrity": WD.integrity(O, H, L, C, names),
            "calibration": {**{k: cal[k] for k in ("datasets", "fired", "fired_worse", "passed",
                                                   "offsets", "offset_se", "null_range")},
                            "archives_a": cal["stage_a"]["archives"]},
            "verdicts": dec, "describe": describe(times, names, O, H, L, C, F, ctx)}


# ---------------------------------------------------------------- report --
def render(res: Dict[str, Any]) -> str:
    f = X._f
    c, v, d = res["calibration"], res["verdicts"], res["describe"]
    r1, r2 = v["RT1"], v["RT2"]
    L_ = ["# Relative trend: altcoins priced in BTC -- results", "",
          "Generated by `research/backtest/experiments/relative_trend.py`. Pre-registration: "
          f"`PREREG_relative_trend.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Idea #22; P&L days "
          f"{d['first_pnl_day']} to 2025-11-30 ({d['days']}); the locked year untouched.", "",
          "## Null calibration (run first)", "",
          f"Stage A ({c['archives_a']} trend-free archives with drift; Amendment 1) gives the offsets: "
          f"RT1 Sharpe {f(c['offsets']['RT1'], 3)} "
          f"(se {f(c['offset_se']['RT1'], 3, False)}), RT2 difference {f(c['offsets']['RT2'], 3)} "
          f"(se {f(c['offset_se']['RT2'], 3, False)}). Stage B: {c['fired']} of {c['datasets']} fresh nulls "
          f"produced an 'edge'/'better' (pass needs <= 2), {c['fired_worse']} a 'worse'. "
          f"**{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests", "",
          "| hypothesis | statistic | offset | trend-free 95% range | p (Monte Carlo) | Holm p | halves | harsh "
          "| neighbours | other | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|",
          f"| RT1 relative trend alone | Sharpe {f(r1['sharpe'])} | {f(r1['offset'])} | {f(r1['null_range'][0])} to "
          f"{f(r1['null_range'][1])} | {r1['p']:.4f} | {r1['p_holm']:.4f} | {f(r1['halves'][0])}, {f(r1['halves'][1])} "
          f"| {f(r1['harsh'])} | " + ", ".join(f"{k} {f(x)}" for k, x in r1["neighbours"].items())
          + f" | without {r1['best_alt']} {f(r1['without_best'])} | **{r1['verdict']}** |",
          f"| RT2 mix vs the live book | Sharpe diff {f(r2['diff'])} ({f(r2['sharpe_mix'])} vs "
          f"{f(r2['sharpe_ten'])}) | {f(r2['offset'])} | {f(r2['null_range'][0])} to {f(r2['null_range'][1])} | {r2['p']:.4f} "
          f"| {r2['p_holm']:.4f} | {f(r2['halves'][0])}, {f(r2['halves'][1])} | {f(r2['harsh'])} | "
          + ", ".join(f"{k} {f(x)}" for k, x in r2["neighbours"].items()) + f" | | **{r2['verdict']}** |",
          "", "## The books (descriptive)", "",
          "| book | return %/yr | vol % | Sharpe | worst drawdown % |", "|---|---|---|---|---|"]
    for k in ("RT", "TEN", "MIX"):
        s = d[k]
        L_.append(f"| {k} | {f(s['return_pct_yr'], 1)} | {f(s['vol_pct'], 1, False)} | {f(s['sharpe'])} "
                  f"| {f(s['worst_drawdown_pct'], 1)} |")
    h = d["hindsight_ten_alts"]
    L_.append(f"| RT on the ten's altcoins (hindsight universe) | {f(h['return_pct_yr'], 1)} "
              f"| {f(h['vol_pct'], 1, False)} | {f(h['sharpe'])} | {f(h['worst_drawdown_pct'], 1)} |")
    L_ += ["", f"- RT: gross {f(d['RT_gross_pct_yr'], 1)}%/yr, costs {f(d['RT_cost_pct_yr'], 1)}%/yr, "
           f"funding {f(d['RT_funding_pct_yr'], 1)}%/yr (TEN's funding {f(d['TEN_funding_pct_yr'], 1)}%/yr); "
           f"turnover {d['RT_turnover_x_yr']:.0f}x a year; {d['RT_mean_alts_held']:.1f} altcoin pairs held on "
           f"average; {d['RT_missing_funding_coin_days']} held coin-days without a funding record.",
           f"- RT's legs, gross %/yr: altcoins {f(d['RT_alt_legs_pct_yr'], 1)} (long {f(d['RT_alt_long_pct_yr'], 1)}, "
           f"short {f(d['RT_alt_short_pct_yr'], 1)}), the BTC hedge {f(d['RT_btc_leg_pct_yr'], 1)}.",
           f"- Daily correlation of RT with TEN: {f(d['correlation_RT_TEN'])}.",
           "- Top altcoins by leg P&L, % of capital over the period: "
           + ", ".join(f"{n} {f(x * 100, 1)}" for n, x in d["top_alts_pct"]) + "; bottom: "
           + ", ".join(f"{n} {f(x * 100, 1)}" for n, x in d["bottom_alts_pct"]) + ".",
           "", "| year | RT % | TEN % | MIX % |", "|---|---|---|---|"]
    for y, r in d["by_year_pct"].items():
        L_.append(f"| {y} | {f(r['RT'], 1)} | {f(r['TEN'], 1)} | {f(r['MIX'], 1)} |")
    L_.append("")
    return "\n".join(L_)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired", "fired_worse", "passed", "offsets",
                                              "offset_se")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

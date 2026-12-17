"""Idea #24: do CME weekend "gaps" fill, and does fading them pay?

Pre-registered in research/backtest/PREREG_cme_gap.md; read that first.

    python -m research.backtest.experiments.cme_gap --calibrate
    python -m research.backtest.experiments.cme_gap
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import numpy as np

from research.backtest.experiments import market_profile as MP
from research.backtest.experiments import session_intraday as SI
from research.backtest.experiments import trend_exits as X
from research.program import holdout as HO

ROOT = SI.ROOT
RESULTS = ROOT / "results" / "cme_gap"
PREREG = ROOT / "PREREG_cme_gap.md"
CT = ZoneInfo("America/Chicago")
BAR_MS = SI.BAR_MS
COINS = ("BTC", "ETH")
ETH_FROM = date(2021, 2, 8)              # CME ether futures listed
FIRST_FRIDAY = date(2020, 1, 3)
MIN_GAP = 0.005
STOP_MULT = 1.0
NEIGHBOUR_MULTS = (0.5, 2.0)
LAST12_FROM = date(2024, 12, 1)
SEED = 20271001
NULL_SEED = 20271002
NULLS = 20
BOOT_B = 10_000
BLOCK = 4
ALPHA = 0.05
BASE = MP.Rule("CG1", "cg", "CT")
HARSH = replace(BASE, name="CG1_harsh", slip_mult=2.0, through_bps=5.0)


# -------------------------------------------------------------- weekends --
def ct_ms(d: date, hh: int) -> int:
    return int(datetime(d.year, d.month, d.day, hh, 0, tzinfo=CT).timestamp() * 1000)


def weekends(first: date = FIRST_FRIDAY, weeks: int = 1) -> List[Tuple[date, int, int, int]]:
    """(Friday, Friday 16:00 CT, Sunday 17:00 CT, the window's end) for every
    weekend whose window (`weeks` long) ends before the locked year."""
    out: List[Tuple[date, int, int, int]] = []
    f = first
    while True:
        fri, sun = ct_ms(f, 16), ct_ms(f + timedelta(days=2), 17)
        end = ct_ms(f + timedelta(days=7 * weeks), 16)
        if end > HO.HOLDOUT_START_MS:
            return out
        out.append((f, fri, sun, end))
        f += timedelta(days=7)


def bars_between(a: np.ndarray, start_ms: int, end_ms: int) -> Optional[np.ndarray]:
    """[n x 5] bars opening in [start_ms, end_ms), or None if any is missing."""
    t = a[:, 0].astype(np.int64)
    i, j = int(np.searchsorted(t, start_ms)), int(np.searchsorted(t, end_ms))
    n = (end_ms - start_ms) // BAR_MS
    if j - i != n or i >= len(t) or t[i] != start_ms:
        return None
    return a[i:j, 1:6]


def friday_close(a: np.ndarray, fri_ms: int) -> float:
    """Close of the 5m bar ending at Friday 16:00 CT, or NaN."""
    t = a[:, 0].astype(np.int64)
    i = int(np.searchsorted(t, fri_ms - BAR_MS))
    return float(a[i, 4]) if i < len(t) and t[i] == fri_ms - BAR_MS else float("nan")


def coin_live(coin: str, fri: date) -> bool:
    return coin != "ETH" or fri >= ETH_FROM


# ----------------------------------------------------------------- trade --
def trade(rule: MP.Rule, coin: str, k: int, pf: float, x: np.ndarray, mult: float = STOP_MULT
          ) -> Tuple[Optional[MP.Trade], str]:
    """Fade the gap at the reopen: target Friday's close, stop mult x |gap|
    beyond the entry, time exit at the window's last close."""
    ps = float(x[0, 0])
    g = ps / pf - 1.0
    if abs(g) < MIN_GAP:
        return None, "small gap"
    side = -1 if g > 0 else 1
    stop = ps * (1 + np.sign(g) * mult * abs(g))
    return MP._settle(rule, coin, k, side, ps, float(stop), pf, x, 0, limit=False)


def run(rule: MP.Rule, bars: Dict[str, np.ndarray], wk: Sequence[Tuple[date, int, int, int]],
        mult: float = STOP_MULT) -> Dict[str, Any]:
    trades: Dict[str, List[MP.Trade]] = {c: [] for c in bars}
    skips: Dict[str, int] = {}
    for c, a in bars.items():
        for k, (f, fri, sun, end) in enumerate(wk):
            if not coin_live(c, f):
                continue
            pf, x = friday_close(a, fri), bars_between(a, sun, end)
            if not math.isfinite(pf) or x is None:
                skips["missing bars"] = skips.get("missing bars", 0) + 1
                continue
            t, why = trade(rule, c, k, pf, x, mult)
            if t is None:
                skips[why] = skips.get(why, 0) + 1
            else:
                trades[c].append(t)
    return {"trades": trades, "skips": skips}


def weekly(trades: Dict[str, List[MP.Trade]], n: int) -> Tuple[np.ndarray, np.ndarray]:
    return MP.daily(trades, n)


# ------------------------------------------------------------------ test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def _mean(trades: Sequence[MP.Trade]) -> float:
    return float(np.mean([t.net_r for t in trades])) if trades else float("nan")


def decide(bars: Dict[str, np.ndarray], wk: Sequence[Tuple[date, int, int, int]], seed: int,
           B: int = BOOT_B) -> Dict[str, Any]:
    n = len(wk)
    base = run(BASE, bars, wk)
    idx, d = weekly(base["trades"], n)
    if len(d) < 2:
        return {"verdict": "not established", "weekends": int(len(d)), "mean_net_r": float("nan"),
                "p": float("nan"), "checks": {}, "base": base}
    t = X.boot_diff(d, B=B, block=BLOCK, seed=seed)
    mean = t["mean_bps_day"] / 1e4
    half = len(d) // 2
    last = np.asarray([wk[i][0] >= LAST12_FROM for i in idx], dtype=bool)
    harsh = weekly(run(HARSH, bars, wk)["trades"], n)[1]
    nb = {f"stop_{m:g}x": weekly(run(BASE, bars, wk, m)["trades"], n)[1] for m in NEIGHBOUR_MULTS}
    single = {c: _mean(base["trades"][c]) for c in bars}
    checks = {
        "p_below_0.05_and_positive": bool(t["p"] < ALPHA and mean > 0),
        "positive_in_both_halves": bool(d[:half].mean() > 0 and d[half:].mean() > 0),
        "positive_last_12_months": bool(last.any() and d[last].mean() > 0),
        "positive_under_harsh_fills": bool(len(harsh) and harsh.mean() > 0),
        "both_neighbours_positive": all(len(v) and v.mean() > 0 for v in nb.values()),
        "positive_for_btc_and_eth_alone": all(v > 0 for v in single.values())}
    verdict = ("edge" if all(checks.values()) else
               "loses" if t["p"] < ALPHA and mean < 0 else "not established")
    return {"verdict": verdict, "weekends": int(len(d)), "mean_net_r": mean,
            "ci_r": [t["ci_lo_bps_day"] / 1e4, t["ci_hi_bps_day"] / 1e4], "p": t["p"],
            "halves_r": [float(d[:half].mean()), float(d[half:].mean())],
            "last_12m_r": float(d[last].mean()) if last.any() else float("nan"),
            "harsh_r": float(harsh.mean()) if len(harsh) else float("nan"),
            "neighbours_r": {k: float(v.mean()) if len(v) else float("nan") for k, v in nb.items()},
            "single_coin_r": single, "checks": checks, "base": base}


def fill_rates(bars: Dict[str, np.ndarray], min_gap: float = MIN_GAP) -> Dict[str, float]:
    """The claim: the share of gaps (|g| >= min_gap) whose Friday close is
    touched within one week and within four weeks of the reopen."""
    out: Dict[str, float] = {}
    for weeks in (1, 4):
        hit = tot = 0
        for c, a in bars.items():
            for f, fri, sun, end in weekends(weeks=weeks):
                if not coin_live(c, f):
                    continue
                pf, x = friday_close(a, fri), bars_between(a, sun, end)
                if not math.isfinite(pf) or x is None:
                    continue
                g = float(x[0, 0]) / pf - 1.0
                if abs(g) < min_gap:
                    continue
                tot += 1
                hit += int((x[:, 2] <= pf).any() if g > 0 else (x[:, 1] >= pf).any())
        out[f"within_{weeks}w"] = hit / tot if tot else float("nan")
        out[f"n_{weeks}w"] = float(tot)
    return out


def load() -> Dict[str, np.ndarray]:
    bars = MP.cut(SI.load(SI.ARCHIVE, COINS))
    HO.check_discovery(np.concatenate([a[:, 0] for a in bars.values()]).astype(np.int64))
    return bars


def calibrate(n: int = NULLS, seed: int = NULL_SEED) -> Dict[str, Any]:
    bars = load()
    wk = weekends()
    rng = np.random.default_rng(seed)
    runs = []
    for k in range(n):
        nb = SI.null_bars(bars, rng)
        dec = decide(nb, wk, SEED + 100 + k)
        fr = fill_rates(nb)
        runs.append({"dataset": k, "verdict": dec["verdict"], "mean_net_r": dec["mean_net_r"], "p": dec["p"],
                     "fills": fr, "fills_all": fill_rates(nb, 0.0)})
        print(f"null {k}: {dec['verdict']} mean {dec['mean_net_r']:+.3f} R p {dec['p']:.3f} "
              f"fill 1w {fr['within_1w']:.1%} 4w {fr['within_4w']:.1%}", flush=True)
    fired = sum(r["verdict"] == "edge" for r in runs)
    return {"datasets": n, "fired": int(fired), "fired_loses": int(sum(r["verdict"] == "loses" for r in runs)),
            "passed": bool(fired <= 2),
            "mechanical_mean_r": float(np.mean([r["mean_net_r"] for r in runs])),
            "runs": runs, "prereg_sha256": prereg_sha(), "seed": seed}


def describe(dec: Dict[str, Any], wk: Sequence[Tuple[date, int, int, int]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"skips": dec["base"]["skips"]}
    for c, ts in dec["base"]["trades"].items():
        if not ts:
            continue
        r = np.asarray([t.net_r for t in ts])
        g = np.asarray([t.gross_r for t in ts])
        side = np.asarray([t.side for t in ts])
        yrs = np.asarray([wk[t.day][0].year for t in ts])
        ex = [t.exit for t in ts]
        out[c] = {"trades": int(len(ts)), "win_rate": float((r > 0).mean()), "mean_net_r": float(r.mean()),
                  "mean_gross_r": float(g.mean()), "exits": {e: ex.count(e) for e in ("stop", "target", "time")},
                  "after_gap_up_r": float(r[side < 0].mean()) if (side < 0).any() else float("nan"),
                  "after_gap_down_r": float(r[side > 0].mean()) if (side > 0).any() else float("nan"),
                  "by_year_r": {int(y): float(r[yrs == y].mean()) for y in sorted(set(yrs.tolist()))}}
    return out


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_cme_gap.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    bars = load()
    wk = weekends()
    dec = decide(bars, wk, SEED)
    nf = {k: [r["fills"][k] for r in cal["runs"]] for k in ("within_1w", "within_4w")}
    nfa = {k: [r["fills_all"][k] for r in cal["runs"]] for k in ("within_1w", "within_4w")}
    res = {"prereg_sha256": prereg_sha(), "weekends": len(wk),
           "calibration": {k: cal[k] for k in ("datasets", "fired", "fired_loses", "passed", "mechanical_mean_r")},
           "CG1": {k: v for k, v in dec.items() if k != "base"},
           "fills": {"real": fill_rates(bars), "real_all": fill_rates(bars, 0.0),
                     "nulls": {k: {"mean": float(np.mean(v)), "min": float(np.min(v)), "max": float(np.max(v))}
                               for k, v in nf.items()},
                     "nulls_all": {k: {"mean": float(np.mean(v)), "min": float(np.min(v)), "max": float(np.max(v))}
                                   for k, v in nfa.items()}},
           "describe": describe(dec, wk)}
    return res


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c, v, fl = res["calibration"], res["CG1"], res["fills"]
    L_ = ["# CME weekend gaps -- results", "",
          "Generated by `research/backtest/experiments/cme_gap.py`. Pre-registration: `PREREG_cme_gap.md` "
          f"(SHA-256 `{res['prereg_sha256'][:16]}...`). Idea #24; {res['weekends']} weekends 2020-01 to 2025-11; "
          "the locked year untouched.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} direction-free archives: {c['fired']} produced an 'edge' (pass needs <= 2), "
          f"{c['fired_loses']} a 'loses'; mean net R a weekend on the nulls {f(c['mechanical_mean_r'], 3)}. "
          f"**{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test (CG1: fade gaps of at least 0.5% at the reopen)", "",
          "| statistic | value |", "|---|---|",
          f"| mean net R a weekend | {f(v['mean_net_r'], 3)} ({v['weekends']} weekends) |",
          f"| 95% CI | {f(v['ci_r'][0], 3)} to {f(v['ci_r'][1], 3)} |",
          f"| p | {v['p']:.4f} |",
          f"| halves | {f(v['halves_r'][0], 3)}, {f(v['halves_r'][1], 3)} |",
          f"| last 12 months | {f(v['last_12m_r'], 3)} |",
          f"| harsh fills | {f(v['harsh_r'], 3)} |",
          "| neighbours | " + ", ".join(f"{k} {f(x, 3)}" for k, x in v["neighbours_r"].items()) + " |",
          "| BTC alone / ETH alone | " + " / ".join(f"{f(x, 3)}" for x in v["single_coin_r"].values()) + " |",
          f"| **verdict** | **{v['verdict']}** |", "",
          "## The claim as a probability (descriptive)", "",
          "| gaps | fill within | real | nulls (mean, range) |", "|---|---|---|---|"]
    for lab, real, nul in (("at least 0.5%", fl["real"], fl["nulls"]), ("all", fl["real_all"], fl["nulls_all"])):
        for w in ("1w", "4w"):
            n_ = nul[f"within_{w}"]
            L_.append(f"| {lab} (n {int(real[f'n_{w}'])}) | {w} | {real[f'within_{w}']:.1%} | "
                      f"{n_['mean']:.1%} ({n_['min']:.1%} to {n_['max']:.1%}) |")
    L_ += ["", "## Per coin (descriptive)", "",
           "| coin | trades | win rate | mean net R | mean gross R | stop / target / time | after gap up | after gap down |",
           "|---|---|---|---|---|---|---|---|"]
    for cn in COINS:
        r = res["describe"].get(cn)
        if not r:
            continue
        e = r["exits"]
        L_.append(f"| {cn} | {r['trades']} | {r['win_rate']:.0%} | {f(r['mean_net_r'], 3)} | {f(r['mean_gross_r'], 3)} "
                  f"| {e['stop']} / {e['target']} / {e['time']} | {f(r['after_gap_up_r'], 3)} | {f(r['after_gap_down_r'], 3)} |")
    L_ += ["", "Skipped: " + ", ".join(f"{k} {n}" for k, n in sorted(res["describe"]["skips"].items())), ""]
    return "\n".join(L_)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired", "fired_loses", "passed", "mechanical_mean_r")},
                         indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

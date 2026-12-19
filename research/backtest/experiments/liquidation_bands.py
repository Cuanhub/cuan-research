"""Liquidation bands estimated from price and volume, on every coin
(PREREG_liquidation_bands.md).

A high-volume hour (volume >= 3x the median of the previous 168 hours) is
where many positions plausibly opened. Positions opened at that hour's close
at 25x, 50x and 100x are liquidated 4%, 2% and 1% away: long liquidations
below, short liquidations above. A level lives until price trades through it
(those positions are liquidated) or for 30 days.

  LB1  sweep and reclaim of a liquidation level: after price trades through
       live long-liquidation levels and closes back above the nearest within
       6 bars, buy (shorts mirror); stop beyond the sweep plus the buffer,
       target 2R, as research/backtest/experiments/sweep_reclaim.py.
  LB2  the pull: at each UTC day's close, if the live liquidation weight
       1-6% above is at least twice the weight 1-6% below, buy with the
       target at the weighted centre of the levels above and the stop the
       same distance below (shorts mirror).

    python -m research.backtest.experiments.liquidation_bands --calibrate
    python -m research.backtest.experiments.liquidation_bands
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest import common as C
from research.backtest import stats as S
from research.backtest.costs import MEASURED, Costs
from research.backtest.engine import LONG, MARKET_CLOSE, SHORT, Order, Trade, simulate
from research.backtest.experiments import band_uptrend as BU
from research.backtest.experiments import short_mirror as SM
from research.backtest.experiments import sweep_reclaim as SR
from research.levels.config import COIN_REENTRY_COOLDOWN_HOURS
from research.program import holdout as HO

ROOT = BU.ROOT
RESULTS = ROOT / "results" / "liquidation_bands"
PREREG = ROOT / "PREREG_liquidation_bands.md"

HYPS = ("LB1", "LB2")
MULT = 3.0
NEIGHBOUR_MULT = (2.0, 4.0)
ALL_MULTS = (MULT, *NEIGHBOUR_MULT)
MED_BARS = 168
LEVERAGE = (25, 50, 100)
EXPIRY = 720
K = 6
WIN_LO, WIN_HI = 1.0, 6.0          # LB2 window, % from the close
RATIO = 2.0
NULL_SEED = 20270801
NULLS = 20
ALPHA = 0.05
HOUR_MS = 3_600_000

Level = Tuple[float, int, float]   # (price, born bar, weight)


# ----------------------------------------------------------------- levels --
def anchors(bars: List[Dict[str, Any]], mult: float) -> Dict[int, float]:
    """{bar index: weight} for every high-volume hour: volume >= mult x the
    median of the previous MED_BARS bars, with that median and the volume
    positive. The weight is volume / median."""
    v = np.array([float(b["v"]) for b in bars])
    out: Dict[int, float] = {}
    if len(v) <= MED_BARS:
        return out
    from numpy.lib.stride_tricks import sliding_window_view
    med = np.median(sliding_window_view(v[:-1], MED_BARS), axis=1)    # bars j-168..j-1, j >= 168
    cur = v[MED_BARS:]
    hit = (med > 0) & (cur > 0) & (cur >= mult * med)
    for j in np.nonzero(hit)[0]:
        out[int(j) + MED_BARS] = float(cur[j] / med[j])
    return out


class Book:
    """Live long-liquidation levels (below price) and short-liquidation levels
    (above), each sorted by price, with expiry after EXPIRY bars."""

    def __init__(self) -> None:
        self.lo: List[Level] = []          # long liquidations
        self.hi: List[Level] = []          # short liquidations
        self.born: Deque[Tuple[int, str, Level]] = deque()

    def add(self, i: int, close: float, weight: float) -> None:
        for lev in LEVERAGE:
            a: Level = (close * (1.0 - 1.0 / lev), i, weight)
            b: Level = (close * (1.0 + 1.0 / lev), i, weight)
            bisect.insort(self.lo, a)
            bisect.insort(self.hi, b)
            self.born.append((i, "lo", a))
            self.born.append((i, "hi", b))

    def expire(self, i: int) -> None:
        while self.born and self.born[0][0] < i - EXPIRY:
            _, side, lev = self.born.popleft()
            book = self.lo if side == "lo" else self.hi
            j = bisect.bisect_left(book, lev)
            if j < len(book) and book[j] == lev:
                del book[j]

    def sweep_lo(self, low: float) -> List[Level]:
        """Remove and return the long-liquidation levels this low traded through."""
        j = bisect.bisect_right(self.lo, (low, math.inf, math.inf))
        out = self.lo[j:]
        del self.lo[j:]
        return out

    def sweep_hi(self, high: float) -> List[Level]:
        j = bisect.bisect_left(self.hi, (high, -math.inf, -math.inf))
        out = self.hi[:j]
        del self.hi[:j]
        return out

    def window(self, close: float) -> Tuple[float, float, float, float]:
        """(weight above, weighted centre above, weight below, weighted centre
        below) over live levels 1-6% from the close."""
        def agg(book: List[Level], a: float, b: float) -> Tuple[float, float]:
            i0 = bisect.bisect_left(book, (a, -math.inf, -math.inf))
            i1 = bisect.bisect_right(book, (b, math.inf, math.inf))
            w = sum(x[2] for x in book[i0:i1])
            c = sum(x[0] * x[2] for x in book[i0:i1]) / w if w > 0 else float("nan")
            return w, c
        wu, cu = agg(self.hi, close * (1 + WIN_LO / 100), close * (1 + WIN_HI / 100))
        wd, cd = agg(self.lo, close * (1 - WIN_HI / 100), close * (1 - WIN_LO / 100))
        return wu, cu, wd, cd


Signal = Tuple[int, str, float, int, float]       # LB1: (i, side, level, sweep start, extreme)
Pull = Tuple[int, str, float, float]               # LB2: (i, side, target, stop)


def events(bars: List[Dict[str, Any]], mult: float, k: int = K) -> Tuple[List[Signal], List[Pull]]:
    """LB1 signals and LB2 decisions in time order, each from bars[..i] only."""
    anc = anchors(bars, mult)
    book = Book()
    sig: List[Signal] = []
    pull: List[Pull] = []
    pend: Dict[str, Optional[Dict[str, Any]]] = {LONG: None, SHORT: None}
    for i, b in enumerate(bars):
        book.expire(i)
        fired: List[Signal] = []
        for side in (LONG, SHORT):
            swept = book.sweep_lo(b["l"]) if side == LONG else book.sweep_hi(b["h"])
            ext = b["l"] if side == LONG else b["h"]
            st = pend[side]
            if st is None and swept:
                ref = max(x[0] for x in swept) if side == LONG else min(x[0] for x in swept)
                st = pend[side] = {"s": i, "lvl": ref, "x": ext}
            elif st is not None:
                st["x"] = min(st["x"], ext) if side == LONG else max(st["x"], ext)
            if st is not None:
                back = b["c"] > st["lvl"] if side == LONG else b["c"] < st["lvl"]
                if back and i - st["s"] <= k - 1:
                    fired.append((i, side, st["lvl"], st["s"], st["x"]))
                    pend[side] = None
                elif i - st["s"] >= k - 1:
                    pend[side] = None
        if len(fired) == 1:
            sig.append(fired[0])
        if (int(b["t"]) // HOUR_MS) % 24 == 23:                   # the UTC day's last hour
            wu, cu, wd, cd = book.window(b["c"])
            c = b["c"]
            if wu > 0 and wu >= RATIO * wd:
                pull.append((i, LONG, cu, c - (cu - c)))
            elif wd > 0 and wd >= RATIO * wu:
                pull.append((i, SHORT, cd, c + (c - cd)))
        if i in anc:                                               # levels born at this close
            book.add(i, b["c"], anc[i])
    return sig, pull


# ----------------------------------------------------------------- trades --
def lb1_order(coin: str, bars: List[Dict[str, Any]], s: Signal) -> Optional[Order]:
    o = SR.order_for(coin, bars, s, "LB1")
    return None if o is None else Order(o.coin, o.decided_i, o.kind, o.stop, o.tp, tag="LB1",
                                        side=o.side, features=o.features)


def lb2_order(coin: str, bars: List[Dict[str, Any]], p: Pull) -> Optional[Order]:
    i, side, tp, stop = p
    c = bars[i]["c"]
    ok = (stop < c < tp) if side == LONG else (tp < c < stop)
    if not ok or stop <= 0 or tp <= 0:
        return None
    return Order(coin, i, MARKET_CLOSE, stop, tp, tag="LB2", side=side,
                 features={"risk_pct": abs(c - stop) / c * 100.0, "sweep_bars_ago": -1})


def trade_loop(bars: List[Dict[str, Any]], orders: Iterable[Optional[Order]], costs: Costs = MEASURED,
               cooldown_h: float = COIN_REENTRY_COOLDOWN_HOURS) -> List[Trade]:
    """One position at a time; no entry for cooldown_h hours after a losing close."""
    out: List[Trade] = []
    free_from = 0
    for o in orders:
        if o is None or o.decided_i < free_from or o.decided_i >= len(bars) - 1:
            continue
        tr = simulate(bars, o, costs)
        if tr is None:
            continue
        out.append(tr)
        if tr.exit_i is None:
            break
        free_from = tr.exit_i + (int(round(cooldown_h)) if tr.r_net <= 0 and cooldown_h > 0 else 0)
    return out


def run(coin: str, bars: List[Dict[str, Any]], mult: float = MULT) -> Dict[str, List[Trade]]:
    sig, pull = events(bars, mult)
    return {"LB1": trade_loop(bars, (lb1_order(coin, bars, s) for s in sig)),
            "LB2": trade_loop(bars, (lb2_order(coin, bars, p) for p in pull))}


def _rows(key: str, bars: List[Dict[str, Any]], mults: Sequence[float]) -> List[Dict[str, Any]]:
    coin = key.split("#")[0]
    out = []
    for m in mults:
        for h, trades in run(coin, bars, m).items():
            for t in trades:
                if not t.resolved:
                    continue
                ctl = C.same_order_control(bars, t)
                out.append({"trade": SR.lite(t), "key": key, "kind": h, "k": m,
                            "excess": None if ctl is None else t.r_net - ctl})
    return out


def replay(bars_by: Dict[str, List[Dict[str, Any]]], mults: Sequence[float] = ALL_MULTS
           ) -> Dict[Tuple[str, float], List[Dict[str, Any]]]:
    """In one process (null archives and tests)."""
    rows = [r for key in sorted(bars_by) for r in _rows(key, bars_by[key], mults)]
    return SR._collect(HYPS, mults, rows)


def _file_job(args: Tuple[str, str, str, int, int, Tuple[float, ...]]) -> Tuple[str, int, List[Dict[str, Any]]]:
    arch, coin, sha, start_ms, end_ms, mults = args
    segs = SR.load_coin(Path(arch), coin, sha, start_ms, end_ms)
    rows: List[Dict[str, Any]] = []
    for j, seg in enumerate(segs):
        rows += _rows(f"{coin}#{j}", seg, mults)
    return coin, len(segs), rows


def replay_files(start_ms: int, end_ms: int, mults: Sequence[float] = ALL_MULTS, workers: int = 3
                 ) -> Tuple[Dict[Tuple[str, float], List[Dict[str, Any]]], Dict[str, Any]]:
    from concurrent.futures import ProcessPoolExecutor
    jobs = [(str(a), c, sha, start_ms, end_ms, tuple(mults)) for a, c, sha in SR.coins_in()]
    info: Dict[str, Any] = {"used": [], "too_short": [], "segments": 0}
    rows: List[Dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for coin, nseg, got in pool.map(_file_job, jobs, chunksize=1):
            if nseg == 0:
                info["too_short"].append(coin)
                continue
            info["used"].append(coin)
            info["segments"] += nseg
            rows += got
    return SR._collect(HYPS, mults, rows), info


# --------------------------------------------------------------- the test --
_fin = SR._fin


def one_hypothesis(by: Dict[Tuple[str, float], List[Dict[str, Any]]], h: str, B: int) -> Dict[str, Any]:
    rows = [r for r in by.get((h, MULT), []) if r["excess"] is not None]
    fr: Dict[str, Any] = (SM.framing_stats([(r["trade"], r["excess"]) for r in rows], B)
                          if len(rows) >= 2 else
                          {"n": len(rows), "estimate": float("nan"), "p": float("nan"),
                           "p_2way": float("nan"), "halves": [float("nan")] * 2})
    net = [r["trade"].r_net for r in rows]
    fund = [r["trade"].r_net - SR.funding_cost_r(r["trade"]) for r in rows]
    nb = {}
    for m in NEIGHBOUR_MULT:
        ex = [r["excess"] for r in by.get((h, m), []) if r["excess"] is not None]
        nb[f"x{m:g}"] = float(np.mean(ex)) if ex else float("nan")
    by_coin: Dict[str, float] = {}
    for r in rows:
        by_coin[r["trade"].coin] = by_coin.get(r["trade"].coin, 0.0) + r["excess"]
    best = max(by_coin, key=lambda c: by_coin[c]) if by_coin else None
    loo = [r["excess"] for r in rows if r["trade"].coin != best]
    return {**fr, "absolute_mean_net_r": float(np.mean(net)) if net else float("nan"),
            "with_funding_mean_net_r": float(np.mean(fund)) if fund else float("nan"),
            "neighbours": nb, "best_coin": best,
            "without_best_coin": float(np.mean(loo)) if loo else float("nan")}


def evaluate(by: Dict[Tuple[str, float], List[Dict[str, Any]]], B: int = 10_000) -> Dict[str, Any]:
    res = {h: one_hypothesis(by, h, B) for h in HYPS}
    hw = S.holm({h: r.get("p", float("nan")) for h, r in res.items()})
    h2 = S.holm({h: r.get("p_2way", float("nan")) for h, r in res.items()})
    for h, r in res.items():
        est = r["estimate"]
        r["p_holm"], r["p_2way_holm"] = hw[h]["p_holm"], h2[h]["p_holm"]
        r["checks"] = {
            "holm_p_week_and_two_way_below_0.05_positive":
                _fin(r["p_holm"]) and r["p_holm"] < ALPHA and _fin(r["p_2way_holm"])
                and r["p_2way_holm"] < ALPHA and _fin(est) and est > 0,
            "positive_both_halves": all(_fin(x) and x > 0 for x in r["halves"]),
            "absolute_net_positive": _fin(r["absolute_mean_net_r"]) and r["absolute_mean_net_r"] > 0,
            "with_funding_positive": _fin(r["with_funding_mean_net_r"]) and r["with_funding_mean_net_r"] > 0,
            "neighbours_positive": all(_fin(v) and v > 0 for v in r["neighbours"].values()),
            "positive_without_best_coin": _fin(r["without_best_coin"]) and r["without_best_coin"] > 0}
        r["verdict"] = ("edge" if all(r["checks"].values()) else
                        "wrong way" if _fin(r["p_holm"]) and r["p_holm"] < ALPHA and _fin(est) and est < 0
                        else "not established")
        r["adds_edge"] = r["verdict"] == "edge"
    return res


def describe(rows: List[Dict[str, Any]], rw_win: float) -> Dict[str, Any]:
    d = SR.describe(rows)
    if d.get("n"):
        d["random_walk_win"] = rw_win
    return d


# ---------------------------------------------------------------- driver --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def null_archive(j: int) -> Dict[str, List[Dict[str, Any]]]:
    """A random-walk archive (seed NULL_SEED + j) with volume that is noise,
    larger on bigger moves, and carries no information about what comes next."""
    walks = C.random_walks(NULL_SEED + j)
    rng = np.random.default_rng([NULL_SEED, j, 7])
    out = {}
    for c, bars in walks.items():
        r = np.array([math.log(b["c"] / b["o"]) for b in bars])
        sd = float(r.std()) or 1.0
        vol = np.exp(rng.normal(0.0, 0.5, len(bars))) * (1.0 + np.abs(r) / sd)
        out[f"{c}#0"] = [{**b, "v": float(x)} for b, x in zip(bars, vol)]
    return out


def calibrate(n: int = NULLS, B: int = 2000) -> Dict[str, Any]:
    per, runs = [], []
    for j in range(n):
        res = evaluate(replay(null_archive(j)), B=B)
        per.append(res)
        runs.append({"dataset": j, **{h: {"n": r["n"], "estimate": r["estimate"], "verdict": r["verdict"]}
                                      for h, r in res.items()}})
        print(f"null {j}: " + "  ".join(f"{h} n {r['n']} {r['estimate']:+.3f} {r['verdict']}"
                                        for h, r in res.items()), flush=True)
    summ = C.null_summary(per)
    return {"datasets": n, "per_hypothesis": summ,
            "passed": not any(v["miscalibrated"] for v in summ.values()),
            "bootstrap_B": B, "prereg_sha256": prereg_sha(), "runs": runs}


def _years(rows: List[Dict[str, Any]], rw: float) -> Dict[int, Dict[str, Any]]:
    ys = sorted({int(BU.T.iso(r["trade"].entry_t)[:4]) for r in rows})
    return {y: describe([r for r in rows if int(BU.T.iso(r["trade"].entry_t)[:4]) == y], rw) for y in ys}


def real_run(workers: int = 3) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_liquidation_bands.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    by, info = replay_files(0, HO.HOLDOUT_START_MS, workers=workers)
    for rows in by.values():
        HO.check_discovery(np.asarray([r["trade"].entry_t for r in rows], dtype=np.int64))
    res = evaluate(by)
    desc: Dict[str, Any] = {}
    for h in HYPS:
        rows = by[(h, MULT)]
        rw = 1.0 / 3.0 if h == "LB1" else 0.5
        first = min((int(r["trade"].entry_t) for r in rows), default=HO.HOLDOUT_START_MS)
        weeks = max(1.0, (HO.HOLDOUT_START_MS - first) / (7 * 86_400_000))
        desc[h] = {"all": describe(rows, rw),
                   "long": describe([r for r in rows if r["trade"].side == LONG], rw),
                   "short": describe([r for r in rows if r["trade"].side == SHORT], rw),
                   "by_year": _years(rows, rw), "trades_per_week": len(rows) / weeks}
    return {"prereg_sha256": prereg_sha(), "coins": len(info["used"]), "segments": info["segments"],
            "too_short": info["too_short"],
            "calibration": {k: cal[k] for k in ("datasets", "per_hypothesis", "passed")},
            "tests": res, "descriptive": desc}


def final_exam(passed: Sequence[str], workers: int = 3) -> Dict[str, Any]:
    out: Dict[str, Any] = {"prereg_sha256": prereg_sha()}
    grants = {h: HO.final_exam(f"liquidation_bands:{h}", prereg_sha()) for h in passed}
    if not grants:
        return out
    warm = HO.HOLDOUT_START_MS - 45 * 86_400_000        # 30-day level life plus the 168-hour median
    by, info = replay_files(warm, HO.HOLDOUT_END_MS, mults=(MULT,), workers=workers)
    for h in passed:
        rows = [r for r in by[(h, MULT)] if r["excess"] is not None
                and HO.HOLDOUT_START_MS <= r["trade"].entry_t < HO.HOLDOUT_END_MS]
        fr = (SM.framing_stats([(r["trade"], r["excess"]) for r in rows], 10_000)
              if len(rows) >= 2 else {"n": len(rows), "estimate": float("nan"), "p": float("nan")})
        est, p2 = fr["estimate"], fr.get("p", float("nan"))
        p1 = (p2 / 2 if est > 0 else 1 - p2 / 2) if _fin(p2) and _fin(est) else float("nan")
        absolute = float(np.mean([r["trade"].r_net for r in rows])) if rows else float("nan")
        ok = _fin(est) and est > 0 and _fin(p1) and p1 < ALPHA and _fin(absolute) and absolute > 0
        out[h] = {**fr, "p_one_sided": p1, "absolute_mean_net_r": absolute, "granted": grants[h],
                  "coins": len(info["used"]), "verdict": "passed" if ok else "failed"}
    return out


def render(res: Dict[str, Any]) -> str:
    def f(x: Any, nd: int = 3) -> str:
        return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:+.{nd}f}"
    L_ = ["# Liquidation bands (price and volume) -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/liquidation_bands.py`. Pre-registration: "
          f"`PREREG_liquidation_bands.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Bars from "
          f"2025-12-01 on were not loaded. {res['coins']} coins, {res['segments']} gap-free segments.", "",
          "## Null calibration (run first)", ""]
    for h, v in res["calibration"]["per_hypothesis"].items():
        L_.append(f"- {h}: {v['fired']} of {res['calibration']['datasets']} random-walk archives "
                  f"fired (pass needs <= 2); mean excess {f(v['mean'])}R (SE {f(v['se'])}), "
                  f"centred: {v['centred']}.")
    L_ += ["", f"**{'Passed' if res['calibration']['passed'] else 'FAILED'}.**", "",
           "## The registered tests: excess R over same-geometry random market entries", "",
           "| test | n | excess R | 95% CI | p (week) | Holm p | Holm p (two-way) | halves "
           "| absolute net R | with funding | x2 / x4 | without best coin | verdict |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, s in res["tests"].items():
        L_.append(f"| {h} | {s['n']} | {f(s['estimate'])} | {f(s.get('ci_lo'))} to {f(s.get('ci_hi'))} "
                  f"| {s['p']:.4f} | {s['p_holm']:.4f} | {s['p_2way_holm']:.4f} "
                  f"| {f(s['halves'][0])}, {f(s['halves'][1])} | {f(s['absolute_mean_net_r'])} "
                  f"| {f(s['with_funding_mean_net_r'])} | {f(s['neighbours']['x2'])} / "
                  f"{f(s['neighbours']['x4'])} | {f(s['without_best_coin'])} ({s['best_coin']}) "
                  f"| **{s['verdict']}** |")
    L_ += ["", "## Descriptive (decides nothing)", "",
           "| test | trades | n | mean net R | gross R | cost R | excess R | win rate | random-walk win "
           "| median stop % | median hours |", "|---|---|---|---|---|---|---|---|---|---|---|"]

    def line(h: str, name: str, d: Dict[str, Any]) -> str:
        if not d["n"]:
            return f"| {h} | {name} | 0 | | | | | | | | |"
        return (f"| {h} | {name} | {d['n']} | {f(d['mean_net_r'])} | {f(d['mean_gross_r'])} "
                f"| {f(d['mean_cost_r'])} | {f(d['mean_excess_r'])} | {d['win_rate']:.1%} "
                f"| {d['random_walk_win']:.1%} | {d['median_stop_pct']:.2f} | {d['median_hours_held']:.0f} |")
    for h, d in res["descriptive"].items():
        for name in ("all", "long", "short"):
            L_.append(line(h, name, d[name]))
        for y, dy in d["by_year"].items():
            L_.append(line(h, str(y), dy))
    L_ += [""] + [f"- {h}: {d['trades_per_week']:.1f} trades a week." for h, d in res["descriptive"].items()]
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1, default=str))
        print(json.dumps({k: cal[k] for k in ("datasets", "per_hypothesis", "passed")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run(workers=a.workers)
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    passed = [h for h, r in res["tests"].items() if r["verdict"] == "edge"]
    if passed:
        ex = final_exam(passed, workers=a.workers)
        (RESULTS / "final_exam.json").write_text(json.dumps(ex, indent=1, default=str))
        print(json.dumps({h: ex[h]["verdict"] for h in passed}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

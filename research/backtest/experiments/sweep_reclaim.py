"""Sweep-and-reclaim at liquidity levels, on every coin (PREREG_sweep_reclaim.md).

A sweep trades through a level where stops rest (the prior UTC day's or ISO
week's high or low, or an intact 1h swing point); a reclaim is the first 1h
close back on the near side within K bars. Trade the reversal: market entry
at the reclaim close, stop beyond the sweep's extreme plus a buffer, target
2R. Excess R over same-geometry random entries is the test.

    python -m research.backtest.experiments.sweep_reclaim --calibrate
    python -m research.backtest.experiments.sweep_reclaim
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest import common as C
from research.backtest import stats as S
from research.backtest.costs import MEASURED, Costs
from research.backtest.engine import LONG, MARKET_CLOSE, SHORT, Order, Trade, simulate
from research.backtest.experiments import band_uptrend as BU
from research.backtest.experiments import short_mirror as SM
from research.levels import zones as Z
from research.levels.config import COIN_REENTRY_COOLDOWN_HOURS
from research.program import holdout as HO

ROOT = BU.ROOT
ARCHIVES = (ROOT / "cache" / "binance_1h", ROOT / "cache" / "binance_1h_rep")
RESULTS = ROOT / "results" / "sweep_reclaim"
PREREG = ROOT / "PREREG_sweep_reclaim.md"

HYPS = {"SR_D": "PD", "SR_W": "PW", "SR_S": "SW"}     # hypothesis -> level kind
K = 6
NEIGHBOUR_K = (3, 12)
SWING_W = 12
RR = 2.0
MIN_SEGMENT = 2000
FUNDING_PCT_PER_HOUR = 0.01 / 8
NULL_SEED = 20270401
NULLS = 20
ALPHA = 0.05
HOUR_MS = 3_600_000
DAY_MS = 86_400_000
PERIOD_BARS = {"PD": 24, "PW": 168}


# ---------------------------------------------------------------- signals --
def period_of(t_ms: int, kind: str) -> int:
    """UTC day number (PD) or Monday-based ISO week number (PW)."""
    day = int(t_ms) // DAY_MS
    return day if kind == "PD" else (day + 3) // 7       # 1970-01-01 was a Thursday


Signal = Tuple[int, str, float, int, float]            # (i, side, level, sweep start, extreme)


def _period_signals(bars: List[Dict[str, Any]], kind: str, k: int) -> List[Signal]:
    """Sweeps of the previous period's low (longs) and high (shorts).

    The levels are valid only when the previous period is complete in these
    bars. Each level can fire once per period: the first bar to trade through
    it starts the sweep; the reclaim is the first close back on the near side
    no more than k - 1 bars later and inside the same period; otherwise the
    level is spent for the period."""
    out: List[Signal] = []
    full = PERIOD_BARS[kind]
    cur: Optional[int] = None                           # the current period's id
    prev_hl: Optional[List[float]] = None               # (lo, hi, bars) of the previous period
    cur_hl: List[float] = [0.0, 0.0, 0.0]               # the same, so far, for the current one
    side_state: Dict[str, Dict[str, Any]] = {}
    for i, b in enumerate(bars):
        p = period_of(b["t"], kind)
        if p != cur:
            prev_hl = cur_hl if (cur is not None and p == cur + 1) else None
            cur, cur_hl = p, [b["l"], b["h"], 0.0]
            ok = prev_hl is not None and prev_hl[2] == full
            side_state = {s: {"state": "armed" if ok else "off", "s": -1, "x": 0.0}
                          for s in (LONG, SHORT)}
        fired: List[Signal] = []
        if prev_hl is not None:
            lo_lvl, hi_lvl = prev_hl[0], prev_hl[1]
            for side in (LONG, SHORT):
                st = side_state[side]
                lvl = lo_lvl if side == LONG else hi_lvl
                through = (b["l"] < lvl) if side == LONG else (b["h"] > lvl)
                back = (b["c"] > lvl) if side == LONG else (b["c"] < lvl)
                ext = b["l"] if side == LONG else b["h"]
                if st["state"] == "armed" and through:
                    st["s"], st["x"] = i, ext
                    st["state"] = "pending"
                elif st["state"] == "pending":
                    st["x"] = min(st["x"], ext) if side == LONG else max(st["x"], ext)
                if st["state"] == "pending":
                    if back and i - st["s"] <= k - 1:
                        fired.append((i, side, lvl, st["s"], st["x"]))
                        st["state"] = "done"
                    elif i - st["s"] >= k - 1:
                        st["state"] = "done"
        cur_hl[0], cur_hl[1], cur_hl[2] = min(cur_hl[0], b["l"]), max(cur_hl[1], b["h"]), cur_hl[2] + 1
        if len(fired) == 1:                             # both sides on one bar: ambiguous, no trade
            out.append(fired[0])
    return out


def _swing_signals(bars: List[Dict[str, Any]], k: int, w: int = SWING_W) -> List[Signal]:
    """Sweeps of intact 1h swing lows (longs) and highs (shorts).

    A swing low at bar j: its low is below every low in the w bars before it
    and at or below every low in the w bars after it; it is known at the close
    of bar j + w and stays intact until a bar trades below it. A bar that
    trades below one or more intact lows sweeps them all; the reference level
    is the highest of them (the nearest), and the reclaim is the first close
    above it within k bars. Lows swept while a sweep is pending are absorbed
    into it. Highs mirror this."""
    out: List[Signal] = []
    lows: List[float] = []                              # intact levels, ascending
    highs: List[float] = []
    pend: Dict[str, Optional[Dict[str, Any]]] = {LONG: None, SHORT: None}
    n = len(bars)
    for i in range(n):
        b = bars[i]
        fired: List[Signal] = []
        # long side: lows
        cut = bisect.bisect_right(lows, b["l"])          # levels above this bar's low are swept
        swept_lo = lows[cut:]
        if swept_lo:
            del lows[cut:]
        st = pend[LONG]
        if st is None and swept_lo:
            st = pend[LONG] = {"s": i, "lvl": max(swept_lo), "x": b["l"]}
        elif st is not None:
            st["x"] = min(st["x"], b["l"])
        if st is not None:
            if b["c"] > st["lvl"] and i - st["s"] <= k - 1:
                fired.append((i, LONG, st["lvl"], st["s"], st["x"]))
                pend[LONG] = None
            elif i - st["s"] >= k - 1:
                pend[LONG] = None
        # short side: highs
        cut = bisect.bisect_left(highs, b["h"])          # levels below this bar's high are swept
        swept_hi = highs[:cut]
        if swept_hi:
            del highs[:cut]
        st = pend[SHORT]
        if st is None and swept_hi:
            st = pend[SHORT] = {"s": i, "lvl": min(swept_hi), "x": b["h"]}
        elif st is not None:
            st["x"] = max(st["x"], b["h"])
        if st is not None:
            if b["c"] < st["lvl"] and i - st["s"] <= k - 1:
                fired.append((i, SHORT, st["lvl"], st["s"], st["x"]))
                pend[SHORT] = None
            elif i - st["s"] >= k - 1:
                pend[SHORT] = None
        if len(fired) == 1:
            out.append(fired[0])
        # the pivot at j = i - w is known at this close; it cannot be swept by bar i
        j = i - w
        if j - w >= 0:
            lj, hj = bars[j]["l"], bars[j]["h"]
            if (all(lj < bars[q]["l"] for q in range(j - w, j))
                    and all(lj <= bars[q]["l"] for q in range(j + 1, i + 1))):
                bisect.insort(lows, lj)
            if (all(hj > bars[q]["h"] for q in range(j - w, j))
                    and all(hj >= bars[q]["h"] for q in range(j + 1, i + 1))):
                bisect.insort(highs, hj)
    return out


def signals(bars: List[Dict[str, Any]], kind: str, k: int = K) -> List[Signal]:
    """Every sweep-and-reclaim signal in time order; each uses bars[..i] only."""
    if kind in PERIOD_BARS:
        return _period_signals(bars, kind, k)
    if kind == "SW":
        return _swing_signals(bars, k)
    raise ValueError(f"unknown level kind {kind!r}")


def order_for(coin: str, bars: List[Dict[str, Any]], sig: Signal, kind: str) -> Optional[Order]:
    """Market entry at the reclaim close, stop beyond the sweep extreme plus
    max(0.25%, 1.5 x ATR(14)) (zones.stop_buffer_pct), target RR x risk."""
    i, side, lvl, s, ext = sig
    if i < 15:
        return None
    buf = Z.stop_buffer_pct(bars[i - 15:i + 1])
    close = bars[i]["c"]
    if side == LONG:
        stop = ext * (1.0 - buf / 100.0)
        tp = close + RR * (close - stop)
        if not close > stop > 0:
            return None
        depth = (lvl - ext) / lvl * 100.0
    else:
        stop = ext * (1.0 + buf / 100.0)
        tp = close - RR * (stop - close)
        if not (stop > close and tp > 0):
            return None
        depth = (ext - lvl) / lvl * 100.0
    feats = {"level": lvl, "sweep_bars_ago": i - s, "depth_pct": depth, "buffer_pct": buf,
             "risk_pct": abs(close - stop) / close * 100.0}
    return Order(coin, i, MARKET_CLOSE, stop, tp, tag=kind, side=side, features=feats)


def run(coin: str, bars: List[Dict[str, Any]], kind: str, k: int = K, costs: Costs = MEASURED,
        cooldown_h: float = COIN_REENTRY_COOLDOWN_HOURS) -> List[Trade]:
    """Every trade on one coin, in time order: one position at a time, and no
    entry for cooldown_h hours after a losing close."""
    trades: List[Trade] = []
    free_from = 0
    for sig in signals(bars, kind, k):
        i = sig[0]
        if i < free_from or i >= len(bars) - 1:
            continue
        o = order_for(coin, bars, sig, kind)
        if o is None:
            continue
        tr = simulate(bars, o, costs)
        if tr is None:
            continue
        trades.append(tr)
        if tr.exit_i is None:
            break
        free_from = tr.exit_i
        if tr.r_net <= 0 and cooldown_h > 0:
            free_from = tr.exit_i + int(round(cooldown_h))
    return trades


# ---------------------------------------------------------------- replay --
ALL_KS = (K, *NEIGHBOUR_K)


@dataclass(frozen=True)
class Lite:
    """What the test and the description read from a resolved trade: small,
    so a whole archive's trades fit in memory and cross process boundaries
    cheaply."""
    coin: str
    side: str
    entry_t: int
    entry_i: int
    exit_i: int
    r_net: float
    r_gross: float
    cost_r: float
    risk_pct: float
    outcome: str
    sweep_bars_ago: int


def lite(t: Trade) -> Lite:
    return Lite(t.coin, t.side, int(t.entry_t), t.entry_i, int(t.exit_i if t.exit_i is not None else -1),
                t.r_net, t.r_gross, t.cost_r, t.risk_pct, t.outcome,
                int(t.features.get("sweep_bars_ago", -1)))


def _rows(key: str, bars: List[Dict[str, Any]], kinds: Sequence[str],
          ks: Sequence[int]) -> List[Dict[str, Any]]:
    """Resolved trades with their excess over the same-geometry control."""
    coin = key.split("#")[0]
    out = []
    for kind in kinds:
        for k in ks:
            for t in run(coin, bars, kind, k):
                if not t.resolved:
                    continue
                m = C.same_order_control(bars, t)
                out.append({"trade": lite(t), "key": key, "kind": kind, "k": k,
                            "excess": None if m is None else t.r_net - m})
    return out


def _collect(kinds: Sequence[str], ks: Sequence[Any], rows: List[Dict[str, Any]]
             ) -> Dict[Tuple[str, Any], List[Dict[str, Any]]]:
    out: Dict[Tuple[str, Any], List[Dict[str, Any]]] = {(kind, k): [] for kind in kinds for k in ks}
    for r in rows:
        out[(r["kind"], r["k"])].append(r)
    for v in out.values():
        v.sort(key=lambda r: (r["trade"].entry_t, r["key"]))
    return out


def _mem_job(args: Tuple[str, Tuple[str, ...], Tuple[int, ...]]) -> List[Dict[str, Any]]:
    key, kinds, ks = args
    return _rows(key, C.BARS[key], kinds, ks)


def replay(bars_by: Dict[str, List[Dict[str, Any]]], kinds: Sequence[str] = tuple(HYPS.values()),
           ks: Sequence[int] = ALL_KS, workers: int = 1
           ) -> Dict[Tuple[str, int], List[Dict[str, Any]]]:
    """In-memory replay (null archives and tests). One process unless asked:
    a null archive takes seconds, and starting worker processes on a machine
    short of memory has stalled for minutes."""
    if workers <= 1:
        return _collect(kinds, ks, [r for key in sorted(bars_by)
                                    for r in _rows(key, bars_by[key], kinds, ks)])
    jobs = [(key, tuple(kinds), tuple(ks)) for key in sorted(bars_by)]
    with C.pool(bars_by, workers=workers) as pool:
        res = list(pool.map(_mem_job, jobs, chunksize=1))
    return _collect(kinds, ks, [r for got in res for r in got])


def load_coin(arch: Path, coin: str, sha: str, start_ms: int, end_ms: int) -> List[List[Dict[str, Any]]]:
    """Gap-free segments of >= MIN_SEGMENT bars with start <= t and t + 1h <= end,
    after checking the file against its manifest hash."""
    p = arch / f"{coin}.json"
    raw = p.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError(f"{coin}: bars do not match the manifest")
    bars = [b for b in json.loads(raw) if start_ms <= b["t"] and b["t"] + HOUR_MS <= end_ms]
    return BU.segments(bars, MIN_SEGMENT)


def _file_job(args: Tuple[str, str, str, int, int, Tuple[str, ...], Tuple[int, ...]]
              ) -> Tuple[str, int, int, List[Dict[str, Any]]]:
    arch, coin, sha, start_ms, end_ms, kinds, ks = args
    segs = load_coin(Path(arch), coin, sha, start_ms, end_ms)
    rows: List[Dict[str, Any]] = []
    for j, seg in enumerate(segs):
        rows += _rows(f"{coin}#{j}", seg, kinds, ks)
    return coin, len(segs), sum(len(s) for s in segs), rows


def coins_in(archives: Sequence[Path] = ARCHIVES) -> List[Tuple[Path, str, str]]:
    out = []
    for arch in archives:
        man = json.loads((arch / "manifest.json").read_text())
        out += [(arch, coin, m["json_sha256"]) for coin, m in sorted(man["coins"].items())]
    return out


def replay_files(start_ms: int, end_ms: int, kinds: Sequence[str] = tuple(HYPS.values()),
                 ks: Sequence[int] = ALL_KS, workers: int = 3
                 ) -> Tuple[Dict[Tuple[str, int], List[Dict[str, Any]]], Dict[str, Any]]:
    """Every coin in the archives, one coin per job, each worker reading its
    own coin from disk (memory stays at a few coins, not the whole archive)."""
    from concurrent.futures import ProcessPoolExecutor
    jobs = [(str(a), c, sha, start_ms, end_ms, tuple(kinds), tuple(ks)) for a, c, sha in coins_in()]
    info: Dict[str, Any] = {"used": {}, "too_short": []}
    rows: List[Dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for coin, nseg, nbars, got in pool.map(_file_job, jobs, chunksize=1):
            if nseg == 0:
                info["too_short"].append(coin)
                continue
            info["used"][coin] = {"segments": nseg, "bars": nbars}
            rows += got
    info["segments"] = sum(v["segments"] for v in info["used"].values())
    return _collect(kinds, ks, rows), info


# -------------------------------------------------------------- the test --
def _fin(x: Any) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)


def funding_cost_r(t: "Lite") -> float:
    """0.01% per 8 hours over the hold, charged to either side, in R."""
    if t.exit_i is None or t.risk_pct <= 0:
        return 0.0
    return FUNDING_PCT_PER_HOUR * (t.exit_i - t.entry_i) / t.risk_pct


def one_hypothesis(by: Dict[Tuple[str, int], List[Dict[str, Any]]], kind: str, B: int) -> Dict[str, Any]:
    rows = [r for r in by.get((kind, K), []) if r["excess"] is not None]
    fr: Dict[str, Any] = (SM.framing_stats([(r["trade"], r["excess"]) for r in rows], B)
                          if len(rows) >= 2 else
                          {"n": len(rows), "estimate": float("nan"), "p": float("nan"),
                           "p_2way": float("nan"), "halves": [float("nan")] * 2})
    net = [r["trade"].r_net for r in rows]
    fund = [r["trade"].r_net - funding_cost_r(r["trade"]) for r in rows]
    nb = {}
    for k in NEIGHBOUR_K:
        ex = [r["excess"] for r in by.get((kind, k), []) if r["excess"] is not None]
        nb[f"K{k}"] = float(np.mean(ex)) if ex else float("nan")
    by_coin: Dict[str, float] = {}
    for r in rows:
        by_coin[r["trade"].coin] = by_coin.get(r["trade"].coin, 0.0) + r["excess"]
    best = max(by_coin, key=lambda c: by_coin[c]) if by_coin else None
    loo = [r["excess"] for r in rows if r["trade"].coin != best]
    return {**fr, "absolute_mean_net_r": float(np.mean(net)) if net else float("nan"),
            "with_funding_mean_net_r": float(np.mean(fund)) if fund else float("nan"),
            "neighbours": nb, "best_coin": best,
            "without_best_coin": float(np.mean(loo)) if loo else float("nan")}


def evaluate(by: Dict[Tuple[str, int], List[Dict[str, Any]]], B: int = 10_000) -> Dict[str, Any]:
    """The registered decision for SR_D, SR_W and SR_S, Holm across the three."""
    res = {h: one_hypothesis(by, kind, B) for h, kind in HYPS.items()}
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


def describe(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {"n": 0}
    ts = [r["trade"] for r in rows]
    ex = [r["excess"] for r in rows if r["excess"] is not None]
    return {"n": len(ts), "mean_net_r": float(np.mean([t.r_net for t in ts])),
            "mean_gross_r": float(np.mean([t.r_gross for t in ts])),
            "mean_cost_r": float(np.mean([t.cost_r for t in ts])),
            "mean_excess_r": float(np.mean(ex)) if ex else None,
            "win_rate": float(np.mean([t.outcome == "tp" for t in ts])),
            "random_walk_win": 1.0 / (1.0 + RR),
            "median_stop_pct": float(np.median([t.risk_pct for t in ts])),
            "median_hours_held": float(np.median([t.exit_i - t.entry_i for t in ts if t.exit_i is not None]))}


# ---------------------------------------------------------------- driver --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, B: int = 2000) -> Dict[str, Any]:
    per, runs = [], []
    for j in range(n):
        walks = C.random_walks(NULL_SEED + j)
        res = evaluate(replay({f"{c}#0": b for c, b in walks.items()}), B=B)
        per.append(res)
        runs.append({"dataset": j, **{h: {"n": r["n"], "estimate": r["estimate"], "verdict": r["verdict"]}
                                      for h, r in res.items()}})
        print(f"null {j}: " + "  ".join(f"{h} n {r['n']} {r['estimate']:+.3f} {r['verdict']}"
                                        for h, r in res.items()), flush=True)
    summ = C.null_summary(per)
    return {"datasets": n, "per_hypothesis": summ,
            "passed": not any(v["miscalibrated"] for v in summ.values()),
            "bootstrap_B": B, "prereg_sha256": prereg_sha(), "runs": runs}


def _years(rows: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    ys = sorted({int(BU.T.iso(r["trade"].entry_t)[:4]) for r in rows})
    return {y: describe([r for r in rows if int(BU.T.iso(r["trade"].entry_t)[:4]) == y]) for y in ys}


def real_run(workers: int = 3) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_sweep_reclaim.md)")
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
    for h, kind in HYPS.items():
        rows = by[(kind, K)]
        first = min((int(r["trade"].entry_t) for r in rows), default=HO.HOLDOUT_START_MS)
        weeks = max(1.0, (HO.HOLDOUT_START_MS - first) / (7 * DAY_MS))
        desc[h] = {"all": describe(rows),
                   "long": describe([r for r in rows if r["trade"].side == LONG]),
                   "short": describe([r for r in rows if r["trade"].side == SHORT]),
                   "by_year": _years(rows), "trades_per_week": len(rows) / weeks,
                   "reclaim_bar": {str(d): sum(1 for r in rows if r["trade"].sweep_bars_ago == d)
                                   for d in range(K)}}
    return {"prereg_sha256": prereg_sha(), "coins": len(info["used"]), "segments": info["segments"],
            "too_short": info["too_short"],
            "calibration": {k: cal[k] for k in ("datasets", "per_hypothesis", "passed")},
            "tests": res, "descriptive": desc}


def final_exam(passed: Sequence[str], workers: int = 3) -> Dict[str, Any]:
    """One sitting of the locked year for each hypothesis that passed, the
    rule unchanged (PREREG_sweep_reclaim.md, 'The final exam')."""
    out: Dict[str, Any] = {"prereg_sha256": prereg_sha()}
    grants = {h: HO.final_exam(f"sweep_reclaim:{h}", prereg_sha()) for h in passed}
    if not grants:
        return out
    warm = HO.HOLDOUT_START_MS - 21 * DAY_MS
    kinds = [HYPS[h] for h in passed]
    by, info = replay_files(warm, HO.HOLDOUT_END_MS, kinds=kinds, ks=(K,), workers=workers)
    for h in passed:
        rows = [r for r in by[(HYPS[h], K)] if r["excess"] is not None
                and HO.HOLDOUT_START_MS <= r["trade"].entry_t < HO.HOLDOUT_END_MS]
        fr = (SM.framing_stats([(r["trade"], r["excess"]) for r in rows], 10_000)
              if len(rows) >= 2 else {"n": len(rows), "estimate": float("nan"), "p": float("nan")})
        est, p2 = fr["estimate"], fr.get("p", float("nan"))
        p1 = (p2 / 2 if est > 0 else 1 - p2 / 2) if _fin(p2) and _fin(est) else float("nan")
        absolute = float(np.mean([r["trade"].r_net for r in rows])) if rows else float("nan")
        ok = _fin(est) and est > 0 and _fin(p1) and p1 < ALPHA and _fin(absolute) and absolute > 0
        out[h] = {**fr, "p_one_sided": p1, "absolute_mean_net_r": absolute,
                  "granted": grants[h], "coins": len(info["used"]),
                  "verdict": "passed" if ok else "failed"}
    return out


def render(res: Dict[str, Any]) -> str:
    def f(x: Any, nd: int = 3) -> str:
        return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:+.{nd}f}"
    L_ = ["# Sweep-and-reclaim at liquidity levels -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/sweep_reclaim.py`. Pre-registration: "
          f"`PREREG_sweep_reclaim.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Bars from "
          f"2025-12-01 on were not loaded. {res['coins']} coins, {res['segments']} gap-free segments.", "",
          "## Null calibration (run first)", ""]
    for h, v in res["calibration"]["per_hypothesis"].items():
        L_.append(f"- {h}: {v['fired']} of {res['calibration']['datasets']} random-walk archives "
                  f"fired (pass needs <= 2); mean excess {f(v['mean'])}R (SE {f(v['se'])}), "
                  f"centred: {v['centred']}.")
    L_ += ["", f"**{'Passed' if res['calibration']['passed'] else 'FAILED'}.**", "",
           "## The registered tests: excess R over same-geometry random market entries", "",
           "| test | n | excess R | 95% CI | p (week) | Holm p | Holm p (two-way) | halves "
           "| absolute net R | with funding | K3 / K12 | without best coin | verdict |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, s in res["tests"].items():
        L_.append(f"| {h} | {s['n']} | {f(s['estimate'])} | {f(s.get('ci_lo'))} to {f(s.get('ci_hi'))} "
                  f"| {s['p']:.4f} | {s['p_holm']:.4f} | {s['p_2way_holm']:.4f} "
                  f"| {f(s['halves'][0])}, {f(s['halves'][1])} | {f(s['absolute_mean_net_r'])} "
                  f"| {f(s['with_funding_mean_net_r'])} | {f(s['neighbours']['K3'])} / "
                  f"{f(s['neighbours']['K12'])} | {f(s['without_best_coin'])} ({s['best_coin']}) "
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
    L_ += [""] + [f"- {h}: {d['trades_per_week']:.1f} trades a week; reclaim on the sweep bar's own "
                  f"close or k bars later: {d['reclaim_bar']}." for h, d in res["descriptive"].items()]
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

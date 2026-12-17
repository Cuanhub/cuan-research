"""Idea #21: the value-area "80% rule" and the initial-balance first-test fade.

Pre-registered in research/backtest/PREREG_market_profile.md; read that first.

    python -m research.backtest.experiments.market_profile --calibrate
    python -m research.backtest.experiments.market_profile
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import numpy as np

from research.backtest import stats as S
from research.backtest.experiments import session_intraday as SI
from research.backtest.experiments import trend_exits as X
from research.program import holdout as HO

ROOT = SI.ROOT
RESULTS = ROOT / "results" / "market_profile"
ARCHIVE = SI.ARCHIVE
PREREG = ROOT / "PREREG_market_profile.md"
COINS = SI.COINS
BAR_MS = SI.BAR_MS
NY = ZoneInfo("America/New_York")
TAKER, MAKER = SI.TAKER, SI.MAKER
FIRST_DAY = date(2020, 1, 1)
LAST_DAY = date(2025, 11, 30)
CLOCKS: Dict[str, int] = {"NY": 78, "UTC": 288}      # five-minute bars a session
LAST_HOUR = 12                   # no entry in the session's last hour
IB_BARS = 12                     # the first hour
TEST_THRU = 1e-4                 # a first test trades 1 bp through
BIN = 2e-4                       # profile bins, of the prior session's last close
VA_SHARE = 0.70
MIN_RISK_BPS = 10.0
SEED = 20270701
NULL_SEED = 20270702
NULLS = 20
BOOT_B = 10_000
CLAIM_B = 2_000
BLOCK = 20
ALPHA = 0.05
LAST12_FROM = date(2024, 12, 1)
CLAIM_K = (0.25, 0.5, 1.0)
CLAIMED = {"fill": 0.80, "reject": 0.90}

VA = Tuple[float, float]


# ----------------------------------------------------------------- rules --
@dataclass(frozen=True)
class Rule:
    name: str
    kind: str                    # "va" or "ib"
    clock: str                   # "NY" or "UTC"
    accept: str = "5m"           # va: one 5m close inside; "30m": two half-hour closes
    stop: str = "extreme"        # va: the session's extreme so far; "edge": just outside value
    ib_stop: float = 0.5         # ib: the stop's distance beyond the tested side, in IBR
    slip_mult: float = 1.0
    through_bps: float = 1.0


HYPOTHESES: Dict[str, Rule] = {f"{k}-{c}": Rule(f"{k}-{c}", k.lower(), c)
                               for k in ("VA", "IB") for c in ("NY", "UTC")}


def _neighbours(h: Rule) -> Tuple[Rule, Rule]:
    if h.kind == "va":
        return (replace(h, name=f"VA30-{h.clock}", accept="30m"),
                replace(h, name=f"VA_EDGE-{h.clock}", stop="edge"))
    return (replace(h, name=f"IB_S25-{h.clock}", ib_stop=0.25),
            replace(h, name=f"IB_S100-{h.clock}", ib_stop=1.0))


NEIGHBOURS: Dict[str, Tuple[Rule, Rule]] = {h: _neighbours(r) for h, r in HYPOTHESES.items()}


def harsh(rule: Rule) -> Rule:
    return replace(rule, name=rule.name + "_harsh", slip_mult=2.0, through_bps=5.0)


def all_rules() -> List[Rule]:
    return [*HYPOTHESES.values(), *[r for p in NEIGHBOURS.values() for r in p],
            *[harsh(r) for r in HYPOTHESES.values()]]


# -------------------------------------------------------------- sessions --
def session_starts(clock: str, first: date = FIRST_DAY, last: date = LAST_DAY
                   ) -> List[Tuple[date, int]]:
    """(day, first bar's open ms UTC): weekdays at 09:30 New York, or every
    UTC midnight."""
    out = []
    d = first
    while d <= last:
        if clock == "UTC":
            out.append((d, int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)))
        elif d.weekday() < 5:
            out.append((d, int(datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY).timestamp() * 1000)))
        d += timedelta(days=1)
    return out


def sessions(a: np.ndarray, starts: Sequence[Tuple[date, int]], nbars: int) -> np.ndarray:
    """[day x nbars x 5] (o, h, l, c, v); NaN for a day with any bar missing."""
    t = a[:, 0].astype(np.int64)
    out = np.full((len(starts), nbars, 5), np.nan)
    for k, (_, ms) in enumerate(starts):
        i = int(np.searchsorted(t, ms))
        if i + nbars > len(t) or t[i] != ms or t[i + nbars - 1] != ms + (nbars - 1) * BAR_MS:
            continue
        out[k] = a[i:i + nbars, 1:6]
    return out


def cut(bars: Dict[str, np.ndarray]) -> Dict[str, np.ndarray]:
    """Only bars opening before the locked year."""
    return {c: a[a[:, 0] < HO.HOLDOUT_START_MS] for c, a in bars.items()}


# ------------------------------------------------------------ value area --
def value_area(x: np.ndarray) -> Optional[VA]:
    """(VAL, VAH) of one session's bars [n x 5]: 2-bp bins from the low, each
    bar's volume spread equally over the bins its range touches, grown from
    the POC toward the heavier neighbour until 70% of the volume is in."""
    h, lo, v = x[:, 1], x[:, 2], x[:, 4]
    tot = float(v.sum())
    if not tot > 0:
        return None
    low, high = float(lo.min()), float(h.max())
    step = BIN * float(x[-1, 3])
    n = int(math.floor((high - low) / step)) + 1
    a = np.clip(np.floor((lo - low) / step).astype(np.int64), 0, n - 1)
    b = np.clip(np.floor((h - low) / step).astype(np.int64), 0, n - 1)
    share = v / (b - a + 1)
    diff = np.zeros(n + 1)
    np.add.at(diff, a, share)
    np.add.at(diff, b + 1, -share)
    prof = np.cumsum(diff)[:n]
    top = float(prof.max())
    cand = np.flatnonzero(prof >= top * (1 - 1e-9))
    centres = low + (cand + 0.5) * step
    poc = int(cand[int(np.argmin(np.abs(centres - (high + low) / 2)))])
    lo_i = hi_i = poc
    inc, need = float(prof[poc]), VA_SHARE * tot
    while inc < need and (lo_i > 0 or hi_i < n - 1):
        up = float(prof[hi_i + 1]) if hi_i < n - 1 else -1.0
        dn = float(prof[lo_i - 1]) if lo_i > 0 else -1.0
        if up > dn:
            hi_i += 1
            inc += up
        elif dn > up:
            lo_i -= 1
            inc += dn
        else:
            hi_i, lo_i, inc = hi_i + 1, lo_i - 1, inc + up + dn
    return low + lo_i * step, low + (hi_i + 1) * step


@dataclass
class Clock:
    name: str
    days: List[Tuple[date, int]]
    sess: Dict[str, np.ndarray]                       # coin -> [day x n x 5]
    ok: Dict[str, np.ndarray]                         # coin -> every bar present
    prior_va: Dict[str, List[Optional[VA]]]           # coin -> the prior session's value area


def build(bars: Dict[str, np.ndarray], clock: str, first: date = FIRST_DAY,
          last: date = LAST_DAY) -> Clock:
    n = CLOCKS[clock]
    days = session_starts(clock, first, last)
    HO.check_discovery(np.asarray([ms + (n - 1) * BAR_MS for _, ms in days], dtype=np.int64))
    sess, ok, pva = {}, {}, {}
    for c, a in bars.items():
        S_ = sessions(a, days, n)
        good = np.isfinite(S_).all(axis=(1, 2))
        vas: List[Optional[VA]] = [None]
        for k in range(1, len(days)):
            vas.append(value_area(S_[k - 1]) if good[k - 1] else None)
        sess[c], ok[c], pva[c] = S_, good, vas
    return Clock(clock, days, sess, ok, pva)


# ---------------------------------------------------------------- engine --
@dataclass
class Trade:
    day: int
    coin: str
    side: int
    net_r: float
    gross_r: float
    net_bps: float
    exit: str


def va_trigger(x: np.ndarray, va: VA, accept: str) -> Tuple[int, int, float, str]:
    """(side, trigger bar or -1, target, why)."""
    o, h, lo, c = x[:, 0], x[:, 1], x[:, 2], x[:, 3]
    val, vah = va
    n = len(x)
    if o[0] > vah:
        side, target = -1, val
    elif o[0] < val:
        side, target = 1, vah
    else:
        return 0, -1, float("nan"), "opened inside"
    reach = lo <= target if side < 0 else h >= target
    inside = (c > val) & (c < vah)
    if accept == "30m":
        ok = np.zeros(n, dtype=bool)
        hc = np.arange(5, n, 6)
        ins = inside[hc]
        ok[hc[1:][ins[1:] & ins[:-1]]] = True
    else:
        ok = inside
    j = int(np.argmax(ok)) if ok.any() else n
    r = int(np.argmax(reach)) if reach.any() else n
    if r < n and r <= j:
        return side, -1, target, "filled first"
    if j >= n - LAST_HOUR:
        return side, -1, target, "no trigger"
    return side, j, target, "ok"


def _settle(rule: Rule, coin: str, k: int, side: int, entry: float, stop: float, target: float,
            x: np.ndarray, e: int, limit: bool) -> Tuple[Optional[Trade], str]:
    """Fill from bar e on: the stop (wins a tie), else the target (a resting
    limit, not on a limit entry's own bar), else the session's last close."""
    risk = side * (entry - stop)
    if risk <= 0:
        return None, "beyond stop"
    if risk < MIN_RISK_BPS / 1e4 * entry:
        return None, "small risk"
    s = SI.slip_bps(coin) * rule.slip_mult / 1e4
    thru = rule.through_bps / 1e4
    o, h, lo, c = x[:, 0], x[:, 1], x[:, 2], x[:, 3]
    hs, ls = h[e:], lo[e:]
    stop_hit = ls <= stop if side > 0 else hs >= stop
    tgt_hit = hs >= target * (1 + thru) if side > 0 else ls <= target * (1 - thru)
    if limit:
        tgt_hit = tgt_hit.copy()
        tgt_hit[0] = False
    m = len(hs)
    ks = int(np.argmax(stop_hit)) if stop_hit.any() else m
    kt = int(np.argmax(tgt_hit)) if tgt_hit.any() else m
    if ks < m and ks <= kt:
        raw = min(stop, float(o[e + ks])) if side > 0 else max(stop, float(o[e + ks]))
        how, px_out, fee_out = "stop", raw * (1 - side * s), TAKER
    elif kt < m:
        raw, how, px_out, fee_out = target, "target", target, MAKER
    else:
        raw = float(c[-1])
        how, px_out, fee_out = "time", raw * (1 - side * s), TAKER
    px_in, fee_in = (entry, MAKER) if limit else (entry * (1 + side * s), TAKER)
    pnl = side * (px_out - px_in) - fee_in * px_in - fee_out * px_out
    return Trade(k, coin, side, pnl / risk, side * (raw - entry) / risk, pnl / entry * 1e4, how), "ok"


def va_trade(rule: Rule, coin: str, x: np.ndarray, va: VA, k: int) -> Tuple[Optional[Trade], str]:
    side, j, target, why = va_trigger(x, va, rule.accept)
    if j < 0:
        return None, why
    e = j + 1
    entry = float(x[e, 0])
    if side * (target - entry) <= 0:
        return None, "beyond target"
    val, vah = va
    if rule.stop == "extreme":
        stop = float(x[:e, 1].max()) if side < 0 else float(x[:e, 2].min())
    else:
        w = vah - val
        stop = vah + 0.25 * w if side < 0 else val - 0.25 * w
    return _settle(rule, coin, k, side, entry, stop, target, x, e, limit=False)


def ib_levels(x: np.ndarray) -> Tuple[float, float]:
    return float(x[:IB_BARS, 1].max()), float(x[:IB_BARS, 2].min())


def ib_test(x: np.ndarray) -> Tuple[int, int, str]:
    """(side to fade, first-test bar or -1, why): the first bar after the IB
    trading 1 bp through either side."""
    n = len(x)
    ibh, ibl = ib_levels(x)
    up = x[IB_BARS:, 1] >= ibh * (1 + TEST_THRU)
    dn = x[IB_BARS:, 2] <= ibl * (1 - TEST_THRU)
    hit = up | dn
    if not hit.any():
        return 0, -1, "untested"
    i = int(np.argmax(hit))
    if up[i] and dn[i]:
        return 0, -1, "both sides"
    j = IB_BARS + i
    if j > n - LAST_HOUR:
        return 0, -1, "late"
    return (-1 if up[i] else 1), j, "ok"


def ib_trade(rule: Rule, coin: str, x: np.ndarray, k: int) -> Tuple[Optional[Trade], str]:
    side, j, why = ib_test(x)
    if j < 0:
        return None, why
    ibh, ibl = ib_levels(x)
    ibr, mid = ibh - ibl, (ibh + ibl) / 2
    thru = rule.through_bps / 1e4
    if side < 0:
        if not x[j, 1] >= ibh * (1 + thru):
            return None, "unfilled"
        entry, stop = max(ibh, float(x[j, 0])), ibh + rule.ib_stop * ibr
    else:
        if not x[j, 2] <= ibl * (1 - thru):
            return None, "unfilled"
        entry, stop = min(ibl, float(x[j, 0])), ibl - rule.ib_stop * ibr
    return _settle(rule, coin, k, side, entry, stop, mid, x, j, limit=True)


def run(rule: Rule, ck: Clock) -> Dict[str, Any]:
    """Every coin's trades under one rule on its clock."""
    trades: Dict[str, List[Trade]] = {}
    skips: Counter[str] = Counter()
    for coin, S_ in ck.sess.items():
        lst: List[Trade] = []
        for k in range(len(ck.days)):
            if not ck.ok[coin][k]:
                continue
            if rule.kind == "va":
                va = ck.prior_va[coin][k]
                if va is None:
                    continue
                t, why = va_trade(rule, coin, S_[k], va, k)
            else:
                t, why = ib_trade(rule, coin, S_[k], k)
            if t is None:
                skips[why] += 1
            else:
                lst.append(t)
        trades[coin] = lst
    return {"trades": trades, "skips": dict(skips)}


def daily(trades: Dict[str, List[Trade]], ndays: int) -> Tuple[np.ndarray, np.ndarray]:
    """(day indices with a trade, mean net R of that day's trades)."""
    tot, cnt = np.zeros(ndays), np.zeros(ndays)
    for lst in trades.values():
        for t in lst:
            tot[t.day] += t.net_r
            cnt[t.day] += 1
    idx = np.flatnonzero(cnt > 0)
    return idx, tot[idx] / cnt[idx]


# ------------------------------------------------------------------ test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def mean_by_coin(trades: Dict[str, List[Trade]]) -> Dict[str, float]:
    return {c: float(np.mean([t.net_r for t in lst])) if lst else float("nan")
            for c, lst in trades.items()}


def decide(books: Dict[str, Dict[str, Any]], days_by: Dict[str, List[Tuple[date, int]]],
           seed: int) -> Dict[str, Any]:
    """The registered test and decision for the four hypotheses."""
    res: Dict[str, Dict[str, Any]] = {}
    series: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    for h, rule in HYPOTHESES.items():
        idx, d = daily(books[h]["trades"], len(days_by[rule.clock]))
        series[h] = (idx, d)
        if len(d) < 2:
            res[h] = {"mean_bps_day": float("nan"), "p": float("nan"), "ci_lo_bps_day": float("nan"),
                      "ci_hi_bps_day": float("nan"), "days": int(len(d))}
            continue
        res[h] = {**X.boot_diff(d, B=BOOT_B, block=BLOCK, seed=seed), "days": int(len(d))}
    holm = S.holm({h: r["p"] for h, r in res.items()}, ALPHA)
    out: Dict[str, Any] = {}
    for h, r in res.items():
        rule = HYPOTHESES[h]
        days = days_by[rule.clock]
        idx, d = series[h]
        half = len(d) // 2
        last = np.asarray([days[i][0] >= LAST12_FROM for i in idx], dtype=bool)
        nb = {}
        for nr in NEIGHBOURS[h]:
            _, dn = daily(books[nr.name]["trades"], len(days))
            nb[nr.name] = float(dn.mean()) if len(dn) else float("nan")
        _, dh = daily(books[h + "_harsh"]["trades"], len(days))
        by_coin = mean_by_coin(books[h]["trades"])
        mean = r["mean_bps_day"] / 1e4
        p_holm = float(holm[h]["p_holm"])
        checks = {
            "holm_p_below_0.05_and_positive": bool(p_holm < ALPHA and mean > 0),
            "positive_in_both_halves": bool(len(d) >= 2 and d[:half].mean() > 0 and d[half:].mean() > 0),
            "positive_last_12_months": bool(last.any() and d[last].mean() > 0),
            "positive_under_harsh_fills": bool(len(dh) and dh.mean() > 0),
            "both_neighbours_positive": all(v > 0 for v in nb.values()),
            "positive_in_6_of_10_coins": sum(v > 0 for v in by_coin.values()) >= 6}
        word = ("edge" if all(checks.values()) else
                "loses" if p_holm < ALPHA and mean < 0 else "not established")
        out[h] = {"mean_net_r_per_day": mean,
                  "ci_r": [r["ci_lo_bps_day"] / 1e4, r["ci_hi_bps_day"] / 1e4],
                  "p": r["p"], "p_holm": p_holm, "days": r["days"],
                  "halves_r": [float(d[:half].mean()) if half else float("nan"),
                               float(d[half:].mean()) if len(d) else float("nan")],
                  "last_12m_r": float(d[last].mean()) if last.any() else float("nan"),
                  "harsh_r": float(dh.mean()) if len(dh) else float("nan"),
                  "neighbours_r": nb, "by_coin_r": by_coin, "checks": checks, "verdict": word}
    return out


# ---------------------------------------------------------------- claims --
def va_fill_events(ck: Clock, accept: str) -> Tuple[np.ndarray, np.ndarray]:
    """(day, far edge touched by the session's end, stop ignored) per trigger."""
    days: List[int] = []
    hit: List[bool] = []
    for coin, S_ in ck.sess.items():
        for k in range(len(ck.days)):
            va = ck.prior_va[coin][k]
            if not ck.ok[coin][k] or va is None:
                continue
            x = S_[k]
            side, j, target, _ = va_trigger(x, va, accept)
            if j < 0:
                continue
            after = x[j + 1:, 2] <= target if side < 0 else x[j + 1:, 1] >= target
            days.append(k)
            hit.append(bool(after.any()))
    return np.asarray(days, dtype=np.int64), np.asarray(hit, dtype=bool)


def ib_events(ck: Clock) -> Tuple[np.ndarray, np.ndarray]:
    """(day, outcome per k in CLAIM_K) per first test: +1 the midpoint came
    first, -1 price extended k x IBR beyond the tested side first (the test
    bar can only extend; a bar doing both extends), 0 neither."""
    days: List[int] = []
    outs: List[List[int]] = []
    for coin, S_ in ck.sess.items():
        for k in range(len(ck.days)):
            if not ck.ok[coin][k]:
                continue
            x = S_[k]
            side, j, _ = ib_test(x)
            if j < 0:
                continue
            ibh, ibl = ib_levels(x)
            ibr, mid = ibh - ibl, (ibh + ibl) / 2
            back = x[j + 1:, 2] <= mid if side < 0 else x[j + 1:, 1] >= mid
            km = 1 + int(np.argmax(back)) if back.any() else 10**9
            row = []
            for kk in CLAIM_K:
                ext = x[j:, 1] >= ibh + kk * ibr if side < 0 else x[j:, 2] <= ibl - kk * ibr
                ke = int(np.argmax(ext)) if ext.any() else 10**9
                row.append(1 if km < ke else (-1 if ke < 10**9 else 0))
            days.append(k)
            outs.append(row)
    return np.asarray(days, dtype=np.int64), np.asarray(outs, dtype=np.int64).reshape(-1, len(CLAIM_K))


def rate(days: np.ndarray, success: np.ndarray, ndays: int, B: int = 0,
         seed: int = SEED) -> Dict[str, Any]:
    """Pooled share, with a 95% circular day-block bootstrap CI when B > 0."""
    if len(days) == 0:
        return {"rate": float("nan"), "events": 0}
    s = np.bincount(days, weights=success.astype(float), minlength=ndays)
    n = np.bincount(days, minlength=ndays).astype(float)
    out: Dict[str, Any] = {"rate": float(s.sum() / n.sum()), "events": int(n.sum())}
    if B:
        rng = np.random.default_rng(seed)
        nb = math.ceil(ndays / BLOCK)
        step = np.arange(BLOCK)
        starts = rng.integers(0, ndays, (B, nb))
        idx = ((starts[:, :, None] + step[None, None, :]) % ndays).reshape(B, -1)[:, :ndays]
        draws = s[idx].sum(axis=1) / np.maximum(n[idx].sum(axis=1), 1.0)
        out["ci"] = [float(v) for v in np.percentile(draws, [2.5, 97.5])]
    return out


def claims(ck: Clock, B: int = 0) -> Dict[str, Dict[str, Any]]:
    nd = len(ck.days)
    out: Dict[str, Dict[str, Any]] = {}
    for acc in ("5m", "30m"):
        d, hit = va_fill_events(ck, acc)
        out[f"fill_{acc}"] = rate(d, hit, nd, B)
    d, o = ib_events(ck)
    for i, kk in enumerate(CLAIM_K):
        out[f"reject_k{kk}"] = rate(d, o[:, i] == 1, nd, B)
        out[f"neither_k{kk}"] = rate(d, o[:, i] == 0, nd, 0)
    return out


# ----------------------------------------------------------- calibration --
def books_for(cks: Dict[str, Clock]) -> Dict[str, Dict[str, Any]]:
    return {r.name: run(r, cks[r.clock]) for r in all_rules()}


def calibrate(archive: Path = ARCHIVE, n: int = NULLS, seed: int = NULL_SEED) -> Dict[str, Any]:
    bars = cut(SI.load(archive))
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    mech: Dict[str, List[float]] = {h: [] for h in HYPOTHESES}
    for k in range(n):
        nb = SI.null_bars(bars, rng)
        cks = {c: build(nb, c) for c in CLOCKS}
        books = books_for(cks)
        dec = decide(books, {c: ck.days for c, ck in cks.items()}, SEED + 100 + k)
        for h in HYPOTHESES:
            mech[h].append(dec[h]["mean_net_r_per_day"])
        runs.append({"dataset": k, "verdicts": {h: dec[h]["verdict"] for h in dec},
                     "p_holm": {h: dec[h]["p_holm"] for h in dec},
                     "mean_r": {h: dec[h]["mean_net_r_per_day"] for h in dec},
                     "claims": {c: {key: v["rate"] for key, v in claims(ck).items()}
                                for c, ck in cks.items()}})
        print(f"null {k}: " + " ".join(f"{h} {runs[-1]['verdicts'][h]} {runs[-1]['mean_r'][h]:+.3f}"
                                      for h in HYPOTHESES), flush=True)
    fired = sum(any(v == "edge" for v in r["verdicts"].values()) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_loses": int(sum(any(v == "loses" for v in r["verdicts"].values()) for r in runs)),
            "passed": bool(fired <= 2),
            "mechanical_mean_r": {h: {"mean": float(np.mean(v)),
                                      "se": float(np.std(v, ddof=1) / math.sqrt(len(v)))}
                                  for h, v in mech.items()},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


# ---------------------------------------------------------- descriptive --
def describe(books: Dict[str, Dict[str, Any]], days_by: Dict[str, List[Tuple[date, int]]]
             ) -> Dict[str, Any]:
    clock_of = {r.name: r.clock for r in all_rules()}
    out: Dict[str, Any] = {}
    for name, b in books.items():
        ts = [t for lst in b["trades"].values() for t in lst]
        if not ts:
            out[name] = {"trades": 0, "skips": b["skips"]}
            continue
        days = days_by[clock_of[name]]
        r = np.asarray([t.net_r for t in ts])
        g = np.asarray([t.gross_r for t in ts])
        bps = np.asarray([t.net_bps for t in ts])
        yrs = np.asarray([days[t.day][0].year for t in ts])
        sides = np.asarray([t.side for t in ts])
        exits = [t.exit for t in ts]
        out[name] = {
            "trades": int(len(ts)), "skips": b["skips"],
            "win_rate": float((r > 0).mean()), "mean_net_r": float(r.mean()),
            "mean_gross_r": float(g.mean()), "median_net_r": float(np.median(r)),
            "mean_net_bps": float(bps.mean()),
            "exits": {e: exits.count(e) for e in ("stop", "target", "time")},
            "long_r": float(r[sides > 0].mean()) if (sides > 0).any() else float("nan"),
            "short_r": float(r[sides < 0].mean()) if (sides < 0).any() else float("nan"),
            "by_year_r": {int(y): float(r[yrs == y].mean()) for y in sorted(set(yrs.tolist()))},
            "by_coin_r": mean_by_coin(b["trades"])}
    return out


def null_claims(cal: Dict[str, Any]) -> Dict[str, Dict[str, Dict[str, float]]]:
    """Per clock and claim: the nulls' mean, min and max."""
    out: Dict[str, Dict[str, Dict[str, float]]] = {}
    for c in CLOCKS:
        keys = cal["runs"][0]["claims"][c].keys()
        out[c] = {}
        for key in keys:
            v = np.asarray([r["claims"][c][key] for r in cal["runs"]], dtype=float)
            out[c][key] = {"mean": float(np.nanmean(v)), "min": float(np.nanmin(v)),
                           "max": float(np.nanmax(v))}
    return out


def real_run(archive: Path = ARCHIVE) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_market_profile.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    bars = cut(SI.load(archive))
    cks = {c: build(bars, c) for c in CLOCKS}
    days_by = {c: ck.days for c, ck in cks.items()}
    books = books_for(cks)
    dec = decide(books, days_by, SEED)
    return {"prereg_sha256": prereg_sha(), "integrity": SI.integrity(bars),
            "sessions": {c: {"days": len(ck.days), "usable": {k: int(v.sum()) for k, v in ck.ok.items()}}
                         for c, ck in cks.items()},
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                                "mechanical_mean_r")},
            "verdicts": dec,
            "claims": {c: claims(ck, CLAIM_B) for c, ck in cks.items()},
            "null_claims": null_claims(cal),
            "rules": describe(books, days_by)}


# ---------------------------------------------------------------- report --
def _pct(x: float) -> str:
    return "n/a" if not math.isfinite(x) else f"{100 * x:.1f}%"


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# The value-area \"80% rule\" and the initial-balance fade -- results", "",
          "Generated by `research/backtest/experiments/market_profile.py`. Pre-registration: "
          f"`PREREG_market_profile.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Idea #21; "
          "discovery sessions 2020-01-01 to 2025-11-30, the locked year untouched.", ""]
    for ck, s in res["sessions"].items():
        L_.append(f"- {ck}: {s['days']} sessions; usable by coin: "
                  + ", ".join(f"{k} {v}" for k, v in s["usable"].items()) + ".")
    L_ += ["", "## Null calibration (run first)", "",
           f"{c['datasets']} direction-free archives: {c['fired_edge']} produced an 'edge' (pass needs "
           f"<= 2), {c['fired_loses']} a 'loses'. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
           "| hypothesis | mean net R a day on the nulls (the cost of trading it) | se |", "|---|---|---|"]
    for h, m in c["mechanical_mean_r"].items():
        L_.append(f"| {h} | {f(m['mean'], 3)} | {f(m['se'], 3, False)} |")
    L_ += ["", "## The registered test", "",
           "| hypothesis | mean net R a day | 95% CI | p | Holm p | halves | last 12m | harsh | neighbours "
           "| coins positive | verdict |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, v in res["verdicts"].items():
        nb = ", ".join(f"{k} {f(x, 3)}" for k, x in v["neighbours_r"].items())
        pos = sum(x > 0 for x in v["by_coin_r"].values())
        L_.append(f"| {h} | {f(v['mean_net_r_per_day'], 3)} | {f(v['ci_r'][0], 3)} to {f(v['ci_r'][1], 3)} "
                  f"| {v['p']:.4f} | {v['p_holm']:.4f} | {f(v['halves_r'][0], 3)}, {f(v['halves_r'][1], 3)} "
                  f"| {f(v['last_12m_r'], 3)} | {f(v['harsh_r'], 3)} | {nb} | {pos}/10 | **{v['verdict']}** |")
    L_ += ["", "## The post's claims as probabilities (descriptive)", "",
           "Real: pooled over the ten coins, with a 95% day-block bootstrap CI. Nulls: the same "
           "count on the 20 direction-free archives (mean, and range), i.e. what the geometry alone "
           "gives.", "",
           "| claim | clock | events | real | 95% CI | nulls (mean, range) | claimed |",
           "|---|---|---|---|---|---|---|"]
    labels = {"fill_5m": ("value fills after one 5m close inside", CLAIMED["fill"]),
              "fill_30m": ("value fills after two 30m closes inside (Dalton)", CLAIMED["fill"])}
    for kk in CLAIM_K:
        labels[f"reject_k{kk}"] = (f"IB first test: midpoint before a {kk:g} x IBR extension",
                                   CLAIMED["reject"])
    for key, (lab, claimed) in labels.items():
        for ck in res["claims"]:
            r = res["claims"][ck][key]
            nl = res["null_claims"][ck][key]
            ci = r.get("ci", [float("nan")] * 2)
            L_.append(f"| {lab} | {ck} | {r['events']} | {_pct(r['rate'])} | {_pct(ci[0])} to {_pct(ci[1])} "
                      f"| {_pct(nl['mean'])} ({_pct(nl['min'])} to {_pct(nl['max'])}) | {claimed:.0%} |")
    L_ += ["", "Neither the midpoint nor the extension by the session's end: "
           + "; ".join(f"{ck} " + ", ".join(f"k {kk:g} {_pct(res['claims'][ck][f'neither_k{kk}']['rate'])}"
                                            for kk in CLAIM_K) for ck in res["claims"]) + ".",
           "", "## Every rule (descriptive)", "",
           "| rule | trades | win rate | mean net R | mean gross R | median R | mean net bps "
           "| stop / target / time | long R | short R |", "|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in res["rules"].items():
        if not r.get("trades"):
            L_.append(f"| {k} | 0 | | | | | | | | |")
            continue
        e = r["exits"]
        L_.append(f"| {k} | {r['trades']} | {r['win_rate']:.0%} | {f(r['mean_net_r'], 3)} "
                  f"| {f(r['mean_gross_r'], 3)} | {f(r['median_net_r'], 3)} | {f(r['mean_net_bps'], 1)} "
                  f"| {e['stop']} / {e['target']} / {e['time']} | {f(r['long_r'], 3)} | {f(r['short_r'], 3)} |")
    L_ += ["", "Skipped setups (counted, as registered):", ""]
    for h in HYPOTHESES:
        sk = res["rules"][h]["skips"]
        L_.append(f"- {h}: " + ", ".join(f"{k} {v}" for k, v in sorted(sk.items())))
    for h in HYPOTHESES:
        r = res["rules"][h]
        if not r.get("trades"):
            continue
        L_ += ["", f"### {h} by year and coin (mean net R a trade)", "",
               "| " + " | ".join(str(y) for y in r["by_year_r"]) + " |", "|---" * len(r["by_year_r"]) + "|",
               "| " + " | ".join(f(x, 3) for x in r["by_year_r"].values()) + " |", "",
               "| " + " | ".join(r["by_coin_r"]) + " |", "|---" * len(r["by_coin_r"]) + "|",
               "| " + " | ".join(f(x, 3) for x in r["by_coin_r"].values()) + " |"]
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
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                              "mechanical_mean_r")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Idea #25 on history: do Hyperliquid's top traders and top vaults keep
winning? (research/smartmoney/PREREG_top_traders_history.md)

Reads what research/smartmoney/history.py downloaded. Discovery cuts every
history at 2025-12-01 before computing anything; the locked year is read only
by --final-exam, once per hypothesis, through research/program/holdout.py.

    python -m research.backtest.experiments.hl_persistence vaults --calibrate
    python -m research.backtest.experiments.hl_persistence vaults               # the real run
    python -m research.backtest.experiments.hl_persistence vaults --final-exam  # edges only, once
(and the same for `traders`; Amendment 1 decides the families separately).
Amendment 2 changes the vault family only: each list has its own eligible set
($100k+, at least its lookback old), and the test is an exact sign-flip test.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest import stats as ST
from research.backtest.experiments import trend_exits as X
from research.program import holdout as HO
from research.smartmoney import collect as C
from research.smartmoney import history as H

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "hl_persistence"
PREREG = ROOT.parent / "smartmoney" / "PREREG_top_traders_history.md"
BTC_DAILY = ROOT / "cache" / "daily_binance_ohlc" / "BTC.json"

DAY = 86_400_000
MIN_STEP_DEN = 1_000.0
CLAMP = (-1.0, 10.0)
# Accounts (PREREG "Accounts: eligibility and lists").
ACC_MIN_V = 100_000.0
ACC_LOOKBACK = 30
ACC_MIN_MOVE = 100.0
ROI_MIN_PNL = 100_000.0
MM_TURNOVER = 100.0
LIST_N, NEIGH, RANK_EXCL = 30, (15, 60), 60
MIN_ELIG_ACC = 300
# Vaults (PREREG "Vaults: eligibility and lists", as Amendment 2 changed them:
# $100k instead of $250k, and each list's vaults must be at least its lookback
# old instead of all being 180 days old).
VAULT_MIN_V = 100_000.0
VAULT_LOOKBACKS = {"HV1": 180, "HV2": 90, "HV3": 30}
VAULT_N, VAULT_NEIGH = 5, (3, 10)
MIN_ELIG_VAULT = 10
SHARE = 0.10
# Calendar.
ACC_FIRST, VAULT_FIRST = date(2024, 3, 1), date(2024, 1, 1)
DISC_LAST, EXAM_FIRST, EXAM_LAST = date(2025, 11, 1), date(2025, 12, 1), date(2026, 11, 1)
# The test.
BOOT_B, BLOCK, SEED, ALPHA = 10_000, 3, 20270701, 0.05
NULLS = 20
MAX_MISSING = 0.01
HT = ("HT1", "HT2", "HT3", "HT4")
HV = tuple(VAULT_LOOKBACKS)
HT_LIST = {"HT1": "TOP_PNL", "HT2": "TOP_ROI", "HT3": "TOP_ALLTIME", "HT4": "LOSERS"}
# Amendment 1: each family is decided on its own, at half the error budget.
# Amendment 2: the vaults use the sign-flip test and a fresh null seed (20270702 failed).
FAMILIES: Dict[str, Dict[str, Any]] = {
    "vaults": {"kind": "vaults", "hyps": HV, "alpha": 0.025, "null_seed": 20270704, "max_fired": 1,
               "test": "signflip"},
    "traders": {"kind": "accounts", "hyps": HT, "alpha": 0.025, "null_seed": 20270703, "max_fired": 1,
                "test": "bootstrap"},
}


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def month_ms(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)


def months(first: date, last: date) -> List[date]:
    out, d = [], first
    while d <= last:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def next_month(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


# ----------------------------------------------------------------- series --
@dataclass
class Series:
    t: np.ndarray       # sample times, ms
    V: np.ndarray       # account value
    P: np.ndarray       # cumulative P&L
    G: np.ndarray       # cumulative log growth of the chained step returns, G[0] = 0


def step_returns(V: np.ndarray, P: np.ndarray) -> np.ndarray:
    """Modified Dietz per step: dP / (V_start + 0.5 x net flow); 0 below $1k; clamped."""
    dP = np.diff(P)
    flow = np.diff(V) - dP
    den = V[:-1] + 0.5 * flow
    ok = den >= MIN_STEP_DEN
    r = np.zeros_like(dP)
    r[ok] = dP[ok] / den[ok]
    return np.clip(r, *CLAMP)


def make_series(av: Sequence[Sequence[float]], pnl: Sequence[Sequence[float]],
                cut_ms: Optional[int] = None, pnl_override: Optional[Sequence[Sequence[float]]] = None
                ) -> Optional[Series]:
    """Join value and P&L by sample time. `pnl_override` (perp-only P&L) replaces
    the P&L in the step returns while value and flows stay total."""
    pv = {int(t): float(v) for t, v in pnl}
    pts = sorted((int(t), float(v), pv[int(t)]) for t, v in av if int(t) in pv)
    if cut_ms is not None:
        pts = [p for p in pts if p[0] < cut_ms]
    if not pts:
        return None
    t = np.array([p[0] for p in pts], dtype=np.int64)
    V = np.array([p[1] for p in pts])
    P = np.array([p[2] for p in pts])
    r = step_returns(V, P)
    if pnl_override is not None:
        po = {int(k): float(v) for k, v in pnl_override}
        if not all(int(x) in po for x in t):
            return None
        Pp = np.array([po[int(x)] for x in t])
        dPp = np.diff(Pp)
        flow = np.diff(V) - np.diff(P)
        den = V[:-1] + 0.5 * flow
        ok = den >= MIN_STEP_DEN
        r = np.zeros_like(dPp)
        r[ok] = dPp[ok] / den[ok]
        r = np.clip(r, *CLAMP)
    G = np.concatenate([[0.0], np.cumsum(np.log1p(np.maximum(r, -0.999999)))])
    return Series(t, V, P, G)


def monthly(s: Series, starts: np.ndarray, ends: np.ndarray,
            lookbacks: Sequence[int]) -> Dict[str, np.ndarray]:
    """Everything a selection at each start needs, and each forward period's return.

    Forward: chained from the first sample at or after the start to the first
    sample at or after the end (the last sample if none). Trailing over L days:
    from the first sample at or after start - L to the last sample at or before
    the start, so a ranking never sees a later sample."""
    n = len(s.t)
    i_le = np.searchsorted(s.t, starts, side="right") - 1
    have = i_le >= 0
    j = np.where(have, i_le, 0)
    out: Dict[str, np.ndarray] = {
        "V": np.where(have, s.V[j], np.nan),
        "P": np.where(have, s.P[j], np.nan),
    }
    i30 = np.searchsorted(s.t, starts - ACC_LOOKBACK * DAY, side="right") - 1
    out["has30"] = i30 >= 0
    out["P30"] = np.where(i30 >= 0, s.P[np.maximum(i30, 0)], np.nan)
    for L in lookbacks:
        i0 = np.searchsorted(s.t, starts - L * DAY, side="left")
        ok = have & (i_le > i0)
        tr = np.zeros(len(starts))
        tr[ok] = np.expm1(s.G[i_le[ok]] - s.G[i0[ok]])
        out[f"tr{L}"] = np.where(have, tr, np.nan)
    f0 = np.searchsorted(s.t, starts, side="left")
    f1 = np.minimum(np.searchsorted(s.t, ends, side="left"), n - 1)
    ok = (f0 < n) & (f1 > f0)
    fw = np.zeros(len(starts))
    fw[ok] = np.expm1(s.G[f1[ok]] - s.G[f0[ok]])
    out["fw"] = fw
    out["V_end"] = s.V[np.clip(f1, 0, n - 1)]
    return out


# ------------------------------------------------------------------- data --
@dataclass
class Panel:
    """One kind (accounts or vaults) on one month grid."""
    kind: str
    addrs: List[str]
    months: List[date]
    cols: Dict[str, np.ndarray]          # name -> [entities x months]
    static: Dict[str, np.ndarray]        # name -> [entities]


def _stack(rows: List[Dict[str, np.ndarray]], m: int) -> Dict[str, np.ndarray]:
    keys = rows[0].keys() if rows else []
    return {k: np.vstack([r[k] for r in rows]) if rows else np.empty((0, m)) for k in keys}


def build_panel(kind: str, addrs_in: Sequence[str], read: Callable[[str], Dict[str, Any]],
                universe: Dict[str, Any], grid: Sequence[date], cut_ms: Optional[int],
                perp: bool = False) -> Panel:
    """One file at a time: each history is reduced to its monthly numbers and
    dropped (all of them at once would need gigabytes)."""
    starts = np.array([month_ms(d) for d in grid], dtype=np.int64)
    ends = np.array([month_ms(next_month(d)) for d in grid], dtype=np.int64)
    lookbacks = [ACC_LOOKBACK] if kind == "accounts" else sorted(set(VAULT_LOOKBACKS.values()))
    vinfo = {v["addr"]: v for v in universe["vaults"]}
    vlm_now = {r[0]: r[5][2] for r in universe["accounts"]}
    addrs: List[str] = []
    rows: List[Dict[str, np.ndarray]] = []
    static: Dict[str, List[Any]] = {"mm": [], "rel_ok": [], "created": []}
    for a in sorted(addrs_in):
        w = read(a)["windows"]
        at = w["allTime"]
        s = make_series(at["av"], at["pnl"], cut_ms,
                        pnl_override=w.get("perpAllTime", {}).get("pnl") if perp else None)
        if s is None:
            continue
        addrs.append(a)
        rows.append(monthly(s, starts, ends, lookbacks))
        if kind == "accounts":
            full = make_series(at["av"], at["pnl"])
            assert full is not None
            span_m = max((full.t[-1] - full.t[0]) / (30.4375 * DAY), 1.0)
            vlm = at.get("vlm")
            vlm = vlm if vlm is not None else vlm_now.get(a, 0.0)
            static["mm"].append(bool(vlm > MM_TURNOVER * float(full.V.max()) * span_m))
            static["rel_ok"].append(True)
            static["created"].append(int(full.t[0]))
        else:
            v = vinfo.get(a, {})
            static["mm"].append(False)
            static["rel_ok"].append(v.get("rel") == "normal")
            created = v.get("created")
            static["created"].append(int(created) if created is not None else int(s.t[0]))
    return Panel(kind, addrs, list(grid), _stack(rows, len(grid)),
                 {k: np.asarray(v) for k, v in static.items()})


def account_lists(P: Panel, k: int) -> Optional[Dict[str, Any]]:
    c = {name: P.cols[name][:, k] for name in ("V", "P", "P30", "has30", "tr30")}
    pnl30 = c["P"] - c["P30"]
    el = np.where((c["V"] >= ACC_MIN_V) & c["has30"].astype(bool) & (np.abs(pnl30) >= ACC_MIN_MOVE)
                  & ~P.static["mm"])[0]
    if len(el) < MIN_ELIG_ACC:
        return None

    def rank(pool: np.ndarray, key: np.ndarray) -> np.ndarray:
        return pool[np.lexsort((pool, key[pool]))][:max(NEIGH)]

    lists = {"TOP_PNL": rank(el, -pnl30), "TOP_ALLTIME": rank(el, -c["P"]), "LOSERS": rank(el, pnl30),
             "TOP_ROI": rank(el[pnl30[el] >= ROI_MIN_PNL], -c["tr30"])}
    taken = set()
    for name in lists:
        taken |= set(lists[name][:RANK_EXCL].tolist())
    pool = sorted(int(i) for i in el if int(i) not in taken)
    seed = int(P.months[k].strftime("%Y%m%d"))
    lists["RANDOM"] = np.array(random.Random(seed).sample(pool, min(LIST_N, len(pool))), dtype=int)
    return {"eligible": el, "lists": lists}


def vault_lists(P: Panel, k: int) -> Optional[Dict[str, Any]]:
    """Amendment 2: each list has its own eligible set: not HLP, value >= $100k,
    created at least the list's lookback before t (so its trailing return covers
    the whole window). A list sits out a month with fewer than 10; its control
    ALL_<list> is its own set. `eligible` (what the nulls shuffle) is the union."""
    start = month_ms(P.months[k])
    V = P.cols["V"][:, k]
    base = (V >= VAULT_MIN_V) & P.static["rel_ok"]
    union = np.zeros(len(V), dtype=bool)
    lists: Dict[str, np.ndarray] = {}
    for h, L in VAULT_LOOKBACKS.items():
        ok = base & (P.static["created"] <= start - L * DAY)
        el = np.where(ok)[0]
        if len(el) < MIN_ELIG_VAULT:
            continue
        union |= ok
        key = -P.cols[f"tr{L}"][:, k]
        lists[h] = el[np.lexsort((el, key[el]))][:max(VAULT_NEIGH)]
        lists[f"ALL_{h}"] = el
    if not lists:
        return None
    return {"eligible": np.where(union)[0], "lists": lists}


def list_months(kind: str, h: str, sels: List[Tuple[int, Dict[str, Any]]]) -> List[Tuple[int, Dict[str, Any]]]:
    """The selections a hypothesis holds: every one for the traders; for a vault
    list, the months it had enough eligible vaults."""
    return list(sels) if kind == "accounts" else [(k, s) for k, s in sels if h in s["lists"]]


def selections(P: Panel) -> List[Tuple[int, Dict[str, Any]]]:
    pick = account_lists if P.kind == "accounts" else vault_lists
    out = []
    for k in range(len(P.months)):
        sel = pick(P, k)
        if sel is not None:
            out.append((k, sel))
    return out


# ---------------------------------------------------------------- returns --
def _mean(x: np.ndarray) -> float:
    return float(x.mean()) if len(x) else 0.0          # an empty list holds cash


def series(P: Panel, sels: List[Tuple[int, Dict[str, Any]]], R: np.ndarray) -> Dict[str, Dict[str, np.ndarray]]:
    """Each hypothesis's monthly series, its neighbours and its control."""
    out: Dict[str, Dict[str, List[float]]] = {}
    if P.kind == "accounts":
        for h in HT:
            out[h] = {"main": [], "small": [], "large": [], "control": []}
        for k, sel in sels:
            r = R[:, k]
            L = sel["lists"]
            for h in HT:
                members = L[HT_LIST[h]]
                if h == "HT4":
                    f = lambda idx: _mean(np.clip(-r[idx], *CLAMP))
                else:
                    f = lambda idx: _mean(r[idx])
                out[h]["main"].append(f(members[:LIST_N]))
                out[h]["small"].append(f(members[:NEIGH[0]]))
                out[h]["large"].append(f(members[:NEIGH[1]]))
                out[h]["control"].append(f(L["RANDOM"]))
    else:
        for h in HV:
            out[h] = {"main": [], "small": [], "large": [], "control": []}
        for k, sel in sels:
            net = R[:, k] - SHARE * np.maximum(R[:, k], 0.0)
            L = sel["lists"]
            for h in HV:
                if h not in L:
                    continue                         # too few eligible for this list this month
                out[h]["main"].append(_mean(net[L[h][:VAULT_N]]))
                out[h]["small"].append(_mean(net[L[h][:VAULT_NEIGH[0]]]))
                out[h]["large"].append(_mean(net[L[h][:VAULT_NEIGH[1]]]))
                out[h]["control"].append(_mean(net[L[f"ALL_{h}"]]))
    return {h: {k: np.asarray(v, dtype=float) for k, v in d.items()} for h, d in out.items()}


def signflip_p(d: np.ndarray, B: int = BOOT_B, seed: int = SEED, one_sided: bool = False) -> float:
    """Amendment 2: the sign-flip randomization test of a zero mean. Every month's
    sign is flipped at random (B Monte Carlo draws, +1 correction). Two-sided:
    the share of draws with |mean| >= |observed|; one-sided: mean >= observed."""
    d = np.asarray(d, dtype=float)
    if not np.isfinite(d).all():
        raise ValueError("a non-finite month would read as significant")
    if len(d) < 2:
        return 1.0
    obs = float(d.mean())
    rng = np.random.default_rng(seed)
    hits = 0
    tol = 1e-12 * max(abs(obs), 1e-12)
    for lo in range(0, B, 2000):
        b = min(2000, B - lo)
        signs = rng.integers(0, 2, size=(b, len(d))) * 2.0 - 1.0
        null = (signs * d).mean(axis=1)
        hits += int((null >= obs - tol).sum()) if one_sided else int((np.abs(null) >= abs(obs) - tol).sum())
    return float((1 + hits) / (B + 1))


def decide(S: Dict[str, Dict[str, np.ndarray]], alpha: float = ALPHA, seed: int = SEED,
           B: int = BOOT_B, test: str = "bootstrap") -> Dict[str, Any]:
    if test not in ("bootstrap", "signflip"):
        raise ValueError(f"unknown test {test!r}")
    tests: Dict[str, Dict[str, Any]] = {}
    for h, s in S.items():
        d = s["main"]
        if len(d) < 4:
            tests[h] = {"months": int(len(d)), "mean": float("nan"), "p": float("nan")}
            continue
        if test == "signflip":
            tests[h] = {"months": int(len(d)), "mean": float(d.mean()), "p": signflip_p(d, B=B, seed=seed)}
            continue
        t = X.boot_diff(d, B=B, block=BLOCK, seed=seed)
        tests[h] = {"months": int(len(d)), "mean": float(d.mean()), "p": t["p"],
                    "ci": [t["ci_lo_bps_day"] / 1e4, t["ci_hi_bps_day"] / 1e4]}
    holm = ST.holm({h: x["p"] for h, x in tests.items()}, alpha)
    out: Dict[str, Any] = {}
    for h, s in S.items():
        x = tests[h]
        d = s["main"]
        if len(d) < 4:
            out[h] = {**x, "verdict": "not established", "checks": {}}
            continue
        half = len(d) // 2
        ph = holm[h]["p_holm"]
        checks = {
            "holm_p_below_alpha_and_positive": bool(ph < alpha and x["mean"] > 0),
            "positive_in_both_halves": bool(d[:half].mean() > 0 and d[half:].mean() > 0),
            "both_neighbours_positive": bool(s["small"].mean() > 0 and s["large"].mean() > 0),
            "beats_control": bool(d.mean() > s["control"].mean()),
            "positive_without_best_month": bool(np.delete(d, int(np.argmax(d))).mean() > 0),
        }
        verdict = ("edge" if all(checks.values()) else
                   "loses" if ph < alpha and x["mean"] < 0 else "not established")
        out[h] = {**x, "p_holm": ph, "verdict": verdict, "checks": checks,
                  "halves": [float(d[:half].mean()), float(d[half:].mean())],
                  "neighbours": [float(s["small"].mean()), float(s["large"].mean())],
                  "control_mean": float(s["control"].mean()),
                  "without_best_month": float(np.delete(d, int(np.argmax(d))).mean())}
    return out


def null_returns(P: Panel, sels: List[Tuple[int, Dict[str, Any]]], rng: np.random.Generator) -> np.ndarray:
    """Skill-free and direction-free: each month, shuffle the forward returns
    across that month's eligible set and flip them all by one random sign."""
    R = P.cols["fw"].copy()
    for k, sel in sels:
        el = sel["eligible"]
        R[el, k] = R[rng.permutation(el), k] * (1.0 if rng.random() < 0.5 else -1.0)
    return R


# ------------------------------------------------------------------- load --
def available(kind: str, dest: Path = H.CACHE) -> List[str]:
    """The addresses on disk; refuses if more than 1% of the universe is missing."""
    want = H.targets(kind, dest)
    have = [a for a in want if (dest / kind / f"{a}.json.gz").exists()]
    missing = 1 - len(have) / max(len(want), 1)
    if missing > MAX_MISSING:
        raise RuntimeError(f"{kind}: {missing:.1%} of the histories are missing (gate {MAX_MISSING:.0%}): "
                           "finish the download or amend")
    return have


def reader(kind: str, dest: Path = H.CACHE) -> Callable[[str], Dict[str, Any]]:
    return lambda a: dict(C.read_doc(dest / kind / f"{a}.json.gz"))


def panels(cut: bool, dest: Path = H.CACHE, kinds: Sequence[str] = ("vaults", "accounts")) -> Dict[str, Panel]:
    universe = C.read_doc(dest / "universe.json.gz")
    out = {}
    for kind in kinds:
        first = ACC_FIRST if kind == "accounts" else VAULT_FIRST
        grid = months(first, DISC_LAST) if cut else months(EXAM_FIRST, EXAM_LAST)
        out[kind] = build_panel(kind, available(kind, dest), reader(kind, dest), universe, grid,
                                HO.HOLDOUT_START_MS if cut else None)
        if cut:
            HO.check_discovery(np.array([month_ms(d) for d in grid]))
    return out


def all_series(P: Dict[str, Panel], R: Optional[Dict[str, np.ndarray]] = None
               ) -> Tuple[Dict[str, Dict[str, np.ndarray]], Dict[str, List[Tuple[int, Dict[str, Any]]]]]:
    S: Dict[str, Dict[str, np.ndarray]] = {}
    sels = {}
    for kind, p in P.items():
        sels[kind] = selections(p)
        S.update(series(p, sels[kind], p.cols["fw"] if R is None else R[kind]))
    return S, sels


# -------------------------------------------------------------- the runs --
def calibrate(P: Dict[str, Panel], family: str, n: int = NULLS, B: int = BOOT_B) -> Dict[str, Any]:
    fam = FAMILIES[family]
    P = {fam["kind"]: P[fam["kind"]]}
    _, sels = all_series(P)
    seed = fam["null_seed"]
    rng = np.random.default_rng(seed)
    runs = []
    for i in range(n):
        R = {kind: null_returns(p, sels[kind], rng) for kind, p in P.items()}
        S = {}
        for kind, p in P.items():
            S.update(series(p, sels[kind], R[kind]))
        dec = decide(S, alpha=fam["alpha"], seed=SEED + 1 + i, B=B, test=fam["test"])
        runs.append({"fired": [h for h, x in dec.items() if x["verdict"] == "edge"],
                     "loses": [h for h, x in dec.items() if x["verdict"] == "loses"],
                     "means": {h: x["mean"] for h, x in dec.items()}})
    fired = sum(1 for r in runs if r["fired"])
    return {"family": family, "datasets": n, "fired": fired, "passed": fired <= fam["max_fired"],
            "runs": runs, "prereg_sha256": prereg_sha(), "seed": seed}


def btc_monthly(grid: Sequence[date], cut_ms: Optional[int]) -> np.ndarray:
    bars = json.loads(BTC_DAILY.read_text())
    t = np.array([b[0] for b in bars], dtype=np.int64)
    c = np.array([b[4] for b in bars])
    if cut_ms is not None:
        keep = t < cut_ms
        t, c = t[keep], c[keep]
    out = []
    for d in grid:
        i0 = int(np.searchsorted(t, month_ms(d), side="left"))
        i1 = min(int(np.searchsorted(t, month_ms(next_month(d)), side="left")), len(t) - 1)
        out.append(c[i1] / c[i0] - 1 if i0 < len(t) and i1 > i0 else np.nan)
    return np.asarray(out)


def avg_ranks(x: np.ndarray) -> np.ndarray:
    """Ranks 1..n, ties sharing their average rank."""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x))
    ranks[order] = np.arange(1, len(x) + 1)
    for v in np.unique(x):
        tie = x == v
        if tie.sum() > 1:
            ranks[tie] = ranks[tie].mean()
    return ranks


def rank_ic(p: Panel, h: str, mine: List[Tuple[int, Dict[str, Any]]]) -> Dict[str, Any]:
    """Descriptive (decides nothing): each month, the rank correlation between a
    vault's trailing return and its next month's return across the list's
    eligible set. Persistence would show as a positive mean."""
    L = VAULT_LOOKBACKS[h]
    ics = []
    for k, s in mine:
        el = s["lists"][f"ALL_{h}"]
        x, y = avg_ranks(p.cols[f"tr{L}"][el, k]), avg_ranks(p.cols["fw"][el, k])
        if x.std() > 0 and y.std() > 0:
            ics.append(float(np.corrcoef(x, y)[0, 1]))
    ic = np.asarray(ics)
    return {"months": int(len(ic)), "mean": float(ic.mean()) if len(ic) else float("nan"),
            "t": float(ic.mean() / ic.std(ddof=1) * math.sqrt(len(ic))) if len(ic) > 2 and ic.std() > 0
            else float("nan"),
            "share_positive": float((ic > 0).mean()) if len(ic) else float("nan")}


def describe(P: Dict[str, Panel], S: Dict[str, Dict[str, np.ndarray]],
             sels: Dict[str, List[Tuple[int, Dict[str, Any]]]], cut: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for kind, p in P.items():
        ks = [k for k, _ in sels[kind]]
        out[f"{kind}_months_used"] = [p.months[k].isoformat() for k in ks]
        out[f"{kind}_months_skipped"] = len(p.months) - len(ks)
        counts = [len(s["eligible"]) for _, s in sels[kind]]
        out[f"{kind}_eligible"] = {"min": min(counts), "median": float(np.median(counts)), "max": max(counts)} \
            if counts else {}
        btc_grid = btc_monthly(p.months, HO.HOLDOUT_START_MS if cut else None)
        names = HT if kind == "accounts" else HV
        for h in names:
            mine = list_months(kind, h, sels[kind])
            d = S[h]["main"]
            btc = btc_grid[[k for k, _ in mine]] if mine else np.array([])
            m = np.isfinite(btc)
            stay = []
            key = HT_LIST[h] if kind == "accounts" else h
            size = LIST_N if kind == "accounts" else VAULT_N
            for (k0, s0), (k1, s1) in zip(mine, mine[1:]):
                a0, a1 = set(s0["lists"][key][:size].tolist()), set(s1["lists"][key][:size].tolist())
                if a0:
                    stay.append(len(a0 & a1) / len(a0))
            ended = []
            for k, s in mine:
                mem = s["lists"][key][:size]
                if len(mem):
                    ended.append(float((p.cols["V_end"][mem, k] < MIN_STEP_DEN).mean()))
            out[h] = {"months": int(len(d)), "months_held": [p.months[k].isoformat() for k, _ in mine],
                      "mean": float(d.mean()) if len(d) else float("nan"),
                      "sharpe": float(d.mean() / d.std(ddof=1) * math.sqrt(12)) if len(d) > 2 and d.std() > 0 else float("nan"),
                      "worst": float(d.min()) if len(d) else float("nan"),
                      "share_positive": float((d > 0).mean()) if len(d) else float("nan"),
                      "control_mean": float(S[h]["control"].mean()) if len(d) else float("nan"),
                      "corr_btc": float(np.corrcoef(d[m], btc[m])[0, 1]) if m.sum() > 2 else float("nan"),
                      "autocorr_lag1": float(np.corrcoef(d[:-1], d[1:])[0, 1])
                      if len(d) > 3 and d[:-1].std() > 0 and d[1:].std() > 0 else float("nan"),
                      "members_staying": float(np.mean(stay)) if stay else float("nan"),
                      "members_ended": float(np.mean(ended)) if ended else float("nan")}
            if kind == "accounts":
                out[h]["mean_after_1pct_copy_cost"] = out[h]["mean"] - 0.01
            else:
                sizes = [len(s["lists"][f"ALL_{h}"]) for _, s in mine]
                out[h]["eligible"] = {"min": min(sizes), "median": float(np.median(sizes)), "max": max(sizes)} \
                    if sizes else {}
                out[h]["rank_ic"] = rank_ic(p, h, mine)
        b = btc_grid[ks][np.isfinite(btc_grid[ks])] if ks else np.array([])
        out[f"{kind}_btc_mean"] = float(b.mean()) if len(b) else float("nan")
    return out


def reference_vaults(cut: bool, dest: Path = H.CACHE) -> Dict[str, Any]:
    """HLP and the hand-picked vaults over the vault months (descriptive)."""
    universe = C.read_doc(dest / "universe.json.gz")
    hlp = C.hlp_address([v for v in universe["vaults"]])
    grid = months(VAULT_FIRST, DISC_LAST) if cut else months(EXAM_FIRST, EXAM_LAST)
    starts = np.array([month_ms(d) for d in grid], dtype=np.int64)
    ends = np.array([month_ms(next_month(d)) for d in grid], dtype=np.int64)
    out = {}
    for name, a in [("HLP", hlp)] + [(f"picked_{k + 1}", x) for k, x in enumerate(C.OPERATOR_VAULTS)]:
        f = dest / "vaults" / f"{a}.json.gz"
        if not a or not f.exists():
            continue
        at = C.read_doc(f)["windows"]["allTime"]
        s = make_series(at["av"], at["pnl"], HO.HOLDOUT_START_MS if cut else None)
        if s is None:
            continue
        m = monthly(s, starts, ends, [])
        live = m["V"] >= MIN_STEP_DEN
        fw = m["fw"][live]
        out[name] = {"months": int(live.sum()), "mean_net": float((fw - SHARE * np.maximum(fw, 0)).mean())
                     if live.any() else float("nan")}
    return out


def real_run(family: str, dest: Path = H.CACHE) -> Dict[str, Any]:
    fam = FAMILIES[family]
    cal_path = RESULTS / f"null_calibration_{family}.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_top_traders_history.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    if cal.get("family") != family:
        raise RuntimeError(f"that calibration is not for the {family} family")
    P = panels(cut=True, dest=dest, kinds=(fam["kind"],))
    S, sels = all_series(P)
    dec = decide(S, alpha=fam["alpha"], test=fam["test"])
    res: Dict[str, Any] = {"family": family, "alpha": fam["alpha"], "prereg_sha256": prereg_sha(),
                           "universe": C.read_doc(dest / "universe.json.gz")["meta"],
                           "calibration": {k: cal[k] for k in ("datasets", "fired", "passed")},
                           "decisions": dec, "describe": describe(P, S, sels, cut=True)}
    if family == "vaults":
        res["reference_vaults"] = reference_vaults(cut=True, dest=dest)
    else:
        res["perp_only"] = perp_only(P["accounts"], sels["accounts"], dest)
    return res


def perp_only(main: Panel, sels: List[Tuple[int, Dict[str, Any]]], dest: Path = H.CACHE) -> Dict[str, Any]:
    """The HT lists as selected, earning perp-only P&L over total equity
    (descriptive). Where the perp history does not line up, the total return stands in."""
    pp = build_panel("accounts", main.addrs, reader("accounts", dest), C.read_doc(dest / "universe.json.gz"),
                     main.months, HO.HOLDOUT_START_MS, perp=True)
    where = {a: i for i, a in enumerate(pp.addrs)}
    R = main.cols["fw"].copy()
    hit = np.array([a in where for a in main.addrs])
    rows = np.array([where[a] for a in main.addrs if a in where], dtype=int)
    R[hit] = pp.cols["fw"][rows]
    S = series(main, sels, R)
    return {"means": {h: float(S[h]["main"].mean()) if len(S[h]["main"]) else float("nan") for h in HT},
            "share_with_perp_history": float(hit.mean()) if len(hit) else float("nan")}


def exam_p(d: np.ndarray, seed: int = SEED, B: int = BOOT_B) -> float:
    """One-sided p of a positive mean: centred circular block bootstrap."""
    n = len(d)
    if n < 2:
        return 1.0
    rng = np.random.default_rng(seed)
    nb, step = -(-n // BLOCK), np.arange(BLOCK)
    mean = d.mean()
    draws = np.empty(B)
    for i in range(B):
        idx = ((rng.integers(0, n, nb)[:, None] + step[None, :]) % n).ravel()[:n]
        draws[i] = d[idx].mean()
    return float((1 + int(((draws - mean) >= mean).sum())) / (B + 1))


def final_exam(family: str, dest: Path = H.CACHE) -> Dict[str, Any]:
    """One sitting of the locked year for each discovery edge, recorded first."""
    res_path = RESULTS / f"results_{family}.json"
    if not res_path.exists():
        raise RuntimeError("no discovery result yet")
    res = json.loads(res_path.read_text())
    if res["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed since discovery")
    edges = [h for h, x in res["decisions"].items() if x["verdict"] == "edge"]
    if not edges:
        return {"edges": [], "note": "no discovery edge: nothing sits the exam"}
    P = panels(cut=False, dest=dest, kinds=(FAMILIES[family]["kind"],))   # load and check before any seat
    for h in edges:
        HO.final_exam(f"25-{h}", prereg_sha())
    S, _ = all_series(P)
    out = {}
    for h in edges:
        d = S[h]["main"]
        p1 = signflip_p(d, one_sided=True) if FAMILIES[family]["test"] == "signflip" else exam_p(d)
        out[h] = {"months": int(len(d)), "mean": float(d.mean()) if len(d) else float("nan"),
                  "p_one_sided": p1, "passed": bool(len(d) and d.mean() > 0 and p1 < ALPHA)}
    return {"family": family, "prereg_sha256": prereg_sha(), "edges": edges, "exam": out}


def render(res: Dict[str, Any]) -> str:
    lines = [f"# Idea #25 on history: {res['family']} (Holm within the family, alpha {res['alpha']})\n",
             f"Pre-registration `{res['prereg_sha256'][:16]}...`; calibration {res['calibration']}.\n",
             "| hypothesis | months | mean / month | Holm p | verdict | halves | neighbours | control |",
             "|---|---|---|---|---|---|---|---|"]
    for h, x in res["decisions"].items():
        if "checks" not in x or not x["checks"]:
            lines.append(f"| {h} | {x['months']} | - | - | {x['verdict']} | | | |")
            continue
        lines.append(f"| {h} | {x['months']} | {100 * x['mean']:+.2f}% | {x['p_holm']:.3f} | **{x['verdict']}** | "
                     f"{100 * x['halves'][0]:+.2f}% / {100 * x['halves'][1]:+.2f}% | "
                     f"{100 * x['neighbours'][0]:+.2f}% / {100 * x['neighbours'][1]:+.2f}% | "
                     f"{100 * x['control_mean']:+.2f}% |")
    return "\n".join(lines) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("family", choices=sorted(FAMILIES))
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--final-exam", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    f = a.family
    if a.calibrate:
        cal = calibrate(panels(cut=True, kinds=(FAMILIES[f]["kind"],)), f)
        (RESULTS / f"null_calibration_{f}.json").write_text(json.dumps(cal, indent=1, default=float))
        print(json.dumps({k: cal[k] for k in ("family", "datasets", "fired", "passed")}))
        return 0
    if a.final_exam:
        ex = final_exam(f)
        (RESULTS / f"final_exam_{f}.json").write_text(json.dumps(ex, indent=1, default=float))
        print(json.dumps(ex, default=float))
        return 0
    res = real_run(f)
    (RESULTS / f"results_{f}.json").write_text(json.dumps(res, indent=1, default=float))
    (RESULTS / f"REPORT_{f}.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

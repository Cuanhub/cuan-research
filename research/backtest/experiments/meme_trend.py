"""H-MEME: trend-following on Hyperliquid's meme and high-volatility perps.

Pre-registered in research/backtest/PREREG_meme_trend.md; read that first.

    python -m research.backtest.experiments.meme_trend --fetch
    python -m research.backtest.experiments.meme_trend --integrity
    python -m research.backtest.experiments.meme_trend --calibrate
    python -m research.backtest.experiments.meme_trend
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest import data as D
from research.backtest import stats as S
from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X

ROOT = T.ROOT
ARCHIVE = ROOT / "cache" / "meme_1d"
RESULTS = ROOT / "results" / "meme_trend"
PREREG = ROOT / "PREREG_meme_trend.md"
URL = "https://api.hyperliquid.xyz/info"
DAY_MS = 86_400_000
PACE_SEC = 10.0
EXCLUDED = {"BTC", "ETH", "BNB", "SOL", "XRP", "ADA", "DOGE", "AVAX", "LINK", "DOT"}
MIN_DAYS = 60
VOL_MIN = 1.00                  # annualised, over the last 30 daily returns
NOTIONAL_MIN = 1_000_000.0      # median daily notional over the last 30 days
TAKER_BPS = 4.32
SLIP_BPS = 30.0
HARSH_SLIP_BPS = 60.0
FUND_LONG_YEAR = 0.20
SEED = 20261206
NULL_SEED = 20261207
NULLS = 20
BOOT_B = 10_000
BLOCK = 28
ALPHA = 0.05
SLEEVE_USD = 150.0


def traded(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Clarification 1: from the first bar with a nonzero trade count."""
    for i, r in enumerate(rows):
        if int(r.get("n") or 0) > 0:
            return rows[i:]
    return []


def fetch(dst: Path = ARCHIVE, pace: float = PACE_SEC) -> Dict[str, Any]:
    import requests
    dst.mkdir(parents=True, exist_ok=True)
    meta = requests.post(URL, json={"type": "meta"}, timeout=30).json()
    uni = [(a["name"], bool(a.get("isDelisted"))) for a in meta["universe"]]
    now = int(time.time() * 1000)
    manifest: Dict[str, Any] = {"source": D.SOURCE, "fetched_ms": now, "coins": {},
                                "excluded": {}}
    for k, (coin, delisted) in enumerate(uni):
        if coin in EXCLUDED:
            manifest["excluded"][coin] = "trend book coin"
            continue
        time.sleep(pace)
        try:
            raw = requests.post(URL, json={"type": "candleSnapshot", "req": {
                "coin": coin, "interval": "1d", "startTime": 0, "endTime": now}},
                timeout=30).json()
        except Exception as e:                                   # noqa: BLE001
            manifest["excluded"][coin] = f"fetch failed: {type(e).__name__}"
            continue
        rows = traded(D.normalise(raw if isinstance(raw, list) else [], now, DAY_MS))
        v = D.validate(rows, DAY_MS)
        if len(rows) < 60 or not v["usable"]:
            manifest["excluded"][coin] = f"{len(rows)} traded days, usable {v['usable']}"
            continue
        safe = hashlib.sha256(coin.encode()).hexdigest()[:12]
        (dst / f"{safe}.json").write_text(json.dumps(rows))
        manifest["coins"][coin] = {**v, "file": f"{safe}.json", "delisted": delisted,
                                   "first_t": rows[0]["t"], "last_t": rows[-1]["t"],
                                   "sha256": D.digest(rows)}
        print(f"{k + 1}/{len(uni)} {coin}: {len(rows)} days{' (delisted)' if delisted else ''}",
              flush=True)
    (dst / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


# ------------------------------------------------------------------ panel --
def load(archive: Path = ARCHIVE) -> Tuple[np.ndarray, List[str], np.ndarray, np.ndarray,
                                           np.ndarray, np.ndarray, np.ndarray]:
    """(day ms, coins, O, H, L, C, V [day x coin]); NaN where a coin has no bar.
    Each coin's rows verified against the manifest."""
    man = json.loads((archive / "manifest.json").read_text())
    rows: Dict[str, List[Dict[str, Any]]] = {}
    for coin, m in sorted(man["coins"].items()):
        r = json.loads((archive / m["file"]).read_text())
        if D.digest(r) != m["sha256"]:
            raise ValueError(f"{coin}: bars do not match the manifest")
        rows[coin] = r
    coins = list(rows)
    t0 = min(r[0]["t"] for r in rows.values())
    t1 = max(r[-1]["t"] for r in rows.values())
    days = np.arange(t0, t1 + DAY_MS, DAY_MS, dtype=np.int64)
    shape = (len(days), len(coins))
    O, H, L, C, V = (np.full(shape, np.nan) for _ in range(5))
    for j, c in enumerate(coins):
        for b in rows[c]:
            i = (b["t"] - t0) // DAY_MS
            O[i, j], H[i, j], L[i, j], C[i, j], V[i, j] = b["o"], b["h"], b["l"], b["c"], b["v"]
    return days, coins, O, H, L, C, V


def integrity(C: np.ndarray, coins: Sequence[str], man: Dict[str, Any]) -> Dict[str, Any]:
    inside = 0
    for j in range(C.shape[1]):
        ok = np.where(np.isfinite(C[:, j]))[0]
        inside += int(ok[-1] - ok[0] + 1 - len(ok))
    m = man["coins"]
    return {"coins": len(coins), "delisted": int(sum(v["delisted"] for v in m.values())),
            "missing_days_inside_histories": inside,
            "gaps": int(sum(v["gaps"] for v in m.values())),
            "excluded": man["excluded"]}


@dataclass
class Feats:
    elig: np.ndarray            # [day x coin]
    vol: np.ndarray             # annualised, last 30 returns


def features(C: np.ndarray, V: np.ndarray) -> Feats:
    import pandas as pd
    lr = np.vstack([np.full((1, C.shape[1]), np.nan), np.log(C[1:] / C[:-1])])
    vol = pd.DataFrame(lr).rolling(30, min_periods=30).std().to_numpy() * math.sqrt(365)
    med = pd.DataFrame(V * C).rolling(30, min_periods=30).median().to_numpy()
    count = np.cumsum(np.isfinite(C), axis=0)
    with np.errstate(invalid="ignore"):
        elig = (count >= MIN_DAYS) & (vol >= VOL_MIN) & (med >= NOTIONAL_MIN) & np.isfinite(C)
    return Feats(elig, vol)


# ------------------------------------------------------------------ rules --
@dataclass(frozen=True)
class Rule:
    name: str
    kind: str                                  # "mt1" or "mt2"
    lookbacks: Tuple[int, ...] = (14, 28, 56)
    breakout: int = 28
    slip_bps: float = SLIP_BPS


MT1 = Rule("MT1", "mt1")
MT2 = Rule("MT2", "mt2")
HYPOTHESES: Dict[str, Rule] = {"MT1": MT1, "MT2": MT2}
NEIGHBOURS: Dict[str, Tuple[Rule, Rule]] = {
    "MT1": (replace(MT1, name="MT1_fast", lookbacks=(7, 14, 28)),
            replace(MT1, name="MT1_slow", lookbacks=(28, 56, 112))),
    "MT2": (replace(MT2, name="MT2_14", breakout=14), replace(MT2, name="MT2_56", breakout=56)),
}


def harsh(rule: Rule) -> Rule:
    return replace(rule, name=rule.name + "_harsh", slip_bps=HARSH_SLIP_BPS)


def _lag(C: np.ndarray, k: int) -> np.ndarray:
    out = np.full_like(C, np.nan)
    out[k:] = C[:-k]
    return out


def run(rule: Rule, C: np.ndarray, F: Feats) -> Dict[str, Any]:
    """One book on capital 1, fixed. Day t's pass trades at C[t]; its P&L is
    day t+1. A coin with no bar on t+1 (delisted, or a gap) is closed at C[t]
    at the harsh slippage. Returns net [day], per-coin contribution, and
    whether anything was held each day."""
    Dn, N = C.shape
    cost = (TAKER_BPS + rule.slip_bps) / 1e4
    forced = (TAKER_BPS + HARSH_SLIP_BPS) / 1e4
    fund = FUND_LONG_YEAR / 365
    net, held_any = np.zeros(Dn), np.zeros(Dn, dtype=bool)
    contrib = np.zeros(N)
    u = np.zeros(N)
    peak = np.zeros(N)
    if rule.kind == "mt1":
        rets = [C / _lag(C, k) - 1.0 for k in rule.lookbacks]
        with np.errstate(invalid="ignore"):
            ok = np.all([np.isfinite(r) for r in rets], axis=0)
            sig = np.where(ok, np.mean([np.sign(np.nan_to_num(r)) for r in rets], axis=0), 0.0)
    else:
        prev_max = np.full_like(C, np.nan)
        import pandas as pd
        prev_max[1:] = pd.DataFrame(C).rolling(rule.breakout - 1,
                                               min_periods=rule.breakout - 1).max().to_numpy()[:-1]
        r_l = C / _lag(C, rule.breakout) - 1.0
    for t in range(Dn - 1):
        m = C[t]
        alive = np.isfinite(C[t + 1]) & np.isfinite(m)
        mm = np.nan_to_num(m)
        w = u * mm
        if rule.kind == "mt1":
            can = F.elig[t] & alive & (sig[t] != 0)
            n = max(int(can.sum()), 1)
            with np.errstate(invalid="ignore", divide="ignore"):
                tgt = np.where(can, sig[t] * (0.40 / F.vol[t]) / n, 0.0)
            tgt = np.clip(tgt, -1.0 / n, 1.0 / n)
            move = ((np.sign(tgt) != np.sign(w)) | (tgt == 0.0)
                    | (np.abs(tgt - w) > T.BAND * np.abs(tgt)))
            new = np.where(move, tgt, w)
            traded = np.abs(new - w)
            c_n = traded * np.where(~alive & (u != 0), forced, cost)
            u = np.where(new != 0, new / np.where(mm > 0, mm, 1.0), 0.0)
        else:
            held = u != 0
            with np.errstate(invalid="ignore"):
                peak = np.where(held, np.maximum(peak, mm), 0.0)
                out = held & ((mm <= 0.75 * peak) | ~alive)
            c_n = np.where(out, np.abs(u * mm) * np.where(alive, cost, forced), 0.0)
            u = np.where(out, 0.0, u)
            peak = np.where(out, 0.0, peak)
            slots = 10 - int((u != 0).sum())
            if slots > 0:
                with np.errstate(invalid="ignore"):
                    cand = F.elig[t] & alive & (u == 0) & np.isfinite(prev_max[t]) & (m > prev_max[t])
                idx = np.where(cand)[0]
                if len(idx):
                    order = idx[np.argsort(-np.nan_to_num(r_l[t, idx], nan=-np.inf), kind="stable")]
                    for j in order[:slots]:
                        u[j] = 0.10 / mm[j]
                        peak[j] = mm[j]
                        c_n[j] += 0.10 * cost
        nxt = np.nan_to_num(C[t + 1])
        pnl = np.where(u != 0, u * (nxt - mm), 0.0)
        f_n = np.where(u > 0, u * mm, 0.0) * fund
        net[t] = pnl.sum() - c_n.sum() - f_n.sum()
        contrib += pnl - c_n - f_n
        held_any[t] = bool((u != 0).any())
    if not np.isfinite(net).all():
        raise ValueError(f"{rule.name}: a non-finite daily net")
    return {"net": net, "contrib": contrib, "held": held_any}


# ------------------------------------------------------------------ tests --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def window(F: Feats) -> np.ndarray:
    """The test days: from the first day any coin is eligible to the last
    day with a next day."""
    first = int(np.argmax(F.elig.any(axis=1)))
    return np.arange(first, F.elig.shape[0] - 1)


def all_rules() -> List[Rule]:
    return [*HYPOTHESES.values(), *[r for p in NEIGHBOURS.values() for r in p],
            *[harsh(r) for r in HYPOTHESES.values()]]


def without(C: np.ndarray, V: np.ndarray, j: int) -> Tuple[np.ndarray, np.ndarray]:
    C2, V2 = C.copy(), V.copy()
    C2[:, j] = np.nan
    V2[:, j] = np.nan
    return C2, V2


def decide(C: np.ndarray, V: np.ndarray, seed: int) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    F = features(C, V)
    win = window(F)
    books = {r.name: run(r, C, F) for r in all_rules()}
    res = {h: X.boot_diff(books[h]["net"][win], B=BOOT_B, block=BLOCK, seed=seed)
           for h in HYPOTHESES}
    holm = S.holm({h: r["p"] for h, r in res.items()}, ALPHA)
    out: Dict[str, Any] = {}
    for h, rule in HYPOTHESES.items():
        d = books[h]["net"][win]
        half = len(d) // 2
        best = int(np.argmax(books[h]["contrib"]))
        C2, V2 = without(C, V, best)
        F2 = features(C2, V2)
        d2 = run(rule, C2, F2)["net"][win]
        nb = {r.name: float(books[r.name]["net"][win].mean()) for r in NEIGHBOURS[h]}
        hd = float(books[h + "_harsh"]["net"][win].mean())
        r = res[h]
        checks = {"holm_p_below_0.05_and_positive": holm[h]["p_holm"] < ALPHA and r["mean_bps_day"] > 0,
                  "positive_in_both_halves": bool(d[:half].mean() > 0 and d[half:].mean() > 0),
                  "positive_under_harsh_slippage": hd > 0,
                  "both_neighbours_positive": all(v > 0 for v in nb.values()),
                  "positive_without_its_best_coin": bool(d2.mean() > 0)}
        word = ("edge" if all(checks.values()) else
                "loses" if holm[h]["p_holm"] < ALPHA and r["mean_bps_day"] < 0 else "not established")
        out[h] = {"rule": asdict(rule), **r, "p_holm": float(holm[h]["p_holm"]),
                  "halves_bps_day": [float(d[:half].mean() * 1e4), float(d[half:].mean() * 1e4)],
                  "harsh_bps_day": hd * 1e4, "neighbours_bps_day": {k: v * 1e4 for k, v in nb.items()},
                  "best_coin_index": best, "without_best_bps_day": float(d2.mean() * 1e4),
                  "checks": checks, "verdict": word}
    return out, {"books": books, "window": win, "feats": F}


def calibrate(archive: Path = ARCHIVE, n: int = NULLS, seed: int = NULL_SEED) -> Dict[str, Any]:
    _, _, O, H, L, C, V = load(archive)
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    mech: Dict[str, List[float]] = {h: [] for h in HYPOTHESES}
    for k in range(n):
        _, _, _, Cn = X.null_ohlc(O, H, L, C, rng)
        dec, _ = decide(Cn, V, SEED + 100 + k)
        for h in HYPOTHESES:
            mech[h].append(dec[h]["mean_bps_day"])
        runs.append({"dataset": k, "verdicts": {h: v["verdict"] for h, v in dec.items()},
                     "mean_bps_day": {h: v["mean_bps_day"] for h, v in dec.items()},
                     "p_holm": {h: v["p_holm"] for h, v in dec.items()}})
        print(f"null {k}: {runs[-1]['verdicts']} {runs[-1]['mean_bps_day']}", flush=True)
    fired = sum(any(v == "edge" for v in r["verdicts"].values()) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_loses": int(sum(any(v == "loses" for v in r["verdicts"].values()) for r in runs)),
            "passed": bool(fired <= 2),
            "mechanical_bps_day": {h: {"mean": float(np.mean(v)), "se": float(np.std(v, ddof=1) / math.sqrt(n))}
                                   for h, v in mech.items()},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def trend_book_daily() -> Dict[int, float]:
    times, O, H, L, C = X.load()
    W = X.targets(C)
    days = X.pnl_days(times, C)
    net = X.run(X.BASE, days, O[None], H[None], L[None], C[None], W[None])["net"][0]
    return {int(times[d]) // DAY_MS + 1: float(v) for d, v in zip(days, net)}


def real_run(archive: Path = ARCHIVE) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_meme_trend.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    days, coins, O, H, L, C, V = load(archive)
    man = json.loads((archive / "manifest.json").read_text())
    dec, ctx = decide(C, V, SEED)
    win, books, F = ctx["window"], ctx["books"], ctx["feats"]
    tb = trend_book_daily()
    table = {}
    for name, b in books.items():
        x = b["net"][win]
        eq = SLEEVE_USD * np.cumprod(1 + x)
        con = b["contrib"]
        order = np.argsort(con)
        total = float(con.sum())
        keys = [int(days[t]) // DAY_MS + 1 for t in win]
        both = [(x[i], tb[k]) for i, k in enumerate(keys) if k in tb]
        ba = np.asarray(both, dtype=float).reshape(-1, 2)
        corr = float(np.corrcoef(ba[:, 0], ba[:, 1])[0, 1]) if len(ba) > 100 else float("nan")
        sd = x.std(ddof=1)
        table[name] = {**X.describe(x),
                       "skew": float(((x - x.mean()) ** 3).mean() / sd ** 3) if sd > 0 else 0.0,
                       "time_in_market": float(b["held"][win].mean()),
                       "best_coins": [(coins[j], float(con[j] * 100)) for j in order[::-1][:5]],
                       "worst_coins": [(coins[j], float(con[j] * 100)) for j in order[:5]],
                       "best_coin_share_of_total": float(con.max() / total) if total > 0 else float("nan"),
                       "corr_with_trend_book": corr,
                       "sleeve_150_compounded_end": float(eq[-1]),
                       "sleeve_150_compounded_low": float(min(SLEEVE_USD, eq.min()))}
    for h in dec:
        dec[h]["best_coin"] = coins[dec[h].pop("best_coin_index")]
    eligible_per_day = F.elig[win].sum(axis=1)
    return {"prereg_sha256": prereg_sha(), "integrity": integrity(C, coins, man),
            "first_day": T.iso(int(days[win[0]]) + DAY_MS), "last_day": T.iso(int(days[win[-1]]) + DAY_MS),
            "days": int(len(win)),
            "eligible_per_day": {"median": float(np.median(eligible_per_day)),
                                 "max": int(eligible_per_day.max())},
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                                "mechanical_bps_day")},
            "verdicts": dec, "rules": table}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Trend on meme and high-volatility perps -- results", "",
          "Generated by `research/backtest/experiments/meme_trend.py`. Pre-registration: "
          f"`PREREG_meme_trend.md` (SHA-256 `{res['prereg_sha256'][:16]}...`).", "",
          f"P&L days {res['first_day']} to {res['last_day']} ({res['days']}). "
          f"{res['integrity']['coins']} coins ({res['integrity']['delisted']} delisted); eligible "
          f"on a day: median {res['eligible_per_day']['median']:.0f}, max {res['eligible_per_day']['max']}. "
          "Capital fixed; returns on the sleeve.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_edge']} produced an 'edge' (pass needs <= 2), "
          f"{c['fired_loses']} a 'loses'. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "| rule | mean on the nulls, bps a day | se |", "|---|---|---|"]
    for h, m in c["mechanical_bps_day"].items():
        L_.append(f"| {h} | {f(m['mean'])} | {f(m['se'], sign=False)} |")
    L_ += ["", "## The registered test", "",
           "| rule | bps a day | 95% CI | p | Holm p | halves | harsh | neighbours | without best coin | verdict |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for h, v in res["verdicts"].items():
        nb = ", ".join(f"{k} {f(x)}" for k, x in v["neighbours_bps_day"].items())
        L_.append(f"| {h} | {f(v['mean_bps_day'])} | {f(v['ci_lo_bps_day'])} to {f(v['ci_hi_bps_day'])} "
                  f"| {v['p']:.4f} | {v['p_holm']:.4f} | {f(v['halves_bps_day'][0])}, {f(v['halves_bps_day'][1])} "
                  f"| {f(v['harsh_bps_day'])} | {nb} | {v['best_coin']} out: {f(v['without_best_bps_day'])} "
                  f"| **{v['verdict']}** |")
    L_ += ["", "## Every rule (descriptive)", "",
           "| rule | return %/yr | vol % | Sharpe | worst drawdown % | skew | in market | corr with trend book "
           "| $150 compounded: end (low) | best coin share |", "|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in res["rules"].items():
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} | {f(r['sharpe'])} "
                  f"| {f(r['max_drawdown_pct'], 1)} | {f(r['skew'])} | {r['time_in_market']:.0%} "
                  f"| {f(r['corr_with_trend_book'])} | ${r['sleeve_150_compounded_end']:,.0f} "
                  f"(${r['sleeve_150_compounded_low']:,.0f}) | {r['best_coin_share_of_total']:.0%} |")
    for h in HYPOTHESES:
        r = res["rules"][h]
        L_ += ["", f"{h} best coins (% of capital): " + ", ".join(f"{c_} {x:+.1f}" for c_, x in r["best_coins"]),
               f"{h} worst coins: " + ", ".join(f"{c_} {x:+.1f}" for c_, x in r["worst_coins"])]
    L_.append("")
    return "\n".join(L_)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--integrity", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.fetch:
        m = fetch()
        print(f"kept {len(m['coins'])}, excluded {len(m['excluded'])}")
        return 0
    if a.integrity:
        _, coins, _, _, _, C, _ = load()
        print(json.dumps(integrity(C, coins, json.loads((ARCHIVE / "manifest.json").read_text())), indent=1))
        return 0
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                              "mechanical_bps_day")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""H-LOCK: lock in half the profit once a trend trade is 20% up?

Pre-registered in research/backtest/PREREG_trend_lock.md; read that first.
Archive, book, fills and statistics are the exit study's
(research/backtest/experiments/trend_exits.py), reused, not copied: this adds
only the lock stop.

    python -m research.backtest.experiments.trend_lock --calibrate
    python -m research.backtest.experiments.trend_lock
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

from research.backtest import stats as S
from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X

ROOT = T.ROOT
RESULTS = ROOT / "results" / "trend_lock"
PREREG = ROOT / "PREREG_trend_lock.md"
COINS = X.COINS
DAY_MS = X.DAY_MS
SEED = 20261124
NULL_SEED = 20261125
NULLS = 20
ALPHA = 0.05
CAPITAL_USD = X.CAPITAL_USD


@dataclass(frozen=True)
class Rule:
    """BASE plus an optional lock. Distances are fractions of price; 0.20 is
    a 20% move, 100% of the margin at the book's 5x setting."""
    name: str
    lock_at: Optional[float] = None     # a pass sees this profit from the average entry
    keep: float = 0.5                   # the stop keeps this share of the profit
    trail: bool = False                 # False: of lock_at; True: of the best pass so far
    daily_stop: float = X.BASE_STOP
    stop_slip_bps: float = X.STOP_SLIP_BPS


BASE = Rule("BASE")
HYPOTHESES: Dict[str, Rule] = {
    "LOCK20": Rule("LOCK20", lock_at=0.20),
    "TRAIL20": Rule("TRAIL20", lock_at=0.20, trail=True),
}
NEIGHBOURS: Dict[str, Tuple[Rule, Rule]] = {
    "LOCK20": (Rule("LOCK15", lock_at=0.15), Rule("LOCK30", lock_at=0.30)),
    "TRAIL20": (Rule("TRAIL15", lock_at=0.15, trail=True),
                Rule("TRAIL30", lock_at=0.30, trail=True)),
}


def harsh(rule: Rule) -> Rule:
    return replace(rule, name=rule.name + "_harsh", stop_slip_bps=X.HARSH_SLIP_BPS)


# ---------------------------------------------------------------- engine --
def run(rule: Rule, days: np.ndarray, O: np.ndarray, H: np.ndarray, L: np.ndarray,
        C: np.ndarray, W: np.ndarray) -> Dict[str, Any]:
    """K books [K x day x coin], as trend_exits.run with BASE's daily stop, plus
    the lock stop. Returns net, cost [K x D], per-coin pnl and side [K x D x N]
    and event counts [K]."""
    K, _, N = C.shape
    D = len(days)
    u = np.zeros((K, N))
    a = np.full((K, N), np.nan)
    best = np.zeros((K, N))                  # best pass profit of this trade
    sit = np.zeros((K, N))                   # sits out in this direction
    reached = np.zeros((K, N), dtype=bool)   # this trade has reached lock_at
    net, costs = np.zeros((K, D)), np.zeros((K, D))
    pnl_c, side_c = np.zeros((K, D, N)), np.zeros((K, D, N))
    ev = {k: np.zeros(K, dtype=np.int64)
          for k in ("pass_trades", "daily_stops", "lock_stops", "trades_reached")}
    pass_cost, fee = X.PASS_COST_BPS / 1e4, X.FEE_BPS / 1e4
    slip, fund_rate = rule.stop_slip_bps / 1e4, X.FUND_LONG_BPS / 1e4
    with np.errstate(invalid="ignore", divide="ignore"):
        for p, t in enumerate(days):
            m, tgt = C[:, t], W[:, t]
            w = np.where(u != 0, u * m, 0.0)
            sit = np.where((sit != 0) & (np.sign(tgt) != sit), 0.0, sit)
            move = ((np.sign(tgt) != np.sign(w)) | (tgt == 0.0)
                    | (np.abs(tgt - w) > T.BAND * np.abs(tgt)))
            new = np.where(move, tgt, w)
            allowed = np.where(np.sign(w) == sit, np.abs(w), 0.0)
            new = np.where((sit != 0) & (np.sign(new) == sit),
                           sit * np.minimum(np.abs(new), allowed), new)
            traded = np.abs(new - w)
            cost = traded.sum(axis=1) * pass_cost
            ev["pass_trades"] += (traded > 0).sum(axis=1)
            un = np.where(new != 0, new / m, 0.0)
            same = (np.sign(un) == np.sign(u)) & (un != 0)
            grow = same & (np.abs(un) > np.abs(u))
            fresh = (un != 0) & ~same
            a = np.where(grow, (np.abs(u) * a + (np.abs(un) - np.abs(u)) * m) / np.abs(un), a)
            a = np.where(fresh, m, a)
            a = np.where(un == 0, np.nan, a)
            ended = fresh | (un == 0)
            best = np.where(ended, 0.0, best)
            reached &= ~ended
            u = un
            side = np.sign(u)
            stop = np.where(side != 0, m * (1 - side * rule.daily_stop), np.nan)
            kind = np.zeros((K, N), dtype=bool)
            if rule.lock_at is not None:
                prof = np.where(side != 0, side * (m / a - 1.0), 0.0)
                best = np.maximum(best, prof)
                now = (side != 0) & (best >= rule.lock_at)
                ev["trades_reached"] += (now & ~reached).sum(axis=1)
                reached |= now
                keep = rule.keep * (best if rule.trail else rule.lock_at)
                lv = np.where(reached, a * (1 + side * keep), np.nan)
                nearer = np.isfinite(lv) & (~np.isfinite(stop) | (side * lv > side * stop))
                stop = np.where(nearer, lv, stop)
                kind |= nearer
            fund = np.where(u > 0, u * m, 0.0).sum(axis=1) * fund_rate
            o, h, lo, c = O[:, t + 1], H[:, t + 1], L[:, t + 1], C[:, t + 1]
            hit = (side != 0) & np.isfinite(stop) & (((side > 0) & (lo <= stop))
                                                     | ((side < 0) & (h >= stop)))
            fill = np.where(side > 0, np.minimum(stop, o), np.maximum(stop, o)) * (1 - side * slip)
            pnl = np.where(hit, u * (fill - m), np.where(u != 0, u * (c - m), 0.0))
            fees = np.where(hit, np.abs(u) * fill, 0.0).sum(axis=1) * fee
            pnl_c[:, p], side_c[:, p] = pnl, side
            costs[:, p] = cost + fees
            net[:, p] = pnl.sum(axis=1) - cost - fees - fund
            ev["daily_stops"] += (hit & ~kind).sum(axis=1)
            ev["lock_stops"] += (hit & kind).sum(axis=1)
            sit = np.where(hit & kind, side, sit)
            u = np.where(hit, 0.0, u)
            a = np.where(hit, np.nan, a)
            best = np.where(hit, 0.0, best)
            reached &= ~hit
    if not np.isfinite(net).all():
        raise ValueError(f"{rule.name}: a non-finite daily net")
    return {"net": net, "cost": costs, "pnl": pnl_c, "side": side_c, "events": ev}


def run_plain(rule: Rule, days: Sequence[int] | np.ndarray, O: np.ndarray, H: np.ndarray,
              L: np.ndarray, C: np.ndarray, W: np.ndarray) -> np.ndarray:
    """The same rule as a plain loop over days and coins, one book, as a check
    on run(). Returns the daily net."""
    N = C.shape[1]
    u, a = [0.0] * N, [math.nan] * N
    best, sit, reached = [0.0] * N, [0.0] * N, [False] * N
    slip = rule.stop_slip_bps / 1e4

    def sgn(x: float) -> float:
        return 1.0 if x > 0 else (-1.0 if x < 0 else 0.0)

    out: List[float] = []
    for t in days:
        t = int(t)
        gross = cost = fees = fund = 0.0
        for j in range(N):
            m, tgt = float(C[t, j]), float(W[t, j])
            w = u[j] * m if u[j] != 0 else 0.0
            if sit[j] != 0 and sgn(tgt) != sit[j]:
                sit[j] = 0.0
            new = tgt if (sgn(tgt) != sgn(w) or tgt == 0.0
                          or abs(tgt - w) > T.BAND * abs(tgt)) else w
            if sit[j] != 0 and sgn(new) == sit[j]:
                new = sit[j] * min(abs(new), abs(w) if sgn(w) == sit[j] else 0.0)
            cost += abs(new - w) * X.PASS_COST_BPS / 1e4
            un = new / m if new != 0 else 0.0
            if un != 0 and sgn(un) == sgn(u[j]):
                if abs(un) > abs(u[j]):
                    a[j] = (abs(u[j]) * a[j] + (abs(un) - abs(u[j])) * m) / abs(un)
            elif un != 0:
                a[j], best[j], reached[j] = m, 0.0, False
            if un == 0:
                a[j], best[j], reached[j] = math.nan, 0.0, False
            u[j] = un
            side = sgn(un)
            if u[j] > 0:
                fund += u[j] * m * X.FUND_LONG_BPS / 1e4
            if side == 0:
                continue
            stop, is_lock = m * (1 - side * rule.daily_stop), False
            if rule.lock_at is not None:
                best[j] = max(best[j], side * (m / a[j] - 1.0))
                if best[j] >= rule.lock_at:
                    reached[j] = True
                if reached[j]:
                    lv = a[j] * (1 + side * rule.keep * (best[j] if rule.trail else rule.lock_at))
                    if side * lv > side * stop:
                        stop, is_lock = lv, True
            o, h, lo, c = (float(Z[t + 1, j]) for Z in (O, H, L, C))
            if (side > 0 and lo <= stop) or (side < 0 and h >= stop):
                fill = (min(stop, o) if side > 0 else max(stop, o)) * (1 - side * slip)
                gross += u[j] * (fill - m)
                fees += abs(u[j]) * fill * X.FEE_BPS / 1e4
                if is_lock:
                    sit[j] = side
                u[j], a[j], best[j], reached[j] = 0.0, math.nan, 0.0, False
                continue
            gross += u[j] * (c - m)
        out.append(gross - cost - fees - fund)
    return np.asarray(out)


# ----------------------------------------------------------------- tests --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def tests(nets: Dict[str, np.ndarray], k: int, seed: int) -> Dict[str, Dict[str, Any]]:
    res = {h: X.boot_diff(nets[h][k] - nets["BASE"][k], seed=seed) for h in HYPOTHESES}
    holm = S.holm({h: r["p"] for h, r in res.items()}, ALPHA)
    for h in res:
        res[h]["p_holm"] = float(holm[h]["p_holm"])
    return res


def calibrate(archive: Path = X.ARCHIVE, n: int = NULLS, seed: int = NULL_SEED) -> Dict[str, Any]:
    times, O, H, L, C = X.load(COINS, archive)
    days = X.pnl_days(times, C)
    rng = np.random.default_rng(seed)
    fakes = [X.null_ohlc(O, H, L, C, rng) for _ in range(n)]
    Ok, Hk, Lk, Ck = (np.stack([fk[i] for fk in fakes]) for i in range(4))
    Wk = np.stack([X.targets(fk[3]) for fk in fakes])
    nets = {r.name: run(r, days, Ok, Hk, Lk, Ck, Wk)["net"] for r in (BASE, *HYPOTHESES.values())}
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        res = tests(nets, k, SEED + 100 + k)
        runs.append({"dataset": k, "tests": res,
                     "better": any(r["p_holm"] < ALPHA and r["mean_bps_day"] > 0 for r in res.values()),
                     "worse": any(r["p_holm"] < ALPHA and r["mean_bps_day"] < 0 for r in res.values())})
    mech = {}
    for h in HYPOTHESES:
        x = np.asarray([r["tests"][h]["mean_bps_day"] for r in runs])
        mech[h] = {"mean_bps_day": float(x.mean()), "se": float(x.std(ddof=1) / math.sqrt(n))}
    fired = int(sum(r["better"] for r in runs))
    return {"datasets": n, "days": int(len(days)), "fired_better": fired,
            "fired_worse": int(sum(r["worse"] for r in runs)), "passed": bool(fired <= 2),
            "mechanical_effect": mech, "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def given_up(lock: Dict[str, Any], base: Dict[str, Any]) -> Dict[str, Any]:
    """For each lock-stop exit: BASE's P&L on that coin from the exit's day
    until BASE's position on it is no longer on the exit's side, less the lock
    book's P&L on the exit's day. Positive: the lock left that much on the
    table; negative: it saved that much."""
    ls, lp = lock["side"][0], lock["pnl"][0]
    bs, bp = base["side"][0], base["pnl"][0]
    D, N = ls.shape
    rows: List[float] = []
    for j in range(N):
        for p in range(D - 1):
            s = ls[p, j]
            # a lock exit: held at pass p, flat at pass p+1 while BASE still
            # holds that side (a trend turn would have moved BASE too)
            if s != 0 and ls[p + 1, j] == 0 and bs[p + 1, j] == s and bs[p, j] == s:
                q, tot = p, -lp[p, j]
                while q < D and bs[q, j] == s:
                    tot += bp[q, j]
                    q += 1
                rows.append(tot)
    x = np.asarray(rows)
    return {"exits_with_base_still_holding": int(len(x)),
            "base_pnl_after_pct_of_capital_sum": float(x.sum() * 100) if len(x) else 0.0,
            "base_pnl_after_pct_mean": float(x.mean() * 100) if len(x) else 0.0,
            "share_where_base_made_more": float((x > 0).mean()) if len(x) else 0.0}


def real_run(archive: Path = X.ARCHIVE) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_trend_lock.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, O, H, L, C = X.load(COINS, archive)
    W = X.targets(C)
    days = X.pnl_days(times, C)
    half = len(days) // 2
    one = (O[None], H[None], L[None], C[None], W[None])
    rules: List[Rule] = [BASE, *HYPOTHESES.values(),
                         *[r for pair in NEIGHBOURS.values() for r in pair],
                         harsh(BASE), *[harsh(r) for r in HYPOTHESES.values()]]
    books = {r.name: run(r, days, *one) for r in rules}
    net = {k: b["net"][0] for k, b in books.items()}

    check = {r.name: float(np.abs(run_plain(r, days, O, H, L, C, W) - net[r.name]).max())
             for r in (BASE, *HYPOTHESES.values())}
    check["BASE_vs_exit_study"] = float(np.abs(
        X.run(X.BASE, days, *one)["net"][0] - net["BASE"]).max())
    if not all(math.isfinite(x) and x <= 1e-12 for x in check.values()):
        raise RuntimeError(f"engines disagree: {check}")

    tt = tests({k: v[None] for k, v in net.items()}, 0, SEED)
    base_dd = X.fixed_drawdown(net["BASE"])
    verdicts: Dict[str, Any] = {}
    for h, rule in HYPOTHESES.items():
        d = net[h] - net["BASE"]
        halves = [float(d[:half].mean() * 1e4), float(d[half:].mean() * 1e4)]
        nb = {r.name: float((net[r.name] - net["BASE"]).mean() * 1e4) for r in NEIGHBOURS[h]}
        hd = float((net[h + "_harsh"] - net["BASE_harsh"]).mean() * 1e4)
        t = tt[h]
        checks = {"holm_p_below_0.05_and_positive": t["p_holm"] < ALPHA and t["mean_bps_day"] > 0,
                  "positive_in_both_halves": all(x > 0 for x in halves),
                  "drawdown_no_deeper_than_base": X.fixed_drawdown(net[h]) >= base_dd,
                  "both_neighbours_positive": all(x > 0 for x in nb.values()),
                  "positive_under_harsh_fills": hd > 0}
        word = ("better" if all(checks.values()) else
                "worse" if t["p_holm"] < ALPHA and t["mean_bps_day"] < 0 else "not established")
        verdicts[h] = {"rule": asdict(rule), **t, "halves_bps_day": halves,
                       "neighbours_bps_day": nb, "harsh_bps_day": hd,
                       "usd_per_year_per_1000": t["mean_bps_day"] / 1e4 * 365 * CAPITAL_USD,
                       "checks": checks, "verdict": word,
                       "given_up": given_up(books[h], books["BASE"])}
    yrs = len(days) / 365.0
    years = np.asarray([int(T.iso(int(times[d]) + DAY_MS)[:4]) for d in days])
    table = {k: {**X.describe(b["net"][0]),
                 "cost_pct_per_year": float(b["cost"][0].sum() / yrs * 100),
                 "per_year": {e: float(v[0] / yrs) for e, v in b["events"].items()}}
             for k, b in books.items()}
    by_year = {int(y): {k: float(net[k][years == y].sum() * 100) for k in ("BASE", *HYPOTHESES)}
               for y in sorted(set(years))}
    return {"prereg_sha256": prereg_sha(),
            "calibration": {k: cal[k] for k in ("datasets", "fired_better", "fired_worse",
                                                "passed", "mechanical_effect")},
            "days": int(len(days)), "first_pnl_day": T.iso(int(times[days[0]]) + DAY_MS),
            "last_pnl_day": T.iso(int(times[days[-1]]) + DAY_MS),
            "split_day": T.iso(int(times[days[half]]) + DAY_MS),
            "engine_checks_max_abs": check, "verdicts": verdicts, "rules": table,
            "by_year_pnl_pct_of_capital": by_year}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_: List[str] = [
        "# Lock in half the profit -- results", "",
        "Generated by `research/backtest/experiments/trend_lock.py`. Pre-registration: "
        f"`PREREG_trend_lock.md` (SHA-256 `{res['prereg_sha256'][:16]}...`).", "",
        f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}), split at "
        f"{res['split_day']}. Capital fixed; dollars per ${CAPITAL_USD:,.0f} of capital.", "",
        "## Null calibration (run first)", "",
        f"{c['datasets']} trend-free archives: {c['fired_better']} produced a 'better' "
        f"(pass needs <= 2), {c['fired_worse']} a 'worse'. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
        "| rule | mean difference on the nulls, bps a day | se |", "|---|---|---|"]
    for h, m in c["mechanical_effect"].items():
        L_.append(f"| {h} | {f(m['mean_bps_day'])} | {f(m['se'], sign=False)} |")
    L_ += ["", "## The registered test: each rule minus the live rule (BASE)", "",
           "| rule | bps a day | 95% CI | $ a year per $1,000 | p | Holm p | halves | neighbours "
           "| harsh fills | verdict |", "|---|---|---|---|---|---|---|---|---|---|"]
    for h, v in res["verdicts"].items():
        nb = ", ".join(f"{k} {f(x)}" for k, x in v["neighbours_bps_day"].items())
        L_.append(f"| {h} | {f(v['mean_bps_day'])} | {f(v['ci_lo_bps_day'])} to {f(v['ci_hi_bps_day'])} "
                  f"| {f(v['usd_per_year_per_1000'], 0)} | {v['p']:.4f} | {v['p_holm']:.4f} "
                  f"| {f(v['halves_bps_day'][0])}, {f(v['halves_bps_day'][1])} | {nb} "
                  f"| {f(v['harsh_bps_day'])} | **{v['verdict']}** |")
    L_ += ["", "## What the lock exits gave up (descriptive)", "",
           "BASE's P&L on the same coin after each lock exit, until BASE left that side.", "",
           "| rule | exits | BASE made after, % of capital, total | per exit | share where BASE made more |",
           "|---|---|---|---|---|"]
    for h, v in res["verdicts"].items():
        g = v["given_up"]
        L_.append(f"| {h} | {g['exits_with_base_still_holding']} | {f(g['base_pnl_after_pct_of_capital_sum'])} "
                  f"| {f(g['base_pnl_after_pct_mean'])} | {g['share_where_base_made_more']:.0%} |")
    L_ += ["", "## Every rule (descriptive)", "",
           "| rule | return %/yr | Sharpe | worst drawdown % | $ a year per $1,000 | trades reaching "
           "the trigger /yr | lock stops/yr | daily stops/yr |", "|---|---|---|---|---|---|---|---|"]
    for k, r in res["rules"].items():
        e = r["per_year"]
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['sharpe'])} | {f(r['max_drawdown_pct'], 1)} "
                  f"| {f(r['usd_per_year_per_1000'], 0)} | {f(e['trades_reached'], 1, False)} "
                  f"| {f(e['lock_stops'], 1, False)} | {f(e['daily_stops'], 1, False)} |")
    L_ += ["", "## Year by year, P&L as % of capital (descriptive)", "",
           "| year | BASE | " + " | ".join(HYPOTHESES) + " |", "|---" * (2 + len(HYPOTHESES)) + "|"]
    for y, row in res["by_year_pnl_pct_of_capital"].items():
        L_.append(f"| {y} | " + " | ".join(f(x, 1) for x in row.values()) + " |")
    L_ += ["", "Engine checks (plain loop; BASE against the exit study's engine), largest "
               f"daily difference: {max(res['engine_checks_max_abs'].values()):.1e}.", ""]
    return "\n".join(L_)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--calibrate", action="store_true")
    args = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    if args.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "days", "fired_better", "fired_worse",
                                              "passed", "mechanical_effect")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    res["seconds"] = round(time.time() - t0, 1)
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

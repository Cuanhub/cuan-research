"""Fade new perp listings (PREREG_listing_fade.md): short each new Binance
perp from its second daily close for 30 days, long BTC as the hedge, with
actual funding. LF2 adds a squeeze stop at 1.5x entry. Event-level,
discovery only.

    python -m research.backtest.experiments.listing_fade --fetch
    python -m research.backtest.experiments.listing_fade --calibrate
    python -m research.backtest.experiments.listing_fade
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import cascade_rebound as CR
from research.backtest.experiments import funding_crowding as FC
from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.backtest.experiments.trend_volman import holm
from research.program import holdout as HO

ROOT = T.ROOT
RESULTS = ROOT / "results" / "listing_fade"
PREREG = ROOT / "PREREG_listing_fade.md"
FIRST_LISTING = "2020-01-01"
ENTRY = 1                  # the second daily close: first bar f, enter at f + 1
LATE_ENTRY = 4             # the fifth daily close
HOLD = 30
HOLD_NEIGHBOURS = (14, 60)
STOP_X = 1.5
STOP_SLIP = 0.0025
COST_BPS = 9.32
HARSH_COST_BPS = 14.32
SEED = 20261220
NULL_SEED = 20261221
NULLS = 20
ALPHA = 0.05

Event = Tuple[int, str, float, float]           # (entry row, contract, before costs, net)


def first_bars(C: np.ndarray) -> np.ndarray:
    return np.asarray([int(np.argmax(np.isfinite(C[:, j]))) if np.isfinite(C[:, j]).any() else -1
                       for j in range(C.shape[1])])


def listings(times: np.ndarray, C: np.ndarray, names: Sequence[str]) -> List[int]:
    """Contracts whose first bar is on or after FIRST_LISTING (not BTC)."""
    f = first_bars(C)
    start = T.day_ms(FIRST_LISTING)
    return [j for j in range(len(names)) if f[j] >= 0 and times[f[j]] >= start and names[j] != "BTC"]


def event(O: np.ndarray, H: np.ndarray, C: np.ndarray, F: np.ndarray, j: int, b: int, e: int,
          hold: int, stop: bool, cost_bps: float) -> Optional[Tuple[float, float]]:
    """(before costs, net) for a short of j and a long of BTC (column b)
    entered at the close of e; None if either entry price is missing."""
    ej, eb = C[e, j], C[e, b]
    if not (np.isfinite(ej) and np.isfinite(eb)):
        return None
    x = e + hold
    xj, xb, last = np.nan, np.nan, e
    for d in range(e + 1, x + 1):
        if stop and np.isfinite(H[d, j]) and H[d, j] >= STOP_X * ej:
            o = O[d, j] if np.isfinite(O[d, j]) else STOP_X * ej
            xj = max(STOP_X * ej, o) * (1 + STOP_SLIP)
            xb = C[d, b] if np.isfinite(C[d, b]) else eb
            last = d
            break
        if np.isfinite(C[d, j]):
            last = d
    if not np.isfinite(xj):
        xj = C[last, j]
        seg = C[e + 1:x + 1, b]
        ok = np.where(np.isfinite(seg))[0]
        xb = float(seg[ok[-1]]) if len(ok) else eb
    rj, rb = xj / ej - 1.0, xb / eb - 1.0
    fund = float(np.nansum(F[e + 1:last + 1, j])) - float(np.nansum(F[e + 1:last + 1, b]))
    gross = rb - rj + fund
    return gross, gross - 4 * cost_bps / 1e4


def events(O: np.ndarray, H: np.ndarray, C: np.ndarray, F: np.ndarray, times: np.ndarray,
           names: Sequence[str], hold: int = HOLD, entry: int = ENTRY, stop: bool = False,
           cost_bps: float = COST_BPS, exclude: Sequence[str] = (), exam: bool = False
           ) -> List[Event]:
    """Discovery events (exit on or before 2025-11-30), or with exam=True the
    locked year's (exit from 2025-12-01 to 2026-11-30); final_exam only."""
    b = list(names).index("BTC")
    f = first_bars(C)
    end = CR.last_day(times)
    out: List[Event] = []
    for j in listings(times, C, names):
        if names[j] in exclude:
            continue
        e = int(f[j]) + entry
        x = e + hold
        if exam:
            if x >= len(times) or not (HO.HOLDOUT_START_MS <= times[x] < HO.HOLDOUT_END_MS):
                continue
        elif x > end:
            continue
        v = event(O, H, C, F, j, b, e, hold, stop, cost_bps)
        if v is not None:
            out.append((e, names[j], v[0], v[1]))
    if not exam:
        HO.check_discovery(times[[e[0] + hold for e in out]] if out else np.array([]))
    return out


EXAM_SEED = 20261222


def placebo_spread(O: np.ndarray, H: np.ndarray, C: np.ndarray, F: np.ndarray, QV: np.ndarray,
                   names: Sequence[str], evs: List[Event]) -> Dict[str, Any]:
    """Addendum 1, condition 2: each event's value minus the mean LF2 value
    of the established top-100 contracts entered the same day."""
    b = list(names).index("BTC")
    first = first_bars(C)
    u100 = WD.universe(C, QV, 100)
    spreads, placebos = [], []
    for e, _, _, net in evs:
        est = [j for j in np.where(u100[e])[0] if j != b and first[j] >= 0 and e - first[j] >= 365]
        vals = [v[1] for j in est if (v := event(O, H, C, F, j, b, e, HOLD, True, COST_BPS)) is not None]
        if vals:
            placebos.append(float(np.mean(vals)))
            spreads.append(net - placebos[-1])
    return {"events_with_placebo": len(spreads),
            "mean_spread_bps": float(np.mean(spreads) * 1e4) if spreads else float("nan"),
            "mean_placebo_bps": float(np.mean(placebos) * 1e4) if placebos else float("nan")}


def exam_result(O: np.ndarray, H: np.ndarray, C: np.ndarray, F: np.ndarray, QV: np.ndarray,
                times: np.ndarray, names: Sequence[str], B: int = WD.BOOT_B) -> Dict[str, Any]:
    evs = events(O, H, C, F, times, names, stop=True, exam=True)
    _, vals = CR.by_day(evs)
    t = CR.boot_mean(vals, B=B, seed=EXAM_SEED)
    n = len(vals)
    if n >= 2:
        rng = np.random.default_rng(EXAM_SEED)
        nb = -(-n // CR.BLOCK)
        step = np.arange(CR.BLOCK)
        d = np.empty(B)
        for i in range(B):
            idx = ((rng.integers(0, n, nb)[:, None] + step[None, :]) % n).ravel()[:n]
            d[i] = vals[idx].mean()
        p_one = (1 + int(((d - t["mean"]) >= t["mean"]).sum())) / (B + 1)
    else:
        p_one = 1.0
    plc = placebo_spread(O, H, C, F, QV, names, evs)
    c1 = bool(t["mean"] > 0 and p_one < 0.05)
    c2 = bool(np.isfinite(plc["mean_spread_bps"]) and plc["mean_spread_bps"] > 0)
    return {"events": len(evs), "entry_days": n, "mean_bps": t["mean"], "ci": t["ci"],
            "p_one_sided": float(p_one), "placebo": plc,
            "condition_1_mean_positive_p_below_0.05": c1, "condition_2_listing_specific_spread_positive": c2,
            "verdict": "passed" if (c1 and c2) else "failed",
            "share_positive_events": float(np.mean([e[3] > 0 for e in evs])) if evs else 0.0}


def sit_exam() -> Dict[str, Any]:
    """Load and check everything first; only then record the one sitting."""
    times, names, O, H, L, C, QV = WD.load()
    F = FC.daily_funding(times, names)
    if T.iso(int(times[-1])) < "2026-11-30":
        raise RuntimeError(f"the archive ends {T.iso(int(times[-1]))}: it does not cover the locked year")
    seat = HO.final_exam("LF2", prereg_sha())
    res = exam_result(O, H, C, F, QV, times, names)
    return {"idea": "LF2", "sat_at": seat, "prereg_sha256": prereg_sha(), **res}


def decide(O: np.ndarray, H: np.ndarray, C: np.ndarray, F: np.ndarray, times: np.ndarray,
           names: Sequence[str], seed: int, B: int = WD.BOOT_B
           ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Event]]]:
    ev = lambda **k: events(O, H, C, F, times, names, **k)              # noqa: E731
    base = {"LF1": ev(), "LF2": ev(stop=True)}
    tests: Dict[str, Dict[str, Any]] = {}
    for h, evs in base.items():
        stop = h == "LF2"
        _, vals = CR.by_day(evs)
        t = CR.boot_mean(vals, B=B, seed=seed + (1 if h == "LF1" else 2))
        half = len(vals) // 2
        best = max(evs, key=lambda e: e[3])[1] if evs else ""
        variants = {"harsh": CR.stat(ev(stop=stop, cost_bps=HARSH_COST_BPS)),
                    **{f"H{n}": CR.stat(ev(stop=stop, hold=n)) for n in HOLD_NEIGHBOURS},
                    "late": CR.stat(ev(stop=stop, entry=LATE_ENTRY)),
                    "without_best": CR.stat(ev(stop=stop, exclude=(best,)))}
        tests[h] = {**t, "events": len(evs), "entry_days": int(len(vals)),
                    "halves": [float(vals[:half].mean()) if half else 0.0,
                               float(vals[half:].mean()) if len(vals) else 0.0],
                    "variants": variants, "best": best}
    hp = holm({k: v["p"] for k, v in tests.items()})
    for k, v in tests.items():
        v["p_holm"] = hp[k]
        vv = v["variants"]
        checks = {"holm_p_below_0.05_and_positive": hp[k] < ALPHA and v["mean"] > 0,
                  "positive_in_both_halves": all(x > 0 for x in v["halves"]),
                  "positive_under_harsh_fills": vv["harsh"] > 0,
                  "both_holding_neighbours_positive": all(vv[f"H{n}"] > 0 for n in HOLD_NEIGHBOURS),
                  "positive_entering_at_the_fifth_close": vv["late"] > 0,
                  "positive_without_the_best": vv["without_best"] > 0}
        v["checks"] = checks
        v["verdict"] = ("edge" if all(checks.values()) else
                        "loses" if hp[k] < ALPHA and v["mean"] < 0 else "not established")
    return tests, base


# -------------------------------------------------------------- the test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def fetch_missing_funding() -> Dict[str, Any]:
    times, names, _, _, _, C, _ = WD.load()
    man = json.loads((FC.ARCHIVE / "manifest.json").read_text())["coins"]
    want = [names[j] + "USDT" for j in listings(times, C, names) if names[j] + "USDT" not in man]
    print(f"fetching funding for {len(want)} listing contracts", flush=True)
    return FC.fetch(symbols=want)


def calibrate(n: int = NULLS, seed: int = NULL_SEED, B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = WD.load()
    F = FC.daily_funding(times, names)
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        On, Hn, _, Cn = X.null_ohlc(O, H, L, C, rng, drift=False)
        Fn = FC.permute_funding(F, rng)
        tests, _ = decide(On, Hn, Cn, Fn, times, names, SEED + 100 + k, B=B)
        runs.append({"dataset": k, **{h: {"verdict": v["verdict"], "mean_bps": v["mean"],
                                          "p_holm": v["p_holm"]} for h, v in tests.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['mean']:+.1f} bps p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in ("LF1", "LF2")) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_loses": int(sum(any(r[h]["verdict"] == "loses" for h in ("LF1", "LF2")) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_mean_bps": {h: float(np.mean([r[h]["mean_bps"] for r in runs])) for h in ("LF1", "LF2")},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_listing_fade.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = WD.load()
    F = FC.daily_funding(times, names)
    tests, base = decide(O, H, C, F, times, names, SEED)
    b = list(names).index("BTC")
    desc: Dict[str, Any] = {}
    for h, evs in base.items():
        stop = h == "LF2"
        years: Dict[int, List[float]] = defaultdict(list)
        fund: List[float] = []
        stops = 0
        for e, c, g, n in evs:
            years[int(T.iso(int(times[e]))[:4])].append(n * 1e4)
            j = list(names).index(c)
            fund.append((float(np.nansum(F[e + 1:e + HOLD + 1, j])) -
                         float(np.nansum(F[e + 1:e + HOLD + 1, b]))) * 1e4)
            if stop:
                stops += int((H[e + 1:e + HOLD + 1, j] >= STOP_X * C[e, j]).any())
        worst = min(evs, key=lambda x: x[3]) if evs else None
        desc[h] = {"share_positive": float(np.mean([e[3] > 0 for e in evs])) if evs else 0.0,
                   "mean_before_costs_bps": float(np.mean([e[2] for e in evs]) * 1e4) if evs else 0.0,
                   "mean_net_per_event_bps": float(np.mean([e[3] for e in evs]) * 1e4) if evs else 0.0,
                   "funding_leg_mean_bps": float(np.mean(fund)) if fund else 0.0,
                   "stop_hit_rate": (stops / len(evs)) if (stop and evs) else None,
                   "worst_event": (T.iso(int(times[worst[0]])), worst[1], worst[3] * 1e4) if worst else None,
                   "by_year": {y: {"events": len(v), "mean_net_bps": float(np.mean(v))}
                               for y, v in sorted(years.items())}}
    return {"prereg_sha256": prereg_sha(),
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                                "mechanical_mean_bps")},
            "tests": tests, "describe": desc}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Fade new perp listings -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/listing_fade.py`. Pre-registration: "
          f"`PREREG_listing_fade.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} null archives (no trend, no drift; funding shuffled per day): {c['fired_edge']} "
          f"produced an 'edge' (pass needs <= 2), {c['fired_loses']} a 'loses'. Mean value on the nulls: " +
          ", ".join(f"{k} {f(v, 1)} bps" for k, v in c["mechanical_mean_bps"].items()) +
          f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests: mean net value per entry day (bps of notional)", "",
          "| | events (days) | mean | 95% CI | p (Holm) | halves | harsh | H14 / H60 | fifth close "
          "| without best | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["tests"].items():
        vv = v["variants"]
        L_.append(f"| {k} | {v['events']} ({v['entry_days']}) | {f(v['mean'], 1)} "
                  f"| {f(v['ci'][0], 1)} to {f(v['ci'][1], 1)} | {v['p_holm']:.4f} "
                  f"| {f(v['halves'][0], 1)}, {f(v['halves'][1], 1)} | {f(vv['harsh'], 1)} "
                  f"| {f(vv['H14'], 1)} / {f(vv['H60'], 1)} | {f(vv['late'], 1)} "
                  f"| {f(vv['without_best'], 1)} ({v['best']}) | **{v['verdict']}** |")
    L_ += ["", "## Descriptive", ""]
    for k, d in res["describe"].items():
        stop = f" Stop hit on {d['stop_hit_rate'] * 100:.0f}% of events." if d["stop_hit_rate"] is not None else ""
        L_ += [f"**{k}**: {d['share_positive'] * 100:.0f}% of events positive; per event, mean "
               f"{f(d['mean_net_per_event_bps'], 1)} bps net, {f(d['mean_before_costs_bps'], 1)} before "
               f"costs; funding leg {f(d['funding_leg_mean_bps'], 1)} bps.{stop} Worst event: "
               f"{d['worst_event']}.", "", "| listing year | events | mean net bps |", "|---|---|---|"]
        for y, r in d["by_year"].items():
            L_.append(f"| {y} | {r['events']} | {f(r['mean_net_bps'], 1)} |")
        L_.append("")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--fetch", action="store_true", help="funding for listing contracts lacking it")
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--final-exam", action="store_true", help="ONE sitting of the locked year")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.fetch:
        m = fetch_missing_funding()
        print(f"errors {len(m['errors'])}")
        return 0 if not m["errors"] else 1
    if a.final_exam:
        ex = sit_exam()
        (RESULTS / "final_exam.json").write_text(json.dumps(ex, indent=1, default=str))
        print(json.dumps(ex, indent=1, default=str))
        return 0
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                              "mechanical_mean_bps")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

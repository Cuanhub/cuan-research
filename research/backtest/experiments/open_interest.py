"""Open interest and price (PREREG_open_interest.md): among the ten coins,
does a week's rising open interest change what follows a falling (OI1,
squeeze) or rising (OI2, crowded longs) price? Discovery only.

    python -m research.backtest.experiments.open_interest --fetch
    python -m research.backtest.experiments.open_interest --calibrate
    python -m research.backtest.experiments.open_interest
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import funding_crowding as FC
from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_wide as WD
from research.backtest.experiments import xs_momentum as XS
from research.backtest.experiments.trend_volman import holm
from research.program import holdout as HO

ROOT = T.ROOT
ARCHIVE = ROOT / "cache" / "open_interest"
RESULTS = ROOT / "results" / "open_interest"
PREREG = ROOT / "PREREG_open_interest.md"
METRICS_PREFIX = "data/futures/um/daily/metrics/"
METRICS_URL = "https://data.binance.vision/" + METRICS_PREFIX
FIRST_DAY = "2020-09-01"
LAST_DAY = "2026-11-30"
LATE_ROW_HOUR = 23
LOOKBACK = 7
NEIGHBOUR_LB = (3, 14)
BLOCK_WEEKS = 4
SEED = 20261229
NULL_SEED = 20261230
NULLS = 20
ALPHA = 0.05
COST_WEEK_BPS = 18.64
HARSH_WEEK_BPS = 28.64
HYPS = ("OI1", "OI2")
DIRECTION = {"OI1": 1.0, "OI2": -1.0}


# ------------------------------------------------------------------ data --
def parse_metrics(body: bytes, checksum_text: str, name: str) -> Optional[float]:
    """The day's sum_open_interest at its last row at or after 23:00 UTC, or
    None; checksum and single member enforced."""
    want = checksum_text.split()[0].strip().lower() if checksum_text.strip() else ""
    if len(want) != 64 or hashlib.sha256(body).hexdigest() != want:
        raise ValueError(f"{name}: checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        members = z.namelist()
        if members != [name.replace(".zip", ".csv")]:
            raise ValueError(f"{name}: unexpected members {members[:3]}")
        text = z.read(members[0]).decode("ascii")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return None
    head = [h.strip() for h in rows[0]]
    ti, oi = head.index("create_time"), head.index("sum_open_interest")
    day = name.rsplit("-metrics-", 1)[1][:10]
    best: Optional[Tuple[str, float]] = None
    for rec in rows[1:]:
        if len(rec) <= oi or not rec[oi].strip():
            continue
        ts = rec[ti].strip()
        if not ts.startswith(day) or int(ts[11:13]) < LATE_ROW_HOUR:
            continue
        v = float(rec[oi])
        if v > 0 and (best is None or ts >= best[0]):
            best = (ts, v)
    return best[1] if best else None


def listed_days(sym: str) -> List[str]:
    import requests
    pre = f"{METRICS_PREFIX}{sym}/"
    out: List[str] = []
    marker = ""
    while True:
        r = requests.get(WD.LIST_URL, params={"prefix": pre, "marker": marker}, timeout=30)
        r.raise_for_status()
        keys = re.findall(r"<Key>([^<]+)</Key>", r.text)
        out += [m.group(1) for k in keys if (m := re.search(r"-metrics-(\d{4}-\d{2}-\d{2})\.zip$", k))]
        if "<IsTruncated>true</IsTruncated>" not in r.text or not keys:
            return sorted(d for d in set(out) if FIRST_DAY <= d <= LAST_DAY)
        marker = keys[-1]


def _fetch_symbol(sym: str, dst: Path, pause: float) -> Dict[str, Any]:
    """Resumable: each finished day is appended to {sym}.progress.jsonl."""
    import requests
    s = requests.Session()
    prog = dst / f"{sym}.progress.jsonl"
    done: Dict[str, Any] = {}
    if prog.exists():
        for line in prog.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                done[d["day"]] = d
    days = listed_days(sym)
    with prog.open("a") as fh:
        for day in days:
            if day in done:
                continue
            name = f"{sym}-metrics-{day}.zip"
            url = f"{METRICS_URL}{sym}/{name}"
            r = WD._get(s, url)
            time.sleep(pause)
            r.raise_for_status()
            c = WD._get(s, url + ".CHECKSUM")
            time.sleep(pause)
            c.raise_for_status()
            rec = {"day": day, "oi": parse_metrics(r.content, c.text, name),
                   "zip_sha256": hashlib.sha256(r.content).hexdigest()}
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            done[day] = rec
    ok = sorted((d, v["oi"]) for d, v in done.items() if v["oi"] is not None)
    a = np.asarray([[_day_ms(d), v] for d, v in ok], dtype=float).reshape(-1, 2)
    p = dst / f"{sym}.npy"
    np.save(p, a)
    return {"listed": len(days), "with_oi": int(len(a)), "first": ok[0][0] if ok else None,
            "npy_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def _day_ms(day: str) -> int:
    return int(dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


def fetch(dst: Path = ARCHIVE, workers: int = 5, pause: float = 0.05,
          coins: Sequence[str] = WD.TEN) -> Dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    dst.mkdir(parents=True, exist_ok=True)
    mpath = dst / "manifest.json"
    man: Dict[str, Any] = (json.loads(mpath.read_text()) if mpath.exists()
                           else {"source": METRICS_URL, "coins": {}, "errors": {}})
    todo = [c + "USDT" for c in coins if c + "USDT" not in man["coins"]]
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(_fetch_symbol, s_, dst, pause): s_ for s_ in todo}
        for fut in as_completed(futs):
            sym = futs[fut]
            try:
                man["coins"][sym] = fut.result()
                man["errors"].pop(sym, None)
            except Exception as e:                                    # noqa: BLE001
                man["errors"][sym] = f"{type(e).__name__}: {str(e)[:80]}"
            mpath.write_text(json.dumps(man, indent=1))
            print(f"{time.strftime('%H:%M:%S')} {sym} {man['coins'].get(sym) or man['errors'].get(sym)}",
                  flush=True)
    return man


def daily_oi(times: np.ndarray, names: Sequence[str], archive: Path = ARCHIVE) -> np.ndarray:
    """OI [day x coin] on the price archive's days; NaN where missing."""
    man = json.loads((archive / "manifest.json").read_text())
    out = np.full((len(times), len(names)), np.nan)
    t0 = int(times[0])
    for j, n in enumerate(names):
        m = man["coins"].get(n + "USDT")
        if not m or not m["with_oi"]:
            continue
        p = archive / f"{n}USDT.npy"
        if hashlib.sha256(p.read_bytes()).hexdigest() != m["npy_sha256"]:
            raise ValueError(f"{n}: OI archive does not match its manifest")
        a = np.load(p)
        day = (a[:, 0].astype(np.int64) - t0) // WD.DAY_MS
        ok = (day >= 0) & (day < len(times))
        out[day[ok], j] = a[ok, 1]
    return out


# ---------------------------------------------------------------- panel --
def panel(times: np.ndarray, C: np.ndarray, OIa: np.ndarray, F: np.ndarray, lb: int
          ) -> Dict[str, np.ndarray]:
    """One row per Sunday close t (with t-lb and t+7 inside the data): past
    return R, OI change G, next-week excess return X, next-week raw return
    N, the week's summed funding Fw, and the outcome's end time."""
    sun = np.where(XS.sundays(times))[0]
    ts = sun[(sun - lb >= 0) & (sun + 7 < len(times))]
    with np.errstate(invalid="ignore", divide="ignore"):
        R = C[ts] / C[ts - lb] - 1.0
        G = OIa[ts] / OIa[ts - lb] - 1.0
        N = C[ts + 7] / C[ts] - 1.0
    X = N - np.nanmean(np.where(np.isfinite(N), N, np.nan), axis=1, keepdims=True)
    Fw = np.stack([np.nansum(F[t + 1:t + 8], axis=0) for t in ts]) if len(ts) else np.zeros((0, C.shape[1]))
    return {"t": ts, "R": R, "G": G, "X": X, "N": N, "Fw": Fw, "end": times[ts + 7]}


def discovery(p: Dict[str, np.ndarray]) -> np.ndarray:
    return p["end"] < HO.HOLDOUT_START_MS


def groups(p: Dict[str, np.ndarray], h: str, rows: np.ndarray, drop: Optional[int] = None
           ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per week (in `rows`) with both groups: diff = mean X(G>0) - mean
    X(G<=0) among coins whose R has the hypothesis's sign; plus the masks of
    the two groups."""
    R, G, X = p["R"][rows], p["G"][rows], p["X"][rows]
    ok = np.isfinite(R) & np.isfinite(G) & np.isfinite(X)
    ok &= (R < 0) if h == "OI1" else (R > 0)
    if drop is not None:
        ok[:, drop] = False
    up, dn = ok & (G > 0), ok & (G <= 0)
    both = up.any(axis=1) & dn.any(axis=1)
    Xz = np.nan_to_num(X)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = (Xz * up).sum(1) / up.sum(1) - (Xz * dn).sum(1) / dn.sum(1)
    return d[both], up[both], dn[both]


def trade(p: Dict[str, np.ndarray], h: str, rows: np.ndarray, cost_bps: float) -> np.ndarray:
    d, up, dn = groups(p, h, rows)
    both_rows = rows[_both(p, h, rows)]
    Fw = p["Fw"][both_rows]
    with np.errstate(invalid="ignore", divide="ignore"):
        f_up = (np.nan_to_num(Fw) * up).sum(1) / up.sum(1)
        f_dn = (np.nan_to_num(Fw) * dn).sum(1) / dn.sum(1)
    long_f, short_f = (f_up, f_dn) if DIRECTION[h] > 0 else (f_dn, f_up)
    return np.asarray(0.5 * DIRECTION[h] * d - cost_bps * 1e-4 - (0.5 * long_f - 0.5 * short_f))


def _both(p: Dict[str, np.ndarray], h: str, rows: np.ndarray) -> np.ndarray:
    R, G, X = p["R"][rows], p["G"][rows], p["X"][rows]
    ok = np.isfinite(R) & np.isfinite(G) & np.isfinite(X) & ((R < 0) if h == "OI1" else (R > 0))
    return np.asarray(((ok & (G > 0)).any(1)) & ((ok & (G <= 0)).any(1)))


def shuffle_G(p: Dict[str, np.ndarray], rng: np.random.Generator) -> Dict[str, np.ndarray]:
    """Each week, G shuffled across the coins that have one."""
    q = dict(p)
    G = p["G"].copy()
    for w in range(len(G)):
        idx = np.where(np.isfinite(G[w]))[0]
        if len(idx) > 1:
            G[w, idx] = G[w, rng.permutation(idx)]
    q["G"] = G
    return q


# -------------------------------------------------------------- the test --
def decide(panels: Dict[int, Dict[str, np.ndarray]], names: Sequence[str], seed: int,
           B: int = WD.BOOT_B) -> Dict[str, Dict[str, Any]]:
    from research.backtest.experiments import cascade_rebound as CR
    p = panels[LOOKBACK]
    rows = np.where(discovery(p))[0]
    tests: Dict[str, Dict[str, Any]] = {}
    for i, h in enumerate(HYPS):
        sgn = DIRECTION[h]
        d, _, _ = groups(p, h, rows)
        t = CR.boot_mean(d, B=B, block=BLOCK_WEEKS, seed=seed + 1 + i)
        half = len(d) // 2
        nb = {}
        for lb in NEIGHBOUR_LB:
            q = panels[lb]
            nb[f"L{lb}"] = float(groups(q, h, np.where(discovery(q))[0])[0].mean())
        loo = {names[j]: float(groups(p, h, rows, drop=j)[0].mean()) for j in range(len(names))}
        worst = min(loo, key=lambda k: sgn * loo[k])
        net, harsh = trade(p, h, rows, COST_WEEK_BPS), trade(p, h, rows, HARSH_WEEK_BPS)
        tests[h] = {"diff_bps": float(d.mean() * 1e4), "p": t["p"],
                    "ci_bps": [t["ci"][0] * 1e4, t["ci"][1] * 1e4], "weeks": int(len(d)),
                    "halves_bps": [float(d[:half].mean() * 1e4), float(d[half:].mean() * 1e4)],
                    "neighbours_bps": {k: v * 1e4 for k, v in nb.items()},
                    "leave_one_out_bps": {k: v * 1e4 for k, v in loo.items()}, "binding_coin": worst,
                    "trade_net_bps": float(net.mean() * 1e4), "trade_harsh_bps": float(harsh.mean() * 1e4)}
    hp = holm({k: v["p"] for k, v in tests.items()})
    for h, v in tests.items():
        sgn = DIRECTION[h]
        v["p_holm"] = hp[h]
        checks = {"holm_p_below_0.05_registered_direction": hp[h] < ALPHA and sgn * v["diff_bps"] > 0,
                  "same_sign_both_halves": all(sgn * x > 0 for x in v["halves_bps"]),
                  "trade_net_positive": v["trade_net_bps"] > 0,
                  "trade_positive_harsh": v["trade_harsh_bps"] > 0,
                  "neighbours_same_sign": all(sgn * x > 0 for x in v["neighbours_bps"].values()),
                  "every_coin_left_out_same_sign": all(sgn * x > 0 for x in v["leave_one_out_bps"].values())}
        v["checks"] = checks
        v["verdict"] = ("edge" if all(checks.values()) else
                        "wrong way" if hp[h] < ALPHA and sgn * v["diff_bps"] < 0 else "not established")
    return tests


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def _inputs() -> Tuple[np.ndarray, List[str], Dict[int, Dict[str, np.ndarray]]]:
    times, names, O, H, L, C, QV = WD.load()
    cols = [names.index(c) for c in WD.TEN]
    ten = [names[j] for j in cols]
    Cn = C[:, cols]
    OIa = daily_oi(times, ten)
    F = FC.daily_funding(times, ten)
    panels = {lb: panel(times, Cn, OIa, F, lb) for lb in (LOOKBACK, *NEIGHBOUR_LB)}
    return times, ten, panels


def calibrate(n: int = NULLS, seed: int = NULL_SEED, B: int = 2000) -> Dict[str, Any]:
    _, ten, panels = _inputs()
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        null = {}
        for lb, p in panels.items():
            null[lb] = shuffle_G(p, np.random.default_rng(rng.integers(2**63)))
        tests = decide(null, ten, SEED + 100 + k, B=B)
        runs.append({"dataset": k, **{h: {"verdict": v["verdict"], "diff_bps": v["diff_bps"],
                                          "p_holm": v["p_holm"]} for h, v in tests.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['diff_bps']:+.1f} bps p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in HYPS) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_wrong_way": int(sum(any(r[h]["verdict"] == "wrong way" for h in HYPS) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mean_null_diff_bps": {h: float(np.mean([r[h]["diff_bps"] for r in runs])) for h in HYPS},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_open_interest.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, ten, panels = _inputs()
    tests = decide(panels, ten, SEED)
    p = panels[LOOKBACK]
    rows = np.where(discovery(p))[0]
    R, G, X = p["R"][rows], p["G"][rows], p["X"][rows]
    ok = np.isfinite(R) & np.isfinite(G) & np.isfinite(X)
    cells = {}
    for rn, rm in (("R<0", R < 0), ("R>0", R > 0)):
        for gn, gm in (("G>0", G > 0), ("G<=0", G <= 0)):
            m = ok & rm & gm
            cells[f"{rn} {gn}"] = {"n": int(m.sum()),
                                   "mean_excess_bps": float(X[m].mean() * 1e4) if m.any() else None}
    years = np.asarray([int(T.iso(int(e))[:4]) for e in p["end"][rows]])
    by_year: Dict[int, Dict[str, Optional[float]]] = {}
    for y in sorted(set(years)):
        yr = rows[years == y]
        by_year[int(y)] = {}
        for h in HYPS:
            d = groups(p, h, yr)[0]
            by_year[int(y)][h] = float(d.mean() * 1e4) if len(d) else None
    gross = {h: float((0.5 * DIRECTION[h] * groups(p, h, rows)[0]).mean() * 1e4) for h in HYPS}
    man = json.loads((ARCHIVE / "manifest.json").read_text())
    cover = {k: {"first": v["first"], "listed": v["listed"], "with_oi": v["with_oi"]}
             for k, v in man["coins"].items()}
    return {"prereg_sha256": prereg_sha(),
            "first_week_end": T.iso(int(p["end"][rows[0]])), "last_week_end": T.iso(int(p["end"][rows[-1]])),
            "weeks": int(len(rows)),
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_wrong_way", "passed",
                                                "mean_null_diff_bps")},
            "tests": tests, "cells": cells, "by_year_diff_bps": by_year,
            "trade_gross_bps": gross, "coverage": cover}


def render(res: Dict[str, Any]) -> str:
    def f(x: Optional[float], nd: int = 1) -> str:
        return "n/a" if x is None else f"{x:+.{nd}f}"
    c = res["calibration"]
    L_ = ["# Open interest and price -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/open_interest.py`. Pre-registration: "
          f"`PREREG_open_interest.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"Weeks ending {res['first_week_end']} to {res['last_week_end']} ({res['weeks']} Sundays).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} nulls (each week's OI changes shuffled across the coins): {c['fired_edge']} "
          f"produced an 'edge' (pass needs <= 2), {c['fired_wrong_way']} a 'wrong way'. Mean null "
          "difference: " + ", ".join(f"{k} {f(v)} bps" for k, v in c["mean_null_diff_bps"].items()) +
          f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests (excess next-week return, rising OI minus falling OI)", "",
          "| | direction | difference | 95% CI | p (Holm) | weeks | halves | 3d / 14d look-back "
          "| worst coin left out | trade net / harsh per week | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, v in res["tests"].items():
        nb = " / ".join(f(x) for x in v["neighbours_bps"].values())
        bc = v["binding_coin"]
        L_.append(f"| {h} | {'+' if DIRECTION[h] > 0 else '-'} | {f(v['diff_bps'])} bps "
                  f"| {f(v['ci_bps'][0])} to {f(v['ci_bps'][1])} | {v['p_holm']:.4f} | {v['weeks']} "
                  f"| {f(v['halves_bps'][0])}, {f(v['halves_bps'][1])} | {nb} "
                  f"| {f(v['leave_one_out_bps'][bc])} ({bc}) "
                  f"| {f(v['trade_net_bps'])} / {f(v['trade_harsh_bps'])} bps | **{v['verdict']}** |")
    L_ += ["", "## Descriptive", "", "| cell | coin-weeks | mean excess next week |", "|---|---|---|"]
    for k, v in res["cells"].items():
        L_.append(f"| {k} | {v['n']} | {f(v['mean_excess_bps'])} bps |")
    L_ += ["", "Trade before costs and funding (bps a week): " +
           ", ".join(f"{h} {f(v)}" for h, v in res["trade_gross_bps"].items()) + ".", "",
           "| year | OI1 diff bps | OI2 diff bps |", "|---|---|---|"]
    for y, row in res["by_year_diff_bps"].items():
        L_.append(f"| {y} | {f(row['OI1'])} | {f(row['OI2'])} |")
    L_ += ["", "| contract | first OI day | days listed | days with OI |", "|---|---|---|---|"]
    for k, v in res["coverage"].items():
        L_.append(f"| {k} | {v['first']} | {v['listed']} | {v['with_oi']} |")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.fetch:
        m = fetch()
        print(f"OI for {len(m['coins'])} contracts; errors {len(m['errors'])}")
        return 0 if not m["errors"] else 1
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_wrong_way", "passed",
                                              "mean_null_diff_bps")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

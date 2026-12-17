"""Taker-flow imbalance (PREREG_taker_flow.md): each Sunday, long the top-50
fifth with the highest 7-day taker buy share and short the lowest. TF1 uses
the raw share; TF2 the share minus the contract's own 90-day share.
Discovery only.

    python -m research.backtest.experiments.taker_flow --fetch
    python -m research.backtest.experiments.taker_flow --calibrate
    python -m research.backtest.experiments.taker_flow
"""

from __future__ import annotations

import argparse
import csv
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
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.backtest.experiments import xs_momentum as XS
from research.backtest.experiments.trend_volman import holm

ROOT = T.ROOT
ARCHIVE = ROOT / "cache" / "taker_1d"
RESULTS = ROOT / "results" / "taker_flow"
PREREG = ROOT / "PREREG_taker_flow.md"
UNIVERSE_N = 50
NEIGHBOUR_N = (30, 100)
WINDOW = 7
NEIGHBOUR_W = (3, 14)
BASE_WINDOW = 90
BASE_MIN = 60
SEED = 20261227
NULL_SEED = 20261228
NULLS = 20
ALPHA = 0.05
HYPS = ("TF1", "TF2")


# ------------------------------------------------------------------ data --
def parse_taker(body: bytes, checksum_text: str, name: str) -> np.ndarray:
    """[open_ms, quote_volume, taker_buy_quote_volume] from one monthly 1d
    kline archive; checksum and single member enforced."""
    want = checksum_text.split()[0].strip().lower() if checksum_text.strip() else ""
    if len(want) != 64 or hashlib.sha256(body).hexdigest() != want:
        raise ValueError(f"{name}: checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        members = z.namelist()
        if members != [name.replace(".zip", ".csv")]:
            raise ValueError(f"{name}: unexpected members {members[:3]}")
        text = z.read(members[0]).decode("ascii")
    rows = []
    for rec in csv.reader(io.StringIO(text)):
        if not rec or not rec[0].strip().isdigit():
            continue
        t = int(rec[0])
        if t > 10**14:
            t //= 1000
        rows.append((t, float(rec[7]), float(rec[10])))
    return np.asarray(rows, dtype=float).reshape(-1, 3)


def listed_months(sym: str) -> List[str]:
    """The 1d kline months the archive actually has for `sym`."""
    import requests
    pre = f"{WD.PREFIX}{sym}/1d/"
    out: List[str] = []
    marker = ""
    while True:
        r = requests.get(WD.LIST_URL, params={"prefix": pre, "marker": marker}, timeout=30)
        r.raise_for_status()
        keys = re.findall(r"<Key>([^<]+)</Key>", r.text)
        out += [m.group(1) for k in keys if (m := re.search(r"-1d-(\d{4}-\d{2})\.zip$", k))]
        if "<IsTruncated>true</IsTruncated>" not in r.text or not keys:
            return sorted(set(out))
        marker = keys[-1]


def _fetch_one(sym: str, dst: Path, pause: float) -> Dict[str, Any]:
    import requests
    s = requests.Session()
    parts, files = [], {}
    for mo in [m for m in listed_months(sym) if "2020-01" <= m <= "2026-11"]:
        name = f"{sym}-1d-{mo}.zip"
        url = f"{WD.BASE_URL}{sym}/1d/{name}"
        r = WD._get(s, url)
        time.sleep(pause)
        r.raise_for_status()
        c = WD._get(s, url + ".CHECKSUM")
        time.sleep(pause)
        c.raise_for_status()
        parts.append(parse_taker(r.content, c.text, name))
        files[mo] = hashlib.sha256(r.content).hexdigest()
    a = np.concatenate(parts) if parts else np.zeros((0, 3))
    a = a[np.argsort(a[:, 0], kind="stable")]
    a = a[np.concatenate([[True], np.diff(a[:, 0]) > 0])] if len(a) else a
    p = dst / f"{sym}.npy"
    np.save(p, a)
    return {"days": int(len(a)), "months": len(files), "zip_sha256": files,
            "npy_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def fetch(dst: Path = ARCHIVE, workers: int = 3, pause: float = 0.1,
          symbols: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Crash-safe: the manifest is saved after every contract; a rerun skips
    contracts already in it."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    dst.mkdir(parents=True, exist_ok=True)
    _, names, _, _, _, C, QV = WD.load()
    syms = list(symbols) if symbols is not None else FC.needed_symbols(C, QV, names)
    mpath = dst / "manifest.json"
    man: Dict[str, Any] = (json.loads(mpath.read_text()) if mpath.exists()
                           else {"source": WD.BASE_URL, "coins": {}, "errors": {}})
    todo = [s_ for s_ in syms if s_ not in man["coins"]]
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(_fetch_one, s_, dst, pause): s_ for s_ in todo}
        for k, fut in enumerate(as_completed(futs)):
            sym = futs[fut]
            try:
                man["coins"][sym] = fut.result()
                man["errors"].pop(sym, None)
            except Exception as e:                                    # noqa: BLE001
                man["errors"][sym] = f"{type(e).__name__}: {str(e)[:80]}"
            mpath.write_text(json.dumps(man, indent=1))
            print(f"{time.strftime('%H:%M:%S')} {k + 1}/{len(todo)} {sym}", flush=True)
    return man


def daily_flow(times: np.ndarray, names: Sequence[str],
               archive: Path = ARCHIVE) -> Tuple[np.ndarray, np.ndarray]:
    """(V, B) [day x coin]: quote volume and taker-buy quote volume; NaN where
    the day is missing or its quote volume is not positive."""
    man = json.loads((archive / "manifest.json").read_text())
    V = np.full((len(times), len(names)), np.nan)
    B = np.full_like(V, np.nan)
    t0 = int(times[0])
    for j, n in enumerate(names):
        m = man["coins"].get(n + "USDT")
        if not m or not m["days"]:
            continue
        p = archive / f"{n}USDT.npy"
        if hashlib.sha256(p.read_bytes()).hexdigest() != m["npy_sha256"]:
            raise ValueError(f"{n}: taker archive does not match its manifest")
        a = np.load(p)
        day = (a[:, 0].astype(np.int64) - t0) // WD.DAY_MS
        ok = (day >= 0) & (day < len(times)) & (a[:, 1] > 0) & np.isfinite(a[:, 2])
        V[day[ok], j] = a[ok, 1]
        B[day[ok], j] = a[ok, 2]
    return V, B


# ---------------------------------------------------------------- books --
def _rsum(A: np.ndarray, w: int, minp: int) -> np.ndarray:
    import pandas as pd
    return pd.DataFrame(A).rolling(w, min_periods=minp).sum().to_numpy()


def share(V: np.ndarray, B: np.ndarray, w: int, minp: int) -> np.ndarray:
    """Taker-buy quote volume over quote volume across the trailing w days
    (days with no data skipped; at least minp of them)."""
    v = _rsum(V, w, minp)
    b = _rsum(B, w, minp)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(v > 0, b / v, np.nan)


def signals(V: np.ndarray, B: np.ndarray, w: int) -> Dict[str, np.ndarray]:
    s = share(V, B, w, w)
    return {"TF1": s, "TF2": s - share(V, B, BASE_WINDOW, BASE_MIN)}


def weights(C: np.ndarray, S: np.ndarray, mask: np.ndarray, rebalance: np.ndarray) -> np.ndarray:
    """Long the highest-share fifth, short the lowest (FC.weights longs the
    lowest, so it is given -S)."""
    return FC.weights(C, -S, mask, rebalance)


def permute_flow(V: np.ndarray, B: np.ndarray, rng: np.random.Generator
                 ) -> Tuple[np.ndarray, np.ndarray]:
    """Each day, the (volume, taker volume) pairs, hence the shares, shuffled
    across the contracts that have one."""
    Vo, Bo = V.copy(), B.copy()
    for d in range(len(V)):
        idx = np.where(np.isfinite(V[d]))[0]
        if len(idx) > 1:
            perm = rng.permutation(idx)
            Vo[d, idx], Bo[d, idx] = V[d, perm], B[d, perm]
    return Vo, Bo


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           V: np.ndarray, B: np.ndarray, F: np.ndarray, times: np.ndarray, names: Sequence[str],
           seed: int, Bb: int = WD.BOOT_B) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    reb = XS.sundays(times)
    masks = {n: WD.universe(C, QV, n) for n in (UNIVERSE_N, *NEIGHBOUR_N)}
    sig = {w: signals(V, B, w) for w in (WINDOW, *NEIGHBOUR_W)}
    Ws = {h: weights(C, sig[WINDOW][h], masks[UNIVERSE_N], reb) for h in HYPS}
    rows = XS.pnl_rows(times, Ws["TF1"] + Ws["TF2"])

    def net(W: np.ndarray, harsh: bool = False) -> np.ndarray:
        x = FC.book(O, H, L, C, F, W, rows, harsh=harsh)
        return np.asarray(x["price"] + x["funding"])

    tests: Dict[str, Dict[str, Any]] = {}
    nets: Dict[str, np.ndarray] = {}
    for i, h in enumerate(HYPS):
        W = Ws[h]
        b = FC.book(O, H, L, C, F, W, rows)
        n_ = b["price"] + b["funding"]
        nets[h] = n_
        nbs = {f"S{w}": T.sharpe(net(weights(C, sig[w][h], masks[UNIVERSE_N], reb)))
               for w in NEIGHBOUR_W}
        nbs.update({f"N{n}": T.sharpe(net(weights(C, sig[WINDOW][h], masks[n], reb)))
                    for n in NEIGHBOUR_N})
        by_coin = XS.coin_contrib(O, H, L, C, W, rows) + b["coin_funding"]
        best = int(np.argmax(by_coin))
        m2 = masks[UNIVERSE_N].copy()
        m2[:, best] = False
        t = XS.boot_sharpe(n_, B=Bb, seed=seed + 1 + i)
        half = len(n_) // 2
        tests[h] = {**t, "halves": [T.sharpe(n_[:half]), T.sharpe(n_[half:])],
                    "harsh": T.sharpe(net(W, harsh=True)), "neighbours": nbs,
                    "best_coin": names[best],
                    "leave_best_out": T.sharpe(net(weights(C, sig[WINDOW][h], m2, reb)))}
    hp = holm({k: v["p"] for k, v in tests.items()})
    for k, v in tests.items():
        v["p_holm"] = hp[k]
        checks = {"holm_p_below_0.05_and_positive": hp[k] < ALPHA and v["sharpe"] > 0,
                  "positive_in_both_halves": all(x > 0 for x in v["halves"]),
                  "positive_under_harsh_fills": v["harsh"] > 0,
                  "all_neighbours_positive": all(x > 0 for x in v["neighbours"].values()),
                  "positive_without_best_coin": v["leave_best_out"] > 0}
        v["checks"] = checks
        v["verdict"] = ("edge" if all(checks.values()) else
                        "wrong way" if hp[k] < ALPHA and v["sharpe"] < 0 else "not established")
    return tests, {"rows": rows, "nets": nets, "W": Ws, "S": sig[WINDOW], "masks": masks}


# -------------------------------------------------------------- the test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def _inputs() -> Tuple[Any, ...]:
    times, names, O, H, L, C, QV = WD.load()
    V, B = daily_flow(times, names)
    F = FC.daily_funding(times, names)
    return times, names, O, H, L, C, QV, V, B, F


def calibrate(n: int = NULLS, seed: int = NULL_SEED, B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV, V, Bt, F = _inputs()
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        On, Hn, Ln, Cn = X.null_ohlc(O, H, L, C, rng)
        Vn, Bn = permute_flow(V, Bt, rng)
        tests, _ = decide(On, Hn, Ln, Cn, QV, Vn, Bn, F, times, names, SEED + 100 + k, Bb=B)
        runs.append({"dataset": k, **{h: {"verdict": v["verdict"], "sharpe": v["sharpe"],
                                          "p_holm": v["p_holm"]} for h, v in tests.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['sharpe']:+.3f} p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in HYPS) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_wrong_way": int(sum(any(r[h]["verdict"] == "wrong way" for h in HYPS) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_mean_sharpe": {h: float(np.mean([r[h]["sharpe"] for r in runs])) for h in HYPS},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_taker_flow.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV, V, Bt, F = _inputs()
    tests, ctx = decide(O, H, L, C, QV, V, Bt, F, times, names, SEED)
    rows, nets, Ws, S, masks = ctx["rows"], ctx["nets"], ctx["W"], ctx["S"], ctx["masks"]
    yrs = len(rows) / 365.0
    books = {k: X.describe(x) for k, x in nets.items()}
    split = {}
    for h in HYPS:
        b = FC.book(O, H, L, C, F, Ws[h], rows)
        split[h] = {"price_pct_yr": float((b["price"] + b["cost"]).sum() / yrs * 100),
                    "funding_pct_yr": float(b["funding"].sum() / yrs * 100),
                    "cost_pct_yr": float(-b["cost"].sum() / yrs * 100)}
    tn = WD.book(O, H, L, C, WD.targets(T.features(C), WD.fixed(C, names, WD.TEN)), rows)["net"][0]
    mix = {h: {"correlation": float(np.corrcoef(nets[h], tn)[0, 1]), "trend_sharpe": T.sharpe(tn),
               "mix_sharpe": T.sharpe(0.5 * nets[h] + 0.5 * tn)} for h in HYPS}
    reb = XS.sundays(times)
    fifths: Dict[str, Dict[str, Optional[float]]] = {}
    for h in HYPS:
        raw = S["TF1"]
        lo = [float(np.nanmean(raw[r][Ws[h][r] > 0])) for r in rows if reb[r] and (Ws[h][r] > 0).any()]
        sh = [float(np.nanmean(raw[r][Ws[h][r] < 0])) for r in rows if reb[r] and (Ws[h][r] < 0).any()]
        fifths[h] = {"long_fifth_share": float(np.mean(lo)) if lo else None,
                     "short_fifth_share": float(np.mean(sh)) if sh else None}
    m50 = masks[UNIVERSE_N]
    spread = [float(np.nanstd(S["TF1"][r][m50[r]])) for r in rows if reb[r] and m50[r].any()]
    years = np.asarray([int(T.iso(int(times[r]) + WD.DAY_MS)[:4]) for r in rows])
    by_year = {int(y): {k: float(nets[k][years == y].sum() * 100) for k in nets} for y in sorted(set(years))}
    return {"prereg_sha256": prereg_sha(),
            "first_pnl_day": T.iso(int(times[rows[0]]) + WD.DAY_MS),
            "last_pnl_day": T.iso(int(times[rows[-1]]) + WD.DAY_MS), "days": int(len(rows)),
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_wrong_way", "passed",
                                                "mechanical_mean_sharpe")},
            "tests": tests, "books": books, "split": split, "mix_with_trend_ten": mix,
            "fifths": fifths, "share_spread_sd_mean": float(np.mean(spread)) if spread else None,
            "by_year_pnl_pct": by_year}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Taker-flow imbalance -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/taker_flow.py`. Pre-registration: "
          f"`PREREG_taker_flow.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} null archives (trend-free prices, taker shares shuffled across contracts "
          f"each day): {c['fired_edge']} produced an 'edge' (pass needs <= 2), {c['fired_wrong_way']} "
          "a 'wrong way'. Mean Sharpe on the nulls (mechanical drag): " +
          ", ".join(f"{k} {f(v, 3)}" for k, v in c["mechanical_mean_sharpe"].items()) +
          f". **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered tests: Sharpe of each book", "",
          "| | Sharpe | 95% CI | p (Holm) | halves | harsh | neighbours | without best coin | verdict |",
          "|---|---|---|---|---|---|---|---|---|"]
    for k, v in res["tests"].items():
        nb = ", ".join(f"{n} {f(x, 2)}" for n, x in v["neighbours"].items())
        L_.append(f"| {k} | {f(v['sharpe'], 3)} | {f(v['ci'][0], 2)} to {f(v['ci'][1], 2)} "
                  f"| {v['p_holm']:.4f} | {f(v['halves'][0], 2)}, {f(v['halves'][1], 2)} "
                  f"| {f(v['harsh'], 2)} | {nb} | {f(v['leave_best_out'], 2)} ({v['best_coin']}) "
                  f"| **{v['verdict']}** |")
    L_ += ["", "## Descriptive", "",
           "| book | return %/yr | vol % | Sharpe | worst drawdown % | price %/yr | funding %/yr "
           "| costs %/yr | corr. with trend (ten) | 50/50 mix Sharpe |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in res["books"].items():
        s, m = res["split"][k], res["mix_with_trend_ten"][k]
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} "
                  f"| {f(r['sharpe'])} | {f(r['max_drawdown_pct'], 1)} | {f(s['price_pct_yr'], 1)} "
                  f"| {f(s['funding_pct_yr'], 1)} | {f(s['cost_pct_yr'], 1)} | {f(m['correlation'])} "
                  f"| {f(m['mix_sharpe'])} (trend alone {f(m['trend_sharpe'])}) |")
    L_ += ["", "7-day taker buy share at rebalance: " + "; ".join(
        f"{h} long fifth {f(v['long_fifth_share'], 4, False)}, short fifth {f(v['short_fifth_share'], 4, False)}"
        for h, v in res["fifths"].items()) +
        f". Mean cross-contract SD of the share (top 50): {f(res['share_spread_sd_mean'], 4, False)}.",
        "", "| year | TF1 % | TF2 % |", "|---|---|---|"]
    for y, row in res["by_year_pnl_pct"].items():
        L_.append(f"| {y} | {f(row['TF1'], 1)} | {f(row['TF2'], 1)} |")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.fetch:
        m = fetch()
        print(f"taker flow for {len(m['coins'])} contracts; errors {len(m['errors'])}")
        return 0 if not m["errors"] else 1
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_wrong_way", "passed",
                                              "mechanical_mean_sharpe")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

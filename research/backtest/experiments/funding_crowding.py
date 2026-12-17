"""Short the crowded longs (PREREG_funding_crowding.md): each Sunday, short
the top-50 fifth with the highest 7-day funding and long the lowest. FC1
counts the funding paid and received; FC2 is price only. Discovery only.

    python -m research.backtest.experiments.funding_crowding --fetch
    python -m research.backtest.experiments.funding_crowding --calibrate
    python -m research.backtest.experiments.funding_crowding
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import session_intraday as SI
from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.backtest.experiments import xs_momentum as XS
from research.backtest.experiments.trend_volman import holm

ROOT = T.ROOT
ARCHIVE = ROOT / "cache" / "funding"
RESULTS = ROOT / "results" / "funding_crowding"
PREREG = ROOT / "PREREG_funding_crowding.md"
FUND_URL = "https://data.binance.vision/data/futures/um/monthly/fundingRate/"
UNIVERSE_N = 50
NEIGHBOUR_N = (30, 100)
WINDOW = 7
NEIGHBOUR_W = (3, 14)
SEED = 20261216
NULL_SEED = 20261217
NULLS = 20
ALPHA = 0.05
HARSH_PASS_BPS = 14.32
MINUTE = 60_000


# ------------------------------------------------------------------ data --
def parse_funding(body: bytes, checksum_text: str, name: str) -> np.ndarray:
    """[time_ms rounded to the minute, rate] from one monthly archive, its
    checksum and single member enforced."""
    want = checksum_text.split()[0].strip().lower() if checksum_text.strip() else ""
    if len(want) != 64 or hashlib.sha256(body).hexdigest() != want:
        raise ValueError(f"{name}: checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        members = z.namelist()
        if members != [name.replace(".zip", ".csv")]:
            raise ValueError(f"{name}: unexpected members {members[:3]}")
        text = z.read(members[0]).decode("ascii")
    rows = list(csv.reader(io.StringIO(text)))
    head = [h.strip() for h in rows[0]] if rows and not rows[0][0].strip().isdigit() else None
    ti = head.index("calc_time") if head else 0
    ri = head.index("last_funding_rate") if head else len(rows[0]) - 1
    out = []
    for rec in rows[1 if head else 0:]:
        if not rec or not rec[ti].strip().isdigit():
            continue
        t = int(rec[ti])
        out.append((round(t / MINUTE) * MINUTE, float(rec[ri])))
    return np.asarray(out, dtype=float).reshape(-1, 2)


def needed_symbols(C: np.ndarray, QV: np.ndarray, names: Sequence[str]) -> List[str]:
    """Every contract ever in the point-in-time top-100 universe."""
    ever = WD.universe(C, QV, max(NEIGHBOUR_N)).any(axis=0)
    return [names[j] + "USDT" for j in np.where(ever)[0]]


FUND_PREFIX = "data/futures/um/monthly/fundingRate/"


def listed_months(sym: str) -> List[str]:
    """The months the archive actually has for `sym` (one listing request)."""
    import re
    import requests
    out: List[str] = []
    marker = ""
    while True:
        r = requests.get(WD.LIST_URL, params={"prefix": f"{FUND_PREFIX}{sym}/", "marker": marker},
                         timeout=30)
        r.raise_for_status()
        keys = re.findall(r"<Key>([^<]+)</Key>", r.text)
        out += [m.group(1) for k in keys if (m := re.search(r"fundingRate-(\d{4}-\d{2})\.zip$", k))]
        if "<IsTruncated>true</IsTruncated>" not in r.text or not keys:
            return sorted(set(out))
        marker = keys[-1]


def _fetch_one(sym: str, dst: Path, pause: float) -> Dict[str, Any]:
    import requests
    s = requests.Session()
    parts, files = [], {}
    months = [mo for mo in listed_months(sym) if "2020-01" <= mo <= "2026-11"]
    for mo in months:
        name = f"{sym}-fundingRate-{mo}.zip"
        url = f"{FUND_URL}{sym}/{name}"
        r = WD._get(s, url)
        time.sleep(pause)
        r.raise_for_status()
        c = WD._get(s, url + ".CHECKSUM")
        time.sleep(pause)
        c.raise_for_status()
        parts.append(parse_funding(r.content, c.text, name))
        files[mo] = hashlib.sha256(r.content).hexdigest()
    a = np.concatenate(parts) if parts else np.zeros((0, 2))
    a = a[np.argsort(a[:, 0], kind="stable")]
    a = a[np.concatenate([[True], np.diff(a[:, 0]) > 0])] if len(a) else a
    p = dst / f"{sym}.npy"
    np.save(p, a)
    return {"rates": int(len(a)), "months": len(files), "zip_sha256": files,
            "npy_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def fetch(dst: Path = ARCHIVE, workers: int = 3, pause: float = 0.1,
          symbols: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Crash-safe: the manifest is saved after every contract; a rerun skips
    contracts already in it. Only months the archive lists are requested."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    dst.mkdir(parents=True, exist_ok=True)
    _, names, _, _, _, C, QV = WD.load()
    syms = list(symbols) if symbols is not None else needed_symbols(C, QV, names)
    mpath = dst / "manifest.json"
    man: Dict[str, Any] = (json.loads(mpath.read_text()) if mpath.exists()
                           else {"source": FUND_URL, "coins": {}, "errors": {}})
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


def daily_funding(times: np.ndarray, names: Sequence[str], archive: Path = ARCHIVE) -> np.ndarray:
    """F [day x coin]: the sum of rates settled after day d's open and at or
    before the next day's open; NaN where the contract has no funding data."""
    man = json.loads((archive / "manifest.json").read_text())
    F = np.full((len(times), len(names)), np.nan)
    t0 = int(times[0])
    for j, n in enumerate(names):
        m = man["coins"].get(n + "USDT")
        if not m or not m["rates"]:
            continue
        p = archive / f"{n}USDT.npy"
        if hashlib.sha256(p.read_bytes()).hexdigest() != m["npy_sha256"]:
            raise ValueError(f"{n}: funding archive does not match its manifest")
        a = np.load(p)
        day = (a[:, 0].astype(np.int64) - 1 - t0) // WD.DAY_MS      # (open_d, open_d+1] -> d
        ok = (day >= 0) & (day < len(times))
        col = np.zeros(len(times))
        np.add.at(col, day[ok], a[ok, 1])
        seen = np.zeros(len(times), dtype=bool)
        seen[day[ok]] = True
        F[:, j] = np.where(seen, col, np.nan)
    return F


# ---------------------------------------------------------------- books --
def signal(F: np.ndarray, window: int) -> np.ndarray:
    import pandas as pd
    return pd.DataFrame(F).rolling(window, min_periods=window).mean().to_numpy()


def weights(C: np.ndarray, S: np.ndarray, mask: np.ndarray, rebalance: np.ndarray) -> np.ndarray:
    """Short the highest-funding fifth, long the lowest; held between
    rebalances; zero on a day with no next bar."""
    D, N = C.shape
    alive = np.isfinite(C).copy()
    alive[:-1] &= np.isfinite(C[1:])
    alive[-1] = False
    W = np.zeros((D, N))
    cur = np.zeros(N)
    for t in range(D):
        if rebalance[t]:
            idx = np.where(mask[t] & np.isfinite(S[t]))[0]
            k = len(idx) // 5
            cur = np.zeros(N)
            if k >= 1:
                order = idx[np.argsort(S[t, idx], kind="stable")]
                cur[order[:k]] = 0.5 / k          # lowest funding: long
                cur[order[-k:]] = -0.5 / k        # highest funding: short
        W[t] = np.where(alive[t], cur, 0.0)
    return W


def book(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, F: np.ndarray,
         W: np.ndarray, rows: np.ndarray, harsh: bool = False) -> Dict[str, np.ndarray]:
    """price net (costs in, flat funding out), actual funding, and per-coin
    funding totals, from one engine run."""
    rule = X.harsh(X.BASE) if harsh else X.BASE
    old = (X.PASS_COST_BPS, X.FUND_LONG_BPS)
    try:
        X.PASS_COST_BPS = HARSH_PASS_BPS if harsh else old[0]
        X.FUND_LONG_BPS = 0.0
        r = X.run(rule, rows, O[None], H[None], L[None], C[None], W[None], keep_expo=True)
    finally:
        X.PASS_COST_BPS, X.FUND_LONG_BPS = old
    expo = r["expo"][0]                                    # [p x coin]
    Fn = np.nan_to_num(F[rows + 1])
    paid = expo * Fn                                       # long pays positive funding
    return {"price": r["net"][0], "funding": -paid.sum(axis=1), "cost": r["cost"][0],
            "gross": r["gross"][0], "coin_funding": -paid.sum(axis=0)}


def pnl_rows(times: np.ndarray, W: np.ndarray) -> np.ndarray:
    return XS.pnl_rows(times, W)


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           F: np.ndarray, times: np.ndarray, names: Sequence[str], seed: int, B: int = WD.BOOT_B
           ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    reb = XS.sundays(times)
    masks = {n: WD.universe(C, QV, n) for n in (UNIVERSE_N, *NEIGHBOUR_N)}
    sig = {w: signal(F, w) for w in (WINDOW, *NEIGHBOUR_W)}
    W = weights(C, sig[WINDOW], masks[UNIVERSE_N], reb)
    rows = pnl_rows(times, W)
    b = book(O, H, L, C, F, W, rows)
    hb = book(O, H, L, C, F, W, rows, harsh=True)
    nets = {"FC1": b["price"] + b["funding"], "FC2": b["price"]}
    hnets = {"FC1": hb["price"] + hb["funding"], "FC2": hb["price"]}
    nbs: Dict[str, Dict[str, float]] = {"FC1": {}, "FC2": {}}
    for w in NEIGHBOUR_W:
        x = book(O, H, L, C, F, weights(C, sig[w], masks[UNIVERSE_N], reb), rows)
        nbs["FC1"][f"S{w}"], nbs["FC2"][f"S{w}"] = T.sharpe(x["price"] + x["funding"]), T.sharpe(x["price"])
    for n in NEIGHBOUR_N:
        x = book(O, H, L, C, F, weights(C, sig[WINDOW], masks[n], reb), rows)
        nbs["FC1"][f"N{n}"], nbs["FC2"][f"N{n}"] = T.sharpe(x["price"] + x["funding"]), T.sharpe(x["price"])
    price_by_coin = XS.coin_contrib(O, H, L, C, W, rows)
    by_coin = {"FC1": price_by_coin + b["coin_funding"], "FC2": price_by_coin}
    tests: Dict[str, Dict[str, Any]] = {}
    for h, net in nets.items():
        t = XS.boot_sharpe(net, B=B, seed=seed + (1 if h == "FC1" else 2))
        half = len(net) // 2
        best = int(np.argmax(by_coin[h]))
        m2 = masks[UNIVERSE_N].copy()
        m2[:, best] = False
        lx = book(O, H, L, C, F, weights(C, sig[WINDOW], m2, reb), rows)
        loo = T.sharpe(lx["price"] + lx["funding"]) if h == "FC1" else T.sharpe(lx["price"])
        tests[h] = {**t, "halves": [T.sharpe(net[:half]), T.sharpe(net[half:])],
                    "harsh": T.sharpe(hnets[h]), "neighbours": nbs[h],
                    "best_coin": names[best], "leave_best_out": loo}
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
                        "loses" if hp[k] < ALPHA and v["sharpe"] < 0 else "not established")
    return tests, {"rows": rows, "nets": nets, "book": b, "W": W, "S": sig[WINDOW]}


def permute_funding(F: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Each day, the rates shuffled across the contracts that have one."""
    out = F.copy()
    for d in range(len(F)):
        idx = np.where(np.isfinite(F[d]))[0]
        if len(idx) > 1:
            out[d, idx] = F[d, rng.permutation(idx)]
    return out


# -------------------------------------------------------------- the test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, seed: int = NULL_SEED, B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = WD.load()
    F = daily_funding(times, names)
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        On, Hn, Ln, Cn = X.null_ohlc(O, H, L, C, rng)
        Fn = permute_funding(F, rng)
        tests, _ = decide(On, Hn, Ln, Cn, QV, Fn, times, names, SEED + 100 + k, B=B)
        runs.append({"dataset": k, **{h: {"verdict": v["verdict"], "sharpe": v["sharpe"],
                                          "p_holm": v["p_holm"]} for h, v in tests.items()}})
        print(f"null {k}: " + "; ".join(f"{h} {v['verdict']} {v['sharpe']:+.3f} p {v['p_holm']:.3f}"
                                        for h, v in tests.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in ("FC1", "FC2")) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_loses": int(sum(any(r[h]["verdict"] == "loses" for h in ("FC1", "FC2")) for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_mean_sharpe": {h: float(np.mean([r[h]["sharpe"] for r in runs])) for h in ("FC1", "FC2")},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_funding_crowding.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = WD.load()
    F = daily_funding(times, names)
    tests, ctx = decide(O, H, L, C, QV, F, times, names, SEED)
    rows, nets, b, W, S = ctx["rows"], ctx["nets"], ctx["book"], ctx["W"], ctx["S"]
    yrs = len(rows) / 365.0
    books = {k: X.describe(x) for k, x in nets.items()}
    split = {"price_pct_yr": float((b["price"] + b["cost"]).sum() / yrs * 100),
             "funding_pct_yr": float(b["funding"].sum() / yrs * 100),
             "cost_pct_yr": float(-b["cost"].sum() / yrs * 100)}
    feats = T.features(C)
    trend = {"TEN": WD.targets(feats, WD.fixed(C, names, WD.TEN)),
             "WIDE": WD.targets(feats, WD.universe(C, QV, WD.TOP_N))}
    mix = {}
    for k, Wt in trend.items():
        tn = WD.book(O, H, L, C, Wt, rows)["net"][0]
        mix[f"FC1+{k}"] = {"correlation": float(np.corrcoef(nets["FC1"], tn)[0, 1]),
                           "trend_sharpe": T.sharpe(tn), "mix_sharpe": T.sharpe(0.5 * nets["FC1"] + 0.5 * tn)}
    reb_rows = [r for r in rows if np.abs(W[r]).sum() > 0 and XS.sundays(times[[r]])[0]]
    sh = [float(np.nanmean(S[r][W[r] < 0])) * 365 * 100 for r in reb_rows if (W[r] < 0).any()]
    lo = [float(np.nanmean(S[r][W[r] > 0])) * 365 * 100 for r in reb_rows if (W[r] > 0).any()]
    years = np.asarray([int(T.iso(int(times[r]) + WD.DAY_MS)[:4]) for r in rows])
    by_year = {int(y): {k: float(nets[k][years == y].sum() * 100) for k in nets} for y in sorted(set(years))}
    return {"prereg_sha256": prereg_sha(),
            "first_pnl_day": T.iso(int(times[rows[0]]) + WD.DAY_MS),
            "last_pnl_day": T.iso(int(times[rows[-1]]) + WD.DAY_MS), "days": int(len(rows)),
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                                "mechanical_mean_sharpe")},
            "tests": tests, "books": books, "fc1_split": split, "mix": mix,
            "funding_apr_pct": {"short_fifth_mean": float(np.mean(sh)) if sh else None,
                                "long_fifth_mean": float(np.mean(lo)) if lo else None},
            "by_year_pnl_pct": by_year}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Short the crowded longs (funding) -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/funding_crowding.py`. Pre-registration: "
          f"`PREREG_funding_crowding.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}).", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} null archives (trend-free prices, funding shuffled across contracts each day): "
          f"{c['fired_edge']} produced an 'edge' (pass needs <= 2), {c['fired_loses']} a 'loses'. "
          "Mean Sharpe on the nulls: " +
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
    s = res["fc1_split"]
    fa = res["funding_apr_pct"]
    L_ += ["", "## Descriptive", "",
           "| book | return %/yr | vol % | Sharpe | worst drawdown % |", "|---|---|---|---|---|"]
    for k, r in res["books"].items():
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} "
                  f"| {f(r['sharpe'])} | {f(r['max_drawdown_pct'], 1)} |")
    L_ += ["", f"FC1 a year: price {f(s['price_pct_yr'], 1)}%, funding {f(s['funding_pct_yr'], 1)}%, "
               f"costs {f(s['cost_pct_yr'], 1)}%. Signal funding at rebalance (annualised): short fifth "
               f"{f(fa['short_fifth_mean'], 1)}%, long fifth {f(fa['long_fifth_mean'], 1)}%.", "",
           "| with the trend book | correlation | trend Sharpe | 50/50 mix Sharpe |", "|---|---|---|---|"]
    for k, m in res["mix"].items():
        L_.append(f"| {k} | {f(m['correlation'])} | {f(m['trend_sharpe'])} | {f(m['mix_sharpe'])} |")
    L_ += ["", "| year | FC1 % | FC2 % |", "|---|---|---|"]
    for y, row in res["by_year_pnl_pct"].items():
        L_.append(f"| {y} | {f(row['FC1'], 1)} | {f(row['FC2'], 1)} |")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.fetch:
        m = fetch()
        print(f"funding for {len(m['coins'])} contracts; errors {len(m['errors'])}")
        return 0 if not m["errors"] else 1
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                              "mechanical_mean_sharpe")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""H-WIDE: the trend book's rule on the 25 most-traded contracts, day by day.

Pre-registered in research/backtest/PREREG_trend_wide.md; read that first.
Program rules: research/program/PROGRAM.md (discovery to 2025-11-30).

    python -m research.backtest.experiments.trend_wide --fetch
    python -m research.backtest.experiments.trend_wide --integrity
    python -m research.backtest.experiments.trend_wide --calibrate
    python -m research.backtest.experiments.trend_wide
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import session_intraday as SI
from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.program import holdout as HO

ROOT = T.ROOT
ARCHIVE = ROOT / "cache" / "futures_1d"
RESULTS = ROOT / "results" / "trend_wide"
PREREG = ROOT / "PREREG_trend_wide.md"
LIST_URL = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
PREFIX = "data/futures/um/monthly/klines/"
BASE_URL = "https://data.binance.vision/" + PREFIX
EXCLUDED_BASES = {"USDC", "BUSD", "TUSD", "FDUSD", "USDP", "DAI", "EUR", "GBP", "BTCDOM",
                  "DEFI", "BLUEBIRD", "FOOTBALL"}
TEN = ("BTC", "ETH", "BNB", "SOL", "XRP", "ADA", "DOGE", "AVAX", "LINK", "DOT")
DAY_MS = 86_400_000
START = "2020-01-01"
TOP_N = 25
NEIGHBOUR_N = (15, 40)
SEED = 20261208
NULL_SEED = 20261209
NULLS = 20
BOOT_B = 10_000
BLOCK = 28
ALPHA = 0.05


# ------------------------------------------------------------------ data --
def list_symbols() -> List[str]:
    import requests
    syms: List[str] = []
    marker = ""
    while True:
        r = requests.get(LIST_URL, params={"delimiter": "/", "prefix": PREFIX, "marker": marker},
                         timeout=30)
        r.raise_for_status()
        got = re.findall(rf"<Prefix>{PREFIX}([^/<]+)/</Prefix>", r.text)
        syms += got
        if "<IsTruncated>true</IsTruncated>" not in r.text or not got:
            return syms
        marker = f"{PREFIX}{got[-1]}/"


def keep(symbol: str) -> bool:
    if not symbol.endswith("USDT") or "_" in symbol:
        return False
    return symbol[:-4] not in EXCLUDED_BASES


def parse_month(body: bytes, checksum_text: str, name: str) -> np.ndarray:
    """[open_ms, o, h, l, c, quote_volume] from one monthly 1d archive; the
    checksum and the single expected member are enforced as in SI.parse_zip."""
    want = checksum_text.split()[0].strip().lower() if checksum_text.strip() else ""
    if len(want) != 64 or hashlib.sha256(body).hexdigest() != want:
        raise ValueError(f"{name}: checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        names = z.namelist()
        if names != [name.replace(".zip", ".csv")]:
            raise ValueError(f"{name}: unexpected members {names[:3]}")
        text = z.read(names[0]).decode("ascii")
    rows = []
    for rec in csv.reader(io.StringIO(text)):
        if not rec or not rec[0].strip().isdigit():
            continue
        t = int(rec[0])
        if t > 10**14:
            t //= 1000
        rows.append((t, float(rec[1]), float(rec[2]), float(rec[3]), float(rec[4]), float(rec[7])))
    return np.asarray(rows, dtype=float).reshape(-1, 6)


def _get(s: Any, url: str, tries: int = 5) -> Any:
    """GET with backoff on dropped connections, timeouts and 5xx."""
    import requests
    for k in range(tries):
        try:
            r = s.get(url, timeout=60)
            if r.status_code < 500:
                return r
        except (requests.ConnectionError, requests.Timeout) as e:
            if k == tries - 1:
                raise
            print(f"  backoff {url.rsplit('/', 1)[-1]}: {type(e).__name__}", flush=True)
        time.sleep(2.0 * 2 ** k)
    r.raise_for_status()
    return r


def _fetch_symbol(sym: str, dst: Path, pause: float) -> Tuple[str, Dict[str, Any]]:
    import requests
    s = requests.Session()
    parts, files = [], {}
    for mo in SI.month_list((2019, 9), (2026, 11)):
        name = f"{sym}-1d-{mo}.zip"
        url = f"{BASE_URL}{sym}/1d/{name}"
        r = _get(s, url)
        time.sleep(pause)
        if r.status_code == 404:
            continue
        r.raise_for_status()
        c = _get(s, url + ".CHECKSUM")
        time.sleep(pause)
        c.raise_for_status()
        parts.append(parse_month(r.content, c.text, name))
        files[mo] = hashlib.sha256(r.content).hexdigest()
    if not parts:
        return sym, {"months": 0}
    a = np.concatenate(parts)
    a = a[np.argsort(a[:, 0], kind="stable")]
    if (np.diff(a[:, 0]) <= 0).any():
        raise ValueError(f"{sym}: duplicate or unordered bars")
    out = dst / f"{sym}.npy"
    np.save(out, a)
    return sym, {"days": int(len(a)), "months": len(files), "zip_sha256": files,
                 "npy_sha256": hashlib.sha256(out.read_bytes()).hexdigest()}


def fetch(dst: Path = ARCHIVE, workers: int = 4, pause: float = 0.05) -> Dict[str, Any]:
    dst.mkdir(parents=True, exist_ok=True)
    allsyms = list_symbols()
    syms = [s for s in allsyms if keep(s)]
    manifest: Dict[str, Any] = {"source": BASE_URL, "listed": len(allsyms),
                                "kept_by_name": len(syms), "coins": {}, "errors": {}}
    with ThreadPoolExecutor(workers) as ex:
        futs = {s: ex.submit(_fetch_symbol, s, dst, pause) for s in syms}
        for k, (s, f) in enumerate(futs.items()):
            try:
                _, m = f.result()
            except Exception as e:                                # noqa: BLE001
                manifest["errors"][s] = f"{type(e).__name__}: {str(e)[:80]}"
                continue
            if m.get("months"):
                manifest["coins"][s] = m
            if k % 50 == 0:
                print(f"{k}/{len(syms)} {s}", flush=True)
    (dst / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


MAX_FILL_RUN = 31
DAILY_URL = "https://data.binance.vision/data/futures/um/daily/klines/"


def gap_days(open_ms: np.ndarray, max_run: int = MAX_FILL_RUN) -> List[int]:
    """Missing days inside a history, in runs of at most `max_run` days
    (Amendment 1); longer runs are relistings and stay missing."""
    t = np.asarray(open_ms, dtype=np.int64)
    out: List[int] = []
    for a, b in zip(t[:-1], t[1:]):
        run = (b - a) // DAY_MS - 1
        if 0 < run <= max_run:
            out.extend(int(a + k * DAY_MS) for k in range(1, run + 1))
    return out


def fill_gaps(dst: Path = ARCHIVE, pause: float = 0.2) -> Dict[str, int]:
    """Amendment 1: fill short holes from the per-day archive, checksummed."""
    import requests
    s = requests.Session()
    man: Dict[str, Any] = json.loads((dst / "manifest.json").read_text())
    filled = absent = 0
    for sym, m in sorted(man["coins"].items()):
        p = dst / f"{sym}.npy"
        a = np.load(p)
        want = gap_days(a[:, 0])
        if not want:
            continue
        parts, files = [a], {}
        for t in want:
            d = T.iso(t)
            name = f"{sym}-1d-{d}.zip"
            url = f"{DAILY_URL}{sym}/1d/{name}"
            r = _get(s, url)
            time.sleep(pause)
            if r.status_code == 404:
                absent += 1
                continue
            r.raise_for_status()
            c = _get(s, url + ".CHECKSUM")
            time.sleep(pause)
            c.raise_for_status()
            rows = parse_month(r.content, c.text, name)
            parts.append(rows[rows[:, 0] == t])
            files[d] = hashlib.sha256(r.content).hexdigest()
            filled += int((rows[:, 0] == t).sum())
        if not files:
            continue
        b = np.concatenate(parts)
        b = b[np.argsort(b[:, 0], kind="stable")]
        if (np.diff(b[:, 0]) <= 0).any():
            raise ValueError(f"{sym}: duplicate bars after filling")
        np.save(p, b)
        m["daily_fill_sha256"] = files
        m["days"] = int(len(b))
        m["npy_sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
        (dst / "manifest.json").write_text(json.dumps(man, indent=1))   # per contract: crash-safe
    return {"filled": filled, "not_in_daily_archive": absent}


def retry(dst: Path = ARCHIVE, pause: float = 0.3) -> Dict[str, Any]:
    """Fetch again, one at a time, the contracts whose download failed."""
    man: Dict[str, Any] = json.loads((dst / "manifest.json").read_text())
    for s in sorted(man["errors"]):
        try:
            _, m = _fetch_symbol(s, dst, pause)
        except Exception as e:                                    # noqa: BLE001
            man["errors"][s] = f"{type(e).__name__}: {str(e)[:80]}"
            continue
        del man["errors"][s]
        if m.get("months"):
            man["coins"][s] = m
        (dst / "manifest.json").write_text(json.dumps(man, indent=1))   # per contract: crash-safe
        print(f"{time.strftime('%H:%M:%S')} {s} ok, {len(man['errors'])} left", flush=True)
    (dst / "manifest.json").write_text(json.dumps(man, indent=1))
    return man

# ----------------------------------------------------------------- panel --
Panel = Tuple[np.ndarray, List[str], np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]


def load(archive: Path = ARCHIVE) -> Panel:
    """(day ms, coin names, O, H, L, C, quote volume [day x coin])."""
    man = json.loads((archive / "manifest.json").read_text())
    data = {}
    for sym, m in sorted(man["coins"].items()):
        p = archive / f"{sym}.npy"
        if hashlib.sha256(p.read_bytes()).hexdigest() != m["npy_sha256"]:
            raise ValueError(f"{sym}: archive does not match its manifest")
        data[sym[:-4]] = np.load(p)
    names = list(data)
    t0 = min(int(a[0, 0]) for a in data.values())
    t1 = max(int(a[-1, 0]) for a in data.values())
    days = np.arange(t0, t1 + DAY_MS, DAY_MS, dtype=np.int64)
    arrs = [np.full((len(days), len(names)), np.nan) for _ in range(5)]
    for j, n in enumerate(names):
        a = data[n]
        idx = (a[:, 0].astype(np.int64) - t0) // DAY_MS
        for k in range(5):
            arrs[k][idx, j] = a[:, k + 1]
    return days, names, arrs[0], arrs[1], arrs[2], arrs[3], arrs[4]


def integrity(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray,
              names: Sequence[str]) -> Dict[str, Any]:
    inside = 0
    for j in range(C.shape[1]):
        ok = np.where(np.isfinite(C[:, j]))[0]
        inside += int(ok[-1] - ok[0] + 1 - len(ok))
    f = np.isfinite(C)
    return {"contracts": len(names), "missing_days_inside_histories": inside,
            "high_below_open_or_close": int((H[f] < np.maximum(O[f], C[f])).sum()),
            "low_above_open_or_close": int((L[f] > np.minimum(O[f], C[f])).sum()),
            "non_positive": int(((O[f] <= 0) | (H[f] <= 0) | (L[f] <= 0) | (C[f] <= 0)).sum())}


def universe(C: np.ndarray, QV: np.ndarray, n: int) -> np.ndarray:
    """[day x coin]: among the n highest 30-day median quote volumes, of the
    contracts with a bar on t and t+1."""
    import pandas as pd
    med = pd.DataFrame(np.where(np.isfinite(C), QV, np.nan)).rolling(30, min_periods=30).median().to_numpy()
    alive = np.isfinite(C).copy()
    alive[:-1] &= np.isfinite(C[1:])
    alive[-1] = False
    score = np.where(alive & np.isfinite(med), med, -np.inf)
    out = np.zeros_like(alive)
    order = np.argsort(-score, axis=1, kind="stable")[:, :n]
    rows = np.arange(C.shape[0])[:, None]
    out[rows, order] = True
    return out & np.isfinite(score)


def fixed(C: np.ndarray, names: Sequence[str], coins: Sequence[str]) -> np.ndarray:
    alive = np.isfinite(C).copy()
    alive[:-1] &= np.isfinite(C[1:])
    alive[-1] = False
    col = np.asarray([n in coins for n in names])
    return alive & col[None, :]


def targets(feats: Tuple[np.ndarray, np.ndarray, np.ndarray], mask: np.ndarray) -> np.ndarray:
    """X.targets with the eligible set narrowed to `mask`."""
    s, v, elig = feats
    elig = elig & mask
    n = elig.sum(axis=1)
    cap = np.where(n > 0, T.CAP_GROSS_PER_COIN / np.maximum(n, 1), 0.0)
    vol = np.where(elig, v, 1.0)
    sig = np.where(elig, np.nan_to_num(s), 0.0)
    w = sig * (T.VOL_TARGET / vol) / np.maximum(n, 1)[:, None]
    return np.clip(w, -cap[:, None], cap[:, None])


def book(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, W: np.ndarray,
         days: np.ndarray, harsh: bool = False) -> Dict[str, Any]:
    rule = X.harsh(X.BASE) if harsh else X.BASE
    old = X.PASS_COST_BPS
    try:
        if harsh:
            X.PASS_COST_BPS = 14.32
        return X.run(rule, days, O[None], H[None], L[None], C[None], W[None])
    finally:
        X.PASS_COST_BPS = old


def discovery_days(times: np.ndarray, W_a: np.ndarray, W_b: np.ndarray) -> np.ndarray:
    """Decision rows whose P&L day is in [START, 2025-11-30], from the first
    day both books hold something."""
    rows = T.window(times, START, HO.DISCOVERY_END)
    both = (np.abs(W_a[rows]).sum(axis=1) > 0) & (np.abs(W_b[rows]).sum(axis=1) > 0)
    rows = rows[int(np.argmax(both)):]
    HO.check_discovery(times[rows] + DAY_MS)
    return rows


def sharpe_diff(a: np.ndarray, b: np.ndarray, B: int = BOOT_B, block: int = BLOCK,
                seed: int = SEED) -> Dict[str, Any]:
    """Sharpe(a) - Sharpe(b), annualised; paired circular block bootstrap,
    two-sided p from the distribution centred on the observed difference."""
    obs = T.sharpe(a) - T.sharpe(b)
    n = len(a)
    rng = np.random.default_rng(seed)
    nb = math.ceil(n / block)
    step = np.arange(block)
    diffs = np.empty(B)
    for i in range(B):
        idx = ((rng.integers(0, n, nb)[:, None] + step[None, :]) % n).ravel()[:n]
        diffs[i] = T.sharpe(a[idx]) - T.sharpe(b[idx])
    p = (1 + int((np.abs(diffs - obs) >= abs(obs)).sum())) / (B + 1)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {"diff": float(obs), "p": float(p), "ci": [float(lo), float(hi)]}


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, QV: np.ndarray,
           times: np.ndarray, names: Sequence[str], seed: int, B: int = BOOT_B
           ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    feats = T.features(C)
    masks = {"TEN": fixed(C, names, TEN), "WIDE": universe(C, QV, TOP_N)}
    for k in NEIGHBOUR_N:
        masks[f"WIDE{k}"] = universe(C, QV, k)
    W = {k: targets(feats, m) for k, m in masks.items()}
    rows = discovery_days(times, W["TEN"], W["WIDE"])
    nets = {k: book(O, H, L, C, w, rows)["net"][0] for k, w in W.items()}
    nets["TEN_harsh"] = book(O, H, L, C, W["TEN"], rows, harsh=True)["net"][0]
    nets["WIDE_harsh"] = book(O, H, L, C, W["WIDE"], rows, harsh=True)["net"][0]
    t = sharpe_diff(nets["WIDE"], nets["TEN"], B=B, seed=seed)
    half = len(rows) // 2
    halves = [T.sharpe(nets["WIDE"][:half]) - T.sharpe(nets["TEN"][:half]),
              T.sharpe(nets["WIDE"][half:]) - T.sharpe(nets["TEN"][half:])]
    nb = {f"WIDE{k}": T.sharpe(nets[f"WIDE{k}"]) - T.sharpe(nets["TEN"]) for k in NEIGHBOUR_N}
    hd = T.sharpe(nets["WIDE_harsh"]) - T.sharpe(nets["TEN_harsh"])
    checks = {"p_below_0.05_and_positive": t["p"] < ALPHA and t["diff"] > 0,
              "positive_in_both_halves": all(x > 0 for x in halves),
              "positive_under_harsh_fills": hd > 0,
              "both_neighbours_positive": all(x > 0 for x in nb.values()),
              "wide_mean_positive": bool(nets["WIDE"].mean() > 0)}
    word = ("better" if all(checks.values()) else
            "worse" if t["p"] < ALPHA and t["diff"] < 0 else "not established")
    dec = {**t, "halves": [float(x) for x in halves], "neighbours": nb, "harsh": float(hd),
           "checks": checks, "verdict": word}
    return dec, {"nets": nets, "rows": rows, "W": W, "masks": masks}


# -------------------------------------------------------------- the test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(archive: Path = ARCHIVE, n: int = NULLS, seed: int = NULL_SEED,
              B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, QV = load(archive)
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        On, Hn, Ln, Cn = X.null_ohlc(O, H, L, C, rng)
        dec, _ = decide(On, Hn, Ln, Cn, QV, times, names, SEED + 100 + k, B=B)
        runs.append({"dataset": k, "verdict": dec["verdict"], "diff": dec["diff"], "p": dec["p"]})
        print(f"null {k}: {dec['verdict']} diff {dec['diff']:+.3f} p {dec['p']:.3f}", flush=True)
    fired = sum(r["verdict"] == "better" for r in runs)
    d = np.asarray([r["diff"] for r in runs])
    return {"datasets": n, "fired_better": int(fired),
            "fired_worse": int(sum(r["verdict"] == "worse" for r in runs)),
            "passed": bool(fired <= 2), "bootstrap_B": B,
            "mechanical_diff": {"mean": float(d.mean()), "se": float(d.std(ddof=1) / math.sqrt(n))},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def real_run(archive: Path = ARCHIVE) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_trend_wide.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, QV = load(archive)
    dec, ctx = decide(O, H, L, C, QV, times, names, SEED)
    rows, nets, W, masks = ctx["rows"], ctx["nets"], ctx["W"], ctx["masks"]
    yrs = len(rows) / 365.0
    table = {}
    for k, x in nets.items():
        base = k.replace("_harsh", "")
        held = (np.abs(W[base][rows]) > 0).sum(axis=1)
        table[k] = {**X.describe(x), "mean_coins_held": float(held.mean())}
    freq = masks["WIDE"][rows].sum(axis=0)
    top = [(names[j], int(freq[j])) for j in np.argsort(-freq)[:30]]
    years = np.asarray([int(T.iso(int(times[r]) + DAY_MS)[:4]) for r in rows])
    by_year = {int(y): {k: float(nets[k][years == y].sum() * 100) for k in ("TEN", "WIDE")}
               for y in sorted(set(years))}
    return {"prereg_sha256": prereg_sha(), "integrity": integrity(O, H, L, C, names),
            "first_pnl_day": T.iso(int(times[rows[0]]) + DAY_MS),
            "last_pnl_day": T.iso(int(times[rows[-1]]) + DAY_MS), "days": int(len(rows)),
            "calibration": {k: cal[k] for k in ("datasets", "fired_better", "fired_worse", "passed",
                                                "mechanical_diff")},
            "verdict": dec, "books": table,
            "correlation_wide_ten": float(np.corrcoef(nets["WIDE"], nets["TEN"])[0, 1]),
            "most_often_in_wide": top, "by_year_pnl_pct": by_year, "years": yrs}


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c, v = res["calibration"], res["verdict"]
    L_ = ["# The trend rule on a wider universe -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/trend_wide.py`. Pre-registration: "
          f"`PREREG_trend_wide.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}); "
          f"{res['integrity']['contracts']} contracts.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_better']} produced a 'better' (pass needs <= 2), "
          f"{c['fired_worse']} a 'worse'. Mean Sharpe difference on the nulls "
          f"{f(c['mechanical_diff']['mean'], 3)} (se {f(c['mechanical_diff']['se'], 3, False)}). "
          f"**{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test: Sharpe(WIDE) - Sharpe(TEN)", "",
          "| difference | 95% CI | p | halves | harsh fills | neighbours | verdict |",
          "|---|---|---|---|---|---|---|",
          f"| {f(v['diff'], 3)} | {f(v['ci'][0], 3)} to {f(v['ci'][1], 3)} | {v['p']:.4f} "
          f"| {f(v['halves'][0], 3)}, {f(v['halves'][1], 3)} | {f(v['harsh'], 3)} "
          f"| " + ", ".join(f"{k} {f(x, 3)}" for k, x in v["neighbours"].items()) +
          f" | **{v['verdict']}** |", "",
          "## Every book (descriptive)", "",
          "| book | return %/yr | vol % | Sharpe | worst drawdown % | coins held (mean) |",
          "|---|---|---|---|---|---|"]
    for k, r in res["books"].items():
        L_.append(f"| {k} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} | {f(r['sharpe'])} "
                  f"| {f(r['max_drawdown_pct'], 1)} | {r['mean_coins_held']:.1f} |")
    L_ += ["", f"Correlation of WIDE and TEN daily returns: {f(res['correlation_wide_ten'])}.", "",
           "| year | TEN % | WIDE % |", "|---|---|---|"]
    for y, row in res["by_year_pnl_pct"].items():
        L_.append(f"| {y} | {f(row['TEN'], 1)} | {f(row['WIDE'], 1)} |")
    L_ += ["", "Most often in the universe (days): " +
           ", ".join(f"{n} {d}" for n, d in res["most_often_in_wide"][:20]), ""]
    return "\n".join(L_)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--retry", action="store_true", help="fetch again the contracts that failed")
    ap.add_argument("--fill", action="store_true", help="Amendment 1: fill short holes")
    ap.add_argument("--integrity", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.fetch or a.retry:
        m = fetch() if a.fetch else retry()
        print(f"kept {len(m['coins'])} of {m['kept_by_name']} by name ({m['listed']} listed); "
              f"errors {len(m['errors'])}")
        return 0
    if a.fill:
        print(json.dumps(fill_gaps()))
        return 0
    if a.integrity:
        _, names, O, H, L, C, _ = load()
        print(json.dumps(integrity(O, H, L, C, names), indent=1))
        return 0
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_better", "fired_worse", "passed",
                                              "mechanical_diff")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""A macro trend sleeve on Hyperliquid's traditional markets
(PREREG_macro_trend.md): the live rule (MT1) and a 1/3/12-month version
(MT2) on seven markets, with Hyperliquid's fees and funding. Discovery only.

    python -m research.backtest.experiments.macro_trend --fetch
    python -m research.backtest.experiments.macro_trend --calibrate
    python -m research.backtest.experiments.macro_trend

Data are FRED's official daily series and Binance's checksummed spot
archive (PAXG), stored under cache/macro with a SHA-256 manifest. Every
downloaded file is parsed as untrusted text; nothing in it is executed.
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
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.program import holdout as HO

ROOT = T.ROOT
ARCHIVE = ROOT / "cache" / "macro"
RESULTS = ROOT / "results" / "macro_trend"
PREREG = ROOT / "PREREG_macro_trend.md"
DAY_MS = T.DAY_MS

FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_SERIES = ("NASDAQ100", "NIKKEI225", "DEXJPUS", "DEXUSEU", "DCOILBRENTEU", "DGS20")
PAXG = "PAXGUSDT"
SPOT_PREFIX = "data/spot/monthly/klines/"
SPOT_URL = "https://data.binance.vision/" + SPOT_PREFIX

MARKETS = ("XYZ100", "EWJ", "EUR", "JPY", "BRENTOIL", "TLT", "GOLD")
FX = ("EUR", "JPY")
PANEL_START = "1993-10-01"
PNL_START = "2000-01-01"
LOOKBACKS: Dict[str, Tuple[int, ...]] = {"MT1": (14, 28, 56), "MT2": (30, 91, 365)}
NEIGHBOURS: Dict[str, Tuple[Tuple[int, ...], ...]] = {
    "MT1": ((10, 21, 42), (21, 42, 84)),
    "MT2": ((22, 68, 274), (45, 137, 548))}
BOND_YEARS = 20
MAX_GAP_DAYS = 20                  # longest run without an observation, inside the panel

TRADE_BPS = {"base": 14.0, "harsh": 28.0}       # 9 HIP-3 taker + 5 slippage; doubled
STOP_FEE_BPS = {"base": 9.0, "harsh": 18.0}
FUND_BASE = 0.05475                # a year: longs pay, shorts receive (xyz, 2026-12)
FUND_HARSH_LONG = 0.10475          # harsh: longs pay 5 points more, shorts still receive the base
FUND_HARSH_FX = 0.02               # harsh: EUR and JPY pay this on either side

SEED = 20270601
NULL_SEED_A = 20270602
NULL_SEED_B = 20270603
NULLS = 20
ALPHA = 0.05
BOOT_B = 10_000
BLOCK = 28

Panel = Tuple[np.ndarray, List[str], np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[str, Any]]


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------ data --
def parse_fred(text: str, series: str) -> Dict[str, float]:
    """{ISO date: value} from FRED's fredgraph.csv. Missing values ('' or '.')
    are skipped; any other value that is not a finite number is refused."""
    rows = list(csv.reader(io.StringIO(text)))
    head = [c.strip() for c in rows[0]] if rows else []
    if head not in (["observation_date", series], ["DATE", series]):
        raise ValueError(f"{series}: unexpected header {head[:3]}")
    out: Dict[str, float] = {}
    for r in rows[1:]:
        if not r:
            continue
        if len(r) != 2 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r[0]):
            raise ValueError(f"{series}: malformed row {r[:3]}")
        v = r[1].strip()
        if v in ("", "."):
            continue
        x = float(v)
        if not math.isfinite(x):
            raise ValueError(f"{series}: non-finite value on {r[0]}")
        out[r[0]] = x
    if not out:
        raise ValueError(f"{series}: no values")
    return out


def parse_klines(body: bytes, checksum_text: str, name: str) -> List[List[float]]:
    """[[open ms, o, h, l, c], ...] from one data.vision zip, after its
    SHA-256 matches the published checksum. Microsecond times are cut to ms."""
    want = checksum_text.split()[0].strip().lower() if checksum_text.strip() else ""
    if len(want) != 64 or sha(body) != want:
        raise ValueError(f"{name}: checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        members = z.namelist()
        if members != [name.replace(".zip", ".csv")]:
            raise ValueError(f"{name}: unexpected members {members[:3]}")
        text = z.read(members[0]).decode("ascii")
    out: List[List[float]] = []
    for rec in csv.reader(io.StringIO(text)):
        if not rec or not rec[0].strip().isdigit():
            continue
        t = int(rec[0])
        if t > 10**14:
            t //= 1000
        bar = [float(t)] + [float(x) for x in rec[1:5]]
        if not all(math.isfinite(x) for x in bar):
            raise ValueError(f"{name}: non-finite bar")
        out.append(bar)
    return out


def _get(url: str, params: Optional[Dict[str, str]] = None, tries: int = 3) -> bytes:
    import requests
    last = "no attempt"
    for k in range(tries):
        try:
            r = requests.get(url, params=params, timeout=60)
            if r.status_code == 200:
                return bytes(r.content)
            last = f"HTTP {r.status_code}"
            if r.status_code in (403, 404):
                break
        except Exception as exc:                               # noqa: BLE001
            last = type(exc).__name__
        time.sleep(3.0 * (k + 1))
    raise RuntimeError(f"fetch failed ({last}): {url}")


def paxg_months() -> List[str]:
    """Every month of PAXGUSDT daily klines in Binance's spot archive."""
    pre = f"{SPOT_PREFIX}{PAXG}/1d/"
    out: List[str] = []
    marker = ""
    while True:
        body = _get(WD.LIST_URL, {"prefix": pre, "marker": marker}).decode("utf-8")
        keys = re.findall(r"<Key>([^<]+)</Key>", body)
        out += [m.group(1) for k in keys if (m := re.search(r"-1d-(\d{4}-\d{2})\.zip$", k))]
        if "<IsTruncated>true</IsTruncated>" not in body or not keys:
            break
        marker = keys[-1]
    return sorted(set(out))


def fetch(dst: Path = ARCHIVE, pause: float = 1.0) -> Dict[str, Any]:
    raw = dst / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    man: Dict[str, Any] = {"fetched_at": datetime.now(timezone.utc).isoformat()[:19],
                           "sources": {"fred": FRED_URL, "paxg": SPOT_URL + PAXG + "/1d/"},
                           "fred": {}, "paxg": {}}
    for s in FRED_SERIES:
        body = _get(FRED_URL, {"id": s})
        vals = parse_fred(body.decode("utf-8"), s)
        (raw / f"fred_{s}.csv").write_bytes(body)
        man["fred"][s] = {"sha256": sha(body), "values": len(vals), "first": min(vals), "last": max(vals)}
        print(f"FRED {s}: {len(vals)} values, {min(vals)} .. {max(vals)}", flush=True)
        time.sleep(pause)
    bars: Dict[int, List[float]] = {}
    zips: Dict[str, str] = {}
    for m in paxg_months():
        name = f"{PAXG}-1d-{m}.zip"
        url = f"{SPOT_URL}{PAXG}/1d/{name}"
        body = _get(url)
        chk = _get(url + ".CHECKSUM").decode("ascii")
        for b in parse_klines(body, chk, name):
            bars[int(b[0])] = b
        zips[m] = sha(body)
        time.sleep(0.2)
    series = [bars[t] for t in sorted(bars)]
    blob = json.dumps(series, separators=(",", ":")).encode()
    (raw / "paxg_1d.json").write_bytes(blob)
    man["paxg"] = {"sha256": sha(blob), "days": len(series), "first": T.iso(int(series[0][0])),
                   "last": T.iso(int(series[-1][0])), "zip_sha256": zips}
    print(f"PAXG: {len(series)} days, {man['paxg']['first']} .. {man['paxg']['last']}", flush=True)
    (dst / "manifest.json").write_text(json.dumps(man, indent=1))
    return man


def par_bond_price(coupon: float, y: float, years: int = BOND_YEARS) -> float:
    """Price per 1 of par: semi-annual coupon, `years` to maturity, yield y."""
    n = 2 * years
    if abs(y) < 1e-12:
        return 1.0 + coupon / 2 * n
    v = 1.0 / (1.0 + y / 2)
    return (coupon / y) * (1 - v ** n) + v ** n


def bond_index(yields_pct: Dict[str, float], start: str = PANEL_START) -> Dict[str, float]:
    """A 20-year par bond rolled at each observation from `start`: the bond
    bought at the previous yield (its coupon) valued at today's yield."""
    out: Dict[str, float] = {}
    level, prev = 100.0, None
    for d in sorted(k for k in yields_pct if k >= start):
        y = yields_pct[d] / 100.0
        if prev is not None:
            level *= par_bond_price(prev, y)
        out[d] = level
        prev = y
    return out


def carried(values: Dict[str, float], days: np.ndarray) -> np.ndarray:
    """Each calendar day's latest value on or before it; NaN before the first."""
    out = np.full(len(days), np.nan)
    if not values:
        return out
    keys = np.asarray(sorted(T.day_ms(d) for d in values), dtype=np.int64)
    by = {T.day_ms(d): v for d, v in values.items()}
    vals = np.asarray([by[int(k)] for k in keys])
    pos = np.searchsorted(keys, days, side="right") - 1
    ok = pos >= 0
    out[ok] = vals[pos[ok]]
    return out


def longest_gap(dates_ms: Sequence[int], start_ms: int, end_ms: int) -> int:
    """The longest run of calendar days without an observation, in [start, end]."""
    d = sorted(t for t in dates_ms if start_ms <= t <= end_ms)
    if len(d) < 2:
        return 0
    return int(max(b - a for a, b in zip(d, d[1:])) // DAY_MS)


def build_panel(fred: Dict[str, Dict[str, float]], paxg: List[List[float]],
                start: str = PANEL_START) -> Panel:
    """(day ms, markets, O, H, L, C, info) on calendar days from `start` to the
    last day every source has reached."""
    end = min([max(v) for v in fred.values()] + [T.iso(int(paxg[-1][0]))])
    days = np.arange(T.day_ms(start), T.day_ms(end) + DAY_MS, DAY_MS, dtype=np.int64)
    s0, s1 = int(days[0]), int(days[-1])
    bond = bond_index(fred["DGS20"], start)
    jpy = carried(fred["DEXJPUS"], days)
    closes = {"XYZ100": carried(fred["NASDAQ100"], days),
              "EWJ": carried(fred["NIKKEI225"], days) / jpy,
              "EUR": carried(fred["DEXUSEU"], days),
              "JPY": jpy,
              "BRENTOIL": carried(fred["DCOILBRENTEU"], days),
              "TLT": carried(bond, days)}
    src = {"XYZ100": ["NASDAQ100"], "EWJ": ["NIKKEI225", "DEXJPUS"], "EUR": ["DEXUSEU"],
           "JPY": ["DEXJPUS"], "BRENTOIL": ["DCOILBRENTEU"], "TLT": ["DGS20"]}
    N = len(MARKETS)
    O, H, L, C = (np.full((len(days), N), np.nan) for _ in range(4))
    info: Dict[str, Any] = {"first_day": T.iso(s0), "last_day": T.iso(s1), "markets": {}}
    for j, m in enumerate(MARKETS[:-1]):
        c = closes[m]
        O[:, j] = H[:, j] = L[:, j] = C[:, j] = c
        gaps = {s: longest_gap([T.day_ms(d) for d in fred[s]], s0, s1) for s in src[m]}
        info["markets"][m] = {"first": T.iso(int(days[np.argmax(np.isfinite(c))])), "longest_gap_days": gaps}
    g = {int(b[0]): b for b in paxg}
    j = MARKETS.index("GOLD")
    last = np.nan
    for i, t in enumerate(days):
        b = g.get(int(t))
        if b is not None:
            O[i, j], H[i, j], L[i, j], C[i, j] = b[1], b[2], b[3], b[4]
            last = b[4]
        elif np.isfinite(last):
            O[i, j] = H[i, j] = L[i, j] = C[i, j] = last
    info["markets"]["GOLD"] = {"first": T.iso(int(days[np.argmax(np.isfinite(C[:, j]))])),
                               "longest_gap_days": {"PAXGUSDT": longest_gap(list(g), s0, s1)}}
    for j, m in enumerate(MARKETS):
        f = np.isfinite(C[:, j])
        if not f.any():
            raise ValueError(f"{m}: no data in the panel")
        first = int(np.argmax(f))
        if not f[first:].all():
            raise ValueError(f"{m}: missing values inside its history")
        if (np.minimum.reduce([O[first:, j], H[first:, j], L[first:, j], C[first:, j]]) <= 0).any():
            raise ValueError(f"{m}: non-positive price inside its history")
        if max(info["markets"][m]["longest_gap_days"].values()) > MAX_GAP_DAYS:
            raise ValueError(f"{m}: a gap of more than {MAX_GAP_DAYS} days")
    return days, list(MARKETS), O, H, L, C, info


def load(archive: Path = ARCHIVE) -> Panel:
    man = json.loads((archive / "manifest.json").read_text())
    raw = archive / "raw"
    fred: Dict[str, Dict[str, float]] = {}
    for s in FRED_SERIES:
        body = (raw / f"fred_{s}.csv").read_bytes()
        if sha(body) != man["fred"][s]["sha256"]:
            raise ValueError(f"{s}: archive does not match its manifest")
        fred[s] = parse_fred(body.decode("utf-8"), s)
    blob = (raw / "paxg_1d.json").read_bytes()
    if sha(blob) != man["paxg"]["sha256"]:
        raise ValueError("PAXG: archive does not match its manifest")
    return build_panel(fred, json.loads(blob))


def discovery(panel: Panel) -> Panel:
    """The panel cut at the last discovery day, so nothing downstream (the
    nulls' drift included) sees the locked year."""
    times, names, O, H, L, C, info = panel
    keep = times <= T.day_ms(HO.DISCOVERY_END)
    return times[keep], names, O[keep], H[keep], L[keep], C[keep], info


# ----------------------------------------------------------------- books --
def targets(C: np.ndarray, names: Sequence[str], lookbacks: Sequence[int],
            markets: Sequence[str] = MARKETS) -> np.ndarray:
    """The live rule's weights on the signal from `lookbacks`, among `markets`."""
    return WD.targets(T.features(C, lookbacks), WD.fixed(C, names, markets))


@contextmanager
def _costs(kind: str) -> Iterator[None]:
    old = (X.PASS_COST_BPS, X.FEE_BPS, X.FUND_LONG_BPS)
    try:
        X.PASS_COST_BPS, X.FEE_BPS, X.FUND_LONG_BPS = TRADE_BPS[kind], STOP_FEE_BPS[kind], 0.0
        yield
    finally:
        X.PASS_COST_BPS, X.FEE_BPS, X.FUND_LONG_BPS = old


def funding(expo: np.ndarray, names: Sequence[str], kind: str = "base") -> np.ndarray:
    """Funding P&L a day (capital 1) on the notional held after each pass."""
    fx = np.asarray([n in FX for n in names])[None, :]
    lng, sht = np.clip(expo, 0.0, None), np.clip(-expo, 0.0, None)
    if kind == "base":
        per = np.where(fx, 0.0, (sht - lng) * FUND_BASE)
    else:
        per = np.where(fx, -(lng + sht) * FUND_HARSH_FX, sht * FUND_BASE - lng * FUND_HARSH_LONG)
    return per.sum(axis=1) / 365.0


def run_book(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, W: np.ndarray,
             rows: np.ndarray, names: Sequence[str], kind: str = "base") -> Dict[str, Any]:
    rule = X.BASE if kind == "base" else X.harsh(X.BASE)
    with _costs(kind):
        r = X.run(rule, rows, O[None], H[None], L[None], C[None], W[None], keep_expo=True)
    expo = r["expo"][0]
    fund = funding(expo, names, kind)
    with np.errstate(invalid="ignore", divide="ignore"):
        nxt = C[rows + 1] / C[rows] - 1.0
    return {"net": r["net"][0] + fund, "expo": expo, "funding": fund, "cost": r["cost"][0],
            "market_pnl": np.nan_to_num(expo * nxt).sum(axis=0)}


def pnl_rows(times: np.ndarray) -> np.ndarray:
    rows = T.window(times, PNL_START, HO.DISCOVERY_END)
    HO.check_discovery(times[rows] + DAY_MS)
    return rows


# ------------------------------------------------------------------ test --
def offset_test(x: np.ndarray, offset: float, B: int = BOOT_B, block: int = BLOCK,
                seed: int = SEED) -> Dict[str, Any]:
    """Sharpe(x) against `offset`: circular block bootstrap, two-sided, centred
    on the observed Sharpe."""
    obs = T.sharpe(x)
    n = len(x)
    rng = np.random.default_rng(seed)
    nb = math.ceil(n / block)
    step = np.arange(block)
    s = np.empty(B)
    for i in range(B):
        idx = ((rng.integers(0, n, nb)[:, None] + step[None, :]) % n).ravel()[:n]
        s[i] = T.sharpe(x[idx])
    p = (1 + int((np.abs(s - obs) >= abs(obs - offset)).sum())) / (B + 1)
    lo, hi = np.percentile(s, [2.5, 97.5])
    return {"sharpe": float(obs), "offset": float(offset), "p": float(p), "ci": [float(lo), float(hi)]}


def holm(ps: Dict[str, float]) -> Dict[str, float]:
    order = sorted(ps, key=lambda k: ps[k])
    m, run, out = len(order), 0.0, {}
    for i, k in enumerate(order):
        run = max(run, min(1.0, (m - i) * ps[k]))
        out[k] = run
    return out


def decide(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, times: np.ndarray,
           names: Sequence[str], offsets: Dict[str, float], seed: int, B: int = BOOT_B
           ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    rows = pnl_rows(times)
    half = len(rows) // 2
    res: Dict[str, Any] = {}
    books: Dict[str, Dict[str, Any]] = {}
    for h, lb in LOOKBACKS.items():
        W = targets(C, names, lb)
        b = run_book(O, H, L, C, W, rows, names)
        t = offset_test(b["net"], offsets[h], B=B, seed=seed)
        harsh = run_book(O, H, L, C, W, rows, names, "harsh")["net"]
        nb = {"/".join(map(str, n)): T.sharpe(run_book(O, H, L, C, targets(C, names, n), rows, names)["net"])
              for n in NEIGHBOURS[h]}
        best = names[int(np.argmax(b["market_pnl"]))]
        rest = [m for m in names if m != best]
        wo = T.sharpe(run_book(O, H, L, C, targets(C, names, lb, rest), rows, names)["net"])
        res[h] = {**t, "halves": [T.sharpe(b["net"][:half]), T.sharpe(b["net"][half:])],
                  "harsh": T.sharpe(harsh), "neighbours": nb, "best_market": best, "without_best": wo}
        books[h] = b
    adj = holm({h: res[h]["p"] for h in res})
    for h, r in res.items():
        r["p_holm"] = adj[h]
        checks = {"holm_p_below_0.05_and_above_offset": adj[h] < ALPHA and r["sharpe"] > r["offset"],
                  "positive_in_both_halves": all(x > 0 for x in r["halves"]),
                  "positive_under_harsh_costs": r["harsh"] > 0,
                  "both_neighbours_positive": all(x > 0 for x in r["neighbours"].values()),
                  "positive_without_best_market": r["without_best"] > 0}
        r["checks"] = checks
        r["verdict"] = ("edge" if all(checks.values()) else
                        "worse" if adj[h] < ALPHA and r["sharpe"] < r["offset"] else "not established")
    return res, {"rows": rows, "books": books}


def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def null_sharpes(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, times: np.ndarray,
                 names: Sequence[str]) -> Dict[str, float]:
    rows = pnl_rows(times)
    return {h: T.sharpe(run_book(O, H, L, C, targets(C, names, lb), rows, names)["net"])
            for h, lb in LOOKBACKS.items()}


def calibrate(n: int = NULLS, B: int = 2000) -> Dict[str, Any]:
    times, names, O, H, L, C, _ = discovery(load())
    rng_a = np.random.default_rng(NULL_SEED_A)
    stage_a: List[Dict[str, float]] = []
    for k in range(n):
        s = null_sharpes(*X.null_ohlc(O, H, L, C, rng_a), times, names)
        stage_a.append(s)
        print(f"stage A null {k}: " + " ".join(f"{h} {v:+.3f}" for h, v in s.items()), flush=True)
    offsets = {h: float(np.mean([s[h] for s in stage_a])) for h in LOOKBACKS}
    rng_b = np.random.default_rng(NULL_SEED_B)
    runs: List[Dict[str, Any]] = []
    for k in range(n):
        On, Hn, Ln, Cn = X.null_ohlc(O, H, L, C, rng_b)
        dec, _ = decide(On, Hn, Ln, Cn, times, names, offsets, SEED + 100 + k, B=B)
        runs.append({"dataset": k, **{h: {"verdict": d["verdict"], "sharpe": d["sharpe"],
                                           "p_holm": d["p_holm"]} for h, d in dec.items()}})
        print(f"stage B null {k}: " + " ".join(f"{h} {d['verdict']} {d['sharpe']:+.3f} p {d['p_holm']:.3f}"
                                               for h, d in dec.items()), flush=True)
    fired = sum(any(r[h]["verdict"] == "edge" for h in LOOKBACKS) for r in runs)
    worse = sum(any(r[h]["verdict"] == "worse" for h in LOOKBACKS) for r in runs)
    return {"datasets": n, "fired_edge": int(fired), "fired_worse": int(worse), "passed": bool(fired <= 2),
            "offsets": offsets,
            "offset_se": {h: float(np.std([s[h] for s in stage_a], ddof=1) / math.sqrt(n)) for h in LOOKBACKS},
            "stage_a": {"seed": NULL_SEED_A, "sharpes": stage_a},
            "stage_b": {"seed": NULL_SEED_B, "runs": runs},
            "bootstrap_B": B, "prereg_sha256": prereg_sha()}


# ------------------------------------------------------------- real run --
def crypto_base() -> Tuple[np.ndarray, np.ndarray]:
    """(P&L day ms, daily net) of the live crypto rule on its ten coins,
    discovery days, the crypto book's own costs."""
    times, names, O, H, L, C, _ = WD.load()
    W = WD.targets(T.features(C), WD.fixed(C, names, WD.TEN))
    rows = WD.discovery_days(times, W, W)
    return times[rows] + DAY_MS, WD.book(O, H, L, C, W, rows)["net"][0]


def real_run() -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_macro_trend.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    times, names, O, H, L, C, info = discovery(load())
    dec, ctx = decide(O, H, L, C, times, names, cal["offsets"], SEED)
    rows, books = ctx["rows"], ctx["books"]
    pnl_days = times[rows] + DAY_MS
    years = np.asarray([int(T.iso(int(d))[:4]) for d in pnl_days])
    n_years = len(rows) / 365.0
    out: Dict[str, Any] = {"prereg_sha256": prereg_sha(), "panel": info,
                           "first_pnl_day": T.iso(int(pnl_days[0])), "last_pnl_day": T.iso(int(pnl_days[-1])),
                           "days": int(len(rows)),
                           "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_worse",
                                                               "passed", "offsets", "offset_se")},
                           "verdict": dec, "books": {}, "markets": {}, "by_year_pnl_pct": {}}
    for h, b in books.items():
        net, expo = b["net"], b["expo"]
        before_costs = net + b["cost"]
        out["books"][h] = {**X.describe(net),
                           "sharpe_before_trade_costs": T.sharpe(before_costs),
                           "sharpe_before_costs_and_funding": T.sharpe(before_costs - b["funding"]),
                           "traded_x_capital_year": float(b["cost"].sum() / (TRADE_BPS["base"] / 1e4) / n_years),
                           "sharpe_at_bps": {str(int(bps)): T.sharpe(before_costs - b["cost"] * bps / TRADE_BPS["base"])
                                             for bps in (6.0, 2.0)},
                           "net_long_day_share": float((expo.sum(axis=1) > 0).mean()),
                           "mean_gross": float(np.abs(expo).sum(axis=1).mean()),
                           "mean_net": float(expo.sum(axis=1).mean()),
                           "funding_pct_year": float(b["funding"].sum() / n_years * 100),
                           "cost_pct_year": float(-b["cost"].sum() / n_years * 100),
                           "price_pnl_by_market_pct": {m: float(x * 100) for m, x in zip(names, b["market_pnl"])}}
        out["by_year_pnl_pct"][h] = {int(y): float(net[years == y].sum() * 100) for y in sorted(set(years))}
    for m in names:
        out["markets"][m] = {h: T.sharpe(run_book(O, H, L, C, targets(C, names, lb, [m]), rows, names)["net"])
                             for h, lb in LOOKBACKS.items()}
    cd, cnet = crypto_base()
    common, ia, ib = np.intersect1d(pnl_days, cd, return_indices=True)
    mix: Dict[str, Any] = {"common_days": int(len(common)),
                           "first": T.iso(int(common[0])), "last": T.iso(int(common[-1])),
                           "crypto_sharpe": T.sharpe(cnet[ib])}
    for h, b in books.items():
        a, c = b["net"][ia], cnet[ib]
        scaled = a * (c.std(ddof=1) / a.std(ddof=1))
        mix[h] = {"correlation": float(np.corrcoef(a, c)[0, 1]), "macro_sharpe": T.sharpe(a),
                  "equal_vol_mix_sharpe": T.sharpe(0.5 * scaled + 0.5 * c)}
    out["with_crypto_book"] = mix
    return out


def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# A macro trend sleeve on Hyperliquid's traditional markets -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/macro_trend.py`. Pre-registration: "
          f"`PREREG_macro_trend.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). The locked year "
          "(2025-12-01 on) was not read.", "",
          f"P&L days {res['first_pnl_day']} to {res['last_pnl_day']} ({res['days']}); panel from "
          f"{res['panel']['first_day']}.", "",
          "## Null calibration (run first)", "",
          f"Stage A: drift alone gives MT1 a Sharpe of {f(c['offsets']['MT1'], 3)} "
          f"(SE {c['offset_se']['MT1']:.3f}) and MT2 {f(c['offsets']['MT2'], 3)} "
          f"(SE {c['offset_se']['MT2']:.3f}) on trend-free archives. Stage B: {c['fired_edge']} of "
          f"{c['datasets']} fresh archives produced an 'edge' (pass needs <= 2), {c['fired_worse']} a "
          f"'worse'. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test: each book's Sharpe against its drift offset", "",
          "| book | Sharpe | offset | 95% CI | p | Holm p | halves | harsh | neighbours | without best | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, v in res["verdict"].items():
        L_.append(f"| {h} | {f(v['sharpe'], 3)} | {f(v['offset'], 3)} | {f(v['ci'][0], 2)} to {f(v['ci'][1], 2)} "
                  f"| {v['p']:.4f} | {v['p_holm']:.4f} | {f(v['halves'][0])}, {f(v['halves'][1])} "
                  f"| {f(v['harsh'])} | " + " / ".join(f"{k} {f(x)}" for k, x in v["neighbours"].items()) +
                  f" | {v['best_market']} out: {f(v['without_best'])} | **{v['verdict']}** |")
    L_ += ["", "## Each book (descriptive)", "",
           "| book | return %/yr | vol % | Sharpe | worst drawdown % | days net long | mean gross | "
           "funding %/yr | costs %/yr |", "|---|---|---|---|---|---|---|---|---|"]
    for h, r in res["books"].items():
        L_.append(f"| {h} | {f(r['ann_return_pct'], 1)} | {f(r['ann_vol_pct'], 1, False)} | {f(r['sharpe'])} "
                  f"| {f(r['max_drawdown_pct'], 1)} | {r['net_long_day_share'] * 100:.0f}% "
                  f"| {r['mean_gross']:.2f} | {f(r['funding_pct_year'], 2)} | {f(r['cost_pct_year'], 2)} |")
    L_ += ["", "Capital is fixed and P&L is not compounded, so a drawdown beyond -100% means the "
               "book would have lost all its capital.", "",
           "### Where the money went (descriptive, added after the result)", "",
           "| book | Sharpe before costs and funding | before trade costs | net | traded, x capital a year "
           "| net at 6 bps a trade | net at 2 bps a trade |", "|---|---|---|---|---|---|---|"]
    for h, r in res["books"].items():
        L_.append(f"| {h} | {f(r['sharpe_before_costs_and_funding'])} | {f(r['sharpe_before_trade_costs'])} "
                  f"| {f(r['sharpe'])} | {r['traded_x_capital_year']:.0f} | {f(r['sharpe_at_bps']['6'])} "
                  f"| {f(r['sharpe_at_bps']['2'])} |")
    L_ += ["", "| market | MT1 alone Sharpe | MT2 alone Sharpe | MT1 price P&L % | MT2 price P&L % |",
           "|---|---|---|---|---|"]
    for m, r in res["markets"].items():
        L_.append(f"| {m} | {f(r['MT1'])} | {f(r['MT2'])} "
                  f"| {f(res['books']['MT1']['price_pnl_by_market_pct'][m], 1)} "
                  f"| {f(res['books']['MT2']['price_pnl_by_market_pct'][m], 1)} |")
    w = res["with_crypto_book"]
    L_ += ["", f"## Beside the live crypto rule ({w['first']} to {w['last']}, {w['common_days']} days)", "",
           f"Crypto rule alone: Sharpe {f(w['crypto_sharpe'])}.", "",
           "| book | correlation | macro Sharpe | equal-volatility mix Sharpe |", "|---|---|---|---|"]
    for h in LOOKBACKS:
        L_.append(f"| {h} | {f(w[h]['correlation'])} | {f(w[h]['macro_sharpe'])} "
                  f"| {f(w[h]['equal_vol_mix_sharpe'])} |")
    L_ += ["", "| year | MT1 % | MT2 % |", "|---|---|---|"]
    for y in res["by_year_pnl_pct"]["MT1"]:
        L_.append(f"| {y} | {f(res['by_year_pnl_pct']['MT1'][y], 1)} | {f(res['by_year_pnl_pct']['MT2'][y], 1)} |")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    if a.fetch:
        fetch()
        return 0
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired_edge", "fired_worse", "passed",
                                              "offsets", "offset_se")}, indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""H-SESSION: two intraday rules at the New York open -- any edge?

Pre-registered in research/backtest/PREREG_session_intraday.md; read that first.

    python -m research.backtest.experiments.session_intraday --fetch
    python -m research.backtest.experiments.session_intraday --integrity
    python -m research.backtest.experiments.session_intraday --calibrate
    python -m research.backtest.experiments.session_intraday
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import time
import zipfile
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import numpy as np

from research.backtest import stats as S
from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X

ROOT = T.ROOT
RESULTS = ROOT / "results" / "session_intraday"
ARCHIVE = ROOT / "cache" / "klines_5m"
PREREG = ROOT / "PREREG_session_intraday.md"
COINS = ["BTC", "ETH", "BNB", "SOL", "XRP", "ADA", "DOGE", "AVAX", "LINK", "DOT"]
FIRST_MONTH, LAST_MONTH = (2020, 1), (2026, 11)
BASE_URL = "https://data.binance.vision/data/futures/um/monthly/klines"
BAR_MS = 5 * 60 * 1000
NBARS = 79                       # 09:30 .. 16:00 inclusive: 78 session bars + the exit bar
LAST_ENTRY = 66                  # the bar opening at 15:00
EXIT_BAR = 78                    # the bar opening at 16:00
NY = ZoneInfo("America/New_York")
TAKER, MAKER = 4.32e-4, 1.44e-4
SEED = 20261204
NULL_SEED = 20261205
NULLS = 20
BOOT_B = 10_000
BLOCK = 20
ALPHA = 0.05
MIN_RISK_BPS = 10.0              # amendment 1: no trade with a stop this close


def slip_bps(coin: str) -> float:
    return 2.0 if coin in ("BTC", "ETH") else 5.0


# ----------------------------------------------------------------- rules --
@dataclass(frozen=True)
class Rule:
    name: str
    kind: str                     # "orb" or "vwap"
    range_bars: int = 3           # orb: the opening range, in 5m bars
    trend_bars: int = 6           # vwap: closes on the trend's side
    target_r: float = 2.0
    slip_mult: float = 1.0
    through_bps: float = 1.0
    start: str = "ny"             # "ny" 09:30 New York; "utc0", "utc8" placebos


ORB = Rule("ORB", "orb")
VWAP = Rule("VWAP", "vwap")
HYPOTHESES: Dict[str, Rule] = {"ORB": ORB, "VWAP": VWAP}
NEIGHBOURS: Dict[str, Tuple[Rule, Rule]] = {
    "ORB": (replace(ORB, name="ORB30", range_bars=6), replace(ORB, name="ORB_1.5R", target_r=1.5)),
    "VWAP": (replace(VWAP, name="VWAP3", trend_bars=3), replace(VWAP, name="VWAP12", trend_bars=12)),
}
PLACEBOS = (replace(ORB, name="ORB_00UTC", start="utc0"), replace(ORB, name="ORB_08UTC", start="utc8"))


def harsh(rule: Rule) -> Rule:
    return replace(rule, name=rule.name + "_harsh", slip_mult=2.0, through_bps=5.0)


# ------------------------------------------------------------------ data --
def month_list(first: Tuple[int, int] = FIRST_MONTH, last: Tuple[int, int] = LAST_MONTH
               ) -> List[str]:
    y, m = first
    out = []
    while (y, m) <= last:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def parse_zip(body: bytes, checksum_text: str, name: str) -> np.ndarray:
    """Rows [open_ms, o, h, l, c, v] from one monthly archive, refused unless
    its SHA-256 matches the published checksum and it holds exactly the one
    expected CSV. Nothing is extracted to disk."""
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
            continue                                   # the header, in newer files
        t = int(rec[0])
        if t > 10**14:                                 # microseconds
            t //= 1000
        rows.append((t, float(rec[1]), float(rec[2]), float(rec[3]), float(rec[4]), float(rec[5])))
    return np.asarray(rows, dtype=float).reshape(-1, 6)


def fetch(dst: Path = ARCHIVE, coins: Sequence[str] = COINS, pause: float = 0.15) -> Dict[str, Any]:
    import requests
    dst.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, Any] = {"source": BASE_URL, "coins": {}}
    for coin in coins:
        sym = f"{coin}USDT"
        parts, files, missing = [], {}, []
        for mo in month_list():
            name = f"{sym}-5m-{mo}.zip"
            url = f"{BASE_URL}/{sym}/5m/{name}"
            r = requests.get(url, timeout=60)
            time.sleep(pause)
            if r.status_code == 404:
                missing.append(mo)
                continue
            r.raise_for_status()
            c = requests.get(url + ".CHECKSUM", timeout=60)
            time.sleep(pause)
            c.raise_for_status()
            parts.append(parse_zip(r.content, c.text, name))
            files[mo] = hashlib.sha256(r.content).hexdigest()
        if not parts:
            raise ValueError(f"{coin}: no months")
        a = np.concatenate(parts)
        a = a[np.argsort(a[:, 0], kind="stable")]
        if (np.diff(a[:, 0]) <= 0).any():
            raise ValueError(f"{coin}: duplicate or unordered bars")
        out = dst / f"{coin}.npy"
        np.save(out, a)
        manifest["coins"][coin] = {"bars": int(len(a)), "months": len(files),
                                   "missing_months": missing, "zip_sha256": files,
                                   "npy_sha256": hashlib.sha256(out.read_bytes()).hexdigest()}
        print(f"{coin}: {len(a)} bars, {len(files)} months, missing {len(missing)}", flush=True)
    (dst / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def load(archive: Path = ARCHIVE, coins: Sequence[str] = COINS) -> Dict[str, np.ndarray]:
    man = json.loads((archive / "manifest.json").read_text())
    out = {}
    for c in coins:
        p = archive / f"{c}.npy"
        if hashlib.sha256(p.read_bytes()).hexdigest() != man["coins"][c]["npy_sha256"]:
            raise ValueError(f"{c}: archive does not match its manifest")
        out[c] = np.load(p)
    return out


def integrity(bars: Dict[str, np.ndarray]) -> Dict[str, Any]:
    out = {}
    for c, a in bars.items():
        t, o, h, lo, cl = a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4]
        gaps = np.diff(t) // BAR_MS - 1
        out[c] = {"bars": int(len(a)),
                  "first": datetime.fromtimestamp(t[0] / 1000, timezone.utc).isoformat()[:16],
                  "last": datetime.fromtimestamp(t[-1] / 1000, timezone.utc).isoformat()[:16],
                  "off_grid": int((t % BAR_MS != 0).sum()),
                  "missing_bars": int(gaps[gaps > 0].sum()), "gap_runs": int((gaps > 0).sum()),
                  "high_below_open_or_close": int((h < np.maximum(o, cl)).sum()),
                  "low_above_open_or_close": int((lo > np.minimum(o, cl)).sum()),
                  "non_positive": int(((o <= 0) | (h <= 0) | (lo <= 0) | (cl <= 0)).sum())}
    return out


# -------------------------------------------------------------- sessions --
def session_starts(start: str, first: date = date(2020, 1, 1),
                   last: date = date(2026, 11, 30)) -> List[Tuple[date, int]]:
    """(day, open ms UTC) for each weekday's session."""
    out = []
    d = first
    while d <= last:
        if d.weekday() < 5:
            if start == "ny":
                dt = datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY)
            else:
                dt = datetime(d.year, d.month, d.day, 0 if start == "utc0" else 8, tzinfo=timezone.utc)
            out.append((d, int(dt.timestamp() * 1000)))
        d += timedelta(days=1)
    return out


def sessions(a: np.ndarray, starts: Sequence[Tuple[date, int]]) -> np.ndarray:
    """[day x NBARS x 5] (o, h, l, c, v); NaN for a day with any bar missing."""
    t = a[:, 0].astype(np.int64)
    out = np.full((len(starts), NBARS, 5), np.nan)
    for k, (_, ms) in enumerate(starts):
        i = int(np.searchsorted(t, ms))
        if i + NBARS > len(t) or t[i] != ms or t[i + NBARS - 1] != ms + (NBARS - 1) * BAR_MS:
            continue
        out[k] = a[i:i + NBARS, 1:6]
    return out


# ---------------------------------------------------------------- engine --
@dataclass
class Trade:
    day: int
    side: int
    entry_bar: int
    net_r: float
    net_bps: float
    exit: str
    width_bps: float


def _exit(side: int, entry: float, stop: float, target: float, o: np.ndarray, h: np.ndarray,
          lo: np.ndarray, e: int, s: float, thru: float) -> Tuple[float, float, str]:
    """(exit price after slippage, exit fee rate, how) from bar e on."""
    for j in range(e, EXIT_BAR):
        hit = lo[j] <= stop if side > 0 else h[j] >= stop
        if hit:
            px = min(stop, o[j]) if side > 0 else max(stop, o[j])
            return px * (1 - side * s), TAKER, "stop"
        reach = (h[j] >= target * (1 + thru)) if side > 0 else (lo[j] <= target * (1 - thru))
        if reach:
            return target, MAKER, "target"
    return o[EXIT_BAR] * (1 - side * s), TAKER, "time"


def _trade(k: int, side: int, e: int, stop: float, rule: Rule, coin: str, x: np.ndarray,
           width_bps: float) -> Optional[Trade]:
    o, h, lo = x[:, 0], x[:, 1], x[:, 2]
    entry = o[e]
    if side * (entry - stop) < MIN_RISK_BPS / 1e4 * entry:
        return None
    s = slip_bps(coin) * rule.slip_mult / 1e4
    risk = abs(entry - stop)
    target = entry + side * rule.target_r * risk
    px_in = entry * (1 + side * s)
    px_out, fee_out, how = _exit(side, entry, stop, target, o, h, lo, e, s, rule.through_bps / 1e4)
    pnl = side * (px_out - px_in) - TAKER * px_in - fee_out * px_out
    return Trade(k, side, e, pnl / risk, pnl / entry * 1e4, how, width_bps)


def orb(rule: Rule, coin: str, x: np.ndarray, k: int) -> Tuple[Optional[Trade], bool]:
    """(trade, skipped because the entry was beyond the stop)."""
    o, h, lo, c = x[:, 0], x[:, 1], x[:, 2], x[:, 3]
    n = rule.range_bars
    rh, rl = float(h[:n].max()), float(lo[:n].min())
    mid = (rh + rl) / 2
    for j in range(n, EXIT_BAR):
        side = 1 if c[j] > rh else (-1 if c[j] < rl else 0)
        if side == 0:
            continue
        if j + 1 > LAST_ENTRY:
            return None, False
        t = _trade(k, side, j + 1, mid, rule, coin, x, (rh - rl) / mid * 1e4)
        return t, t is None
    return None, False


def vwap_series(x: np.ndarray) -> np.ndarray:
    tp = (x[:, 1] + x[:, 2] + x[:, 3]) / 3
    v = x[:, 4]
    cv = np.cumsum(v)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(cv > 0, np.cumsum(tp * v) / cv, np.nan)


def vwap_rule(rule: Rule, coin: str, x: np.ndarray, k: int) -> Tuple[Optional[Trade], bool]:
    o, h, lo, c = x[:, 0], x[:, 1], x[:, 2], x[:, 3]
    vw = vwap_series(x)
    n = rule.trend_bars
    for t in range(n + 1, LAST_ENTRY - 1):
        prev_c, prev_v = c[t - n:t], vw[t - n:t]
        if not (np.isfinite(prev_v).all() and np.isfinite(vw[t]) and np.isfinite(vw[t - 1 - n])):
            continue
        if (prev_c > prev_v).all() and vw[t - 1] > vw[t - 1 - n]:
            side = 1
        elif (prev_c < prev_v).all() and vw[t - 1] < vw[t - 1 - n]:
            side = -1
        else:
            continue
        pull = lo[t] <= vw[t] * 1.0005 if side > 0 else h[t] >= vw[t] * 0.9995
        if not pull:
            continue
        cont = c[t + 1] > h[t] if side > 0 else c[t + 1] < lo[t]
        if not cont:
            continue
        stop = min(lo[t], lo[t + 1]) if side > 0 else max(h[t], h[t + 1])
        tr = _trade(k, side, t + 2, stop, rule, coin, x, float("nan"))
        return tr, tr is None
    return None, False


def run(rule: Rule, sess: Dict[str, np.ndarray]) -> Dict[str, Any]:
    """Every coin's trades under one rule. sess: coin -> [day x NBARS x 5]."""
    fn = orb if rule.kind == "orb" else vwap_rule
    trades: Dict[str, List[Trade]] = {}
    skipped = 0
    for coin, S_ in sess.items():
        lst = []
        for k in range(S_.shape[0]):
            x = S_[k]
            if not np.isfinite(x[:, :4]).all():
                continue
            tr, sk = fn(rule, coin, x, k)
            skipped += int(sk)
            if tr is not None:
                lst.append(tr)
        trades[coin] = lst
    return {"trades": trades, "skipped": skipped}


def daily(trades: Dict[str, List[Trade]], ndays: int) -> Tuple[np.ndarray, np.ndarray]:
    """(day indices with a trade, mean net R of that day's trades)."""
    tot, cnt = np.zeros(ndays), np.zeros(ndays)
    for lst in trades.values():
        for t in lst:
            tot[t.day] += t.net_r
            cnt[t.day] += 1
    idx = np.where(cnt > 0)[0]
    return idx, tot[idx] / cnt[idx]


# ------------------------------------------------------------------ nulls --
def null_bars(bars: Dict[str, np.ndarray], rng: np.random.Generator) -> Dict[str, np.ndarray]:
    """Each bar kept or mirrored about the previous close by one sign per
    timestamp, shared by every coin. No drift added."""
    t_all = np.unique(np.concatenate([a[:, 0] for a in bars.values()]).astype(np.int64))
    sign = rng.choice([-1.0, 1.0], size=len(t_all))
    out = {}
    for c, a in bars.items():
        t = a[:, 0].astype(np.int64)
        sg = sign[np.searchsorted(t_all, t)][1:]
        prev = a[:-1, 4]
        lo_, lh, ll, lc = (np.log(a[1:, i] / prev) for i in (1, 2, 3, 4))
        up = sg > 0
        no = np.where(up, lo_, -lo_)
        nh = np.where(up, lh, -ll)
        nl = np.where(up, ll, -lh)
        nc = np.where(up, lc, -lc)
        closes = a[0, 4] * np.exp(np.cumsum(nc))
        prevs = np.concatenate([[a[0, 4]], closes[:-1]])
        b = a.copy()
        b[1:, 1] = prevs * np.exp(no)
        b[1:, 2] = prevs * np.exp(nh)
        b[1:, 3] = prevs * np.exp(nl)
        b[1:, 4] = closes
        out[c] = b
    return out


# ------------------------------------------------------------------ tests --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def mean_by_coin(trades: Dict[str, List[Trade]]) -> Dict[str, float]:
    return {c: float(np.mean([t.net_r for t in lst])) if lst else float("nan")
            for c, lst in trades.items()}


def decide(books: Dict[str, Dict[str, Any]], ndays: int, days: Sequence[Tuple[date, int]],
           seed: int) -> Dict[str, Any]:
    """The registered test and decision for both rules, from runs keyed by name."""
    res: Dict[str, Dict[str, Any]] = {}
    for h in HYPOTHESES:
        idx, d = daily(books[h]["trades"], ndays)
        res[h] = {**X.boot_diff(d, B=BOOT_B, block=BLOCK, seed=seed), "days": int(len(d))}
        res[h]["idx"], res[h]["d"] = idx, d
    holm = S.holm({h: r["p"] for h, r in res.items()}, ALPHA)
    cutoff = days[-1][0] - timedelta(days=365)
    out: Dict[str, Any] = {}
    for h, r in res.items():
        idx, d = r.pop("idx"), r.pop("d")
        half = len(d) // 2
        last = np.asarray([days[i][0] >= cutoff for i in idx])
        nb = {}
        for n in NEIGHBOURS[h]:
            _, dn = daily(books[n.name]["trades"], ndays)
            nb[n.name] = float(dn.mean())
        _, dh = daily(books[h + "_harsh"]["trades"], ndays)
        by_coin = mean_by_coin(books[h]["trades"])
        checks = {
            "holm_p_below_0.05_and_positive": holm[h]["p_holm"] < ALPHA and r["mean_bps_day"] > 0,
            "positive_in_both_halves": bool(d[:half].mean() > 0 and d[half:].mean() > 0),
            "positive_last_12_months": bool(d[last].mean() > 0) if last.any() else False,
            "positive_under_harsh_fills": bool(dh.mean() > 0),
            "both_neighbours_positive": all(v > 0 for v in nb.values()),
            "positive_in_6_of_10_coins": sum(v > 0 for v in by_coin.values()) >= 6}
        word = ("edge" if all(checks.values()) else
                "loses" if holm[h]["p_holm"] < ALPHA and r["mean_bps_day"] < 0 else "not established")
        out[h] = {"mean_net_r_per_day": r["mean_bps_day"] / 1e4,
                  "ci_r": [r["ci_lo_bps_day"] / 1e4, r["ci_hi_bps_day"] / 1e4],
                  "p": r["p"], "p_holm": float(holm[h]["p_holm"]), "days": r["days"],
                  "halves_r": [float(d[:half].mean()), float(d[half:].mean())],
                  "last_12m_r": float(d[last].mean()) if last.any() else float("nan"),
                  "harsh_r": float(dh.mean()), "neighbours_r": nb, "by_coin_r": by_coin,
                  "checks": checks, "verdict": word}
    return out


def all_rules() -> List[Rule]:
    return [*HYPOTHESES.values(), *[r for p in NEIGHBOURS.values() for r in p],
            *[harsh(r) for r in HYPOTHESES.values()]]


def build(bars: Dict[str, np.ndarray], start: str = "ny"
          ) -> Tuple[Dict[str, np.ndarray], List[Tuple[date, int]]]:
    days = session_starts(start)
    return {c: sessions(a, days) for c, a in bars.items()}, days


def calibrate(archive: Path = ARCHIVE, n: int = NULLS, seed: int = NULL_SEED) -> Dict[str, Any]:
    bars = load(archive)
    rng = np.random.default_rng(seed)
    runs: List[Dict[str, Any]] = []
    mech: Dict[str, List[float]] = {h: [] for h in HYPOTHESES}
    for k in range(n):
        sess, days = build(null_bars(bars, rng))
        books = {r.name: run(r, sess) for r in all_rules()}
        dec = decide(books, len(days), days, SEED + 100 + k)
        for h in HYPOTHESES:
            mech[h].append(dec[h]["mean_net_r_per_day"])
        runs.append({"dataset": k, "verdicts": {h: dec[h]["verdict"] for h in dec},
                     "p_holm": {h: dec[h]["p_holm"] for h in dec},
                     "mean_r": {h: dec[h]["mean_net_r_per_day"] for h in dec}})
        print(f"null {k}: {runs[-1]['verdicts']} {runs[-1]['mean_r']}", flush=True)
    fired = sum(any(v == "edge" for v in r["verdicts"].values()) for r in runs)
    return {"datasets": n, "fired_edge": int(fired),
            "fired_loses": int(sum(any(v == "loses" for v in r["verdicts"].values()) for r in runs)),
            "passed": bool(fired <= 2),
            "mechanical_mean_r": {h: {"mean": float(np.mean(v)), "se": float(np.std(v, ddof=1) / math.sqrt(n))}
                                  for h, v in mech.items()},
            "prereg_sha256": prereg_sha(), "seed": seed, "runs": runs}


def describe(books: Dict[str, Dict[str, Any]], days: Sequence[Tuple[date, int]]) -> Dict[str, Any]:
    out = {}
    for name, b in books.items():
        ts = [t for lst in b["trades"].values() for t in lst]
        if not ts:
            out[name] = {"trades": 0}
            continue
        r = np.asarray([t.net_r for t in ts])
        bps = np.asarray([t.net_bps for t in ts])
        yrs = np.asarray([days[t.day][0].year for t in ts])
        sides = np.asarray([t.side for t in ts])
        exits = [t.exit for t in ts]
        row: Dict[str, Any] = {
            "trades": int(len(ts)), "skipped": int(b["skipped"]),
            "win_rate": float((r > 0).mean()), "mean_net_r": float(r.mean()),
            "median_net_r": float(np.median(r)), "mean_net_bps": float(bps.mean()),
            "exits": {e: exits.count(e) for e in ("stop", "target", "time")},
            "long_r": float(r[sides > 0].mean()) if (sides > 0).any() else float("nan"),
            "short_r": float(r[sides < 0].mean()) if (sides < 0).any() else float("nan"),
            "by_year_r": {int(y): float(r[yrs == y].mean()) for y in sorted(set(yrs))},
            "by_coin_r": mean_by_coin(b["trades"])}
        w = np.asarray([t.width_bps for t in ts])
        if np.isfinite(w).all():
            qs = np.quantile(w, [0.2, 0.4, 0.6, 0.8])
            q = np.searchsorted(qs, w)
            row["by_range_width_quintile"] = [
                {"max_width_bps": float(w[q == i].max()), "trades": int((q == i).sum()),
                 "mean_net_r": float(r[q == i].mean()), "mean_net_bps": float(bps[q == i].mean())}
                for i in range(5)]
        out[name] = row
    return out


def real_run(archive: Path = ARCHIVE) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_session_intraday.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    bars = load(archive)
    sess, days = build(bars)
    books = {r.name: run(r, sess) for r in all_rules()}
    dec = decide(books, len(days), days, SEED)
    for p in PLACEBOS:
        s2, d2 = build(bars, p.start)
        books[p.name] = run(p, s2)
    usable = {c: int(np.isfinite(S_[:, :, 3]).all(axis=1).sum()) for c, S_ in sess.items()}
    return {"prereg_sha256": prereg_sha(), "integrity": integrity(bars),
            "sessions_usable": usable, "session_days": len(days),
            "calibration": {k: cal[k] for k in ("datasets", "fired_edge", "fired_loses", "passed",
                                                "mechanical_mean_r")},
            "verdicts": dec, "rules": describe(books, days)}


# ---------------------------------------------------------------- report --
def render(res: Dict[str, Any]) -> str:
    f = X._f
    c = res["calibration"]
    L_ = ["# Two intraday rules at the New York open -- results", "",
          "Generated by `research/backtest/experiments/session_intraday.py`. Pre-registration: "
          f"`PREREG_session_intraday.md` (SHA-256 `{res['prereg_sha256'][:16]}...`).", "",
          f"{res['session_days']} weekday sessions, 2020-01 to 2026-11; usable sessions by coin: "
          + ", ".join(f"{k} {v}" for k, v in res["sessions_usable"].items()) + ".", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} trend-free archives: {c['fired_edge']} produced an 'edge' (pass needs "
          f"<= 2), {c['fired_loses']} a 'loses'. **{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "| rule | mean net R a day on the nulls | se |", "|---|---|---|"]
    for h, m in c["mechanical_mean_r"].items():
        L_.append(f"| {h} | {f(m['mean'], 3)} | {f(m['se'], 3, False)} |")
    L_ += ["", "## The registered test", "",
           "| rule | mean net R a day | 95% CI | p | Holm p | halves | last 12m | harsh | neighbours "
           "| coins positive | verdict |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for h, v in res["verdicts"].items():
        nb = ", ".join(f"{k} {f(x, 3)}" for k, x in v["neighbours_r"].items())
        pos = sum(x > 0 for x in v["by_coin_r"].values())
        L_.append(f"| {h} | {f(v['mean_net_r_per_day'], 3)} | {f(v['ci_r'][0], 3)} to {f(v['ci_r'][1], 3)} "
                  f"| {v['p']:.4f} | {v['p_holm']:.4f} | {f(v['halves_r'][0], 3)}, {f(v['halves_r'][1], 3)} "
                  f"| {f(v['last_12m_r'], 3)} | {f(v['harsh_r'], 3)} | {nb} | {pos}/10 | **{v['verdict']}** |")
    L_ += ["", "## Every rule (descriptive)", "",
           "| rule | trades | win rate | mean net R | median R | mean net bps | stop / target / time "
           "| long R | short R |", "|---|---|---|---|---|---|---|---|---|"]
    for k, r in res["rules"].items():
        if not r.get("trades"):
            continue
        e = r["exits"]
        L_.append(f"| {k} | {r['trades']} | {r['win_rate']:.0%} | {f(r['mean_net_r'], 3)} "
                  f"| {f(r['median_net_r'], 3)} | {f(r['mean_net_bps'], 1)} "
                  f"| {e['stop']} / {e['target']} / {e['time']} | {f(r['long_r'], 3)} | {f(r['short_r'], 3)} |")
    for h in HYPOTHESES:
        r = res["rules"][h]
        L_ += ["", f"### {h} by year and coin (mean net R)", "",
               "| " + " | ".join(str(y) for y in r["by_year_r"]) + " |", "|---" * len(r["by_year_r"]) + "|",
               "| " + " | ".join(f(x, 3) for x in r["by_year_r"].values()) + " |", "",
               "| " + " | ".join(r["by_coin_r"]) + " |", "|---" * len(r["by_coin_r"]) + "|",
               "| " + " | ".join(f(x, 3) for x in r["by_coin_r"].values()) + " |"]
    q = res["rules"]["ORB"].get("by_range_width_quintile")
    if q:
        L_ += ["", "### ORB by opening-range width", "", "| quintile | width up to, bps | trades "
               "| mean net R | mean net bps |", "|---|---|---|---|---|"]
        for i, row in enumerate(q):
            L_.append(f"| {i + 1} | {row['max_width_bps']:.0f} | {row['trades']} "
                      f"| {f(row['mean_net_r'], 3)} | {f(row['mean_net_bps'], 1)} |")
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
        fetch()
        return 0
    if a.integrity:
        print(json.dumps(integrity(load()), indent=1))
        return 0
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

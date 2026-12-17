"""Band longs in uptrends (PREREG_band_uptrend.md): do the live band
strategy's long entries beat same-geometry random longs when the coin's
trend-book signal is long? Discovery only.

    python -m research.backtest.experiments.band_uptrend --fetch
    python -m research.backtest.experiments.band_uptrend --calibrate
    python -m research.backtest.experiments.band_uptrend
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

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_wide as WD

ROOT = T.ROOT
ARCHIVE = ROOT / "cache" / "binance_1h"
RESULTS = ROOT / "results" / "band_uptrend"
PREREG = ROOT / "PREREG_band_uptrend.md"
SNAPSHOT = ROOT / "cache" / "snapshot_1h_fresh.json"
HOUR_MS = 3_600_000
FIRST_MONTH, LAST_MONTH = "2020-01", "2026-11"


# ------------------------------------------------------------------ data --
def band_coins() -> List[str]:
    return list(json.loads(SNAPSHOT.read_text())["bars"].keys())


def symbol_map(coins: Sequence[str], listed: Sequence[str]) -> Dict[str, Optional[str]]:
    have = set(listed)
    out: Dict[str, Optional[str]] = {}
    for c in coins:
        out[c] = (f"{c}USDT" if f"{c}USDT" in have else
                  f"1000{c}USDT" if f"1000{c}USDT" in have else None)
    return out


def parse_1h(body: bytes, checksum_text: str, name: str) -> List[Dict[str, Any]]:
    want = checksum_text.split()[0].strip().lower() if checksum_text.strip() else ""
    if len(want) != 64 or hashlib.sha256(body).hexdigest() != want:
        raise ValueError(f"{name}: checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        members = z.namelist()
        if members != [name.replace(".zip", ".csv")]:
            raise ValueError(f"{name}: unexpected members {members[:3]}")
        text = z.read(members[0]).decode("ascii")
    out = []
    for rec in csv.reader(io.StringIO(text)):
        if not rec or not rec[0].strip().isdigit():
            continue
        t = int(rec[0])
        if t > 10**14:
            t //= 1000
        out.append({"t": t, "o": float(rec[1]), "h": float(rec[2]), "l": float(rec[3]),
                    "c": float(rec[4]), "v": float(rec[5]), "n": int(float(rec[8]))})
    return out


def listed_months(sym: str) -> List[str]:
    import requests
    pre = f"{WD.PREFIX}{sym}/1h/"
    out: List[str] = []
    marker = ""
    while True:
        r = requests.get(WD.LIST_URL, params={"prefix": pre, "marker": marker}, timeout=30)
        r.raise_for_status()
        keys = re.findall(r"<Key>([^<]+)</Key>", r.text)
        out += [m.group(1) for k in keys if (m := re.search(r"-1h-(\d{4}-\d{2})\.zip$", k))]
        if "<IsTruncated>true</IsTruncated>" not in r.text or not keys:
            return sorted(m for m in set(out) if FIRST_MONTH <= m <= LAST_MONTH)
        marker = keys[-1]


def _fetch_one(coin: str, sym: str, dst: Path, pause: float) -> Dict[str, Any]:
    import requests
    s = requests.Session()
    bars: List[Dict[str, Any]] = []
    files = {}
    for mo in listed_months(sym):
        name = f"{sym}-1h-{mo}.zip"
        url = f"{WD.BASE_URL}{sym}/1h/{name}"
        r = WD._get(s, url)
        time.sleep(pause)
        r.raise_for_status()
        c = WD._get(s, url + ".CHECKSUM")
        time.sleep(pause)
        c.raise_for_status()
        bars += parse_1h(r.content, c.text, name)
        files[mo] = hashlib.sha256(r.content).hexdigest()
    bars.sort(key=lambda b: b["t"])
    dedup = [b for k, b in enumerate(bars) if k == 0 or b["t"] > bars[k - 1]["t"]]
    p = dst / f"{coin}.json"
    p.write_text(json.dumps(dedup))
    return {"symbol": sym, "bars": len(dedup), "months": len(files), "zip_sha256": files,
            "json_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def fetch(dst: Path = ARCHIVE, workers: int = 2, pause: float = 0.1,
          coins: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    dst.mkdir(parents=True, exist_ok=True)
    mpath = dst / "manifest.json"
    man: Dict[str, Any] = (json.loads(mpath.read_text()) if mpath.exists()
                           else {"source": WD.BASE_URL, "coins": {}, "missing": [], "errors": {}})
    smap = symbol_map(list(coins) if coins is not None else band_coins(), WD.list_symbols())
    man["missing"] = sorted(c for c, s_ in smap.items() if s_ is None)
    todo = [(c, s_) for c, s_ in smap.items() if s_ and c not in man["coins"]]
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(_fetch_one, c, s_, dst, pause): c for c, s_ in todo}
        for fut in as_completed(futs):
            coin = futs[fut]
            try:
                man["coins"][coin] = fut.result()
                man["errors"].pop(coin, None)
            except Exception as e:                                    # noqa: BLE001
                man["errors"][coin] = f"{type(e).__name__}: {str(e)[:80]}"
            mpath.write_text(json.dumps(man, indent=1))
            got = man["coins"].get(coin)
            print(f"{time.strftime('%H:%M:%S')} {coin} "
                  f"{got['bars'] if got else man['errors'].get(coin)}", flush=True)
    return man


# ------------------------------------------------------------- the replay --
import math  # noqa: E402

import numpy as np  # noqa: E402

from research.backtest import band  # noqa: E402
from research.backtest import common as C  # noqa: E402
from research.backtest.costs import MEASURED  # noqa: E402
from research.backtest.engine import Trade  # noqa: E402
from research.backtest.experiments import short_mirror as SM  # noqa: E402
from research.levels.config import MIN_RR  # noqa: E402
from research.program import holdout as HO  # noqa: E402

DAY_MS = 86_400_000
MIN_SEGMENT = 2000
MIN_DAYS_BEFORE = 365
LOOKBACKS = (14, 28, 56)
SMA_DAYS = 200
FUNDING_PCT_PER_HOUR = 0.01 / 8
NULLS = 20
NULL_SEED = 20261231
ALPHA = 0.05


def segments(bars: List[Dict[str, Any]], min_len: int = MIN_SEGMENT) -> List[List[Dict[str, Any]]]:
    """Maximal runs of consecutive hours, at least min_len bars each."""
    out: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    for b in bars:
        if cur and b["t"] != cur[-1]["t"] + HOUR_MS:
            if len(cur) >= min_len:
                out.append(cur)
            cur = []
        cur.append(b)
    if len(cur) >= min_len:
        out.append(cur)
    return out


def load_discovery(archive: Path = ARCHIVE) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
    """{coin#k: segment} of bars strictly before 2025-12-01, verified against
    the manifest; coins with < 365 days of bars before then are left out."""
    man = json.loads((archive / "manifest.json").read_text())
    out: Dict[str, List[Dict[str, Any]]] = {}
    info: Dict[str, Any] = {"used": {}, "too_short": [], "missing": man.get("missing", [])}
    for coin, m in sorted(man["coins"].items()):
        p = archive / f"{coin}.json"
        if hashlib.sha256(p.read_bytes()).hexdigest() != m["json_sha256"]:
            raise ValueError(f"{coin}: bars do not match the manifest")
        bars = [b for b in json.loads(p.read_text()) if b["t"] + HOUR_MS <= HO.HOLDOUT_START_MS]
        if len(bars) < MIN_DAYS_BEFORE * 24:
            info["too_short"].append(coin)
            continue
        segs = segments(bars)
        for k, s in enumerate(segs):
            out[f"{coin}#{k}"] = s
        info["used"][coin] = {"symbol": m["symbol"], "bars": len(bars), "segments": len(segs),
                              "first": T.iso(bars[0]["t"])}
    return out, info


def daily_closes(bars: List[Dict[str, Any]]) -> Dict[int, float]:
    """UTC day number -> close of its 23:00 bar."""
    return {b["t"] // DAY_MS: b["c"] for b in bars if (b["t"] // HOUR_MS) % 24 == 23}


def regime(closes: Dict[int, float], bar_t: int) -> Tuple[Optional[float], Optional[bool]]:
    """(trend signal, above the 200-day average) from completed days only,
    at the close of the bar opening at bar_t."""
    d = (bar_t + HOUR_MS) // DAY_MS - 1
    if d not in closes:
        return None, None
    c = closes[d]
    sig: Optional[float] = None
    if all(d - k in closes for k in LOOKBACKS):
        sig = float(np.mean([np.sign(c / closes[d - k] - 1.0) for k in LOOKBACKS]))
    sma: Optional[bool] = None
    if all(d - k in closes for k in range(SMA_DAYS)):
        sma = bool(c > np.mean([closes[d - k] for k in range(SMA_DAYS)]))
    return sig, sma


def _replay(key: str) -> List[Tuple[Trade, Optional[float], Optional[bool], Optional[float]]]:
    """Resolved trades on one segment with (signal, above-SMA, excess R)."""
    bars = C.BARS[key]
    coin = key.split("#")[0]
    closes = daily_closes(bars)
    out = []
    for t in band.run(coin, bars, MEASURED, min_rr=MIN_RR):
        if not t.resolved:
            continue
        sig, sma = regime(closes, bars[t.decided_i]["t"])
        m = C.same_order_control(bars, t)
        out.append((t, sig, sma, None if m is None else t.r_net - m))
    return out


def replay(bars_by: Dict[str, List[Dict[str, Any]]], workers: int = 8) -> List[Dict[str, Any]]:
    with C.pool(bars_by, workers=workers) as pool:
        res = list(pool.map(_replay, sorted(bars_by), chunksize=1))
    rows = []
    for key, got in zip(sorted(bars_by), res):
        for t, sig, sma, ex in got:
            rows.append({"trade": t, "key": key, "signal": sig, "sma_up": sma, "excess": ex})
    return rows


def evaluate(rows: List[Dict[str, Any]], B: int = 10_000) -> Dict[str, Any]:
    up = [r for r in rows if r["signal"] is not None and r["signal"] > 0 and r["excess"] is not None]
    fr: Dict[str, Any] = SM.framing_stats([(r["trade"], r["excess"]) for r in up], B) if len(up) >= 2 else \
        {"n": len(up), "estimate": float("nan"), "p": float("nan"), "p_2way": float("nan"),
         "halves": [float("nan")] * 2}
    absolute = float(np.mean([r["trade"].r_net for r in up])) if up else float("nan")
    with_funding = float(np.mean([r["trade"].r_net + C.funding_r(r["trade"], FUNDING_PCT_PER_HOUR)
                                  for r in up])) if up else float("nan")
    sma = [r["excess"] for r in rows if r["sma_up"] and r["excess"] is not None]
    by_coin: Dict[str, float] = {}
    for r in up:
        by_coin[r["trade"].coin] = by_coin.get(r["trade"].coin, 0.0) + r["excess"]
    best = max(by_coin, key=lambda k: by_coin[k]) if by_coin else None
    loo = [r["excess"] for r in up if r["trade"].coin != best]
    est = fr["estimate"]
    fin = lambda x: isinstance(x, float) and math.isfinite(x)   # noqa: E731
    checks = {"p_week_and_two_way_below_0.05_positive":
              fin(fr.get("p")) and fr["p"] < ALPHA and fin(fr.get("p_2way")) and fr["p_2way"] < ALPHA
              and fin(est) and est > 0,
              "positive_both_halves": all(fin(h) and h > 0 for h in fr["halves"]),
              "absolute_net_positive": fin(absolute) and absolute > 0,
              "absolute_with_funding_positive": fin(with_funding) and with_funding > 0,
              "sma_regime_excess_positive": bool(sma) and float(np.mean(sma)) > 0,
              "positive_without_best_coin": bool(loo) and float(np.mean(loo)) > 0}
    verdict = ("edge" if all(checks.values()) else
               "wrong way" if fin(fr.get("p")) and fr["p"] < ALPHA and fin(est) and est < 0
               else "not established")
    return {**fr, "absolute_mean_net_r": absolute, "with_funding_mean_net_r": with_funding,
            "sma_regime": {"n": len(sma), "mean": float(np.mean(sma)) if sma else float("nan")},
            "best_coin": best, "without_best_coin": float(np.mean(loo)) if loo else float("nan"),
            "checks": checks, "verdict": verdict, "adds_edge": verdict == "edge"}


def describe(rows: List[Dict[str, Any]], pick) -> Dict[str, Any]:
    sel = [r for r in rows if pick(r)]
    if not sel:
        return {"n": 0}
    ts = [r["trade"] for r in sel]
    ex = [r["excess"] for r in sel if r["excess"] is not None]
    weeks = {(t.entry_t // (7 * DAY_MS)) for t in ts}
    return {"n": len(ts), "mean_net_r": float(np.mean([t.r_net for t in ts])),
            "mean_excess_r": float(np.mean(ex)) if ex else None, "n_excess": len(ex),
            "win_rate": float(np.mean([t.r_net > 0 for t in ts])),
            "median_hold_h": float(np.median([t.exit_i - t.entry_i for t in ts])),
            "median_stop_pct": float(np.median([t.risk_pct for t in ts])),
            "weeks_with_trades": len(weeks)}


# -------------------------------------------------------------- the test --
def prereg_sha() -> str:
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def calibrate(n: int = NULLS, B: int = 2000, workers: int = 8) -> Dict[str, Any]:
    per = []
    runs = []
    for k in range(n):
        walks = C.random_walks(NULL_SEED + k)
        res = evaluate(replay({f"{c}#0": b for c, b in walks.items()}, workers), B=B)
        per.append({"BU1": res})
        runs.append({"dataset": k, "n": res["n"], "estimate": res["estimate"], "verdict": res["verdict"]})
        print(f"null {k}: n {res['n']} excess {res['estimate']:+.3f} {res['verdict']}", flush=True)
    summ = C.null_summary(per)["BU1"]
    return {"datasets": n, **summ, "passed": not summ["miscalibrated"], "bootstrap_B": B,
            "prereg_sha256": prereg_sha(), "runs": runs}


def real_run(workers: int = 8) -> Dict[str, Any]:
    cal_path = RESULTS / "null_calibration.json"
    if not cal_path.exists():
        raise RuntimeError("run --calibrate first (PREREG_band_uptrend.md)")
    cal = json.loads(cal_path.read_text())
    if not cal["passed"]:
        raise RuntimeError("the null calibration failed: amend before any real run")
    if cal["prereg_sha256"] != prereg_sha():
        raise RuntimeError("the pre-registration changed after the calibration: re-calibrate")
    bars_by, info = load_discovery()
    rows = replay(bars_by, workers)
    HO.check_discovery(np.asarray([r["trade"].entry_t for r in rows]))
    res = evaluate(rows)
    years: Dict[int, Dict[str, Any]] = {}
    for y in sorted({int(T.iso(r["trade"].entry_t)[:4]) for r in rows}):
        years[y] = {"up": describe(rows, lambda r, y=y: int(T.iso(r["trade"].entry_t)[:4]) == y
                                   and r["signal"] is not None and r["signal"] > 0),
                    "down": describe(rows, lambda r, y=y: int(T.iso(r["trade"].entry_t)[:4]) == y
                                     and r["signal"] is not None and r["signal"] < 0)}
    return {"prereg_sha256": prereg_sha(), "data": info,
            "calibration": {k: cal[k] for k in ("datasets", "fired", "mean", "se", "centred", "passed")},
            "BU1": {k: v for k, v in res.items()},
            "uptrend": describe(rows, lambda r: r["signal"] is not None and r["signal"] > 0),
            "downtrend": describe(rows, lambda r: r["signal"] is not None and r["signal"] < 0),
            "flat_signal": describe(rows, lambda r: r["signal"] == 0),
            "all": describe(rows, lambda r: True), "by_year": years}


def render(res: Dict[str, Any]) -> str:
    def f(x: Any, nd: int = 3) -> str:
        return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:+.{nd}f}"
    c, b = res["calibration"], res["BU1"]
    L_ = ["# Band longs in uptrends -- results (discovery only)", "",
          "Generated by `research/backtest/experiments/band_uptrend.py`. Pre-registration: "
          f"`PREREG_band_uptrend.md` (SHA-256 `{res['prereg_sha256'][:16]}...`). Bars after "
          "2025-11-30 were not loaded.", "",
          f"Coins used: {len(res['data']['used'])}; left out (no Binance perp): "
          f"{', '.join(res['data']['missing']) or 'none'}; too short: "
          f"{', '.join(res['data']['too_short']) or 'none'}. Tickers are Binance's; a few may be "
          "different tokens from the Hyperliquid coins of the same name.", "",
          "## Null calibration (run first)", "",
          f"{c['datasets']} random-walk archives: {c['fired']} 'edge' (pass needs <= 2); mean excess "
          f"{f(c['mean'])}R (SE {f(c['se'])}), centred: {c['centred']}. "
          f"**{'Passed' if c['passed'] else 'FAILED'}.**", "",
          "## The registered test: BU1, excess R of band longs decided in an uptrend", "",
          "| n | excess R | 95% CI | p (week) | p (two-way) | halves | absolute net R | with funding "
          "| 200d-SMA regime | without best coin | verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|",
          f"| {b['n']} | {f(b['estimate'])} | {f(b.get('ci_lo'))} to {f(b.get('ci_hi'))} "
          f"| {b['p']:.4f} | {b.get('p_2way', float('nan')):.4f} | {f(b['halves'][0])}, {f(b['halves'][1])} "
          f"| {f(b['absolute_mean_net_r'])} | {f(b['with_funding_mean_net_r'])} "
          f"| {f(b['sma_regime']['mean'])} (n {b['sma_regime']['n']}) "
          f"| {f(b['without_best_coin'])} ({b['best_coin']}) | **{b['verdict']}** |", "",
          "## Descriptive", "",
          "| trades | n | mean net R | mean excess R | win rate | median hold h | median stop % | weeks |",
          "|---|---|---|---|---|---|---|---|"]
    for k in ("uptrend", "downtrend", "flat_signal", "all"):
        d = res[k]
        if not d["n"]:
            L_.append(f"| {k} | 0 | | | | | | |")
            continue
        L_.append(f"| {k} | {d['n']} | {f(d['mean_net_r'])} | {f(d['mean_excess_r'])} "
                  f"| {d['win_rate']:.1%} | {d['median_hold_h']:.0f} | {d['median_stop_pct']:.2f} "
                  f"| {d['weeks_with_trades']} |")
    L_ += ["", "| year | up n | up net R | up excess R | down n | down net R | down excess R |",
           "|---|---|---|---|---|---|---|"]
    for y, v in res["by_year"].items():
        u, d = v["up"], v["down"]
        L_.append(f"| {y} | {u['n']} | {f(u.get('mean_net_r'))} | {f(u.get('mean_excess_r'))} "
                  f"| {d['n']} | {f(d.get('mean_net_r'))} | {f(d.get('mean_excess_r'))} |")
    return "\n".join(L_) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    a = ap.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.fetch:
        m = fetch()
        print(f"1h bars for {len(m['coins'])} coins; missing {m['missing']}; errors {len(m['errors'])}")
        return 0 if not m["errors"] else 1
    if a.calibrate:
        cal = calibrate()
        (RESULTS / "null_calibration.json").write_text(json.dumps(cal, indent=1, default=str))
        print(json.dumps({k: cal[k] for k in ("datasets", "fired", "mean", "se", "centred", "passed")},
                         indent=1))
        return 0 if cal["passed"] else 1
    res = real_run()
    (RESULTS / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (RESULTS / "report.md").write_text(render(res))
    print(render(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

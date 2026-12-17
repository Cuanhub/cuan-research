"""EXPLORATORY event study of demand-band touches -- hypothesis generation only.

Not a test. Exploration window only: bars before 2024-01-01 (2024-01 to
2025-11 was used to confirm C1/C2, ledger #45-46; the locked year is
untouched). Question: after price first touches a recent demand band from
above, does it drift up at any horizon, beyond the coin's own drift?

An event is bar i whose low reaches a band's high while bar i-1 closed
above it, for a band the live planner would see (recent, confirmed before
the touch). Per event: forward log returns over 1, 4, 12, 24 and 72 hours
from bar i's close, minus the coin's mean forward return over the same
horizon in that calendar month (drift-adjusted), and features suggested by
the literature: a round number inside the band (Osler), the band's prior
touches (Chung & Bellotti), whether a 4-hour band overlaps it, how deep the
touch went, the volume, the trend signal.

    python -m research.backtest.experiments.band_events
"""

from __future__ import annotations

import csv
import math
from typing import Any, Dict, List, Tuple

import numpy as np

from research.backtest import band
from research.backtest import common as C
from research.backtest import data as D
from research.backtest.experiments import band_anatomy as BA
from research.backtest.experiments import band_uptrend as BU
from research.levels import zones as Z

HORIZONS = (1, 4, 12, 24, 72)
OUT = BU.ROOT / "results" / "band_events"


def round_in(lo: float, hi: float) -> Tuple[bool, bool]:
    """(a round number inside [lo, hi], a very round one): round = a multiple
    of 10^(floor(log10 p) - 1), very round = a multiple of 5x that."""
    p = (lo + hi) / 2
    step = 10 ** (math.floor(math.log10(p)) - 1)
    def has(s: float) -> bool:
        return math.floor(hi / s) * s >= lo
    return has(step), has(5 * step)


def _events(key: str) -> List[Dict[str, Any]]:
    bars = C.BARS[key]
    n = len(bars)
    c = np.asarray([b["c"] for b in bars])
    logc = np.log(c)
    closes = BU.daily_closes(bars)
    v = np.asarray([b["v"] for b in bars])
    out: List[Dict[str, Any]] = []
    touched: Dict[Tuple[float, float], int] = {}
    win = band.WINDOW
    for i in range(Z.ZONE_MIN_BARS, n - 1):
        lo_abs = max(0, i - win + 1)
        hist = bars[lo_abs:i + 1]
        zs = [z for z in Z.demand_zones(hist) if (len(hist) - z.base_i) <= Z.ZONE_RECENT_BARS
              and z.bos_i < len(hist) - 1]
        if not zs:
            continue
        prev_c, low = bars[i - 1]["c"], bars[i]["l"]
        hit = [z for z in zs if prev_c > z.hi >= low]
        if not hit:
            continue
        z = max(hit, key=lambda q: q.base_i)
        ident = (round(z.lo, 10), round(z.hi, 10))
        prior = touched.get(ident, 0)
        touched[ident] = prior + 1
        h4 = D.resample(hist[-(len(hist) // 4) * 4:], 4, D.HOUR_MS) if len(hist) >= 4 * 210 else []
        z4 = Z.demand_zones(h4, min_bars=200) if h4 else []
        htf = any(q.lo <= z.hi and z.lo <= q.hi for q in z4)
        r1, r5 = round_in(z.lo, z.hi)
        sig, _ = BU.regime(closes, bars[i]["t"])
        vol = v[max(0, i - 480):i]
        row: Dict[str, Any] = {
            "coin": key.split("#")[0], "t": bars[i]["t"], "width_pct": z.width_pct,
            "age_h": len(hist) - 1 - z.base_i, "prior_touches": prior, "round": r1, "very_round": r5,
            "htf_overlap": htf, "close_inside": bool(bars[i]["c"] <= z.hi),
            "pierced_low": bool(low < z.lo), "depth_pct": (z.hi - low) / z.hi * 100,
            "vol_z": float((v[i] - vol.mean()) / vol.std()) if len(vol) > 24 and vol.std() > 0 else float("nan"),
            "signal": sig, "atr_pct": Z.atr_pct(hist)}
        for h in HORIZONS:
            row[f"r{h}"] = float(logc[i + h] - logc[i]) if i + h < n else float("nan")
        out.append(row)
    return out


def _baseline(bars_by: Dict[str, List[Dict[str, Any]]]) -> Dict[Tuple[str, int, int], float]:
    """Mean forward log return per (coin, month, horizon) over every bar."""
    acc: Dict[Tuple[str, int, int], List[float]] = {}
    for key, bars in bars_by.items():
        coin = key.split("#")[0]
        lc = np.log([b["c"] for b in bars])
        months = np.asarray([b["t"] // (30 * 86_400_000) for b in bars])
        for h in HORIZONS:
            r = lc[h:] - lc[:-h]
            for mth in np.unique(months[:-h]):
                acc.setdefault((coin, int(mth), h), []).extend(r[months[:-h] == mth].tolist())
    return {k: float(np.mean(x)) for k, x in acc.items()}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    bars_by = BA.load_explore()
    with C.pool(bars_by, workers=8) as pool:
        res = list(pool.map(_events, sorted(bars_by), chunksize=1))
    rows = [r for got in res for r in got]
    assert all(r["t"] < BA.EXPLORE_END_MS for r in rows)
    base = _baseline(bars_by)
    for r in rows:
        m = int(r["t"] // (30 * 86_400_000))
        for h in HORIZONS:
            b = base.get((r["coin"], m, h))
            r[f"x{h}"] = r[f"r{h}"] - b if b is not None and math.isfinite(r[f"r{h}"]) else float("nan")
    with (OUT / "touches_2020_2023.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} touches on {len({r['coin'] for r in rows})} coins")
    for h in HORIZONS:
        x = np.asarray([r[f"x{h}"] for r in rows])
        x = x[np.isfinite(x)]
        print(f"h {h:>2}: mean excess {x.mean() * 1e4:+.1f} bps (se {x.std() / math.sqrt(len(x)) * 1e4:.1f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

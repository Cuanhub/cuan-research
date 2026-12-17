"""EXPLORATORY anatomy of the band strategy's longs -- hypothesis generation only.

Not a test. Nothing here is evidence of an edge. It looks only at trades
closed before 2024-01-01 (the exploration window); 2024-01-01 to 2025-11-30
is kept unsliced for a pre-registered confirmation of whatever this
suggests, and the locked year stays as PREREG_band_uptrend.md restricts it.

Per trade: the planner's features, the regime, time of day, recent move and
volume, the outcome split into gross R and cost R, the excess over
same-geometry random orders, the random-walk win probability 1/(1+rr), and
the best and worst excursion (in R) during the trade and over 48 hours.

    python -m research.backtest.experiments.band_anatomy
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from research.backtest import band
from research.backtest import common as C
from research.backtest.costs import MEASURED
from research.backtest.experiments import band_uptrend as BU
from research.levels.config import MIN_RR

EXPLORE_END_MS = int(dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
OUT = BU.ROOT / "results" / "band_anatomy"
HORIZON = 48


def _row(key: str, bars: List[Dict[str, Any]], closes: Dict[int, float], t: Any) -> Dict[str, Any]:
    f = t.features
    i, e = t.entry_i, t.exit_i
    risk = t.entry_px - t.stop
    seg = bars[i + 1:e + 1] if e is not None else []
    fwd = bars[i + 1:i + 1 + HORIZON]
    d = bars[t.decided_i]
    sig, sma = BU.regime(closes, d["t"])
    v = np.asarray([b["v"] for b in bars[max(0, t.decided_i - 480):t.decided_i]])
    def back(h: int) -> float:
        j = t.decided_i - h
        return d["c"] / bars[j]["c"] - 1.0 if j >= 0 else float("nan")
    when = dt.datetime.fromtimestamp(d["t"] / 1000, dt.timezone.utc)
    return {"key": key, "coin": t.coin, "entry_t": t.entry_t, "kind": t.kind,
            "rr": t.planned_rr, "risk_pct": t.risk_pct, "atr_pct": f.get("atr_pct"),
            "stop_atr_x": f.get("stop_atr_x"), "zone_width_pct": f.get("zone_width_pct"),
            "zone_age_h": t.decided_i - f.get("zone_base_abs", t.decided_i),
            "dist_to_band_pct": (d["c"] / f["zone_hi"] - 1.0) * 100 if f.get("zone_hi") else float("nan"),
            "fill_wait_h": t.entry_i - t.decided_i,
            "signal": sig, "sma_up": sma, "hour": when.hour, "weekday": when.weekday(),
            "ret_24h": back(24), "ret_7d": back(168),
            "vol_z": float((d["v"] - v.mean()) / v.std()) if len(v) > 24 and v.std() > 0 else float("nan"),
            "outcome": t.outcome, "r_gross": t.r_gross, "cost_r": t.cost_r, "r_net": t.r_net,
            "ambiguous": t.ambiguous, "hold_h": (e - i) if e is not None else None,
            "rw_win_p": 1.0 / (1.0 + t.planned_rr) if t.planned_rr > 0 else float("nan"),
            "mfe_r": (max(b["h"] for b in seg) - t.entry_px) / risk if seg and risk > 0 else float("nan"),
            "mae_r": (t.entry_px - min(b["l"] for b in seg)) / risk if seg and risk > 0 else float("nan"),
            "mfe48_r": (max(b["h"] for b in fwd) - t.entry_px) / risk if fwd and risk > 0 else float("nan"),
            "ret48_r": (fwd[-1]["c"] - t.entry_px) / risk if len(fwd) == HORIZON and risk > 0 else float("nan")}


def _anatomy(key: str) -> List[Dict[str, Any]]:
    bars = C.BARS[key]
    closes = BU.daily_closes(bars)
    out = []
    for t in band.run(key.split("#")[0], bars, MEASURED, min_rr=MIN_RR):
        if not t.resolved:
            continue
        r = _row(key, bars, closes, t)
        m = C.same_order_control(bars, t)
        r["excess"] = None if m is None else t.r_net - m
        out.append(r)
    return out


def load_explore() -> Dict[str, List[Dict[str, Any]]]:
    bars_by, _ = BU.load_discovery()
    out = {}
    for k, b in bars_by.items():
        cut = [x for x in b if x["t"] + BU.HOUR_MS <= EXPLORE_END_MS]
        if len(cut) >= BU.MIN_SEGMENT:
            out[k] = cut
    return out


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    bars_by = load_explore()
    with C.pool(bars_by, workers=8) as pool:
        res = list(pool.map(_anatomy, sorted(bars_by), chunksize=1))
    rows = [r for got in res for r in got]
    assert all(r["entry_t"] < EXPLORE_END_MS for r in rows)
    with (OUT / "trades_2020_2023.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"trades": len(rows), "coins": len({r["coin"] for r in rows}),
                      "mean_net_r": float(np.mean([r["r_net"] for r in rows])),
                      "mean_cost_r": float(np.mean([r["cost_r"] for r in rows])),
                      "win_rate": float(np.mean([r["outcome"] == "tp" for r in rows])),
                      "rw_win_p": float(np.nanmean([r["rw_win_p"] for r in rows]))}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

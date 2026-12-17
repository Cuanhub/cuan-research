"""EXPLORATORY look at Hyperliquid vaults after the registered vault test
(idea #25, ledger #73-75) -- hypothesis generation only, decides nothing.

Discovery months only: every history is cut at 2025-12-01, the locked year is
untouched. Run after the registered verdict (results_vaults.json), on the
same panel and lists (PREREG_top_traders_history.md, Amendment 2):

- robust views of each list against all eligible vaults: the median member,
  the dollar-weighted return from the venue's own P&L, how many members rose,
  and how many lost more than half within the month;
- a split of HV2's eligible set by trailing 90-day volatility, and the top 5
  by 90-day return inside the calmest third;
- HLP (its depositors pay no profit share) and BTC over HV3's months;
- four hand-picked vaults, chosen with hindsight: months with at least
  $100k only, so tiny-balance months cannot inflate them.

    python -m research.backtest.experiments.hl_vault_explore
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Any, Dict, List, Tuple

import numpy as np

from research.backtest.experiments import hl_persistence as M
from research.program import holdout as HO
from research.smartmoney import collect as C
from research.smartmoney import history as H

OUT = M.RESULTS / "exploration_vaults.json"


def net(r: np.ndarray) -> np.ndarray:
    return r - M.SHARE * np.maximum(r, 0.0)


class Vaults:
    """The discovery panel, its selections and each history on demand (cut)."""

    def __init__(self) -> None:
        self.P = M.panels(cut=True, kinds=("vaults",))["vaults"]
        self.sels = M.selections(self.P)
        self._cache: Dict[int, M.Series] = {}

    def series(self, i: int) -> M.Series:
        if i not in self._cache:
            at = C.read_doc(H.CACHE / "vaults" / f"{self.P.addrs[i]}.json.gz")["windows"]["allTime"]
            s = M.make_series(at["av"], at["pnl"], HO.HOLDOUT_START_MS)
            assert s is not None
            self._cache[i] = s
        return self._cache[i]

    def dollars(self, i: int, k: int) -> Tuple[float, float]:
        """The venue's $ P&L over the forward month, and the value at its start."""
        s = self.series(i)
        t0, t1 = M.month_ms(self.P.months[k]), M.month_ms(M.next_month(self.P.months[k]))
        f0 = int(np.searchsorted(s.t, t0, side="left"))
        f1 = min(int(np.searchsorted(s.t, t1, side="left")), len(s.t) - 1)
        if f0 >= len(s.t) or f1 <= f0:
            return 0.0, 0.0
        return float(s.P[f1] - s.P[f0]), float(s.V[f0])

    def trailing_vol(self, i: int, k: int, days: int = 90) -> float:
        """Monthly-scaled RMS of log step returns over the trailing window, no look-ahead."""
        s = self.series(i)
        t = M.month_ms(self.P.months[k])
        i0 = int(np.searchsorted(s.t, t - days * M.DAY, side="left"))
        i1 = int(np.searchsorted(s.t, t, side="right")) - 1
        if i1 - i0 < 4:
            return float("nan")
        g = np.diff(s.G[i0:i1 + 1])
        span = (s.t[i1] - s.t[i0]) / M.DAY
        return float(np.sqrt((g ** 2).sum() * 30.0 / span)) if span > 0 else float("nan")


def robust(v: Vaults) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for h in M.HV:
        rows: List[Dict[str, float]] = []
        for k, s in M.list_months("vaults", h, v.sels):
            top, allv = s["lists"][h][:M.VAULT_N], s["lists"][f"ALL_{h}"]
            fw = v.P.cols["fw"][:, k]
            d_top = [v.dollars(int(i), k) for i in top]
            d_all = [v.dollars(int(i), k) for i in allv]
            rows.append({
                "mean_top": float(net(fw[top]).mean()), "mean_all": float(net(fw[allv]).mean()),
                "median_top": float(np.median(net(fw[top]))), "median_all": float(np.median(net(fw[allv]))),
                "usd_top": sum(x for x, _ in d_top) / max(sum(y for _, y in d_top), 1.0),
                "usd_all": sum(x for x, _ in d_all) / max(sum(y for _, y in d_all), 1.0),
                "up_top": float((fw[top] > 0).mean()), "up_all": float((fw[allv] > 0).mean()),
                "halved_top": float((fw[top] < -0.5).mean()), "halved_all": float((fw[allv] < -0.5).mean()),
            })
        out[h] = {"months": len(rows), **{key: float(np.mean([r[key] for r in rows])) for key in rows[0]}}
    return out


def volatility_split(v: Vaults) -> Dict[str, Any]:
    terc: Dict[int, List[float]] = {0: [], 1: [], 2: []}
    terc_med: Dict[int, List[float]] = {0: [], 1: [], 2: []}
    steady: List[float] = []
    calm_vol: List[float] = []
    for k, s in M.list_months("vaults", "HV2", v.sels):
        el = s["lists"]["ALL_HV2"]
        vol = np.array([v.trailing_vol(int(i), k) for i in el])
        ok = np.isfinite(vol)
        el, vol = el[ok], vol[ok]
        if len(el) < 9:
            continue
        fw = net(v.P.cols["fw"][el, k])
        g = np.digitize(vol, np.quantile(vol, [1 / 3, 2 / 3]))
        for j in range(3):
            terc[j].append(float(fw[g == j].mean()))
            terc_med[j].append(float(np.median(fw[g == j])))
        calm = el[g == 0]
        calm_vol.append(float(np.median(vol[g == 0])))
        pick = calm[np.lexsort((calm, -v.P.cols["tr90"][calm, k]))][:M.VAULT_N]
        steady.append(float(net(v.P.cols["fw"][pick, k]).mean()))
    out: Dict[str, Any] = {}
    for j, name in enumerate(("calmest_third", "middle_third", "wildest_third")):
        x = np.array(terc[j])
        out[name] = {"months": int(len(x)), "mean": float(x.mean()), "median_member": float(np.mean(terc_med[j])),
                     "months_up": float((x > 0).mean())}
    x = np.array(steady)
    out["calm_top5_by_90d"] = {"months": int(len(x)), "mean": float(x.mean()), "sd": float(x.std(ddof=1)),
                               "worst": float(x.min()), "months_up": float((x > 0).mean()),
                               "calm_vault_monthly_vol": float(np.median(calm_vol))}
    return out


def context(v: Vaults) -> Dict[str, Any]:
    hlp = C.hlp_address(C.read_doc(H.CACHE / "universe.json.gz")["vaults"])
    if hlp is None:
        raise RuntimeError("no HLP in the vault list")
    ks = [k for k, _ in M.list_months("vaults", "HV3", v.sels)]
    hl = v.P.cols["fw"][v.P.addrs.index(hlp)][np.asarray(ks, dtype=int)]
    btc = M.btc_monthly([v.P.months[k] for k in ks], HO.HOLDOUT_START_MS)
    return {"months": len(ks), "hlp_mean_gross": float(hl.mean()), "hlp_worst": float(hl.min()),
            "hlp_months_up": float((hl > 0).mean()), "btc_mean": float(np.nanmean(btc))}


def operator_four() -> Dict[str, Any]:
    info = {x["addr"]: x for x in C.read_doc(H.CACHE / "universe.json.gz")["vaults"]}
    grid = M.months(M.VAULT_FIRST, M.DISC_LAST)
    st = np.array([M.month_ms(d) for d in grid], dtype=np.int64)
    en = np.array([M.month_ms(M.next_month(d)) for d in grid], dtype=np.int64)
    out: Dict[str, Any] = {}
    for a in C.OPERATOR_VAULTS:
        meta = info.get(a, {})
        name = str(meta.get("name") or a[:10])[:28]
        created = dt.datetime.fromtimestamp(meta.get("created", 0) / 1000, dt.timezone.utc).date().isoformat()
        at = C.read_doc(H.CACHE / "vaults" / f"{a}.json.gz")["windows"]["allTime"]
        s = M.make_series(at["av"], at["pnl"], HO.HOLDOUT_START_MS)
        if s is None:
            out[name] = {"created": created, "months_100k": 0}
            continue
        m = M.monthly(s, st, en, [])
        nf = net(m["fw"][m["V"] >= 100_000])
        na = net(m["fw"][m["V"] >= M.MIN_STEP_DEN])
        out[name] = {"created": created, "months_100k": int(len(nf)),
                     "mean_100k": float(nf.mean()) if len(nf) else float("nan"),
                     "median_100k": float(np.median(nf)) if len(nf) else float("nan"),
                     "worst_100k": float(nf.min()) if len(nf) else float("nan"),
                     "compounded_100k": float(np.prod(1 + nf) - 1) if len(nf) else float("nan"),
                     "months_1k": int(len(na)), "mean_1k": float(na.mean()) if len(na) else float("nan")}
    return out


def main() -> int:
    v = Vaults()
    res = {"note": "EXPLORATION, decides nothing; discovery months only (cut 2025-12-01)",
           "robust": robust(v), "volatility_split": volatility_split(v), "context": context(v),
           "operator_four": operator_four()}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

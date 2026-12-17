"""EXPLORATORY look at the trader lists after the registered test (idea #25,
ledger #69-72): hypothesis generation only, decides nothing.

Discovery months only: every history is cut at 2025-12-01, and the locked year
is untouched. Run after the registered verdict (results_traders.json: HT1-4 not
established), on the same panel and lists (PREREG_top_traders_history.md).

The registered means (+29% to +74% a month, and +23% for the RANDOM control)
cannot be what a copier earns. This looks at the same lists in ways a single
outlier cannot move:
- the median member and the share of members that rose;
- the dollar-weighted return from the venue's own P&L: the members' summed
  P&L over their summed value at the start (and over value + half the net
  flows), with no step-return formula;
- the list mean without its best member that month;
- how often a member-month exceeds +100% and +1,000%;
- what lies behind the largest member-months: values and flows, no addresses;
- how the eligible accounts' median month moves with HYPE (the venue's token,
  airdropped 2024-11-29) and BTC.

LOSERS is shown as a copy (HT4 fades it, earning the negative).

    python -m research.backtest.experiments.hl_trader_explore
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from research.backtest.experiments import hl_persistence as M
from research.program import holdout as HO
from research.smartmoney import collect as C
from research.smartmoney import history as H

OUT = M.RESULTS / "exploration_traders.json"
HYPE_DAILY = M.ROOT / "cache" / "candles_1d" / "HYPE.json"      # the venue's daily candles, from 2024-12-05
LISTS = ("TOP_PNL", "TOP_ROI", "TOP_ALLTIME", "LOSERS", "RANDOM")
STATS = ("mean", "median", "up", "usd", "usd_flow_adj", "mean_without_best", "over_100pct", "over_1000pct")
BEFORE_HYPE = "2024-11-01"          # forward months before this one ended before the airdrop


class Accounts:
    """The discovery panel, its selections, and each history on demand (cut)."""

    def __init__(self, P: M.Panel) -> None:
        self.P = P
        self.sels = M.selections(P)
        self._cache: Dict[int, M.Series] = {}

    def series(self, i: int) -> M.Series:
        if i not in self._cache:
            at = C.read_doc(H.CACHE / "accounts" / f"{self.P.addrs[i]}.json.gz")["windows"]["allTime"]
            s = M.make_series(at["av"], at["pnl"], HO.HOLDOUT_START_MS)
            assert s is not None
            self._cache[i] = s
        return self._cache[i]

    def window(self, i: int, k: int) -> Optional[Dict[str, float]]:
        """The forward month exactly as the registered return spans it: the
        venue's $ P&L, the value at its first and last sample, the net flows and
        the lowest value inside it."""
        s = self.series(i)
        t0, t1 = M.month_ms(self.P.months[k]), M.month_ms(M.next_month(self.P.months[k]))
        n = len(s.t)
        f0 = int(np.searchsorted(s.t, t0, side="left"))
        f1 = min(int(np.searchsorted(s.t, t1, side="left")), n - 1)
        if f0 >= n or f1 <= f0:
            return None
        pnl = float(s.P[f1] - s.P[f0])
        return {"pnl": pnl, "v0": float(s.V[f0]), "v1": float(s.V[f1]),
                "flows": float(s.V[f1] - s.V[f0]) - pnl, "v_min": float(s.V[f0:f1 + 1].min()),
                "steps": float(f1 - f0), "days": float(s.t[f1] - s.t[f0]) / M.DAY}


def members(sel: Dict[str, Any], name: str) -> np.ndarray:
    return np.asarray(sel["eligible"] if name == "ELIGIBLE" else sel["lists"][name][:M.LIST_N], dtype=int)


def month_stats(acc: Accounts, idx: np.ndarray, k: int) -> Dict[str, float]:
    fw = acc.P.cols["fw"][idx, k]
    w = [x for x in (acc.window(int(i), k) for i in idx) if x is not None]
    v0 = sum(x["v0"] for x in w)
    vf = sum(max(x["v0"] + 0.5 * x["flows"], 0.0) for x in w)
    pnl = sum(x["pnl"] for x in w)
    return {"mean": float(fw.mean()), "median": float(np.median(fw)), "up": float((fw > 0).mean()),
            "usd": pnl / v0 if v0 > 0 else float("nan"),
            "usd_flow_adj": pnl / vf if vf > 0 else float("nan"),
            "mean_without_best": float(np.delete(fw, int(np.argmax(fw))).mean()) if len(fw) > 1 else float("nan"),
            "over_100pct": float((fw > 1.0).mean()), "over_1000pct": float((fw > 10.0).mean())}


def robust(acc: Accounts) -> Tuple[Dict[str, Any], Dict[str, List[Dict[str, Any]]]]:
    summary: Dict[str, Any] = {}
    monthly: Dict[str, List[Dict[str, Any]]] = {}
    for name in LISTS + ("ELIGIBLE",):
        rows = [{"month": acc.P.months[k].isoformat(), **month_stats(acc, members(sel, name), k)}
                for k, sel in acc.sels]
        monthly[name] = rows
        summary[name] = {"months": len(rows), **{s: float(np.nanmean([r[s] for r in rows])) for s in STATS}}
    return summary, monthly


def extremes(acc: Accounts, top: int = 12) -> List[Dict[str, Any]]:
    """The largest member-months across the five lists (a member in two lists counts once)."""
    cand: Dict[Tuple[int, int], Tuple[float, str]] = {}
    for k, sel in acc.sels:
        for name in LISTS:
            for i in members(sel, name):
                cand.setdefault((int(i), k), (float(acc.P.cols["fw"][i, k]), name))
    out = []
    for (i, k), (fw, name) in sorted(cand.items(), key=lambda x: -x[1][0])[:top]:
        out.append({"list": name, "month": acc.P.months[k].isoformat(), "fw": fw,
                    "v_at_selection": float(acc.P.cols["V"][i, k]), **(acc.window(i, k) or {})})
    return out


def universe_facts() -> Dict[str, float]:
    """Whether the frozen leaderboard keeps losers and dead accounts."""
    rows = C.read_doc(H.CACHE / "universe.json.gz")["accounts"]
    av = np.array([r[1] for r in rows], dtype=float)
    pnl = np.array([r[5][0] for r in rows], dtype=float)
    return {"accounts": int(len(av)), "value_below_1k_now": float((av < 1_000).mean()),
            "alltime_pnl_negative": float((pnl < 0).mean())}


def hype_monthly(grid: Sequence[date]) -> np.ndarray:
    """HYPE's calendar-month return, open of the first candle to close of the
    last; nan where the candles miss the month's first week. Cut at 2025-12-01."""
    bars = [b for b in json.loads(HYPE_DAILY.read_text()) if int(b["t"]) < HO.HOLDOUT_START_MS]
    t = np.array([int(b["t"]) for b in bars], dtype=np.int64)
    o = np.array([float(b["o"]) for b in bars])
    c = np.array([float(b["c"]) for b in bars])
    out = []
    for d in grid:
        s, e = M.month_ms(d), M.month_ms(M.next_month(d))
        i0 = int(np.searchsorted(t, s, side="left"))
        i1 = int(np.searchsorted(t, e, side="left")) - 1
        ok = i0 < len(t) and i1 > i0 and t[i0] <= s + 7 * M.DAY
        out.append(c[i1] / o[i0] - 1 if ok else np.nan)
    return np.asarray(out, dtype=float)


def hype_link(rows: List[Dict[str, Any]], btc: np.ndarray, hype: np.ndarray) -> Dict[str, Any]:
    """The eligible accounts' median month against HYPE and BTC (12 months: a
    description, not a test)."""
    med = np.array([r["median"] for r in rows])
    m = np.isfinite(hype) & np.isfinite(btc)
    A = np.column_stack([np.ones(int(m.sum())), hype[m], btc[m]])
    coef = np.linalg.lstsq(A, med[m], rcond=None)[0]
    resid = med[m] - A @ coef
    pre = np.array([r["month"] < BEFORE_HYPE for r in rows])
    return {"months": int(m.sum()), "corr_hype": float(np.corrcoef(med[m], hype[m])[0, 1]),
            "corr_btc": float(np.corrcoef(med[m], btc[m])[0, 1]),
            "fit": {"const": float(coef[0]), "hype": float(coef[1]), "btc": float(coef[2]),
                    "r2": float(1 - (resid ** 2).sum() / ((med[m] - med[m].mean()) ** 2).sum())},
            "months_before_hype": int(pre.sum()), "median_before_hype": float(med[pre].mean()),
            "btc_before_hype": float(btc[pre].mean())}


def run(P: M.Panel) -> Dict[str, Any]:
    acc = Accounts(P)
    summary, monthly = robust(acc)
    grid = [P.months[k] for k, _ in acc.sels]
    btc = M.btc_monthly(grid, HO.HOLDOUT_START_MS)
    hype = hype_monthly(grid)
    return {"note": "EXPLORATION, decides nothing; discovery months only (cut 2025-12-01); "
                    "LOSERS shown as a copy (HT4 fades it)",
            "universe": universe_facts(), "robust": summary, "by_month": monthly,
            "btc_by_month": [float(x) for x in btc], "hype_by_month": [float(x) for x in hype],
            "hype_link": hype_link(monthly["ELIGIBLE"], btc, hype), "extremes": extremes(acc)}


def main() -> int:
    res = run(M.panels(cut=True, kinds=("accounts",))["accounts"])
    OUT.write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps(res["robust"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

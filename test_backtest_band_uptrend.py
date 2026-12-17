"""Band-uptrend machinery on synthetic data only; no market claim.

Symbol mapping, archive parsing, hour-gap segments, the regime from
completed UTC days only (no look-ahead), the decision checks, and the real
run's guard.
"""

import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from research.backtest.experiments import band_uptrend as BU

H = 3_600_000
DAY = 86_400_000


class Symbols(unittest.TestCase):
    def test_plain_then_thousand_then_missing(self):
        m = BU.symbol_map(["BTC", "PEPE", "ZZZ"], ["BTCUSDT", "1000PEPEUSDT"])
        self.assertEqual(m, {"BTC": "BTCUSDT", "PEPE": "1000PEPEUSDT", "ZZZ": None})


class Parse(unittest.TestCase):
    def test_bars_and_checksum(self):
        name = "X-1h-2024-01.zip"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("X-1h-2024-01.csv", "open_time,o,h,l,c,v,ct,qv,n,tb,tq,i\n"
                       "1704067200000,1,2,0.5,1.5,10,0,0,7,0,0,0\n")
        body = buf.getvalue()
        bars = BU.parse_1h(body, hashlib.sha256(body).hexdigest(), name)
        self.assertEqual(bars, [{"t": 1704067200000, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5,
                                 "v": 10.0, "n": 7}])
        with self.assertRaises(ValueError):
            BU.parse_1h(body, "0" * 64, name)


class Segments(unittest.TestCase):
    def test_split_on_gaps_and_drop_short_runs(self):
        ts = list(range(0, 10 * H, H)) + list(range(20 * H, 23 * H, H)) + list(range(30 * H, 36 * H, H))
        bars = [{"t": t} for t in ts]
        segs = BU.segments(bars, min_len=5)
        self.assertEqual([len(s) for s in segs], [10, 6])


class Regime(unittest.TestCase):
    def _bars(self, closes_by_day):
        bars = []
        for d, c in enumerate(closes_by_day):
            for h in range(24):
                bars.append({"t": d * DAY + h * H, "c": c if h == 23 else -1.0})
        return bars

    def test_signal_from_completed_days_only(self):
        closes = list(np.linspace(100, 200, 260))
        bars = self._bars(closes)
        cl = BU.daily_closes(bars)
        d = 250
        sig, sma = BU.regime(cl, d * DAY + 10 * H)            # mid-day: last completed is d-1
        self.assertEqual(sig, 1.0)
        self.assertTrue(sma)
        closes2 = closes.copy()
        closes2[d] = 1.0                                        # today's crash is not yet known
        self.assertEqual(BU.regime(BU.daily_closes(self._bars(closes2)), d * DAY + 10 * H)[0], 1.0)
        # at the 23:00 bar's close day d is complete and counts
        self.assertEqual(BU.regime(BU.daily_closes(self._bars(closes2)), d * DAY + 23 * H)[0], -1.0)

    def test_short_history_gives_none(self):
        cl = BU.daily_closes(self._bars([100.0] * 30))
        self.assertEqual(BU.regime(cl, 29 * DAY + 23 * H), (None, None))


def _row(coin, r_net, excess, sig=1.0, sma=True, week=0):
    t = SimpleNamespace(coin=coin, r_net=r_net, entry_t=week * 7 * DAY, exit_i=10, entry_i=0,
                        risk_pct=2.0, side="long")
    return {"trade": t, "signal": sig, "sma_up": sma, "excess": excess}


class Evaluate(unittest.TestCase):
    def test_edge_needs_absolute_profit_too(self):
        rng = np.random.default_rng(0)
        rows = [_row(f"C{k % 6}", 0.3, 0.3 + rng.normal(0, 0.1), week=k // 3) for k in range(240)]
        with mock.patch.object(BU.SM, "framing_stats",
                               return_value={"n": 240, "estimate": 0.3, "p": 0.001, "p_2way": 0.002,
                                             "halves": [0.3, 0.3]}):
            self.assertEqual(BU.evaluate(rows)["verdict"], "edge")
            losing = [dict(r, trade=SimpleNamespace(**{**vars(r["trade"]), "r_net": -0.1})) for r in rows]
            res = BU.evaluate(losing)
            self.assertFalse(res["checks"]["absolute_net_positive"])
            self.assertEqual(res["verdict"], "not established")

    def test_downtrend_trades_are_not_in_the_test(self):
        rows = [_row("A", 1.0, 1.0, sig=-1 / 3), _row("A", 1.0, 1.0, sig=0.0)]
        self.assertEqual(BU.evaluate(rows, B=50)["n"], 0)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(BU, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    BU.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    BU.real_run()


if __name__ == "__main__":
    unittest.main()

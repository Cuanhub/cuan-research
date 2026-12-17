"""Intraday-momentum machinery on synthetic bars only; no market claim.

Complete-day assembly, the two signals, the last-hour trade and its cost,
daily averaging across coins, and the real run's guard.
"""

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from research.backtest.experiments import intraday_tsmom as IT

H, D = IT.H_MS, IT.DAY_MS
DAY0 = 19_000 * D


def _day(first=1.01, rest=1.0, last=1.02, base=100.0, day=DAY0):
    bars, px = [], base
    for k in range(24):
        o = px
        if k == 0:
            px = o * first
        elif k == 23:
            px = o * last
        else:
            px = o * (rest ** (1 / 22))
        bars.append({"t": day + k * H, "o": o, "h": max(o, px), "l": min(o, px), "c": px})
    return bars


class Days(unittest.TestCase):
    def test_returns_and_incomplete_days(self):
        bars = _day(first=1.01, rest=0.98, last=1.02)
        (d, r1, r23, last), = IT.days_of(bars, start_ms=0, end_ms=2**62)
        self.assertEqual(d, DAY0 // D)
        self.assertAlmostEqual(r1, math.log(1.01))
        self.assertAlmostEqual(r23, math.log(1.01 * 0.98))
        self.assertAlmostEqual(last, math.log(1.02))
        self.assertEqual(IT.days_of(bars[:23], start_ms=0, end_ms=2**62), [])

    def test_signals_and_costs(self):
        days = IT.days_of(_day(first=1.01, rest=0.98, last=1.02), start_ms=0, end_ms=2**62)
        it1 = IT.trades(days, "IT1")
        it2 = IT.trades(days, "IT2")
        self.assertAlmostEqual(list(it1.values())[0], math.log(1.02) - 8.64e-4)     # long
        self.assertAlmostEqual(list(it2.values())[0], -math.log(1.02) - 8.64e-4)    # 1.01*0.98 < 1: short
        flat = IT.days_of(_day(first=1.0, rest=1.0), start_ms=0, end_ms=2**62)
        self.assertEqual(IT.trades(flat, "IT1"), {})

    def test_daily_mean_over_coins(self):
        ds, x = IT.daily({"A": {1: 0.01, 2: 0.03}, "B": {1: 0.03}})
        self.assertEqual(ds.tolist(), [1, 2])
        self.assertAlmostEqual(x[0], 0.02)
        self.assertAlmostEqual(x[1], 0.03)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(IT, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    IT.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    IT.real_run()


if __name__ == "__main__":
    unittest.main()

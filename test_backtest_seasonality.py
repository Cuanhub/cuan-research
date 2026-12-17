"""Seasonality machinery on synthetic data only; no market claim.

Calendar labels (Monday, weekend, turn of the month), the difference of
means and its bootstrap, trades over runs of effect days with costs and
funding, the discovery window, and the real run's guard.
"""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import seasonality as SZ
from research.program import holdout as HO

DAY = 86_400_000
MON_2024_01_29 = 1706486400000


class Labels(unittest.TestCase):
    def test_calendar(self):
        times = MON_2024_01_29 + np.arange(8) * DAY          # Mon 29 Jan .. Mon 5 Feb
        lab = SZ.labels(times)
        self.assertEqual(np.where(lab["SZ1"])[0].tolist(), [0, 7])
        self.assertEqual(np.where(lab["SZ2"])[0].tolist(), [5, 6])
        # 31 Jan (last day) and 1-3 Feb
        self.assertEqual(np.where(lab["SZ3"])[0].tolist(), [2, 3, 4, 5])


class Stats(unittest.TestCase):
    def test_difference_and_bootstrap(self):
        rng = np.random.default_rng(0)
        lab = np.arange(1400) % 7 == 0
        r = rng.normal(0, 0.03, 1400) + np.where(lab, 0.02, 0.0)
        res = SZ.boot_diff(r, lab, 500, 1)
        self.assertAlmostEqual(res["diff_bps"], SZ.diff(r, lab))
        self.assertGreater(res["diff_bps"], 100)
        self.assertLess(res["p"], 0.01)

    def test_trades_over_runs(self):
        r = np.array([0.0, 0.01, 0.02, 0.0, -0.01, 0.0])
        lab = np.array([False, True, True, False, True, False])
        t = SZ.trades(r, lab, 1, 9.32)
        self.assertAlmostEqual(t[0], 1.01 * 1.02 - 1 - 2 * 9.32e-4 - 2 * 3e-4)
        self.assertAlmostEqual(t[1], -0.01 - 2 * 9.32e-4 - 3e-4)
        s = SZ.trades(r, lab, -1, 9.32)                      # shorts pay no funding
        self.assertAlmostEqual(s[1], 0.01 - 2 * 9.32e-4)


class Window(unittest.TestCase):
    def test_discovery_only(self):
        times = HO.HOLDOUT_START_MS - 50 * DAY + np.arange(100) * DAY
        r = np.zeros(100)
        with mock.patch.object(SZ, "START", SZ.T.iso(int(times[0]))):
            rows = SZ.window(times, r)
        self.assertEqual(len(rows), 50)
        self.assertTrue((times[rows] < HO.HOLDOUT_START_MS).all())


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(SZ, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    SZ.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    SZ.real_run()


if __name__ == "__main__":
    unittest.main()

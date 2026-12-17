"""Cascade-rebound machinery on synthetic data only; no market claim.

The worst-day rule, the delisting exit, an LC1 event's hedged value and
costs, LC2's drift adjustment, day grouping, no event past the discovery
end, the bootstrap, and the real run's guard.
"""

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import cascade_rebound as CR
from research.program import holdout as HO

DAY = 86_400_000


class WorstDay(unittest.TestCase):
    def test_needs_a_full_window_and_a_negative_minimum(self):
        r = np.full((10, 1), 0.01)
        r[0] = np.nan
        r[6] = -0.05
        w = CR.worst_days(r, 4)
        self.assertEqual(np.where(w[:, 0])[0].tolist(), [6])
        r2 = np.full((10, 1), 0.01)
        r2[6] = 0.001                                  # lowest, but not a fall
        self.assertFalse(CR.worst_days(r2, 4).any())


class Exits(unittest.TestCase):
    def test_delisting_exits_at_the_last_close(self):
        C = np.array([[10.0], [11.0], [np.nan], [np.nan]])
        self.assertEqual(CR.exit_close(C, 0, 0, 3), 11.0)
        self.assertEqual(CR.exit_close(np.array([[10.0], [np.nan]]), 0, 0, 1), 10.0)


def panel(days=200, coins=3, start_ms=None):
    start_ms = start_ms or (HO.HOLDOUT_START_MS - 400 * DAY)
    times = start_ms + np.arange(days, dtype=np.int64) * DAY
    C = np.full((days, coins), 100.0)
    return times, C


class LC1(unittest.TestCase):
    def test_hedged_value_and_costs(self):
        times, C = panel()
        t = 150
        C[t, 0] = 80.0                          # coin 0's worst day
        C[t + 1:, 0] = 88.0                     # +10% over the hold
        C[t + 1:, 1] = 102.0                    # the rest +2%
        mask = np.ones_like(C, dtype=bool)
        with mock.patch.object(CR, "START", CR.T.iso(int(times[0]))):
            ev = CR.lc1_events(C, mask, times, ["A", "B", "C"], hold=3, lookback=90)
        mine = [e for e in ev if e[0] == t and e[1] == "A"]
        self.assertEqual(len(mine), 1)
        g = math.log(1.10) - math.log(1 + (0.02 + 0.0) / 2)
        self.assertAlmostEqual(mine[0][2], g, places=12)
        self.assertAlmostEqual(mine[0][3], g - (4 * 9.32 + 3 * 3) / 1e4, places=12)

    def test_no_event_exits_in_the_locked_year(self):
        times, C = panel(days=400, start_ms=HO.HOLDOUT_START_MS - 200 * DAY)
        C[195:205, 0] = np.linspace(100, 50, 10)      # a fall straddling the boundary
        mask = np.ones_like(C, dtype=bool)
        with mock.patch.object(CR, "START", CR.T.iso(int(times[0]))):
            ev = CR.lc1_events(C, mask, times, ["A", "B", "C"], hold=3, lookback=90)
        self.assertTrue(ev)
        self.assertTrue(all(times[t + 3] < HO.HOLDOUT_START_MS for t, *_ in ev))


class LC2(unittest.TestCase):
    def test_drift_is_removed(self):
        times, C = panel(coins=2)
        C[:, :] = 100.0 * np.exp(0.001 * np.arange(len(C)))[:, None]   # steady drift
        C[150:, 0] *= 0.9                                              # BTC's worst day
        QV = np.ones_like(C)
        QV[:, 1] = 2.0                                                 # the basket is ETH alone
        with mock.patch.object(CR, "START", CR.T.iso(int(times[0]))):
            ev = CR.lc2_events(C, QV, times, ["BTC", "ETH"], hold=3, lookback=90, n=1)
        self.assertEqual([e[0] for e in ev], [150])
        self.assertAlmostEqual(ev[0][2], 0.0, places=12)   # ETH only drifted: no excess
        self.assertAlmostEqual(ev[0][3], -(2 * 9.32 + 3 * 3) / 1e4, places=12)


class Stats(unittest.TestCase):
    def test_by_day_groups_then_averages(self):
        days, v = CR.by_day([(5, "A", 0, 0.001), (5, "B", 0, 0.003), (9, "A", 0, -0.001)])
        self.assertEqual(days.tolist(), [5, 9])
        np.testing.assert_allclose(v, [20.0, -10.0])

    def test_bootstrap(self):
        x = np.random.default_rng(0).normal(30, 50, 300)
        self.assertLess(CR.boot_mean(x, B=500)["p"], 0.01)
        z = np.random.default_rng(1).normal(0, 50, 300)
        self.assertGreater(CR.boot_mean(z - z.mean(), B=300)["p"], 0.9)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(CR, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    CR.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    CR.real_run()


if __name__ == "__main__":
    unittest.main()

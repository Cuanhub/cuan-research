"""Regime-filter machinery on synthetic data only; no market claim.

The 200-day regime, removing only positions that fight it, the efficiency
ratio, the chop filter's expanding median and no look-ahead, and the real
run's guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import trend_regime as RG


class Direction(unittest.TestCase):
    def test_regime_and_mult(self):
        btc = np.concatenate([np.full(5, 10.0), np.full(3, 20.0), np.full(3, 1.0)])
        reg = RG.regime(btc, 5)
        self.assertEqual(reg[:4].tolist(), [0, 0, 0, 0])
        self.assertEqual(reg[4], 0.0)                        # exactly on the average
        self.assertEqual(reg[5], 1.0)
        self.assertEqual(reg[-1], -1.0)
        W = np.array([[0.2, -0.1, 0.0]] * len(btc))
        m = RG.direction_mult(W, reg)
        self.assertEqual(m[0].tolist(), [1, 1, 1])           # no regime yet
        self.assertEqual(m[5].tolist(), [1, 0, 1])           # up: the short goes
        self.assertEqual(m[-1].tolist(), [0, 1, 1])          # down: the long goes


class Chop(unittest.TestCase):
    def test_efficiency_ratio(self):
        straight = np.arange(1.0, 40.0)
        self.assertAlmostEqual(RG.efficiency(straight, 10)[-1], 1.0)
        zigzag = np.array([10.0, 11.0] * 20)
        self.assertAlmostEqual(RG.efficiency(zigzag, 10)[-1], 0.0)

    def test_filter_waits_and_does_not_look_ahead(self):
        rng = np.random.default_rng(0)
        btc = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, 400)))
        m = RG.chop_mult(btc, 30)
        self.assertTrue((m[:30 + 90] == 1.0).all())
        self.assertTrue((m[120:] == 0.0).any() and (m[120:] == 1.0).any())
        bumped = btc.copy()
        bumped[300:] *= 3.0
        np.testing.assert_array_equal(RG.chop_mult(bumped, 30)[:300], m[:300])


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(RG, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    RG.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    RG.real_run()


if __name__ == "__main__":
    unittest.main()

"""Slow-trend sleeve machinery on synthetic data only; no market claim.

The slow signal uses the 90/180/365-day look-backs, no look-ahead, the live
rule's sizing and cap, and the real run's guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import trend_slow as TS


class Signal(unittest.TestCase):
    def test_sign_follows_the_slow_lookbacks(self):
        D = 500
        up = 100 * np.exp(np.linspace(0, 1, D))            # long rise
        late_dip = up.copy()
        late_dip[-60:] = late_dip[-61] * np.exp(-np.linspace(0, 0.15, 60))   # 60-day dip
        C = np.column_stack([up, late_dip])
        W = TS.slow_targets(C, np.ones_like(C, dtype=bool))
        self.assertTrue((W[400:, 0] > 0).all())
        self.assertGreater(W[-1, 1], 0)                     # 90/180/365 all still up despite the dip
        self.assertTrue((W[:365, :] == 0).all())            # needs a full year

    def test_no_look_ahead_and_cap(self):
        rng = np.random.default_rng(0)
        C = 100 * np.exp(np.cumsum(rng.normal(0.001, 0.03, (700, 4)), axis=0))
        W = TS.slow_targets(C, np.ones_like(C, dtype=bool))
        C2 = C.copy()
        C2[500:] *= 3
        np.testing.assert_array_equal(TS.slow_targets(C2, np.ones_like(C, dtype=bool))[:500], W[:500])
        self.assertTrue((np.abs(W) <= 2 / 4 + 1e-12).all())


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(TS, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    TS.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    TS.real_run()


if __name__ == "__main__":
    unittest.main()

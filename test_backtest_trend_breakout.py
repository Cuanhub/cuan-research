"""Breakout-sleeve machinery on synthetic data only; no market claim.

Entry above the prior 55-day high, exit below the prior 20-day low (and
the mirror for shorts), no look-ahead, the live rule's sizing on the
breakout state, and the real run's guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import trend_breakout as BO


class State(unittest.TestCase):
    def test_entry_hold_exit_and_mirror(self):
        up = np.concatenate([np.full(10, 100.0), [101.0, 102.0, 103.0], [102.5, 102.0, 101.4, 101.4]])
        s = BO.breakout_state(up[:, None], entry=10, exit_=3)[:, 0]
        self.assertEqual(s[9], 0.0)                      # no channel yet... then flat price
        self.assertEqual(s[10], 1.0)                     # above the prior 10-day high
        self.assertEqual(s[13], 1.0)                     # a dip that holds the 3-day low
        self.assertEqual(s[15], 0.0)                     # below the prior 3-day low (102), above the 10-day low: flat
        dn = 200.0 - up
        sd = BO.breakout_state(dn[:, None], entry=10, exit_=3)[:, 0]
        np.testing.assert_array_equal(sd, -s)
        crash = np.concatenate([up[:15], [99.0]])
        self.assertEqual(BO.breakout_state(crash[:, None], 10, 3)[15, 0], -1.0)   # exits and reverses

    def test_no_look_ahead(self):
        rng = np.random.default_rng(0)
        C = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, (300, 3)), axis=0))
        s = BO.breakout_state(C)
        C2 = C.copy()
        C2[200:] *= 2.0
        np.testing.assert_array_equal(BO.breakout_state(C2)[:200], s[:200])


class Sizing(unittest.TestCase):
    def test_live_sizing_on_the_breakout_state(self):
        rng = np.random.default_rng(1)
        C = 100 * np.exp(np.cumsum(rng.normal(0.002, 0.03, (300, 4)), axis=0))
        W = BO.bo_targets(C, np.ones_like(C, dtype=bool))
        s = BO.breakout_state(C)
        self.assertTrue((np.sign(W) == np.where(W != 0, s, 0)).all())
        self.assertTrue((np.abs(W) <= 2 / 4 + 1e-12).all())


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(BO, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    BO.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    BO.real_run()


if __name__ == "__main__":
    unittest.main()

"""Volatility-managed trend's machinery on synthetic data only; no market claim.

The scale sees only earlier returns, waits for its history, respects its cap,
VM2 is VM1 squared below the cap, only discovery rows are scaled, Holm, and
the real run's guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import trend_volman as VM


class Scale(unittest.TestCase):
    def setUp(self):
        self.net = np.random.default_rng(0).normal(0.001, 0.02, 400)

    def test_no_look_ahead(self):
        m = VM.scale(self.net, 1)
        for p in (130, 250, 399):
            bumped = self.net.copy()
            bumped[p:] *= 5.0                       # change day p and later
            np.testing.assert_array_equal(VM.scale(bumped, 1)[:p + 1], m[:p + 1])

    def test_waits_for_history(self):
        m = VM.scale(self.net, 1)
        first = VM.WINDOW + VM.MIN_HISTORY         # s exists from WINDOW on
        self.assertTrue((m[:first] == 1.0).all())
        self.assertFalse((m[first:] == 1.0).all())

    def test_cap_and_power(self):
        calm = np.concatenate([np.random.default_rng(1).normal(0, 0.05, 200),
                               np.random.default_rng(2).normal(0, 0.001, 100)])
        self.assertEqual(VM.scale(calm, 1).max(), VM.CAP)
        m1, m2 = VM.scale(self.net, 1), VM.scale(self.net, 2)
        below = m1 ** 2 < VM.CAP
        np.testing.assert_allclose(m2[below], m1[below] ** 2)

    def test_high_volatility_shrinks(self):
        x = np.concatenate([np.random.default_rng(3).normal(0, 0.01, 200),
                            np.random.default_rng(4).normal(0, 0.05, 60)])
        self.assertLess(VM.scale(x, 1)[-1], 0.5)


class Pieces(unittest.TestCase):
    def test_only_rows_are_scaled(self):
        W = np.ones((10, 3))
        rows = np.array([4, 5, 6])
        out = VM.scaled(W, rows, np.array([0.5, 2.0, 1.0]))
        self.assertEqual(out[:, 0].tolist(), [1, 1, 1, 1, 0.5, 2.0, 1, 1, 1, 1])

    def test_holm(self):
        h = VM.holm({"a": 0.01, "b": 0.04})
        self.assertAlmostEqual(h["a"], 0.02)
        self.assertAlmostEqual(h["b"], 0.04)
        h = VM.holm({"a": 0.03, "b": 0.01})
        self.assertAlmostEqual(h["b"], 0.02)
        self.assertAlmostEqual(h["a"], 0.03)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(VM, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    VM.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    VM.real_run()


if __name__ == "__main__":
    unittest.main()

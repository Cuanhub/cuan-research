"""Cross-sectional momentum's machinery on synthetic data only; no market claim.

Sundays, quintile weights (dollar-neutral, gross 1), held between Sundays,
zeroed without a next bar, no look-ahead, per-coin contributions adding up
to the book, the Sharpe bootstrap, and the real run's guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import xs_momentum as XS
from test_backtest_trend_exits import random_bars

DAY = 86_400_000
SUN_2024_01_07 = 1704585600000


class Calendar(unittest.TestCase):
    def test_sundays(self):
        t = SUN_2024_01_07 + np.arange(14) * DAY
        self.assertEqual(np.where(XS.sundays(t))[0].tolist(), [0, 7])


class Weights(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.C = np.exp(np.cumsum(rng.normal(0, 0.03, (60, 10)), axis=0))
        self.mask = np.ones_like(self.C, dtype=bool)
        self.reb = np.zeros(60, dtype=bool)
        self.reb[[30, 37, 44]] = True

    def test_quintiles_neutral_and_held(self):
        W = XS.weights(self.C, self.mask, 7, self.reb)
        self.assertTrue((W[:30] == 0).all())
        r = self.C[30] / self.C[23] - 1
        self.assertEqual(set(np.where(W[30] > 0)[0]), set(np.argsort(r)[-2:]))
        self.assertEqual(set(np.where(W[30] < 0)[0]), set(np.argsort(r)[:2]))
        self.assertAlmostEqual(W[30].sum(), 0.0)
        self.assertAlmostEqual(np.abs(W[30]).sum(), 1.0)
        np.testing.assert_array_equal(W[31], W[30])
        np.testing.assert_array_equal(W[36], W[30])

    def test_no_next_bar_zeroes(self):
        C = self.C.copy()
        W0 = XS.weights(C, self.mask, 7, self.reb)
        j = int(np.where(W0[30] != 0)[0][0])
        C[34:, j] = np.nan
        W = XS.weights(C, self.mask, 7, self.reb)
        self.assertNotEqual(W[32, j], 0.0)
        self.assertEqual(W[33, j], 0.0)              # no bar on day 34

    def test_no_look_ahead(self):
        W = XS.weights(self.C, self.mask, 7, self.reb)
        C = self.C.copy()
        C[38:] *= np.random.default_rng(9).uniform(0.5, 2.0, C[38:].shape)
        np.testing.assert_array_equal(XS.weights(C, self.mask, 7, self.reb)[:38], W[:38])


class Contributions(unittest.TestCase):
    def test_add_up_to_the_book(self):
        o, h, lo, c, _ = random_bars(Tn=200, C=6)
        mask = np.ones_like(c, dtype=bool)
        reb = np.zeros(200, dtype=bool)
        reb[::7] = True
        W = XS.weights(c, mask, 14, reb)
        rows = np.arange(20, 198)
        whole = X.run(X.BASE, rows, o[None], h[None], lo[None], c[None], W[None])["gross"][0].sum()
        self.assertAlmostEqual(XS.coin_contrib(o, h, lo, c, W, rows).sum(), whole, places=10)


class Stats(unittest.TestCase):
    def test_bootstrap(self):
        x = np.random.default_rng(1).normal(0.003, 0.02, 1500)
        r = XS.boot_sharpe(x, B=500)
        self.assertGreater(r["sharpe"], 1.5)
        self.assertLess(r["p"], 0.01)
        z = np.random.default_rng(2).normal(0.0, 0.02, 1500)
        self.assertGreater(XS.boot_sharpe(z - z.mean(), B=300)["p"], 0.9)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(XS, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    XS.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    XS.real_run()


if __name__ == "__main__":
    unittest.main()

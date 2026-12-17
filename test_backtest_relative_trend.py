"""Relative-trend machinery on synthetic data only; no market claim.

Ratio features, pair weights and the BTC hedge, actual funding, the
offset and difference tests, the discovery cut and the guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import relative_trend as M
from research.program import holdout as HO

NAMES = ["AAA", "BTC", "BBB", "CCC"]


def panel(days=700, seed=0, start="2019-01-01"):
    rng = np.random.default_rng(seed)
    t0 = M.T.day_ms(start)
    times = t0 + M.DAY_MS * np.arange(days, dtype=np.int64)
    C = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, (days, len(NAMES))), axis=0))
    O = np.vstack([C[:1], C[:-1]])
    H, L = np.maximum(O, C) * 1.01, np.minimum(O, C) * 0.99
    QV = np.tile(np.array([3e9, 9e9, 2e9, 1e9]), (days, 1))
    return times, list(NAMES), O, H, L, C, QV


class Weights(unittest.TestCase):
    def test_ratio_signal_and_hedge(self):
        times, names, O, H, L, C, QV = panel()
        C[:, 0] = C[:, 1] * np.exp(np.linspace(0, 2, len(C)))         # AAA steadily beats BTC
        s, v, elig = M.ratio_features(C, names)
        self.assertTrue(np.isnan(v[:, 1]).all() and not elig[:, 1].any())  # BTC is never a pair
        self.assertTrue((s[200:, 0] == 1.0).all())
        W = M.rt_weights(C, QV, names, n=2)
        np.testing.assert_allclose(W[:, 1], -W[:, [0, 2, 3]].sum(axis=1))
        self.assertTrue((W[200:-1, 0] > 0).all())                     # long AAA, short BTC
        self.assertTrue((W[:, 3] == 0).all())                          # CCC is the third alt by volume: out

    def test_drop_and_fixed(self):
        times, names, O, H, L, C, QV = panel()
        W = M.rt_weights(C, QV, names, n=2, drop=("AAA",))
        self.assertTrue((W[:, 0] == 0).all() and (W[200:-1, 3] != 0).any())
        Wf = M.rt_weights(C, QV, names, fixed=["BTC", "CCC"])
        self.assertTrue((Wf[:, [0, 2]] == 0).all())
        np.testing.assert_allclose(Wf[:, 1], -Wf[:, 3])


class Funding(unittest.TestCase):
    def test_longs_pay_shorts_receive_missing_is_conservative(self):
        expo = np.array([[1.0, -1.0, 0.5, -0.5]])
        f = np.array([[0.001, 0.001, np.nan, np.nan]])
        paid, missing = M.paid_funding(expo, f)
        self.assertAlmostEqual(paid[0], 0.001 - 0.001 + 0.5 * M.MISSING_FUND_LONG)
        self.assertEqual(missing, 2)


class Book(unittest.TestCase):
    def test_a_pair_that_moves_with_btc_earns_nothing_gross(self):
        times, names, O, H, L, C, QV = panel()
        for j in (0, 2, 3):                                            # every alt = k x BTC
            C[:, j] = C[:, 1] * (j + 1)
            O[:, j], H[:, j], L[:, j] = O[:, 1] * (j + 1), H[:, 1] * (j + 1), L[:, 1] * (j + 1)
        C[:300, 0] *= np.exp(np.linspace(0, 0.5, 300))                 # a past trend, then flat ratio
        C[300:, 0] *= np.exp(0.5)
        O[:, 0], H[:, 0], L[:, 0] = C[:, 0], C[:, 0] * 1.001, C[:, 0] * 0.999
        W = M.rt_weights(C, QV, names)
        rows = np.arange(320, len(C) - 1)
        F = np.zeros_like(C)
        b = M.run_book(O, H, L, C, W, rows, F)
        self.assertLess(np.abs(b["gross"]).max(), 0.02)                # hedged: only O/H/L wiggle
        self.assertTrue((b["cost"] >= 0).all())
        self.assertEqual(b["missing_funding_days"], 0)


class Tests(unittest.TestCase):
    def test_monte_carlo_p(self):
        dist = np.linspace(-1.0, 1.0, 201)                             # mean 0
        self.assertAlmostEqual(M.mc_p(0.0, dist), 1.0)                 # at the offset: every archive is as far
        self.assertAlmostEqual(M.mc_p(5.0, dist), 1 / 202)             # beyond every archive
        self.assertAlmostEqual(M.mc_p(-0.995, dist), (1 + 2) / 202)    # two-sided: -1.0 and +1.0
        lo, hi = M.null_range(dist)
        self.assertAlmostEqual(lo, -0.95)
        self.assertAlmostEqual(hi, 0.95)

    def test_holm(self):
        self.assertEqual(M.holm({"a": 0.01, "b": 0.04}), {"a": 0.02, "b": 0.04})


class Discovery(unittest.TestCase):
    def test_the_panel_is_cut_before_the_locked_year(self):
        p = panel(days=2600, start="2019-01-01")                       # runs into 2026
        late = int(np.flatnonzero(p[0] == M.T.day_ms("2025-12-01"))[0])
        for X_ in p[2:6]:
            X_[:late, 3] = np.nan                                      # CCC lists in the locked year
        times, names = M.discovery_panel(p)[:2]
        self.assertEqual(M.T.iso(int(times[-1])), "2025-11-30")
        self.assertLess(int(times[-1]), HO.HOLDOUT_START_MS)
        self.assertEqual(names, ["AAA", "BTC", "BBB"])


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(M, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    M.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": False, "prereg_sha256": M.prereg_sha()}))
                with self.assertRaisesRegex(RuntimeError, "failed"):
                    M.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    M.real_run()


if __name__ == "__main__":
    unittest.main()

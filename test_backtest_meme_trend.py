"""H-MEME's machinery on synthetic coins only; no market claim here.

Worked by hand: eligibility (history, volatility, notional), the breakout
entry and the 25% trailing exit with their costs, the ten-slot cap and its
ranking, a delisting closed at the harsh cost, the trend rule's sign and
funding, and that pre-listing bars with no trades are dropped.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import meme_trend as M

COST = (M.TAKER_BPS + M.SLIP_BPS) / 1e4
FORCED = (M.TAKER_BPS + M.HARSH_SLIP_BPS) / 1e4
FUND = M.FUND_LONG_YEAR / 365


def wild(n, seed, vol=0.08):
    """A volatile random walk: about 150% a year."""
    rng = np.random.default_rng(seed)
    return 1.0 * np.exp(np.cumsum(rng.normal(0, vol, n)))


def elig_all(C):
    return M.Feats(np.isfinite(C), np.full_like(C, 1.5))


class Eligibility(unittest.TestCase):
    def test_history_volatility_and_notional(self):
        n = 120
        C = np.column_stack([wild(n, 1), wild(n, 2, vol=0.01), wild(n, 3)])
        V = np.column_stack([np.full(n, 5e6) / C[:, 0], np.full(n, 5e6) / C[:, 1],
                             np.full(n, 5e5) / C[:, 2]])
        F = M.features(C, V)
        self.assertFalse(F.elig[58, 0])          # 59 days of history
        self.assertTrue(F.elig[59:, 0].all())     # 60 days, ~150% vol, $5M a day
        self.assertFalse(F.elig[:, 1].any())     # too calm
        self.assertFalse(F.elig[:, 2].any())     # too thin

    def test_pre_listing_bars_without_trades_are_dropped(self):
        rows = [{"t": i, "n": 0} for i in range(3)] + [{"t": 3, "n": 5}, {"t": 4, "n": 0}]
        self.assertEqual([r["t"] for r in M.traded(rows)], [3, 4])
        self.assertEqual(M.traded([{"t": 0, "n": 0}]), [])


class Breakout(unittest.TestCase):
    def test_entry_at_a_new_high_and_exit_25_pct_off_the_peak(self):
        c = [10.0] * 30 + [11.0, 12.0, 8.9, 9.0, 9.0]
        C = np.asarray(c).reshape(-1, 1)
        r = M.run(M.MT2, C, elig_all(C))
        u = 0.10 / 11.0
        self.assertAlmostEqual(r["net"][30], u * (12 - 11) - 0.10 * COST - u * 11 * FUND, 15)
        # peak 12; 8.9 <= 9.0 -> out at the close of day 32, paying the exit
        self.assertAlmostEqual(r["net"][31], u * (8.9 - 12) - u * 12 * FUND, 15)
        self.assertAlmostEqual(r["net"][32], -u * 8.9 * COST, 15)
        self.assertEqual(r["net"][33], 0.0)

    def test_ten_slots_filled_by_the_strongest_28_day_return(self):
        n, k = 40, 12
        C = np.full((n, k), 10.0)
        for j in range(k):
            C[:29, j] = 10.0 - 0.1 * j          # older closes lower for higher j
            C[29:, j] = 10.5
        r = M.run(M.MT2, C, elig_all(C))
        self.assertEqual(int((r["contrib"] != 0).sum()), 10)
        self.assertEqual(set(np.where(r["contrib"] != 0)[0]), set(range(2, 12)))
        np.testing.assert_allclose(r["contrib"][2:], -0.10 * COST - 0.10 * FUND * (n - 30), rtol=1e-12)

    def test_a_delisted_coin_is_closed_at_the_harsh_cost(self):
        c = [10.0] * 30 + [11.0, 11.5, np.nan, np.nan]
        C = np.asarray(c, float).reshape(-1, 1)
        r = M.run(M.MT2, C, elig_all(C))
        u = 0.10 / 11.0
        self.assertAlmostEqual(r["net"][31], -u * 11.5 * FORCED, 15)
        self.assertTrue(np.isfinite(r["net"]).all())


class Trend(unittest.TestCase):
    def test_a_falling_coin_is_shorted_and_shorts_pay_no_funding(self):
        n = 80
        C = (100 * 0.99 ** np.arange(n)).reshape(-1, 1)
        r = M.run(M.MT1, C, elig_all(C))
        w = 0.40 / 1.5
        self.assertEqual(r["net"][55], 0.0)                       # 56-day return not there yet
        self.assertAlmostEqual(r["net"][56], -w * COST + w * 0.01, 12)
        self.assertGreater(r["contrib"][0], 0)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(M, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    M.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    M.real_run()


if __name__ == "__main__":
    unittest.main()

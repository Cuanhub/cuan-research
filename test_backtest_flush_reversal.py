"""Flush-reversal machinery on synthetic panels only; no market claim.

The flush rule (breadth, minimum coins), entry one hour after the flush,
the 24-hour hold and its costs, one trade at a time, the BTC instrument,
the week-clustered one-sided bootstrap, the locked-year guard, and the
real run's guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import flush_reversal as FR

H = FR.H_MS


def _panel(hours=80, coins=10):
    times = np.arange(hours, dtype=np.int64) * H + FR.TEST_START
    C = np.full((hours, coins), 100.0)
    names = ["BTC"] + [f"C{k}" for k in range(1, coins)]
    return times, names, C


class Rule(unittest.TestCase):
    def test_flush_entry_hold_costs(self):
        times, names, C = _panel()
        C[5:, :3] = 95.0                       # 3 of 10 fall 5% at hour 5: breadth 30%
        C[30:, :3] = 99.0                      # entry at close of hour 6 (95), exit at 30 (99)
        tr = FR.trades(times, names, C, int(times[0]), int(times[-1]) + H)
        self.assertEqual(len(tr), 1)
        x = tr[0]
        self.assertEqual(x["t"], int(times[5]))
        self.assertEqual(x["entry_t"], int(times[6]))
        self.assertEqual(x["exit_t"], int(times[30]))
        self.assertEqual(x["coins"], 3)
        self.assertAlmostEqual(x["gross"], 99 / 95 - 1)
        self.assertAlmostEqual(x["net"], 99 / 95 - 1 - 2 * 4.32e-4 - 3e-4)

    def test_breadth_and_minimum_coins(self):
        times, names, C = _panel()
        C[5:, :1] = 95.0                       # 1 of 10: 10% < 20%
        self.assertEqual(FR.trades(times, names, C, int(times[0]), int(times[-1]) + H), [])
        times, names, C = _panel(coins=9)
        C[5:, :5] = 95.0                       # 9 coins < 10
        self.assertEqual(FR.trades(times, names, C, int(times[0]), int(times[-1]) + H), [])

    def test_one_trade_at_a_time_and_btc_instrument(self):
        times, names, C = _panel()
        C[5:, 1:4] = 95.0
        C[10:, 4:7] = 90.0                     # second flush inside the first trade: skipped
        tr = FR.trades(times, names, C, int(times[0]), int(times[-1]) + H)
        self.assertEqual(len(tr), 1)
        C[6:, 0] = 100.0
        C[30:, 0] = 102.0                      # BTC did not drop but is the instrument
        tb = FR.trades(times, names, C, int(times[0]), int(times[-1]) + H, instrument="btc")
        self.assertAlmostEqual(tb[0]["gross"], 0.02)

    def test_trades_must_exit_inside_the_window(self):
        times, names, C = _panel(hours=40)
        C[5:, :3] = 95.0
        self.assertEqual(FR.trades(times, names, C, int(times[0]), int(times[25])), [])


class Stats(unittest.TestCase):
    def test_one_sided_bootstrap(self):
        rng = np.random.default_rng(0)
        net = rng.normal(0.01, 0.02, 200)
        res = FR.boot_one_sided(net, np.arange(200) // 2, B=2000)
        self.assertLess(res["p_one"], 0.01)
        res2 = FR.boot_one_sided(-net, np.arange(200) // 2, B=2000)
        self.assertGreater(res2["p_one"], 0.9)

    def test_null_panel_has_common_crashes(self):
        times, names, C = FR.null_panel(1, coins=40, hours=3000)
        self.assertEqual(names[0], "BTC")
        R = C[1:] / C[:-1] - 1
        self.assertGreater(np.corrcoef(R[:, 1], R[:, 2])[0, 1], 0.3)


class Guards(unittest.TestCase):
    def test_locked_year_is_never_loaded(self):
        with self.assertRaises(ValueError):
            FR.load_panel(FR.TEST_START, FR.HO.HOLDOUT_START_MS + H)

    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(FR, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    FR.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    FR.real_run()


if __name__ == "__main__":
    unittest.main()

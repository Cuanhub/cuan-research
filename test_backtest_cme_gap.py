"""CME-gap machinery on synthetic data only; no market claim.

The Chicago clock across daylight saving, window extraction, the fade's
fills, the claim's counting, the lock and the guard.
"""

import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import cme_gap as M
from research.program import holdout as HO


def utc_ms(*a):
    return int(datetime(*a, tzinfo=timezone.utc).timestamp() * 1000)


def path_bars(start_ms, prices):
    """5m bars with open = previous close, high/low 1 bp around."""
    p = np.asarray(prices, dtype=float)
    o = np.concatenate([[p[0]], p[:-1]])
    t = start_ms + M.BAR_MS * np.arange(len(p))
    return np.column_stack([t, o, np.maximum(o, p) * 1.0001, np.minimum(o, p) * 0.9999, p, np.ones(len(p))])


class Clock(unittest.TestCase):
    def test_chicago_times_and_the_lock(self):
        wk = M.weekends()
        f, fri, sun, end = wk[0]
        self.assertEqual(f, date(2020, 1, 3))
        self.assertEqual(fri, utc_ms(2020, 1, 3, 22, 0))                 # 16:00 CST
        self.assertEqual(sun, utc_ms(2020, 1, 5, 23, 0))                 # 17:00 CST
        self.assertEqual(end, utc_ms(2020, 1, 10, 22, 0))
        summer = [w for w in wk if w[0] == date(2024, 7, 5)][0]
        self.assertEqual(summer[1], utc_ms(2024, 7, 5, 21, 0))           # 16:00 CDT
        self.assertLessEqual(wk[-1][3], HO.HOLDOUT_START_MS)
        self.assertEqual(wk[-1][0], date(2025, 11, 21))
        self.assertLess(len(M.weekends(weeks=4)), len(wk))
        self.assertFalse(M.coin_live("ETH", date(2021, 2, 5)))
        self.assertTrue(M.coin_live("ETH", date(2021, 2, 12)) and M.coin_live("BTC", date(2020, 1, 3)))


class Windows(unittest.TestCase):
    def setUp(self):
        f, self.fri, self.sun, self.end = M.weekends()[0]
        n = (self.end - (self.fri - 2 * M.BAR_MS)) // M.BAR_MS
        self.t0 = self.fri - 2 * M.BAR_MS
        self.a = path_bars(self.t0, np.full(n, 100.0))

    def test_friday_close_and_complete_windows(self):
        self.assertEqual(M.friday_close(self.a, self.fri), 100.0)
        x = M.bars_between(self.a, self.sun, self.end)
        self.assertEqual(len(x), (self.end - self.sun) // M.BAR_MS)
        self.assertIsNone(M.bars_between(np.delete(self.a, 900, axis=0), self.sun, self.end))


class Fade(unittest.TestCase):
    def window(self, path):
        f, fri, sun, end = M.weekends()[0]
        n = (end - sun) // M.BAR_MS
        p = np.concatenate([path, np.full(n - len(path), path[-1])])
        return path_bars(sun, p)[:, 1:6], fri

    def test_gap_up_is_faded_to_the_friday_close(self):
        x, _ = self.window([101.0, 100.6, 100.2, 99.9])
        x[0, 0] = 101.0
        t, why = M.trade(M.BASE, "BTC", 0, 100.0, x)
        self.assertEqual((why, t.side, t.exit), ("ok", -1, "target"))
        px_in = 101.0 * (1 - 2e-4)
        pnl = (px_in - 100.0) - M.MP.TAKER * px_in - M.MP.MAKER * 100.0
        self.assertAlmostEqual(t.net_r, pnl / (101.0 * 0.01), places=9)  # stop 1% beyond the entry

    def test_stop_small_gap_and_down_gap(self):
        x, _ = self.window([101.0, 101.5, 102.1])
        x[0, 0] = 101.0
        self.assertEqual(M.trade(M.BASE, "BTC", 0, 100.0, x)[0].exit, "stop")
        x2, _ = self.window([100.2, 100.1])
        x2[0, 0] = 100.2
        self.assertEqual(M.trade(M.BASE, "BTC", 0, 100.0, x2), (None, "small gap"))
        x3, _ = self.window([99.0, 99.5, 100.2])
        x3[0, 0] = 99.0
        t, _ = M.trade(M.BASE, "BTC", 0, 100.0, x3)
        self.assertEqual((t.side, t.exit), (1, "target"))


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

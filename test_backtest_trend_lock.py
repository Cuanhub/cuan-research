"""H-LOCK's machinery, on synthetic bars only; no market claim here.

The lock stop is worked by hand: it arms only once a pass sees the trigger,
rests at half the trigger (or half the best pass, trailing), fills with the
exit study's stop fills, sits the coin out until its target changes sign, and
BASE is the exit study's BASE to the last bit. The engine must match its plain
loop on random data for every rule.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_lock as K
from test_backtest_trend_exits import bars, flat, random_bars

PASS = X.PASS_COST_BPS / 1e4
FEE = X.FEE_BPS / 1e4
SLIP = X.STOP_SLIP_BPS / 1e4


def go(rule, rows, w):
    O, H, L, C = bars(rows)
    W = np.asarray(w, float).reshape(-1, 1)
    days = np.arange(len(rows) - 1)
    res = K.run(rule, days, O[None], H[None], L[None], C[None], W[None])
    plain = K.run_plain(rule, days, O, H, L, C, W)
    np.testing.assert_allclose(res["net"][0], plain, rtol=0, atol=1e-15)
    return res


LOCK = K.HYPOTHESES["LOCK20"]
TRAIL = K.HYPOTHESES["TRAIL20"]


class Lock(unittest.TestCase):
    def test_short_locks_half_of_twenty_percent_and_sits_out(self):
        # short at 100; a pass at 78 (22% up) arms the lock at 90; it fills there
        rows = flat(100, 1) + [(100, 100, 78, 78), (78, 91, 77, 85), (85, 85, 85, 85)]
        r = go(LOCK, rows, [-0.1] * 4)
        self.assertEqual(int(r["events"]["lock_stops"][0]), 1)
        fill = 90 * (1 + SLIP)
        u = -0.001
        self.assertAlmostEqual(r["net"][0, 1], u * (fill - 78) - abs(u) * fill * FEE, 15)
        self.assertAlmostEqual(r["net"][0, 2], 0.0, 15)        # sits out, target still short

    def test_no_lock_below_the_trigger(self):
        rows = flat(100, 1) + [(100, 100, 82, 82), (82, 95, 81, 95), (95, 95, 95, 95)]
        r = go(LOCK, rows, [-0.1] * 4)
        self.assertEqual(int(r["events"]["lock_stops"][0]), 0)
        self.assertEqual(int(r["events"]["trades_reached"][0]), 0)

    def test_trailing_lock_follows_the_best_pass(self):
        # long at 100; passes at 130 then 150: the trail rests at 125 (half of 50%)
        rows = flat(100, 1) + [(100, 130, 100, 130), (130, 150, 130, 150), (150, 150, 120, 140),
                               (140, 140, 140, 140)]
        r = go(TRAIL, rows, [0.1] * 5)
        self.assertEqual(int(r["events"]["lock_stops"][0]), 1)
        fill = 125 * (1 - SLIP)
        u = 0.1 / 130                       # the band trims back to 0.1 at 130; entry stays 100
        self.assertAlmostEqual(r["net"][0, 2], u * (fill - 150) - u * fill * FEE
                               - u * 150 * X.FUND_LONG_BPS / 1e4, 15)
        # the fixed lock would have rested at 110 and not filled
        self.assertEqual(int(go(LOCK, rows, [0.1] * 5)["events"]["lock_stops"][0]), 0)

    def test_sitting_out_ends_when_the_target_turns(self):
        rows = flat(100, 1) + [(100, 100, 78, 78), (78, 91, 77, 85), (85, 85, 85, 85),
                               (85, 85, 85, 85)]
        r = go(LOCK, rows, [-0.1, -0.1, -0.1, 0.1, 0.1])
        self.assertAlmostEqual(r["net"][0, 3], -0.1 * PASS - (0.1 / 85) * 85 * X.FUND_LONG_BPS / 1e4, 15)


class Engine(unittest.TestCase):
    def test_base_is_the_exit_studys_base(self):
        o, h, lo, c, w = random_bars()
        days = np.arange(c.shape[0] - 1)
        one = (o[None], h[None], lo[None], c[None], w[None])
        np.testing.assert_allclose(K.run(K.BASE, days, *one)["net"],
                                   X.run(X.BASE, days, *one)["net"], rtol=0, atol=1e-15)

    def test_engine_matches_plain_loop_for_every_rule(self):
        fired = 0
        for seed in (3, 7):
            o, h, lo, c, w = random_bars(seed=seed)
            w = w[(np.arange(len(w)) // 40) * 40]   # hold targets 40 days, so trades run
            days = np.arange(160, c.shape[0] - 1)
            rules = [K.BASE, *K.HYPOTHESES.values(),
                     *[r for p in K.NEIGHBOURS.values() for r in p]]
            for r in rules:
                res = K.run(r, days, o[None], h[None], lo[None], c[None], w[None])
                np.testing.assert_allclose(res["net"][0], K.run_plain(r, days, o, h, lo, c, w),
                                           rtol=0, atol=1e-12)
                fired += int(res["events"]["lock_stops"][0])
        self.assertGreater(fired, 0)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(K, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    K.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    K.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": False, "prereg_sha256": K.prereg_sha()}))
                with self.assertRaisesRegex(RuntimeError, "failed"):
                    K.real_run()


if __name__ == "__main__":
    unittest.main()

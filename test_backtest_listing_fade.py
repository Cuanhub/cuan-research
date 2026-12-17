"""Listing-fade machinery on synthetic data only; no market claim.

Which contracts count as listings, an event's hedged value with funding
(a short receives positive funding), the squeeze stop, the delisting
exit, no exit in the locked year, the drift-free null, and the guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import listing_fade as LF
from research.backtest.experiments import trend_exits as X
from research.program import holdout as HO

DAY = 86_400_000
NAMES = ["BTC", "OLD", "NEW"]


def panel(days=120, start_ms=None, listed=40):
    start_ms = start_ms or (HO.HOLDOUT_START_MS - 400 * DAY)
    times = start_ms + np.arange(days, dtype=np.int64) * DAY
    C = np.full((days, 3), 100.0)
    C[:listed, 2] = np.nan                       # NEW lists on day `listed`
    O, H = C.copy(), C.copy()
    F = np.zeros_like(C)
    return times, O, H, C, F


class Listings(unittest.TestCase):
    def test_only_contracts_first_seen_after_the_start(self):
        times, _, _, C, _ = panel()
        with mock.patch.object(LF, "FIRST_LISTING", LF.T.iso(int(times[1]))):
            self.assertEqual(LF.listings(times, C, NAMES), [2])


class Event(unittest.TestCase):
    def test_value_with_funding_and_costs(self):
        times, O, H, C, F = panel()
        e = 41
        C[e + 1:, 2] = 80.0                      # NEW falls 20%
        C[e + 1:, 0] = 110.0                     # BTC rises 10%
        F[e + 1:e + 31, 2] = 0.001               # longs pay the short 10 bps a day
        F[e + 1:e + 31, 0] = 0.0001              # the BTC long pays 1 bp a day
        g, n = LF.event(O, H, C, F, 2, 0, e, 30, stop=False, cost_bps=9.32)
        self.assertAlmostEqual(g, 0.10 + 0.20 + 0.03 - 0.003, places=12)
        self.assertAlmostEqual(n, g - 4 * 9.32 / 1e4, places=12)

    def test_squeeze_stop(self):
        times, O, H, C, F = panel()
        e = 41
        H[e + 3, 2] = 160.0                      # reaches 1.5x entry on day e+3
        O[e + 3, 2] = 120.0
        C[e + 3:, 0] = 105.0
        g, _ = LF.event(O, H, C, F, 2, 0, e, 30, stop=True, cost_bps=9.32)
        self.assertAlmostEqual(g, 0.05 - (150.0 * 1.0025 / 100.0 - 1), places=12)
        O[e + 3, 2] = 170.0                      # gaps through the stop: fills at the open
        g2, _ = LF.event(O, H, C, F, 2, 0, e, 30, stop=True, cost_bps=9.32)
        self.assertAlmostEqual(g2, 0.05 - (170.0 * 1.0025 / 100.0 - 1), places=12)

    def test_delisting_exits_at_the_last_close(self):
        times, O, H, C, F = panel()
        e = 41
        C[e + 1:e + 5, 2] = 50.0
        C[e + 5:, 2] = np.nan                    # delisted after day e+4
        g, _ = LF.event(O, H, C, F, 2, 0, e, 30, stop=False, cost_bps=9.32)
        self.assertAlmostEqual(g, 0.0 + 0.5, places=12)


class Window(unittest.TestCase):
    def test_no_exit_in_the_locked_year(self):
        times, O, H, C, F = panel(days=500, start_ms=HO.HOLDOUT_START_MS - 100 * DAY, listed=80)
        with mock.patch.object(LF, "FIRST_LISTING", LF.T.iso(int(times[1]))):
            self.assertEqual(LF.events(O, H, C, F, times, NAMES), [])      # exit day 111: locked
            ev = LF.events(O, H, C, F, times, NAMES, hold=14)              # exit day 95: discovery
        self.assertEqual([e[0] for e in ev], [81])
        self.assertTrue(all(times[e + 14] < HO.HOLDOUT_START_MS for e, *_ in ev))


class Null(unittest.TestCase):
    def test_drift_free_null_has_no_drift(self):
        rng = np.random.default_rng(0)
        C = 100 * np.exp(np.cumsum(rng.normal(-0.01, 0.02, (3000, 2)), axis=0))
        _, _, _, Cn = X.null_ohlc(C, C, C, C, np.random.default_rng(1), drift=False)
        r = np.diff(np.log(Cn), axis=0)
        self.assertLess(abs(r.mean()), 0.002)
        _, _, _, Cd = X.null_ohlc(C, C, C, C, np.random.default_rng(1))
        self.assertLess(np.diff(np.log(Cd), axis=0).mean(), -0.008)   # the default keeps it


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(LF, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    LF.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    LF.real_run()


if __name__ == "__main__":
    unittest.main()


class Exam(unittest.TestCase):
    """The exam path, on synthetic data: only locked-year exits, both
    conditions, and the placebo spread."""

    def make(self):
        days = 900
        times = HO.HOLDOUT_START_MS - 500 * DAY + np.arange(days, dtype=np.int64) * DAY
        names = ["BTC", "OLD", "NEW1", "NEW2"]
        C = np.full((days, 4), 100.0)
        C[:, 0] = 100.0 * np.exp(np.arange(days) * 0.0005)
        C[:, 1] = 100.0 * np.exp(np.arange(days) * 0.0005)     # established: tracks BTC
        C[:300, 2] = np.nan                                     # NEW1 exits in discovery
        C[:540, 3] = np.nan                                     # NEW2 exits in the locked year
        for j, f in ((2, 300), (3, 540)):
            C[f:, j] = 100.0 * np.exp(-0.01 * np.arange(days - f))   # both fade 1% a day
        O, H = C.copy(), C.copy()
        QV = np.ones_like(C)
        F = np.zeros_like(C)
        return times, names, O, H, C, F, QV

    def test_window_and_conditions(self):
        times, names, O, H, C, F, QV = self.make()
        with mock.patch.object(LF, "FIRST_LISTING", LF.T.iso(int(times[1]))):
            disc = LF.events(O, H, C, F, times, names, stop=True)
            exam = LF.events(O, H, C, F, times, names, stop=True, exam=True)
            res = LF.exam_result(O, H, C, F, QV, times, names, B=200)
        self.assertEqual([e[1] for e in disc], ["NEW1"])
        self.assertEqual([e[1] for e in exam], ["NEW2"])
        self.assertTrue(all(HO.HOLDOUT_START_MS <= times[e[0] + 30] < HO.HOLDOUT_END_MS for e in exam))
        self.assertGreater(res["placebo"]["mean_spread_bps"], 0)   # fades vs an established coin that does not
        self.assertTrue(res["condition_2_listing_specific_spread_positive"])
        self.assertFalse(res["condition_1_mean_positive_p_below_0.05"])  # one event day: no significance
        self.assertEqual(res["verdict"], "failed")

    def test_sitting_is_recorded_once(self):
        with tempfile.TemporaryDirectory() as d:
            exams = Path(d) / "exams.json"
            HO.final_exam("X", "0" * 64, exams=exams)
            with self.assertRaises(HO.Locked):
                HO.final_exam("X", "0" * 64, exams=exams)

"""Pre-FOMC drift machinery on synthetic data only; no market claim.

The event calendar, windows across daylight saving, costs, the ordinary
pool, the Monte Carlo test, the decision and the guard.
"""

import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import fomc_drift as M
from research.program import holdout as HO


def utc_ms(*a):
    return int(datetime(*a, tzinfo=timezone.utc).timestamp() * 1000)


class Calendar(unittest.TestCase):
    def test_events_are_scheduled_and_split_at_the_lock(self):
        self.assertEqual(len(M.EVENTS), 46)
        self.assertEqual(len(set(M.EVENTS)), 46)
        self.assertTrue(all(M.FIRST_DAY <= e <= M.LAST_DAY for e in M.EVENTS))
        lock0 = datetime.fromtimestamp(HO.HOLDOUT_START_MS / 1000, timezone.utc).date()
        self.assertTrue(all(e >= lock0 for e in M.LOCKED_EVENTS))
        self.assertFalse(set(M.EVENTS) & set(M.OFF_CALENDAR))
        self.assertTrue(all(e.weekday() in (2, 3) for e in M.EVENTS))      # Wednesdays, two Thursdays

    def test_costs(self):
        self.assertAlmostEqual(M.cost_bps("24h"), 15.64)
        self.assertAlmostEqual(M.cost_bps("24h", harsh=True), 19.64)
        self.assertAlmostEqual(M.cost_bps("12h"), 14.14)
        self.assertAlmostEqual(M.cost_bps("48h"), 18.64)


class Windows(unittest.TestCase):
    def test_new_york_clock_across_daylight_saving(self):
        self.assertEqual(M.window_bounds(date(2024, 1, 31), "24h"),
                         (utc_ms(2024, 1, 30, 19, 0), utc_ms(2024, 1, 31, 18, 55)))
        self.assertEqual(M.window_bounds(date(2024, 7, 31), "24h"),
                         (utc_ms(2024, 7, 30, 18, 0), utc_ms(2024, 7, 31, 17, 55)))
        self.assertEqual(M.window_bounds(date(2024, 7, 31), "12h")[0], utc_ms(2024, 7, 31, 6, 0))
        self.assertEqual(M.window_bounds(date(2024, 7, 31), "48h")[0], utc_ms(2024, 7, 29, 18, 0))
        self.assertEqual(M.window_bounds(date(2024, 7, 31), "post"),
                         (utc_ms(2024, 7, 31, 18, 0), utc_ms(2024, 8, 1, 17, 55)))

    def test_return_needs_every_bar(self):
        t = utc_ms(2024, 7, 30, 0, 0) + M.BAR_MS * np.arange(600)
        px = 100 + np.arange(600) * 0.01
        a = np.column_stack([t, px, px + 0.5, px - 0.5, px + 0.005, np.ones(600)])
        s, e = utc_ms(2024, 7, 30, 1, 0), utc_ms(2024, 7, 30, 20, 0)
        i, j = 12, 12 + (e - s) // M.BAR_MS
        self.assertAlmostEqual(M.window_return(a, s, e), a[j, 4] / a[i, 1] - 1)
        self.assertTrue(np.isnan(M.window_return(np.delete(a, 100, axis=0), s, e)))
        self.assertTrue(np.isnan(M.window_return(a, s, utc_ms(2024, 8, 5, 0, 0))))


class Pool(unittest.TestCase):
    def test_ordinary_days_exclude_events_next_days_and_extras(self):
        days = M.days_between(date(2020, 1, 25), date(2020, 3, 20))
        mask = dict(zip(days, M.ordinary_days(days, [date(2020, 1, 29)], exclude=[date(2020, 2, 5)])))
        for d in (date(2020, 1, 29), date(2020, 1, 30), date(2020, 2, 5), date(2020, 2, 6),
                  date(2020, 3, 3), date(2020, 3, 15), date(2020, 3, 18)):
            self.assertFalse(mask[d], d)
        self.assertTrue(mask[date(2020, 2, 12)])

    def test_event_net_averages_complete_coins(self):
        r = {"BTC": np.array([0.01, np.nan, np.nan]), "ETH": np.array([0.03, 0.02, np.nan])}
        n = M.event_net(r, np.arange(3), "24h")
        np.testing.assert_allclose(n[:2], [0.02 - 15.64e-4, 0.02 - 15.64e-4])
        self.assertTrue(np.isnan(n[2]))


class Test(unittest.TestCase):
    def tables(self, event_ret):
        days = M.days_between()
        rng = np.random.default_rng(3)
        base = {w: {c: rng.normal(0.0, 0.03, len(days)) for c in M.COINS} for w in ("24h", "12h", "48h")}
        pos = {d: k for k, d in enumerate(days)}
        for w in base:
            for c in M.COINS:
                for e in M.EVENTS:
                    base[w][c][pos[e]] = event_ret + rng.normal(0, 0.002)
        return base, days

    def test_mc_p(self):
        draws = np.linspace(-1, 1, 101)
        self.assertAlmostEqual(M.mc_p(0.0, draws), 1.0)
        self.assertAlmostEqual(M.mc_p(5.0, draws), 1 / 102)

    def test_edge_and_drifts_down(self):
        t, days = self.tables(+0.03)
        dec = M.decide(t, days, M.EVENTS, B_=500, seed=1)
        self.assertEqual(dec["verdict"], "edge")
        self.assertEqual(dec["events"], 46)
        self.assertGreater(dec["mean_net_bps"], 250)
        t, days = self.tables(-0.03)
        self.assertEqual(M.decide(t, days, M.EVENTS, B_=500, seed=1)["verdict"], "drifts down")

    def test_ordinary_draws_ignore_excluded_days(self):
        t, days = self.tables(+0.5)                                      # huge event returns
        pseudo = [e + timedelta(days=7) for e in M.EVENTS]
        dec = M.decide(t, days, pseudo, B_=500, seed=1, exclude=M.EVENTS)
        self.assertLess(abs(dec["ordinary_mean_bps"]), 100)              # the real events never leak in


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

"""Market Profile machinery on synthetic data only; no market claim.

The value area, both triggers, fills and costs, the claims' counting, the
session clocks, the locked-year cut, the decision and the guard.
"""

import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import market_profile as M
from research.program import holdout as HO


def bars(rows):
    """[n x 5] o, h, l, c, v from (o, h, l, c) rows, volume 1."""
    return np.asarray([[*r, 1.0] for r in rows], dtype=float)


def session(n, rows):
    """An n-bar session: the given rows, then flat bars at the last close."""
    x = bars(rows)
    last = x[-1, 3]
    pad = np.tile([last, last, last, last, 1.0], (n - len(x), 1))
    return np.vstack([x, pad])


class ValueArea(unittest.TestCase):
    def three_bins(self, vols):
        # step = 2e-4 x 5000.5 = 1.0001; low 5000.3; bins 0, 1, 2 hold one bar each
        x = np.asarray([[5002.5, 5002.6, 5002.4, 5002.5, vols[2]],
                        [5001.5, 5001.6, 5001.4, 5001.5, vols[1]],
                        [5000.5, 5000.7, 5000.3, 5000.5, vols[0]]])
        return M.value_area(x)

    def test_grows_toward_the_heavier_side(self):
        val, vah = self.three_bins([1.0, 5.0, 2.0])         # POC bin 1; 5 < 5.6 -> add bin 2
        step = 2e-4 * 5000.5
        self.assertAlmostEqual(val, 5000.3 + step, places=9)
        self.assertAlmostEqual(vah, 5000.3 + 3 * step, places=9)

    def test_tie_adds_both_sides_and_poc_alone_can_suffice(self):
        val, vah = self.three_bins([2.0, 5.0, 2.0])
        step = 2e-4 * 5000.5
        self.assertAlmostEqual(val, 5000.3, places=9)
        self.assertAlmostEqual(vah, 5000.3 + 3 * step, places=9)
        val, vah = self.three_bins([1.0, 9.0, 1.0])         # 9 of 11 = 82% in the POC
        self.assertAlmostEqual(vah - val, step, places=9)

    def test_volume_concentration_sets_value(self):
        rows = [[103.5, 104.0, 103.0, 103.5, 1.0], [97.5, 98.0, 97.0, 97.5, 1.0]]
        rows += [[100.5, 101.0, 100.0, 100.5, 10.0]] * 8
        val, vah = M.value_area(np.asarray(rows))
        self.assertGreaterEqual(val, 99.99)
        self.assertLessEqual(vah, 101.03)
        self.assertGreater(vah - val, 0.5)

    def test_no_volume_no_value_area(self):
        x = bars([[100, 101, 99, 100]])
        x[:, 4] = 0.0
        self.assertIsNone(M.value_area(x))


class VATrigger(unittest.TestCase):
    VA = (99.0, 101.0)

    def test_one_close_inside_triggers(self):
        x = session(78, [[102, 102.5, 101.5, 102], [102, 102.2, 101.6, 101.8],
                         [101.8, 102.0, 101.2, 101.4], [101.4, 101.5, 100.2, 100.5]])
        self.assertEqual(M.va_trigger(x, self.VA, "5m"), (-1, 3, 99.0, "ok"))

    def test_value_filled_before_or_in_the_trigger_bar(self):
        x = session(78, [[102, 102.5, 98.9, 101.5], [101.5, 101.6, 100.2, 100.5]])
        self.assertEqual(M.va_trigger(x, self.VA, "5m")[1:], (-1, 99.0, "filled first"))
        x = session(78, [[102, 102.5, 101.5, 102], [102, 102.0, 98.9, 100.5]])
        self.assertEqual(M.va_trigger(x, self.VA, "5m")[1:], (-1, 99.0, "filled first"))

    def test_opened_inside_below_and_late(self):
        self.assertEqual(M.va_trigger(session(78, [[100, 100.5, 99.5, 100]]), self.VA, "5m")[3],
                         "opened inside")
        x = session(78, [[98, 98.5, 97.5, 98], [98, 99.6, 97.9, 99.5]])
        self.assertEqual(M.va_trigger(x, self.VA, "5m"), (1, 1, 101.0, "ok"))
        late = np.vstack([session(66, [[102, 102.5, 101.5, 102]]),
                          session(12, [[102, 102, 100.2, 100.5]])])
        self.assertEqual(M.va_trigger(late, self.VA, "5m")[3], "no trigger")   # j = 66: entry 67 > 66

    def test_dalton_needs_two_half_hour_closes(self):
        rows = [[102, 102.2, 101.8, 102]] * 5 + [[102, 102, 100.4, 100.5]]   # bar 5 closes inside
        rows += [[100.5, 101.9, 100.4, 101.8]] * 5 + [[101.8, 101.9, 101.5, 101.6]]  # bar 11 outside
        rows += [[101.6, 101.7, 100.4, 100.6]] * 6                           # bar 17 inside
        rows += [[100.6, 100.8, 100.4, 100.6]] * 6                           # bar 23 inside
        x = session(78, rows)
        self.assertEqual(M.va_trigger(x, self.VA, "30m"), (-1, 23, 99.0, "ok"))
        self.assertEqual(M.va_trigger(x, self.VA, "5m")[1], 5)


class Fills(unittest.TestCase):
    VA = (99.0, 101.0)
    RULE = M.HYPOTHESES["VA-NY"]

    def test_va_target_trade_by_hand(self):
        x = session(78, [[102, 102.5, 101.5, 102], [102, 102.2, 101.6, 101.8],
                         [101.8, 102.0, 101.2, 101.4], [101.4, 101.5, 100.2, 100.5],
                         [100.5, 100.6, 99.5, 99.8], [99.8, 99.9, 98.9, 99.2]])
        t, why = M.va_trade(self.RULE, "BTC", x, self.VA, 7)
        self.assertEqual((why, t.exit, t.side, t.day), ("ok", "target", -1, 7))
        px_in = 100.5 * (1 - 2e-4)
        pnl = (px_in - 99.0) - M.TAKER * px_in - M.MAKER * 99.0
        self.assertAlmostEqual(t.net_r, pnl / 2.0, places=12)        # stop 102.5, entry 100.5
        self.assertAlmostEqual(t.gross_r, 0.75, places=12)

    def test_target_needs_a_basis_point_through_and_stop_wins_a_tie(self):
        base = [[102, 102.5, 101.5, 102], [101.4, 101.5, 100.2, 100.5]]
        x = session(78, base + [[100.5, 100.6, 99.0, 99.5]])           # touches 99, not through
        self.assertEqual(M.va_trade(self.RULE, "BTC", x, self.VA, 0)[0].exit, "time")
        x = session(78, base + [[100.5, 102.6, 98.0, 99.5]])           # stop and target, one bar
        t, _ = M.va_trade(self.RULE, "BTC", x, self.VA, 0)
        self.assertEqual(t.exit, "stop")
        px_in, px_out = 100.5 * (1 - 2e-4), 102.5 * (1 + 2e-4)
        self.assertAlmostEqual(t.net_r, ((px_in - px_out) - M.TAKER * (px_in + px_out)) / 2.0, places=12)

    def test_edge_stop_and_small_risk(self):
        edge = M.NEIGHBOURS["VA-NY"][1]
        x = session(78, [[102, 102.5, 101.5, 102], [101.4, 101.5, 100.2, 100.5],
                         [100.5, 101.6, 100.4, 101.0]])
        t, _ = M.va_trade(edge, "BTC", x, self.VA, 0)
        self.assertEqual(t.exit, "stop")                               # 101.5 = 101 + 0.25 x 2
        self.assertAlmostEqual(t.gross_r, -1.0, places=12)
        x = session(78, [[101.06, 101.08, 101.0, 101.05], [101.05, 101.05, 100.99, 100.995]])
        self.assertEqual(M.va_trade(self.RULE, "BTC", x, (100.0, 101.0), 0), (None, "small risk"))


class IB(unittest.TestCase):
    RULE = M.HYPOTHESES["IB-NY"]

    def ib(self, rest):
        first = [[100, 101, 99, 100]] + [[100, 100.5, 99.5, 100]] * 11   # IBH 101, IBL 99
        return session(78, first + rest)

    def test_fade_by_hand_and_entry_bar_target_not_credited(self):
        x = self.ib([[100.8, 101.05, 99.9, 100.5], [100.5, 100.6, 100.2, 100.4],
                     [100.4, 100.5, 99.98, 100.1]])
        t, why = M.ib_trade(self.RULE, "BTC", x, 3)
        self.assertEqual((why, t.side, t.exit), ("ok", -1, "target"))
        pnl = (101.0 - 100.0) - M.MAKER * (101.0 + 100.0)
        self.assertAlmostEqual(t.net_r, pnl / 1.0, places=12)          # stop 102, risk 1
        self.assertEqual(M.ib_test(x), (-1, 12, "ok"))

    def test_stop_on_the_entry_bar_both_sides_and_harsh_fill(self):
        x = self.ib([[100.8, 102.1, 100.5, 101.5]])
        t, _ = M.ib_trade(self.RULE, "BTC", x, 0)
        self.assertEqual(t.exit, "stop")
        self.assertAlmostEqual(t.gross_r, -1.0, places=12)
        self.assertEqual(M.ib_trade(self.RULE, "BTC", self.ib([[100, 101.2, 98.8, 100]]), 0),
                         (None, "both sides"))
        x = self.ib([[100.8, 101.03, 100.5, 100.6]])                   # 3 bps through
        self.assertEqual(M.ib_trade(M.harsh(self.RULE), "BTC", x, 0), (None, "unfilled"))
        self.assertEqual(M.ib_trade(self.RULE, "BTC", x, 0)[1], "ok")

    def test_long_side_and_untested(self):
        x = self.ib([[99.5, 99.6, 98.9, 99.2]])
        self.assertEqual(M.ib_test(x)[:2], (1, 12))
        self.assertEqual(M.ib_test(self.ib([]))[2], "untested")


class Claims(unittest.TestCase):
    def clock(self, days_x, vas):
        days = [(date(2021, 1, 1 + k), 0) for k in range(len(days_x))]
        S_ = np.asarray(days_x)
        return M.Clock("NY", days, {"BTC": S_}, {"BTC": np.ones(len(days_x), dtype=bool)}, {"BTC": vas})

    def test_fill_and_rejection_counting(self):
        fills = session(78, [[102, 102.5, 101.5, 102], [101.4, 101.5, 100.2, 100.5],
                             [100.5, 100.6, 98.9, 99.2]])
        stays = session(78, [[102, 102.5, 101.5, 102], [101.4, 101.5, 100.2, 100.5]])
        ck = self.clock([fills, stays], [None, (99.0, 101.0)])
        d, hit = M.va_fill_events(ck, "5m")
        self.assertEqual((d.tolist(), hit.tolist()), ([1], [False]))          # day 0 has no prior VA
        ck = self.clock([fills, fills], [(99.0, 101.0), (99.0, 101.0)])
        self.assertEqual(M.va_fill_events(ck, "5m")[1].tolist(), [True, True])

    def test_ib_outcomes_by_extension_size(self):
        first = [[100, 101, 99, 100]] + [[100, 100.5, 99.5, 100]] * 11
        # test at bar 12 reaching 101.6 (0.3 x IBR beyond), then back to the midpoint
        x = session(78, first + [[100.8, 101.6, 100.5, 101.0], [101.0, 101.1, 99.9, 100.2]])
        _, o = M.ib_events(self.clock([x], [None]))
        self.assertEqual(o.tolist(), [[-1, 1, 1]])                            # k 0.25 extended first

    def test_rate_and_ci(self):
        r = M.rate(np.asarray([0, 0, 1, 2]), np.asarray([True, False, True, True]), 3, B=200)
        self.assertAlmostEqual(r["rate"], 0.75)
        self.assertTrue(0.0 <= r["ci"][0] <= r["ci"][1] <= 1.0)


class Clocks(unittest.TestCase):
    def test_new_york_open_follows_daylight_saving(self):
        ny = dict(M.session_starts("NY", date(2024, 1, 1), date(2024, 7, 2)))
        self.assertEqual(ny[date(2024, 1, 2)], int(datetime(2024, 1, 2, 14, 30, tzinfo=timezone.utc).timestamp() * 1000))
        self.assertEqual(ny[date(2024, 7, 1)], int(datetime(2024, 7, 1, 13, 30, tzinfo=timezone.utc).timestamp() * 1000))
        self.assertNotIn(date(2024, 1, 6), ny)                                 # Saturday
        self.assertEqual(len(M.session_starts("UTC", date(2024, 1, 1), date(2024, 1, 31))), 31)

    def test_missing_bar_drops_the_session(self):
        t0 = int(datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
        t = t0 + M.BAR_MS * np.arange(600)
        a = np.column_stack([t, np.full((600, 4), 100.0), np.ones(600)])
        a = np.delete(a, 300, axis=0)                                          # 2024-01-02 01:00
        S_ = M.sessions(a, M.session_starts("UTC", date(2024, 1, 1), date(2024, 1, 2)), 288)
        self.assertTrue(np.isfinite(S_[0]).all())
        self.assertTrue(np.isnan(S_[1]).all())

    def test_locked_year_refused(self):
        a = np.asarray([[HO.HOLDOUT_START_MS - M.BAR_MS, 1, 1, 1, 1, 1], [HO.HOLDOUT_START_MS, 1, 1, 1, 1, 1]])
        self.assertEqual(len(M.cut({"BTC": a})["BTC"]), 1)
        with self.assertRaises(HO.Locked):
            M.build({}, "UTC", date(2025, 11, 29), date(2025, 12, 1))
        M.build({}, "UTC", date(2025, 11, 29), date(2025, 11, 30))            # the last discovery day


class Decide(unittest.TestCase):
    def books(self, sign):
        days_by = {c: M.session_starts(c) for c in M.CLOCKS}
        rng = np.random.default_rng(0)
        out = {}
        for r in M.all_rules():
            n = len(days_by[r.clock])
            out[r.name] = {"trades": {c: [M.Trade(k, c, 1, sign * (0.3 + rng.normal(0, 0.2)), 0.0, 0.0, "time")
                                          for k in range(0, n, 3)] for c in M.COINS[:6]},
                           "skips": {}}
        return out, days_by

    def test_edge_and_loses(self):
        with mock.patch.object(M, "BOOT_B", 300):
            books, days_by = self.books(+1)
            dec = M.decide(books, days_by, 1)
            self.assertEqual({v["verdict"] for v in dec.values()}, {"edge"})
            books, days_by = self.books(-1)
            dec = M.decide(books, days_by, 1)
            self.assertEqual({v["verdict"] for v in dec.values()}, {"loses"})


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

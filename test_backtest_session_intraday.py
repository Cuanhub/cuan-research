"""H-SESSION's machinery on synthetic bars only; no market claim here.

Each fill is worked by hand: the ORB range, signal on a close, entry at the
next open, stop at the middle, 2R target with trade-through, a bar reaching
both taken as the stop, the time exit, no entry after 15:00, the VWAP trend,
pullback and continuation, the archive's checksum refusal, session alignment
across daylight saving, and that the null keeps every bar's size.
"""

import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import session_intraday as SI

TK, MK = SI.TAKER, SI.MAKER


def session(rows):
    """rows of (o, h, l, c), padded with flat bars at the last close to NBARS."""
    x = np.full((SI.NBARS, 5), np.nan)
    last = rows[-1][3]
    allr = list(rows) + [(last, last, last, last)] * (SI.NBARS - len(rows))
    x[:, :4] = np.asarray(allr, float)
    x[:, 4] = 1.0
    return x


RANGE = [(100, 101, 99, 100)] * 3            # range 99..101, middle 100


class Orb(unittest.TestCase):
    def test_long_breakout_hits_its_2r_target(self):
        x = session(RANGE + [(100, 101.5, 100, 101.2), (101.2, 101.3, 101.1, 101.2),
                             (101.2, 103.7, 101.2, 103.5)])
        tr, sk = SI.orb(SI.ORB, "BTC", x, 0)
        s = 2e-4
        px_in = 101.2 * (1 + s)
        target = 101.2 + 2 * 1.2
        pnl = target - px_in - TK * px_in - MK * target
        self.assertEqual((tr.side, tr.entry_bar, tr.exit), (1, 4, "target"))
        self.assertAlmostEqual(tr.net_r, pnl / 1.2, 12)
        self.assertFalse(sk)

    def test_short_stops_at_the_middle(self):
        x = session(RANGE + [(100, 100, 98.5, 98.8), (98.8, 98.9, 98.7, 98.8),
                             (98.8, 100.5, 98.8, 100.2)])
        tr, _ = SI.orb(SI.ORB, "SOL", x, 0)
        s = 5e-4
        px_in = 98.8 * (1 - s)
        px_out = 100 * (1 + s)
        pnl = -(px_out - px_in) - TK * px_in - TK * px_out
        self.assertEqual((tr.side, tr.exit), (-1, "stop"))
        self.assertAlmostEqual(tr.net_r, pnl / 1.2, 12)
        self.assertAlmostEqual(tr.net_r, -1.0 - (2 * s * 99.4 + TK * (px_in + px_out)) / 1.2, 2)

    def test_a_bar_reaching_both_is_the_stop(self):
        x = session(RANGE + [(100, 101.5, 100, 101.2), (101.2, 104, 99.9, 101)])
        tr, _ = SI.orb(SI.ORB, "BTC", x, 0)
        self.assertEqual(tr.exit, "stop")

    def test_target_needs_one_bp_through(self):
        x = session(RANGE + [(100, 101.5, 100, 101.2), (101.2, 103.6, 101.1, 103.5)])
        self.assertEqual(SI.orb(SI.ORB, "BTC", x, 0)[0].exit, "time")     # 103.6 = target exactly
        x = session(RANGE + [(100, 101.5, 100, 101.2), (101.2, 103.62, 101.1, 103.5)])
        self.assertEqual(SI.orb(SI.ORB, "BTC", x, 0)[0].exit, "target")

    def test_time_exit_at_the_1600_open(self):
        x = session(RANGE + [(100, 101.5, 100, 101.2), (101.2, 101.4, 101.1, 101.3)])
        x[SI.EXIT_BAR, 0] = 101.8
        tr, _ = SI.orb(SI.ORB, "BTC", x, 0)
        self.assertEqual(tr.exit, "time")
        s = 2e-4
        px_in, px_out = 101.2 * (1 + s), 101.8 * (1 - s)
        self.assertAlmostEqual(tr.net_r, (px_out - px_in - TK * (px_in + px_out)) / 1.2, 12)

    def test_no_entry_after_1500_and_only_the_first_signal(self):
        rows = RANGE + [(100, 100.5, 99.5, 100)] * (SI.LAST_ENTRY - 3) + [(100, 102, 100, 101.5)]
        tr, _ = SI.orb(SI.ORB, "BTC", session(rows), 0)
        self.assertIsNone(tr)                        # signal at bar 66 -> entry 67, too late
        rows = RANGE + [(100, 100.5, 98.5, 98.9), (98.9, 102, 98.9, 101.6)]
        self.assertEqual(SI.orb(SI.ORB, "BTC", session(rows), 0)[0].side, -1)

    def test_entry_beyond_the_stop_is_skipped(self):
        x = session(RANGE + [(100, 101.5, 100, 101.2), (99.0, 99.5, 98, 99)])
        tr, sk = SI.orb(SI.ORB, "BTC", x, 0)
        self.assertIsNone(tr)
        self.assertTrue(sk)


class Vwap(unittest.TestCase):
    def test_uptrend_pullback_continuation(self):
        rows = [(100, 100.2, 99.9, 100.1)]
        p = 100.1
        for _ in range(8):                           # a steady climb above VWAP
            rows.append((p, p + 0.4, p - 0.05, p + 0.3))
            p += 0.3
        vw = SI.vwap_series(session(rows + [(p, p, p, p)]))
        dip = vw[len(rows)] * 0.9999                 # touches VWAP
        rows.append((p, p + 0.05, dip, p - 0.1))     # pullback bar t
        t = len(rows) - 1
        rows.append((p - 0.1, p + 0.3, p - 0.15, p + 0.2))   # closes above bar t's high
        rows.append((p + 0.2, p + 0.25, p + 0.1, p + 0.2))   # entry bar open
        x = session(rows)
        tr, _ = SI.vwap_rule(SI.VWAP, "BTC", x, 0)
        self.assertIsNotNone(tr)
        self.assertEqual((tr.side, tr.entry_bar), (1, t + 2))
        self.assertTrue(x[t, 2] <= SI.vwap_series(x)[t] * 1.0005)

    def test_no_trend_no_trade(self):
        rows = [(100, 100.5, 99.5, 100 + (0.3 if i % 2 else -0.3)) for i in range(40)]
        self.assertIsNone(SI.vwap_rule(SI.VWAP, "BTC", session(rows), 0)[0])


class Data(unittest.TestCase):
    def _zip(self, name, csv_text):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(name.replace(".zip", ".csv"), csv_text)
        return buf.getvalue()

    def test_checksum_and_members_are_enforced(self):
        name = "BTCUSDT-5m-2024-01.zip"
        body = self._zip(name, "open_time,open,high,low,close,volume\n"
                               "1704067200000,1,2,0.5,1.5,10\n1704067500000000,1.5,2,1,1.2,3\n")
        good = hashlib.sha256(body).hexdigest() + "  " + name
        a = SI.parse_zip(body, good, name)
        self.assertEqual(a.shape, (2, 6))
        self.assertEqual(a[1, 0], 1704067500000)                 # microseconds read as ms
        with self.assertRaisesRegex(ValueError, "checksum"):
            SI.parse_zip(body, "0" * 64, name)
        bad = self._zip("other.zip", "x")
        with self.assertRaisesRegex(ValueError, "unexpected"):
            SI.parse_zip(bad, hashlib.sha256(bad).hexdigest(), name)

    def test_sessions_follow_new_york_daylight_saving(self):
        st = dict(SI.session_starts("ny", date(2024, 3, 8), date(2024, 3, 11)))
        self.assertEqual(st[date(2024, 3, 8)] % 86_400_000, (14 * 60 + 30) * 60_000)   # EST
        self.assertEqual(st[date(2024, 3, 11)] % 86_400_000, (13 * 60 + 30) * 60_000)  # EDT
        self.assertNotIn(date(2024, 3, 9), st)                                         # Saturday

    def test_a_session_with_a_missing_bar_is_dropped(self):
        ms = SI.session_starts("ny", date(2024, 1, 2), date(2024, 1, 2))[0][1]
        t = ms + SI.BAR_MS * np.arange(-5, 90)
        a = np.column_stack([t, *(np.full(len(t), 100.0),) * 4, np.ones(len(t))])
        full = SI.sessions(a, [(date(2024, 1, 2), ms)])
        self.assertTrue(np.isfinite(full).all())
        gap = SI.sessions(np.delete(a, 40, axis=0), [(date(2024, 1, 2), ms)])
        self.assertTrue(np.isnan(gap).all())

    def test_null_keeps_bar_sizes_and_shares_signs_across_coins(self):
        rng = np.random.default_rng(0)
        n = 500
        t = (np.arange(n) * SI.BAR_MS).astype(float)
        bars = {}
        for c in ("A", "B"):
            cl = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, n)))
            pr = np.concatenate([[100.0], cl[:-1]])
            o = pr * np.exp(rng.normal(0, 0.0005, n))
            h = np.maximum(o, cl) * 1.001
            lo = np.minimum(o, cl) * 0.999
            bars[c] = np.column_stack([t, o, h, lo, cl, np.ones(n)])
        nb = SI.null_bars(bars, np.random.default_rng(1))
        for c in bars:
            a, b = bars[c], nb[c]
            rng_a = np.log(a[1:, 2] / a[1:, 3])
            rng_b = np.log(b[1:, 2] / b[1:, 3])
            np.testing.assert_allclose(rng_a, rng_b, atol=1e-12)
            np.testing.assert_allclose(np.abs(np.log(a[1:, 4] / a[:-1, 4])),
                                       np.abs(np.log(b[1:, 4] / b[:-1, 4])), atol=1e-12)
            self.assertTrue((b[:, 2] >= np.maximum(b[:, 1], b[:, 4]) - 1e-9).all())
        sa = np.sign(np.log(nb["A"][1:, 4] / nb["A"][:-1, 4]) * np.log(bars["A"][1:, 4] / bars["A"][:-1, 4]))
        sb = np.sign(np.log(nb["B"][1:, 4] / nb["B"][:-1, 4]) * np.log(bars["B"][1:, 4] / bars["B"][:-1, 4]))
        np.testing.assert_array_equal(sa, sb)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(SI, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    SI.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    SI.real_run()


if __name__ == "__main__":
    unittest.main()


class Amendment1(unittest.TestCase):
    def test_a_stop_closer_than_10_bps_is_not_a_trade(self):
        flat = [(100, 100.05, 99.95, 100)] * 3                    # 10 bps wide range
        x = session(flat + [(100, 100.1, 100, 100.08), (100.06, 100.1, 100.05, 100.08)])
        tr, sk = SI.orb(SI.ORB, "BTC", x, 0)
        self.assertIsNone(tr)                                     # risk 6 bps
        self.assertTrue(sk)

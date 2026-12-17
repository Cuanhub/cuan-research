"""H-WIDE's machinery on synthetic data only; no market claim here.

Name exclusions, the archive's checksum and quote-volume column, the
point-in-time universe (ranked by 30-day median quote volume, only contracts
with a next bar), the narrowed targets matching the live rule's when nothing
is narrowed, the paired Sharpe-difference test, and the locked year.
"""

import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import trend_daily as T
from research.backtest.experiments import trend_exits as X
from research.backtest.experiments import trend_wide as WD
from research.program import holdout as HO
from test_backtest_trend_exits import random_bars

DAY = 86_400_000


class Names(unittest.TestCase):
    def test_exclusions(self):
        self.assertTrue(WD.keep("BTCUSDT"))
        self.assertTrue(WD.keep("1000PEPEUSDT"))
        for s in ("BTCUSDT_240628", "USDCUSDT", "BTCDOMUSDT", "DEFIUSDT", "ETHBUSD", "EURUSDT"):
            self.assertFalse(WD.keep(s), s)


class Archive(unittest.TestCase):
    def test_checksum_and_quote_volume(self):
        name = "ABCUSDT-1d-2024-01.zip"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(name.replace(".zip", ".csv"),
                       "open_time,open,high,low,close,volume,close_time,quote_volume\n"
                       "1704067200000,1,2,0.5,1.5,10,1704153599999,15.5\n")
        body = buf.getvalue()
        a = WD.parse_month(body, hashlib.sha256(body).hexdigest() + "  " + name, name)
        self.assertEqual(a.tolist(), [[1704067200000, 1, 2, 0.5, 1.5, 15.5]])
        with self.assertRaisesRegex(ValueError, "checksum"):
            WD.parse_month(body, "f" * 64, name)


class Gaps(unittest.TestCase):
    def test_short_holes_are_listed_and_relistings_are_not(self):
        t = np.array([0, 1, 2, 5, 6, 6 + 40, 6 + 41]) * DAY
        self.assertEqual(WD.gap_days(t), [3 * DAY, 4 * DAY])
        self.assertEqual(WD.gap_days(np.arange(5) * DAY), [])


class Universe(unittest.TestCase):
    def test_top_n_by_median_quote_volume_with_a_next_bar(self):
        n = 40
        C = np.full((n, 4), 10.0)
        QV = np.column_stack([np.full(n, 1e6), np.full(n, 5e6), np.full(n, 3e6), np.full(n, 9e6)])
        C[35:, 3] = np.nan                    # the biggest one delists after day 34
        u = WD.universe(C, QV, 2)
        self.assertFalse(u[:29].any())        # 30 days of volume first
        self.assertEqual(set(np.where(u[30])[0]), {1, 3})
        self.assertEqual(set(np.where(u[34])[0]), {1, 2})   # no bar on day 35
        self.assertFalse(u[-1].any())

    def test_targets_match_the_live_rule_when_nothing_is_narrowed(self):
        _, _, _, c, _ = random_bars(Tn=300, C=4)
        feats = T.features(c)
        mask = np.ones_like(c, dtype=bool)
        np.testing.assert_allclose(WD.targets(feats, mask), X.targets(c), atol=0)

    def test_fixed_universe(self):
        C = np.full((5, 3), 1.0)
        m = WD.fixed(C, ["BTC", "PEPE", "ETH"], WD.TEN)
        self.assertEqual(m[0].tolist(), [True, False, True])
        self.assertFalse(m[-1].any())


class Test(unittest.TestCase):
    def test_identical_books_differ_by_nothing(self):
        x = np.random.default_rng(0).normal(0.001, 0.02, 400)
        r = WD.sharpe_diff(x, x, B=200)
        self.assertEqual(r["diff"], 0.0)
        self.assertGreater(r["p"], 0.9)

    def test_a_much_better_book_is_found(self):
        rng = np.random.default_rng(1)
        b = rng.normal(0.0, 0.02, 1500)
        a = b * 0.3 + rng.normal(0.004, 0.01, 1500)
        r = WD.sharpe_diff(a, b, B=500)
        self.assertGreater(r["diff"], 1.0)
        self.assertLess(r["p"], 0.01)

    def test_discovery_never_reaches_the_locked_year(self):
        times = np.arange(HO.HOLDOUT_START_MS - 400 * DAY, HO.HOLDOUT_START_MS + 200 * DAY, DAY)
        W = np.ones((len(times), 2))
        with mock.patch.object(WD, "START", T.iso(int(times[0]))):
            rows = WD.discovery_days(times, W, W)
        self.assertTrue((times[rows] + DAY < HO.HOLDOUT_START_MS).all())


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(WD, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    WD.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    WD.real_run()


if __name__ == "__main__":
    unittest.main()

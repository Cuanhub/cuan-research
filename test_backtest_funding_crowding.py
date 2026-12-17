"""Funding-crowding machinery on synthetic data only; no market claim.

The archive parser (checksum, header, minute rounding), which day a
settlement belongs to, short-the-highest weights, the funding sign (a short
receives positive funding), the engine's exposure output, the null's
per-day shuffle, and the real run's guard.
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

from research.backtest.experiments import funding_crowding as FC
from research.backtest.experiments import trend_exits as X

DAY = 86_400_000
T0 = 1704067200000                     # 2024-01-01 00:00 UTC


def archive(name, rows):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name.replace(".zip", ".csv"),
                   "calc_time,funding_interval_hours,last_funding_rate\n" +
                   "".join(f"{t},8,{r}\n" for t, r in rows))
    return buf.getvalue()


class Parse(unittest.TestCase):
    def test_checksum_header_and_rounding(self):
        name = "ABCUSDT-fundingRate-2024-01.zip"
        body = archive(name, [(T0 + 3, 0.0001), (T0 + 8 * 3600_000 + 2, -0.0002)])
        a = FC.parse_funding(body, hashlib.sha256(body).hexdigest() + "  " + name, name)
        self.assertEqual(a.tolist(), [[T0, 0.0001], [T0 + 8 * 3600_000, -0.0002]])
        with self.assertRaisesRegex(ValueError, "checksum"):
            FC.parse_funding(body, "0" * 64, name)


class Days(unittest.TestCase):
    def test_settlement_buckets(self):
        times = T0 + np.arange(3) * DAY
        rates = np.array([[T0, 1.0],                 # at day 0's open: paid for the day before
                          [T0 + 8 * 3600_000, 2.0],  # inside day 0
                          [T0 + DAY, 4.0],           # at day 1's open: closes day 0
                          [T0 + DAY + 16 * 3600_000, 8.0]])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ABCUSDT.npy"
            np.save(p, rates)
            (Path(d) / "manifest.json").write_text(json.dumps({"coins": {"ABCUSDT": {
                "rates": 4, "npy_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}}}))
            F = FC.daily_funding(times, ["ABC", "XYZ"], Path(d))
        self.assertEqual(F[0, 0], 6.0)
        self.assertEqual(F[1, 0], 8.0)
        self.assertTrue(np.isnan(F[2, 0]))
        self.assertTrue(np.isnan(F[:, 1]).all())


class Weights(unittest.TestCase):
    def test_short_highest_long_lowest(self):
        C = np.ones((5, 10))
        S = np.tile(np.arange(10.0), (5, 1))
        reb = np.array([True, False, False, False, False])
        W = FC.weights(C, S, np.ones_like(C, dtype=bool), reb)
        self.assertEqual(set(np.where(W[0] < 0)[0]), {8, 9})
        self.assertEqual(set(np.where(W[0] > 0)[0]), {0, 1})
        self.assertAlmostEqual(W[0].sum(), 0.0)
        np.testing.assert_array_equal(W[3], W[0])


class Funding(unittest.TestCase):
    def test_a_short_receives_positive_funding(self):
        D = 6
        O = H = L = C = np.full((D, 2), 100.0)
        W = np.zeros((D, 2))
        W[:, 0] = -0.5
        W[:, 1] = 0.5
        F = np.zeros((D, 2))
        F[:, 0] = 0.001                              # shorted coin: longs pay 10 bps a day
        F[:, 1] = 0.0002                             # long coin: pays 2 bps a day
        b = FC.book(O, H, L, C, F, W, np.arange(D - 1))
        np.testing.assert_allclose(b["funding"], 0.5 * 0.001 - 0.5 * 0.0002)
        np.testing.assert_allclose(b["coin_funding"], [0.5 * 0.001 * 5, -0.5 * 0.0002 * 5])
        self.assertEqual(X.FUND_LONG_BPS, 3.0)       # restored after the run

    def test_engine_exposure_is_the_held_notional(self):
        C = np.array([[100.0], [110.0], [120.0]])
        W = np.array([[0.5], [0.5], [0.5]])
        r = X.run(X.BASE, np.array([0, 1]), C[None], C[None], C[None], C[None], W[None], keep_expo=True)
        self.assertAlmostEqual(r["expo"][0, 0, 0], 0.5)
        self.assertAlmostEqual(r["expo"][0, 1, 0], 0.55)   # drifted, inside the 25% band


class Null(unittest.TestCase):
    def test_shuffle_keeps_each_days_rates(self):
        F = np.array([[1.0, 2.0, np.nan, 4.0], [5.0, np.nan, 7.0, 8.0]])
        P = FC.permute_funding(F, np.random.default_rng(0))
        for d in range(2):
            self.assertEqual(sorted(P[d][np.isfinite(P[d])]), sorted(F[d][np.isfinite(F[d])]))
            np.testing.assert_array_equal(np.isnan(P[d]), np.isnan(F[d]))


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(FC, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    FC.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    FC.real_run()


if __name__ == "__main__":
    unittest.main()

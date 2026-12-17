"""Taker-flow machinery on synthetic data only; no market claim.

Archive parsing (checksum, columns), the day map, the trailing taker share
and its 90-day baseline, the long-high / short-low weights, the null's
permutation, and the real run's guard.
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

from research.backtest.experiments import taker_flow as TF

DAY = 86_400_000


def _zip(name: str, rows: list) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name.replace(".zip", ".csv"), "\n".join(",".join(map(str, r)) for r in rows))
    return buf.getvalue()


class Parse(unittest.TestCase):
    def test_columns_and_checksum(self):
        hdr = ["open_time", "open", "high", "low", "close", "volume", "close_time",
               "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
        row = [1700000000000, 1, 2, 0.5, 1.5, 10, 1700086399999, 1000.0, 5, 6, 600.0, 0]
        body = _zip("X-1d-2023-11.zip", [hdr, row])
        good = hashlib.sha256(body).hexdigest() + "  X-1d-2023-11.zip"
        a = TF.parse_taker(body, good, "X-1d-2023-11.zip")
        np.testing.assert_array_equal(a, [[1700000000000, 1000.0, 600.0]])
        with self.assertRaises(ValueError):
            TF.parse_taker(body, "0" * 64, "X-1d-2023-11.zip")


class Flow(unittest.TestCase):
    def test_day_map_and_manifest_check(self):
        times = np.arange(5) * DAY + 1_600_000_000_000 // DAY * DAY
        with tempfile.TemporaryDirectory() as d:
            a = np.array([[times[1], 100.0, 60.0], [times[3], 0.0, 0.0]])
            p = Path(d) / "AUSDT.npy"
            np.save(p, a)
            man = {"coins": {"AUSDT": {"days": 2, "npy_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}}}
            (Path(d) / "manifest.json").write_text(json.dumps(man))
            V, B = TF.daily_flow(times, ["A", "B"], Path(d))
            self.assertEqual(V[1, 0], 100.0)
            self.assertEqual(B[1, 0], 60.0)
            self.assertTrue(np.isnan(V[3, 0]))           # zero volume is no data
            self.assertTrue(np.isnan(V[:, 1]).all())
            np.save(p, a * 2)
            with self.assertRaises(ValueError):
                TF.daily_flow(times, ["A"], Path(d))

    def test_share_and_baseline(self):
        D = 120
        V = np.full((D, 1), 100.0)
        B = np.full((D, 1), 50.0)
        B[-7:] = 70.0                                     # last week heavy buying
        s = TF.signals(V, B, 7)
        self.assertTrue(np.isnan(s["TF1"][5, 0]))
        self.assertAlmostEqual(s["TF1"][-1, 0], 0.7)
        base = (83 * 50 + 7 * 70) / 9000
        self.assertAlmostEqual(s["TF2"][-1, 0], 0.7 - base)
        self.assertTrue(np.isnan(s["TF2"][58, 0]))       # baseline needs 60 days
        V[-1] = np.nan
        self.assertTrue(np.isnan(TF.signals(V, B, 7)["TF1"][-1, 0]))   # all 7 days needed

    def test_long_heavy_buying_short_heavy_selling(self):
        D, N = 3, 10
        C = np.ones((D, N))
        S = np.tile(np.linspace(0.4, 0.6, N), (D, 1))
        W = TF.weights(C, S, np.ones((D, N), dtype=bool), np.array([True, False, False]))
        self.assertAlmostEqual(W[0, -1], 0.25)
        self.assertAlmostEqual(W[0, -2], 0.25)
        self.assertAlmostEqual(W[0, 0], -0.25)
        self.assertAlmostEqual(W[0, 1], -0.25)
        self.assertAlmostEqual(np.abs(W[0]).sum(), 1.0)
        self.assertEqual(W[2].sum(), 0.0)                 # no next bar on the last day

    def test_null_permutes_pairs_within_a_day(self):
        rng = np.random.default_rng(0)
        V = rng.uniform(1, 2, (50, 6))
        B = V * rng.uniform(0.3, 0.7, (50, 6))
        V[:, 5] = np.nan
        B[:, 5] = np.nan
        Vn, Bn = TF.permute_flow(V, B, rng)
        for d in range(50):
            pairs = sorted(zip(V[d, :5], B[d, :5]))
            self.assertEqual(sorted(zip(Vn[d, :5], Bn[d, :5])), pairs)
        self.assertTrue(np.isnan(Vn[:, 5]).all())
        self.assertFalse(np.array_equal(Vn, V))


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(TF, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    TF.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    TF.real_run()


if __name__ == "__main__":
    unittest.main()

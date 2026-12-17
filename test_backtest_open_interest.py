"""Open-interest machinery on synthetic data only; no market claim.

Archive parsing (checksum, late row), the weekly panel (no look-ahead in
the signal, excess outcome), the within-week groups and their difference,
the trade's costs and funding, the null's shuffle, and the real run's guard.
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

from research.backtest.experiments import open_interest as OI

DAY = 86_400_000
SUN_2024_01_07 = 1704585600000


def _zip(name: str, text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name.replace(".zip", ".csv"), text)
    return buf.getvalue()


class Parse(unittest.TestCase):
    HEAD = "create_time,symbol,sum_open_interest,sum_open_interest_value\n"

    def test_last_late_row_and_checksum(self):
        name = "X-metrics-2024-01-07.zip"
        text = self.HEAD + ("2024-01-07 12:00:00,X,5,1\n2024-01-07 23:50:00,X,7,1\n"
                            "2024-01-07 23:55:00,X,8,1\n2024-01-08 00:00:00,X,9,1\n")
        body = _zip(name, text)
        good = hashlib.sha256(body).hexdigest() + "  " + name
        self.assertEqual(OI.parse_metrics(body, good, name), 8.0)
        with self.assertRaises(ValueError):
            OI.parse_metrics(body, "0" * 64, name)

    def test_no_late_row_is_no_oi(self):
        name = "X-metrics-2024-01-07.zip"
        body = _zip(name, self.HEAD + "2024-01-07 12:00:00,X,5,1\n")
        self.assertIsNone(OI.parse_metrics(body, hashlib.sha256(body).hexdigest(), name))


def _times(D: int) -> np.ndarray:
    return SUN_2024_01_07 - 14 * DAY + np.arange(D) * DAY


class Panel(unittest.TestCase):
    def test_signal_outcome_and_no_look_ahead(self):
        D, N = 60, 4
        times = _times(D)
        rng = np.random.default_rng(0)
        C = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, (D, N)), axis=0))
        OIa = 1000 * np.exp(np.cumsum(rng.normal(0, 0.02, (D, N)), axis=0))
        F = np.full((D, N), 1e-4)
        p = OI.panel(times, C, OIa, F, 7)
        t = p["t"][0]
        self.assertTrue(OI.XS.sundays(times[[t]])[0])
        np.testing.assert_allclose(p["R"][0], C[t] / C[t - 7] - 1)
        np.testing.assert_allclose(p["G"][0], OIa[t] / OIa[t - 7] - 1)
        N_ = C[t + 7] / C[t] - 1
        np.testing.assert_allclose(p["X"][0], N_ - N_.mean())
        np.testing.assert_allclose(p["Fw"][0], 7e-4)
        C2, O2 = C.copy(), OIa.copy()
        C2[t + 1:] *= 3
        O2[t + 1:] *= 3
        q = OI.panel(times, C2, O2, F, 7)
        np.testing.assert_allclose(q["R"][0], p["R"][0])
        np.testing.assert_allclose(q["G"][0], p["G"][0])


def _toy() -> dict:
    # 2 weeks x 4 coins; all fell (R<0); coins 0,1 rising OI, 2,3 falling
    R = np.full((2, 4), -0.05)
    G = np.array([[0.1, 0.2, -0.1, -0.2], [0.1, np.nan, -0.1, 0.3]])
    X = np.array([[0.02, 0.04, -0.01, -0.05], [0.01, 0.0, -0.03, 0.02]])
    Fw = np.array([[0.002, 0.002, 0.0, 0.0], [0.001, 0.0, 0.003, 0.001]])
    return {"R": R, "G": G, "X": X, "N": X, "Fw": Fw, "t": np.arange(2),
            "end": np.zeros(2)}


class Groups(unittest.TestCase):
    def test_within_week_difference(self):
        d, up, dn = OI.groups(_toy(), "OI1", np.arange(2))
        np.testing.assert_allclose(d, [0.03 - (-0.03), 0.015 - (-0.03)])
        self.assertEqual(up.sum(), 4)
        self.assertEqual(len(OI.groups(_toy(), "OI2", np.arange(2))[0]), 0)   # no rising coins
        d0 = OI.groups(_toy(), "OI1", np.arange(2), drop=0)[0]
        np.testing.assert_allclose(d0, [0.04 - (-0.03), 0.02 - (-0.03)])

    def test_trade_costs_and_funding(self):
        net = OI.trade(_toy(), "OI1", np.arange(2), 18.64)
        # week 0: long {0,1} pays 0.002 mean, short {2,3} receives 0
        self.assertAlmostEqual(net[0], 0.5 * 0.06 - 18.64e-4 - 0.5 * 0.002)
        # week 1: long {0,3} mean funding 0.001, short {2} 0.003
        self.assertAlmostEqual(net[1], 0.5 * 0.045 - 18.64e-4 - (0.5 * 0.001 - 0.5 * 0.003))

    def test_shuffle_keeps_each_week_values(self):
        rng = np.random.default_rng(3)
        p = _toy()
        q = OI.shuffle_G(p, rng)
        for w in range(2):
            a, b = p["G"][w], q["G"][w]
            np.testing.assert_array_equal(np.isnan(a), np.isnan(b))
            self.assertEqual(sorted(a[np.isfinite(a)]), sorted(b[np.isfinite(b)]))


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(OI, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    OI.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    OI.real_run()


if __name__ == "__main__":
    unittest.main()

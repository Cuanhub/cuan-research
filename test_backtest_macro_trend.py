"""Macro trend sleeve machinery on synthetic data only; no market claim.

Parsing of the untrusted downloads, the bond and calendar construction,
Hyperliquid funding, the offset test, the discovery cut and the guard.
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

from research.backtest.experiments import macro_trend as M
from research.program import holdout as HO


def _zip(name: str, rows: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name.replace(".zip", ".csv"), rows)
    return buf.getvalue()


class Fred(unittest.TestCase):
    def test_parses_and_skips_missing(self):
        text = "observation_date,DGS20\n2020-01-02,2.10\n2020-01-03,\n2020-01-06,.\n2020-01-07,2.20\n"
        self.assertEqual(M.parse_fred(text, "DGS20"), {"2020-01-02": 2.10, "2020-01-07": 2.20})
        self.assertEqual(M.parse_fred("DATE,X\n2020-01-02,1\n", "X"), {"2020-01-02": 1.0})

    def test_refuses_anything_unexpected(self):
        for bad in ("date,DGS20\n2020-01-02,1\n",                  # wrong header
                    "observation_date,OTHER\n2020-01-02,1\n",      # wrong series
                    "observation_date,DGS20\n2020-1-2,1\n",        # malformed date
                    "observation_date,DGS20\n2020-01-02,abc\n",    # junk value
                    "observation_date,DGS20\n2020-01-02,nan\n",    # non-finite
                    "observation_date,DGS20\n2020-01-02,1,2\n",    # extra column
                    "observation_date,DGS20\n2020-01-02,.\n"):     # no values at all
            with self.assertRaises(ValueError):
                M.parse_fred(bad, "DGS20")


class Klines(unittest.TestCase):
    def test_checksum_and_microseconds(self):
        name = "PAXGUSDT-1d-2025-01.zip"
        body = _zip(name, "1735689600000000,2600,2650,2590,2640,1,1,1,1,1,1,0\n")
        chk = hashlib.sha256(body).hexdigest() + "  " + name
        bars = M.parse_klines(body, chk, name)
        self.assertEqual(bars, [[1735689600000.0, 2600.0, 2650.0, 2590.0, 2640.0]])
        with self.assertRaises(ValueError):
            M.parse_klines(body, "0" * 64 + "  " + name, name)
        with self.assertRaises(ValueError):
            M.parse_klines(_zip("OTHER.zip", "1,1,1,1,1\n"), chk, name)


class Bond(unittest.TestCase):
    def test_par_and_a_known_price(self):
        self.assertAlmostEqual(M.par_bond_price(0.04, 0.04), 1.0, places=12)
        self.assertAlmostEqual(M.par_bond_price(0.05, 0.06), 0.884426, places=5)
        self.assertAlmostEqual(M.par_bond_price(0.0, 0.0), 1.0)

    def test_index_starts_at_start_and_falls_when_yields_rise(self):
        y = {"1986-12-31": 9.0, "1993-10-01": 6.0, "1993-10-04": 6.0, "1993-10-05": 6.5}
        idx = M.bond_index(y, start="1993-10-01")
        self.assertEqual(list(idx), ["1993-10-01", "1993-10-04", "1993-10-05"])   # the old regime is ignored
        self.assertEqual(idx["1993-10-01"], 100.0)
        self.assertAlmostEqual(idx["1993-10-04"], 100.0)
        self.assertLess(idx["1993-10-05"], 95.0)


class Calendar(unittest.TestCase):
    def setUp(self):
        days = [f"2020-01-{d:02d}" for d in range(1, 32)]
        weekdays = [d for d in days if np.datetime64(d).astype("datetime64[D]").item().weekday() < 5]
        self.fred = {s: {d: 100.0 + i for i, d in enumerate(weekdays)} for s in M.FRED_SERIES}
        self.fred["DEXJPUS"] = {d: 110.0 for d in weekdays}
        self.fred["DGS20"] = {d: 2.0 for d in weekdays}
        t0 = M.T.day_ms("2020-01-10")
        self.paxg = [[float(t0 + k * M.DAY_MS), 1500.0, 1510.0, 1490.0, 1500.0 + k] for k in range(22)]

    def test_weekends_carry_and_composites(self):
        times, names, O, H, L, C, info = M.build_panel(self.fred, self.paxg, start="2020-01-01")
        j = names.index("XYZ100")
        sat = int(np.flatnonzero(times == M.T.day_ms("2020-01-04"))[0])
        self.assertEqual(C[sat, j], C[sat - 1, j])                      # Saturday carries Friday
        e = names.index("EWJ")
        np.testing.assert_allclose(C[:, e], self.fred_close("NIKKEI225", times) / 110.0)
        t = names.index("TLT")
        self.assertTrue(np.allclose(C[:, t], 100.0))                    # yields unchanged: flat price
        g = names.index("GOLD")
        self.assertTrue(np.isnan(C[: sat + 5, g]).all())                # gold starts 2020-01-10
        self.assertEqual(H[int(np.flatnonzero(times == M.T.day_ms("2020-01-10"))[0]), g], 1510.0)
        self.assertEqual(info["last_day"], "2020-01-31")

    def fred_close(self, s, times):
        return M.carried(self.fred[s], times)

    def test_refuses_bad_prices_and_long_gaps(self):
        bad = dict(self.fred)
        bad["DCOILBRENTEU"] = {**self.fred["DCOILBRENTEU"], "2020-01-15": -1.0}
        with self.assertRaises(ValueError):
            M.build_panel(bad, self.paxg, start="2020-01-01")
        gap = dict(self.fred)
        gap["NASDAQ100"] = {d: v for d, v in self.fred["NASDAQ100"].items() if not ("2020-01-03" < d < "2020-01-28")}
        with self.assertRaises(ValueError):
            M.build_panel(gap, self.paxg, start="2020-01-01")


class Funding(unittest.TestCase):
    def test_hyperliquid_funding_signs(self):
        names = ["XYZ100", "EUR"]
        expo = np.array([[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0], [0.0, -1.0]])
        base = M.funding(expo, names, "base")
        np.testing.assert_allclose(base, [-0.05475 / 365, 0.05475 / 365, 0.0, 0.0])
        harsh = M.funding(expo, names, "harsh")
        np.testing.assert_allclose(harsh, [-0.10475 / 365, 0.05475 / 365, -0.02 / 365, -0.02 / 365])


class OffsetTest(unittest.TestCase):
    def test_p_is_one_at_the_offset_and_small_far_from_it(self):
        rng = np.random.default_rng(1)
        x = rng.normal(0.001, 0.01, 3000)
        s = M.T.sharpe(x)
        self.assertGreater(M.offset_test(x, s, B=300)["p"], 0.99)
        self.assertLess(M.offset_test(x, s - 3.0, B=300)["p"], 0.01)

    def test_holm(self):
        self.assertEqual(M.holm({"a": 0.01, "b": 0.04}), {"a": 0.02, "b": 0.04})
        self.assertEqual(M.holm({"a": 0.03, "b": 0.02}), {"b": 0.04, "a": 0.04})


class Discovery(unittest.TestCase):
    def test_cut_and_rows_stay_out_of_the_locked_year(self):
        times = np.arange(M.T.day_ms("1999-06-01"), M.T.day_ms("2026-06-01"), M.DAY_MS, dtype=np.int64)
        z = np.ones((len(times), 1))
        cut = M.discovery((times, ["A"], z, z, z, z, {}))
        self.assertEqual(M.T.iso(int(cut[0][-1])), "2025-11-30")
        rows = M.pnl_rows(cut[0])
        self.assertEqual(M.T.iso(int(cut[0][rows[0]] + M.DAY_MS)), "2000-01-01")
        self.assertEqual(M.T.iso(int(cut[0][rows[-1]] + M.DAY_MS)), "2025-11-30")
        uncut = M.pnl_rows(times)                     # even an uncut panel's rows stop at the lock
        self.assertLess(int(times[uncut].max() + M.DAY_MS), HO.HOLDOUT_START_MS)


class Rule(unittest.TestCase):
    def test_no_look_ahead_and_the_slow_book_needs_a_year(self):
        rng = np.random.default_rng(0)
        C = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, (900, 3)), axis=0))
        names = ["XYZ100", "EUR", "TLT"]
        W = M.targets(C, names, M.LOOKBACKS["MT1"], names)
        C2 = C.copy()
        C2[600:] *= 2
        np.testing.assert_array_equal(M.targets(C2, names, M.LOOKBACKS["MT1"], names)[:600], W[:600])
        W2 = M.targets(C, names, M.LOOKBACKS["MT2"], names)
        self.assertTrue((W2[:365] == 0).all())
        self.assertTrue((np.abs(W) <= 2 / 3 + 1e-12).all())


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

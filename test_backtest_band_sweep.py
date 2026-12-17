"""Sweep-and-reclaim planner on synthetic bars only; no market claim.

Zones are patched in so each rule is tested alone: the sweep must pass the
live stop level within K bars, bar i must be the first close back at or
above the band low, the band must predate the sweep, the stop sits under
the sweep low, the target is the nearest supply band, reward/risk >= 2, and
nothing after bar i is read.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from research.backtest.experiments import band_sweep as SW
from research.levels.zones import SUPPLY, Zone

N = 900   # >= ZONE_MIN_BARS
BUF = 1.0


def _bars(tail):
    """N-len(tail) flat bars at 105, then the given (low, close) pairs."""
    out = [{"t": k * 3_600_000, "o": 105.0, "h": 105.5, "l": 104.5, "c": 105.0, "v": 1.0, "n": 1}
           for k in range(N - len(tail))]
    for lo, c in tail:
        k = len(out)
        out.append({"t": k * 3_600_000, "o": c, "h": max(c, lo) + 0.2, "l": lo, "c": c, "v": 1.0, "n": 1})
    return out


DEMAND = Zone(coin="X", lo=100.0, hi=102.0, base_i=N - 100, bos_i=N - 90)
TARGET = Zone(coin="X", lo=115.0, hi=117.0, base_i=N - 300, bos_i=N - 290, kind=SUPPLY)


def _patched(fn, demand=DEMAND, target=TARGET):
    with mock.patch.object(SW.Z, "demand_zones", return_value=[demand]), \
         mock.patch.object(SW.Z, "supply_zones", return_value=[target]), \
         mock.patch.object(SW.Z, "stop_buffer_pct", return_value=BUF), \
         mock.patch.object(SW.Z, "atr_pct", return_value=1.0):
        return fn()


class Planner(unittest.TestCase):
    def test_sweep_then_first_close_back(self):
        # live stop level = 100 * 0.99 = 99; sweep to 98.5, two closes under 100, then 100.5
        bars = _bars([(99.5, 99.8), (98.5, 99.0), (99.2, 99.6), (99.9, 100.5)])
        o = _patched(lambda: SW.sweep_order_at("X", bars, N - 1))
        self.assertIsNotNone(o)
        self.assertAlmostEqual(o.stop, 98.5 * 0.99)
        self.assertEqual(o.tp, 115.0)
        self.assertEqual(o.features["sweep_bars_ago"], 2)

    def test_one_bar_wick_counts(self):
        bars = _bars([(98.0, 100.4)])
        self.assertIsNotNone(_patched(lambda: SW.sweep_order_at("X", bars, N - 1)))

    def test_no_sweep_below_the_stop_level(self):
        bars = _bars([(99.2, 99.5), (99.4, 100.5)])          # low 99.2 > level 99
        self.assertIsNone(_patched(lambda: SW.sweep_order_at("X", bars, N - 1)))

    def test_not_the_first_close_back(self):
        bars = _bars([(98.5, 99.0), (99.5, 100.2), (99.9, 100.6)])
        self.assertIsNone(_patched(lambda: SW.sweep_order_at("X", bars, N - 1)))

    def test_sweep_too_old(self):
        bars = _bars([(98.5, 99.0)] + [(99.3, 99.6)] * 6 + [(99.9, 100.5)])
        self.assertIsNone(_patched(lambda: SW.sweep_order_at("X", bars, N - 1, k=6)))
        self.assertIsNotNone(_patched(lambda: SW.sweep_order_at("X", bars, N - 1, k=12)))

    def test_band_must_predate_the_sweep(self):
        late = Zone(coin="X", lo=100.0, hi=102.0, base_i=N - 3, bos_i=N - 1)
        bars = _bars([(98.5, 99.0), (99.9, 100.5)])
        self.assertIsNone(_patched(lambda: SW.sweep_order_at("X", bars, N - 1), demand=late))

    def test_reward_risk_floor(self):
        near = Zone(coin="X", lo=103.0, hi=104.0, base_i=N - 300, bos_i=N - 290, kind=SUPPLY)
        bars = _bars([(98.5, 99.0), (99.9, 100.5)])
        self.assertIsNone(_patched(lambda: SW.sweep_order_at("X", bars, N - 1), target=near))

    def test_no_look_ahead(self):
        bars = _bars([(98.5, 99.0), (99.9, 100.5), (50.0, 51.0)])
        o1 = _patched(lambda: SW.sweep_order_at("X", bars, N - 2))
        o2 = _patched(lambda: SW.sweep_order_at("X", bars[:N - 1], N - 2))
        self.assertEqual((o1.stop, o1.tp), (o2.stop, o2.tp))


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(SW, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    SW.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    SW.real_run()


if __name__ == "__main__":
    unittest.main()

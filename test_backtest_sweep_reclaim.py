"""Sweep-and-reclaim at liquidity levels (PREREG_sweep_reclaim.md), on
synthetic bars only; no market claim.

Each rule is pinned on its own: the previous period's level is used only
when that period is complete, the first trade through it starts the sweep,
the reclaim is the first close back within K bars and inside the period, a
level fires once per period, both sides on one bar is no trade, swing
levels need w bars either side and the nearest swept one is the reference,
nothing after the decision bar is read, one position at a time, and the
discovery loader never reaches the locked year.
"""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from research.backtest import common as C
from research.backtest.engine import LONG, SHORT
from research.backtest.experiments import sweep_reclaim as SR
from research.program import holdout as HO

H = 3_600_000
MON = 1_704_067_200_000          # 2024-01-01 00:00 UTC, a Monday


def bar(t, o, h, l, c):
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": 1.0, "n": 1}


def flat(t0, n, lo=99.0, hi=101.0):
    return [bar(t0 + j * H, 100.0, hi, lo, 100.0) for j in range(n)]


def quiet(t0, n):
    return [bar(t0 + j * H, 100.0, 100.2, 99.8, 100.0) for j in range(n)]


def day2(*tail, k_fill=24):
    """Day 1: 24 bars between 99 and 101. Day 2: the given bars, then quiet."""
    bars = flat(MON, 24)
    t = MON + 24 * H
    for j, (o, h, l, c) in enumerate(tail):
        bars.append(bar(t + j * H, o, h, l, c))
    bars += quiet(t + len(tail) * H, k_fill - len(tail))
    return bars


class Periods(unittest.TestCase):
    def test_day_and_monday_weeks(self):
        self.assertEqual(SR.period_of(MON, "PD") + 1, SR.period_of(MON + 24 * H, "PD"))
        sunday_late = MON - H
        self.assertEqual(SR.period_of(sunday_late, "PW") + 1, SR.period_of(MON, "PW"))
        self.assertEqual(SR.period_of(MON, "PW"), SR.period_of(MON + 167 * H, "PW"))
        self.assertEqual(SR.period_of(MON, "PW") + 1, SR.period_of(MON + 168 * H, "PW"))


class PriorDay(unittest.TestCase):
    def test_sweep_then_first_close_back(self):
        bars = day2((100, 100.5, 98.5, 98.8), (98.8, 99.6, 98.7, 99.5))
        self.assertEqual(SR.signals(bars, "PD", 6), [(25, LONG, 99.0, 24, 98.5)])

    def test_one_bar_wick(self):
        bars = day2((100, 100.2, 98.5, 99.2))
        self.assertEqual(SR.signals(bars, "PD", 6), [(24, LONG, 99.0, 24, 98.5)])

    def test_reclaim_on_the_last_allowed_bar(self):
        under = [(98.9, 98.95, 98.8, 98.9)] * 4
        bars = day2((100, 100.2, 98.5, 98.8), *under, (98.9, 99.4, 98.85, 99.3))
        self.assertEqual(SR.signals(bars, "PD", 6), [(29, LONG, 99.0, 24, 98.5)])

    def test_reclaim_one_bar_too_late_spends_the_level(self):
        under = [(98.9, 98.95, 98.8, 98.9)] * 5
        bars = day2((100, 100.2, 98.5, 98.8), *under, (98.9, 99.4, 98.85, 99.3),
                    (99.3, 99.4, 98.2, 99.2))                # a second wick: level already spent
        self.assertEqual(SR.signals(bars, "PD", 6), [])

    def test_a_level_fires_once_a_day(self):
        bars = day2((100, 100.2, 98.5, 99.2), (99.2, 99.5, 99.1, 99.4), (99.4, 99.5, 98.0, 99.3))
        self.assertEqual([s[0] for s in SR.signals(bars, "PD", 6)], [24])

    def test_incomplete_previous_day_gives_nothing(self):
        bars = day2((100, 100.2, 98.5, 99.2))[5:]            # day 1 starts at 05:00
        self.assertEqual(SR.signals(bars, "PD", 6), [])

    def test_no_reclaim_across_midnight(self):
        bars = day2(*([(100, 100.2, 99.8, 100.0)] * 23), (100, 100.1, 98.5, 98.8))
        bars.append(bar(MON + 48 * H, 98.8, 99.6, 98.7, 99.5))   # day 3: close back over 99
        self.assertEqual(SR.signals(bars, "PD", 6), [])

    def test_short_mirror(self):
        bars = day2((100, 101.5, 99.8, 100.8))
        self.assertEqual(SR.signals(bars, "PD", 6), [(24, SHORT, 101.0, 24, 101.5)])

    def test_both_sides_on_one_bar_is_no_trade(self):
        bars = day2((100, 101.5, 98.5, 100.0))
        self.assertEqual(SR.signals(bars, "PD", 6), [])


class PriorWeek(unittest.TestCase):
    def test_week_level(self):
        bars = flat(MON, 168) + [bar(MON + 168 * H, 100, 100.2, 98.5, 99.2)] + quiet(MON + 169 * H, 10)
        self.assertEqual(SR.signals(bars, "PW", 6), [(168, LONG, 99.0, 168, 98.5)])

    def test_incomplete_week_gives_nothing(self):
        bars = flat(MON + H, 167) + [bar(MON + 168 * H, 100, 100.2, 98.5, 99.2)] + quiet(MON + 169 * H, 10)
        self.assertEqual(SR.signals(bars, "PW", 6), [])


class Swing(unittest.TestCase):
    def series(self, lows, closes=None):
        closes = closes or [x + 0.3 for x in lows]
        return [bar(MON + j * H, c, max(lo + 0.6, c), lo, c) for j, (lo, c) in enumerate(zip(lows, closes))]

    def test_nearest_swept_level_is_the_reference(self):
        # pivot lows 5 (bar 3, known at bar 5) and 7 (bar 8, known at bar 10); bar 11 sweeps
        # both and closes at 6 (above 5, under 7); bar 12 closes back over 7.
        lows = [8, 7, 6, 5, 6, 7, 9, 8, 7, 8, 9, 4.5, 5.5, 8, 8]
        closes = [x + 0.3 for x in lows]
        closes[11], closes[12] = 6.0, 7.5
        sig = [s for s in SR._swing_signals(self.series(lows, closes), 6, w=2) if s[1] == LONG]
        self.assertEqual(sig, [(12, LONG, 7, 11, 4.5)])

    def test_a_swing_is_not_a_level_until_w_bars_after_it(self):
        # bar 3's low (5) would be a pivot, but bar 4 trades under it, so it never is
        lows = [8, 7, 6, 5, 4.8, 6, 7, 8, 8]
        sig = [s for s in SR._swing_signals(self.series(lows), 6, w=2) if s[1] == LONG]
        self.assertEqual(sig, [])


class NoLookahead(unittest.TestCase):
    def test_signals_up_to_m_ignore_every_later_bar(self):
        walk = C.random_walks(7, coins=1, n=6000)
        bars = next(iter(walk.values()))
        for kind in ("PD", "PW", "SW"):
            for k in (3, 6):
                full = SR.signals(bars, kind, k)
                if kind != "PW":
                    self.assertGreater(len(full), 20, f"{kind} K{k} found too little to test")
                for m in (700, 2345, 4100, 5999):
                    self.assertEqual([s for s in full if s[0] <= m], SR.signals(bars[:m + 1], kind, k),
                                     f"{kind} K{k} m {m}")


class Orders(unittest.TestCase):
    def test_stop_beyond_the_extreme_and_a_2r_target(self):
        bars = day2((100, 100.5, 98.5, 98.8), (98.8, 99.6, 98.7, 99.5))
        with mock.patch.object(SR.Z, "stop_buffer_pct", return_value=1.0):
            o = SR.order_for("X", bars, (25, LONG, 99.0, 24, 98.5), "PD")
            s = SR.order_for("X", bars, (25, SHORT, 101.0, 24, 101.5), "PD")
        self.assertAlmostEqual(o.stop, 98.5 * 0.99)
        self.assertAlmostEqual(o.tp, 99.5 + 2 * (99.5 - 98.5 * 0.99))
        self.assertEqual((o.kind, o.side, o.decided_i), ("market_close", LONG, 25))
        self.assertAlmostEqual(s.stop, 101.5 * 1.01)
        self.assertAlmostEqual(s.tp, 99.5 - 2 * (101.5 * 1.01 - 99.5))
        self.assertEqual(s.side, SHORT)

    def test_one_position_at_a_time_and_a_cooldown_after_a_loss(self):
        bars = next(iter(C.random_walks(11, coins=1, n=4000).values()))
        for kind in ("PD", "SW"):
            trades = SR.run("X", bars, kind)
            self.assertGreater(len(trades), 5)
            for a, b in zip(trades, trades[1:]):
                self.assertGreaterEqual(b.decided_i, a.exit_i)
                if a.r_net <= 0:
                    self.assertGreaterEqual(b.decided_i, a.exit_i + 6)


class Evaluate(unittest.TestCase):
    def test_three_hypotheses_with_holm(self):
        walks = C.random_walks(3, coins=2, n=3000)
        by = SR.replay({f"{c}#0": b for c, b in walks.items()})
        res = SR.evaluate(by, B=200)
        self.assertEqual(set(res), {"SR_D", "SR_W", "SR_S"})
        for r in res.values():
            self.assertIn(r["verdict"], ("edge", "wrong way", "not established"))
            if r["n"] >= 2:
                self.assertGreaterEqual(r["p_holm"], r["p"] - 1e-12)
            self.assertEqual(set(r["neighbours"]), {"K3", "K12"})


class Loading(unittest.TestCase):
    def test_discovery_never_reaches_the_locked_year(self):
        with tempfile.TemporaryDirectory() as d:
            arch = Path(d)
            t0 = HO.HOLDOUT_START_MS - 2200 * H
            bars = [bar(t0 + j * H, 1.0, 1.1, 0.9, 1.0) for j in range(2400)]
            raw = json.dumps(bars).encode()
            (arch / "X.json").write_bytes(raw)
            sha = hashlib.sha256(raw).hexdigest()
            segs = SR.load_coin(arch, "X", sha, 0, HO.HOLDOUT_START_MS)
            self.assertEqual(len(segs), 1)
            self.assertEqual(len(segs[0]), 2200)
            self.assertLessEqual(segs[0][-1]["t"] + H, HO.HOLDOUT_START_MS)
            with self.assertRaises(ValueError):
                SR.load_coin(arch, "X", "0" * 64, 0, HO.HOLDOUT_START_MS)


if __name__ == "__main__":
    unittest.main()

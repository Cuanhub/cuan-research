"""Liquidation bands from price and volume (PREREG_liquidation_bands.md), on
synthetic bars only; no market claim.

Pinned: a high-volume hour is volume >= 3x the previous 168 hours' median
(a zero median never qualifies); its close spawns liquidation levels 1%, 2%
and 4% away on both sides; a level dies when traded through or after 720
bars; LB1 is a sweep of live long-liquidation levels and the first close back
above the nearest within 6 bars; LB2 at the UTC day's last close goes toward
the side with at least twice the live weight 1-6% away, target the weighted
centre, stop the same distance the other way; nothing after bar i is read;
one position at a time.
"""

import unittest

from research.backtest import common as C
from research.backtest.engine import LONG, SHORT
from research.backtest.experiments import liquidation_bands as LB

H = 3_600_000
MON = 1_704_067_200_000          # 2024-01-01 00:00 UTC


def bar(i, o, h, l, c, v=1.0):
    return {"t": MON + i * H, "o": o, "h": h, "l": l, "c": c, "v": v, "n": 1}


def flat(n, v=1.0):
    return [bar(i, 100.0, 100.3, 99.7, 100.0, v) for i in range(n)]


class Anchors(unittest.TestCase):
    def test_three_times_the_week_median(self):
        bars = flat(200)
        bars.append(bar(200, 100, 100.3, 99.7, 100, v=3.5))
        bars.append(bar(201, 100, 100.3, 99.7, 100, v=2.9))
        self.assertEqual(LB.anchors(bars, 3.0), {200: 3.5})
        self.assertEqual(set(LB.anchors(bars, 2.0)), {200, 201})

    def test_a_zero_median_never_qualifies(self):
        bars = flat(170, v=0.0)
        bars.append(bar(170, 100, 100.3, 99.7, 100, v=1.0))
        self.assertEqual(LB.anchors(bars, 3.0), {})


class Levels(unittest.TestCase):
    def test_levels_sweeps_and_expiry(self):
        book = LB.Book()
        book.add(10, 100.0, 2.0)
        self.assertEqual([round(x[0], 6) for x in book.lo], [96.0, 98.0, 99.0])
        self.assertEqual([round(x[0], 6) for x in book.hi], [101.0, 102.0, 104.0])
        self.assertEqual([round(x[0], 6) for x in book.sweep_lo(98.5)], [99.0])
        self.assertEqual([round(x[0], 6) for x in book.sweep_hi(101.0)], [])   # touching is not through
        self.assertEqual([round(x[0], 6) for x in book.sweep_hi(101.5)], [101.0])
        book.expire(10 + LB.EXPIRY)
        self.assertEqual(len(book.lo), 2)                                     # still alive at born + 720
        book.expire(11 + LB.EXPIRY)
        self.assertEqual((book.lo, book.hi), ([], []))


def anchored(tail):
    """200 quiet bars, an anchor closing at 100 (bar 200), then the given (h, l, c)."""
    bars = flat(200)
    bars.append(bar(200, 100, 100.3, 99.7, 100.0, v=5.0))
    for j, (h, lo, c) in enumerate(tail):
        bars.append(bar(201 + j, c, h, lo, c))
    return bars


class Sweeps(unittest.TestCase):
    def test_sweep_of_a_long_liquidation_level_then_the_first_close_back(self):
        bars = anchored([(99.9, 98.5, 98.8), (99.4, 98.7, 99.3)] + [(100.2, 99.4, 99.9)] * 5)
        sig, _ = LB.events(bars, 3.0)
        self.assertEqual([(s[0], s[1], round(s[2], 6), s[3], s[4]) for s in sig], [(202, LONG, 99.0, 201, 98.5)])

    def test_a_deeper_sweep_uses_the_nearest_level(self):
        # 97.5 takes out 99 and 98; the close at 98.6 is back above 98 but not 99
        bars = anchored([(99.9, 97.5, 98.6), (99.6, 98.4, 99.2)] + [(100.2, 99.4, 99.9)] * 5)
        sig, _ = LB.events(bars, 3.0)
        self.assertEqual([(s[0], round(s[2], 6)) for s in sig], [(202, 99.0)])

    def test_short_mirror(self):
        bars = anchored([(101.5, 100.2, 100.6)] + [(100.4, 99.8, 100.1)] * 5)
        sig, _ = LB.events(bars, 3.0)
        self.assertEqual([(s[0], s[1], round(s[2], 6)) for s in sig], [(201, SHORT, 101.0)])


class Pull(unittest.TestCase):
    def test_toward_the_heavier_side_at_the_day_close(self):
        # bar 201 sweeps 99 and 98 (not 96); price returns to 100 with highs under 101;
        # the first last-hour bar after the anchor is 215 (215 % 24 == 23)
        tail = [(99.9, 97.5, 97.8)] + [(100.4, 97.9, 100.0)] + [(100.4, 99.6, 100.0)] * 20
        bars = anchored(tail)
        _, pull = LB.events(bars, 3.0)
        self.assertEqual(len(pull), 1)
        i, side, tp, stop = pull[0]
        self.assertEqual((i, side), (215, LONG))
        self.assertAlmostEqual(tp, (101.0 + 102.0 + 104.0) / 3)
        self.assertAlmostEqual(stop, 100.0 - (tp - 100.0))
        o = LB.lb2_order("X", bars, pull[0])
        self.assertEqual((o.side, o.decided_i), (LONG, 215))

    def test_balanced_weights_give_no_trade(self):
        bars = anchored([(100.4, 99.6, 100.0)] * 20)
        self.assertEqual(LB.events(bars, 3.0)[1], [])


class NoLookahead(unittest.TestCase):
    def test_events_up_to_m_ignore_every_later_bar(self):
        bars = next(iter(LB.null_archive(50).values()))
        sig, pull = LB.events(bars, 3.0)
        self.assertGreater(len(sig), 20)
        self.assertGreater(len(pull), 5)
        for m in (900, 2600, 4999):
            s2, p2 = LB.events(bars[:m + 1], 3.0)
            self.assertEqual([s for s in sig if s[0] <= m], s2)
            self.assertEqual([p for p in pull if p[0] <= m], p2)


class Trades(unittest.TestCase):
    def test_one_position_at_a_time_and_a_cooldown_after_a_loss(self):
        bars = next(iter(LB.null_archive(51).values()))
        for h, trades in LB.run("X", bars).items():
            self.assertGreater(len(trades), 5, h)
            for a, b in zip(trades, trades[1:]):
                self.assertGreaterEqual(b.decided_i, a.exit_i)
                if a.r_net <= 0:
                    self.assertGreaterEqual(b.decided_i, a.exit_i + 6)

    def test_evaluate_two_hypotheses_with_holm(self):
        arch = LB.null_archive(52)
        small = {k: v[:3000] for k, v in list(arch.items())[:2]}
        res = LB.evaluate(LB.replay(small), B=200)
        self.assertEqual(set(res), {"LB1", "LB2"})
        for r in res.values():
            self.assertIn(r["verdict"], ("edge", "wrong way", "not established"))
            self.assertEqual(set(r["neighbours"]), {"x2", "x4"})
            if r["n"] >= 2:
                self.assertGreaterEqual(r["p_holm"], r["p"] - 1e-12)

    def test_null_volume_is_noise_on_every_bar(self):
        arch = LB.null_archive(53)
        self.assertEqual(len(arch), 12)
        for bars in arch.values():
            self.assertEqual(len(bars), 5000)
            self.assertTrue(all(b["v"] > 0 for b in bars))


if __name__ == "__main__":
    unittest.main()

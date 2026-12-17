"""Band-confirmation machinery on synthetic rows only; no market claim.

The two filters, the confirmation window, the Holm step and checks, and
the real run's guard.
"""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from research.backtest.experiments import band_confirm as BC

DAY = 86_400_000


def _row(sig=1.0, risk=2.5, r_net=0.3, excess=0.3, coin="A", t=None, outcome="tp"):
    tr = SimpleNamespace(coin=coin, r_net=r_net, entry_t=BC.CONFIRM_START_MS + DAY if t is None else t,
                         exit_i=10, entry_i=0, risk_pct=risk, planned_rr=2.0, outcome=outcome, side="long")
    return {"trade": tr, "signal": sig, "sma_up": True, "excess": excess}


class Filters(unittest.TestCase):
    def test_c1_needs_full_uptrend_c2_also_the_stop(self):
        self.assertTrue(BC.passes("C1", _row()))
        self.assertFalse(BC.passes("C1", _row(sig=1 / 3)))
        self.assertTrue(BC.passes("C2", _row(risk=1.86)))
        self.assertFalse(BC.passes("C2", _row(risk=1.85)))
        self.assertTrue(BC.passes("C1", _row(risk=1.0)))

    def test_window(self):
        self.assertTrue(BC.in_window(_row()))
        self.assertFalse(BC.in_window(_row(t=BC.CONFIRM_START_MS - 1)))


class Decide(unittest.TestCase):
    def test_confirmed_only_with_every_check(self):
        rows = [_row(coin=c) for c in "ABCDEF" for _ in range(10)]
        good = {"n": 60, "estimate": 0.3, "p": 0.001, "p_2way": 0.002, "halves": [0.3, 0.3]}
        with mock.patch.object(BC.SM, "framing_stats", return_value=good):
            self.assertEqual(BC.evaluate(rows)["C2"]["verdict"], "confirmed")
            losing = [_row(coin=c, r_net=-0.1) for c in "ABCDEF" for _ in range(10)]
            self.assertEqual(BC.evaluate(losing)["C1"]["verdict"], "not confirmed")
        with mock.patch.object(BC.SM, "framing_stats",
                               return_value={**good, "estimate": -0.3, "halves": [-0.3, -0.3]}):
            self.assertEqual(BC.evaluate(rows)["C1"]["verdict"], "wrong way")

    def test_keep_restricts_rows(self):
        rows = [_row(t=BC.CONFIRM_START_MS - DAY)] * 5
        self.assertEqual(BC.evaluate(rows, B=50, keep=BC.in_window)["C1"]["trades"], 0)


class Guards(unittest.TestCase):
    def test_real_run_refuses_without_a_passed_calibration_on_this_prereg(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(BC, "RESULTS", Path(d)):
                with self.assertRaises(RuntimeError):
                    BC.real_run()
                (Path(d) / "null_calibration.json").write_text(
                    json.dumps({"passed": True, "prereg_sha256": "0" * 64}))
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    BC.real_run()


if __name__ == "__main__":
    unittest.main()

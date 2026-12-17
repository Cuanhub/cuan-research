"""research/program/holdout.py: the locked year stays locked."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from research.program import holdout as HO

DAY = 86_400_000


class Holdout(unittest.TestCase):
    def test_discovery_refuses_the_locked_year(self):
        before = np.arange(HO.HOLDOUT_START_MS - 5 * DAY, HO.HOLDOUT_START_MS, DAY)
        HO.check_discovery(before)
        with self.assertRaises(HO.Locked):
            HO.check_discovery(np.append(before, HO.HOLDOUT_START_MS))
        self.assertEqual(len(HO.discovery_rows(np.append(before, HO.HOLDOUT_START_MS))), 5)

    def test_one_sitting_per_idea(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "exams.json"
            HO.final_exam("WIDE", "a" * 64, p)
            with self.assertRaises(HO.Locked):
                HO.final_exam("WIDE", "b" * 64, p)
            HO.final_exam("OTHER", "c" * 64, p)

    def test_holdout_rows_are_the_year(self):
        d = np.arange(HO.HOLDOUT_START_MS - DAY, HO.HOLDOUT_END_MS + DAY, DAY)
        r = HO.holdout_rows(d)
        self.assertEqual(len(r), (HO.HOLDOUT_END_MS - HO.HOLDOUT_START_MS) // DAY)


if __name__ == "__main__":
    unittest.main()

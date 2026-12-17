"""Idea #25 on history: the machinery on synthetic data only; no market claim.

Modified Dietz steps, the discovery cut, tiling periods, rankings that never
look past the selection date, the frozen list rules, the decision, the nulls,
the coverage gate, the guards and the single sitting of the exam.
"""

import itertools
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import numpy as np

from research.backtest.experiments import hl_persistence as M
from research.program import holdout as HO
from research.smartmoney import collect as C

DAY = M.DAY


def a(i):
    return "0x%040x" % i


def hist(t0, n, step_days, v0, growth, flows=None):
    """Value and P&L histories: P&L grows the value by `growth` a step; flows add."""
    av, pnl, v, p = [], [], v0, 0.0
    for k in range(n):
        t = t0 + k * step_days * DAY
        av.append([t, v])
        pnl.append([t, p])
        gain = v * growth
        p += gain
        v += gain + (flows[k] if flows else 0.0)
    return av, pnl


class Steps(unittest.TestCase):
    def test_modified_dietz_flows_dust_and_clamp(self):
        V = np.array([100_000.0, 300_000.0, 330_000.0, 500.0, 600.0, 100_000.0, 2_100_000.0])
        P = np.array([0.0, 0.0, 30_000.0, 30_000.0, 30_100.0, 30_100.0, 2_030_100.0])
        r = M.step_returns(V, P)
        self.assertEqual(r[0], 0.0)                              # a deposit is not performance
        self.assertAlmostEqual(r[1], 30_000 / 300_000)
        self.assertEqual(r[2], 0.0)                              # a withdrawal is not performance
        self.assertEqual(r[3], 0.0)                              # below $1,000: cash
        self.assertEqual(r[4], 0.0)
        self.assertEqual(r[5], 10.0)                             # +2,000% clamped to +1,000%
        mid = M.step_returns(np.array([100_000.0, 210_000.0]), np.array([0.0, 10_000.0]))
        self.assertAlmostEqual(mid[0], 10_000 / (100_000 + 0.5 * 100_000))

    def test_series_cut_join_and_perp(self):
        av, pnl = hist(0, 6, 7, 1e6, 0.01)
        s = M.make_series(av, pnl, cut_ms=3 * 7 * DAY)
        self.assertEqual(len(s.t), 3)
        self.assertTrue((s.t < 3 * 7 * DAY).all())
        perp = [[t, p / 2] for t, p in pnl]
        sp = M.make_series(av, pnl, pnl_override=perp)
        full = M.make_series(av, pnl)
        self.assertAlmostEqual(np.expm1(sp.G[-1]), (1.005) ** 5 - 1, places=9)
        self.assertAlmostEqual(np.expm1(full.G[-1]), (1.01) ** 5 - 1, places=9)
        self.assertIsNone(M.make_series(av, pnl, pnl_override=perp[1:]))
        self.assertIsNone(M.make_series(av, pnl, cut_ms=-1))


class Monthly(unittest.TestCase):
    def setUp(self):
        self.t0 = M.month_ms(date(2024, 1, 1)) - 200 * DAY
        av, pnl = hist(self.t0, 120, 5, 1e6, 0.002)
        self.s = M.make_series(av, pnl)
        self.grid = M.months(date(2024, 1, 1), date(2024, 12, 1))
        self.st = np.array([M.month_ms(d) for d in self.grid], dtype=np.int64)
        self.en = np.array([M.month_ms(M.next_month(d)) for d in self.grid], dtype=np.int64)

    def test_periods_tile_and_rankings_never_look_ahead(self):
        m = M.monthly(self.s, self.st, self.en, [30, 180])
        total = np.prod(1 + m["fw"]) - 1
        f0 = np.searchsorted(self.s.t, self.st[0], side="left")
        f1 = np.searchsorted(self.s.t, self.en[-1], side="left")
        self.assertAlmostEqual(total, np.expm1(self.s.G[f1] - self.s.G[f0]), places=9)
        later = self.s.t > self.st[5]
        s2 = M.Series(self.s.t, self.s.V.copy(), self.s.P.copy(), self.s.G.copy())
        s2.G[later] += 5.0                                       # change everything after month 5's start
        m2 = M.monthly(s2, self.st[:6], self.en[:6], [30, 180])
        for k in ("V", "P", "P30", "tr30", "tr180"):
            self.assertEqual(m2[k][5], m[k][5], k)
        self.assertTrue(m["has30"].all())

    def test_the_last_discovery_period_ends_at_the_cut(self):
        av, pnl = hist(M.month_ms(date(2025, 6, 1)), 60, 5, 1e6, 0.01)
        cut = M.make_series(av, pnl, cut_ms=HO.HOLDOUT_START_MS)
        st = np.array([M.month_ms(date(2025, 11, 1))])
        en = np.array([M.month_ms(date(2025, 12, 1))])
        m = M.monthly(cut, st, en, [])
        f0 = np.searchsorted(cut.t, st[0], side="left")
        self.assertAlmostEqual(m["fw"][0], np.expm1(cut.G[-1] - cut.G[f0]), places=9)
        self.assertLess(int(cut.t[-1]), HO.HOLDOUT_START_MS)


def panel(kind, cols, static, months):
    return M.Panel(kind, [a(i) for i in range(next(iter(cols.values())).shape[0])], months, cols, static)


class Lists(unittest.TestCase):
    def test_account_rules(self):
        n = 400
        rng = np.random.default_rng(1)
        V = np.full(n, 200_000.0)
        V[0] = 99_999.0                                          # too small
        P = rng.normal(0, 1e5, n)
        P30 = P - rng.normal(0, 5e4, n)
        P30[1] = P[1]                                            # did not move
        has30 = np.ones(n, bool)
        has30[2] = False                                         # too new
        mm = np.zeros(n, bool)
        mm[3] = True                                             # market maker
        P30[4] = P[4] - 9e9                                      # by far the best month...
        P30[5] = P[5] - 9e9                                      # ...tied, broken by address
        cols = {"V": V[:, None], "P": P[:, None], "P30": P30[:, None], "has30": has30[:, None],
                "tr30": rng.normal(0, 0.1, n)[:, None], "fw": np.zeros((n, 1))}
        p = panel("accounts", cols, {"mm": mm, "rel_ok": np.ones(n, bool), "created": np.zeros(n)},
                  [date(2025, 3, 1)])
        sel = M.account_lists(p, 0)
        el = set(sel["eligible"].tolist())
        self.assertFalse({0, 1, 2, 3} & el)
        L = sel["lists"]
        self.assertEqual(L["TOP_PNL"][:2].tolist(), [4, 5])
        pnl30 = P - P30
        self.assertTrue(all(pnl30[i] >= M.ROI_MIN_PNL for i in L["TOP_ROI"]))
        self.assertEqual(len(L["RANDOM"]), M.LIST_N)
        top = set()
        for k in ("TOP_PNL", "TOP_ROI", "TOP_ALLTIME", "LOSERS"):
            top |= set(L[k][:M.RANK_EXCL].tolist())
        self.assertFalse(top & set(L["RANDOM"].tolist()))
        self.assertEqual(M.account_lists(p, 0)["lists"]["RANDOM"].tolist(), L["RANDOM"].tolist())
        few = panel("accounts", {k: v[:250] for k, v in cols.items()},
                    {"mm": mm[:250], "rel_ok": np.ones(250, bool), "created": np.zeros(250)}, [date(2025, 3, 1)])
        self.assertIsNone(M.account_lists(few, 0))

    def test_vault_rules(self):
        """Amendment 2: $100k, and each list's vaults at least its lookback old."""
        n = 30
        start = M.month_ms(date(2025, 3, 1))
        V = np.full(n, 150_000.0)
        V[0] = 99_999.0                                          # too small
        rel = np.ones(n, bool)
        rel[1] = False                                           # HLP family
        created = np.full(n, start - 400 * DAY)                  # 2..13: old enough for every list
        created[14:22] = start - 120 * DAY                       # 14..21: 90 and 30 days, not 180
        created[22:] = start - 45 * DAY                          # 22..29: 30 days only
        created[13] = start - 180 * DAY                          # exactly 180 days counts
        cols = {"V": V[:, None], "fw": np.zeros((n, 1))}
        for L in (30, 90, 180):
            cols[f"tr{L}"] = (np.arange(n) * (1 if L == 180 else -1)).astype(float)[:, None]

        def vp(cr):
            return panel("vaults", cols, {"mm": np.zeros(n, bool), "rel_ok": rel, "created": cr}, [date(2025, 3, 1)])

        sel = M.vault_lists(vp(created), 0)
        L = sel["lists"]
        self.assertEqual(set(L["ALL_HV1"].tolist()), set(range(2, 14)))
        self.assertEqual(set(L["ALL_HV2"].tolist()), set(range(2, 22)))
        self.assertEqual(set(L["ALL_HV3"].tolist()), set(range(2, 30)))
        self.assertEqual(set(sel["eligible"].tolist()), set(range(2, 30)))     # what the nulls shuffle
        self.assertEqual(L["HV1"][:5].tolist(), [13, 12, 11, 10, 9])
        self.assertEqual(L["HV2"][:5].tolist(), [2, 3, 4, 5, 6])
        self.assertEqual(L["HV3"].tolist(), list(range(2, 12)))              # the top 10 are kept
        fewer = created.copy()
        fewer[2:5] = start - 120 * DAY                           # only 9 are 180 days old now
        L2 = M.vault_lists(vp(fewer), 0)["lists"]
        self.assertNotIn("HV1", L2)
        self.assertNotIn("ALL_HV1", L2)
        self.assertIn("HV2", L2)
        self.assertIsNone(M.vault_lists(vp(np.full(n, start - 10 * DAY)), 0))


class Returns(unittest.TestCase):
    def test_fade_share_and_empty_lists(self):
        p = M.Panel("accounts", [], [date(2025, 3, 1)], {}, {})
        r = np.array([0.5, -2.0, 0.1, 0.0])
        lists = {k: np.array([0, 1]) for k in M.HT_LIST.values()}
        lists["TOP_ROI"] = np.array([], dtype=int)
        lists["RANDOM"] = np.array([2, 3])
        S = M.series(p, [(0, {"lists": lists})], r[:, None])
        self.assertAlmostEqual(S["HT1"]["main"][0], (0.5 - 2.0) / 2)
        self.assertEqual(S["HT2"]["main"][0], 0.0)
        self.assertAlmostEqual(S["HT4"]["main"][0], (-0.5 + 2.0) / 2)
        self.assertAlmostEqual(S["HT4"]["control"][0], (-0.1 + 0.0) / 2)
        v = M.Panel("vaults", [], [date(2025, 3, 1), date(2025, 4, 1)], {}, {})
        lv = {h: np.array([0, 2]) for h in M.HV}
        lv.update({f"ALL_{h}": np.array([0, 1, 2, 3]) for h in M.HV})
        lv2 = {"HV3": np.array([1]), "ALL_HV3": np.array([0, 1, 2, 3])}     # only HV3 has enough vaults
        R = np.array([[0.2, 0.0], [-0.1, 0.5], [0.1, 0.0], [0.0, 0.0]])
        sels = [(0, {"lists": lv}), (1, {"lists": lv2})]
        Sv = M.series(v, sels, R)
        self.assertAlmostEqual(Sv["HV1"]["main"][0], (0.18 + 0.09) / 2)
        self.assertEqual((len(Sv["HV1"]["main"]), len(Sv["HV3"]["main"])), (1, 2))   # sitting out, not cash
        self.assertAlmostEqual(Sv["HV3"]["main"][1], 0.45)                           # 0.5 less the 10% share
        self.assertAlmostEqual(Sv["HV3"]["control"][1], 0.45 / 4)
        self.assertEqual([k for k, _ in M.list_months("vaults", "HV1", sels)], [0])
        self.assertEqual([k for k, _ in M.list_months("accounts", "HT1", sels)], [0, 1])


class Decide(unittest.TestCase):
    def s(self, main, control=None, small=None, large=None):
        main = np.asarray(main, float)
        return {"main": main, "control": np.zeros_like(main) if control is None else np.asarray(control, float),
                "small": main if small is None else np.asarray(small, float),
                "large": main if large is None else np.asarray(large, float)}

    def test_verdicts(self):
        rng = np.random.default_rng(3)
        good = 0.05 + rng.normal(0, 0.01, 24)
        flat = rng.normal(0, 0.05, 24)
        bad = -0.05 + rng.normal(0, 0.01, 24)
        S = {"HT1": self.s(good), "HT2": self.s(flat), "HT3": self.s(bad), "HT4": self.s(good, control=good + 0.01)}
        d = M.decide(S, B=2000)
        self.assertEqual(d["HT1"]["verdict"], "edge")
        self.assertEqual(d["HT2"]["verdict"], "not established")
        self.assertEqual(d["HT3"]["verdict"], "loses")
        self.assertEqual(d["HT4"]["verdict"], "not established")
        self.assertFalse(d["HT4"]["checks"]["beats_control"])
        spike = np.full(24, -0.001)
        spike[3] = 0.9
        d2 = M.decide({"HV1": self.s(spike)}, B=2000)
        self.assertFalse(d2["HV1"]["checks"]["positive_without_best_month"])
        self.assertEqual(M.decide({"HV2": self.s([0.1, 0.1])}, B=100)["HV2"]["verdict"], "not established")

    def test_the_family_alpha_is_the_one_applied(self):
        S = {"HV1": self.s(0.02 + 0.001 * np.sin(np.arange(24)))}
        pinned = {"p": 0.03, "mean_bps_day": 200.0, "ci_lo_bps_day": 100.0, "ci_hi_bps_day": 300.0}
        with mock.patch.object(M.X, "boot_diff", return_value=pinned):
            self.assertEqual(M.decide(S)["HV1"]["verdict"], "edge")                # 0.03 < 0.05
            self.assertEqual(M.decide(S, alpha=0.025)["HV1"]["verdict"], "not established")
        self.assertEqual({f["alpha"] for f in M.FAMILIES.values()}, {0.025})
        self.assertEqual(sum(f["max_fired"] for f in M.FAMILIES.values()), 2)

    def test_amendment_2_touches_the_vaults_only(self):
        v, t = M.FAMILIES["vaults"], M.FAMILIES["traders"]
        self.assertEqual((v["test"], v["null_seed"]), ("signflip", 20270704))   # 20270702 failed
        self.assertEqual((t["test"], t["null_seed"]), ("bootstrap", 20270703))
        self.assertEqual((M.VAULT_MIN_V, M.ACC_MIN_V, M.MIN_ELIG_VAULT, M.MIN_ELIG_ACC), (1e5, 1e5, 10, 300))
        self.assertEqual((M.VAULT_FIRST, M.ACC_FIRST, M.DISC_LAST), (date(2024, 1, 1), date(2024, 3, 1),
                                                                      date(2025, 11, 1)))

    def test_signflip_family_verdicts(self):
        rng = np.random.default_rng(3)
        good = 0.05 + rng.normal(0, 0.01, 15)
        flat = rng.normal(0, 0.05, 15)
        bad = -0.05 + rng.normal(0, 0.01, 15)
        d = M.decide({"HV1": self.s(good), "HV2": self.s(flat), "HV3": self.s(bad)}, alpha=0.025, B=4000,
                     test="signflip")
        self.assertEqual([d[h]["verdict"] for h in M.HV], ["edge", "not established", "loses"])
        self.assertNotIn("ci", d["HV1"])
        with self.assertRaises(ValueError):
            M.decide({"HV1": self.s(good)}, test="nope")

    def test_nulls_shuffle_only_the_eligible_and_flip_one_sign(self):
        R = np.arange(12, dtype=float).reshape(6, 2) + 1
        p = M.Panel("vaults", [], [date(2025, 3, 1)] * 2, {"fw": R}, {})
        sels = [(0, {"eligible": np.array([0, 2, 4])}), (1, {"eligible": np.array([1, 3])})]
        Rn = M.null_returns(p, sels, np.random.default_rng(0))
        self.assertEqual(sorted(np.abs(Rn[[0, 2, 4], 0])), sorted(R[[0, 2, 4], 0]))
        self.assertEqual(len({np.sign(x) for x in Rn[[0, 2, 4], 0]}), 1)
        self.assertEqual(Rn[5, 0], R[5, 0])
        self.assertEqual(Rn[0, 1], R[0, 1])


class SignFlip(unittest.TestCase):
    def test_matches_full_enumeration(self):
        d = np.array([0.03, -0.01, 0.05, 0.02, -0.02, 0.04, 0.01])
        pats = np.array(list(itertools.product([-1.0, 1.0], repeat=len(d))))
        null = (pats * d).mean(axis=1)
        two = float((np.abs(null) >= abs(d.mean()) - 1e-15).mean())
        one = float((null >= d.mean() - 1e-15).mean())
        self.assertAlmostEqual(M.signflip_p(d, B=200_000, seed=1), two, delta=0.005)
        self.assertAlmostEqual(M.signflip_p(d, B=200_000, seed=1, one_sided=True), one, delta=0.005)

    def test_edges_of_the_test(self):
        self.assertLess(M.signflip_p(np.full(12, 0.05), B=10_000), 0.002)      # 2 of 4,096 patterns
        self.assertGreater(M.signflip_p(np.full(12, -0.05), B=2000, one_sided=True), 0.99)
        self.assertEqual(M.signflip_p(np.array([0.3])), 1.0)
        self.assertEqual(M.signflip_p(np.zeros(8), B=500), 1.0)
        with self.assertRaises(ValueError):
            M.signflip_p(np.array([0.1, np.nan, 0.2]))

    def test_false_alarms_stay_at_the_level_on_heavy_tailed_noise(self):
        rng = np.random.default_rng(5)
        ps = np.array([M.signflip_p(rng.standard_t(3, 12) * 0.1, B=999, seed=i) for i in range(400)])
        self.assertLess(float((ps < 0.05).mean()), 0.075)


class Describe(unittest.TestCase):
    def test_avg_ranks_and_rank_ic(self):
        self.assertEqual(M.avg_ranks(np.array([3.0, 1.0, 3.0, 2.0])).tolist(), [3.5, 1.0, 3.5, 2.0])
        n = 12
        tr = np.arange(n, dtype=float)
        cols = {"tr30": np.stack([tr, tr], 1), "fw": np.stack([tr * 0.01, -tr * 0.01], 1)}
        p = M.Panel("vaults", [a(i) for i in range(n)], [date(2025, 3, 1), date(2025, 4, 1)], cols, {})
        mine = [(k, {"lists": {"ALL_HV3": np.arange(n)}}) for k in (0, 1)]
        ic = M.rank_ic(p, "HV3", mine)
        self.assertEqual((ic["months"], ic["share_positive"]), (2, 0.5))
        self.assertAlmostEqual(ic["mean"], 0.0)                                 # +1, then -1


def build_cache(dest: Path, n_acc=40, n_vault=12, skill=0.0):
    """A small synthetic universe: weekly histories from 2023-06 to 2026-12."""
    rng = np.random.default_rng(7)
    t0 = M.month_ms(date(2023, 6, 1))
    weeks = (M.month_ms(date(2026, 12, 15)) - t0) // (7 * DAY)
    accounts, vaults = [], []
    (dest / "accounts").mkdir(parents=True)
    (dest / "vaults").mkdir(parents=True)
    for i in range(n_acc):
        g = rng.normal(0, 0.03, weeks) + skill * (i % 2)
        av, pnl, v, p = [], [], 2e5, 0.0
        for k in range(weeks):
            t = t0 + k * 7 * DAY
            av.append([t, v])
            pnl.append([t, p])
            p += v * g[k]
            v *= 1 + g[k]
        C.write_doc(dest / "accounts" / f"{a(i)}.json.gz",
                    {"windows": {"allTime": {"av": av, "pnl": pnl, "vlm": 1e6},
                                 "perpAllTime": {"av": av, "pnl": [[t, x / 2] for t, x in pnl], "vlm": 1e6}}})
        zero = [0.0, 0.0, 0.0]
        accounts.append([a(i), v, zero, zero, zero, [p, 0.0, 1e6]])
    for j in range(n_vault):
        i = 1000 + j
        g = rng.normal(0.002, 0.02, weeks)
        av, pnl, v, p = [], [], 5e5, 0.0
        for k in range(weeks):
            t = t0 + k * 7 * DAY
            av.append([t, v])
            pnl.append([t, p])
            p += v * g[k]
            v *= 1 + g[k]
        C.write_doc(dest / "vaults" / f"{a(i)}.json.gz", {"windows": {"allTime": {"av": av, "pnl": pnl, "vlm": 0}}})
        vaults.append({"addr": a(i), "leader": None, "name": f"V{j}", "tvl": v, "apr": 0.0, "closed": False,
                       "rel": "parent" if j == 0 else "normal", "created": t0})
    C.write_doc(dest / "universe.json.gz", {"meta": {"t": "synthetic"}, "accounts": accounts, "vaults": vaults})


SMALL = {"MIN_ELIG_ACC": 10, "MIN_ELIG_VAULT": 5, "LIST_N": 4, "NEIGH": (2, 8), "RANK_EXCL": 4,
         "VAULT_N": 2, "VAULT_NEIGH": (1, 4)}


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name)
        # describe() reads BTC's daily closes: a synthetic file, never the local cache.
        btc = self.dest / "btc_daily.json"
        t0, t1 = M.month_ms(date(2023, 6, 1)), M.month_ms(date(2026, 12, 15))
        btc.write_text(json.dumps([[t, 0, 0, 0, 3e4 * 1.0005 ** i] for i, t in enumerate(range(t0, t1, DAY))]))
        self.patches = [mock.patch.object(M, k, v) for k, v in SMALL.items()]
        self.patches.append(mock.patch.object(M, "BTC_DAILY", btc))
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_discovery_reads_nothing_from_the_locked_year(self):
        build_cache(self.dest)
        P = M.panels(cut=True, dest=self.dest)
        self.assertEqual(P["vaults"].months[-1], date(2025, 11, 1))
        self.assertEqual(len(P["vaults"].addrs), 12)
        S, sels = M.all_series(P)
        self.assertEqual(set(S), set(M.HT) | set(M.HV))
        self.assertGreater(len(sels["accounts"]), 15)
        hlp = P["vaults"].addrs.index(a(1000))
        self.assertTrue(all(hlp not in s["eligible"] for _, s in sels["vaults"]))
        real = {}
        for kind in ("accounts", "vaults"):
            real[kind] = M.build_panel(kind, M.available(kind, self.dest), M.reader(kind, self.dest),
                                       C.read_doc(self.dest / "universe.json.gz"), P[kind].months, None)
        last = P["accounts"].cols["fw"][:, -1]
        self.assertFalse(np.allclose(last, real["accounts"].cols["fw"][:, -1]))   # the cut binds
        self.assertTrue(np.allclose(P["accounts"].cols["fw"][:, :-1], real["accounts"].cols["fw"][:, :-1]))

    def test_calibration_holds_on_skill_free_data_and_the_guards(self):
        build_cache(self.dest)
        P = M.panels(cut=True, dest=self.dest)
        for fam in ("vaults", "traders"):
            cal = M.calibrate(P, fam, n=6, B=300)
            self.assertEqual(cal["family"], fam)
            self.assertLessEqual(cal["fired"], M.FAMILIES[fam]["max_fired"])
            self.assertTrue(set().union(*[set(r["means"]) for r in cal["runs"]]) <= set(M.FAMILIES[fam]["hyps"]))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(M, "RESULTS", Path(d)):
            with self.assertRaises(RuntimeError):
                M.real_run("vaults", self.dest)
            f = Path(d) / "null_calibration_vaults.json"
            f.write_text(json.dumps({"family": "vaults", "passed": False, "prereg_sha256": M.prereg_sha()}))
            with self.assertRaisesRegex(RuntimeError, "failed"):
                M.real_run("vaults", self.dest)
            f.write_text(json.dumps({"family": "vaults", "passed": True, "prereg_sha256": "0" * 64}))
            with self.assertRaisesRegex(RuntimeError, "changed"):
                M.real_run("vaults", self.dest)
            f.write_text(json.dumps({"family": "traders", "passed": True, "prereg_sha256": M.prereg_sha()}))
            with self.assertRaisesRegex(RuntimeError, "not for the vaults"):
                M.real_run("vaults", self.dest)

    def test_coverage_gate(self):
        build_cache(self.dest)
        for f in list((self.dest / "vaults").glob("*.json.gz"))[:1]:
            f.unlink()
        with self.assertRaisesRegex(RuntimeError, "missing"):
            M.available("vaults", self.dest)

    def test_real_run_then_one_exam_sitting(self):
        build_cache(self.dest, skill=0.03)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(M, "RESULTS", Path(d)):
            for fam in ("vaults", "traders"):
                (Path(d) / f"null_calibration_{fam}.json").write_text(json.dumps(
                    {"family": fam, "passed": True, "prereg_sha256": M.prereg_sha(), "datasets": 20, "fired": 0}))
            res_v = M.real_run("vaults", self.dest)
            self.assertEqual(set(res_v["decisions"]), set(M.HV))
            self.assertIn("HLP", res_v["reference_vaults"])
            self.assertEqual(res_v["alpha"], 0.025)
            for h in M.HV:
                dh = res_v["describe"][h]
                self.assertEqual(len(dh["months_held"]), res_v["decisions"][h]["months"])
                self.assertIn("mean", dh["rank_ic"])
                self.assertNotIn("ci", res_v["decisions"][h])                     # the sign-flip test ran
            res_t = M.real_run("traders", self.dest)
            self.assertEqual(set(res_t["decisions"]), set(M.HT))
            self.assertIn("perp_only", res_t)
            self.assertIn("traders", M.render(res_t))
            fake = {h: {"verdict": "not established"} for h in M.HV}
            fake["HV1"] = {"verdict": "edge"}
            (Path(d) / "results_vaults.json").write_text(json.dumps({"prereg_sha256": M.prereg_sha(), "decisions": fake}))
            exams = Path(d) / "exams.json"
            real_exam = HO.final_exam
            with mock.patch.object(M.HO, "final_exam", side_effect=lambda idea, sha: real_exam(idea, sha, exams)):
                ex = M.final_exam("vaults", self.dest)
                self.assertEqual(ex["edges"], ["HV1"])
                self.assertIn("p_one_sided", ex["exam"]["HV1"])
                with self.assertRaises(HO.Locked):
                    M.final_exam("vaults", self.dest)
            self.assertIn("25-HV1", json.loads(exams.read_text()))


if __name__ == "__main__":
    unittest.main()

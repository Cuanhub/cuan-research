"""The top-trader collector (idea #25) on synthetic data only; no network.

Streaming JSON across arbitrary chunk edges, the frozen cohort and vault
rules, pacing and 429 handling, the daily and hourly runs end to end against
a fake venue, the run lock, and that the code and the pre-registration agree.
"""

import ast
import datetime as dt
import fcntl
import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from research.smartmoney import collect as C

DAY = 86_400_000
NOW = dt.datetime(2026, 12, 15, 0, 40, tzinfo=dt.timezone.utc)
NOW_MS = int(NOW.timestamp() * 1000)


def a(i):
    return "0x%040x" % i


def lb_row(i, av, m_pnl=0.0, m_roi=0.0, m_vlm=1.0, a_pnl=0.0):
    zero = {"pnl": "0", "roi": "0", "vlm": "0"}
    return {"ethAddress": a(i), "accountValue": str(av), "prize": 0, "displayName": None,
            "windowPerformances": [["day", zero], ["week", zero],
                                   ["month", {"pnl": str(m_pnl), "roi": str(m_roi), "vlm": str(m_vlm)}],
                                   ["allTime", {"pnl": str(a_pnl), "roi": "0", "vlm": "0"}]]}


def parsed(*rows):
    return [C.parse_leader_row(r) for r in rows]


def chunked(data, seed, hi=13):
    rng, i, out = random.Random(seed), 0, []
    while i < len(data):
        k = rng.randint(1, hi)
        out.append(data[i:i + k])
        i += k
    return out


class Streaming(unittest.TestCase):
    def test_any_chunking_gives_back_the_same_elements(self):
        rows = [{"name": "Ünïcødé 🚀 %d" % i, "v": i * 1.5, "big": 10 ** (i % 15), "ok": i % 2 == 0,
                 "nested": [{"x": [i, None]}]} for i in range(40)]
        for doc, key in (({"leaderboardRows": rows}, "leaderboardRows"), (rows, None)):
            for indent in (None, 2):
                data = json.dumps(doc, ensure_ascii=False, indent=indent).encode()
                for seed in range(6):
                    got = list(C.iter_array_items(chunked(data, seed), key=key))
                    self.assertEqual(got, rows)

    def test_numbers_cut_by_a_chunk_edge_are_read_whole(self):
        data = b"[1, 22, 333, 4444, -55555.5e3]"
        for seed in range(20):
            self.assertEqual(list(C.iter_array_items(chunked(data, seed, 3))), [1, 22, 333, 4444, -55555.5e3])

    def test_empty_arrays(self):
        self.assertEqual(list(C.iter_array_items([b"[ ]"])), [])
        self.assertEqual(list(C.iter_array_items([b'{"k": []}'], key="k")), [])

    def test_truncation_layout_and_size_are_refused(self):
        data = json.dumps({"leaderboardRows": [{"a": 1}, {"b": 2}]}).encode()
        for cut in (5, len(data) // 2, len(data) - 1):
            with self.assertRaises(ValueError):
                list(C.iter_array_items([data[:cut]], key="leaderboardRows"))
        with self.assertRaises(ValueError):
            list(C.iter_array_items([data], key="otherKey"))
        with self.assertRaises(ValueError):
            list(C.iter_array_items([b'{"a": 1}']))
        with self.assertRaises(ValueError):
            list(C.iter_array_items(chunked(b"[" + b"1," * 600 + b"2]", 1), limit=500))


class Parsing(unittest.TestCase):
    def test_leader_rows_are_validated(self):
        r = C.parse_leader_row(lb_row(7, 250000, m_pnl=5, m_roi=0.5, m_vlm=9, a_pnl=11))
        self.assertEqual(r, [a(7), 250000.0, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [5.0, 0.5, 9.0], [11.0, 0.0, 0.0]])
        up = lb_row(0xABCDEF, 1)
        up["ethAddress"] = a(0xABCDEF).upper().replace("0X", "0x")
        self.assertNotEqual(up["ethAddress"], a(0xABCDEF))
        self.assertEqual(C.parse_leader_row(up)[0], a(0xABCDEF))
        for bad in ({**lb_row(1, 1), "ethAddress": "0x123"}, {**lb_row(1, 1), "accountValue": "NaN"},
                    {**lb_row(1, 1), "windowPerformances": [["day", {}]]}, {**lb_row(1, 1), "windowPerformances": 5},
                    "not a row", {**lb_row(1, 1), "accountValue": True}):
            self.assertIsNone(C.parse_leader_row(bad))

    def test_positions_keep_their_sign_and_drop_junk(self):
        js = {"marginSummary": {"accountValue": "1000", "totalNtlPos": "3000"},
              "assetPositions": [
                  {"position": {"coin": "BTC", "szi": "-0.5", "entryPx": "60000", "positionValue": "29000",
                                "unrealizedPnl": "1000", "leverage": {"type": "cross", "value": 20},
                                "liquidationPx": None}},
                  {"position": {"coin": "ETH", "szi": "0.0"}},
                  {"position": {"coin": "x" * 41, "szi": "1"}},
                  {"position": {"coin": "HYPE", "szi": "3", "leverage": {"type": "weird", "value": "5"}}},
                  "junk"]}
        rec = C.parse_account(a(1), js, 123)
        self.assertEqual(rec[:4], [a(1), 123, 1000.0, 3000.0])
        self.assertEqual(rec[4][0], ["BTC", -0.5, 60000.0, 29000.0, 1000.0, "cross", 20.0, None])
        self.assertEqual([p[0] for p in rec[4]], ["BTC", "HYPE"])
        self.assertIsNone(rec[4][1][5])
        self.assertEqual(C.parse_account(a(1), "error", 9), [a(1), 9, None, None, None])

    def test_markets(self):
        js = [{"universe": [{"name": "BTC"}, {"name": "OLD", "isDelisted": True}]},
              [{"midPx": "100", "markPx": "101", "oraclePx": "99", "funding": "0.0000125",
                "openInterest": "5", "dayNtlVlm": "1e9", "impactPxs": ["99.9", "100.1"]},
               {"midPx": None, "markPx": "1", "impactPxs": None}]]
        m = C.parse_markets(js)
        self.assertEqual(m["BTC"], [100.0, 101.0, 99.0, 0.0000125, 5.0, 1e9, 99.9, 100.1, 0.0])
        self.assertEqual(m["OLD"][0], None)
        self.assertEqual(m["OLD"][8], 1.0)
        with self.assertRaises(C.FetchError):
            C.parse_markets([{"universe": [{"name": "BTC"}]}, []])


class Cohorts(unittest.TestCase):
    def test_eligibility(self):
        rows = parsed(lb_row(1, 100000, m_vlm=1), lb_row(2, 99999, m_vlm=1), lb_row(3, 500000, m_vlm=0),
                      lb_row(4, 100000, m_vlm=100 * 100000), lb_row(5, 100000, m_vlm=100 * 100000 + 1),
                      lb_row(6, 900000, m_vlm=1))
        self.assertEqual([r[0] for r in C.eligible(rows, {a(6)})], [a(1), a(4)])

    def test_the_lists(self):
        rows = []
        for i in range(1, 301):
            rows.append(lb_row(i, 200000 + i, m_pnl=(i - 100) * 2000.0, m_roi=float(i % 37),
                               m_vlm=1000, a_pnl=float((i * 7919) % 200)))
        rows.append(lb_row(999, 300000, m_pnl=5e6, m_roi=0.1, m_vlm=10, a_pnl=0))     # ties broken by address
        rows.append(lb_row(998, 300000, m_pnl=5e6, m_roi=0.1, m_vlm=10, a_pnl=0))
        p = parsed(*rows)
        out = C.select_cohorts(p, set(), NOW.date())
        self.assertEqual(set(out), {"TOP_PNL", "TOP_ROI", "TOP_ALLTIME", "LOSERS", "RANDOM"})
        self.assertEqual(out["TOP_PNL"][:2], [a(998), a(999)])
        self.assertEqual(out["TOP_PNL"][2], a(300))
        self.assertEqual(out["LOSERS"][0], a(1))
        self.assertTrue(all(len(v) == C.LIST_SIZE for v in out.values()))
        by = {r[0]: r for r in p}
        self.assertTrue(all(by[x][4][0] >= C.ROI_MIN_PNL for x in out["TOP_ROI"]))
        rois = [by[x][4][1] for x in out["TOP_ROI"]]
        self.assertEqual(rois, sorted(rois, reverse=True))
        alltime = [by[x][5][0] for x in out["TOP_ALLTIME"]]
        self.assertEqual(alltime, sorted(alltime, reverse=True))
        ranked = set(out["TOP_PNL"]) | set(out["TOP_ROI"]) | set(out["TOP_ALLTIME"]) | set(out["LOSERS"])
        self.assertFalse(ranked & set(out["RANDOM"]))
        self.assertEqual(out["RANDOM"], C.select_cohorts(p, set(), NOW.date())["RANDOM"])
        self.assertNotEqual(out["RANDOM"], C.select_cohorts(p, set(), NOW.date() + dt.timedelta(days=1))["RANDOM"])

    def test_small_universe(self):
        out = C.select_cohorts(parsed(lb_row(1, 200000, m_pnl=5)), set(), NOW.date())
        self.assertEqual(out["TOP_PNL"], [a(1)])
        self.assertEqual(out["RANDOM"], [])
        self.assertEqual(out["TOP_ROI"], [])


def vault(i, tvl=1e6, closed=False, rel="normal", age_days=400, apr=0.5):
    return {"apr": apr, "pnls": [],
            "summary": {"name": f"V{i}", "vaultAddress": a(i), "leader": a(i + 10 ** 6), "tvl": str(tvl),
                        "isClosed": closed, "relationship": {"type": rel},
                        "createTimeMillis": NOW_MS - age_days * DAY}}


def history(points):
    return {"accountValueHistory": [[t, str(v)] for t, v, _ in points],
            "pnlHistory": [[t, str(p)] for t, _, p in points], "vlm": "0"}


def details(i, weekly_growth=0.01, allow=True, closed=False, weeks=40):
    pts, av, pnl = [], 1e6, 0.0
    for k in range(weeks, -1, -1):
        pts.append((NOW_MS - k * 7 * DAY, av, pnl))
        pnl += av * weekly_growth
        av *= 1 + weekly_growth
    h = history(pts)
    return {"name": f"V{i}", "vaultAddress": a(i), "leader": a(i + 10 ** 6), "description": "x",
            "portfolio": [["day", h], ["week", h], ["month", h], ["allTime", h]],
            "apr": 0.3, "leaderFraction": 0.2, "leaderCommission": 0.1, "followers": [{}] * 3,
            "maxDistributable": 1.0, "allowDeposits": allow, "isClosed": closed}


class Vaults(unittest.TestCase):
    def test_summary_candidates_and_hlp(self):
        vs = [C.parse_vault_summary(v) for v in (
            vault(1), vault(2, tvl=249_999), vault(3, closed=True), vault(4, rel="child"),
            vault(5, rel="parent"), vault(6, age_days=179), vault(7, tvl=250_000, age_days=180))]
        self.assertEqual(C.vault_candidates(vs, NOW_MS), [a(1), a(7)])
        self.assertEqual(C.hlp_address(vs), a(5))
        self.assertIsNone(C.hlp_address(vs + [C.parse_vault_summary(vault(8, rel="parent"))]))
        self.assertIsNone(C.parse_vault_summary({"summary": {"vaultAddress": "nope"}}))

    def test_trailing_return_ignores_deposits(self):
        t = [NOW_MS - k * 30 * DAY for k in (7, 6, 4, 2, 0)]
        av = [[t[0], 1e6], [t[1], 1e6], [t[2], 3e6], [t[3], 3.3e6], [t[4], 3.3e6]]
        pnl = [[t[0], 0], [t[1], 0], [t[2], 0], [t[3], 3e5], [t[4], 3e5]]   # 2M deposit, then +10%
        self.assertAlmostEqual(C.trailing_return(av, pnl, NOW_MS, 180), 0.10)
        self.assertIsNone(C.trailing_return(av[2:], pnl[2:], NOW_MS, 180))
        dust = [[t[0], 10.0], [t[1], 10.0], [t[2], 10.0], [t[3], 10.0], [t[4], 10.0]]
        self.assertEqual(C.trailing_return(dust, pnl, NOW_MS, 180), 0.0)
        wipe = [[t[1], 1e6], [t[2], 1e6], [t[3], 5e5], [t[4], 5e5]]
        lost = [[t[1], 0], [t[2], -2e6], [t[3], -2e6], [t[4], -1.9e6]]
        self.assertEqual(C.trailing_return(wipe, lost, NOW_MS, 180), -1.0)

    def test_top_five_by_trailing_return(self):
        det = {a(i): C.parse_vault_details(details(i, weekly_growth=0.001 * i)) for i in range(1, 9)}
        det[a(8)]["allow_deposits"] = False
        det[a(7)]["closed"] = True
        det[a(6)] = None
        top = C.select_vault_top(sorted(det), det, NOW_MS)
        self.assertEqual([x[0] for x in top], [a(5), a(4), a(3), a(2), a(1)])
        self.assertGreater(top[0][1], top[1][1])


class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


class Resp:
    def __init__(self, status, payload=None, body=b""):
        self.status_code, self._payload, self._body = status, payload, body

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def iter_content(self, chunk_size=65536):
        return iter(chunked(self._body, 5, 4096))

    def close(self):
        pass


class Session:
    def __init__(self, post=None, get=None):
        self._post, self._get = post, get
        self.posts, self.gets = [], []

    def post(self, url, json, timeout):
        self.posts.append(json)
        return self._post(json)

    def get(self, url, stream, timeout):
        self.gets.append(url)
        return self._get(url)


class Pacing(unittest.TestCase):
    def api(self, post):
        clk = FakeClock()
        return C.Api(Session(post=post), sleep=clk.sleep, clock=clk), clk

    def test_weight_paces_the_next_call(self):
        api, clk = self.api(lambda b: Resp(200, {"ok": 1}))
        api.info({"type": "clearinghouseState"}, 2)
        api.info({"type": "clearinghouseState"}, 2)
        api.info({"type": "vaultDetails"}, 20)
        api.info({"type": "clearinghouseState"}, 2)
        self.assertEqual(clk.slept, [0.5, 0.5, 5.0])
        self.assertEqual((api.calls, api.weight), (4, 26))

    def test_429_waits_then_three_in_a_row_stop_the_run(self):
        seq = iter([Resp(429), Resp(200, [1])])
        api, clk = self.api(lambda b: next(seq))
        self.assertEqual(api.info({"type": "x"}, 2), [1])
        self.assertIn(C.RETRY_429_SEC, clk.slept)
        self.assertEqual(api.n429, 1)
        api, _ = self.api(lambda b: Resp(429))
        with self.assertRaises(C.RateLimited):
            api.info({"type": "x"}, 2)
        self.assertEqual(api.n429, 3)

    def test_errors_retry_twice_then_fail_this_read(self):
        api, clk = self.api(lambda b: Resp(500))
        with self.assertRaises(C.FetchError):
            api.info({"type": "x"}, 2)
        self.assertEqual([s for s in clk.slept if s >= 5], [5.0, 10.0])
        api, _ = self.api(lambda b: Resp(200, ValueError("bad")))
        with self.assertRaises(C.FetchError):
            api.info({"type": "x"}, 2)

    def test_deadline_and_stream_status(self):
        api, clk = self.api(lambda b: Resp(200, 1))
        clk.t += C.DEADLINE_SEC + 1
        with self.assertRaises(C.RateLimited):
            api.info({"type": "x"}, 2)
        s = C.Api(Session(get=lambda u: Resp(503)), sleep=lambda s: None)
        with self.assertRaises(C.FetchError):
            list(s.stream("https://example.invalid"))


class Venue:
    """A fake venue: leaderboard, vault list, vaultDetails, positions, markets."""

    def __init__(self, n_rows=1200, rate_limit_vaults=False, rate_limit_after=None):
        rows = [lb_row(i, 150000 + i, m_pnl=(i - 600) * 500.0, m_roi=(i % 50) / 10,
                       m_vlm=10000, a_pnl=float(i)) for i in range(1, n_rows + 1)]
        self.lb = json.dumps({"leaderboardRows": rows}).encode()
        vs = [vault(10 ** 5 + i, tvl=1000.0) for i in range(120)]
        vs += [vault(10 ** 5 + 500 + i, tvl=5e5) for i in range(8)]
        vs += [vault(10 ** 5 + 900, rel="parent", tvl=3e8)]
        for k, op in enumerate(C.OPERATOR_VAULTS):
            v = vault(1, tvl=1e6)
            v["summary"]["vaultAddress"] = op
            vs.append(v)
        rows_vault = vault(5, tvl=10)                      # a leaderboard account that is a vault
        vs.append(rows_vault)
        self.vaults = json.dumps(vs).encode()
        self.rate_limit_vaults = rate_limit_vaults
        self.rate_limit_after = rate_limit_after
        self.n_accounts = 0

    def get(self, url):
        return Resp(200, body=self.lb if url == C.LEADERBOARD_URL else self.vaults)

    def post(self, body):
        t = body["type"]
        if t == "vaultDetails":
            if self.rate_limit_vaults:
                return Resp(429)
            i = int(body["vaultAddress"], 16) % 97
            return Resp(200, details(i, weekly_growth=0.0005 * i))
        if t == "clearinghouseState":
            self.n_accounts += 1
            if self.rate_limit_after is not None and self.n_accounts > self.rate_limit_after:
                return Resp(429)
            return Resp(200, {"marginSummary": {"accountValue": "1000", "totalNtlPos": "500"},
                              "assetPositions": [{"position": {"coin": "BTC", "szi": "-0.01",
                                                               "leverage": {"type": "cross", "value": 3}}}]})
        if t == "metaAndAssetCtxs":
            return Resp(200, [{"universe": [{"name": "BTC"}]}, [{"midPx": "50000", "funding": "0.00001"}]])
        return Resp(400)


class Runs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def api(self, venue):
        clk = FakeClock()
        sess = Session(post=venue.post, get=venue.get)
        return C.Api(sess, sleep=clk.sleep, clock=clk), sess

    def test_first_run_of_the_day_then_an_hourly_run(self):
        venue = Venue()
        api, sess = self.api(venue)
        out = C.run(api, self.data, NOW)
        day = self.data / "daily" / "2026-12-15"
        for f in ("leaderboard.json.gz", "vaults.json.gz", "vault_details.json.gz", "cohorts.json"):
            self.assertTrue((day / f).exists(), f)
        self.assertEqual(out["daily"]["rows"], 1200)
        coh = C.read_doc(day / "cohorts.json")
        self.assertEqual(coh["meta"]["sha256"], C.SHA)
        self.assertEqual({k: len(v) for k, v in coh["cohorts"].items()},
                         {"TOP_PNL": 60, "TOP_ROI": 60, "TOP_ALLTIME": 60, "LOSERS": 60, "RANDOM": 60})
        self.assertNotIn(a(5), set().union(*coh["cohorts"].values()))       # it is a vault
        self.assertEqual(len(coh["tracked_vaults"]), len(C.OPERATOR_VAULTS) + 8 + 1)
        top = C.read_doc(self.data / "vault_top" / "2026-12.json")
        self.assertEqual(len(top["picked"]), 5)
        lb = C.read_doc(day / "leaderboard.json.gz")
        self.assertEqual(len(lb["rows"]), 1200)
        hour = C.read_doc(self.data / "hourly" / "2026-12-15" / "0040.json.gz")
        polled = {r[0] for r in hour["accounts"]}
        self.assertTrue(set(coh["cohorts"]["TOP_PNL"]) <= polled)
        self.assertTrue(set(C.OPERATOR_VAULTS) <= polled)
        self.assertIn(coh["hlp"], polled)
        self.assertTrue({x[0] for x in top["picked"]} <= polled)
        self.assertEqual(hour["markets"]["BTC"][0], 50000.0)
        self.assertEqual(hour["meta"]["failed"], 0)
        self.assertIsNone(hour["meta"]["stopped"])

        gets = len(sess.gets)
        api2, sess2 = self.api(venue)
        out2 = C.run(api2, self.data, NOW.replace(hour=1))
        self.assertNotIn("daily", out2)
        self.assertEqual(sess2.gets, [])
        self.assertEqual(gets, 2)
        self.assertTrue((self.data / "hourly" / "2026-12-15" / "0140.json.gz").exists())

        nxt = dt.datetime(2027, 1, 1, 0, 40, tzinfo=dt.timezone.utc)
        api3, _ = self.api(venue)
        C.run(api3, self.data, nxt)
        self.assertTrue((self.data / "vault_top" / "2027-01.json").exists())
        self.assertEqual(C.current_vault_top(self.data, nxt),
                         [x[0] for x in C.read_doc(self.data / "vault_top" / "2027-01.json")["picked"]])

    def test_rate_limited_daily_writes_nothing_and_skips_the_hour(self):
        api, sess = self.api(Venue(rate_limit_vaults=True))
        out = C.run(api, self.data, NOW)
        self.assertTrue(out["daily"].startswith("stopped"))
        self.assertEqual(out["hourly"], "skipped")
        self.assertFalse((self.data / "daily" / "2026-12-15" / "cohorts.json").exists())
        self.assertFalse((self.data / "vault_top").exists())
        self.assertFalse(any(p["type"] == "clearinghouseState" for p in sess.posts))

    def test_rate_limit_mid_hour_keeps_what_was_read(self):
        api, _ = self.api(Venue())
        C.run(api, self.data, NOW)
        api2, _ = self.api(Venue(rate_limit_after=10))
        out = C.run(api2, self.data, NOW.replace(hour=2))
        self.assertIn("429", out["hourly"]["stopped"])
        self.assertEqual(out["hourly"]["read"], 10)
        self.assertGreater(out["hourly"]["unasked"], 0)
        hour = C.read_doc(self.data / "hourly" / "2026-12-15" / "0240.json.gz")
        self.assertIsNone(hour["markets"])

    def test_a_failed_daily_still_polls_the_last_cohorts(self):
        api, _ = self.api(Venue())
        C.run(api, self.data, NOW)
        broken = Venue()
        broken.lb = b'{"leaderboardRows": [{"ethAddress": "0x1"'
        api2, _ = self.api(broken)
        out = C.run(api2, self.data, NOW + dt.timedelta(days=1))
        self.assertTrue(out["daily"].startswith("failed"))
        self.assertEqual(out["hourly"]["cohorts_day"], "2026-12-15")
        self.assertEqual(out["hourly"]["read"], out["hourly"]["accounts"])
        self.assertGreater(out["hourly"]["accounts"], 200)

    def test_the_lock_keeps_runs_apart_and_health_counts_only(self):
        with open(self.data / ".lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with mock.patch.dict(os.environ, {"SMARTMONEY_DATA": str(self.data)}), \
                    mock.patch.object(C, "Api", side_effect=AssertionError("no venue while locked")), \
                    mock.patch("sys.stdout"):
                self.assertEqual(C.main([]), 0)
        api, _ = self.api(Venue())
        C.run(api, self.data, NOW)
        text = C.health(self.data, NOW + dt.timedelta(hours=1))
        self.assertIn("2026-12-15  hourly files  1  daily ok", text)
        self.assertNotIn("return", text.lower())


class Frozen(unittest.TestCase):
    """The collector stays self-contained, and agrees with the pre-registration."""

    def test_only_the_standard_library_and_requests(self):
        tree = ast.parse(Path(C.__file__).read_text())
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots |= {n.name.split(".")[0] for n in node.names}
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots - set(sys.stdlib_module_names) - {"__future__"}, {"requests"})

    def test_the_rules_match_the_prereg(self):
        text = (Path(C.__file__).parent / "PREREG_top_traders.md").read_text()
        for v in C.OPERATOR_VAULTS:
            self.assertIn(v, text)
        for phrase in ("account value >= $100,000", "30-day volume <= 100 x account value",
                       "the 60 eligible accounts", "30-day P&L >= $100,000", "TVL >= $250,000",
                       "at least 180 days old", "trailing 180-day", "the 5 vaults",
                       "account value >= $10,000", ":40 UTC", "Steps that start below $1,000"):
            self.assertIn(phrase, text)
        self.assertEqual((C.MIN_EQUITY, C.MAX_TURNOVER, C.ROI_MIN_PNL, C.LIST_SIZE, C.STORE_MIN_AV),
                         (100_000.0, 100.0, 100_000.0, 60, 10_000.0))
        self.assertEqual((C.VAULT_MIN_TVL, C.VAULT_MIN_AGE_DAYS, C.VAULT_LOOKBACK_DAYS, C.VAULT_TOP_N,
                          C.VAULT_MIN_STEP_AV), (250_000.0, 180, 180, 5, 1_000.0))


if __name__ == "__main__":
    unittest.main()

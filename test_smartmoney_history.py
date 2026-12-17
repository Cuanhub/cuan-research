"""The history downloader for idea #25 on synthetic data only; no network."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from research.smartmoney import collect as C
from research.smartmoney import history as H

T0 = 1_700_000_000_000
DAY = 86_400_000


def a(i):
    return "0x%040x" % i


def series(n=5, v=100.0):
    return [[T0 + k * 7 * DAY, str(v + k)] for k in range(n)]


def portfolio():
    h = {"accountValueHistory": series(), "pnlHistory": series(v=0.0), "vlm": "1234.5"}
    return [["day", h], ["week", h], ["allTime", h], ["perpAllTime", h]]


class Keep(unittest.TestCase):
    def test_account_keeps_the_all_time_and_perp_windows(self):
        rec = H.keep_account(portfolio())
        self.assertEqual(set(rec["windows"]), {"allTime", "perpAllTime"})
        self.assertEqual(rec["windows"]["allTime"]["av"][0], [T0, 100.0])
        self.assertEqual(rec["windows"]["allTime"]["vlm"], 1234.5)

    def test_vault_keeps_flags(self):
        rec = H.keep_vault({"portfolio": portfolio(), "name": "V" * 99, "leader": a(1).upper().replace("0X", "0x"),
                            "isClosed": True, "allowDeposits": False, "relationship": {"type": "normal"},
                            "leaderFraction": "0.2", "leaderCommission": 0.1})
        self.assertEqual((rec["closed"], rec["allow_deposits"], rec["relationship"]), (True, False, "normal"))
        self.assertEqual(len(rec["name"]), 60)
        self.assertEqual(rec["leader"], a(1))

    def test_bad_shapes_are_refused(self):
        for bad in (None, 5, [["day", {}]], [["allTime", "x"]]):
            self.assertIsNone(H.keep_account(bad))
        self.assertIsNone(H.keep_vault({"portfolio": [["day", {}]]}))
        self.assertIsNone(H.keep_vault("nope"))


class Seq(list):
    """Replies given one after another (a plain list is itself a reply)."""


class FakeApi:
    def __init__(self, replies):
        self.replies = replies          # address -> reply, exception, or Seq of them in order
        self.n429 = 0
        self.asked = []

    def info(self, body, weight):
        addr = body.get("user") or body.get("vaultAddress")
        self.asked.append(addr)
        r = self.replies[addr]
        if isinstance(r, Seq):
            r = r.pop(0) if len(r) > 1 else r[0]
        if isinstance(r, Exception):
            raise r
        return r


class Fetch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_resumes_skips_what_is_on_disk_and_logs_failures(self):
        (self.dest / "accounts").mkdir()
        C.write_doc(self.dest / "accounts" / f"{a(1)}.json.gz", {"windows": {}})
        api = FakeApi({a(2): portfolio(), a(3): C.FetchError("HTTP 500"), a(4): {"unexpected": 1}})
        out = H.fetch_all("accounts", [a(1), a(2), a(3), a(4), "junk"], api, self.dest,
                          sleep=lambda s: None, out=lambda s: None)
        self.assertEqual(api.asked, [a(2), a(3), a(4)])
        self.assertEqual((out["todo"], out["fetched"], out["failed"]), (3, 1, 2))
        self.assertTrue((self.dest / "accounts" / f"{a(2)}.json.gz").exists())
        fails = [json.loads(x) for x in (self.dest / "failures.jsonl").read_text().splitlines()]
        self.assertEqual([f["addr"] for f in fails], [a(3), a(4)])
        api2 = FakeApi({a(3): portfolio(), a(4): portfolio()})
        H.fetch_all("accounts", [a(1), a(2), a(3), a(4)], api2, self.dest, sleep=lambda s: None, out=lambda s: None)
        self.assertEqual(api2.asked, [a(3), a(4)])

    def test_rate_limits_pause_then_retry_the_same_address(self):
        slept = []
        api = FakeApi({a(1): Seq([C.RateLimited("3 429s"), portfolio()]),
                       a(2): {"portfolio": portfolio(), "isClosed": False}})
        out = H.fetch_all("vaults", [a(1), a(2)], api, self.dest, sleep=slept.append, out=lambda s: None)
        self.assertEqual(slept, [H.PAUSE_SEC])
        self.assertEqual(api.asked, [a(1), a(1), a(2)])
        self.assertEqual(out["fetched"], 1)        # a(1)'s reply was an account shape, not a vault
        self.assertEqual(out["pauses"], 1)

    def test_too_many_pauses_stop_the_run(self):
        api = FakeApi({a(1): C.RateLimited("3 429s")})
        msgs = []
        out = H.fetch_all("accounts", [a(1)], api, self.dest, sleep=lambda s: None, out=msgs.append)
        self.assertEqual(out["pauses"], H.MAX_PAUSES + 1)
        self.assertIn("rerun to resume", msgs[-1])


class Universe(unittest.TestCase):
    def test_fetched_once_fingerprinted_then_frozen(self):
        zero = {"pnl": "0", "roi": "0", "vlm": "1"}
        rows = [{"ethAddress": a(i), "accountValue": "5", "windowPerformances":
                 [["day", zero], ["week", zero], ["month", zero], ["allTime", zero]]} for i in range(1200)]
        lb = json.dumps({"leaderboardRows": rows}).encode()
        vs = [{"apr": 0, "summary": {"name": "v", "vaultAddress": a(i), "leader": a(9), "tvl": "1",
                                     "isClosed": i % 2 == 0, "relationship": {"type": "normal"},
                                     "createTimeMillis": T0}} for i in range(1100, 1250)]
        vl = json.dumps(vs).encode()

        class Api:
            calls = 0

            def stream(self, url):
                Api.calls += 1
                body = lb if url == C.LEADERBOARD_URL else vl
                return iter([body[k:k + 1000] for k in range(0, len(body), 1000)])

        with tempfile.TemporaryDirectory() as d:
            meta = H.fetch_universe(Api(), Path(d))
            self.assertEqual(meta["leaderboard_sha256"], hashlib.sha256(lb).hexdigest())
            self.assertEqual(meta["vaults_sha256"], hashlib.sha256(vl).hexdigest())
            self.assertEqual((meta["accounts"], meta["vaults"]), (1200, 150))
            self.assertEqual(H.fetch_universe(Api(), Path(d)), meta)
            self.assertEqual(Api.calls, 2)
            accts, vaults = H.targets("accounts", Path(d)), H.targets("vaults", Path(d))
            self.assertEqual(len(vaults), 150)
            self.assertEqual(len(accts), 1100)                 # 100 listed accounts are vaults
            self.assertFalse(set(accts) & set(vaults))
            self.assertIn("accounts: 0/1100 on disk", H.status(Path(d)))


class Pacing(unittest.TestCase):
    def test_bulk_pace(self):
        t = [0.0]
        slept = []

        def sleep(s):
            slept.append(s)
            t[0] += s

        class S:
            def post(self, url, json, timeout):
                class R:
                    status_code = 200

                    def json(self):
                        return [1]
                return R()

        api = H.BulkApi(sec_per_weight=0.05, session=S(), sleep=sleep, clock=lambda: t[0])
        api.info({"type": "portfolio"}, 20)
        api.info({"type": "portfolio"}, 20)
        self.assertEqual(slept, [1.0])
        self.assertFalse(api.past_deadline())


if __name__ == "__main__":
    unittest.main()

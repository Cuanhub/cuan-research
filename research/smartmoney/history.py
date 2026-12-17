"""Download the venue's account and vault histories for the historical study
(research/smartmoney/PREREG_top_traders_history.md).

Read-only. Run from a research machine, which has its own rate budget; the
live host's budget belongs to trading. Resumable: one file per address, and an
address already on disk is never fetched again. The universe (leaderboard
and vault list) is downloaded once and then frozen.

    python -m research.smartmoney.history universe   # once
    python -m research.smartmoney.history vaults     # every listed vault
    python -m research.smartmoney.history accounts   # every listed account
    python -m research.smartmoney.history status     # counts only
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence

from research.smartmoney import collect as C

CACHE = Path(__file__).resolve().parents[1] / "backtest" / "cache" / "hl_history"
SEC_PER_WEIGHT = 0.057          # ~1,050 request weight a minute
W_HISTORY = 20                  # portfolio, vaultDetails
PAUSE_SEC = 300.0               # after three 429s in a row
MAX_PAUSES = 12
WINDOWS = ("allTime", "perpAllTime")


class BulkApi(C.Api):
    """The collector's client (retries, 429 handling), paced for a bulk fetch."""

    def __init__(self, sec_per_weight: float = SEC_PER_WEIGHT, **kw: Any) -> None:
        super().__init__(deadline_sec=10.0 ** 9, **kw)
        self.spw = sec_per_weight

    def _pace(self, weight: int) -> None:
        now = self.clock()
        if now < self.next_ok:
            self.sleep(self.next_ok - now)
            now = self.next_ok
        self.next_ok = now + weight * self.spw


def _windows(portfolio: Any) -> Optional[Dict[str, Any]]:
    try:
        pf = dict(portfolio or [])
    except (TypeError, ValueError):
        return None
    out: Dict[str, Any] = {}
    for w in WINDOWS:
        h = pf.get(w)
        if not isinstance(h, dict):
            continue
        out[w] = {"av": C.parse_history(h.get("accountValueHistory")),
                  "pnl": C.parse_history(h.get("pnlHistory")),
                  "vlm": C.num(h.get("vlm"))}
    return out if "allTime" in out else None


def keep_account(js: Any) -> Optional[Dict[str, Any]]:
    """The parts of a `portfolio` reply the study uses."""
    w = _windows(js)
    return {"windows": w} if w else None


def keep_vault(js: Any) -> Optional[Dict[str, Any]]:
    """The parts of a `vaultDetails` reply the study uses."""
    if not isinstance(js, dict):
        return None
    w = _windows(js.get("portfolio"))
    if not w:
        return None
    rel = js.get("relationship")
    return {"windows": w, "name": str(js.get("name") or "")[:60], "leader": C.addr(js.get("leader")),
            "closed": js.get("isClosed") is True, "allow_deposits": js.get("allowDeposits") is True,
            "relationship": rel.get("type") if isinstance(rel, dict) else None,
            "leader_fraction": C.num(js.get("leaderFraction")),
            "leader_commission": C.num(js.get("leaderCommission"))}


def _hashed(chunks: Iterable[bytes], h: Any) -> Iterator[bytes]:
    for c in chunks:
        h.update(c)
        yield c


def fetch_universe(api: C.Api, dest: Path = CACHE) -> Dict[str, Any]:
    """The leaderboard and vault list as of now, once; later calls reuse it."""
    path = dest / "universe.json.gz"
    if path.exists():
        doc = C.read_doc(path)
        return dict(doc["meta"])
    h_lb, h_v = hashlib.sha256(), hashlib.sha256()
    rows: List[List[Any]] = []
    bad = 0
    for item in C.iter_array_items(_hashed(api.stream(C.LEADERBOARD_URL), h_lb), key="leaderboardRows"):
        r = C.parse_leader_row(item)
        if r is None:
            bad += 1
        else:
            rows.append(r)
    vaults: List[Dict[str, Any]] = []
    vbad = 0
    for item in C.iter_array_items(_hashed(api.stream(C.VAULTS_URL), h_v)):
        v = C.parse_vault_summary(item)
        if v is None:
            vbad += 1
        else:
            vaults.append(v)
    if len(rows) < 1000 or len(vaults) < 100:
        raise C.FetchError(f"universe too small: {len(rows)} accounts, {len(vaults)} vaults")
    meta = {"t": C.iso(dt.datetime.now(dt.timezone.utc)), "leaderboard_sha256": h_lb.hexdigest(),
            "vaults_sha256": h_v.hexdigest(), "accounts": len(rows), "accounts_bad": bad,
            "vaults": len(vaults), "vaults_bad": vbad}
    C.write_doc(path, {"meta": meta, "fields": C.LEADER_FIELDS, "accounts": rows, "vaults": vaults})
    return meta


def targets(kind: str, dest: Path = CACHE) -> List[str]:
    """Every listed vault, or every listed account that is not a vault."""
    doc = C.read_doc(dest / "universe.json.gz")
    vaults = [v["addr"] for v in doc["vaults"]]
    if kind == "vaults":
        return sorted(set(vaults))
    vset = set(vaults)
    return sorted({r[0] for r in doc["accounts"]} - vset)


def fetch_all(kind: str, addrs: Sequence[str], api: C.Api, dest: Path = CACHE,
              sleep: Callable[[float], None] = time.sleep, report_every: int = 500,
              out: Callable[[str], None] = print) -> Dict[str, int]:
    """Fetch each address's history unless it is already on disk."""
    folder = dest / kind
    folder.mkdir(parents=True, exist_ok=True)
    body = (lambda a: {"type": "portfolio", "user": a}) if kind == "accounts" else \
        (lambda a: {"type": "vaultDetails", "vaultAddress": a})
    keep = keep_account if kind == "accounts" else keep_vault
    todo = [a for a in addrs if C.addr(a) == a and not (folder / f"{a}.json.gz").exists()]
    done = failed = pauses = 0
    t0 = time.monotonic()
    i = 0
    while i < len(todo):
        a = todo[i]
        try:
            js = api.info(body(a), W_HISTORY)
        except C.RateLimited:
            pauses += 1
            if pauses > MAX_PAUSES:
                out(f"{kind}: stopping after {MAX_PAUSES} rate-limit pauses; rerun to resume")
                break
            sleep(PAUSE_SEC)
            continue                     # the same address again
        except C.FetchError as e:
            failed += 1
            with open(dest / "failures.jsonl", "a") as f:
                f.write(json.dumps({"kind": kind, "addr": a, "error": str(e)[:200]}) + "\n")
            i += 1
            continue
        rec = keep(js)
        if rec is None:
            failed += 1
            with open(dest / "failures.jsonl", "a") as f:
                f.write(json.dumps({"kind": kind, "addr": a, "error": "unexpected shape"}) + "\n")
        else:
            C.write_doc(folder / f"{a}.json.gz", rec)
            done += 1
        i += 1
        if report_every and i % report_every == 0:
            rate = i / max(time.monotonic() - t0, 1e-9)
            out(f"{kind}: {i}/{len(todo)} this run, failed {failed}, "
                f"~{(len(todo) - i) / max(rate, 1e-9) / 3600:.1f} h left, 429s {api.n429}")
    return {"todo": len(todo), "fetched": done, "failed": failed, "pauses": pauses, "n429": api.n429}


def status(dest: Path = CACHE) -> str:
    if not (dest / "universe.json.gz").exists():
        return "no universe yet"
    lines = [json.dumps(C.read_doc(dest / "universe.json.gz")["meta"])]
    for kind in ("vaults", "accounts"):
        want = targets(kind, dest)
        have = len(list((dest / kind).glob("*.json.gz"))) if (dest / kind).is_dir() else 0
        lines.append(f"{kind}: {have}/{len(want)} on disk")
    fails = (dest / "failures.jsonl").read_text().splitlines() if (dest / "failures.jsonl").exists() else []
    lines.append(f"failure lines: {len(fails)}")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["status"]:
        print(status())
        return 0
    if args == ["universe"]:
        print(json.dumps(fetch_universe(BulkApi())))
        return 0
    if args in (["vaults"], ["accounts"]):
        print(json.dumps(fetch_all(args[0], targets(args[0]), BulkApi())), flush=True)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())

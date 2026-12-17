"""Forward collector for idea #25: Hyperliquid's top traders and vaults.

Read-only: it sends no orders and holds no keys. The rules are frozen with
research/smartmoney/PREREG_top_traders.md.

Runs hourly at :40 UTC. The first run of each UTC day also downloads the
public leaderboard and vault list, reads the tracked vaults' histories and
writes the day's cohorts. Every run then reads the positions of every
tracked account, and the market context (mids, funding, volume) right after.

Self-contained on purpose (standard library and requests only): the server
runs a byte-identical copy outside the repository, and every file it writes
records this file's SHA-256. Files go under SMARTMONEY_DATA (default: data/
beside this file). They hold other accounts' public addresses and are never
committed.

    python collect.py            one run (what the timer starts)
    python collect.py --health   data-health counts only; no returns
"""
from __future__ import annotations

import codecs
import datetime as dt
import fcntl
import gzip
import hashlib
import json
import math
import os
import random
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Set

import requests

INFO_URL = "https://api.hyperliquid.xyz/info"
LEADERBOARD_URL = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
VAULTS_URL = "https://stats-data.hyperliquid.xyz/Mainnet/vaults"

# Four public vaults picked by hand on 2026-12-15. Their addresses are not
# part of this public copy; the deployed collector lists them here.
OPERATOR_VAULTS: tuple = ()

# The trader cohorts (PREREG "The trader cohorts").
MIN_EQUITY = 100_000.0
MAX_TURNOVER = 100.0            # 30-day volume / account value
ROI_MIN_PNL = 100_000.0
LIST_SIZE = 60
STORE_MIN_AV = 10_000.0         # leaderboard rows kept on disk
# The vaults (PREREG "Vaults").
VAULT_MIN_TVL = 250_000.0
VAULT_MIN_AGE_DAYS = 180
VAULT_LOOKBACK_DAYS = 180
VAULT_TOP_N = 5
VAULT_MIN_STEP_AV = 1_000.0

# Pacing. The venue allows 1200 request weight a minute per IP, shared with
# the live trader and the trend book; 0.25 s per unit keeps this job <= 240.
SEC_PER_WEIGHT = 0.25
W_ACCOUNT = 2                   # clearinghouseState
W_HEAVY = 20                    # vaultDetails, metaAndAssetCtxs
RETRY_429_SEC = 30.0
MAX_429_IN_A_ROW = 3
MAX_FAILS_IN_A_ROW = 15
DEADLINE_SEC = 20 * 60
MAX_DOWNLOAD_BYTES = 200 * 2**20
TIMEOUT = (10, 60)

DAY_MS = 86_400_000
ADDR_RE = re.compile(r"^0x[0-9a-f]{40}$")
WINDOWS = ("day", "week", "month", "allTime")
LEADER_FIELDS = ["address", "account_value"] + [f"{w}:[pnl,roi,vlm]" for w in WINDOWS]
POSITION_FIELDS = ["coin", "szi", "entry_px", "position_value", "unrealized_pnl",
                   "leverage_type", "leverage", "liquidation_px"]
MARKET_FIELDS = ["mid", "mark", "oracle", "funding_1h", "open_interest", "day_ntl_vlm",
                 "impact_bid", "impact_ask", "delisted"]


def source_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


SHA = source_sha256()


class FetchError(Exception):
    """One read failed; the caller records the gap and carries on."""


class RateLimited(Exception):
    """The venue said 429 three times running; the run stops asking."""


# --------------------------------------------------------------------------
# Small helpers

def num(x: Any) -> Optional[float]:
    if isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def addr(x: Any) -> Optional[str]:
    if not isinstance(x, str):
        return None
    a = x.lower()
    return a if ADDR_RE.match(a) else None


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_ms(t: dt.datetime) -> int:
    return int(t.timestamp() * 1000)


def wall_ms() -> int:
    return int(time.time() * 1000)


def write_doc(path: Path, doc: Any) -> int:
    """Write JSON atomically (gzip if the name ends .gz); returns bytes on disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    raw = json.dumps(doc, separators=(",", ":")).encode()
    if path.suffix == ".gz":
        with gzip.open(tmp, "wb", compresslevel=6) as f:
            f.write(raw)
    else:
        tmp.write_bytes(raw)
    os.replace(tmp, path)
    return path.stat().st_size


def read_doc(path: Path) -> Any:
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    return json.loads(raw)


# --------------------------------------------------------------------------
# Streaming JSON: the leaderboard is 39 MB, and parsing it whole peaks near
# 350 MB on a server with ~500 MB free beside the live trader. This keeps one
# chunk plus one element in memory.

def iter_array_items(chunks: Iterable[bytes], key: Optional[str] = None,
                     limit: int = MAX_DOWNLOAD_BYTES) -> Iterator[Any]:
    """Yield each element of a JSON array, one at a time, from byte chunks.

    The array is the whole document, or the value of `key`, which must be the
    document's first key. Raises ValueError on any other layout, on a
    truncated document, or past `limit` bytes."""
    dec = json.JSONDecoder()
    utf8 = codecs.getincrementaldecoder("utf-8")()
    source = iter(chunks)
    buf, pos, total, eof = "", 0, 0, False

    def fill() -> bool:
        nonlocal buf, pos, total, eof
        while not eof:
            chunk = next(source, None)
            if chunk is None:
                eof = True
                text = utf8.decode(b"", final=True)
            else:
                total += len(chunk)
                if total > limit:
                    raise ValueError(f"download larger than {limit} bytes")
                text = utf8.decode(chunk)
            if text:
                buf, pos = buf[pos:] + text, 0
                return True
        return False

    def skip_ws() -> None:
        nonlocal pos
        while True:
            while pos < len(buf) and buf[pos] in " \t\r\n":
                pos += 1
            if pos < len(buf) or not fill():
                return

    def take(expected: str) -> None:
        nonlocal pos
        skip_ws()
        if pos >= len(buf):
            raise ValueError(f"truncated JSON: expected {expected!r}")
        if buf[pos] not in expected:
            raise ValueError(f"unexpected JSON layout: {buf[pos]!r}, expected {expected!r}")
        pos += 1

    def value() -> Any:
        nonlocal pos
        while True:
            skip_ws()
            try:
                v, end = dec.raw_decode(buf, pos)
            except json.JSONDecodeError:
                if not fill():
                    raise ValueError("truncated JSON") from None
                continue
            if not isinstance(v, (dict, list, str)) and not eof:
                j = end         # a bare number may be cut by the chunk edge ("12.5e" | "3")
                while j < len(buf) and buf[j] not in " \t\r\n,]}":
                    j += 1
                if j == len(buf):
                    fill()
                    continue
            pos = end
            return v

    if key is not None:
        take("{")
        k = value()
        if k != key:
            raise ValueError(f"unexpected first key {str(k)[:40]!r}")
        take(":")
    take("[")
    skip_ws()
    if pos < len(buf) and buf[pos] == "]":
        pos += 1
    else:
        while True:
            yield value()
            skip_ws()
            if pos >= len(buf):
                raise ValueError("truncated JSON")
            c = buf[pos]
            pos += 1
            if c == "]":
                break
            if c != ",":
                raise ValueError(f"unexpected JSON layout: {c!r}")
    if key is not None:
        take("},")          # the document goes on: a cut file fails here, after the last row


# --------------------------------------------------------------------------
# The venue

class Api:
    """Paced, read-only access to the venue's info endpoint and stats files."""

    def __init__(self, session: Any = None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, deadline_sec: float = DEADLINE_SEC) -> None:
        self.s = session if session is not None else requests.Session()
        self.sleep, self.clock = sleep, clock
        self.t0 = clock()
        self.deadline = self.t0 + deadline_sec
        self.next_ok = self.t0
        self.calls = self.weight = self.n429 = self.failures = 0

    def past_deadline(self) -> bool:
        return self.clock() >= self.deadline

    def _pace(self, weight: int) -> None:
        now = self.clock()
        if now < self.next_ok:
            self.sleep(self.next_ok - now)
            now = self.next_ok
        self.next_ok = now + weight * SEC_PER_WEIGHT

    def info(self, body: Dict[str, Any], weight: int) -> Any:
        in_a_row, fails = 0, 0
        while True:
            if self.past_deadline():
                raise RateLimited("run deadline reached")
            self._pace(weight)
            self.calls += 1
            self.weight += weight
            try:
                r = self.s.post(INFO_URL, json=body, timeout=TIMEOUT)
            except requests.RequestException as e:
                r, err = None, f"{type(e).__name__}"
            if r is not None and r.status_code == 429:
                self.n429 += 1
                in_a_row += 1
                if in_a_row >= MAX_429_IN_A_ROW:
                    raise RateLimited(f"{in_a_row} 429s in a row")
                self.sleep(RETRY_429_SEC)
                continue
            if r is not None and r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    err = "response is not JSON"
            elif r is not None:
                err = f"HTTP {r.status_code}"
            fails += 1
            if fails >= 3:
                self.failures += 1
                raise FetchError(f"{body.get('type')}: {err}")
            self.sleep(5.0 * fails)

    def stream(self, url: str) -> Iterator[bytes]:
        try:
            r = self.s.get(url, stream=True, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise FetchError(f"{url}: {type(e).__name__}") from None
        try:
            if r.status_code != 200:
                raise FetchError(f"{url}: HTTP {r.status_code}")
            yield from r.iter_content(chunk_size=65536)
        finally:
            r.close()


# --------------------------------------------------------------------------
# Parsing (all input is untrusted: validated, truncated, never executed)

def parse_leader_row(r: Any) -> Optional[List[Any]]:
    """[address, account value, [pnl, roi, vlm] x (day, week, month, allTime)]."""
    if not isinstance(r, dict):
        return None
    a, av = addr(r.get("ethAddress")), num(r.get("accountValue"))
    if a is None or av is None:
        return None
    try:
        perf = dict(r.get("windowPerformances") or [])
    except (TypeError, ValueError):
        return None
    out: List[Any] = [a, av]
    for w in WINDOWS:
        p = perf.get(w)
        if not isinstance(p, dict):
            return None
        vals = [num(p.get(k)) for k in ("pnl", "roi", "vlm")]
        if any(v is None for v in vals):
            return None
        out.append(vals)
    return out


def parse_vault_summary(v: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(v, dict) or not isinstance(v.get("summary"), dict):
        return None
    s = v["summary"]
    a = addr(s.get("vaultAddress"))
    if a is None:
        return None
    rel = s.get("relationship")
    rtype = rel.get("type") if isinstance(rel, dict) else None
    created = s.get("createTimeMillis")
    return {
        "addr": a,
        "leader": addr(s.get("leader")),
        "name": str(s.get("name") or "")[:60],
        "tvl": num(s.get("tvl")) or 0.0,
        "apr": num(v.get("apr")),
        "closed": s.get("isClosed") is True,
        "rel": rtype if isinstance(rtype, str) else None,
        "created": int(created) if isinstance(created, (int, float)) and not isinstance(created, bool) else None,
    }


def parse_history(h: Any) -> List[List[float]]:
    out: List[List[float]] = []
    for p in h if isinstance(h, list) else []:
        try:
            t, v = int(p[0]), num(p[1])
        except (TypeError, ValueError, IndexError):
            continue
        if v is not None:
            out.append([t, v])
    return out


def parse_vault_details(js: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(js, dict):
        return None
    try:
        pf = dict(js.get("portfolio") or [])
    except (TypeError, ValueError):
        pf = {}
    hist: Dict[str, Dict[str, List[List[float]]]] = {}
    for w in ("day", "week", "allTime"):
        h = pf.get(w)
        if isinstance(h, dict):
            hist[w] = {"av": parse_history(h.get("accountValueHistory")),
                       "pnl": parse_history(h.get("pnlHistory"))}
    followers = js.get("followers")
    return {
        "name": str(js.get("name") or "")[:60],
        "leader": addr(js.get("leader")),
        "apr": num(js.get("apr")),
        "leader_fraction": num(js.get("leaderFraction")),
        "leader_commission": num(js.get("leaderCommission")),
        "followers_listed": len(followers) if isinstance(followers, list) else None,
        "max_distributable": num(js.get("maxDistributable")),
        "allow_deposits": js.get("allowDeposits") is True,
        "closed": js.get("isClosed") is True,
        "history": hist,
    }


def parse_account(a: str, js: Any, t_ms: int) -> List[Any]:
    """[address, read time, perp account value, total notional, positions]."""
    if not isinstance(js, dict) or not isinstance(js.get("marginSummary"), dict):
        return [a, t_ms, None, None, None]
    pos: List[List[Any]] = []
    for p in js.get("assetPositions") or []:
        q = p.get("position") if isinstance(p, dict) else None
        if not isinstance(q, dict):
            continue
        coin, szi = q.get("coin"), num(q.get("szi"))
        if not isinstance(coin, str) or not coin or len(coin) > 40 or not szi:
            continue
        raw_lev = q.get("leverage")
        lev: Dict[str, Any] = raw_lev if isinstance(raw_lev, dict) else {}
        lt = lev.get("type")
        pos.append([coin, szi, num(q.get("entryPx")), num(q.get("positionValue")),
                    num(q.get("unrealizedPnl")), lt if lt in ("cross", "isolated") else None,
                    num(lev.get("value")), num(q.get("liquidationPx"))])
    ms = js["marginSummary"]
    return [a, t_ms, num(ms.get("accountValue")), num(ms.get("totalNtlPos")), pos]


def parse_markets(js: Any) -> Dict[str, List[Optional[float]]]:
    if not (isinstance(js, list) and len(js) == 2 and isinstance(js[0], dict)
            and isinstance(js[0].get("universe"), list) and isinstance(js[1], list)
            and len(js[0]["universe"]) == len(js[1])):
        raise FetchError("metaAndAssetCtxs: unexpected layout")
    out: Dict[str, List[Optional[float]]] = {}
    for u, c in zip(js[0]["universe"], js[1]):
        if not (isinstance(u, dict) and isinstance(c, dict)):
            continue
        name = u.get("name")
        if not isinstance(name, str) or not name or len(name) > 40:
            continue
        raw_imp = c.get("impactPxs")
        imp: List[Any] = raw_imp if isinstance(raw_imp, list) else []
        out[name] = [num(c.get("midPx")), num(c.get("markPx")), num(c.get("oraclePx")),
                     num(c.get("funding")), num(c.get("openInterest")), num(c.get("dayNtlVlm")),
                     num(imp[0]) if len(imp) > 0 else None, num(imp[1]) if len(imp) > 1 else None,
                     1.0 if u.get("isDelisted") is True else 0.0]
    return out


# --------------------------------------------------------------------------
# The rules (PREREG "The trader cohorts" and "Vaults")

def eligible(rows: Sequence[List[Any]], vaults: Set[str]) -> List[List[Any]]:
    """Not a vault, >= $100k, active, and not a market maker (volume <= 100x)."""
    return [r for r in rows if r[0] not in vaults and r[1] >= MIN_EQUITY
            and 0 < r[4][2] <= MAX_TURNOVER * r[1]]


def select_cohorts(rows: Sequence[List[Any]], vaults: Set[str], day: dt.date) -> Dict[str, List[str]]:
    el = eligible(rows, vaults)

    def top(pool: Iterable[List[Any]], key: Callable[[List[Any]], Any]) -> List[str]:
        return [r[0] for r in sorted(pool, key=key)[:LIST_SIZE]]

    out = {
        "TOP_PNL": top(el, lambda r: (-r[4][0], r[0])),
        "TOP_ROI": top((r for r in el if r[4][0] >= ROI_MIN_PNL), lambda r: (-r[4][1], r[0])),
        "TOP_ALLTIME": top(el, lambda r: (-r[5][0], r[0])),
        "LOSERS": top(el, lambda r: (r[4][0], r[0])),
    }
    taken = set().union(*out.values())
    pool = sorted(r[0] for r in el if r[0] not in taken)
    out["RANDOM"] = random.Random(int(day.strftime("%Y%m%d"))).sample(pool, min(LIST_SIZE, len(pool)))
    return out


def vault_candidates(vaults: Sequence[Dict[str, Any]], now_ms: int) -> List[str]:
    """Open, not HLP-family, TVL >= $250k, at least 180 days old."""
    return sorted(v["addr"] for v in vaults
                  if not v["closed"] and v["rel"] == "normal" and v["tvl"] >= VAULT_MIN_TVL
                  and v["created"] is not None and now_ms - v["created"] >= VAULT_MIN_AGE_DAYS * DAY_MS)


def hlp_address(vaults: Sequence[Dict[str, Any]]) -> Optional[str]:
    parents = [v["addr"] for v in vaults if v["rel"] == "parent"]
    return parents[0] if len(parents) == 1 else None


def trailing_return(av: Sequence[Sequence[float]], pnl: Sequence[Sequence[float]],
                    now_ms: int, days: int) -> Optional[float]:
    """Time-weighted return over the last `days`, chained from a vault's history.

    Each step earns its change in P&L over the account value at its start, so
    deposits and withdrawals (which move the value, not the P&L) are not
    performance. None if the history does not reach back that far."""
    pv = {int(t): v for t, v in pnl}
    pts = sorted((int(t), a, pv[int(t)]) for t, a in av if int(t) in pv)
    start = now_ms - days * DAY_MS
    base = [i for i, p in enumerate(pts) if p[0] <= start]
    if not base:
        return None
    g = 1.0
    for (_, a0, p0), (_, _, p1) in zip(pts[base[-1]:], pts[base[-1] + 1:]):
        if a0 >= VAULT_MIN_STEP_AV:
            g = max(g * (1.0 + (p1 - p0) / a0), 0.0)
    return g - 1.0


def select_vault_top(candidates: Sequence[str], details: Dict[str, Optional[Dict[str, Any]]],
                     now_ms: int) -> List[List[Any]]:
    """VAULT_TOP5: [address, trailing 180-day return] for the best five."""
    scored = []
    for a in candidates:
        d = details.get(a)
        if not d or d["closed"] or not d["allow_deposits"] or "allTime" not in d["history"]:
            continue
        h = d["history"]["allTime"]
        r = trailing_return(h["av"], h["pnl"], now_ms, VAULT_LOOKBACK_DAYS)
        if r is not None:
            scored.append((-r, a))
    return [[a, -s] for s, a in sorted(scored)[:VAULT_TOP_N]]


# --------------------------------------------------------------------------
# The runs

def daily(api: Api, data: Path, now: dt.datetime) -> Dict[str, Any]:
    """Leaderboard, vault list, vault histories, then the day's cohorts (last:
    their file's existence marks the day as done)."""
    ddir = data / "daily" / now.date().isoformat()
    now_ms = to_ms(now)
    meta = {"t": iso(now), "sha256": SHA}

    rows: List[List[Any]] = []
    n_rows = n_bad = 0
    for item in iter_array_items(api.stream(LEADERBOARD_URL), key="leaderboardRows"):
        n_rows += 1
        r = parse_leader_row(item)
        if r is None:
            n_bad += 1
        elif r[1] >= STORE_MIN_AV:
            rows.append(r)
    if n_rows < 1000:
        raise FetchError(f"leaderboard has only {n_rows} rows")
    vaults: List[Dict[str, Any]] = []
    n_vbad = 0
    for item in iter_array_items(api.stream(VAULTS_URL)):
        v = parse_vault_summary(item)
        if v is None:
            n_vbad += 1
        else:
            vaults.append(v)
    if len(vaults) < 100:
        raise FetchError(f"vault list has only {len(vaults)} vaults")

    cohorts = select_cohorts(rows, {v["addr"] for v in vaults}, now.date())
    hlp = hlp_address(vaults)
    candidates = vault_candidates(vaults, now_ms)
    tracked = sorted(set(OPERATOR_VAULTS) | set(candidates) | ({hlp} if hlp else set()))
    details: Dict[str, Optional[Dict[str, Any]]] = {}
    for a in tracked:
        try:
            details[a] = parse_vault_details(api.info({"type": "vaultDetails", "vaultAddress": a}, W_HEAVY))
        except FetchError:
            details[a] = None

    top_file = data / "vault_top" / f"{now:%Y-%m}.json"
    picked = None
    if not top_file.exists():
        picked = select_vault_top(candidates, details, now_ms)
        write_doc(top_file, {"meta": meta, "month": f"{now:%Y-%m}", "picked": picked,
                             "candidates": len(candidates)})

    sizes = {
        "leaderboard": write_doc(ddir / "leaderboard.json.gz", {
            "meta": {**meta, "rows_total": n_rows, "rows_bad": n_bad, "kept_min_av": STORE_MIN_AV},
            "fields": LEADER_FIELDS, "rows": rows}),
        "vaults": write_doc(ddir / "vaults.json.gz", {
            "meta": {**meta, "bad": n_vbad}, "vaults": vaults}),
        "vault_details": write_doc(ddir / "vault_details.json.gz", {"meta": meta, "vaults": details}),
    }
    equity = {r[0]: r[1] for r in rows}
    members = sorted(set().union(*cohorts.values()))
    write_doc(ddir / "cohorts.json", {
        "meta": meta, "cohorts": cohorts, "equity": {a: equity[a] for a in members},
        "hlp": hlp, "operator_vaults": list(OPERATOR_VAULTS), "tracked_vaults": tracked})
    return {"rows": n_rows, "kept": len(rows), "bad": n_bad, "vaults": len(vaults),
            "tracked_vaults": len(tracked), "details_failed": sum(d is None for d in details.values()),
            "cohorts": {k: len(v) for k, v in cohorts.items()}, "vault_top": picked, "bytes": sizes}


def latest_cohorts(data: Path, day: dt.date) -> Optional[Dict[str, Any]]:
    root = data / "daily"
    if not root.is_dir():
        return None
    days = sorted(p.name for p in root.iterdir()
                  if p.is_dir() and p.name <= day.isoformat() and (p / "cohorts.json").exists())
    if not days:
        return None
    doc = read_doc(root / days[-1] / "cohorts.json")
    if not isinstance(doc, dict):
        return None
    doc["day"] = days[-1]
    return doc


def current_vault_top(data: Path, now: dt.datetime) -> List[str]:
    root = data / "vault_top"
    months = sorted(p.name for p in root.glob("*.json") if p.stem <= f"{now:%Y-%m}") if root.is_dir() else []
    if not months:
        return []
    return [a for a, _ in read_doc(root / months[-1]).get("picked", [])]


def poll_list(cohorts_doc: Optional[Dict[str, Any]], vault_top: Sequence[str]) -> List[str]:
    s = set(OPERATOR_VAULTS) | set(vault_top)
    if cohorts_doc:
        for lst in cohorts_doc.get("cohorts", {}).values():
            s |= set(lst)
        if cohorts_doc.get("hlp"):
            s.add(cohorts_doc["hlp"])
    return sorted(a for a in s if addr(a) == a)


def hourly(api: Api, data: Path, now: dt.datetime, cohorts_doc: Optional[Dict[str, Any]],
           vault_top: Sequence[str]) -> Dict[str, Any]:
    addrs = poll_list(cohorts_doc, vault_top)
    accounts: List[List[Any]] = []
    failed = in_a_row = 0
    stopped = None
    for a in addrs:
        t = wall_ms()
        try:
            accounts.append(parse_account(a, api.info({"type": "clearinghouseState", "user": a}, W_ACCOUNT), t))
            in_a_row = 0
        except FetchError:
            accounts.append([a, t, None, None, None])
            failed += 1
            in_a_row += 1
            if in_a_row >= MAX_FAILS_IN_A_ROW:
                stopped = "network"
                break
        except RateLimited as e:
            stopped = str(e)
            break
    markets, t_markets = None, None
    if stopped is None:
        try:
            markets = parse_markets(api.info({"type": "metaAndAssetCtxs"}, W_HEAVY))
            t_markets = wall_ms()
        except FetchError:
            stopped = "markets unreadable"
        except RateLimited as e:
            stopped = str(e)
    out = {"accounts": len(addrs), "read": len(accounts) - failed, "failed": failed,
           "unasked": len(addrs) - len(accounts), "markets": len(markets) if markets else 0,
           "stopped": stopped, "cohorts_day": cohorts_doc.get("day") if cohorts_doc else None}
    write_doc(data / "hourly" / now.date().isoformat() / f"{now:%H%M}.json.gz", {
        "meta": {"t": iso(now), "sha256": SHA, **out},
        "account_fields": ["address", "t_ms", "perp_account_value", "total_ntl_pos", "positions"],
        "position_fields": POSITION_FIELDS, "market_fields": MARKET_FIELDS,
        "accounts": accounts, "t_markets": t_markets, "markets": markets})
    return out


def run(api: Api, data: Path, now: dt.datetime) -> Dict[str, Any]:
    out: Dict[str, Any] = {"t": iso(now), "sha256": SHA[:12]}
    if not (data / "daily" / now.date().isoformat() / "cohorts.json").exists():
        try:
            out["daily"] = daily(api, data, now)
        except RateLimited as e:
            out["daily"] = f"stopped: {e}"
            out["hourly"] = "skipped"
            return out
        except (FetchError, ValueError, KeyError, TypeError, OSError) as e:
            out["daily"] = f"failed: {type(e).__name__}: {str(e)[:200]}"
    out["hourly"] = hourly(api, data, now, latest_cohorts(data, now.date()), current_vault_top(data, now))
    return out


def health(data: Path, now: dt.datetime, days: int = 7) -> str:
    """Counts only: runs, files, gaps, 429s, disk. Never a return."""
    lines = [f"data: {data}"]
    for k in range(days - 1, -1, -1):
        d = (now - dt.timedelta(days=k)).date().isoformat()
        hdir = data / "hourly" / d
        n = len(list(hdir.glob("*.json.gz"))) if hdir.is_dir() else 0
        daily_ok = (data / "daily" / d / "cohorts.json").exists()
        lines.append(f"{d}  hourly files {n:2d}  daily {'ok' if daily_ok else '--'}")
    runs = data / "runs.jsonl"
    if runs.exists():
        recent = [json.loads(x) for x in runs.read_text().splitlines()[-24:] if x.strip()]
        lines.append(f"last {len(recent)} runs: 429s {sum(r.get('n429', 0) for r in recent)}, "
                     f"stopped {sum(1 for r in recent if isinstance(r.get('hourly'), dict) and r['hourly'].get('stopped'))}")
        if recent:
            lines.append(f"latest run: {json.dumps(recent[-1])[:400]}")
    size = sum(p.stat().st_size for p in data.rglob("*") if p.is_file())
    lines.append(f"disk: {size / 2**20:.1f} MB")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    data = Path(os.environ.get("SMARTMONEY_DATA") or Path(__file__).resolve().parent / "data")
    data.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    if argv == ["--health"]:
        print(health(data, now))
        return 0
    if argv:
        print("usage: collect.py [--health]")
        return 2
    with open(data / ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"t": iso(now), "skipped": "another run is active"}))
            return 0
        api = Api()
        code = 0
        try:
            summary = run(api, data, now)
        except Exception as e:  # a bug: record it, and let systemd show the failure
            summary = {"t": iso(now), "sha256": SHA[:12], "error": f"{type(e).__name__}: {str(e)[:300]}"}
            code = 1
        summary.update(calls=api.calls, weight=api.weight, n429=api.n429,
                       seconds=round(api.clock() - api.t0, 1))
        line = json.dumps(summary, separators=(",", ":"))
        with open(data / "runs.jsonl", "a") as f:
            f.write(line + "\n")
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())

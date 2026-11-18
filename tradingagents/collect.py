"""Market data kept day by day: every listing's one-minute bars and its trade tape.

TCBS serves the tape (each trade's time, price, volume and aggressor) for the current day only and
one-minute bars for a limited past, so history must be collected as it happens. ``tradingagents
collect`` is run once after the close and keeps them in their own SQLite file (``market_db_path``):

- ``bars_1m``: one row per listing and minute, in VND. A run also fills any gap back to what it
  already holds; ``backfill`` walks back as far as TCBS serves.
- ``ticks``: the whole market's trades of the day, on the main board (no odd lots, no identities).
  TCBS's tape carries no date, so it is dated by the listing's latest minute bar and kept only when
  its volume agrees with that day's bars. Otherwise it is recorded as a mismatch and not stored.
- ``collect_runs``: what each pass got for each listing and day, so a pass stopped midway resumes
  where it stopped, and how many requests it took.

Unlike the warehouse, this cannot be rebuilt: a tape not collected on its day is gone.

Requests are paced (three a second by default, TCBS asks for under ten), retried with growing waits,
and a pass stops when TCBS keeps refusing rather than pressing on. A session still trading is not
collected.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from tradingagents import rank

logger = logging.getLogger(__name__)

RATE = 3.0                   # requests a second
RETRY_WAITS = (5, 15, 45)    # seconds before each retry of a refused request
BARS_PER_CALL = 250          # what TCBS serves at most
TICKS_PER_PAGE = 100
MAX_BAR_PAGES = 400          # a limit on walking back through one listing's bars
VOLUME_TOLERANCE = 0.05      # how far the tape's volume may sit from the day's bars

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars_1m (
    symbol TEXT, ts TEXT, day TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (symbol, ts));
CREATE INDEX IF NOT EXISTS bars_1m_day ON bars_1m (day, symbol);
CREATE TABLE IF NOT EXISTS ticks (
    symbol TEXT, day TEXT, seq INTEGER, time TEXT, price REAL, volume REAL, side TEXT,
    buy_total REAL, sell_total REAL,
    PRIMARY KEY (symbol, day, seq));
CREATE TABLE IF NOT EXISTS collect_runs (
    symbol TEXT, day TEXT, kind TEXT, status TEXT, rows INTEGER, requests INTEGER, detail TEXT, at TEXT,
    PRIMARY KEY (symbol, day, kind));
"""


class Refused(Exception):
    """TCBS keeps refusing, or the sign-in is gone: the pass stops."""


def db_path(config: dict) -> Path:
    """``market_db_path`` (the default config puts it at ~/.tradingagents/data/market.db), else a file in ``results_dir``."""
    given = config.get("market_db_path")
    return Path(given).expanduser() if given else Path(config["results_dir"]).expanduser() / "market.db"


def connect(config: dict) -> sqlite3.Connection:
    path = db_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


class Client:
    """TCBS's market-data calls, paced and retried, counting its requests."""

    def __init__(self, rate: float = RATE, get: Callable | None = None, sleep: Callable = time.sleep,
                 clock: Callable = time.monotonic):
        from tradingagents.dataflows.vendors import tcbs

        self.get, self.interval, self.sleep, self.clock = get or tcbs._get, 1.0 / rate, sleep, clock
        self.requests, self.retries, self._last = 0, 0, None

    def call(self, path: str, params: dict) -> dict:
        from tradingagents.dataflows.errors import VendorError, VendorNotConfiguredError

        for wait in (*RETRY_WAITS, None):
            if self._last is not None:
                gap = self.interval - (self.clock() - self._last)
                if gap > 0:
                    self.sleep(gap)
            self._last = self.clock()
            self.requests += 1
            try:
                return self.get(path, params)
            except VendorNotConfiguredError as exc:
                raise Refused(str(exc)) from None
            except VendorError as exc:
                if wait is None:
                    raise Refused(f"{path}: {exc}") from None
                logger.warning("TCBS refused %s (%s); waiting %ss", path, exc, wait)
                self.retries += 1
                self.sleep(wait)
        raise Refused(path)


def _hanoi(stamp: str) -> datetime:
    return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone(rank.HANOI)


def bars_page(client: Client, symbol: str, to: int) -> list[tuple]:
    """One call's minute bars ending at ``to`` (epoch seconds), oldest first:
    ``(symbol, ts, day, open, high, low, close, volume)``, in VND and Hanoi time."""
    body = client.call("/nyx/v2/stock/bars", {"ticker": symbol, "type": "stock", "resolution": 1, "to": to,
                                              "countBack": BARS_PER_CALL})
    out = []
    for r in body.get("data") or []:
        at = _hanoi(r["tradingDate"])
        out.append((symbol, at.strftime("%Y-%m-%d %H:%M"), at.strftime("%Y-%m-%d"), r.get("open"), r.get("high"),
                    r.get("low"), r.get("close"), r.get("volume")))
    return sorted(out, key=lambda row: row[1])


def collect_bars(conn: sqlite3.Connection, client: Client, symbol: str, now: datetime, backfill: bool = False) -> int:
    """Keep the listing's minute bars: the latest call, then back through any gap to what is already
    held, or as far as TCBS serves with ``backfill``. Returns the bars added."""
    held = conn.execute("SELECT MAX(ts) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
    oldest_held = conn.execute("SELECT MIN(ts) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
    before = conn.execute("SELECT COUNT(*) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
    to = int(now.timestamp())
    for _page in range(MAX_BAR_PAGES):
        rows = bars_page(client, symbol, to)
        if not rows:
            break
        with conn:
            conn.executemany("INSERT OR REPLACE INTO bars_1m VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
        first = rows[0][1]
        if backfill:
            # What is held already need not be walked again: jump past it.
            if oldest_held and first <= held and first >= oldest_held:
                first = oldest_held
        elif held is None or first <= held:
            break
        to = int(datetime.strptime(first, "%Y-%m-%d %H:%M").replace(tzinfo=rank.HANOI).timestamp()) - 60
    return conn.execute("SELECT COUNT(*) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0] - before


def tape(client: Client, symbol: str) -> list[dict]:
    """The listing's whole trade tape as TCBS holds it, oldest first."""
    rows, page = [], 0
    while True:
        body = client.call(f"/nyx/v1/intraday/{symbol}/his/paging", {"page": page, "size": TICKS_PER_PAGE})
        got = body.get("data") or []
        rows += got
        page += 1
        if not got or len(rows) >= (body.get("total") or 0):
            return list(reversed(rows))


def latest_day(conn: sqlite3.Connection, symbol: str) -> tuple[str | None, float]:
    """The listing's latest day of minute bars, and that day's volume."""
    day = conn.execute("SELECT MAX(day) FROM bars_1m WHERE symbol = ?", (symbol,)).fetchone()[0]
    if day is None:
        return None, 0.0
    volume = conn.execute("SELECT SUM(volume) FROM bars_1m WHERE symbol = ? AND day = ?", (symbol, day)).fetchone()[0]
    return day, float(volume or 0)


def _record(conn: sqlite3.Connection, symbol: str, day: str, kind: str, status: str, rows: int, requests: int, detail: str = "") -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO collect_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (symbol, day, kind, status, rows, requests, detail, datetime.now().isoformat(timespec="seconds")))


def collect_ticks(conn: sqlite3.Connection, client: Client, symbol: str, day: str, bar_volume: float) -> tuple[str, int]:
    """Keep the listing's tape as ``day``'s when its volume agrees with that day's bars. Returns
    ``(status, rows)``: ok, already (kept before), empty or mismatch."""
    done = conn.execute("SELECT status FROM collect_runs WHERE symbol = ? AND day = ? AND kind = 'ticks'", (symbol, day)).fetchone()
    if done and done[0] == "ok":
        return "already", 0
    start = client.requests
    rows = tape(client, symbol)
    volume = sum(float(r.get("v") or 0) for r in rows)
    if not rows:
        _record(conn, symbol, day, "ticks", "empty", 0, client.requests - start)
        return "empty", 0
    if not bar_volume or abs(volume / bar_volume - 1) > VOLUME_TOLERANCE:
        detail = f"tape {volume:,.0f}, bars {bar_volume:,.0f}"
        logger.warning("%s: the tape does not agree with %s's bars (%s): not stored", symbol, day, detail)
        _record(conn, symbol, day, "ticks", "mismatch", 0, client.requests - start, detail)
        return "mismatch", 0
    with conn:
        conn.execute("DELETE FROM ticks WHERE symbol = ? AND day = ?", (symbol, day))
        conn.executemany("INSERT INTO ticks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (symbol, day, i, r.get("t"), r.get("p"), r.get("v"), r.get("a") or "", r.get("ba"), r.get("sa"))
            for i, r in enumerate(rows)])
    _record(conn, symbol, day, "ticks", "ok", len(rows), client.requests - start, f"tape {volume:,.0f}, bars {bar_volume:,.0f}")
    return "ok", len(rows)


def daily_bars(db_path_or_conn: str | Path | sqlite3.Connection, symbols: list[str]) -> list[dict]:
    """Aggregate 1-minute bars into daily OHLCV candles, sorted by (symbol, day).

    Accepts either a file path (str/Path, opened read-only) or a sqlite3.Connection.
    Returns list of dicts with keys: symbol, day, open, high, low, close, volume.
    Returns [] if file does not exist or symbols is empty.
    """
    if not symbols:
        return []

    close_after = False
    if isinstance(db_path_or_conn, (str, Path)):
        db_path_or_conn = Path(db_path_or_conn)
        if not db_path_or_conn.exists():
            return []
        # Open read-only with URI
        conn = sqlite3.connect(f"file:{db_path_or_conn}?mode=ro", uri=True)
        close_after = True
    else:
        conn = db_path_or_conn

    try:
        # Build parameterized IN clause
        placeholders = ",".join("?" * len(symbols))

        query = f"""
            SELECT
                symbol,
                day,
                (SELECT open FROM bars_1m b2 WHERE b2.symbol = b1.symbol AND b2.day = b1.day ORDER BY ts ASC LIMIT 1) as open,
                MAX(high) as high,
                MIN(low) as low,
                (SELECT close FROM bars_1m b2 WHERE b2.symbol = b1.symbol AND b2.day = b1.day ORDER BY ts DESC LIMIT 1) as close,
                SUM(volume) as volume
            FROM bars_1m b1
            WHERE symbol IN ({placeholders})
            GROUP BY symbol, day
            ORDER BY symbol, day
        """

        rows = conn.execute(query, symbols).fetchall()
        return [
            {
                "symbol": r[0],
                "day": r[1],
                "open": r[2],
                "high": r[3],
                "low": r[4],
                "close": r[5],
                "volume": r[6],
            }
            for r in rows
        ]
    finally:
        if close_after:
            conn.close()


@dataclass
class Result:
    symbols: int = 0
    bars_added: int = 0
    tick_rows: int = 0
    statuses: dict[str, list[str]] = field(default_factory=dict)
    requests: int = 0
    retries: int = 0
    seconds: float = 0.0
    stopped: str | None = None
    days: set[str] = field(default_factory=set)


def run(config: dict, symbols: list[str], backfill: bool = False, rate: float = RATE, get: Callable | None = None,
        sleep: Callable = time.sleep, progress: Callable[[str], None] | None = None) -> Result:
    """One pass over ``symbols``: bars first, since they date the tape. Stops when TCBS keeps refusing;
    run it again to carry on. Raises ValueError while a session is trading."""
    now = rank.hanoi_now()
    if rank.session_open(now.date().isoformat(), now):
        raise ValueError("the session is still trading: collect after 15:00, when the day's tape and bars are whole")
    say = progress or (lambda _msg: None)
    client = Client(rate, get, sleep)
    result = Result(symbols=len(symbols))
    started = time.monotonic()
    conn = connect(config)
    try:
        for i, symbol in enumerate(symbols, 1):
            say(f"{symbol} ({i}/{len(symbols)})")
            try:
                result.bars_added += collect_bars(conn, client, symbol, now, backfill)
                day, volume = latest_day(conn, symbol)
                if day is None:
                    result.statuses.setdefault("no_bars", []).append(symbol)
                    continue
                result.days.add(day)
                status, rows = collect_ticks(conn, client, symbol, day, volume)
            except Refused as exc:
                result.stopped = f"{symbol}: {exc}"
                break
            result.tick_rows += rows
            result.statuses.setdefault(status, []).append(symbol)
    finally:
        conn.close()
    result.requests, result.retries, result.seconds = client.requests, client.retries, time.monotonic() - started
    return result


def status(config: dict, days: int = 10) -> list[tuple]:
    """Per recent day: listings with minute bars, bars, listings with a tape, trades, and tapes refused."""
    conn = connect(config)
    try:
        return conn.execute("""
            SELECT b.day, COUNT(DISTINCT b.symbol), COUNT(*),
                   (SELECT COUNT(*) FROM collect_runs r WHERE r.day = b.day AND r.kind = 'ticks' AND r.status = 'ok'),
                   (SELECT COUNT(*) FROM ticks t WHERE t.day = b.day),
                   (SELECT COUNT(*) FROM collect_runs r WHERE r.day = b.day AND r.kind = 'ticks' AND r.status = 'mismatch')
            FROM bars_1m b GROUP BY b.day ORDER BY b.day DESC LIMIT ?""", (days,)).fetchall()
    finally:
        conn.close()

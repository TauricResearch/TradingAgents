"""The UI's scan: ``scan.run`` every two minutes in the session, inside the UI's process.

Each scan reads the account once (``tcbs.book()``), hands the scan the summed portfolio and the
day's matches, and keeps the book and the scan's result in memory for the screens; what the scan
records goes to the journal as with ``tradingagents scan``. It never asks for the review, so it
calls no model. A failure is kept with its time and tried again at the next beat, never sooner;
a weekend is skipped, and a day whose index has not traded by 09:20 is taken for a holiday."""

from __future__ import annotations

import dataclasses
import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from tradingagents import rank

logger = logging.getLogger(__name__)

EVERY = timedelta(minutes=2)
STALE = timedelta(minutes=5)       # in the session, data older than this is shown as stale
RED_AFTER = 3                      # failures in a row that turn the banner red
HOLIDAY_CHECK = time(9, 20)        # an index with no bar of the day by then: no session today
TICK_S = 15                        # how often the thread looks at the clock


@dataclass
class LoopState:
    """Replaced whole after each scan, never changed in place: read ``loop.state`` once and use that
    object, so a request sees one scan's state, not a mix of two."""

    last_try: datetime | None = None
    last_ok: datetime | None = None
    error: str = ""
    failures: int = 0
    no_session: str | None = None   # a day found to have no session
    book: dict | None = None        # the last whole book; a later failed read keeps it and sets ``book_error``
    book_at: datetime | None = None
    book_error: str = ""
    result: object | None = None    # the last scan's ``scan.Scan``


_IDENTIFIERS = re.compile(r"\b\d{3}C\w+\b|\b\d{4}[A-Z]\d{5,}\b|\d{8,}")


def _redact(text: str) -> str:
    """Error text goes to the screens: custody codes, account numbers and long digit runs become ``***``."""
    return _IDENTIFIERS.sub("***", text)


def _no_session(result, day: str) -> bool:
    """No session today: every index's latest bar is older than today and no listing has traded."""
    dates = [v.get("date") for v in (getattr(result, "indices", None) or {}).values() if v.get("date")]
    traded = any((q or {}).get("volume") for q in (getattr(result, "quotes", None) or {}).values())
    return bool(dates) and all(d < day for d in dates) and not traded


class ScanLoop:
    def __init__(self, config: dict, basket: str = "VN30", *, now: Callable[[], datetime] | None = None,
                 run: Callable | None = None, read_book: Callable | None = None, matches: Callable | None = None,
                 every: timedelta = EVERY):
        if run is None:
            from tradingagents import scan

            run = scan.run
        if read_book is None or matches is None:
            from tradingagents.dataflows.vendors import tcbs

            read_book, matches = read_book or tcbs.book, matches or tcbs.all_matches
        self.config, self.basket, self.every = config, basket, every
        self._now, self._run, self._read_book, self._matches = now or rank.hanoi_now, run, read_book, matches
        self.state = LoopState()
        self.version = 0                # bumped after every scan, good or failed; the SSE stream watches it
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def in_session(self, now: datetime, st: LoopState | None = None) -> bool:
        """``st`` is a snapshot the caller already read; default the current state."""
        day = now.date().isoformat()
        st = st or self.state
        return now.weekday() < 5 and st.no_session != day and rank.session_open(day, now)

    def due(self, now: datetime) -> bool:
        st = self.state
        return self.in_session(now, st) and (st.last_try is None or now - st.last_try >= self.every)

    def stale(self, now: datetime, st: LoopState | None = None) -> bool:
        st = st or self.state
        return self.in_session(now, st) and (st.last_ok is None or now - st.last_ok > STALE)

    def red(self) -> bool:
        return self.state.failures >= RED_AFTER

    def tick(self) -> bool:
        """Scan if one is due; True when it did."""
        now = self._now()
        if not self.due(now):
            return False
        self.scan_once(now)
        return True

    def scan_once(self, now: datetime) -> None:
        from tradingagents.dataflows.vendors import tcbs

        with self._lock:
            s, portfolio = dataclasses.replace(self.state, last_try=now), None
            try:
                data = self._read_book()
                portfolio = tcbs.portfolio_from_book(data)
                s.book, s.book_at, s.book_error = data, now, ""
            except Exception as exc:  # noqa: BLE001 — the market is still read without the account
                s.book_error = _redact(str(exc))
            try:
                result = self._run(self.config, self.basket, portfolio,
                                   capture=self._matches if portfolio is not None else None)
            except Exception as exc:  # noqa: BLE001 — kept and tried again at the next beat
                s.failures, s.error = s.failures + 1, _redact(str(exc))
                logger.warning("The UI's scan failed (%d in a row): %s", s.failures, exc)
            else:
                s.failures, s.error, s.last_ok, s.result = 0, "", now, result
                day = now.date().isoformat()
                if now.time() >= HOLIDAY_CHECK and _no_session(result, day):
                    s.no_session = day
            self.state = s
            self.version += 1

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="ui-scan", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:  # noqa: BLE001 — the thread must outlive any one scan
                logger.exception("The UI's scan loop failed")
            if self._stop.wait(TICK_S):
                return

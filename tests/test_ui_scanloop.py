"""The UI's scan: every two minutes in the session, never on a weekend or a holiday, a failure
kept and tried again at the next beat, and never the model's review."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from tradingagents import rank
from tradingagents.ui.scanloop import ScanLoop

MONDAY = datetime(2026, 11, 9, 9, 50, tzinfo=rank.HANOI)
BOOK = {"accounts": [{"accountNo": "1", "error": None, "cash": 100.0,
                      "holdings": [{"symbol": "TCB", "stock": True, "quantity": 10.0, "avgPrice": 20_000.0}]}],
        "derivatives": {}}


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def _loop(clock, index_date="2026-11-09", fail=None, book=None, quotes=None, during=None):
    calls = []

    def run(config, basket, portfolio, **kw):
        calls.append({"portfolio": portfolio, **kw})
        if during:
            during()
        if fail and fail():
            raise RuntimeError("TCBS 500")
        return SimpleNamespace(day=clock().date().isoformat(), indices={"VN30": {"date": index_date}}, quotes=quotes or {})

    def read_book():
        if book is not None:
            return book()
        return BOOK

    loop = ScanLoop({"results_dir": "/unused"}, "VN30", now=clock, run=run, read_book=read_book,
                    matches=lambda: [])
    return loop, calls


@pytest.mark.unit
def test_it_scans_every_two_minutes_in_the_session_only():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    assert loop.tick() is True and len(calls) == 1
    clock.now = MONDAY + timedelta(minutes=1)
    assert loop.tick() is False
    clock.now = MONDAY + timedelta(minutes=2)
    assert loop.tick() is True and len(calls) == 2 and loop.version == 2
    for when in (datetime(2026, 11, 9, 8, 59, tzinfo=rank.HANOI), datetime(2026, 11, 9, 15, 0, tzinfo=rank.HANOI),
                 datetime(2026, 11, 7, 10, 0, tzinfo=rank.HANOI)):              # before, after, a Saturday
        clock.now = when
        assert loop.tick() is False
    assert all("review" not in c for c in calls)


@pytest.mark.unit
def test_the_account_is_read_once_and_handed_to_the_scan():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    loop.tick()
    assert calls[0]["portfolio"].positions[0].ticker == "TCB" and callable(calls[0]["capture"])
    assert loop.state.book == BOOK and loop.state.book_at == MONDAY and loop.state.book_error == ""


@pytest.mark.unit
def test_without_the_account_the_scan_still_reads_the_market():
    clock = Clock(MONDAY)

    def no_sign_in():
        raise RuntimeError("TCBS is not signed in")

    loop, calls = _loop(clock, book=no_sign_in)
    loop.tick()
    assert calls[0]["portfolio"] is None and calls[0]["capture"] is None
    assert loop.state.book_error == "TCBS is not signed in" and loop.state.last_ok == MONDAY


@pytest.mark.unit
def test_failures_are_kept_and_turn_red_after_three():
    clock = Clock(MONDAY)
    failing = [True, True, True, False]
    loop, _calls = _loop(clock, fail=lambda: failing.pop(0))
    for i in range(3):
        clock.now = MONDAY + timedelta(minutes=2 * i)
        loop.tick()
    assert loop.state.failures == 3 and loop.red() and loop.state.error == "TCBS 500" and loop.version == 3
    clock.now = MONDAY + timedelta(minutes=6)
    loop.tick()
    assert loop.state.failures == 0 and not loop.red() and loop.state.error == ""


@pytest.mark.unit
def test_a_holiday_stops_the_scans_for_the_day():
    early = datetime(2026, 11, 9, 9, 10, tzinfo=rank.HANOI)
    clock = Clock(early)
    loop, calls = _loop(clock, index_date="2026-11-06")
    loop.tick()
    assert loop.state.no_session is None                         # before 09:20 the index may not have traded yet
    clock.now = datetime(2026, 11, 9, 9, 25, tzinfo=rank.HANOI)
    loop.tick()
    assert loop.state.no_session == "2026-11-09"
    clock.now = datetime(2026, 11, 9, 9, 40, tzinfo=rank.HANOI)
    assert loop.tick() is False and len(calls) == 2 and not loop.stale(clock.now)


@pytest.mark.unit
def test_a_machine_that_slept_scans_once_on_waking_and_shows_stale_data_before():
    clock = Clock(MONDAY)
    loop, calls = _loop(clock)
    loop.tick()
    assert not loop.stale(MONDAY + timedelta(minutes=4))
    assert loop.stale(MONDAY + timedelta(minutes=6))
    clock.now = MONDAY + timedelta(hours=1, minutes=40)
    assert loop.tick() is True and loop.tick() is False and len(calls) == 2


@pytest.mark.unit
def test_a_book_with_a_failed_sub_account_is_never_taken_for_the_book():
    clock = Clock(MONDAY)
    partial = {"accounts": [*BOOK["accounts"], {"accountNo": "2", "error": "806003", "cash": None, "holdings": []}],
               "derivatives": {}}
    current = [BOOK]
    loop, calls = _loop(clock, book=lambda: current[0])
    loop.tick()
    current[0] = partial
    clock.now = MONDAY + timedelta(minutes=2)
    loop.tick()
    assert loop.state.book == BOOK and loop.state.book_at == MONDAY
    assert "could not serve the whole book" in loop.state.book_error
    assert calls[1]["portfolio"] is None and calls[1]["capture"] is None


@pytest.mark.unit
def test_a_first_scan_with_a_failed_sub_account_keeps_no_book():
    clock = Clock(MONDAY)
    partial = {"accounts": [{"accountNo": "2", "error": "806003", "cash": None, "holdings": []}], "derivatives": {}}
    loop, calls = _loop(clock, book=lambda: partial)
    loop.tick()
    assert loop.state.book is None and "could not serve the whole book" in loop.state.book_error
    assert calls[0]["portfolio"] is None and calls[0]["capture"] is None


@pytest.mark.unit
def test_readers_see_the_previous_scan_until_the_new_one_is_published():
    clock = Clock(MONDAY)
    seen = []
    holder = {}
    loop, _calls = _loop(clock, during=lambda: seen.append((holder["loop"].state.result, holder["loop"].state.last_try)))
    holder["loop"] = loop
    loop.tick()
    first = loop.state.result
    clock.now = MONDAY + timedelta(minutes=2)
    loop.tick()
    assert seen[0] == (None, None)
    assert seen[1] == (first, MONDAY)
    assert loop.state.result is not first and loop.state.last_try == clock.now


@pytest.mark.unit
def test_an_index_without_a_bar_but_a_traded_quote_is_not_a_holiday():
    clock = Clock(datetime(2026, 11, 9, 9, 25, tzinfo=rank.HANOI))
    loop, calls = _loop(clock, index_date="2026-11-06", quotes={"TCB": {"price": 21_000, "volume": 1200}})
    loop.tick()
    assert loop.state.no_session is None
    clock.now = datetime(2026, 11, 9, 9, 40, tzinfo=rank.HANOI)
    assert loop.tick() is True and len(calls) == 2


@pytest.mark.unit
def test_errors_shown_to_the_screens_carry_no_account_numbers():
    clock = Clock(MONDAY)

    def book():
        raise RuntimeError("TCBS 806003 for 0001L42929 custody 105C123456 ref 123456789012")

    loop, _calls = _loop(clock, book=book, fail=lambda: True)
    loop.tick()
    for text in (loop.state.book_error, loop.state.error):
        assert "0001L42929" not in text and "105C123456" not in text and "123456789012" not in text
    assert "***" in loop.state.book_error and "806003" in loop.state.book_error

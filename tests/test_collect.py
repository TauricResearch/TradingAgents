"""Collecting bars and tapes: paced, retried, dated by the bars, and resumed where it stopped."""

import sqlite3
from datetime import datetime

import pytest

from tradingagents import collect, rank, upkeep
from tradingagents.dataflows.errors import VendorNotConfiguredError, VendorUnavailableError

EVENING = datetime(2026, 11, 4, 15, 30, tzinfo=rank.HANOI)


def _bar(ts_utc, volume=100, close=21_800):
    return {"open": close, "high": close, "low": close, "close": close, "volume": volume, "tradingDate": ts_utc}


class Tcbs:
    """TCBS's two endpoints: bars by ``to``, a tape by page."""

    def __init__(self, pages=None, tape=None):
        self.pages, self.tape, self.calls, self.fail = pages or {}, tape or [], [], {}

    def __call__(self, path, params):
        self.calls.append((path, dict(params)))
        symbol = params.get("ticker") or path.split("/")[4]
        if self.fail.get(symbol):
            raise self.fail[symbol]
        if "bars" in path:
            rows = [r for r in self.pages.get(symbol, []) if _epoch(r["tradingDate"]) <= params["to"]]
            return {"data": rows[-params["countBack"]:]}
        size, page = params["size"], params["page"]
        newest_first = list(reversed(self.tape))
        return {"total": len(newest_first), "data": newest_first[page * size:(page + 1) * size]}


def _epoch(stamp):
    return int(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())


def _ticks(n, volume=100):
    return [{"t": f"09:{15 + i // 60:02d}:{i % 60:02d}", "p": 21_800, "v": volume, "a": "BU", "ba": 0, "sa": 0} for i in range(n)]


# 02:15 UTC is 09:15 in Hanoi.
DAY = [_bar("2026-11-04T02:15:00.000Z", 150), _bar("2026-11-04T02:16:00.000Z", 100)]


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "hanoi_now", lambda: EVENING)
    return {"results_dir": str(tmp_path)}


def _run(config, tcbs, symbols=("HDB",), **kw):
    return collect.run(config, list(symbols), get=tcbs, sleep=lambda s: None, **kw)


def _rows(config, sql):
    conn = sqlite3.connect(collect.db_path(config))
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


@pytest.mark.unit
def test_requests_are_paced(config):
    slept, clock = [], [0.0]

    def sleep(s):
        slept.append(s)
        clock[0] += s

    client = collect.Client(rate=2.0, get=lambda p, q: {}, sleep=sleep, clock=lambda: clock[0])
    for _ in range(3):
        client.call("/x", {})
    assert slept == [0.5, 0.5] and client.requests == 3


@pytest.mark.unit
def test_a_refusal_is_retried_with_growing_waits_then_stops_the_pass(config):
    waits = []

    def down(path, params):
        raise VendorUnavailableError("TCBS could not answer (429)")

    client = collect.Client(rate=1000, get=down, sleep=waits.append, clock=lambda: 0.0)
    with pytest.raises(collect.Refused):
        client.call("/x", {})
    assert [w for w in waits if w >= 1] == [5, 15, 45] and client.requests == 4


@pytest.mark.unit
def test_a_lost_sign_in_stops_at_once(config):
    tcbs = Tcbs({"HDB": DAY})
    tcbs.fail["HDB"] = VendorNotConfiguredError("run login")
    result = _run(config, tcbs, ("HDB", "FPT"))
    assert result.stopped.startswith("HDB") and result.requests == 1 and result.symbols == 2


@pytest.mark.unit
def test_bars_and_a_tape_that_agree_are_kept_in_hanoi_time_in_order(config):
    tcbs = Tcbs({"HDB": DAY}, _ticks(250, 1))
    tcbs.tape = _ticks(2, 125)                                       # 250 shares, as the bars say
    result = _run(config, tcbs)
    assert result.bars_added == 2 and result.tick_rows == 2 and result.statuses == {"ok": ["HDB"]} and result.days == {"2026-11-04"}
    assert _rows(config, "SELECT ts, day, close FROM bars_1m ORDER BY ts")[0] == ("2026-11-04 09:15", "2026-11-04", 21_800)
    assert _rows(config, "SELECT seq, time, side FROM ticks ORDER BY seq")[0] == (0, "09:15:00", "BU")     # oldest first


@pytest.mark.unit
def test_a_tape_is_paged_whole():
    tcbs = Tcbs(tape=_ticks(250))
    rows = collect.tape(collect.Client(rate=1000, get=tcbs, sleep=lambda s: None), "HDB")
    assert len(rows) == 250 and rows[0]["t"] == "09:15:00" and len(tcbs.calls) == 3


@pytest.mark.unit
def test_a_tape_that_disagrees_with_the_day_s_bars_is_not_stored(config):
    tcbs = Tcbs({"HDB": DAY}, _ticks(5, 1_000))                      # yesterday's tape, say
    result = _run(config, tcbs)
    assert result.statuses == {"mismatch": ["HDB"]} and result.tick_rows == 0 and _rows(config, "SELECT * FROM ticks") == []
    assert _rows(config, "SELECT status, detail FROM collect_runs")[0] == ("mismatch", "tape 5,000, bars 250")


@pytest.mark.unit
def test_running_again_resumes_and_adds_nothing(config):
    tcbs = Tcbs({"HDB": DAY}, _ticks(2, 125))
    _run(config, tcbs)
    tcbs.calls.clear()
    result = _run(config, tcbs)
    assert result.bars_added == 0 and result.statuses == {"already": ["HDB"]}
    assert not any("paging" in path for path, _p in tcbs.calls)      # the tape is not read twice
    assert len(_rows(config, "SELECT * FROM ticks")) == 2


@pytest.mark.unit
def test_a_gap_in_the_bars_is_filled_and_backfill_walks_back(config, monkeypatch):
    monkeypatch.setattr(collect, "BARS_PER_CALL", 2)
    old = [_bar(f"2026-10-{d}T02:15:00.000Z") for d in (26, 27, 28, 29, 30)]
    tcbs = Tcbs({"HDB": old[-1:]})
    _run(config, tcbs)                                               # first run: only the latest call
    assert len(_rows(config, "SELECT * FROM bars_1m")) == 1
    tcbs.pages["HDB"] = old + DAY
    _run(config, tcbs)
    days = [r[0] for r in _rows(config, "SELECT DISTINCT day FROM bars_1m ORDER BY day")]
    assert "2026-10-29" in days and "2026-11-04" in days and "2026-10-26" not in days    # back to what was held
    _run(config, tcbs, backfill=True)
    assert _rows(config, "SELECT MIN(day) FROM bars_1m")[0][0] == "2026-10-26"           # as far as is served


@pytest.mark.unit
def test_no_collecting_while_the_session_trades(config, monkeypatch):
    monkeypatch.setattr(rank, "hanoi_now", lambda: datetime(2026, 11, 4, 10, 0, tzinfo=rank.HANOI))
    with pytest.raises(ValueError, match="still trading"):
        _run(config, Tcbs())


@pytest.mark.unit
def test_the_collected_data_goes_into_the_backup(config, tmp_path):
    import tarfile

    _run(config, Tcbs({"HDB": DAY}, _ticks(2, 125)))
    with tarfile.open(upkeep.backup(config, tmp_path / "b")) as tar:
        assert "data/market.db" in tar.getnames() and not any(n.startswith("logs/market.db") for n in tar.getnames())


@pytest.mark.unit
def test_the_collect_command(config, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app

    tcbs = Tcbs({"HDB": DAY}, _ticks(2, 125))
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs._get", tcbs)
    monkeypatch.setattr(cli.main.console, "width", 200)
    out = CliRunner().invoke(app, ["collect", "--symbols", "HDB", "--rate", "1000"]).output
    assert "1 mã, ngày 2026-11-04" in out and "đã lưu: 1 mã" in out and "Dữ liệu đã thu thập" in out
    assert "2026-11-04" in CliRunner().invoke(app, ["collect", "--status"]).output

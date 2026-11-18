"""What each screen shows, from the records and the scan loop's latest reading."""

import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from tradingagents import collect, daily, rank
from tradingagents.ui import views
from tradingagents.ui.scanloop import LoopState

DAY = "2026-11-09"
IN_SESSION = datetime(2026, 11, 9, 10, 0, tzinfo=rank.HANOI)
AFTER = datetime(2026, 11, 9, 16, 0, tzinfo=rank.HANOI)


def _records(config):
    for day, closes, prices in (("2026-11-05", {"VNINDEX": 1740.73, "VN30": 1865.23}, {"TCB": 21_950, "HDB": 22_450}),
                                ("2026-11-06", {"VNINDEX": 1725.36, "VN30": 1846.39}, {"TCB": 21_650, "HDB": 22_500})):
        daily.write_day(config, "VN30", day, "evening", {
            "breadth": {"above_ma50": 0.33, "above_ma200": 0.23, "up_20d": 0.53, "foreign_net": -0.057},
            "closes": closes, "rerank": [],
            "plan": {"ranked_on": "2026-11-03", "exposure_pct": 30.0, "triggers": {"1": None, "cut": None}},
            "account": {"cash": 403_969.0, "positions": {
                "TCB": {"shares": 433.0, "price": prices["TCB"], "cost": 22_909.0},
                "HDB": {"shares": 5.0, "price": prices["HDB"], "cost": 21_806.0}}},
            "holdings_review": {"positions": [{"symbol": "TCB", "stop": 20_350.0}]}})
    daily.write_day(config, "VN30", "2026-11-06", "morning", {
        "world": [{"name": "Bitcoin", "symbol": "BTC-USD", "kind": "price", "close": 75_942.0, "change": -0.0555,
                   "change_5": -0.0193, "change_20": -0.0682, "date": "2026-11-05"}]})
    folder = rank.rankings_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "VN30_2026-11-03_075537.json").write_text(json.dumps({
        "as_of": "2026-11-03", "stance": {"stance": "defensive", "exposure_pct": 30.0, "target_pct": 90.0},
        "picks": [{"symbol": "HDB", "entry_zone": "21.600-22.000", "stop": "20.700"},
                  {"symbol": "GAS", "entry_zone": "75.500-77.500", "stop": "73.000"}]}))


def _live(config):
    daily.write_top(config, "VN30", DAY, "scans", {
        "runs": 2, "last_at": "09:58", "replan": [],
        "indices": {"VNINDEX": {"last": 1730.0, "prev": 1725.36, "change": 0.0027, "date": DAY}},
        "width": {"listings": 30, "up": 0.4, "down": 0.5, "foreign_net": 0.01},
        "alerts": [{"at": "09:56", "level": "watch", "symbol": "TCB", "kind": "to_sell", "message": "cần bán"},
                   {"at": "09:58", "level": "info", "symbol": "HDB", "kind": "in_zone", "message": "trong vùng mua"}],
        "points": [{"at": "09:56", "prices": {"TCB": 21_700, "HDB": 22_400}},
                   {"at": "09:58", "prices": {"TCB": 21_750, "HDB": 22_450}}]})
    book = {"accounts": [{"accountNo": "1", "error": None, "cash": 403_969.0, "holdings": [
        {"symbol": "TCB", "stock": True, "quantity": 433.0, "available": 433.0, "settling": 0.0,
         "avgPrice": 22_909.0, "currentPrice": 21_700.0}]}]}
    result = SimpleNamespace(day=DAY, quotes={"TCB": {"price": 21_750.0, "ref": 21_650.0}})
    state = LoopState(last_try=IN_SESSION, last_ok=IN_SESSION, book=book, book_at=IN_SESSION, result=result)
    return SimpleNamespace(state=state, every=views.EVERY, in_session=lambda now, st=None: True,
                           stale=lambda now, st=None: False)


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}


@pytest.mark.unit
def test_after_the_close_the_screens_read_the_evening(config):
    _records(config)
    o = views.overview(config, "VN30", None, AFTER)
    vni = o["indices"]["VNINDEX"]
    assert (vni["last"], vni["prev"], vni["kind"], vni["as_of"]) == (1725.36, 1740.73, "close", "2026-11-06")
    assert vni["change"] == pytest.approx(1725.36 / 1740.73 - 1)
    assert o["plan"]["stance"] == "defensive" and o["plan"]["exposure_pct"] == 30.0
    assert o["world"][0]["name"] == "Bitcoin" and o["breadth"]["above_ma50"] == 0.33
    assert o["scan"] == {"running": False}
    a = o["account"]
    assert a["source"] == "close" and a["as_of"] == "2026-11-06"
    assert a["unrealized"] == pytest.approx((21_650 - 22_909) * 433 + (22_500 - 21_806) * 5)
    assert a["day"] == pytest.approx((21_650 - 21_950) * 433 + (22_500 - 22_450) * 5)
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert list(tiles) == ["TCB", "HDB", "GAS"] and tiles["HDB"]["zone"] == [21_600, 22_000]
    assert tiles["TCB"]["stop"] == 20_350 and tiles["GAS"]["held"] is False


@pytest.mark.unit
def test_in_the_session_the_screens_read_the_scan(config):
    _records(config)
    loop = _live(config)
    o = views.overview(config, "VN30", loop, IN_SESSION)
    assert o["indices"]["VNINDEX"]["kind"] == "live" and o["indices"]["VNINDEX"]["last"] == 1730.0
    assert [a["symbol"] for a in o["alerts"]] == ["HDB", "TCB"]                         # newest first
    assert o["width"]["up"] == 0.4
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert tiles["TCB"]["points"] == [["09:56", 21_700], ["09:58", 21_750]] and tiles["TCB"]["kind"] == "live"
    assert tiles["TCB"]["alert"] is True and tiles["HDB"]["alert"] is False             # info is not worth a frame
    a = views.account(config, "VN30", loop, IN_SESSION)
    [tcb] = a["rows"]
    assert a["source"] == "live" and tcb["price"] == 21_750 and tcb["ref"] == 21_650 and tcb["available"] == 433
    assert tcb["day"] == pytest.approx(100 * 433) and tcb["stop"] == 20_350
    assert o["scan"]["running"] is True and o["scan"]["next_at"] == "10:02"


@pytest.mark.unit
def test_what_if_goes_through_the_account(config):
    _records(config)
    a = views.account(config, "VN30", None, AFTER, moves={"all_pct": None, "pct": {}, "price": {"TCB": 21_000}})
    tcb = next(r for r in a["rows"] if r["symbol"] == "TCB")
    assert tcb["unrealized"] == pytest.approx((21_000 - 22_909) * 433) and a["change"] == pytest.approx(-650 * 433)


@pytest.mark.unit
def test_after_the_session_the_tiles_read_the_collected_minutes(config):
    _records(config)
    conn = collect.connect(config)
    conn.executemany("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)",
                     [("TCB", "2026-11-06 09:15", "2026-11-06", 21_650, 21_650, 21_650, 21_650, 100),
                      ("TCB", "2026-11-06 09:16", "2026-11-06", 21_700, 21_700, 21_700, 21_700, 100)])
    conn.commit()
    conn.close()
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, AFTER)["tiles"]}
    assert tiles["TCB"]["points"] == [["09:15", 21_650], ["09:16", 21_700]] and tiles["TCB"]["kind"] == "close"


@pytest.mark.unit
def test_empty_records_say_what_to_run(config):
    o = views.overview(config, "VN30", None, AFTER)
    assert o["indices"] == {} and o["plan"] is None and o["tiles"] == [] and o["alerts"] == []
    assert "tradingagents evening" in o["account"]["message"]
    assert o["tcbs"] == {"signed_in": False, "expires_at": None, "seconds_left": None, "expired": False}


@pytest.mark.unit
def test_the_status_reads_the_sign_in_and_the_last_collect(config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": AFTER.timestamp() + 1800})
    monkeypatch.setattr(tcbs, "signed_in", lambda: True)
    conn = collect.connect(config)
    conn.execute("INSERT INTO collect_runs (symbol, day, kind, status, rows, requests, detail, at) "
                 "VALUES ('TCB', '2026-11-06', 'bars', 'ok', 10, 1, '', '2026-11-06T16:34:18')")
    conn.commit()
    conn.close()
    s = views.status({**config, "docgraph_url": "http://127.0.0.1:8088"}, None, AFTER)
    assert s["tcbs"]["signed_in"] is True and s["tcbs"]["seconds_left"] == 1800
    assert s["docgraph"] == {"configured": True, "url": "http://127.0.0.1:8088"}
    assert s["collect"] == {"day": "2026-11-06", "at": "2026-11-06T16:34:18"}


@pytest.mark.unit
def test_the_tiles_say_close_once_the_evening_is_written(config):
    _records(config)
    _live(config)       # writes today's scans, whose points the tiles then read
    daily.write_day(config, "VN30", DAY, "evening", {"closes": {"VNINDEX": 1730.0}, "account": {"cash": 1.0, "positions": {}}})
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, AFTER)["tiles"]}
    assert tiles["HDB"]["points"] and tiles["HDB"]["kind"] == "close"


LATE = datetime(2026, 11, 9, 15, 30, tzinfo=rank.HANOI)


class _Once:
    """A loop whose ``state`` is a new object at every read."""

    every = views.EVERY

    def __init__(self, config):
        self.reads, self.config, self.seen = 0, config, []

    @property
    def state(self):
        self.reads += 1
        base = _live(self.config).state
        return LoopState(last_try=base.last_try, last_ok=IN_SESSION.replace(minute=self.reads), book=base.book,
                         book_at=base.book_at, result=base.result)

    def in_session(self, now, st=None):
        self.seen.append(st)
        return True

    def stale(self, now, st=None):
        self.seen.append(st)
        return False


@pytest.mark.unit
def test_a_screen_reads_the_loop_state_once(config):
    _records(config)
    loop = _Once(config)
    o = views.overview(config, "VN30", loop, IN_SESSION)
    assert loop.reads == 1 and o["scan"]["last_ok"] == "10:01" and o["account"]["source"] == "live"
    assert all(st.last_ok.minute == 1 for st in loop.seen)
    loop = _Once(config)
    views.status(config, loop, IN_SESSION)
    assert loop.reads == 1


@pytest.mark.unit
def test_recent_keeps_the_last_days_up_to_the_day(config):
    for d in ("2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-09"):
        daily.write_top(config, "VN30", d, "note", d)
    days = views._recent(config, "VN30", "2026-11-05", keep=3)
    assert [d for d, _ in days] == ["2026-11-03", "2026-11-04", "2026-11-05"]
    assert views._recent(config, "VN30", "2026-11-09")[-1][0] == "2026-11-09"


@pytest.mark.unit
def test_after_the_close_the_days_trades_count(config):
    _records(config)
    daily.write_top(config, "VN30", "2026-11-06", "executions", {"trades": [
        {"symbol": "TCB", "side": "buy", "shares": 33, "price": 21_500, "trade_id": "a"}]})
    a = views.account(config, "VN30", None, AFTER)
    tcb = next(r for r in a["rows"] if r["symbol"] == "TCB")
    assert tcb["day"] == pytest.approx((21_650 - 21_950) * 400 + (21_650 - 21_500) * 33)
    assert a["ref_as_of"] == "2026-11-05" and a["as_of"] == "2026-11-06"
    assert views.overview(config, "VN30", None, AFTER)["indices"]["VNINDEX"]["prev_as_of"] == "2026-11-05"


@pytest.mark.unit
def test_zones_keep_only_levels_near_the_price():
    ranking = {"picks": [{"symbol": "HDB", "entry_zone": "khi VN30 về 1.850, 21.600-22.000"},
                         {"symbol": "GAS"}]}
    assert views._zones(ranking, {"HDB": 22_000})["HDB"] == [21_600, 22_000]
    assert "GAS" not in views._zones(ranking, {"GAS": 75_000})


@pytest.mark.unit
def test_after_three_the_scan_is_the_last_level_not_live(config):
    _records(config)
    _live(config)
    o = views.overview(config, "VN30", None, LATE)
    assert o["indices"]["VNINDEX"]["kind"] == "last"
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert tiles["HDB"]["kind"] == "last" and tiles["HDB"]["as_of"] == f"{DAY} 09:58"


@pytest.mark.unit
def test_a_zero_reference_is_no_number(config):
    _records(config)
    loop = _live(config)
    loop.state.result.quotes["TCB"] = {"price": 21_750.0, "ref": 0}
    [tcb] = views.account(config, "VN30", loop, IN_SESSION)["rows"]
    assert tcb["ref"] is None and tcb["day"] is None


@pytest.mark.unit
def test_an_expired_token_is_not_a_sign_in(config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": AFTER.timestamp() - 60})
    monkeypatch.setattr(tcbs, "signed_in", lambda: True)
    t = views.status(config, None, AFTER)["tcbs"]
    assert t["expired"] is True and t["signed_in"] is False and t["seconds_left"] == 0


@pytest.mark.unit
def test_an_index_with_an_older_bar_is_a_close_of_that_day(config):
    _records(config)
    daily.write_top(config, "VN30", DAY, "scans", {
        "last_at": "09:04", "indices": {"VNINDEX": {"last": 1725.36, "prev": 1740.73, "change": -0.0088, "date": "2026-11-06"}}})
    vni = views.overview(config, "VN30", None, IN_SESSION)["indices"]["VNINDEX"]
    assert vni["kind"] == "close" and vni["as_of"] == "2026-11-06" and vni["change"] == -0.0088


@pytest.mark.unit
def test_a_held_tile_without_scan_points_after_the_evening_fallback_says_close(config):
    _records(config)
    daily.write_top(config, "VN30", DAY, "scans", {
        "last_at": "09:58", "points": [{"at": "09:58", "prices": {"GAS": 76_000}}]})
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, IN_SESSION)["tiles"]}
    assert tiles["TCB"]["kind"] == "close" and tiles["TCB"]["as_of"] == "2026-11-06" and tiles["TCB"]["price"] == 21_650
    assert tiles["GAS"]["kind"] == "live" and tiles["GAS"]["as_of"] == f"{DAY} 09:58"


@pytest.mark.unit
def test_a_held_tile_with_points_takes_the_last_point_not_the_evening_price(config):
    _records(config)
    _live(config)
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", None, IN_SESSION)["tiles"]}
    assert tiles["TCB"]["kind"] == "live" and tiles["TCB"]["price"] == 21_750 and tiles["TCB"]["ref"] is None


@pytest.mark.unit
def test_after_the_close_with_the_evening_written_the_account_is_the_evening(config):
    _records(config)
    loop = _live(config)
    daily.write_day(config, "VN30", DAY, "evening", {"closes": {}, "account": {"cash": 5.0, "positions": {
        "TCB": {"shares": 433.0, "price": 21_600.0, "cost": 22_909.0}}}})
    a = views.account(config, "VN30", loop, LATE)
    assert a["source"] == "close" and a["as_of"] == DAY and a["rows"][0]["price"] == 21_600


@pytest.mark.unit
def test_after_the_close_without_the_evening_the_book_is_the_last_reading(config):
    _records(config)
    loop = _live(config)
    a = views.account(config, "VN30", loop, LATE)
    assert a["source"] == "last" and a["rows"][0]["price"] == 21_750
    tiles = {t["symbol"]: t for t in views.overview(config, "VN30", loop, LATE)["tiles"]}
    assert tiles["TCB"]["kind"] == "last" and tiles["TCB"]["price"] == 21_750 and tiles["TCB"]["ref"] == 21_650


@pytest.mark.unit
def test_a_token_expiry_that_is_not_a_number_is_missing(config, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": "soon"})
    monkeypatch.setattr(tcbs, "signed_in", lambda: True)
    t = views.status(config, None, AFTER)["tcbs"]
    assert t == {"signed_in": True, "expires_at": None, "seconds_left": None, "expired": False}


def _make_bars_db(path):
    """Create a test market.db with known bars_1m rows for 2 symbols across 2 days."""
    import sqlite3

    from tradingagents.collect import SCHEMA
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    # TCB: 2 days, 3 bars each day
    for day, bars in [
        ("2026-10-15", [(21000, 21200, 20900, 21100, 1000), (21100, 21300, 21000, 21200, 2000), (21200, 21250, 21050, 21150, 1500)]),
        ("2026-10-16", [(21200, 21400, 21100, 21300, 3000), (21300, 21350, 21200, 21250, 2500), (21250, 21500, 21200, 21450, 4000)]),
    ]:
        for i, (o, h, lo, c, v) in enumerate(bars):
            ts = f"{day}T09:{15 + i}:00"
            conn.execute("INSERT INTO bars_1m VALUES (?,?,?,?,?,?,?,?)", ("TCB", ts, day, o, h, lo, c, v))
    # HDB: 1 day only
    conn.execute("INSERT INTO bars_1m VALUES (?,?,?,?,?,?,?,?)", ("HDB", "2026-10-15T09:15:00", "2026-10-15", 22000, 22100, 21900, 22050, 500))
    conn.commit()
    conn.close()
    return path


@pytest.mark.unit
def test_daily_bars_aggregates_1m_to_daily():
    import os
    import tempfile

    from tradingagents.collect import daily_bars
    db = _make_bars_db(os.path.join(tempfile.mkdtemp(), "market.db"))
    rows = daily_bars(db, ["TCB", "HDB"])
    tcb = [r for r in rows if r["symbol"] == "TCB"]
    assert len(tcb) == 2
    d1 = tcb[0]  # 2026-10-15
    assert d1["day"] == "2026-10-15"
    assert d1["open"] == 21000    # first bar's open
    assert d1["high"] == 21300    # max high across bars
    assert d1["low"] == 20900     # min low across bars
    assert d1["close"] == 21150   # last bar's close
    assert d1["volume"] == 4500   # sum of volumes
    d2 = tcb[1]  # 2026-10-16
    assert d2["open"] == 21200
    assert d2["close"] == 21450
    hdb = [r for r in rows if r["symbol"] == "HDB"]
    assert len(hdb) == 1 and hdb[0]["open"] == 22000


@pytest.mark.unit
def test_daily_bars_empty_when_no_db():
    from tradingagents.collect import daily_bars
    assert daily_bars("/nonexistent/market.db", ["TCB"]) == []


@pytest.mark.unit
def test_daily_bars_empty_symbols():
    from tradingagents.collect import daily_bars
    assert daily_bars("/any/path", []) == []


# --- chart ---------------------------------------------------------------------------------------

def _chart_records(config, bars=True):
    _records(config)
    daily.write_top(config, "VN30", "2026-11-04", "executions", {"trades": [
        {"symbol": "TCB", "side": "buy", "shares": 400, "price": 22_900.0, "time": "2026-11-04T09:54:11"},
        {"symbol": "TCB", "side": "O", "shares": 33, "price": 22_950.0, "time": "2026-11-04T10:30:00"},
        {"symbol": "HDB", "side": "sell", "shares": 5, "price": 22_000.0, "time": "2026-11-04T11:00:00"}]})
    daily.write_top(config, "VN30", DAY, "scans", {
        "runs": 1, "last_at": "09:58", "replan": [],
        "alerts": [{"at": "09:56", "level": "watch", "symbol": "TCB", "kind": "to_sell", "message": "cần bán"},
                   {"at": "09:58", "level": "info", "symbol": "HDB", "kind": "in_zone", "message": "trong vùng"}],
        "points": [{"at": "09:56", "prices": {"TCB": 21_700, "HDB": 22_400}},
                   {"at": "09:58", "prices": {"TCB": 21_750, "HDB": 22_450}}]})
    from tradingagents import paper
    paper.save(config, "VN30", {"trades": [
        {"day": "2026-11-05", "symbol": "HDB", "side": "buy", "shares": 100, "price": 22_000.0, "time": "09:20"},
        {"day": "2026-11-05", "symbol": "TCB", "side": "buy", "shares": 10, "price": 21_900.0, "time": "09:30"}]})
    if bars:
        conn = collect.connect(config)
        conn.executemany("INSERT INTO bars_1m (symbol, ts, day, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)",
                         [("TCB", "2026-11-05 09:15", "2026-11-05", 21_900, 22_000, 21_800, 21_950, 100),
                          ("TCB", "2026-11-05 09:16", "2026-11-05", 21_950, 22_100, 21_900, 22_050, 200)])
        conn.commit()
        conn.close()


@pytest.fixture
def config_with_bars(config):
    _chart_records(config)
    return config


@pytest.mark.unit
def test_chart_daily_returns_candles_and_levels(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=AFTER)
    assert data["symbol"] == "TCB" and data["tf"] == "day" and data["held"] is True
    assert data["candles"] == [{"t": "2026-11-05", "o": 21_900, "h": 22_100, "l": 21_800, "c": 22_050, "v": 300}]
    assert data["levels"]["stop"] == 20_350 and data["levels"]["entry_zone"] is None
    assert data["levels"]["cost"] == 22_909.0
    assert [a["kind"] for a in data["alerts"]] == ["to_sell"]


@pytest.mark.unit
def test_chart_planned_symbol_has_entry_zone(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "GAS", loop=None, now=AFTER)
    assert data["held"] is False and data["levels"]["entry_zone"] == [75_500, 77_500]
    assert views.chart(config_with_bars, "VN30", "HDB", loop=None, now=AFTER)["levels"]["entry_zone"] == [21_600, 22_000]


@pytest.mark.unit
def test_chart_unknown_symbol_returns_none(config_with_bars):
    assert views.chart(config_with_bars, "VN30", "FPT", loop=None, now=AFTER) is None


@pytest.mark.unit
def test_chart_trades_are_filtered_and_separate(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=AFTER)
    assert data["real_trades"] == [
        {"day": "2026-11-04", "time": "09:54", "side": "buy", "price": 22_900.0, "shares": 400, "odd": False},
        {"day": "2026-11-04", "time": "10:30", "side": "buy", "price": 22_950.0, "shares": 33, "odd": True}]
    assert data["paper_trades"] == [
        {"day": "2026-11-05", "time": "09:30", "side": "buy", "price": 21_900.0, "shares": 10}]


@pytest.mark.unit
def test_chart_today_from_scan_points(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=IN_SESSION)
    t = data["today"]
    assert t["source"] == "scan" and t["points"] == [["09:56", 21_700], ["09:58", 21_750]]
    assert (t["candle"]["o"], t["candle"]["h"], t["candle"]["l"], t["candle"]["c"]) == (21_700, 21_750, 21_700, 21_750)
    assert data["kind"] == "live"


@pytest.mark.unit
def test_chart_no_db_still_returns_levels_and_alerts(config):
    _chart_records(config, bars=False)
    data = views.chart(config, "VN30", "TCB", loop=None, now=AFTER)
    assert data["candles"] == [] and data["levels"]["stop"] == 20_350 and len(data["alerts"]) == 1


@pytest.mark.unit
def test_chart_odd_lot_marker_is_a_buy_flagged_odd(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=AFTER)
    odds = [t for t in data["real_trades"] if t["odd"]]
    assert len(odds) == 1 and odds[0]["side"] == "buy" and odds[0]["shares"] == 33
    assert all(t["side"] in ("buy", "sell") for t in data["real_trades"])


@pytest.mark.unit
def test_chart_paper_only_symbol(config_with_bars):
    from tradingagents import paper
    paper.save(config_with_bars, "VN30", {"trades": [
        {"day": "2026-11-05", "symbol": "GAS", "side": "buy", "shares": 100, "price": 76_000.0, "time": "09:40"}]})
    data = views.chart(config_with_bars, "VN30", "GAS", loop=None, now=AFTER)
    assert data["real_trades"] == []
    assert [t["shares"] for t in data["paper_trades"]] == [100]


@pytest.mark.unit
def test_chart_without_the_market_db_has_no_candles_but_levels(config):
    _chart_records(config, bars=False)
    data = views.chart(config, "VN30", "GAS", loop=None, now=AFTER)
    assert data["candles"] == [] and data["levels"]["entry_zone"] == [75_500, 77_500]


# --- tile pick fields --------------------------------------------------------


@pytest.mark.unit
def test_tiles_carry_pick_action_and_buy_on(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    ranking = {"picks": [
        {"symbol": "TCB", "action": "hold", "buy_on": 0, "entry_zone": "24,000-24,500",
         "stop": "23,000", "weight_pct": 30, "rank": 1, "reason": ""},
        {"symbol": "MBB", "action": "buy", "buy_on": 1, "entry_zone": "18,500-19,000",
         "stop": "17,500", "weight_pct": 20, "rank": 2, "reason": ""},
    ]}
    acc = {"source": None, "rows": [
        {"symbol": "TCB", "price": 25000, "ref": 25200, "cost": 24000,
         "weight": 0.3, "stop": 23000, "shares": 400, "available": 400, "settling": 0}
    ]}
    tiles = views._tiles(config, {}, acc, ranking, "2026-11-12", "live")
    tcb = next(t for t in tiles if t["symbol"] == "TCB")
    assert tcb["action"] == "hold"
    assert tcb["buy_on"] == 0
    mbb = next(t for t in tiles if t["symbol"] == "MBB")
    assert mbb["action"] == "buy"
    assert mbb["buy_on"] == 1
    assert mbb["entry_zone"] is not None and len(mbb["entry_zone"]) == 2


@pytest.mark.unit
def test_tiles_no_ranking_gives_null_pick_fields(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    acc = {"source": None, "rows": [
        {"symbol": "TCB", "price": 25000, "ref": 25200, "cost": 24000,
         "weight": 0.3, "stop": 23000, "shares": 400, "available": 400, "settling": 0}
    ]}
    tiles = views._tiles(config, {}, acc, {}, "2026-11-12", "live")
    tcb = next(t for t in tiles if t["symbol"] == "TCB")
    assert tcb["action"] is None
    assert tcb["buy_on"] is None
    assert tcb["entry_zone"] is None

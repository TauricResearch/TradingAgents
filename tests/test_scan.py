"""The session: a live bar is not a close, paper orders do not reach back, and the scan's alerts."""

from datetime import datetime

import pandas as pd
import pytest

from tests.test_daily import _closes, _plan
from tests.test_rank import _book
from tradingagents import daily, paper, rank, scan, warehouse

MORNING = datetime(2026, 11, 4, 9, 50, tzinfo=rank.HANOI)
LATE = datetime(2026, 11, 4, 14, 20, tzinfo=rank.HANOI)
EVENING = datetime(2026, 11, 4, 15, 30, tzinfo=rank.HANOI)


@pytest.mark.unit
def test_today_s_bar_is_not_a_close_until_15_00():
    assert rank.session_open("2026-11-04", MORNING) and not rank.session_open("2026-11-04", EVENING)
    assert not rank.session_closed("2026-11-04", MORNING) and rank.session_closed("2026-11-04", EVENING)
    assert rank.session_closed("2026-11-03", MORNING)
    bars = _closes([1700, 1600], start="2026-11-03")
    assert len(rank.closed_bars(bars, "2026-11-04", MORNING)) == 1 and len(rank.closed_bars(bars, "2026-11-04", EVENING)) == 2


@pytest.mark.unit
def test_a_live_price_past_the_cut_does_not_trigger_it(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03", cut_level=1650)
    bars = _closes([1700, 1600], start="2026-11-03")
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    w = rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: bars, breadth=[])
    cut = next(t for t in w.triggers if t.label == "cut")
    assert cut.hit is None and cut.last_close == 1600 and w.exposure_pct == 30          # the live price still shows
    monkeypatch.setattr(rank, "hanoi_now", lambda: EVENING)
    assert next(t for t in rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: bars, breadth=[]).triggers
                if t.label == "cut").hit == "2026-11-04"


@pytest.mark.unit
def test_paper_orders_in_the_session_keep_the_morning_s_and_never_fill_earlier(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03")
    paper.start(config, "VN30", 10_000_000, day="2026-11-03")
    w = rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: _closes([1700], start="2026-11-03"), breadth=[])
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    [d] = paper.place(config, "VN30", w, "2026-11-04", price={"HDB": 21_800}.get)
    [order] = paper.load(config, "VN30")["pending"]
    assert order["after"] == "09:50" and d.ok                                           # first placed in the session
    assert paper.place(config, "VN30", w, "2026-11-04", price={"HDB": 20_000}.get) == []  # placed once
    assert paper.load(config, "VN30")["pending"] == [order]
    minutes = [{"time": "09:15", "open": 21_000, "high": 21_000, "low": 21_000, "close": 21_000, "volume": 90_000},
               {"time": "10:00", "open": 21_700, "high": 21_800, "low": 21_700, "close": 21_800, "volume": 90_000}]
    assert paper.fill_minutes(order, minutes)[2] == "10:00"                             # 09:15 is gone
    monkeypatch.setattr(rank, "hanoi_now", lambda: EVENING)
    assert paper.place(config, "VN30", w, "2026-11-04", price={"HDB": 21_800}.get) == []  # after the close: too late


@pytest.mark.unit
def test_a_stop_is_not_acted_on_at_a_live_price(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03")
    paper.start(config, "VN30", 10_000_000, day="2026-10-20")
    state = paper.load(config, "VN30")
    state["lots"] = [{"symbol": "HDB", "shares": 40, "price": 21_800, "day": "2026-10-21"}]
    paper.save(config, "VN30", state)
    w = rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: _closes([1700], start="2026-11-03"), breadth=[])
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    decisions = paper.place(config, "VN30", w, "2026-11-04", price={"HDB": 20_500}.get)  # under 20,700, but live
    assert all(d.proposal.side != "sell" for d in decisions)


def _q(price, ref=None, **kw):
    return {"price": price, "ref": ref or price, "ceil": (ref or price) * 1.07, "floor": (ref or price) * 0.93,
            "low": price, "high": price, "volume": 1000, "foreign_buy": 0, "foreign_sell": 0, **kw}


def _watch(config, monkeypatch, now=MORNING, close=1700):
    _plan(config, as_of="2026-11-03", cut_level=1650)
    monkeypatch.setattr(rank, "hanoi_now", lambda: now)
    bars = _closes([1700, close], start="2026-11-03")
    return rank.watch(config, "VN30", "2026-11-04", index_bars=lambda c, t: bars, breadth=[]), bars


def _kinds(alerts):
    return {(a.symbol, a.kind, a.level) for a in alerts}


@pytest.mark.unit
def test_a_holding_s_levels_raise_alerts(tmp_path, monkeypatch):
    w, _b = _watch({"results_dir": str(tmp_path)}, monkeypatch)
    held = {"TCB": {"shares": 100, "cost": 22_000}, "MSN": {"shares": 5, "cost": 60_000}, "GAS": {"shares": 3, "cost": 70_000},
            "VIC": {"shares": 1, "cost": 200_000}}
    levels = {"TCB": {"action": "trim", "stop": 20_350}, "MSN": {"action": "hold", "stop": 60_000, "take_profit": 70_000},
              "GAS": {"action": "hold", "stop": 74_500}}
    table = {"TCB": _q(20_300, 21_000), "MSN": _q(70_200), "GAS": _q(75_000), "VIC": _q(190_000, 200_000), "HDB": _q(21_800)}
    index = {"VNINDEX": {"last": 1700, "prev": 1700, "change": 0.0}}
    _r, alerts, replan = scan.evaluate(w, held, table, index, {}, levels, MORNING, 10_000_000)
    kinds = _kinds(alerts)
    assert ("TCB", "stop", "watch") in kinds                                             # a close rule: not yet a sale
    assert ("MSN", "take_profit", "action") in kinds and ("GAS", "near_stop", "watch") in kinds
    assert ("VIC", "move", "action") in kinds and ("HDB", "in_zone", "info") in kinds
    assert ("VIC", "to_sell", "watch") in kinds and replan == []                         # VIC is not in the plan
    assert alerts[0].level == "action"                                                   # the urgent first
    _r, late, _p = scan.evaluate(w, held, table, index, {}, levels, LATE, 10_000_000)
    assert ("TCB", "stop", "action") in _kinds(late)                                     # near the closing auction


@pytest.mark.unit
def test_the_market_and_the_plan_s_levels_call_for_a_look(tmp_path, monkeypatch):
    w, _b = _watch({"results_dir": str(tmp_path)}, monkeypatch)
    held = {s: {"shares": 10, "cost": 100} for s in ("A", "B", "C")}
    levels = {s: {"stop": 90} for s in held}
    table = {s: _q(85, 100) for s in held}
    index = {"VNINDEX": {"last": 1640, "prev": 1700, "change": -0.035}}
    _r, alerts, replan = scan.evaluate(w, held, table, index, {"up": 0.05}, levels, MORNING, 10_000)
    assert ("VNINDEX", "cross_cut", "action") in _kinds(alerts) and ("VNINDEX", "fall", "action") in _kinds(alerts)
    assert any("ngưỡng giảm tỷ trọng" in r for r in replan) and any("3 mã đang giữ" in r for r in replan)
    assert any("diện rộng" in r for r in replan)


@pytest.mark.unit
def test_a_scan_marks_what_is_new_and_records_it(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100)
    fills = [{"account": "x", "trade_id": "t", "symbol": "TCB", "side": "sell", "order_shares": 100, "shares": 100, "price": 21_000}]
    run = lambda: scan.run(config, "VN30", book, table=lambda: {"TCB": _q(21_000), "HDB": _q(21_800)},  # noqa: E731
                           index_bars=lambda c, t: bars, capture=lambda: fills)
    first = run()
    assert first.day == "2026-11-04" and first.at == "09:50" and first.executions_added == 1
    assert ("TCB", "to_sell", "watch") in _kinds(first.alerts) and all(a.new for a in first.alerts)
    second = run()
    assert not any(a.new for a in second.alerts) and second.executions_added == 0
    body = daily.read_day(config, "VN30", "2026-11-04")["scans"]
    assert body["runs"] == 2 and len(body["alerts"]) == len(first.alerts)
    assert warehouse.query(config, "SELECT COUNT(*) FROM scan_alerts")[1][0][0] == len(first.alerts)
    assert first.width["up"] == 0 and pd.notna(first.indices["VN30"]["last"])


@pytest.mark.unit
def test_the_evening_does_not_fill_the_paper_account_before_the_close(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03")
    paper.start(config, "VN30", 10_000_000, day="2026-11-03")
    monkeypatch.setattr(rank, "hanoi_now", lambda: MORNING)
    bars = _closes([1700, 1700], start="2026-11-03")
    result = daily.evening(config, "VN30", None, today="2026-11-04", index_bars=lambda c, t: bars,
                           rows=[{"symbol": "HDB", "above_ma50": 0.1}], holdings=False,
                           paper_minutes=lambda c, d: pytest.fail("no fill before the close"))
    assert result.paper is None and paper.load(config, "VN30")["equity"] == []


@pytest.mark.unit
def test_the_scan_command(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app

    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(rank, "_index_bars", lambda c, t: bars)
    monkeypatch.setattr(scan, "quotes", lambda basket, symbols: {"HDB": _q(21_800)})
    monkeypatch.setattr(cli.main.console, "width", 200)
    out = CliRunner().invoke(app, ["scan", "VN30"]).output
    assert "Quét 2026-11-04 09:50" in out and "HDB" in out and "trong vùng mua 21,600-22,000" in out
    assert "MỚI" in out


@pytest.mark.unit
def test_a_scan_keeps_its_prices_its_quotes_and_the_index_s_date(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100, HDB=10)
    table = lambda: {"TCB": _q(21_000, 21_200), "ZZZ": _q(50_000), "HDB": {**_q(21_800), "price": None}}  # noqa: E731
    first = scan.run(config, "VN30", book, table=table, index_bars=lambda c, t: bars)
    scan.run(config, "VN30", book, table=table, index_bars=lambda c, t: bars)
    points = daily.read_day(config, "VN30", "2026-11-04")["scans"]["points"]
    assert len(points) == 1 and points[0] == {"at": "09:50", "prices": {"TCB": 21_000}}   # ZZZ: neither held nor planned
    assert first.quotes["TCB"]["price"] == 21_000 and first.quotes["TCB"]["ref"] == 21_200
    assert "ZZZ" not in first.quotes
    assert "HDB" in first.quotes and "HDB" not in points[0]["prices"]
    assert first.indices["VN30"]["date"] == "2026-11-04"


@pytest.mark.unit
def test_a_scan_does_not_drop_what_another_writer_added_meanwhile(tmp_path):
    config = {"results_dir": str(tmp_path)}
    daily.write_top(config, "VN30", "2026-11-04", "scans", {"runs": 1, "alerts": ["a"]})
    daily.update_top(config, "VN30", "2026-11-04", "scans",
                     lambda kept: {**kept, "runs": kept["runs"] + 1, "alerts": kept["alerts"] + ["b"]})
    assert daily.read_day(config, "VN30", "2026-11-04")["scans"] == {"runs": 2, "alerts": ["a", "b"]}


def _points(config):
    return daily.read_day(config, "VN30", "2026-11-04")["scans"]["points"]


@pytest.mark.unit
def test_a_slow_scan_merging_late_leaves_the_points_in_order(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100)
    table = lambda: {"TCB": _q(21_000)}  # noqa: E731
    for hour, minute in ((13, 16), (13, 14)):
        monkeypatch.setattr(rank, "hanoi_now", lambda h=hour, m=minute: datetime(2026, 11, 4, h, m, tzinfo=rank.HANOI))
        scan.run(config, "VN30", book, table=table, index_bars=lambda c, t: bars)
    scans = daily.read_day(config, "VN30", "2026-11-04")["scans"]
    assert [p["at"] for p in scans["points"]] == ["13:14", "13:16"]
    assert scans["last_at"] == "13:16" and scans["runs"] == 2
    assert [a["at"] for a in scans["alerts"]] == sorted(a["at"] for a in scans["alerts"])


@pytest.mark.unit
def test_an_empty_point_does_not_overwrite_a_priced_one_of_the_same_minute(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    _w, bars = _watch(config, monkeypatch)
    book = _book(1_000_000, TCB=100)
    scan.run(config, "VN30", book, table=lambda: {"TCB": _q(21_000)}, index_bars=lambda c, t: bars)
    scan.run(config, "VN30", book, table=lambda: {}, index_bars=lambda c, t: bars)
    assert _points(config) == [{"at": "09:50", "prices": {"TCB": 21_000}}]


@pytest.mark.unit
def test_index_levels_compare_the_last_bar_with_the_one_before_it():
    """Before today's bar exists the last bar is an older day: its change is its own, not zero."""
    bars = _closes([1700, 1734], start="2026-11-02")
    out = scan.index_levels("2026-11-04", bars=lambda c, t: bars)
    assert out["VN30"]["date"] == "2026-11-03" and out["VN30"]["prev"] == 1700
    assert out["VN30"]["change"] == pytest.approx(1734 / 1700 - 1)

"""The real executions: read from TCBS, recorded in the evening, and the odd-lot fills
measured against the main board to set the paper account's odd-lot model."""

import pytest

from tests.test_daily import ROWS, _closes, _plan
from tradingagents import daily, executions, paper
from tradingagents.dataflows.vendors import tcbs


def _minutes(*rows):
    return [{"time": t, "open": o, "high": h, "low": lo, "close": c, "volume": v} for t, o, h, lo, c, v in rows]


DAY = _minutes(("09:15", 22_000, 22_000, 21_950, 21_950, 9_000),       # the auction: odd lots do not trade
               ("09:20", 21_950, 21_950, 21_900, 21_900, 3_000),       # the board touches 21,900
               ("10:40", 21_900, 21_900, 21_850, 21_850, 3_000),       # one step under
               ("13:05", 21_850, 21_850, 21_800, 21_800, 3_000),       # two steps under, after lunch
               ("14:45", 21_800, 21_800, 21_800, 21_800, 9_000))


@pytest.mark.unit
def test_tcbs_matching_details_are_read_page_by_page_in_vnd(monkeypatch):
    pages = {0: {"totalCount": 3, "data": [
                 {"orderId": "1", "tradeId": "a", "side": "B", "symbol": "hdb", "quoteQtty": 28, "quotePrice": 21.9,
                  "qtty": 28, "price": 21.9, "timeExec": "03/11/2026 10:41:02"},
                 {"orderId": "2", "tradeId": "b", "side": "S", "symbol": "TCB", "quoteQtty": 400, "quotePrice": 21_400,
                  "qtty": 300, "price": 21_400, "timeExec": "09:15:00"}]},
             1: {"totalCount": 3, "data": [{"orderId": "2", "tradeId": "c", "side": "S", "symbol": "TCB",
                                            "quoteQtty": 400, "quotePrice": 21_400, "qtty": 100, "price": 21_450}]}}
    asked = []

    def get(path, params):
        asked.append(params)
        return pages[params.get("pageIndex", 0)]

    monkeypatch.setattr(tcbs, "_get", get)
    rows = tcbs.matching_details("0001N1")
    assert [r["trade_id"] for r in rows] == ["a", "b", "c"] and asked == [{}, {"pageIndex": 1, "pageSize": 100}]
    assert rows[0] == {"account": "0001N1", "order_id": "1", "trade_id": "a", "side": "buy", "symbol": "HDB",
                       "order_shares": 28, "order_price": 21_900, "shares": 28, "price": 21_900,
                       "time": "03/11/2026 10:41:02"}
    assert rows[1]["side"] == "sell" and rows[2]["price"] == 21_450


@pytest.mark.unit
def test_each_match_carries_when_its_order_was_placed(monkeypatch):
    tcbs.order_time.cache_clear()
    monkeypatch.setattr(tcbs, "sub_accounts", lambda: [{"accountNo": "N1"}])
    monkeypatch.setattr(tcbs, "matching_details", lambda a: [{"account": a, "order_id": "9", "trade_id": "t"}])
    asked = []

    def get(path, params):
        asked.append(path)
        return {"data": [{"txtime": "09:53:40"}]}

    monkeypatch.setattr(tcbs, "_get", get)
    assert tcbs.all_matches()[0]["order_time"] == "09:53:40" and asked == ["/aion/v1/accounts/N1/orders/9"]
    tcbs.all_matches()
    assert len(asked) == 1                                                   # one request per order
    tcbs.order_time.cache_clear()


@pytest.mark.unit
def test_an_execution_time_is_read_whatever_its_form():
    assert executions.fill_time("03/11/2026 10:41:02") == "10:41"
    assert executions.fill_time("2026-11-03T09:16:05+07:00") == "09:16"
    assert executions.fill_time("9:05") == "09:05" and executions.fill_time("") is None


@pytest.mark.unit
def test_an_odd_lot_fill_is_measured_against_the_board():
    fill = {"symbol": "HDB", "side": "buy", "order_shares": 28, "order_price": 21_900, "shares": 28, "price": 21_900,
            "time": "13:06:10", "order_time": "09:00:00"}
    row = executions.measure(fill, DAY)
    # The board touched 21,900 at 09:20 and was two steps under by 13:05; the lunch break does not count.
    assert row == {"symbol": "HDB", "side": "buy", "limit": 21_900, "price": 21_900, "time": "13:06",
                   "touched": "09:20", "delay": 136, "ticks_beyond": 2, "better_ticks": 0}
    assert executions.measure({**fill, "order_price": 21_000}, DAY)["touched"] is None
    assert executions.measure({**fill, "time": ""}, DAY) is None
    # The board's moves before the order existed do not count: placed at 10:50, 21,850 is gone.
    late = executions.measure({**fill, "order_time": "10:50:00"}, DAY)
    assert (late["touched"], late["ticks_beyond"], late["delay"]) == ("13:05", 2, 1)
    # Without its time a fill is listed but not measured.
    blind = executions.measure({**fill, "order_time": ""}, DAY)
    assert blind["touched"] == "09:20" and blind["ticks_beyond"] is None and blind["delay"] is None
    assert executions.is_odd(fill) and not executions.is_odd({**fill, "order_shares": 400})


def _record(config, day, fills):
    daily.write_day(config, "VN30", day, "evening", {"executions": fills})


@pytest.mark.unit
def test_calibration_suggests_the_odd_lot_steps_once_there_are_enough_fills(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path)}
    fill = {"symbol": "HDB", "side": "buy", "order_shares": 28, "order_price": 21_900, "shares": 28, "price": 21_900,
            "time": "13:06", "order_time": "09:00:00"}
    _record(config, "2026-11-03", [fill, {**fill, "order_shares": 400, "shares": 400}])     # the round lot is not counted
    cal = executions.calibrate(config, "VN30", minutes=lambda code, day: DAY)
    assert cal["samples"] == 1 and cal["median_ticks_beyond"] == 2 and cal["suggested_odd_ticks"] is None
    monkeypatch.setattr(executions, "MIN_SAMPLES", 1)
    assert executions.calibrate(config, "VN30", minutes=lambda code, day: DAY)["suggested_odd_ticks"] == 2


@pytest.mark.unit
def test_the_paper_account_reads_its_odd_lot_steps_from_the_config():
    order = {"side": "buy", "shares": 28, "limit": 21_900}
    assert paper.fill_minutes(order, DAY, odd=True, odd_ticks=1)[2] == "10:40"
    assert paper.fill_minutes(order, DAY, odd=True, odd_ticks=2)[2] == "13:05"


@pytest.mark.unit
def test_the_evening_records_the_day_s_executions(tmp_path):
    config = {"results_dir": str(tmp_path), "final_reports_dir": str(tmp_path / "final")}
    _plan(config)
    index = {"VNINDEX": _closes([1700], start="2026-11-03"), "VN30": _closes([1800], start="2026-11-03")}
    fills = [{"symbol": "HDB", "side": "buy", "order_shares": 28, "order_price": 21_900, "shares": 28, "price": 21_900,
              "time": "10:41:02"}]
    result = daily.evening(config, "VN30", None, today="2026-11-03", index_bars=lambda c, t: index[c], rows=ROWS,
                           holdings=False, executions=lambda: fills)
    assert result.executions == fills and daily.read_day(config, "VN30", "2026-11-03")["executions"]["trades"] == fills
    assert executions.recorded(config, "VN30") == [("2026-11-03", fills[0])]

    def down():
        raise OSError("TCBS down")

    # TCBS down in the evening: what the day kept still stands.
    assert daily.evening(config, "VN30", None, today="2026-11-03", index_bars=lambda c, t: index[c], rows=ROWS,
                         holdings=False, executions=down).executions == fills
    assert "| 10:41:02 | HDB | MUA | 28 | 21,900 | 28 | 21,900 | lô lẻ |" in daily.executions_markdown(fills)


@pytest.mark.unit
def test_the_executions_command(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app

    config = {"results_dir": str(tmp_path)}
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(cli.main.console, "width", 250)
    assert "No execution recorded yet" in CliRunner().invoke(app, ["executions"]).output
    _record(config, "2026-11-03", [{"symbol": "HDB", "side": "buy", "order_shares": 28, "order_price": 21_900,
                                    "shares": 28, "price": 21_900, "time": "13:06", "order_time": "09:00:00"}])
    monkeypatch.setattr(paper, "minute_bars", lambda code, day: DAY)
    out = CliRunner().invoke(app, ["executions"]).output
    assert "Lệnh khớp thật" in out and "09:20" in out and "1 lần khớp lô lẻ: vượt giá trung vị 2 bước" in out
    assert "Cần ít nhất 10 lần" in out
    assert cli.main._tcbs_matches("tcbs", None) is tcbs.all_matches and cli.main._tcbs_matches("book.json", None) is None
    assert cli.main._tcbs_matches("tcbs", "2020-01-01") is None                      # TCBS keeps only today's


@pytest.mark.unit
def test_captures_in_the_session_add_up_and_survive_tcbs_dropping_them(tmp_path):
    config = {"results_dir": str(tmp_path)}
    a = {"account": "0001N1", "trade_id": "a", "symbol": "HDB", "side": "buy", "order_shares": 28, "shares": 28}
    b = {"account": "0001N1", "trade_id": "b", "symbol": "TCB", "side": "sell", "order_shares": 400, "shares": 400}
    kept, added = executions.capture(config, "VN30", "2026-11-04", lambda: [a])                 # 09:30
    assert (kept, added) == ([a], 1)
    kept, added = executions.capture(config, "VN30", "2026-11-04", lambda: [a, b])              # 10:00: a again, b new
    assert (kept, added) == ([a, b], 1)
    kept, added = executions.capture(config, "VN30", "2026-11-04", lambda: [{**a, "order_time": "09:30:00"}, b])
    assert added == 0 and kept[0]["order_time"] == "09:30:00"                                   # learned later
    a = kept[0]
    kept, added = executions.capture(config, "VN30", "2026-11-04", lambda: [])                  # TCBS has dropped them
    assert (kept, added) == ([a, b], 0)
    reads = daily.read_day(config, "VN30", "2026-11-04")["executions"]["reads"]
    assert [(r["found"], r["added"]) for r in reads] == [(1, 1), (2, 1), (2, 0), (0, 0)]                # when the drop came shows
    assert [m["trade_id"] for _d, m in executions.recorded(config, "VN30")] == ["a", "b"]
    # An older journal kept them in its evening: read them too, each once.
    daily.write_day(config, "VN30", "2026-11-03", "evening", {"executions": [a]})
    assert len(executions.recorded(config, "VN30")) == 3


@pytest.mark.unit
def test_the_capture_command_for_cron(tmp_path, monkeypatch):
    from datetime import date

    from typer.testing import CliRunner

    from cli.main import app

    config = {"results_dir": str(tmp_path)}
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(tcbs, "all_matches", lambda: [{"account": "x", "trade_id": "a", "symbol": "HDB", "side": "buy",
                                                       "order_shares": 28, "shares": 28, "price": 21_900}])
    out = CliRunner().invoke(app, ["executions", "--capture", "--quiet"]).output
    assert out.strip() == f"{date.today().isoformat()}: 1 new execution(s), 1 kept for the day."
    out = CliRunner().invoke(app, ["executions", "--capture", "--quiet"]).output
    assert "0 new execution(s), 1 kept for the day." in out

"""Paper trading: orders through the guard in the morning, fills on the day's bars in the
evening, with fees, the sales tax, T+2 and the mark against the VN30."""

import json

import pytest

from tests.test_daily import ROWS, _closes, _plan, _world
from tests.test_rank import _book
from tradingagents import daily, guard, paper, rank


def NO_MINUTES(code, day):
    return None


def _bar(table):
    return lambda code, day: table.get((code, day))


@pytest.fixture
def config(tmp_path):
    cfg = {"results_dir": str(tmp_path)}
    _plan(cfg)                                                       # 30% now in HDB; a cut below 1,620
    return cfg


@pytest.mark.unit
def test_a_buy_fills_at_the_open_or_its_limit_and_a_sale_at_the_open():
    assert paper.fill_price({"side": "buy", "limit": 22_000}, {"Open": 21_800, "Low": 21_500}) == 21_800
    assert paper.fill_price({"side": "buy", "limit": 22_000}, {"Open": 22_300, "Low": 21_900}) == 22_000
    assert paper.fill_price({"side": "buy", "limit": 22_000}, {"Open": 22_300, "Low": 22_100}) is None
    assert paper.fill_price({"side": "sell", "limit": 21_000}, {"Open": 20_800, "Low": 20_500}) == 20_800


@pytest.mark.unit
def test_the_morning_places_the_plan_on_the_paper_account_through_the_guard(config):
    paper.start(config, "VN30", 10_000_000, day="2026-10-29")
    with pytest.raises(FileExistsError):
        paper.start(config, "VN30", 1, day="2026-10-29")
    w = rank.watch(config, "VN30", "2026-11-02", index_bars=lambda c, t: _closes([1700]), breadth=[])
    decisions = paper.place(config, "VN30", w, "2026-11-02", price={"HDB": 21_800}.get)
    [d] = decisions
    assert d.proposal.symbol == "HDB" and d.status == "reduced"      # 30% of capital, cut to the 20% an order
    state = paper.load(config, "VN30")
    assert state["pending"] == [{"day": "2026-11-02", "symbol": "HDB", "side": "buy", "shares": d.shares, "limit": 21_800}]
    assert state["decisions"]["2026-11-02"][0]["reasons"] == d.reasons


@pytest.mark.unit
def test_the_evening_fills_with_fees_and_t2_and_marks_against_the_vn30(config):
    paper.start(config, "VN30", 10_000_000, day="2026-10-29")
    state = paper.load(config, "VN30")
    state["pending"] = [{"day": "2026-11-02", "symbol": "HDB", "side": "buy", "shares": 100, "limit": 22_000},
                        {"day": "2026-11-02", "symbol": "MWG", "side": "buy", "shares": 10, "limit": 70_000}]
    paper.save(config, "VN30", state)
    bars = {("HDB", "2026-11-02"): {"Open": 21_800, "High": 22_100, "Low": 21_600, "Close": 22_000},
            ("MWG", "2026-11-02"): {"Open": 72_000, "High": 73_000, "Low": 71_000, "Close": 72_500}}
    day1 = paper.fill(config, "VN30", "2026-11-02", bar=_bar(bars), vn30_close=1_800, minutes=NO_MINUTES)
    assert [(t["symbol"], t["shares"], t["price"]) for t in day1.trades] == [("HDB", 100, 21_800)]
    assert day1.expired == [{"day": "2026-11-02", "symbol": "MWG", "side": "buy", "shares": 10, "limit": 70_000,
                             "why": "odd lot: the board never traded a tick beyond the limit"}]
    fee = 100 * 21_800 * 0.0015
    assert day1.cash == pytest.approx(10_000_000 - 2_180_000 - fee)
    assert day1.equity == pytest.approx(day1.cash + 100 * 22_000) and paper.load(config, "VN30")["pending"] == []

    # A sale the next session is not filled: the shares settle on the second session (T+2).
    state = paper.load(config, "VN30")
    state["pending"] = [{"day": "2026-11-03", "symbol": "HDB", "side": "sell", "shares": 100, "limit": 22_000}]
    paper.save(config, "VN30", state)
    bars[("HDB", "2026-11-03")] = {"Open": 22_200, "High": 22_400, "Low": 22_000, "Close": 22_300}
    day2 = paper.fill(config, "VN30", "2026-11-03", bar=_bar(bars), vn30_close=1_782, minutes=NO_MINUTES)
    assert day2.trades == [] and day2.expired[0]["why"] == "no settled shares"
    assert paper.sellable(paper.load(config, "VN30"), "HDB", "2026-11-04") == 100

    state = paper.load(config, "VN30")
    state["pending"] = [{"day": "2026-11-04", "symbol": "HDB", "side": "sell", "shares": 100, "limit": 22_000}]
    paper.save(config, "VN30", state)
    bars[("HDB", "2026-11-04")] = {"Open": 22_500, "High": 22_600, "Low": 22_400, "Close": 22_500}
    day3 = paper.fill(config, "VN30", "2026-11-04", bar=_bar(bars), vn30_close=1_854, minutes=NO_MINUTES)
    proceeds = 100 * 22_500 * (1 - 0.0015 - 0.001)
    assert day3.trades[0]["price"] == 22_500 and day3.cash == pytest.approx(day1.cash + proceeds)
    assert day3.account_return == pytest.approx(day3.equity / 10_000_000 - 1) and day3.vn30_return == pytest.approx(0.03)
    assert day3.max_drawdown == 0.0                                                      # every close above the cost


@pytest.mark.unit
def test_the_routines_carry_the_paper_account(config, tmp_path):
    paper.start(config, "VN30", 10_000_000, day="2026-10-29")
    index = {"VNINDEX": _closes([1700], start="2026-11-02"), "VN30": _closes([1800], start="2026-11-02")}
    m = daily.morning(config, "VN30", _book(1_000_000, TCB=10), today="2026-11-02", news=False, holdings=False,
                      index_bars=lambda c, t: index[c], price={"HDB": 21_800, "TCB": 21_400}.get, world_closes=_world)
    assert [d.proposal.symbol for d in m.paper_orders] == ["HDB"]
    assert {(d.proposal.symbol, d.status) for d in m.guarded} >= {("TCB", "accepted")}       # the real account too
    body = daily.read_day(config, "VN30", "2026-11-02")["morning"]
    assert body["paper_orders"][0]["symbol"] == "HDB" and body["guard"]

    bars = {("HDB", "2026-11-02"): {"Open": 21_800, "High": 21_900, "Low": 21_700, "Close": 21_800}}
    e = daily.evening(config, "VN30", None, today="2026-11-02", index_bars=lambda c, t: index[c], rows=ROWS,
                      holdings=False, paper_bar=_bar(bars), paper_minutes=NO_MINUTES)
    assert e.paper.trades[0]["symbol"] == "HDB" and e.paper.equity < 10_000_000            # closed flat: the fee
    md = daily.paper_evening_markdown(e.paper)
    assert "từ 2026-10-29" in md and "| HDB | MUA |" in md
    assert json.loads((tmp_path / "paper" / "VN30.json").read_text())["equity"][-1]["vn30"] == 1800


@pytest.mark.unit
def test_the_paper_commands(config, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app

    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(cli.main.console, "width", 200)
    out = CliRunner().invoke(app, ["paper", "start", "--capital", "5000000"]).output
    assert "opened on" in out and "5,000,000 VND" in out
    assert CliRunner().invoke(app, ["paper", "start"]).exit_code == 1                       # one at a time
    out = CliRunner().invoke(app, ["paper", "status"]).output
    assert "Giá trị 5,000,000 VND" in out and "0 lệnh khớp" in out
    assert guard.Limits.from_config(config).allow_margin is False


@pytest.mark.unit
def test_the_worst_fall_is_from_the_highest_evening():
    state = {"initial": 10_000_000, "cash": 0, "started": "2026-10-29",
             "equity": [{"day": "a", "value": 10_500_000, "vn30": 1_800}, {"day": "b", "value": 11_000_000, "vn30": 1_850},
                        {"day": "c", "value": 9_900_000, "vn30": 1_700}]}
    s = paper.summary(state)
    assert s.max_drawdown == pytest.approx(9.9 / 11 - 1) and s.account_return == pytest.approx(-0.01)
    assert s.vn30_return == pytest.approx(1_700 / 1_800 - 1)


def _minutes(*rows):
    return [{"time": t, "open": o, "high": h, "low": lo, "close": c, "volume": v} for t, o, h, lo, c, v in rows]


DAY = _minutes(("09:15", 22_300, 22_300, 22_200, 22_250, 50_000),      # the opening auction, above the limit
               ("09:16", 22_200, 22_200, 21_950, 22_000, 3_000),       # trades down to the limit
               ("09:17", 21_900, 22_000, 21_900, 21_950, 1_000),
               ("14:45", 22_100, 22_100, 22_100, 22_100, 80_000))      # the closing auction


@pytest.mark.unit
def test_a_buy_fills_in_the_first_minutes_at_its_limit_and_no_more_than_a_tenth_of_each():
    filled, price, when = paper.fill_minutes({"side": "buy", "shares": 500, "limit": 22_000}, DAY)
    # 09:16: 300 at the limit (a tenth of 3,000); 09:17: 100 at its open 21,900; the closing auction never
    # trades down to the limit, so the order fills in part.
    assert (filled, when) == (400, "09:16") and price == pytest.approx((300 * 22_000 + 100 * 21_900) / 400)
    assert paper.fill_minutes({"side": "buy", "shares": 10, "limit": 21_000}, DAY) == (0, None, None)
    filled, price, when = paper.fill_minutes({"side": "sell", "shares": 100, "limit": 22_000}, DAY)
    assert (filled, price, when) == (100, 22_300, "09:15")                 # a sale at the auction's price
    assert paper.fill_minutes({"side": "buy", "shares": 5_000, "limit": 22_000}, DAY, participation=0.5)[0] == 2_000


@pytest.mark.unit
def test_hose_s_price_steps():
    assert (paper.tick(9_990), paper.tick(21_800), paper.tick(72_300)) == (10, 50, 100)


@pytest.mark.unit
def test_an_odd_lot_fills_behind_the_main_board_at_its_limit_and_never_in_an_auction():
    # The limit 22,000: the auction at 09:15 trades through it, 09:16 only touches it, 09:17 is a tick under.
    day = _minutes(("09:15", 21_800, 21_900, 21_700, 21_800, 50_000),
                   ("09:16", 22_100, 22_100, 22_000, 22_050, 3_000),
                   ("09:17", 22_000, 22_000, 21_950, 21_950, 3_000),
                   ("14:45", 21_500, 21_500, 21_500, 21_500, 80_000))
    assert paper.fill_minutes({"side": "buy", "shares": 30, "limit": 22_000}, day, odd=True) == (30, 22_000, "09:17")
    assert paper.fill_minutes({"side": "buy", "shares": 30, "limit": 21_900}, day[:3], odd=True) == (0, None, None)
    assert paper.fill_minutes({"side": "buy", "shares": 30, "limit": 22_000}, day) == (30, 21_800, "09:15")  # a round lot
    sell = _minutes(("09:16", 22_000, 22_050, 21_950, 22_000, 3_000), ("10:02", 22_000, 22_100, 22_000, 22_100, 3_000))
    assert paper.fill_minutes({"side": "sell", "shares": 24, "limit": 22_050}, sell, odd=True) == (24, 22_050, "10:02")


@pytest.mark.unit
def test_an_order_s_round_lots_and_odd_lot_fill_apart():
    day = _minutes(("09:15", 21_900, 21_950, 21_850, 21_900, 50_000),     # the round lots fill at the auction
                   ("10:30", 21_900, 21_900, 21_900, 21_900, 3_000))      # the odd lot never gets a tick under
    shares, price, legs = paper.fill_order({"side": "buy", "shares": 128, "limit": 21_900}, day, None)
    assert (shares, price) == (100, 21_900) and legs["odd"] == {"asked": 28, "shares": 0, "price": None, "time": None}
    shares, _p, legs = paper.fill_order({"side": "buy", "shares": 28, "limit": 21_900}, None,
                                        {"Open": 21_900, "High": 22_000, "Low": 21_800, "Close": 21_900})
    assert shares == 28 and legs["odd"]["price"] == 21_900                 # the day bar went a tick under


@pytest.mark.unit
def test_the_evening_fills_on_minute_bars_and_marks_to_the_closing_auction(config):
    paper.start(config, "VN30", 10_000_000, day="2026-10-29")
    state = paper.load(config, "VN30")
    state["pending"] = [{"day": "2026-11-02", "symbol": "HDB", "side": "buy", "shares": 500, "limit": 22_000}]
    paper.save(config, "VN30", state)
    result = paper.fill(config, "VN30", "2026-11-02", bar=lambda c, d: pytest.fail("the day bar is not needed"),
                        minutes=lambda code, day: DAY, vn30_close=1_800)
    [trade] = result.trades
    # The cash pays for 453 (400 round, 53 odd); the odd lot fills at 09:16, whose low is a tick under the limit.
    assert trade["time"] == "09:16" and trade["source"] == "minutes" and (trade["shares"], trade["asked"]) == (453, 500)
    assert trade["legs"]["odd"] == {"asked": 53, "shares": 53, "price": 22_000, "time": "09:16"}
    assert result.equity == pytest.approx(result.cash + 453 * 22_100)                      # the 14:45 close


@pytest.mark.unit
def test_a_holding_under_its_stop_is_sold_whole_the_next_morning(config):
    paper.start(config, "VN30", 10_000_000, day="2026-10-20")
    state = paper.load(config, "VN30")
    state["lots"] = [{"symbol": "HDB", "shares": 250, "price": 21_800, "day": "2026-10-21"}]
    state["cash"] = 4_500_000
    paper.save(config, "VN30", state)
    w = rank.watch(config, "VN30", "2026-11-02", index_bars=lambda c, t: _closes([1700]), breadth=[])
    [d] = paper.place(config, "VN30", w, "2026-11-02", price={"HDB": 20_500}.get)        # closed under 20,700
    assert (d.proposal.side, d.proposal.shares, d.status) == ("sell", 250, "accepted")

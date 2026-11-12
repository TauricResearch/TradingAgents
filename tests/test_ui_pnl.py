"""The UI's profit and loss on the real account, checked on the account's numbers of 2026-11-06."""

import pytest

from tradingagents.ui import pnl

CASH = 403_969.0


def _book():
    rows = [("HDB", 5, 21_806, 22_500, 22_450, None), ("MWG", 5, 72_222, 73_700, 75_000, None),
            ("MSN", 2, 68_921, 73_000, 71_600, None), ("GAS", 5, 75_522, 74_100, 74_600, 73_000),
            ("TCB", 433, 22_909, 21_650, 21_950, 20_350), ("TCX", 10, 28_957, 29_000, 28_900, None)]
    return [pnl.Holding(symbol=s, shares=n, cost=c, price=p, ref=r, stop=stop) for s, n, c, p, r, stop in rows]


@pytest.mark.unit
def test_the_account_s_gain_today_and_if_sold_now():
    t = pnl.table(_book(), CASH)
    tcb = next(r for r in t["rows"] if r["symbol"] == "TCB")
    assert tcb["unrealized"] == pytest.approx(-545_147) and tcb["unrealized_pct"] == pytest.approx(-0.05496, abs=1e-4)
    assert tcb["at_stop"] == pytest.approx(-1_108_047) and tcb["weight"] == pytest.approx(0.8471, abs=1e-4)
    assert t["capital"] == pytest.approx(11_065_919) and t["stocks"] == pytest.approx(10_661_950)
    assert t["unrealized"] == pytest.approx(-532_809) and t["unrealized_pct"] == pytest.approx(-532_809 / 11_194_759)
    assert t["day"] == pytest.approx(-134_850)
    assert t["sell_costs"] == pytest.approx(26_654.875) and t["if_sold"] == pytest.approx(-559_463.875)
    assert t["complete"] is True
    assert next(r for r in t["rows"] if r["symbol"] == "MWG")["at_stop"] is None       # no stop: no guess


@pytest.mark.unit
def test_today_s_buys_count_from_their_price_and_sales_from_the_reference():
    h = pnl.Holding(symbol="X", shares=15, cost=100, price=102, ref=100)
    fills = [{"symbol": "X", "side": "buy", "shares": 5, "price": 101},
             {"symbol": "X", "side": "sell", "shares": 4, "price": 103},
             {"symbol": "Y", "side": "buy", "shares": 9, "price": 1}]
    assert pnl.day_change(h, fills) == pytest.approx((102 - 100) * 10 + (102 - 101) * 5 + (103 - 100) * 4)


@pytest.mark.unit
def test_a_missing_price_is_left_out_not_guessed():
    book = _book()
    book[0].price = None
    t = pnl.table(book, CASH)
    hdb = t["rows"][0]
    assert hdb["unrealized"] is None and hdb["value"] is None and hdb["day"] is None
    assert t["complete"] is False and t["unrealized"] == pytest.approx(-532_809 - 3_470)


@pytest.mark.unit
def test_what_if_a_price_changes():
    t = pnl.whatif(_book(), CASH, price={"TCB": 21_000})
    tcb = next(r for r in t["rows"] if r["symbol"] == "TCB")
    assert tcb["price"] == 21_000 and tcb["unrealized"] == pytest.approx(-826_597)
    assert tcb["change"] == pytest.approx(-281_450) and tcb["weight"] == pytest.approx(0.8432, abs=1e-4)
    assert t["unrealized"] == pytest.approx(-814_259) and t["change"] == pytest.approx(-281_450)


@pytest.mark.unit
def test_one_move_per_listing_price_then_percent_then_all():
    t = pnl.whatif(_book(), CASH, all_pct=-10, pct={"TCB": 0, "HDB": 10}, price={"HDB": 20_000})
    rows = {r["symbol"]: r for r in t["rows"]}
    assert rows["HDB"]["price"] == 20_000                                     # the price wins
    assert rows["TCB"]["price"] == 21_650                                     # its own 0% replaces the -10%
    assert rows["MWG"]["price"] == pytest.approx(73_700 * 0.9)


@pytest.mark.unit
def test_the_book_is_summed_across_sub_accounts():
    data = {"accounts": [
        {"accountNo": "1", "error": None, "cash": 400_000.0, "holdings": [
            {"symbol": "TCB", "stock": True, "quantity": 400.0, "available": 400.0, "settling": 0.0,
             "avgPrice": 23_000.0, "currentPrice": None},
            {"symbol": "BOND1", "stock": False, "quantity": 5.0, "avgPrice": 100_000.0}]},
        {"accountNo": "2", "error": None, "cash": 3_969.0, "holdings": [
            {"symbol": "TCB", "stock": True, "quantity": 33.0, "available": 13.0, "settling": 20.0,
             "avgPrice": 21_800.0, "currentPrice": 21_650.0}]}]}
    [tcb] = pnl.holdings_from_book(data)
    assert tcb["symbol"] == "TCB" and tcb["shares"] == 433 and tcb["available"] == 413 and tcb["settling"] == 20
    assert tcb["cost"] == pytest.approx((400 * 23_000 + 33 * 21_800) / 433) and tcb["price"] == 21_650
    assert pnl.cash_from_book(data) == 403_969 and pnl.cash_from_book({"accounts": []}) is None


@pytest.mark.unit
def test_a_holding_without_a_cost_adds_no_selling_cost_to_a_gain_it_does_not_count():
    book = [pnl.Holding(symbol="A", shares=10, cost=100, price=110), pnl.Holding(symbol="B", shares=1_000, cost=None, price=50)]
    t = pnl.table(book, 0.0)
    assert t["unrealized"] == pytest.approx(100) and t["sell_costs"] == pytest.approx(1_100 * 0.25 / 100)
    assert t["if_sold"] == pytest.approx(100 - 2.75) and t["complete"] is False


@pytest.mark.unit
def test_without_the_cash_the_capital_and_weights_are_unknown():
    t = pnl.table(_book(), None)
    assert t["capital"] is None and all(r["weight"] is None for r in t["rows"])
    assert t["unrealized"] == pytest.approx(-532_809)


@pytest.mark.unit
def test_what_if_rows_add_up_to_the_total_change():
    book = [pnl.Holding(symbol="A", shares=10, cost=100, price=110), pnl.Holding(symbol="B", shares=10, cost=40, price=None)]
    t = pnl.whatif(book, 0.0, price={"A": 120, "B": 50})
    assert [r["change"] for r in t["rows"]] == [pytest.approx(100), None]
    assert t["change"] == pytest.approx(100) and t["complete"] is False

"""The risk guard: every rule an order passes before it is placed."""

import pytest

from tradingagents import guard

SECTOR = {"TCB": "Ngân hàng", "HDB": "Ngân hàng", "MWG": "Bán lẻ", "HPG": "Nguyên vật liệu"}.get


def _check(proposals, cash=10_000_000, positions=None, config=None, **limits):
    account = guard.Account(cash=cash, positions=positions or {}, **{k: limits.pop(k) for k in
                                                                       ("equity_last_evening", "equity_week_ago",
                                                                        "orders_today", "pending") if k in limits})
    return guard.check(proposals, account, guard.Limits(**limits), config or {"results_dir": "/nonexistent"},
                       sector=lambda s: SECTOR(s, "Khác"))


@pytest.mark.unit
def test_an_order_within_every_limit_is_accepted():
    [d] = _check([guard.Proposal("MWG", "buy", 20, 72_000)])
    assert (d.status, d.shares, d.reasons, d.ok) == ("accepted", 20, [], True)


@pytest.mark.unit
def test_no_margin_cuts_a_buy_to_the_cash_after_the_sales():
    held = {"TCB": guard.Position(433, 21_400)}
    decisions = _check([guard.Proposal("HDB", "buy", 300, 21_800), guard.Proposal("TCB", "sell", 100, 21_400)],
                       cash=-500_000, positions=held, max_order_pct=100, max_position_pct=100, max_sector_pct=100)
    sell, buy = decisions                                                   # sales are decided first
    assert sell.proposal.side == "sell" and sell.status == "accepted"
    # 100 TCB at 21,400 less 0.25% leaves about 1.63m after the -0.5m: 74 HDB at 21,800 plus the fee.
    assert buy.status == "reduced" and buy.shares == 74 and "no margin" in buy.reasons[-1]


@pytest.mark.unit
def test_one_listing_one_sector_and_one_order_stay_under_their_share():
    held = {"TCB": guard.Position(400, 21_000)}                             # 8.4m of a 18.4m account in banks
    [d] = _check([guard.Proposal("HDB", "buy", 1_000, 20_000)], positions=held,
                 max_order_pct=100, max_position_pct=100, max_sector_pct=50)
    assert d.status == "reduced" and d.shares == 40 and "50% of capital in Ngân hàng" in d.reasons[-1]
    [d] = _check([guard.Proposal("MWG", "buy", 100, 70_000)], max_order_pct=20)
    assert d.shares == 28 and "20% of capital an order" in d.reasons[0]
    [d] = _check([guard.Proposal("MWG", "buy", 100, 70_000)], max_order_pct=100, max_position_pct=10)
    assert d.shares == 14


@pytest.mark.unit
def test_a_sale_only_of_settled_shares():
    held = {"HDB": guard.Position(300, 21_800, sellable=100)}
    [d] = _check([guard.Proposal("HDB", "sell", 300, 21_800)], positions=held)
    assert d.status == "reduced" and d.shares == 100 and "T+2" in d.reasons[0]
    [d] = _check([guard.Proposal("HDB", "sell", 300, 21_800)], positions={"HDB": guard.Position(300, 21_800, sellable=0)})
    assert d.status == "blocked" and d.reasons == ["no settled shares to sell (T+2)"]


@pytest.mark.unit
@pytest.mark.parametrize("proposal, kwargs, reason", [
    (guard.Proposal("MWG", "buy", 10, None), {}, "no price"),
    (guard.Proposal("MWG", "buy", 10, 80_000, reference=72_000), {}, "outside the ±7% band"),
    (guard.Proposal("MWG", "buy", 10, 76_000), {"positions": {"MWG": guard.Position(5, 72_000)}}, "more than 3% from"),
    (guard.Proposal("MWG", "buy", 10, 72_000), {"orders_today": 12}, "the day's 12 orders are used"),
    (guard.Proposal("MWG", "buy", 10, 72_000), {"pending": {("MWG", "buy")}}, "already an order"),
    (guard.Proposal("MWG", "buy", 10, 72_000), {"equity_last_evening": 11_000_000}, "since the last evening"),
    (guard.Proposal("MWG", "buy", 10, 72_000), {"equity_week_ago": 12_000_000}, "in five evenings"),
])
def test_what_blocks_an_order(proposal, kwargs, reason):
    [d] = _check([proposal], **kwargs)
    assert d.status == "blocked" and reason in d.reasons[-1]


@pytest.mark.unit
def test_losses_stop_buying_but_not_selling():
    held = {"TCB": guard.Position(100, 21_000)}
    sell, buy = _check([guard.Proposal("MWG", "buy", 10, 72_000), guard.Proposal("TCB", "sell", 100, 21_000)],
                       positions=held, equity_last_evening=20_000_000)
    assert sell.ok and not buy.ok


@pytest.mark.unit
def test_the_kill_switch_blocks_everything(tmp_path):
    (tmp_path / "KILL").write_text("")
    decisions = _check([guard.Proposal("TCB", "sell", 100, 21_000)], positions={"TCB": guard.Position(100, 21_000)},
                       config={"results_dir": str(tmp_path)})
    assert [d.reasons for d in decisions] == [["kill switch on"]]
    assert guard.killed({"results_dir": "/nonexistent", "risk_kill_switch": True})


@pytest.mark.unit
def test_limits_come_from_the_config():
    limits = guard.Limits.from_config({"risk_limits": {"max_position_pct": 15, "unknown": 1}})
    assert limits.max_position_pct == 15 and limits.allow_margin is False

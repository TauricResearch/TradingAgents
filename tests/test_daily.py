"""The morning and evening routines: the journal, breadth triggers, the orders carried out,
the return since the plan began, the signals to rank again, and the overnight news."""

import json

import pandas as pd
import pytest

from tests.test_rank import FakeLLM, _book, _closes, _ranking
from tradingagents import daily, rank

ROWS = [{"symbol": "HDB", "above_ma50": 0.02, "above_ma200": 0.05, "ret_20d": 0.01, "rsi": 55, "foreign_net_ratio": 0.03},
        {"symbol": "HPG", "above_ma50": -0.01, "above_ma200": 0.02, "ret_20d": -0.02, "rsi": 45}]


def _plan(config, as_of="2026-10-29", breadth_rules=(), cut_level=1620):
    """A ranking with a plan: 30% now in HDB, tranche 1 (+20%) on a breadth rule, a cut below ``cut_level``."""
    path = _ranking(config, as_of, [("HDB", 100)])
    body = json.loads(path.read_text())
    body["picks"][0].update(entry_zone="21.600-22.000", stop="20.700", reason="cheap bank")
    stance = rank.MarketStance(
        stance="defensive", exposure_pct=30, rationale="r", reduce_if="cut", reduce_to_pct=10,
        reduce_rule=rank.PriceRule(index="VNINDEX", direction="below", level=cut_level),
        tranches=[rank.Tranche(pct=20, trigger="breadth recovers", breadth_rules=list(breadth_rules))])
    body["stance"] = {**stance.model_dump(), "target_pct": stance.target_pct}
    path.write_text(json.dumps(body))


def _world(symbol, start, end):
    return pd.Series([100.0, 99.0], index=pd.to_datetime(["2026-10-30", "2026-11-02"]))


def _evening(config, day, rows=ROWS, book=None, closes=(1700, 1700), prices=None, **kw):
    index = {"VNINDEX": _closes([closes[0]], start=day), "VN30": _closes([closes[1]], start=day)}
    kw.setdefault("holdings", False)
    return daily.evening(config, "VN30", book, today=day, index_bars=lambda c, t: index[c],
                         price=(prices or {"HDB": 21_800}).get, rows=rows, **kw)


@pytest.mark.unit
def test_a_breadth_rule_is_met_on_its_run_of_evenings():
    rule = rank.BreadthRule(measure="above_ma50", direction="above", level=50, sessions=2)
    flow = rank.BreadthRule(measure="foreign_net", direction="above", level=0, sessions=2)
    history = [("2026-10-29", {"above_ma50": 0.9, "foreign_net": 0.01}),     # the ranking's day: not counted
               ("2026-10-30", {"above_ma50": 0.55, "foreign_net": -0.01}),
               ("2026-11-02", {"above_ma50": 0.60, "foreign_net": 0.02}),
               ("2026-11-03", {"above_ma50": 0.62, "foreign_net": 0.01})]
    assert rank.first_breadth_hit(history, "2026-10-29", [rule]) == "2026-11-02"
    assert rank.first_breadth_hit(history, "2026-10-29", [rule, flow]) == "2026-11-03"   # both on one evening
    assert rank.first_breadth_hit(history[:2], "2026-10-29", [rule]) is None
    assert rule.describe() == "listings above MA50 >= 50%, 2 evenings in a row"


@pytest.mark.unit
def test_the_evening_records_the_day_and_triggers_a_breadth_tranche(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _plan(config, breadth_rules=[rank.BreadthRule(measure="above_ma50", direction="above", level=50, sessions=2)])
    first = _evening(config, "2026-10-30")
    assert first.watch.exposure_pct == 30 and first.watch.triggers[0].hit is None
    assert first.breadth["above_ma50"] == 0.5 and first.closes == {"VNINDEX": 1700, "VN30": 1700}

    second = _evening(config, "2026-11-02")                    # a second evening at 50%: the tranche is met
    assert second.watch.triggers[0].hit == "2026-11-02" and second.watch.exposure_pct == 50
    body = json.loads((rank.journal_dir(config, "VN30") / "2026-11-02.json").read_text())["evening"]
    assert body["breadth"]["above_ma50"] == 0.5 and body["plan"]["exposure_pct"] == 50
    assert body["plan"]["triggers"] == {"1": "2026-11-02", "cut": None} and body["rerank"] == []
    assert [d for d, _ in rank.breadth_history(config, "VN30")] == ["2026-10-30", "2026-11-02"]


@pytest.mark.unit
def test_the_evening_sets_the_account_against_the_plan_and_the_morning_s_orders(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _plan(config)
    daily.write_day(config, "VN30", "2026-11-02", "morning", {
        "account": {"positions": {"TCB": {"shares": 433}}},
        "orders": [{"symbol": "TCB", "side": "sell", "shares": 420}, {"symbol": "HDB", "side": "buy", "shares": 29}]})
    book = _book(9_000_000, TCB=13, HDB=10)                     # TCB sold, HDB a third bought
    result = _evening(config, "2026-11-02", book=book, prices={"HDB": 21_800, "TCB": 21_400})
    assert {o["symbol"]: o["done"] for o in result.carried} == {"TCB": 1.0, "HDB": 0.34}
    body = daily.read_day(config, "VN30", "2026-11-02")
    assert body["morning"]["orders"][0]["symbol"] == "TCB"     # the morning's part is kept
    account = body["evening"]["account"]
    assert account["capital"] == 9_000_000 + 13 * 21_400 + 10 * 21_800 and set(account["positions"]) == {"TCB", "HDB"}
    assert body["evening"]["drift"] == pytest.approx(daily.drift(result.plan))


@pytest.mark.unit
def test_the_return_since_the_plan_began_is_set_against_the_vn30(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _plan(config)
    _evening(config, "2026-10-30", book=_book(10_000_000), closes=(1700, 1800))
    result = _evening(config, "2026-11-02", book=_book(10_500_000), closes=(1700, 1890))
    assert result.since == "2026-10-30"
    assert result.account_return == pytest.approx(0.05) and result.index_return == pytest.approx(0.05)


@pytest.mark.unit
def test_the_signals_that_call_for_a_new_ranking(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _plan(config, cut_level=1650)
    calm = _evening(config, "2026-10-30")
    assert calm.signals == []
    cut = _evening(config, "2026-11-02", closes=(1640, 1700))
    assert cut.signals == ["the cut triggered on 2026-11-02"]

    w = rank.Watch("VN30", "2026-10-01", "2026-11-02", cut.watch.stance, [], 30, [], {})
    under = rank.Rebalance(1e8, 0, [rank.Order(s, "buy, now", 0, 1, 0, 1, "", notes=["under its stop 2"])
                                    for s in ("A", "B", "C")])
    history = [("2026-10-02", {"above_ma50": 0.2}), ("2026-11-02", {"above_ma50": 0.6})]
    assert daily.rerank_signals(w, under, history, 22) == [
        "3 picks under their stops (A, B, C)", "breadth turned: listings above MA50 from 20% to 60%",
        "the plan is 22 sessions old"]


@pytest.mark.unit
def test_the_morning_lists_the_orders_and_the_news_that_matters(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _plan(config)
    daily.write_day(config, "VN30", "2026-11-02", "evening", {"rerank": ["the plan is 16 sessions old"]})
    fetched = []

    def news(symbol, start, end):
        fetched.append((symbol, start, end))
        return f"### {symbol} board approves rights issue (source: CafeF, tin theo mã, 2026-11-02 18:00)"

    def respond(prompt, schema):
        if schema is daily.HoldingsReview:
            return daily.HoldingsReview(summary="TCB is the whole account.", positions=[
                daily.HoldingStrategy(symbol="TCB", action="trim", conviction=4, stop=20_300, reason="r", change_if="c")])
        assert "HDB** (buy now, stop 20.700; cheap bank)" in prompt and "TCB** (held, not in the plan)" in prompt
        return daily.NewsAlerts(alerts=[
            daily.NewsAlert(symbol="HDB", severity="high", headline="HDB board approves rights issue", why="dilution"),
            daily.NewsAlert(symbol="ZZZ", severity="medium", headline="x", why="not a listing of the plan")])

    index = {"VNINDEX": _closes([1700]), "VN30": _closes([1800])}
    result = daily.morning(config, "VN30", _book(10_000_000, TCB=433), today="2026-11-03", llm=FakeLLM(respond),
                           index_bars=lambda c, t: index[c], price={"HDB": 21_800, "TCB": 21_400}.get,
                           fetch_news=news, world_closes=_world, metrics=_metrics,
                           commentary=lambda start, end: "### Góc nhìn 03/11: chưa chạm đáy? (source: Vietstock, ý kiến "
                                                         "chuyên gia, 2026-11-02 19:36)")
    assert sorted(s for s, _, _ in fetched) == ["HDB", "TCB"] and fetched[0][1:] == ("2026-11-02", "2026-11-03")
    assert [a.symbol for a in result.alerts] == ["HDB"]                  # an unknown symbol is dropped
    assert result.yesterday["rerank"] == ["the plan is 16 sessions old"]
    body = daily.read_day(config, "VN30", "2026-11-03")["morning"]
    assert {o["symbol"]: o["side"] for o in body["orders"]} == {"HDB": "buy", "TCB": "sell"}
    assert body["alerts"][0]["headline"] == "HDB board approves rights issue"
    assert body["commentary"] == ["Góc nhìn 03/11: chưa chạm đáy? (Vietstock, 2026-11-02 19:36)"]
    assert body["world"][0]["name"] == "S&P 500" and body["world"][0]["change"] == pytest.approx(-0.01)


@pytest.mark.unit
def test_a_monday_morning_reads_the_weekend_and_no_news_calls_no_model(tmp_path):
    assert daily._since("2026-11-02") == "2026-10-30" and daily._since("2026-11-03") == "2026-11-02"
    config = {"results_dir": str(tmp_path)}
    _plan(config)
    index = {"VNINDEX": _closes([1700]), "VN30": _closes([1800])}
    result = daily.morning(config, "VN30", None, today="2026-11-03", news=False, index_bars=lambda c, t: index[c],
                           llm=FakeLLM(lambda p, s: pytest.fail("no model without --news")))
    assert result.plan is None and result.alerts == [] and result.watch is not None


@pytest.mark.unit
def test_the_commands_print_the_day(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app

    config = {"results_dir": str(tmp_path)}
    _plan(config)
    index = {"VNINDEX": _closes([1700], start="2026-11-03"), "VN30": _closes([1800], start="2026-11-03")}
    config["final_reports_dir"] = str(tmp_path / "final")
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(rank, "_index_bars", lambda code, today: index[code])
    monkeypatch.setattr(rank, "last_price", {"HDB": 21_800, "TCB": 21_400}.get)
    monkeypatch.setattr(daily.screen, "run_screen", lambda basket, as_of=None, refresh=False, progress=None: ROWS)
    monkeypatch.setattr(cli.main, "_load_book", lambda p: _book(10_000_000, TCB=433))
    monkeypatch.setattr(cli.main.console, "width", 300)

    out = CliRunner().invoke(app, ["morning", "VN30", "--portfolio", "tcbs", "--no-news", "--no-holdings",
                                   "--as-of", "2026-11-03", "--no-open"]).output
    assert "Danh mục theo kế hoạch hôm nay" in out and "Tài khoản thật so với kế hoạch" in out and "BÁN" in out
    out = CliRunner().invoke(app, ["evening", "VN30", "--portfolio", "tcbs", "--as-of", "2026-11-03", "--no-holdings", "--no-open"]).output
    assert "VN30 ngày 2026-11-03" in out and "trên MA50 50%" in out and "Lệnh sáng nay: 0/2 đã thực hiện" in out
    assert "Kế hoạch vẫn giữ nguyên" in out and "HTML report:" in out
    assert sorted(p.name.split("_")[0] for p in (tmp_path / "final").iterdir() if p.is_dir()) == [
        "DAILY-VN30-evening", "DAILY-VN30-morning"]


def _metrics(code):
    return {"ret_20d": -0.04, "above_ma50": -0.02, "rsi": 41, "pe": 6.1, "price_vnd": 21_400, "last_close": 21.4}


@pytest.mark.unit
def test_the_morning_reviews_each_holding_with_its_cost_profit_and_plan(tmp_path):
    from tradingagents.portfolio import PortfolioContext, Position

    config = {"results_dir": str(tmp_path)}
    _plan(config)
    book = PortfolioContext(cash=192_617, currency="VND", positions=[
        Position(ticker="TCB", quantity=433, average_price=21_855), Position(ticker="TCX", quantity=24, average_price=30_000),
        Position(ticker="VN30F2611", quantity=1, average_price=None)])
    prompts = []

    def respond(prompt, schema):
        prompts.append(prompt)
        return daily.HoldingsReview(summary="TCB is 92% of the account.", positions=[
            daily.HoldingStrategy(symbol="TCB", action="trim", conviction=4, stop=20_300, take_profit=23_000,
                                  reason="91% of capital, 2% under cost.", change_if="a close above 21,855"),
            daily.HoldingStrategy(symbol="TCX", action="sell", conviction=3, reason="weak", change_if="x"),
            daily.HoldingStrategy(symbol="ZZZ", action="add", conviction=1, reason="not held", change_if="x")])

    index = {"VNINDEX": _closes([1700]), "VN30": _closes([1800])}
    result = daily.morning(config, "VN30", book, today="2026-11-03", news=False, llm=FakeLLM(respond),
                           index_bars=lambda c, t: index[c], price={"HDB": 21_800, "TCB": 21_400, "TCX": 26_300}.get,
                           world_closes=_world, metrics=_metrics)
    [prompt] = prompts
    assert "**TCB**: 433 shares, cost 21,855, price 21,400, -2.1%" in prompt and "of capital" in prompt
    assert "The ranking's plan: not in the plan: sell" in prompt                    # TCB is not a pick of this plan
    assert "20d -4.0%" in prompt and "Price (VND): 21,400" in prompt and "VN30F" not in prompt
    assert "The plan's stance: defensive, 30% of the capital in stocks today." in prompt
    assert [p.symbol for p in result.review.positions] == ["TCB", "TCX"]           # an unheld symbol is dropped
    body = daily.read_day(config, "VN30", "2026-11-03")["morning"]
    assert body["holdings_review"]["positions"][0]["action"] == "trim"

    md = daily.review_markdown(result.review, result.holdings)
    assert "| TCB | 433 | 21,855 | 21,400 | -2.1% |" in md and "**bán bớt**" in md and "| 20,300 | 23,000 | - |" in md
    assert "Đổi quan điểm khi: a close above 21,855" in md


@pytest.mark.unit
def test_the_routines_write_markdown_for_docgraph_and_an_html_page(tmp_path):
    config = {"results_dir": str(tmp_path / "logs"), "final_reports_dir": str(tmp_path / "final")}
    _plan(config)
    result = _evening(config, "2026-11-02", book=_book(10_000_000, TCB=433), prices={"HDB": 21_800, "TCB": 21_400})
    report_dir, page = daily.write_report(config, "evening", "VN30", "2026-11-02", daily.evening_parts(result))
    assert report_dir.is_dir() and report_dir.parent.name == "final"
    assert report_dir.name.startswith("DAILY-VN30-evening_2026-11-02_")
    index = (report_dir / "_index.md").read_text()
    assert "- Analysis date: 2026-11-02" in index
    # Content is either inlined or in sub-files; collect all text from the directory.
    all_text = "\n".join(p.read_text() for p in report_dir.rglob("*.md"))
    assert "Phiên hôm nay" in all_text and "Kế hoạch" in all_text
    assert "| TCB | không có trong kế hoạch: bán | 433 |" in all_text and "BÁN" in all_text
    assert page.name == "complete_report.html" and "Tài khoản so với kế hoạch" in page.read_text()
    assert not list((tmp_path / "final").glob("VN30_*.md"))
    assert daily.write_report({**config, "final_reports_dir": None}, "evening", "VN30", "2026-11-02",
                              daily.evening_parts(result))[0] is None


def _evening_with(config, day, positions):
    daily.write_day(config, "VN30", day, "evening", {"account": {"positions": positions}})


@pytest.mark.unit
def test_each_holding_s_history_starts_at_its_first_evening_and_resets_once_sold(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _evening_with(config, "2026-10-29", {"TCB": {"shares": 433, "price": 22_000}, "HPG": {"shares": 10, "price": 20_000}})
    _evening_with(config, "2026-10-30", {"TCB": {"shares": 433, "price": 21_000}})                 # HPG sold
    _evening_with(config, "2026-11-02", {"TCB": {"shares": 433, "price": 21_500}, "HPG": {"shares": 5, "price": 20_500}})
    _evening_with(config, "2026-11-03", {"TCB": {"shares": 433, "price": 99_999}})                 # the day itself: unread
    history = daily.position_history(config, "VN30", "2026-11-03", ["TCB", "HPG", "FPT"])
    assert history["TCB"] == {"since": "2026-10-29", "evenings": 3, "price_then": 22_000, "low": 21_000, "high": 22_000}
    assert history["HPG"]["since"] == "2026-11-02" and "FPT" not in history
    assert daily.history_line(history["TCB"], 21_250) == (
        "Held since 2026-10-29 (3 evenings recorded), price -3.4% since; range 21,000-22,000")
    rows = daily.history_rows(history, [{"symbol": "TCB", "price": 21_250, "cost": 22_909, "profit": -0.072}])
    assert rows[0] == ["TCB", "2026-10-29", 3, "22,000", "21,250", "-3.4%", "21,000", "22,000", "22,909", "-7.2%"]


@pytest.mark.unit
def test_a_holding_that_carries_the_account_or_breaks_its_stop_is_analysed_in_full(tmp_path):
    holdings = [{"symbol": "TCB", "weight": 93.0, "price": 21_250}, {"symbol": "MWG", "weight": 3.6, "price": 68_000},
                {"symbol": "GAS", "weight": 2.3, "price": 75_600}, {"symbol": "MSN", "weight": 1.4, "price": 69_800}]
    review = daily.HoldingsReview(summary="s", positions=[
        daily.HoldingStrategy(symbol="MWG", action="hold", conviction=2, stop=68_500, reason="r", change_if="c")])
    alerts = [daily.NewsAlert(symbol="GAS", severity="high", headline="h", why="w"),
              daily.NewsAlert(symbol="MSN", severity="medium", headline="h", why="w")]
    assert daily.deep_candidates(holdings, review, alerts) == [
        {"symbol": "TCB", "why": ["93% of capital"]},
        {"symbol": "MWG", "why": ["price 68,000 at or under its stop 68,500"]},
        {"symbol": "GAS", "why": ["high-severity news"]}]

    config = {"results_dir": str(tmp_path), "final_reports_dir": str(tmp_path / "final")}
    (tmp_path / "final").mkdir()
    (tmp_path / "final" / "TCB.VN_2026-11-03_08-00-00.md").write_text(
        "# r\n\n- Analysis date: 2026-11-03\n- Rating: Underweight\n- Generated: 2026-11-03 08:00:00\n\n"
        "## V. Portfolio Manager Decision\n\n**Executive Summary**: Trim TCB to 20% of capital.\n")
    earlier = daily.analysed_on(config, "TCB", "2026-11-03")
    assert earlier["rating"] == "Underweight" and earlier["decision"] == "Trim TCB to 20% of capital."
    assert daily.analysed_on(config, "MWG", "2026-11-03") is None

    ran = []

    class Graph:
        def propagate(self, ticker, day, portfolio=None):
            ran.append((ticker, day, portfolio))
            return {"final_trade_decision": "Rating: Underweight. Trim to 10%."}, "Underweight"

    suggested, runs = daily._deep(config, holdings, review, alerts, "2026-11-03", "BOOK", 1, Graph)
    assert [c["symbol"] for c in suggested] == ["MWG", "GAS"]                  # TCB was analysed today already
    assert runs[0]["symbol"] == "TCB" and runs[0]["source"] == "analysed earlier today (2026-11-03 08:00:00)"
    assert ran == [("MWG.VN", "2026-11-03", "BOOK")] and runs[1]["rating"] == "Underweight"
    assert [r["symbol"] for r in daily._deep(config, holdings, review, alerts, "2026-11-03", None, 0, Graph)[1]] == ["TCB"]


@pytest.mark.unit
def test_the_evening_reviews_the_holdings_on_the_closes_and_reports_them(tmp_path):
    from tradingagents.portfolio import PortfolioContext, Position

    config = {"results_dir": str(tmp_path / "logs"), "final_reports_dir": str(tmp_path / "final")}
    _plan(config)
    _evening_with(config, "2026-10-30", {"TCB": {"shares": 433, "price": 22_000}})
    book = PortfolioContext(cash=-670_142, currency="VND",
                            positions=[Position(ticker="TCB", quantity=433, average_price=22_909)])
    prompts = []

    def respond(prompt, schema):
        prompts.append(prompt)
        return daily.HoldingsReview(summary="Cash is negative.", positions=[
            daily.HoldingStrategy(symbol="TCB", action="trim", conviction=4, stop=20_350, reason="r", change_if="c")])

    result = _evening(config, "2026-11-02", book=book, prices={"HDB": 21_800, "TCB": 21_250}, holdings=True,
                      llm=FakeLLM(respond), metrics=_metrics)
    [prompt] = prompts
    assert prompt.startswith("You manage a Vietnamese investor's holdings after the close of 2026-11-02")
    assert "Held since 2026-10-30 (1 evenings recorded), price -3.4% since" in prompt
    assert "The basket's breadth: above MA50 50%" in prompt
    assert result.deep_suggested == [{"symbol": "TCB", "why": [f"{result.holdings[0]['weight']:.0f}% of capital"]}]
    body = daily.read_day(config, "VN30", "2026-11-02")["evening"]
    assert body["account"]["positions"]["TCB"]["cost"] == 22_909 and body["holdings_review"]["positions"][0]["action"] == "trim"
    report_dir, _page = daily.write_report(config, "evening", "VN30", "2026-11-02", daily.evening_parts(result))
    all_text = "\n".join(p.read_text() for p in report_dir.rglob("*.md"))
    assert "Mã đang giữ" in all_text and "Lịch sử vị thế" in all_text and "Phân tích sâu" in all_text
    assert "`tradingagents --ticker TCB.VN --portfolio tcbs`" in all_text and "Kế hoạch" in all_text


@pytest.mark.unit
def test_a_second_morning_keeps_the_day_s_opening_book_for_the_evening(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _plan(config)
    index = {"VNINDEX": _closes([1700]), "VN30": _closes([1800])}

    def run(book):
        return daily.morning(config, "VN30", book, today="2026-11-03", news=False, holdings=False,
                             index_bars=lambda c, t: index[c], price={"HDB": 21_800, "TCB": 21_400}.get,
                             world_closes=_world)

    run(_book(10_000_000, TCB=433))                              # 8:00: TCB to sell, HDB to buy
    run(_book(1_000_000, TCB=13, HDB=400))                        # 16:37: most of it done
    body = daily.read_day(config, "VN30", "2026-11-03")["morning"]
    assert body["opening"]["account"]["positions"]["TCB"]["shares"] == 433
    assert {o["symbol"] for o in body["opening"]["orders"]} == {"TCB", "HDB"}
    assert body["account"]["positions"]["TCB"]["shares"] == 13   # the latest run's own view is kept too
    done = {o["symbol"]: o["done"] for o in daily.carried_out(body, {"TCB": {"shares": 13}, "HDB": {"shares": 400}})}
    assert done["TCB"] == pytest.approx(0.97) and done["HDB"] > 0.9   # 420 of the 433 to sell


@pytest.mark.unit
def test_only_the_morning_review_reads_earlier_analyses_from_docgraph(tmp_path, monkeypatch):
    from tradingagents.portfolio import PortfolioContext, Position

    config = {"results_dir": str(tmp_path)}
    _plan(config)
    book = PortfolioContext(cash=1_000, currency="VND", positions=[Position(ticker="TCB", quantity=100, average_price=21_855)])
    asked = []

    def recall(ticker, day, config, entries=None, query=None):
        asked.append((ticker, day))
        return "[TCB.VN analysis of 2026-11-02 | outcome not yet known]\nThesis: credit growth; stop 20,300."

    monkeypatch.setattr(daily.rank, "_recall", recall)
    prompts = []

    def respond(prompt, schema):
        prompts.append(prompt)
        return daily.HoldingsReview(summary="s", positions=[])

    index = {"VNINDEX": _closes([1700]), "VN30": _closes([1800])}
    daily.morning(config, "VN30", book, today="2026-11-03", news=False, llm=FakeLLM(respond),
                  index_bars=lambda c, t: index[c], price={"HDB": 21_800, "TCB": 21_400}.get,
                  world_closes=_world, metrics=_metrics)
    assert asked == [("TCB.VN", "2026-11-03")]
    assert "Earlier analyses (DocGraph" in prompts[0] and "Thesis: credit growth; stop 20,300." in prompts[0]

    asked.clear()
    assert daily.holding_inputs(config, book, None, None, "2026-11-03", {}, _metrics)[0]["recalled"] == ""
    assert asked == []                                                              # the evening and the scan don't ask


@pytest.mark.unit
def test_the_review_is_unchanged_when_docgraph_has_nothing():
    holding = {"symbol": "TCB", "shares": 100, "cost": 21_855, "price": 21_400, "profit": -0.02, "weight": None,
               "plan": "hold", "screen": "s", "levels": "", "brokers": "", "prior": "", "recalled": "", "news": []}
    assert "Earlier analyses" not in daily._holding_block(holding)


@pytest.mark.unit
def test_the_evening_looks_at_the_list_for_the_basket_and_the_holdings_and_records_it(tmp_path):
    from tradingagents import research

    config = {"results_dir": str(tmp_path)}
    asked = []

    def reports(_config, symbols):
        asked.append(symbols)
        return research.Scan(read=[{"file": "a.pdf", "title": "HPG Q3", "symbols": ["HPG"]}], seen=2)

    result = _evening(config, "2026-10-30", reports=reports)
    assert asked[0] == sorted(r["symbol"] for r in ROWS)
    assert daily.read_day(config, "VN30", "2026-10-30")["evening"]["reports"]["seen"] == 2
    assert "HPG Q3" in str(daily.evening_parts(result))


@pytest.mark.unit
def test_a_failed_look_at_the_list_does_not_stop_the_evening(tmp_path):
    config = {"results_dir": str(tmp_path)}

    def reports(_config, _symbols):
        raise RuntimeError("no network")

    result = _evening(config, "2026-10-30", reports=reports)
    assert result.reports.problem == "no network"
    assert daily.read_day(config, "VN30", "2026-10-30")["evening"]["breadth"]
    assert _evening(config, "2026-11-02").reports is None                               # off unless asked

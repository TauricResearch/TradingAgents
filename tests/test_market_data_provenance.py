import pytest
from langchain_core.messages import AIMessage, ToolMessage

from tradingagents.agents.tools import get_etf_info, get_mutual_fund_info
from tradingagents.dataflows import provenance
from tradingagents.dataflows.vendors import etf_vendor
from tradingagents.graph.analyst_execution import AnalystNodeSpec
from tradingagents.graph.setup import _analyst_graph
from tradingagents.reporting import write_report_tree


@pytest.mark.parametrize(
    ("value", "day", "status"),
    [
        (0, "07-12-2026", "available"),
        (25, "26-Nov-2026 15:30:00", "stale"),
        (25, "08-12-2026", "unverified"),
        (25, None, "available"),
        (None, None, "missing"),
    ],
)
def test_market_observation_availability(monkeypatch, value, day, status):
    monkeypatch.setattr(provenance, "get_current_date", lambda: "2026-12-07")
    entry = provenance.observation("Provider", value, day, check_age=True)
    assert entry["status"] == status
    if day is None:
        assert entry["observed_on"] is None
    if status == "stale":
        assert entry["observed_on"] == "2026-11-26"


@pytest.mark.parametrize(
    ("tool", "argument", "vendor"),
    [
        (get_mutual_fund_info, "scheme", "amfi_mf.get_mutual_fund_details"),
        (get_etf_info, "ticker", "etf_vendor.get_etf_details"),
    ],
)
def test_live_only_tool_withholds_data_from_historical_runs(monkeypatch, tool, argument, vendor):
    def should_not_fetch(*args):
        pytest.fail("Historical run called a live-only vendor")

    monkeypatch.setattr(f"tradingagents.dataflows.vendors.{vendor}", should_not_fetch)
    message, observations = tool.func(**{argument: "TEST", "trade_date": "2020-01-01"})
    assert "withheld for 2020-01-01" in message
    assert observations == []


def test_etf_tool_evidence_reaches_saved_research_report(monkeypatch, tmp_path):
    price = provenance.observation("Yahoo Finance (TEST.NS)", 25, "2026-11-26")
    nav = provenance.observation("NSE India ETF directory", None)
    monkeypatch.setattr(
        etf_vendor,
        "get_etf_details",
        lambda ticker: {"current_price": 25, "provenance": {"current_price": price, "nav": nav}},
    )
    monkeypatch.setattr(etf_vendor, "format_etf_report", lambda details: "ETF market data")

    def agent(state):
        if any(isinstance(message, ToolMessage) for message in state["messages"]):
            return {
                "messages": [AIMessage("Report without source details")],
                "market_report": "Hold",
            }
        return {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{"name": "get_etf_info", "args": {}, "id": "etf-call"}],
                )
            ]
        }

    spec = AnalystNodeSpec("market", "Market Analyst", "market_report", (get_etf_info,))
    state = _analyst_graph(spec, agent, 2).invoke(
        {"messages": [], "company_of_interest": "TEST", "trade_date": ""}
    )
    markdown = write_report_tree(state, "TEST", tmp_path).read_text(encoding="utf-8")
    html = (tmp_path / "complete_report.html").read_text(encoding="utf-8")
    assert "25 INR — Yahoo Finance (TEST.NS) · 2026-11-26 · available" in markdown
    assert "NSE India ETF directory · observation date unavailable · missing" in markdown
    assert "Market Data Sources and Availability" in html

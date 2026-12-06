from datetime import datetime
from types import SimpleNamespace

import pytest

from tradingagents.analysis import portfolio_analyzer
from tradingagents.dataflows.vendors import indian_equities as vendor
from tradingagents.dataflows.vendors.yahoo import market, snapshot


def run_mcp_stub(coroutine):
    # Windows asyncio opens a socket pair even when a mocked coroutine never suspends.
    with pytest.raises(StopIteration) as finished:
        coroutine.send(None)
    return finished.value.value


class MarketClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 7, 12, tzinfo=tz)


def test_nse_history_reaches_stock_tool_and_verified_snapshot(monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_NSE_MCP_ENABLED", "1")
    calls = []

    async def mcp(url, tool, arguments):
        calls.append((tool, arguments))
        rows = [
            {
                "symbol": "RELIANCE",
                "date": day,
                "open": 100,
                "high": 102,
                "low": 99,
                "close": 101,
                "volume": 20,
            }
            for day in ("2026-12-02", "2026-12-03", "2026-12-04")
        ]
        return {"symbol": "RELIANCE", "data": rows}

    monkeypatch.setattr(vendor, "_mcp_call", mcp)

    monkeypatch.setattr(vendor.asyncio, "run", run_mcp_stub)
    text = market.get_YFin_data_online("RELIANCE.NS", "2026-12-02", "2026-12-03")
    assert "NSE Bhavcopy MCP (unadjusted)" in text
    assert "2026-12-04" not in text
    report = snapshot.build_verified_market_snapshot("RELIANCE.NS", "2026-12-03")
    assert "NSE Bhavcopy MCP (unadjusted)" in report
    assert "Latest trading row used: 2026-12-03" in report
    assert all(arguments["symbol"] == "RELIANCE" for _, arguments in calls)


def test_bse_fallback_preserves_listing_and_ignores_screener_quote(monkeypatch):
    monkeypatch.setattr(vendor, "datetime", MarketClock)
    monkeypatch.setenv("TRADINGAGENTS_BSE_DATA_URL", "https://bse.test")
    monkeypatch.setenv("TRADINGAGENTS_NSE_MCP_ENABLED", "1")
    monkeypatch.setattr(
        vendor,
        "_bse_call",
        lambda *args, **kwargs: {
            "symbol": "500325",
            "exchange": "BSE",
            "price": 200,
            "observed_at": "2026-12-06T12:00:00+05:30",
        },
    )
    calls = []

    def yahoo(symbol):
        calls.append(symbol)
        time = MarketClock(2026, 12, 7, 11, 55, tzinfo=vendor.INDIA_TZ).timestamp()
        return SimpleNamespace(
            info={"symbol": symbol, "currentPrice": 225, "regularMarketTime": time}
        )

    monkeypatch.setattr(vendor.yf, "Ticker", yahoo)
    monkeypatch.setattr(
        portfolio_analyzer, "get_fundamentals_dict", lambda ticker: {"current_price": 999}
    )
    monkeypatch.setattr(portfolio_analyzer, "fetch_indian_news", lambda *args, **kwargs: [])
    holding = portfolio_analyzer.PortfolioAnalyzer().analyze_holding(
        {"ticker": "500325.BO", "quantity": 2, "buy_price": 180}
    )
    assert calls == ["500325.BO"]
    assert holding.ticker == "500325.BO"
    assert holding.current_price == 225
    assert holding.quote["fallback"]
    assert holding.quote["exchange"] == "BSE"


def test_missing_quote_does_not_return_zero(monkeypatch):
    monkeypatch.delenv("TRADINGAGENTS_BSE_DATA_URL", raising=False)
    monkeypatch.setattr(vendor.yf, "Ticker", lambda symbol: SimpleNamespace(info={}))
    result = vendor.equity_quote("500325.BO")
    assert result["price"] is None
    assert result["symbol"] == "500325.BO"
    assert result["status"] == "missing"


def test_bse_history_uses_configured_feed(monkeypatch):
    monkeypatch.setenv("TRADINGAGENTS_BSE_DATA_URL", "https://bse.test")
    monkeypatch.setenv("TRADINGAGENTS_BSE_DATA_TOKEN", "fixture-only")

    def get(url, *, params, headers, timeout):
        assert url == "https://bse.test/history"
        assert params == {"symbol": "500325", "start": "2026-12-01", "end": "2026-12-03"}
        assert headers["Authorization"] == "Bearer fixture-only"
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "symbol": "500325",
                "exchange": "BSE",
                "price_basis": "unadjusted",
                "data": [
                    {
                        "date": "2026-12-03",
                        "open": 200,
                        "high": 230,
                        "low": 185,
                        "close": 225,
                        "volume": 100,
                    }
                ],
            },
        )

    monkeypatch.setattr(vendor.requests, "get", get)
    result = market.get_YFin_data_online("500325.BO", "2026-12-01", "2026-12-03")
    assert "Configured BSE feed (unadjusted)" in result
    assert "2026-12-03,200,230,185,225,100" in result


@pytest.mark.parametrize("symbol", ["500325.BO", "RELIANCE.BO"])
def test_local_bse_mcp_accepts_matching_timestamped_quotes(monkeypatch, symbol):
    endpoint = "http://127.0.0.1:3000/mcp"
    monkeypatch.setenv("TRADINGAGENTS_BSE_MCP_QUOTE_URL", endpoint)
    monkeypatch.delenv("TRADINGAGENTS_BSE_DATA_URL", raising=False)
    monkeypatch.setattr(vendor, "datetime", MarketClock)
    monkeypatch.setattr(vendor.asyncio, "run", run_mcp_stub)
    calls = []

    async def call(url, tool, arguments):
        assert url == endpoint
        calls.append((tool, arguments))
        if tool == "bse_get_scrip_code":
            return 500325
        return {
            "scripcode": "500325",
            "symbol": "reliance",
            "LTP": 123,
            "as_on": "07 Dec 26 | 11:57",
        }

    monkeypatch.setattr(vendor, "_mcp_call", call)
    quote = vendor.equity_quote(symbol)
    assert quote["source"] == "BSE website via local MCP"
    assert quote["symbol"] == symbol
    assert quote["price"] == 123
    assert quote["observed_at"] == "2026-12-07T11:57:00+05:30"
    assert calls[-1] == ("bse_quote", {"scripcode": "500325"})
    if symbol == "RELIANCE.BO":
        assert calls[0] == ("bse_get_scrip_code", {"scripname": "RELIANCE"})


@pytest.mark.parametrize(
    ("code", "as_on"),
    [("500325", None), ("500325", "07 Dec 26 | 10:55"), ("532540", "07 Dec 26 | 11:57")],
)
def test_local_bse_mcp_rejects_unsafe_quotes_and_keeps_venue(monkeypatch, code, as_on):
    monkeypatch.setenv("TRADINGAGENTS_BSE_MCP_QUOTE_URL", "http://127.0.0.1:3000/mcp")
    monkeypatch.delenv("TRADINGAGENTS_BSE_DATA_URL", raising=False)
    monkeypatch.setattr(vendor, "datetime", MarketClock)
    monkeypatch.setattr(vendor.asyncio, "run", run_mcp_stub)

    async def call(*args):
        return {"scripcode": code, "symbol": "reliance", "LTP": 123, "as_on": as_on}

    def yahoo(symbol):
        assert symbol == "500325.BO"
        stamp = MarketClock(2026, 12, 7, 11, 58, tzinfo=vendor.INDIA_TZ).timestamp()
        return SimpleNamespace(
            info={"symbol": symbol, "currentPrice": 234, "regularMarketTime": stamp}
        )

    monkeypatch.setattr(vendor, "_mcp_call", call)
    monkeypatch.setattr(vendor.yf, "Ticker", yahoo)
    quote = vendor.equity_quote("500325.BO")
    assert quote["source"] == "Yahoo Finance"
    assert quote["price"] == 234
    assert quote["fallback"]

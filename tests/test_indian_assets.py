"""Tests for Indian asset support across the 12-agent workflow.

Covers:
- Indian stocks (NSE/BSE, Screener.in fundamentals, Google News India)
- Indian Mutual Funds (AMFI scheme details, CAGR returns, NAV-as-OHLCV, technical indicators on NAV)
- Indian ETFs (benchmark mapping, .NS normalization, secondary market metrics)
- Asset classification & symbol resolution
- Subreddit routing for Indian financial communities
"""

from unittest.mock import MagicMock, patch

import pandas as pd

from cli.models import AssetType
from cli.prompts import detect_asset_type
from tradingagents.agents.context import build_instrument_context
from tradingagents.dataflows.symbols import normalize_symbol
from tradingagents.dataflows.vendors.amfi_mf import (
    get_mf_terms_and_load,
    get_mutual_fund_details,
    get_mutual_fund_nav_df,
)
from tradingagents.dataflows.vendors.etf_vendor import (
    find_dynamic_etf_peers,
    get_etf_cluster,
    get_etf_details,
    get_etf_ter_and_load,
)
from tradingagents.dataflows.vendors.reddit import _clean_search_ticker, subreddits_for


class TestIndianAssetTypeClassification:
    def test_stock_detection(self):
        assert detect_asset_type("RELIANCE.NS") == AssetType.STOCK
        assert detect_asset_type("TCS.BO") == AssetType.STOCK
        assert detect_asset_type("INFY") == AssetType.STOCK

    def test_mutual_fund_detection(self):
        assert detect_asset_type("122639") == AssetType.MUTUAL_FUND
        assert detect_asset_type("Parag Parikh Flexi Cap Fund") == AssetType.MUTUAL_FUND
        assert detect_asset_type("SBI Small Cap Fund Direct Growth") == AssetType.MUTUAL_FUND

    def test_etf_detection(self):
        assert detect_asset_type("NIFTYBEES") == AssetType.ETF
        assert detect_asset_type("BANKBEES.NS") == AssetType.ETF
        assert detect_asset_type("GOLDBEES") == AssetType.ETF
        assert detect_asset_type("MON100") == AssetType.ETF

    def test_crypto_detection(self):
        assert detect_asset_type("BTC-USD") == AssetType.CRYPTO
        assert detect_asset_type("ETH-USDT") == AssetType.CRYPTO


class TestIndianSymbolNormalization:
    def test_etf_suffix_added(self):
        assert normalize_symbol("NIFTYBEES") == "NIFTYBEES.NS"
        assert normalize_symbol("GOLDBEES") == "GOLDBEES.NS"
        assert normalize_symbol("MON100") == "MON100.NS"
        assert normalize_symbol("NIFTYBEES.NS") == "NIFTYBEES.NS"

    def test_mf_code_preserved(self):
        assert normalize_symbol("122639") == "122639"


class TestIndianSubredditRouting:
    def test_routes_to_indian_subreddits(self):
        expected = ("IndianStreetBets", "IndiaInvestments", "IndianStockMarket")
        assert subreddits_for("RELIANCE.NS") == expected
        assert subreddits_for("TCS.BO") == expected
        assert subreddits_for("122639") == expected
        assert subreddits_for("NIFTYBEES") == expected

    def test_cleans_ticker_for_reddit_query(self):
        assert _clean_search_ticker("RELIANCE.NS") == "RELIANCE"
        assert _clean_search_ticker("TCS.BO") == "TCS"
        assert _clean_search_ticker("BTC-USD") == "BTC"


class TestAmfiMutualFundDataflow:
    SAMPLE_MF_RESPONSE = {
        "meta": {
            "scheme_name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth",
            "scheme_code": 122639,
            "fund_house": "PPFAS Mutual Fund",
            "scheme_category": "Equity Scheme - Flexi Cap Fund",
            "scheme_type": "Open Ended Schemes",
            "isin_growth": "INF879O01027",
        },
        "data": [
            {"date": "27-10-2026", "nav": "89.2762"},
            {"date": "26-10-2026", "nav": "89.3000"},
            {"date": "23-10-2026", "nav": "88.9695"},
            {"date": "22-10-2026", "nav": "89.4088"},
            {"date": "21-10-2026", "nav": "89.9443"},
        ],
    }

    @patch("tradingagents.dataflows.vendors.amfi_mf.requests.get")
    def test_amfi_nav_df_structure(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = self.SAMPLE_MF_RESPONSE
        mock_get.return_value = mock_resp

        df = get_mutual_fund_nav_df("122639", as_of_date="2026-10-25")
        assert isinstance(df, pd.DataFrame)
        assert not df.empty
        required_cols = {"Date", "Open", "High", "Low", "Close", "Volume"}
        assert required_cols.issubset(set(df.columns))
        last_row = df.iloc[-1]
        assert last_row["Open"] == last_row["High"] == last_row["Low"] == last_row["Close"]
        assert last_row["Volume"] == 0

    @patch("tradingagents.dataflows.vendors.amfi_mf.requests.get")
    def test_amfi_details_cagr(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = self.SAMPLE_MF_RESPONSE
        mock_get.return_value = mock_resp

        details = get_mutual_fund_details("122639")
        assert details["scheme_code"] == "122639"
        assert "Parag Parikh" in details["scheme_name"]
        assert details["latest_nav"] == 89.2762
        assert "returns_cagr" in details
        assert details["fund_house"] == "PPFAS Mutual Fund"
        assert details["category"] == "Equity Scheme - Flexi Cap Fund"
        assert details["scheme_type"] == "Open Ended Schemes"
        assert details["isin_growth"] == "INF879O01027"
        assert details["plan_type"] == "Direct Plan"
        assert details["expense_ratio"] is None
        assert details["exit_load"] is None
        assert "Years" in details["track_record_years"]
        assert details["history_bars_available"] == 5
        assert len(details["nav_series"]) == 5
        assert details["nav_series"][0]["date"] == "21-10-2026"
        assert details["nav_series"][-1]["date"] == "27-10-2026"
        assert details["provenance"]["latest_nav"]["source"].endswith("/122639")
        assert details["provenance"]["latest_nav"]["observed_on"] == "2026-10-27"
        assert details["provenance"]["return_5Y"]["status"] == "missing"

    def test_mf_terms_and_load_variations(self):
        direct_eq = get_mf_terms_and_load("Equity Scheme - Flexi Cap", "Parag Parikh Direct Growth", 2500)
        assert direct_eq["plan_type"] == "Direct Plan"
        assert direct_eq["expense_ratio"] is None
        assert "10.0 Years" in direct_eq["track_record_years"]

        reg_eq = get_mf_terms_and_load("Equity Scheme - Small Cap", "SBI Small Cap Regular Growth", 1250)
        assert reg_eq["plan_type"] == "Regular Plan"
        assert reg_eq["expense_ratio"] is None

        liquid = get_mf_terms_and_load("Debt Scheme - Liquid Fund", "HDFC Liquid Fund Direct Plan", 500)
        assert liquid["exit_load"] is None


class TestEtfDetails:
    @patch("tradingagents.dataflows.vendors.etf_vendor.fetch_nse_etf_directory")
    @patch("tradingagents.dataflows.vendors.etf_vendor.yf.Ticker")
    def test_etf_lookup(self, mock_ticker, mock_fetch):
        mock_fetch.return_value = [
            {"symbol": "NIFTYBEES", "assets": "Nifty 50", "ltP": 252.40, "nav": 251.00, "trdVal": 140000000, "per": 0.5}
        ]
        mock_inst = MagicMock()
        mock_inst.info = {
            "longName": "Nippon India ETF Nifty 50 BeES",
            "regularMarketPrice": 252.40,
            "fiftyTwoWeekHigh": 265.00,
            "fiftyTwoWeekLow": 210.00,
            "volume": 1200000,
            "averageVolume": 1500000,
        }
        mock_ticker.return_value = mock_inst

        details = get_etf_details("NIFTYBEES")
        assert details["ticker"] == "NIFTYBEES"
        assert details["canonical_symbol"] == "NIFTYBEES.NS"
        assert details["current_price"] == 252.40
        assert details["nav"] == 251.00
        assert details["price_to_nav_ratio"] == round(252.40 / 251.00, 4)
        assert details["nav_premium_discount_pct"] == round(((252.40 - 251.00) / 251.00) * 100.0, 2)
        assert "+0.56% Premium" in details["nav_status"]
        assert details["expense_ratio"] is None
        assert details["exit_load"] is None
        assert "Nifty 50" in details["underlying_benchmark"]
        assert details["provenance"]["current_price"] == {
            "source": "Yahoo Finance (NIFTYBEES.NS)",
            "observed_on": None,
            "status": "available",
        }
        assert details["provenance"]["nav"]["source"] == "NSE India ETF directory"

        mock_fetch.return_value = [{"symbol": "NIFTYBEES", "nav": 0}]
        mock_inst.info = {"longName": "Nippon India ETF Nifty 50 BeES"}
        unavailable = get_etf_details("NIFTYBEES")
        assert unavailable["current_price"] is None
        assert unavailable["nav"] is None
        assert unavailable["price_to_nav_ratio"] is None
        assert unavailable["provenance"]["current_price"]["status"] == "missing"
        assert unavailable["provenance"]["nav"]["status"] == "missing"


class TestDynamicEtfPeers:
    def test_get_etf_cluster_keywords(self):
        assert get_etf_cluster("GOLDBEES", "Gold") == "gold"
        assert get_etf_cluster("SILVERBEES", "Domestic price of Silver") == "silver"
        assert get_etf_cluster("NIFTYBEES", "Nifty 50 Index") == "nifty_50"
        assert get_etf_cluster("BANKBEES", "Nifty Bank Index") == "banking"
        assert get_etf_cluster("ITBEES", "Nifty IT TRI") == "it"
        assert get_etf_cluster("AUTOBEES", "Nifty Auto TRI") == "auto"
        assert get_etf_cluster("MON100", "Nasdaq 100") == "international"
        assert get_etf_cluster("CPSEETF", "CPSE Index") == "psu_cpse"
        # Precedence verification: liquid and smallcap with 'nifty' in name do NOT get lumped into nifty_50
        assert get_etf_cluster("LIQUIDCASE", "Zerodha Nifty 1D Rate Liquid ETF") == "debt_liquid"
        assert get_etf_cluster("LIQUID1", "Kotak Nifty 1D Rate Liquid ETF") == "debt_liquid"
        assert get_etf_cluster("HDFCSML250", "HDFC NIFTY Smallcap 250 ETF") == "smallcap"
        assert get_etf_cluster("MID150BEES", "Nifty Midcap 150") == "midcap"
        assert get_etf_cluster("JUNIORBEES", "Nifty Next 50") == "nifty_next_50"

    def test_get_etf_ter_and_load(self):
        nifty = get_etf_ter_and_load("nifty_50", "NIFTYBEES")
        assert nifty["expense_ratio"] is None
        assert nifty["exit_load"] is None

        gold = get_etf_ter_and_load("gold", "GOLDBEES")
        assert gold["expense_ratio"] is None
        assert gold["exit_load"] is None

        fallback = get_etf_ter_and_load("debt_liquid", "UNKNOWN_LIQUID")
        assert fallback["expense_ratio"] is None

    @patch("tradingagents.dataflows.vendors.etf_vendor.fetch_nse_etf_directory")
    def test_find_dynamic_etf_peers_ranks_by_live_turnover(self, mock_fetch):
        # Simulated live outer feed from NSE
        mock_fetch.return_value = [
            {"symbol": "GOLDBEES", "assets": "Gold", "trdVal": 200000000, "ltP": 115.2, "nav": 116.5, "per": -0.5},
            {"symbol": "LOWVOLGOLD", "assets": "Gold", "trdVal": 5000000, "ltP": 110.0, "nav": 110.0, "per": -0.8},
            {"symbol": "HIGHVOLGOLD", "assets": "Gold", "trdVal": 600000000, "ltP": 118.0, "nav": 117.0, "per": -0.4},
            {"symbol": "MEDVOLGOLD", "assets": "Gold", "trdVal": 150000000, "ltP": 114.5, "nav": 115.0, "per": -0.6},
            {"symbol": "SILVERBEES", "assets": "Silver", "trdVal": 900000000, "ltP": 170.0, "nav": 175.0, "per": -2.0},
        ]

        peers = find_dynamic_etf_peers("GOLDBEES", limit=3)
        assert len(peers) == 3
        # Excludes self (GOLDBEES) and different cluster (SILVERBEES)
        # Ranks strictly by turnover descending: HIGHVOLGOLD (60 Cr) > MEDVOLGOLD (15 Cr) > LOWVOLGOLD (0.5 Cr)
        assert peers[0]["ticker"] == "HIGHVOLGOLD"
        assert peers[0]["turnover_cr"] == 60.0
        assert peers[0]["nav"] == 117.0
        assert peers[0]["price_to_nav_ratio"] == round(118.0 / 117.0, 4)
        assert peers[0]["expense_ratio"] is None
        assert peers[0]["exit_load"] is None
        assert peers[1]["ticker"] == "MEDVOLGOLD"
        assert peers[1]["turnover_cr"] == 15.0
        assert peers[2]["ticker"] == "LOWVOLGOLD"
        assert peers[2]["turnover_cr"] == 0.5

    @patch("tradingagents.dataflows.vendors.etf_vendor.fetch_nse_etf_directory")
    def test_find_dynamic_etf_peers_empty_fallback(self, mock_fetch):
        mock_fetch.return_value = []
        peers = find_dynamic_etf_peers("UNKNOWN_ETF")
        assert peers == []


class TestInstrumentIdentityAndContext:
    def test_mf_instrument_context(self):
        identity = {
            "company_name": "Parag Parikh Flexi Cap Fund",
            "sector": "Equity Scheme - Flexi Cap Fund",
            "industry": "PPFAS Mutual Fund",
            "quote_type": "MUTUAL_FUND",
            "exchange": "AMFI India",
        }
        ctx = build_instrument_context("122639", "mutual_fund", identity)
        assert "Indian mutual fund scheme" in ctx
        assert "AMFI/SEBI regulated" in ctx
        assert "daily NAV" in ctx
        assert "get_mutual_fund_info" in ctx

    def test_etf_instrument_context(self):
        identity = {
            "company_name": "Nippon India ETF Nifty 50 BeES",
            "sector": "Large Cap Equity",
            "industry": "Nifty 50 Index",
            "quote_type": "ETF",
            "exchange": "NSE India",
        }
        ctx = build_instrument_context("NIFTYBEES", "etf", identity)
        assert "Indian exchange traded fund (ETF)" in ctx
        assert "get_etf_info" in ctx


class TestTurnToolCallExtraction:
    def test_extract_direct_json_tool_call(self):
        from tradingagents.agents.analysts.turn import _extract_text_tool_calls

        class DummyTool:
            name = "get_fundamentals"

        raw = '{"name": "get_fundamentals", "arguments": {"curr_date": "2026-10-28"}}'
        calls = _extract_text_tool_calls(raw, [DummyTool])
        assert len(calls) == 1
        assert calls[0]["name"] == "get_fundamentals"
        assert calls[0]["args"]["curr_date"] == "2026-10-28"

    def test_extract_markdown_fence_tool_call(self):
        from tradingagents.agents.analysts.turn import _extract_text_tool_calls

        class DummyTool:
            name = "get_stock_data"

        raw = '```json\n{"name": "get_stock_data", "arguments": {"start_date": "2026-07-01", "end_date": "2026-10-28"}}\n```'
        calls = _extract_text_tool_calls(raw, [DummyTool])
        assert len(calls) == 1
        assert calls[0]["name"] == "get_stock_data"
        assert calls[0]["args"]["start_date"] == "2026-07-01"

    def test_ignore_plain_prose_report(self):
        from tradingagents.agents.analysts.turn import _extract_text_tool_calls

        class DummyTool:
            name = "get_fundamentals"

        prose = (
            "### Company Fundamentals\nVedanta Power has demonstrated consistent growth in EBITDA."
        )
        calls = _extract_text_tool_calls(prose, [DummyTool])
        assert len(calls) == 0


class TestScreenerSignatures:
    def test_statement_functions_accept_freq_arg(self):
        from tradingagents.dataflows.vendors.screener_in import fundamentals

        with patch.object(fundamentals, "get_fundamentals_dict", return_value={"ticker": "TEST"}):
            bs = fundamentals.get_balance_sheet("TEST", "annual", "2026-10-28")
            cf = fundamentals.get_cashflow("TEST", "quarterly", "2026-10-28")
            inc = fundamentals.get_income_statement("TEST", "annual", "2026-10-28")

            assert "Balance Sheet Summary (annual)" in bs
            assert "Cash Flow Summary (quarterly)" in cf
            assert "Income Statement Summary (annual)" in inc

    def test_screener_soup_high_low_and_empty_handling(self):
        from bs4 import BeautifulSoup

        from tradingagents.dataflows.vendors.screener_in.fundamentals import _parse_screener_soup

        html = """
        <h1>Vedanta Power Ltd</h1>
        <ul id="top-ratios">
            <li><span class="name">High / Low</span><span class="nowrap value">₹ <span class="number">52.5</span> / <span class="number">27.5</span></span></li>
            <li><span class="name">Book Value</span><span class="nowrap value">₹ <span class="number"></span></span></li>
            <li><span class="name">ROCE</span><span class="nowrap value"><span class="number">7.03</span>%</span></li>
        </ul>
        """
        soup = BeautifulSoup(html, "html.parser")
        parsed = _parse_screener_soup(soup)

        assert parsed.get("company_name") == "Vedanta Power Ltd"
        assert parsed.get("high___low") == "52.5 / 27.5"
        assert "book_value" not in parsed  # Empty string not saved as blank
        assert parsed.get("roce") == 7.03

    def test_screener_get_fundamentals_formats_cleanly(self):
        from tradingagents.dataflows.vendors.screener_in import fundamentals

        mock_data = {
            "ticker": "VEDPOWER",
            "company_name": "Vedanta Power Ltd",
            "current_price": 33.1,
            "high___low": "52.5 / 27.5",
            "book_value": 22.1,
            "roce": 7.03,
            "roe": 22.0,
            "stock_p_e": 35.5,
        }
        with patch.object(fundamentals, "get_fundamentals_dict", return_value=mock_data):
            res = fundamentals.get_fundamentals("VEDPOWER")
            assert "High / Low: 52.5 / 27.5" in res
            assert "Book Value (INR): 22.1" in res
            assert "ROCE (%): 7.03" in res
            assert "ROE (%): 22.0" in res
            # Missing metrics should cleanly output N/A, never trailing whitespace
            assert "Sector: N/A" in res
            assert "Book Value (INR): \n" not in res

    def test_news_falls_back_to_indian_news_when_yahoo_fails(self):
        import tradingagents.dataflows.router as router
        from tradingagents.dataflows.errors import VendorUnavailableError

        def mock_yf(*args, **kwargs):
            raise VendorUnavailableError("No news")

        def mock_indian(*args, **kwargs):
            return "## Indian Financial News for VEDPOWER:\n### Earnings Beat"

        with patch.dict(router.VENDOR_METHODS["get_news"], {"yfinance": mock_yf, "indian_news": mock_indian}):
            out = router.route_to_vendor("get_news", "VEDPOWER", "2026-10-24", "2026-10-31")
            assert "Indian Financial News for VEDPOWER" in out
            assert "Earnings Beat" in out

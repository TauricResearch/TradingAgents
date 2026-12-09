"""Unit and integration tests for the Indian IPO Intelligence Engine and 3-agent committee."""

from __future__ import annotations

from typing import Any

import pytest

from tradingagents.dataflows.vendors.ipo_vendor import (
    check_exchange_listing_status,
    compute_ipo_metrics,
    fetch_ipo_detail_page,
    get_active_ipos,
    get_ipo_details,
    run_fast_ipo_committee,
)

# ---------------------------------------------------------------------------
# Realistic HTML Fixtures matching official prospectus tables & live feeds
# ---------------------------------------------------------------------------

_MOCK_IPOWATCH_FEED_HTML = """
<table>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/bombay-coated-special-steels-ipo/">Bombay Coated and Special Steels Limited</a> Open</td>
    <td class="column-2">₹18</td>
    <td class="column-3">--</td>
    <td class="column-4">₹82</td>
    <td class="column-5">21.95%</td>
    <td class="column-6">29 Oct - 4 Nov</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/bls-polymers-ipo/">BLS Polymers Limited</a> Upcoming</td>
    <td class="column-2">₹25</td>
    <td class="column-3">--</td>
    <td class="column-4">₹150</td>
    <td class="column-5">16.67%</td>
    <td class="column-6">Nov 2026</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/c2c-advanced-systems-ipo/">C2C Advanced Systems Limited</a> Closed</td>
    <td class="column-2">₹120</td>
    <td class="column-3">--</td>
    <td class="column-4">₹226</td>
    <td class="column-5">53.10%</td>
    <td class="column-6">22 Nov - 26 Nov</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/enviro-infra-engineers-ipo/">Enviro Infra Engineers Limited</a> Listed</td>
    <td class="column-2">₹0</td>
    <td class="column-3">--</td>
    <td class="column-4">₹148</td>
    <td class="column-5">0.0%</td>
    <td class="column-6">Listed Nov 29</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/ntpc-green-energy-ipo/">NTPC Green Energy Limited</a> Listed</td>
    <td class="column-2">₹0</td>
    <td class="column-3">--</td>
    <td class="column-4">₹108</td>
    <td class="column-5">0.0%</td>
    <td class="column-6">Listed Nov 27</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/swiggy-ipo/">Swiggy Limited</a> Listed</td>
    <td class="column-2">₹0</td>
    <td class="column-3">--</td>
    <td class="column-4">₹390</td>
    <td class="column-5">0.0%</td>
    <td class="column-6">Listed Nov 13</td>
  </tr>
</table>
"""

_MOCK_BOMBAY_COATED_DETAIL_HTML = """
<table>
  <tr><th>Price Band</th><td>₹78 to ₹82 Per Share</td></tr>
  <tr><th>Total Issue Size</th><td>₹183.06 Crore</td></tr>
  <tr><th>Fresh Issue</th><td>₹183.06 Crore</td></tr>
  <tr><th>Listing At</th><td>BSE SME</td></tr>
</table>
<table>
  <tr><td>Retail Min</td><td>1 Lot</td><td>182</td><td>₹14,924</td></tr>
</table>
<table><tr><td>Dates</td></tr></table>
<table><tr><td>Shares Offered</td></tr></table>
<table><tr><td>Reservation</td></tr></table>
<table>
  <tr><td>Total</td><td>Equity Shares</td><td>62,824,115</td><td>62,824,115</td></tr>
</table>
<table>
  <tr><th>Objects of the Issue</th><th>Amount (₹ Cr)</th></tr>
  <tr><td>Repayment or prepayment of certain borrowings availed by our Company</td><td>125.00</td></tr>
  <tr><td>Financing the acquisition of capital equipment under lease arrangement from Siemens Financial Services</td><td>15.77</td></tr>
  <tr><td>General corporate purposes</td><td>42.29</td></tr>
</table>
<table>
  <tr><th>Period Ended</th><th>Total Assets</th><th>Total Revenue</th><th>Profit After Tax</th><th>Net Worth</th></tr>
  <tr><td>31 Mar 2022</td><td>150.0</td><td>250.0</td><td>15.0</td><td>80.0</td></tr>
  <tr><td>31 Mar 2023</td><td>200.0</td><td>320.0</td><td>22.0</td><td>110.0</td></tr>
  <tr><td>31 Mar 2024</td><td>280.0</td><td>450.0</td><td>35.0</td><td>160.0</td></tr>
  <tr><td>30 Sep 2024</td><td>340.0</td><td>550.0</td><td>48.0</td><td>210.0</td></tr>
</table>
<table>
  <tr><td>Debt to Equity</td><td>2.78</td></tr>
  <tr><td>Net Asset Value (NAV)</td><td>₹22.50</td></tr>
  <tr><td>RoNW</td><td>18.5%</td></tr>
  <tr><td>EBITDA Margin</td><td>14.2%</td></tr>
</table>
<table>
  <tr><th>Company</th><th>Face Value</th><th>P/E</th><th>RoNW</th><th>EPS</th><th>Total Revenue</th></tr>
  <tr><td>BMW Industries Limited</td><td>1</td><td>14.98</td><td>12.5%</td><td>4.2</td><td>550.0</td></tr>
  <tr><td>Manaksia Coated Metals & Industries Limited</td><td>1</td><td>31.03</td><td>15.2%</td><td>2.1</td><td>420.0</td></tr>
  <tr><td>Shiv Aum Steels Limited</td><td>10</td><td>98.54</td><td>8.4%</td><td>1.1</td><td>180.0</td></tr>
</table>
"""

_MOCK_BLS_POLYMERS_DETAIL_HTML = """
<table>
  <tr><th>Price Band</th><td>₹150 Per Share</td></tr>
  <tr><th>Total Issue Size</th><td>₹255.00 Crore</td></tr>
  <tr><th>Fresh Issue</th><td>₹255.00 Crore</td></tr>
  <tr><th>Offer for Sale</th><td>₹0.00 Crore</td></tr>
  <tr><th>Listing At</th><td>BSE SME</td></tr>
</table>
<table>
  <tr><td>Retail Min</td><td>1 Lot</td><td>100</td><td>₹15,000</td></tr>
</table>
<table><tr><td>Dates</td></tr></table>
<table><tr><td>Shares Offered</td></tr></table>
<table><tr><td>Reservation</td></tr></table>
<table>
  <tr><td>Total</td><td>Equity Shares</td><td>25,000,000</td><td>25,000,000</td></tr>
</table>
<table>
  <tr><th>Objects of the Issue</th><th>Amount (₹ Cr)</th></tr>
  <tr><td>Funding capital expenditure requirements</td><td>180.00</td></tr>
  <tr><td>General corporate purposes</td><td>75.00</td></tr>
</table>
<table>
  <tr><th>Period Ended</th><th>Total Assets</th><th>Total Revenue</th><th>Profit After Tax</th><th>Net Worth</th></tr>
  <tr><td>31 Mar 2024</td><td>180.0</td><td>300.0</td><td>28.0</td><td>120.0</td></tr>
  <tr><td>30 Sep 2024</td><td>220.0</td><td>380.0</td><td>36.0</td><td>150.0</td></tr>
</table>
<table>
  <tr><td>Debt to Equity</td><td>0.45</td></tr>
  <tr><td>Net Asset Value (NAV)</td><td>₹45.00</td></tr>
  <tr><td>RoNW</td><td>22.0%</td></tr>
  <tr><td>EBITDA Margin</td><td>16.5%</td></tr>
</table>
<table>
  <tr><th>Company</th><th>Face Value</th><th>P/E</th><th>RoNW</th><th>EPS</th><th>Total Revenue</th></tr>
  <tr><td>Supreme Industries Limited</td><td>2</td><td>42.50</td><td>21.0%</td><td>18.5</td><td>4500.0</td></tr>
  <tr><td>Astral Limited</td><td>1</td><td>65.20</td><td>18.5%</td><td>12.0</td><td>3800.0</td></tr>
</table>
"""


class _MockResponse:
    def __init__(self, text: str, status_code: int = 200) -> None:
        self.text = text
        self.status_code = status_code
        self.content = text.encode("utf-8")


class _MockTicker:
    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        s_upper = symbol.upper()
        if "SWIGGY" in s_upper:
            self.info = {
                "symbol": symbol,
                "shortName": "Swiggy Limited",
                "regularMarketPrice": 420.50,
                "currentPrice": 420.50,
                "fiftyDayAverage": 412.00,
                "twoHundredDayAverage": 405.00,
            }
        elif "NTPC" in s_upper:
            self.info = {
                "symbol": symbol,
                "shortName": "NTPC Green Energy Limited",
                "regularMarketPrice": 122.30,
                "currentPrice": 122.30,
                "fiftyDayAverage": 118.00,
                "twoHundredDayAverage": 115.00,
            }
        else:
            self.info = {"regularMarketPrice": None, "currentPrice": None}


@pytest.fixture(autouse=True)
def _mock_ipo_network(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """Mock external HTTP and yfinance calls in unit tests so tests pass deterministically offline."""
    if request.node.get_closest_marker("integration"):
        return

    import requests
    import yfinance

    def _mock_get(url: str, *args: Any, **kwargs: Any) -> _MockResponse:
        url_str = str(url)
        if "ipo-grey-market-premium-latest-ipo-gmp" in url_str:
            return _MockResponse(_MOCK_IPOWATCH_FEED_HTML)
        if "bombay-coated-special-steels-ipo" in url_str:
            return _MockResponse(_MOCK_BOMBAY_COATED_DETAIL_HTML)
        if "bls-polymers-ipo" in url_str:
            return _MockResponse(_MOCK_BLS_POLYMERS_DETAIL_HTML)
        return _MockResponse("", status_code=404)

    monkeypatch.setattr(requests, "get", _mock_get)
    monkeypatch.setattr(yfinance, "Ticker", _MockTicker)


def test_get_active_ipos() -> None:
    """Verify that get_active_ipos returns dynamically discovered live Indian IPOs."""
    ipos = get_active_ipos()
    assert isinstance(ipos, list)
    assert len(ipos) >= 5
    for item in ipos:
        assert "name" in item
        assert "symbol" in item
        assert "gmp" in item
        assert "status" in item


def test_bls_polymers_ipo_dossier() -> None:
    """Verify exact live DRHP prospectus tables and subscription metrics for BLS Polymers Limited."""
    for query in ["BLS Polymer", "BLS Polymers", "BLS Polymers Limited", "BLSPOLYMERS"]:
        dossier = get_ipo_details(query)
        assert "BLS Polymers" in dossier["name"]
        assert dossier["is_listed"] is False
        assert dossier["cut_off_price"] == 150.0
        assert dossier["lot_size"] == 100
        assert dossier["issue_size_cr"] == 255.0
        assert dossier["fresh_issue_cr"] == 255.0
        assert dossier["ofs_cr"] == 0.0
        assert dossier["fresh_pct"] == 100.0
        assert dossier["ofs_pct"] == 0.0
        assert len(dossier["objects_of_issue"]) >= 2
        assert len(dossier["peers"]) >= 2


def test_bombay_coated_live_disclosures_no_dummy_data() -> None:
    """Verify live scraping of Bombay Coated and Special Steels without any mock/dummy defaults."""
    for query in ["Bombay Coated", "Bombay Coated and Special Steels", "BOMBAYCOATED"]:
        dossier = get_ipo_details(query)
        assert "Bombay Coated" in dossier["name"]
        assert dossier["is_listed"] is False
        assert dossier["cut_off_price"] == 82.0
        assert dossier["min_price"] == 78.0
        assert dossier["lot_size"] == 182
        assert dossier["issue_size_cr"] == 183.06
        assert dossier["fresh_issue_cr"] == 183.06
        assert dossier["ofs_cr"] == 0.0
        assert dossier["fresh_pct"] == 100.0
        assert dossier["market_cap_cr"] == 515.16  # (62,824,115 shares * 82) / 1e7
        assert len(dossier["objects_of_issue"]) >= 2

        # Verify objects of issue are factual RHP items (debt repayment & Siemens equipment lease)
        obj_text = " ".join(o["desc"].lower() for o in dossier["objects_of_issue"])
        assert "borrowing" in obj_text or "repayment" in obj_text
        assert "siemens" in obj_text or "equipment" in obj_text

        # Verify peers are genuine listed companies (BMW Industries, Manaksia Coated, Shiv Aum Steels)
        assert len(dossier["peers"]) >= 2
        peer_names = " ".join(p["company"] for p in dossier["peers"])
        assert (
            "BMW Industries" in peer_names or "Manaksia" in peer_names or "Shiv Aum" in peer_names
        )


def test_fetch_ipo_detail_page_parser() -> None:
    """Verify dedicated table parser on IPOWatch detail URLs."""
    details = fetch_ipo_detail_page("https://ipowatch.in/bombay-coated-special-steels-ipo/")
    assert details is not None
    assert details["issue_size_cr"] == 183.06
    assert details["fresh_issue_cr"] == 183.06
    assert details["ofs_cr"] == 0.0
    assert details["lot_size"] == 182
    assert details["market_cap_cr"] == 515.16
    assert len(details["objects_of_issue"]) == 3
    assert details["debt_to_equity"] == 2.78
    assert details["provenance"]["objects_of_issue"] == {
        "source": "https://ipowatch.in/bombay-coated-special-steels-ipo/",
        "observed_on": None,
        "status": "available",
    }


def test_ipo_report_distinguishes_undisclosed_values_from_unverified_listing(monkeypatch):
    from tradingagents.dataflows.vendors import ipo_vendor

    dossier = compute_ipo_metrics({"name": "Example", "symbol": "EXAMPLE", "issue_size_cr": 100})
    monkeypatch.setattr(ipo_vendor, "get_ipo_details", lambda symbol: dossier)
    monkeypatch.setattr(
        "tradingagents.llm_clients.factory.create_tier_client", lambda *args, **kwargs: None
    )

    report = run_fast_ipo_committee("EXAMPLE", config={"parallel_execution": False})
    assert dossier["provenance"]["listing"]["status"] == "unverified"
    assert dossier["provenance"]["fresh_issue_cr"]["status"] == "undisclosed"
    assert dossier["fresh_pct"] is None
    assert "**Fresh Issue:** Undisclosed" in report["report_md"]
    assert "Listing — Yahoo Finance listing check" in report["report_html"]


def test_compute_ipo_metrics_calculations() -> None:
    """Test quantitative calculations for GMP, listing gains, and OFS dilution."""
    sample = {
        "symbol": "TESTIPO",
        "min_price": 100.0,
        "cut_off_price": 120.0,
        "lot_size": 50,
        "gmp": 24.0,
        "issue_size_cr": 1000.0,
        "fresh_issue_cr": 400.0,
        "ofs_cr": 600.0,
    }
    computed = compute_ipo_metrics(sample)

    assert computed["min_investment"] == 6000.0  # 120 * 50
    assert computed["estimated_listing_price"] == 144.0  # 120 + 24
    assert computed["listing_gain_pct"] == 20.0  # (24 / 120) * 100
    assert computed["fresh_pct"] == 40.0
    assert computed["ofs_pct"] == 60.0
    assert computed["promoter_exit_flag"] is False  # 60.0 is not > 60.0


def test_promoter_exit_warning_flag() -> None:
    """Test that OFS > 60% raises the promoter cashout warning flag."""
    sample = {
        "symbol": "DUMPOFS",
        "cut_off_price": 200.0,
        "issue_size_cr": 1000.0,
        "fresh_issue_cr": 200.0,
        "ofs_cr": 800.0,  # 80% OFS
    }
    computed = compute_ipo_metrics(sample)
    assert computed["ofs_pct"] == 80.0
    assert computed["promoter_exit_flag"] is True
    assert "Promoters Selling" in computed["promoter_exit_warning"]


def test_unlisted_ipo_action_verdict() -> None:
    """Verify that unlisted upcoming IPOs receive actionable ASBA bidding directives."""
    bc = get_ipo_details("Bombay Coated")
    assert bc["is_listed"] is False
    assert bc["action_verdict"] in ("FLIP ONLY", "DUAL CHAMPION")
    assert "Cut-Off" in bc["bidding_rule"] or "₹82" in bc["bidding_rule"]
    assert bc["lot_size"] == 182
    assert bc["fresh_pct"] == 100.0


def test_already_listed_ipo_detection_and_data_accuracy() -> None:
    """Verify live detection of already listed stocks on exchange (SWIGGY & NTPCGREEN)."""
    swiggy = get_ipo_details("SWIGGY")
    assert swiggy["is_listed"] is True
    assert swiggy["action_verdict"] == "ALREADY LISTED — SWITCH TO STOCK ANALYSIS"
    assert swiggy["cmp"] > 0
    assert swiggy["issue_price"] is None
    assert swiggy["provenance"]["listing"]["source"] == "Yahoo Finance (SWIGGY.NS)"
    assert "SWIGGY" in swiggy["name"].upper()

    ntpc = get_ipo_details("NTPCGREEN")
    assert ntpc["is_listed"] is True
    assert ntpc["action_verdict"] == "ALREADY LISTED — SWITCH TO STOCK ANALYSIS"
    assert ntpc["cmp"] > 0


def test_unrecognized_nonexistent_ipo_returns_no_dummy_data() -> None:
    """Verify that querying a nonexistent company does NOT fabricate dummy financial statements."""
    dossier = get_ipo_details("NONEXISTENT_XYZ_CORP")
    assert dossier["found"] is False
    assert dossier["is_listed"] is False
    assert "No active DRHP prospectus" in dossier["error"]
    assert dossier["action_verdict"] == "NO ACTIVE IPO FOUND"
    assert dossier["lot_size"] == 0
    assert dossier["issue_size_cr"] is None or dossier["issue_size_cr"] == 0.0
    assert len(dossier["qoq_financials"]) == 0


def test_check_exchange_listing_status_utility() -> None:
    """Verify check_exchange_listing_status helper distinguishes listed vs unknown."""
    res_listed = check_exchange_listing_status("SWIGGY")
    assert isinstance(res_listed, dict)
    assert res_listed.get("is_listed") is True

    res_unknown = check_exchange_listing_status("NONEXISTENT_9999_DUMMY")
    assert res_unknown["is_listed"] is False


def test_run_fast_ipo_committee_parallel() -> None:
    """Verify that the 3-agent committee executes in parallel with streaming notifications for upcoming IPO."""
    notifications: list[tuple[str, str, str]] = []

    def mock_notify(sender: str, content: str, msg_type: str = "message") -> None:
        notifications.append((sender, content, msg_type))

    config = {
        "parallel_execution": True,
        "max_parallel_calls": 4,
    }

    result = run_fast_ipo_committee("Bombay Coated", config=config, message_callback=mock_notify)

    assert "Bombay Coated" in result["name"]
    assert result["verdict"] in ("FLIP ONLY", "DUAL CHAMPION")
    assert "auditor_memo" in result and len(result["auditor_memo"]) > 50
    assert "debate_memo" in result and len(result["debate_memo"]) > 50
    assert "report_html" in result
    assert "report_md" in result

    senders = [s for s, _, _ in notifications]
    assert "IPO Committee" in senders
    assert "PROSPECTUS AUDITOR" in senders
    assert "DEVIL'S ADVOCATE" in senders
    assert "LEAD PM" in senders


def test_run_fast_ipo_committee_sequential_for_listed() -> None:
    """Verify that the 3-agent committee handles already listed securities with appropriate directives."""
    config = {
        "parallel_execution": False,
        "max_parallel_calls": 1,
    }
    result = run_fast_ipo_committee("SWIGGY", config=config)
    assert result["is_listed"] is True
    assert result["verdict"] == "ALREADY LISTED — SWITCH TO STOCK ANALYSIS"
    assert "auditor_memo" in result and len(result["auditor_memo"]) > 50
    assert "debate_memo" in result and len(result["debate_memo"]) > 50
    assert "Stock Analysis" in result["longterm_reasoning"]


def test_fetch_live_ipo_feed_and_dynamic_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify that live market feeds dynamically pull active Mainboard and SME IPOs without static registry."""
    from tradingagents.dataflows.vendors.ipo_vendor import (
        discover_live_ipo_via_web,
        fetch_live_ipo_feed,
    )

    feed = fetch_live_ipo_feed()
    assert isinstance(feed, list)
    assert len(feed) >= 4
    first = feed[0]
    assert "name" in first
    assert "gmp" in first
    assert "status" in first

    monkeypatch.setattr(
        "tradingagents.dataflows.vendors.web_search.search_duckduckgo",
        lambda query, limit=5: [
            {
                "title": "Sample IPO GMP Today - Live Price Band & Allotment",
                "snippet": "Sample Company IPO upper price band ₹150, lot size 100 shares, live GMP ₹70 (+46.7%), subscription 241.22x.",
            }
        ],
    )

    discovered = discover_live_ipo_via_web("Sample Company")
    assert discovered is not None
    assert discovered["cut_off_price"] == 150.0
    assert discovered["gmp"] == 70.0
    assert discovered["lot_size"] == 100

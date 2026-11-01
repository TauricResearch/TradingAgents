"""Unit and integration tests for the Indian IPO Intelligence Engine and 3-agent committee."""

from __future__ import annotations

from tradingagents.dataflows.vendors.ipo_vendor import (
    check_exchange_listing_status,
    compute_ipo_metrics,
    get_active_ipos,
    get_ipo_details,
    run_fast_ipo_committee,
)


def test_get_active_ipos() -> None:
    """Verify that get_active_ipos returns the registered marquee and benchmark Indian IPOs."""
    ipos = get_active_ipos()
    assert len(ipos) >= 7
    symbols = {item["symbol"] for item in ipos}
    assert "BLSPOLYMER" in symbols
    assert "JPL" in symbols
    assert "ATHER" in symbols
    assert "SWIGGY" in symbols
    assert "NTPCGREEN" in symbols
    assert "HYUNDAI" in symbols
    assert "AFCONS" in symbols
    assert "TATATECH" in symbols


def test_bls_polymers_ipo_dossier() -> None:
    """Verify exact DRHP and subscription metrics for BLS Polymers Limited."""
    for query in ["BLS Polymer", "BLS Polymers", "BLS Polymers Limited", "BLSPOLYMER"]:
        dossier = get_ipo_details(query)
        assert dossier["symbol"] == "BLSPOLYMER"
        assert dossier["name"] == "BLS Polymers Limited"
        assert dossier["is_listed"] is False
        assert dossier["cut_off_price"] == 150.0
        assert dossier["min_price"] == 142.0
        assert dossier["lot_size"] == 100
        assert dossier["min_investment"] == 15000.0
        assert dossier["gmp"] == 68.0
        assert dossier["issue_size_cr"] == 255.0
        assert dossier["fresh_pct"] == 100.0
        assert dossier["ofs_pct"] == 0.0
        assert dossier["action_verdict"] == "DUAL CHAMPION"
        assert "241.22x" in dossier["subscription_total"]
        assert dossier["listing_date"] == "03 Nov 2026"
        assert len(dossier["objects_of_issue"]) == 3
        assert len(dossier["peers"]) == 3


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
    ather = get_ipo_details("ATHER")
    assert ather["symbol"] == "ATHER"
    assert ather["is_listed"] is False
    assert ather["action_verdict"] == "FLIP ONLY"
    assert "Cut-Off" in ather["bidding_rule"]
    assert "Day 1" in ather["exit_rule"]
    assert ather["fresh_pct"] > 85.0
    assert ather["lot_size"] == 46


def test_already_listed_ipo_detection_and_data_accuracy() -> None:
    """Verify detection of already listed stocks and accuracy of Jio Platforms (JPL) & NTPC Green."""
    # 1. Jio Platforms Limited (JPL)
    jpl = get_ipo_details("Jio Platforms Limited")
    assert jpl["symbol"] == "JPL"
    assert jpl["name"] == "Jio Platforms Limited"
    assert jpl["is_listed"] is True
    assert jpl["action_verdict"] == "ALREADY LISTED — SWITCH TO STOCK ANALYSIS"
    assert jpl["issue_price"] == 1119.0
    assert jpl["listing_price"] == 1358.0
    assert jpl["issue_size_cr"] == 30213.0
    assert jpl["fresh_issue_cr"] == 30213.0
    assert jpl["ofs_cr"] == 0.0
    assert jpl["lot_size"] == 12
    assert "Stock actively trades" in jpl["bidding_rule"]

    # 2. NTPC Green Energy
    ntpc = get_ipo_details("NTPCGREEN")
    assert ntpc["is_listed"] is True
    assert ntpc["action_verdict"] == "ALREADY LISTED — SWITCH TO STOCK ANALYSIS"
    assert ntpc["issue_price"] == 108.0
    assert ntpc["listing_price"] == 111.50
    assert ntpc["fresh_pct"] == 100.0

    # 3. Swiggy
    swiggy = get_ipo_details("SWIGGY")
    assert swiggy["is_listed"] is True
    assert swiggy["action_verdict"] == "ALREADY LISTED — SWITCH TO STOCK ANALYSIS"


def test_unrecognized_nonexistent_ipo_returns_no_dummy_data() -> None:
    """Verify that querying a nonexistent company does NOT fabricate dummy financial statements."""
    dossier = get_ipo_details("NONEXISTENT_XYZ_CORP")
    assert dossier["found"] is False
    assert dossier["is_listed"] is False
    assert "No active DRHP prospectus" in dossier["error"]
    assert dossier["action_verdict"] == "NO ACTIVE IPO FOUND"
    assert dossier["lot_size"] == 0
    assert dossier["issue_size_cr"] == 0.0
    assert len(dossier["qoq_financials"]) == 0


def test_check_exchange_listing_status_utility() -> None:
    """Verify check_exchange_listing_status helper distinguishes listed vs unknown."""
    # Known alias check
    res_listed = check_exchange_listing_status("JIO PLATFORMS")
    assert isinstance(res_listed, dict)
    assert "is_listed" in res_listed

    # Unknown nonexistent symbol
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

    result = run_fast_ipo_committee("ATHER", config=config, message_callback=mock_notify)

    assert result["symbol"] == "ATHER"
    assert result["verdict"] == "FLIP ONLY"
    assert "auditor_memo" in result and len(result["auditor_memo"]) > 50
    assert "debate_memo" in result and len(result["debate_memo"]) > 50
    assert "report_html" in result
    assert "report_md" in result

    # Check notification sequence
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
    result = run_fast_ipo_committee("JPL", config=config)
    assert result["symbol"] == "JPL"
    assert result["verdict"] == "ALREADY LISTED — SWITCH TO STOCK ANALYSIS"
    assert "auditor_memo" in result and len(result["auditor_memo"]) > 50
    assert "debate_memo" in result and len(result["debate_memo"]) > 50
    assert "Stock Analysis" in result["longterm_reasoning"]


def test_fetch_live_ipo_feed_and_dynamic_discovery(monkeypatch) -> None:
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

    # Mock web search to verify robust parsing without network dependency
    monkeypatch.setattr(
        "tradingagents.dataflows.vendors.web_search.search_duckduckgo",
        lambda query, limit=5: [
            {
                "title": "BLS Polymers IPO GMP Today - Live Price Band & Allotment",
                "snippet": "BLS Polymers IPO upper price band ₹150, lot size 100 shares, live GMP ₹70 (+46.7%), subscription 241.22x.",
            }
        ],
    )

    discovered = discover_live_ipo_via_web("BLS Polymers")
    assert discovered is not None
    assert discovered["cut_off_price"] == 150.0
    assert discovered["gmp"] == 70.0
    assert discovered["lot_size"] == 100

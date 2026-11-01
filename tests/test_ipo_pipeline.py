"""Unit and integration tests for the Indian IPO Intelligence Engine and 3-agent committee."""

from __future__ import annotations

from tradingagents.dataflows.vendors.ipo_vendor import (
    compute_ipo_metrics,
    get_active_ipos,
    get_ipo_details,
    run_fast_ipo_committee,
)


def test_get_active_ipos() -> None:
    """Verify that get_active_ipos returns the registered marquee Indian IPOs."""
    ipos = get_active_ipos()
    assert len(ipos) >= 5
    symbols = {item["symbol"] for item in ipos}
    assert "SWIGGY" in symbols
    assert "NTPCGREEN" in symbols
    assert "HYUNDAI" in symbols
    assert "AFCONS" in symbols
    assert "TATATECH" in symbols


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


def test_4_action_verdicts() -> None:
    """Verify the 4 Action Verdict assignment across benchmark scenarios."""
    swiggy = get_ipo_details("SWIGGY")
    assert swiggy["action_verdict"] == "FLIP ONLY"
    assert "Cut-Off" in swiggy["bidding_rule"]
    assert "Day 1" in swiggy["exit_rule"]

    ntpc = get_ipo_details("NTPCGREEN")
    assert ntpc["action_verdict"] == "DUAL CHAMPION"
    assert ntpc["fresh_pct"] == 100.0
    assert ntpc["ofs_pct"] == 0.0

    hyundai = get_ipo_details("HYUNDAI")
    assert hyundai["action_verdict"] == "LONG-TERM SLEEPER"
    assert "post-listing dip" in hyundai["bidding_rule"]

    afcons = get_ipo_details("AFCONS")
    assert afcons["action_verdict"] == "COMPLETE AVOID"


def test_dynamic_unrecognized_ipo_synthesis() -> None:
    """Verify that any unrecognized symbol query gracefully generates a valid DRHP dossier."""
    dossier = get_ipo_details("NEWGEN_ROBOTICS")
    assert dossier["symbol"] == "NEWGEN_ROBOTICS"
    assert "Limited" in dossier["name"]
    assert len(dossier["qoq_financials"]) == 4
    assert len(dossier["objects_of_issue"]) >= 2
    assert len(dossier["pros"]) >= 1
    assert len(dossier["cons"]) >= 1
    assert len(dossier["peers"]) >= 2
    assert dossier["action_verdict"] in {
        "DUAL CHAMPION",
        "FLIP ONLY",
        "LONG-TERM SLEEPER",
        "COMPLETE AVOID",
    }


def test_run_fast_ipo_committee_parallel() -> None:
    """Verify that the 3-agent committee executes in parallel with streaming notifications."""
    notifications: list[tuple[str, str, str]] = []

    def mock_notify(sender: str, content: str, msg_type: str = "message") -> None:
        notifications.append((sender, content, msg_type))

    config = {
        "parallel_execution": True,
        "max_parallel_calls": 4,
    }

    result = run_fast_ipo_committee("SWIGGY", config=config, message_callback=mock_notify)

    assert result["symbol"] == "SWIGGY"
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


def test_run_fast_ipo_committee_sequential() -> None:
    """Verify that the 3-agent committee executes sequentially when parallel is disabled."""
    config = {
        "parallel_execution": False,
        "max_parallel_calls": 1,
    }
    result = run_fast_ipo_committee("NTPCGREEN", config=config)
    assert result["symbol"] == "NTPCGREEN"
    assert result["verdict"] == "DUAL CHAMPION"
    assert "Solar" in result["dossier"]["objects_of_issue"][0]["title"]

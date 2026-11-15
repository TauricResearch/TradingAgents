"""Tests for directory-based report writing."""
import re
from pathlib import Path


def test_write_parts_dir_creates_structure(tmp_path):
    """Directory has _index.md and subfolders with files."""
    from tradingagents.daily import write_parts_dir
    parts = [
        ("I. Mã đang giữ", "1_holdings", [
            ("TCB", "TCB.md", "Review of TCB" * 50),
            ("HDB", "HDB.md", "Review of HDB" * 50),
        ]),
        ("II. Lệnh", "2_orders", [
            ("Orders", "orders.md", "Today's orders" * 50),
        ]),
    ]
    d = tmp_path / "report"
    write_parts_dir(d, "# Test Report\n- Analysis date: 2026-11-12\n- Generated: 2026-11-12 09:00", parts)
    assert (d / "_index.md").exists()
    assert (d / "1_holdings" / "TCB.md").read_text().startswith("Review of TCB")
    assert (d / "1_holdings" / "HDB.md").exists()
    assert (d / "2_orders" / "orders.md").exists()


def test_index_has_header_and_toc(tmp_path):
    from tradingagents.daily import write_parts_dir
    parts = [("I. Section", "1_sec", [("Agent", "file.md", "Long content " * 100)])]
    d = tmp_path / "report"
    write_parts_dir(d, "# Report\n- Analysis date: 2026-11-12\n- Generated: now", parts)
    index = (d / "_index.md").read_text()
    assert "Analysis date: 2026-11-12" in index
    assert "1_sec/file.md" in index  # TOC link


def test_index_header_matches_report_header_regex(tmp_path):
    from tradingagents.daily import write_parts_dir
    parts = [("I. Sec", "1_s", [("A", "a.md", "x" * 600)])]
    d = tmp_path / "r"
    write_parts_dir(d, "# R\n- Analysis date: 2026-11-12\n- Generated: 2026-11-12 09:00", parts)
    header_re = re.compile(r"^- (Analysis date|Rating|Generated): (.+)$", re.M)
    index = (d / "_index.md").read_text()
    assert header_re.findall(index)


def test_short_entry_inlined(tmp_path):
    """Entry < 500 chars is inlined in _index.md, no separate file."""
    from tradingagents.daily import write_parts_dir
    parts = [("I. Short", "1_short", [("Agent", "short.md", "Brief note")])]
    d = tmp_path / "r"
    write_parts_dir(d, "# R\n- Analysis date: 2026-11-12\n- Generated: now", parts)
    assert not (d / "1_short").exists()
    assert "Brief note" in (d / "_index.md").read_text()


def test_empty_section_skipped(tmp_path):
    from tradingagents.daily import write_parts_dir
    parts = [("I. Empty", "1_empty", []), ("II. Full", "2_full", [("A", "a.md", "x" * 600)])]
    d = tmp_path / "r"
    write_parts_dir(d, "# R\n- Analysis date: 2026-11-12\n- Generated: now", parts)
    assert not (d / "1_empty").exists()
    assert (d / "2_full" / "a.md").exists()


def test_daily_write_report_creates_dir(tmp_path):
    """daily.write_report now creates a directory, not a .md file."""
    from tradingagents.daily import write_report
    config = {"final_reports_dir": str(tmp_path), "results_dir": str(tmp_path)}
    parts = [("I. Test", "1_test", [("Agent", "agent.md", "Content " * 100)])]
    md_path, _ = write_report(config, "morning", "VN30", "2026-11-12", parts)
    assert md_path.is_dir()
    assert (md_path / "_index.md").exists()
    assert md_path.name.startswith("DAILY-VN30-morning_2026-11-12")
    assert not md_path.name.endswith(".md")

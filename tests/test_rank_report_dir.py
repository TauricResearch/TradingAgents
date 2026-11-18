"""Tests for rank.write_report directory output and per-ticker card splits."""
from pathlib import Path


def test_report_parts_cards_per_ticker():
    """report_parts section III has per-ticker entries, not one 'All listings' block."""
    from tradingagents.rank import report_parts, Ranking, Card

    cards = {
        "TCB": Card(symbol="TCB", verdict="candidate", conviction=4, thesis="strong",
                     strengths=["s1"], risks=["r1"], catalysts=["c1"]),
        "HDB": Card(symbol="HDB", verdict="watch", conviction=3, thesis="stable",
                     strengths=["s1"], risks=["r1"], catalysts=["c1"]),
    }
    result = Ranking(
        basket="VN30", as_of="2026-11-12", shortlist=["TCB", "HDB"],
        stance=None, regime="", decision=None, cards=cards, debate={}, failures=[],
    )
    rows = [{"symbol": "TCB", "combined": 0.5}, {"symbol": "HDB", "combined": 0.3}]
    parts = report_parts(result, rows, "", "", {})
    cards_section = next((heading, folder, entries) for heading, folder, entries in parts
                         if folder == "3_cards")
    heading, folder, entries = cards_section
    assert len(entries) >= 2
    symbols = [agent for agent, _fn, _text in entries]
    assert "TCB" in symbols and "HDB" in symbols
    for agent, fn, text in entries:
        if agent in ("TCB", "HDB"):
            assert fn == f"{agent}.md"


def test_rank_write_report_creates_dir(tmp_path):
    """rank.write_report creates a directory, not a .md file."""
    from tradingagents.rank import write_report, Ranking, Card

    cards = {"TCB": Card(symbol="TCB", verdict="candidate", conviction=4, thesis="t",
                          strengths=["s1"], risks=["r1"], catalysts=["c1"])}
    result = Ranking(
        basket="VN30", as_of="2026-11-12", shortlist=["TCB"],
        stance=None, regime="", decision=None, cards=cards, debate={}, failures=[],
    )
    rows = [{"symbol": "TCB", "combined": 0.5}]
    config = {"final_reports_dir": str(tmp_path / "final"), "results_dir": str(tmp_path / "logs")}
    dir_path, page = write_report(result, rows, "macro", "sectors", {}, config)
    assert dir_path.is_dir()
    assert (dir_path / "_index.md").exists()
    assert dir_path.name.startswith("VN30_")
    assert not dir_path.name.endswith(".md")
    assert page.name == "complete_report.html"

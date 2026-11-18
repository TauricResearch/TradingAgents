"""Tests for the report viewer backend (list and read final_reports)."""
from __future__ import annotations

import pytest

from tradingagents.ui import reports


def test_list_reports_newest_first(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "DAILY-VN30-morning_2026-11-10_08-00-00.md").write_text("# morning")
    (d / "TCB.VN_2026-11-11_14-00-00.md").write_text("# research")
    config = {"final_reports_dir": str(d)}
    result = reports.list_reports(config)
    assert len(result) == 2
    assert result[0]["filename"] == "TCB.VN_2026-11-11_14-00-00.md"
    assert result[0]["type"] == "research"
    assert result[0]["ticker"] == "TCB.VN"
    assert result[1]["type"] == "morning"


def test_report_type():
    assert reports.report_type("DAILY-VN30-morning_2026-11-10_08-00-00.md") == "morning"
    assert reports.report_type("DAILY-VN30-evening_2026-11-10_16-00-00.md") == "evening"
    assert reports.report_type("VN30_2026-11-03_00-02-56.md") == "ranking"
    assert reports.report_type("TCB.VN_2026-11-11_14-00-00.md") == "research"
    assert reports.report_type("random.md") == "other"


def test_read_report(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "test.md").write_text("# Hello")
    config = {"final_reports_dir": str(d)}
    assert reports.read_report(config, "test.md") == "# Hello"


def test_report_path_traversal(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    config = {"final_reports_dir": str(d)}
    with pytest.raises(ValueError):
        reports.read_report(config, "../etc/passwd")
    with pytest.raises(ValueError):
        reports.read_report(config, "sub/file.md")


def test_reports_empty_dir(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    config = {"final_reports_dir": str(d)}
    assert reports.list_reports(config) == []


def test_reports_missing_dir():
    config = {"final_reports_dir": "/nonexistent"}
    assert reports.list_reports(config) == []


def test_list_reports_includes_dirs(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "DAILY-VN30-morning_2026-11-10_09-00-00.md").write_text("# old")
    rd = d / "DAILY-VN30-morning_2026-11-12_09-00-00"
    rd.mkdir()
    (rd / "_index.md").write_text("# new")
    result = reports.list_reports({"final_reports_dir": str(d)})
    assert len(result) == 2
    dir_report = next(r for r in result if r["is_dir"])
    assert dir_report["name"] == "DAILY-VN30-morning_2026-11-12_09-00-00"
    file_report = next(r for r in result if not r["is_dir"])
    assert file_report["name"] == "DAILY-VN30-morning_2026-11-10_09-00-00.md"


def test_report_tree(tmp_path):
    d = tmp_path / "final_reports" / "VN30_2026-11-12_09-00-00"
    d.mkdir(parents=True)
    (d / "_index.md").write_text("# Index")
    (d / "1_holdings").mkdir()
    (d / "1_holdings" / "TCB.md").write_text("TCB review")
    (d / "1_holdings" / "HDB.md").write_text("HDB review")
    tree = reports.report_tree({"final_reports_dir": str(d.parent)}, "VN30_2026-11-12_09-00-00")
    assert any(n["name"] == "_index.md" for n in tree)
    holdings = next(n for n in tree if n["name"] == "1_holdings")
    assert holdings["type"] == "dir"
    assert len(holdings["children"]) == 2


def test_report_tree_traversal_guard(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    with pytest.raises(ValueError):
        reports.report_tree({"final_reports_dir": str(d)}, "../etc")


def test_read_report_file_in_dir(tmp_path):
    d = tmp_path / "final_reports" / "DAILY-VN30-morning_2026-11-12"
    d.mkdir(parents=True)
    (d / "1_holdings").mkdir()
    (d / "1_holdings" / "TCB.md").write_text("TCB content")
    result = reports.read_report_file(
        {"final_reports_dir": str(d.parent)}, "DAILY-VN30-morning_2026-11-12", "1_holdings/TCB.md")
    assert result == "TCB content"


def test_read_report_file_traversal_guard(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    with pytest.raises(ValueError):
        reports.read_report_file({"final_reports_dir": str(d)}, "report", "../../etc/passwd")

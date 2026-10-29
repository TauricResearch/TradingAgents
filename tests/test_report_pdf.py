"""The PDF report: a renderer is found (WeasyPrint, else a Chromium-family browser),
the HTML page is printed beside itself, a run never fails over a PDF, and the
CLI flag reaches the report writer. Renderers are fakes here.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from tradingagents import report_pdf, reporting
from tradingagents.reporting import write_report_tree


@pytest.fixture
def no_weasyprint(monkeypatch):
    monkeypatch.setattr(report_pdf, "_weasyprint", lambda: None)


@pytest.mark.unit
def test_a_browser_is_found_on_the_path_or_in_its_usual_place(no_weasyprint, monkeypatch):
    monkeypatch.delenv("TRADINGAGENTS_BROWSER", raising=False)
    monkeypatch.setattr(report_pdf.shutil, "which", lambda name: "/usr/bin/chromium" if name == "chromium" else None)
    assert report_pdf.find_renderer() == ("browser", "/usr/bin/chromium")
    monkeypatch.setattr(report_pdf.shutil, "which", lambda name: None)
    monkeypatch.setattr(report_pdf.sys, "platform", "darwin")
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    monkeypatch.setattr(report_pdf.os.path, "isfile", lambda p: p == chrome)
    assert report_pdf.find_renderer() == ("browser", chrome)
    monkeypatch.setattr(report_pdf.os.path, "isfile", lambda p: False)
    assert report_pdf.find_renderer() is None
    monkeypatch.setenv("TRADINGAGENTS_BROWSER", "/opt/brave")
    monkeypatch.setattr(report_pdf.os.path, "isfile", lambda p: p == "/opt/brave")
    assert report_pdf.find_renderer() == ("browser", "/opt/brave")


@pytest.mark.unit
def test_weasyprint_is_preferred_when_installed(monkeypatch):
    fake = SimpleNamespace(HTML=lambda filename: SimpleNamespace(write_pdf=lambda out: Path(out).write_bytes(b"%PDF-1.7")))
    monkeypatch.setattr(report_pdf, "_weasyprint", lambda: fake)
    assert report_pdf.find_renderer() == ("weasyprint", None)


@pytest.mark.unit
def test_the_page_is_printed_beside_itself(no_weasyprint, monkeypatch, tmp_path):
    page = tmp_path / "complete_report.html"
    page.write_text("<html><body>Báo cáo</body></html>", encoding="utf-8")
    monkeypatch.setattr(report_pdf, "find_browser", lambda: "/usr/bin/chromium")
    seen = {}

    def run(command, capture_output, text, timeout):
        seen["command"] = command
        out = next(a for a in command if a.startswith("--print-to-pdf=")).split("=", 1)[1]
        Path(out).write_bytes(b"%PDF-1.7 printed")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(report_pdf.subprocess, "run", run)
    written, note = report_pdf.render_pdf(page)
    assert note is None and written == tmp_path / "complete_report.pdf" and written.read_bytes().startswith(b"%PDF")
    assert seen["command"][0] == "/usr/bin/chromium" and "--headless=new" in seen["command"]
    assert seen["command"][-1] == page.resolve().as_uri() and "--no-pdf-header-footer" in seen["command"]


@pytest.mark.unit
def test_a_renderer_that_fails_or_writes_nothing_leaves_a_reason_not_an_error(no_weasyprint, monkeypatch, tmp_path):
    page = tmp_path / "complete_report.html"
    page.write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(report_pdf, "find_browser", lambda: "/usr/bin/chromium")
    monkeypatch.setattr(report_pdf.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=21, stdout="", stderr="boom\nCrashed"))
    written, note = report_pdf.render_pdf(page)
    assert written is None and "chromium exited 21: Crashed" in note and not (tmp_path / "complete_report.pdf").exists()
    monkeypatch.setattr(report_pdf.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""))
    written, note = report_pdf.render_pdf(page)
    assert written is None and note == "the renderer wrote no file"
    monkeypatch.setattr(report_pdf.subprocess, "run", mock.Mock(side_effect=report_pdf.subprocess.TimeoutExpired("c", 1)))
    assert report_pdf.render_pdf(page)[1] == "TimeoutExpired running chromium"


@pytest.mark.unit
def test_without_a_renderer_the_hint_says_what_to_install(no_weasyprint, monkeypatch, tmp_path):
    page = tmp_path / "complete_report.html"
    page.write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(report_pdf, "find_browser", lambda: None)
    written, note = report_pdf.render_pdf(page)
    assert written is None and "install Google Chrome" in note and "weasyprint" in note
    assert report_pdf.render_pdf(tmp_path / "missing.html")[1].startswith("HTML report not found")


def _state():
    return {"company_of_interest": "FPT.VN", "trade_date": "2026-10-24", "market_report": "Xu hướng tăng.",
            "sentiment_report": "", "news_report": "", "fundamentals_report": "",
            "investment_debate_state": {"bull_history": "", "bear_history": "", "judge_decision": "Mua"},
            "trader_investment_plan": "Mua 100", "risk_debate_state": {"aggressive_history": "", "conservative_history": "",
                                                                        "neutral_history": "", "judge_decision": "Hold"},
            "final_trade_decision": "Rating: Hold"}


@pytest.mark.unit
def test_the_report_tree_prints_the_page_and_records_why_it_could_not(monkeypatch, tmp_path):
    printed = []
    monkeypatch.setattr("tradingagents.report_pdf.render_pdf",
                        lambda page: printed.append(page) or (page.with_suffix(".pdf"), None))
    write_report_tree(_state(), "FPT.VN", tmp_path, html=True, pdf=True)
    assert printed == [tmp_path / "complete_report.html"] and reporting.last_pdf_note() is None

    monkeypatch.setattr("tradingagents.report_pdf.render_pdf", lambda page: (None, "no renderer"))
    write_report_tree(_state(), "FPT.VN", tmp_path, html=True, pdf=True)
    assert reporting.last_pdf_note() == "no renderer"

    write_report_tree(_state(), "FPT.VN", tmp_path, html=False, pdf=True)
    assert "not written" in reporting.last_pdf_note()
    write_report_tree(_state(), "FPT.VN", tmp_path, html=True, pdf=False)
    assert reporting.last_pdf_note() is None


@pytest.mark.unit
def test_the_cli_flag_reaches_the_report_writer():
    from typer.testing import CliRunner

    import cli.main as m

    calls = []
    with mock.patch.object(m, "run_analysis", lambda **kw: calls.append(kw)):
        assert CliRunner().invoke(m.app, ["--no-pdf", "--ticker", "FPT.VN"]).exit_code == 0
    assert calls[0]["flags"]["pdf"] is False and calls[0]["flags"]["html"] is None

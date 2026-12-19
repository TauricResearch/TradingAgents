"""Tests for the command runner (morning / evening / collect buttons)."""
from __future__ import annotations

import threading
import time

import pytest


def _wait(runner, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if runner.status()["status"] in ("done", "error"):
            return
        time.sleep(0.05)
    raise TimeoutError("runner still running")


def _fake_morning(config, basket, book=None, **kw):
    from types import SimpleNamespace
    return SimpleNamespace(basket=basket, day="2026-11-12")


def _fake_evening(config, basket, book=None, **kw):
    from types import SimpleNamespace
    return SimpleNamespace(basket=basket, day="2026-11-12")


def test_run_morning(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    called = {}

    def morning(config, basket, book=None, **kw):
        called.update(config=config, basket=basket)
        return _fake_morning(config, basket, book, **kw)

    monkeypatch.setattr("tradingagents.daily.morning", morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner()
    config = {"results_dir": str(tmp_path)}
    result = runner.start("morning", config, "VN30")
    assert result["status"] == "started"
    _wait(runner)
    s = runner.status()
    assert s["status"] == "done" and s["command"] == "morning"
    assert called["basket"] == "VN30"


def test_run_evening(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    called = {}

    def evening(config, basket, book=None, **kw):
        called.update(basket=basket)
        return _fake_evening(config, basket, book, **kw)

    monkeypatch.setattr("tradingagents.daily.evening", evening)
    monkeypatch.setattr("tradingagents.daily.evening_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner()
    runner.start("evening", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    assert runner.status()["status"] == "done"
    assert called["basket"] == "VN30"


def test_run_collect(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.list_symbols", lambda basket: [{"symbol": "HDB"}])
    monkeypatch.setattr("tradingagents.rank.held_codes", lambda book: [])
    monkeypatch.setattr("tradingagents.collect.run", lambda config, symbols, **kw: None)
    runner = CommandRunner()
    runner.start("collect", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    assert runner.status()["status"] == "done"


def test_run_invalid_command(tmp_path):
    from tradingagents.ui.runner import CommandRunner

    runner = CommandRunner()
    with pytest.raises(ValueError, match="unknown"):
        runner.start("rank", {"results_dir": str(tmp_path)}, "VN30")


def test_run_conflict(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    gate = threading.Event()

    def blocking_morning(config, basket, book=None, **kw):
        gate.wait(5)
        return _fake_morning(config, basket, book)

    monkeypatch.setattr("tradingagents.daily.morning", blocking_morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    runner = CommandRunner()
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    time.sleep(0.1)
    with pytest.raises(RuntimeError, match="already running"):
        runner.start("evening", {"results_dir": str(tmp_path)}, "VN30")
    gate.set()
    _wait(runner)


def test_run_command_error(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    def boom(config, basket, book=None, **kw):
        raise RuntimeError("boom")

    monkeypatch.setattr("tradingagents.daily.morning", boom)
    runner = CommandRunner()
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    s = runner.status()
    assert s["status"] == "error" and "boom" in s["error"]


# -- Task 1 (Project F): log capture and portfolio --


def test_morning_captures_log(monkeypatch):
    """morning() output appears in runner.log()."""
    from tradingagents.ui.runner import CommandRunner

    def fake_morning(config, basket, book, **kw):
        print("loading world markets")
        print("done")
        return _fake_morning(config, basket, book)

    monkeypatch.setattr("tradingagents.daily.morning", fake_morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: "fake-book")
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {}, "VN30")
    _wait(r)
    log = r.log()
    assert log["total"] >= 2
    assert any("loading world markets" in line for line in log["lines"])


def test_log_when_idle():
    from tradingagents.ui.runner import CommandRunner

    r = CommandRunner()
    assert r.log() == {"lines": [], "total": 0}


def test_command_error_in_log(monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    def exploding(*a, **kw):
        print("starting")
        raise RuntimeError("boom")

    monkeypatch.setattr("tradingagents.daily.morning", exploding)
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: "fake-book")
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {}, "VN30")
    _wait(r)
    assert r.status()["status"] == "error"
    assert r.log()["total"] >= 1


def test_log_since():
    from tradingagents.ui.runner import CommandRunner

    r = CommandRunner()
    r._log_lines.extend(["a", "b", "c"])
    result = r.log(since=1)
    assert result == {"lines": ["b", "c"], "total": 3}


def test_log_buffer_capped():
    from tradingagents.ui.runner import CommandRunner

    r = CommandRunner()
    for i in range(600):
        r._log_lines.append(f"line {i}")
    assert len(r._log_lines) == 500
    assert r._log_lines[0] == "line 100"


# -- Task 4 (Project F): report field in status --


def test_runner_reports_new_file(monkeypatch, tmp_path):
    from tradingagents.ui.runner import CommandRunner

    d = tmp_path / "final_reports"
    d.mkdir()

    def fake_morning(config, basket, book, **kw):
        (d / "DAILY-VN30-morning_2026-11-12_09-00-00.md").write_text("# test")
        return _fake_morning(config, basket, book)

    monkeypatch.setattr("tradingagents.daily.morning", fake_morning)
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: None)
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {"final_reports_dir": str(d)}, "VN30")
    _wait(r)
    assert r.status()["report"] == "DAILY-VN30-morning_2026-11-12_09-00-00.md"


def test_runner_no_report_when_none_created(monkeypatch, tmp_path):
    from tradingagents.ui.runner import CommandRunner

    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket, book=None, **kw: _fake_morning(config, basket, book))
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    r = CommandRunner()
    r.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    _wait(r)
    assert r.status()["report"] is None

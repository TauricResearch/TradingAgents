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


def test_run_morning(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    called = {}
    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket: called.update(config=config, basket=basket))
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
    monkeypatch.setattr("tradingagents.daily.evening", lambda config, basket: called.update(basket=basket))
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
    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket: gate.wait(5))
    runner = CommandRunner()
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    time.sleep(0.1)
    with pytest.raises(RuntimeError, match="already running"):
        runner.start("evening", {"results_dir": str(tmp_path)}, "VN30")
    gate.set()
    _wait(runner)


def test_run_command_error(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    def boom(config, basket):
        raise RuntimeError("boom")

    monkeypatch.setattr("tradingagents.daily.morning", boom)
    runner = CommandRunner()
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    s = runner.status()
    assert s["status"] == "error" and "boom" in s["error"]

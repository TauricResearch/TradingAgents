"""Run morning / evening / collect in a background thread from the web UI."""
from __future__ import annotations

import logging
import threading
from datetime import datetime

logger = logging.getLogger(__name__)

COMMANDS = {"morning", "evening", "collect"}


class CommandRunner:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._status: str = "idle"
        self._command: str | None = None
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._error: str | None = None

    def start(self, command: str, config: dict, basket: str) -> dict:
        if command not in COMMANDS:
            raise ValueError(f"unknown command: {command}")
        with self._lock:
            if self._status == "running":
                raise RuntimeError("already running")
            self._status = "running"
            self._command = command
            self._started_at = datetime.now().strftime("%H:%M")
            self._finished_at = None
            self._error = None
        self._thread = threading.Thread(
            target=self._run, args=(command, config, basket), daemon=True,
        )
        self._thread.start()
        return {"status": "started", "command": command}

    def status(self) -> dict:
        with self._lock:
            return {
                "status": self._status,
                "command": self._command,
                "started_at": self._started_at,
                "finished_at": self._finished_at,
                "error": self._error,
            }

    def _run(self, command: str, config: dict, basket: str) -> None:
        try:
            if command == "morning":
                from tradingagents import daily
                daily.morning(config, basket)
            elif command == "evening":
                from tradingagents import daily
                daily.evening(config, basket)
            elif command == "collect":
                from tradingagents import collect, rank
                from tradingagents.dataflows.vendors import tcbs
                try:
                    symbols = [r["symbol"] for r in tcbs.list_symbols(basket)]
                except Exception:
                    symbols = []
                symbols += [c for c in rank.held_codes(None) if c not in symbols]
                collect.run(config, symbols)
            with self._lock:
                self._status = "done"
                self._finished_at = datetime.now().strftime("%H:%M")
        except Exception as exc:
            logger.exception("Command %s failed", command)
            with self._lock:
                self._status = "error"
                self._finished_at = datetime.now().strftime("%H:%M")
                self._error = str(exc)

"""Run morning / evening / collect / research in a background thread from the web UI."""
from __future__ import annotations

import collections
import contextlib
import io
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

logger = logging.getLogger(__name__)

COMMANDS = {"morning", "evening", "collect", "research"}

MAX_LOG_LINES = 500


class _LogWriter(io.TextIOBase):
    """A writable stream that appends each line to a deque."""

    def __init__(self, buf: collections.deque) -> None:
        self._buf = buf
        self._partial = ""

    def write(self, s: str) -> int:
        self._partial += s
        while "\n" in self._partial:
            line, self._partial = self._partial.split("\n", 1)
            line = _ANSI_RE.sub("", line).rstrip()
            if line:
                self._buf.append(line)
        return len(s)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        if self._partial:
            self._buf.append(self._partial)
            self._partial = ""
        super().close()


class _DequeHandler(logging.Handler):
    """Logging handler that appends formatted records to a deque."""

    def __init__(self, buf: collections.deque) -> None:
        super().__init__(level=logging.INFO)
        self._buf = buf

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._buf.append(_ANSI_RE.sub("", self.format(record)))
        except Exception:
            pass


class CommandRunner:
    def __init__(self, portfolio: str | None = None) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._status: str = "idle"
        self._command: str | None = None
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._error: str | None = None
        self._portfolio = portfolio
        self._log_lines: collections.deque = collections.deque(maxlen=MAX_LOG_LINES)
        self._ticker: str | None = None
        self._report: str | None = None

    def start(self, command: str, config: dict, basket: str, ticker: str | None = None) -> dict:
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
            self._ticker = ticker
            self._report = None
            self._log_lines.clear()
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
                "report": self._report,
            }

    def log(self, since: int = 0) -> dict:
        with self._lock:
            lines = list(self._log_lines)
            return {"lines": lines[since:], "total": len(lines)}

    def _load_book(self):
        if self._portfolio == "tcbs":
            from tradingagents.dataflows.vendors import tcbs
            return tcbs.portfolio()
        return None

    def _find_report(self, config: dict, start_time: float) -> str | None:
        folder = config.get("final_reports_dir")
        if not folder:
            return None
        p = Path(folder)
        if not p.is_dir():
            return None
        newest = None
        for f in p.iterdir():
            is_report = (f.is_file() and f.suffix == ".md") or (f.is_dir() and (f / "_index.md").exists())
            if is_report and f.stat().st_mtime >= start_time:
                if newest is None or f.stat().st_mtime > newest.stat().st_mtime:
                    newest = f
        return newest.name if newest else None

    def _heartbeat(self, interval: int = 30) -> None:
        """Log a line every *interval* seconds so the UI knows the command is alive."""
        start = time.time()
        while self._status == "running":
            time.sleep(interval)
            if self._status != "running":
                break
            elapsed = int(time.time() - start)
            m, s = divmod(elapsed, 60)
            self._log_lines.append(f"⏳ Vẫn đang chạy… ({m}:{s:02d})")

    def _run(self, command: str, config: dict, basket: str) -> None:
        writer = _LogWriter(self._log_lines)
        start_time = time.time()
        hb = threading.Thread(target=self._heartbeat, daemon=True)
        hb.start()
        log_handler = _DequeHandler(self._log_lines)
        log_handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))
        root = logging.getLogger()
        prev_level = root.level
        if root.level > logging.INFO:
            root.setLevel(logging.INFO)
        root.addHandler(log_handler)
        self._log_lines.append(f"▶ Bắt đầu {command}…")
        try:
            def say(msg: str) -> None:
                self._log_lines.append(msg)

            with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
                if command == "morning":
                    from tradingagents import daily
                    result = daily.morning(config, basket, self._load_book(), progress=say)
                    say("viết báo cáo…")
                    daily.write_report(config, "morning", basket, result.day, daily.morning_parts(result))
                elif command == "evening":
                    from tradingagents import daily
                    result = daily.evening(config, basket, self._load_book(), progress=say)
                    say("viết báo cáo…")
                    daily.write_report(config, "evening", basket, result.day, daily.evening_parts(result))
                elif command == "collect":
                    from tradingagents import collect, rank
                    from tradingagents.dataflows.vendors import tcbs
                    try:
                        symbols = [r["symbol"] for r in tcbs.list_symbols(basket)]
                    except Exception:
                        symbols = []
                    symbols += [c for c in rank.held_codes(None) if c not in symbols]
                    collect.run(config, symbols)
                elif command == "research":
                    from cli.run import run_analysis
                    book = self._load_book()
                    run_analysis(
                        checkpoint=None, portfolio=book,
                        flags={"ticker": self._ticker,
                               "date": datetime.now().strftime("%Y-%m-%d"),
                               "analysts": "market,social,news,fundamentals",
                               "save": True, "show": False, "html": False, "pdf": False},
                    )
            report = self._find_report(config, start_time)
            with self._lock:
                self._status = "done"
                self._finished_at = datetime.now().strftime("%H:%M")
                self._report = report
        except Exception as exc:
            logger.exception("Command %s failed", command)
            with self._lock:
                self._status = "error"
                self._finished_at = datetime.now().strftime("%H:%M")
                self._error = str(exc)
        finally:
            root.removeHandler(log_handler)
            root.setLevel(prev_level)
            writer.close()

"""A PDF copy of the HTML report, for readers who want one file to send or print.

The HTML page already carries print styles (A4-friendly, page breaks before
each section, no navigation), so the PDF is that page printed. Two renderers
are known, tried in this order:

1. WeasyPrint, when the Python package is installed (``pip install weasyprint``;
   it needs Pango and Cairo on the machine).
2. A Chromium-family browser printing the page headless: Google Chrome,
   Chromium, Microsoft Edge or Brave, found on the PATH or in the usual
   places on macOS, Linux and Windows. ``TRADINGAGENTS_BROWSER`` names one
   explicitly.

Without either, no PDF is written and the run says so; the HTML and Markdown
reports are untouched. Nothing here raises into a run.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 120
INSTALL_HINT = ("no PDF renderer found: install Google Chrome, Chromium or Microsoft Edge, "
                "or `pip install weasyprint`; or point TRADINGAGENTS_BROWSER at a browser executable")

_BROWSER_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
                  "msedge", "brave-browser", "brave", "chrome")
_BROWSER_PATHS = {
    "darwin": (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    ),
    "linux": (
        "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser",
        "/usr/bin/microsoft-edge", "/snap/bin/chromium", "/usr/bin/brave-browser",
    ),
    "win32": (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ),
}


def find_browser() -> str | None:
    """A Chromium-family browser executable, or None."""
    named = os.environ.get("TRADINGAGENTS_BROWSER")
    if named:
        return named if os.path.isfile(named) else shutil.which(named)
    for name in _BROWSER_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for candidate in _BROWSER_PATHS.get(sys.platform, ()):
        if os.path.isfile(candidate):
            return candidate
    return None


def _weasyprint():
    try:
        import weasyprint
    except ImportError:
        return None
    return weasyprint


def find_renderer() -> tuple[str, str | None] | None:
    """``("weasyprint", None)`` or ``("browser", <path>)``, in that order; None without either."""
    if _weasyprint() is not None:
        return "weasyprint", None
    browser = find_browser()
    return ("browser", browser) if browser else None


def _print_with_browser(browser: str, html_path: Path, pdf_path: Path, timeout: float) -> str | None:
    """Print the page headless; returns None on success, else the reason."""
    with tempfile.TemporaryDirectory(prefix="tradingagents-print-") as profile:
        command = [
            browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            f"--user-data-dir={profile}", "--no-pdf-header-footer", f"--print-to-pdf={pdf_path}",
            "--virtual-time-budget=5000", html_path.resolve().as_uri(),
        ]
        try:
            run = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"{type(exc).__name__} running {Path(browser).name}"
        if run.returncode != 0:
            tail = (run.stderr or run.stdout or "").strip().splitlines()[-1:] or [""]
            return f"{Path(browser).name} exited {run.returncode}: {tail[0][:200]}"
    return None


def render_pdf(html_path, pdf_path=None, timeout: float = TIMEOUT_SECONDS) -> tuple[Path | None, str | None]:
    """Write the PDF beside the HTML page (or at ``pdf_path``).

    Returns ``(path, None)`` when written, else ``(None, reason)``. Never raises:
    a PDF is a convenience copy, and a run with its reports saved is complete
    without it.
    """
    html_path = Path(html_path)
    pdf_path = Path(pdf_path) if pdf_path else html_path.with_suffix(".pdf")
    if not html_path.is_file():
        return None, f"HTML report not found at {html_path}"
    renderer = find_renderer()
    if renderer is None:
        return None, INSTALL_HINT
    kind, browser = renderer
    try:
        if kind == "weasyprint":
            _weasyprint().HTML(filename=str(html_path)).write_pdf(str(pdf_path))
            reason = None
        else:
            reason = _print_with_browser(browser, html_path, pdf_path, timeout)
    except Exception as exc:  # noqa: BLE001 — a renderer's failure is reported, never raised into a run
        reason = f"{type(exc).__name__}: {exc}"
    if reason is None and pdf_path.is_file() and pdf_path.stat().st_size > 0:
        return pdf_path, None
    pdf_path.unlink(missing_ok=True)
    reason = reason or "the renderer wrote no file"
    logger.warning("PDF report not written: %s", reason)
    return None, reason

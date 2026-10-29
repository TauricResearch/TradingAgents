"""Reusable report-tree writer shared by the CLI and the programmatic API.

Writes a run's per-section markdown (analysts, research, trading, risk,
portfolio) plus a consolidated ``complete_report.md`` under ``save_path``. The
CLI and ``TradingAgentsGraph.save_reports`` both call this, so a headless / API
run produces the same on-disk report tree a CLI run does.
"""

from datetime import datetime
from pathlib import Path

from tradingagents.agents.rating import run_rating
from tradingagents.dataflows.symbols import safe_ticker_component


def analyst_names(keys) -> list[str]:
    """The analysts as users select them: the sentiment analyst's key is "social"."""
    return ["sentiment" if key == "social" else key for key in keys or []]


def _header(ticker: str, final_state: dict, settings: dict | None) -> str:
    """The report's title and what produced it: analysis date, version, models, analysts, vendors."""
    lines = [f"# Trading Analysis Report: {ticker}", ""]
    if final_state.get("trade_date"):
        lines.append(f"- Analysis date: {final_state['trade_date']}")
    if final_state.get("final_trade_decision"):
        lines.append(f"- Rating: {run_rating(final_state)}")
    lines.append(f"- Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if settings:
        s = settings.get
        deep_provider = s("deep_think_provider") or s("llm_provider", "?")
        quick_provider = s("quick_think_provider") or s("llm_provider", "?")
        if deep_provider == quick_provider:
            models = f"{deep_provider}, deep {s('deep_think_llm', '?')}, quick {s('quick_think_llm', '?')}"
        else:   # each tier on its own provider (#1440)
            models = (f"deep {deep_provider} {s('deep_think_llm', '?')}, "
                      f"quick {quick_provider} {s('quick_think_llm', '?')}")
        lines.append(f"- TradingAgents {s('version', '?')}: {models}")
        lines.append(f"- Analysts: {', '.join(analyst_names(s('analysts')))}; "
                     f"research debate rounds {s('max_debate_rounds', '?')}, "
                     f"risk debate rounds {s('max_risk_discuss_rounds', '?')}")
        vendors = {**(s("data_vendors") or {}), **(s("tool_vendors") or {})}
        if vendors:
            lines.append("- Data vendors: " + ", ".join(f"{k} {v}" for k, v in vendors.items()))
    if final_state.get("memory_note"):
        lines.append(f"- Memory log: {final_state['memory_note']}")
    return "\n".join(lines) + "\n\n"


# The report's sections in order: (heading, folder, [(agent, file, state path)]).
_SECTIONS = (
    ("I. Analyst Team Reports", "1_analysts", (
        ("Market Analyst", "market.md", ("market_report",)),
        ("Sentiment Analyst", "sentiment.md", ("sentiment_report",)),
        ("News Analyst", "news.md", ("news_report",)),
        ("Fundamentals Analyst", "fundamentals.md", ("fundamentals_report",)),
    )),
    ("II. Research Team Decision", "2_research", (
        ("Bull Researcher", "bull.md", ("investment_debate_state", "bull_history")),
        ("Bear Researcher", "bear.md", ("investment_debate_state", "bear_history")),
        ("Research Manager", "manager.md", ("investment_plan",)),
    )),
    ("III. Trading Team Plan", "3_trading", (
        ("Trader", "trader.md", ("trader_investment_plan",)),
    )),
    ("IV. Risk Management Team Decision", "4_risk", (
        ("Aggressive Analyst", "aggressive.md", ("risk_debate_state", "aggressive_history")),
        ("Conservative Analyst", "conservative.md", ("risk_debate_state", "conservative_history")),
        ("Neutral Analyst", "neutral.md", ("risk_debate_state", "neutral_history")),
    )),
    ("V. Portfolio Manager Decision", "5_portfolio", (
        ("Portfolio Manager", "decision.md", ("final_trade_decision",)),
    )),
)


def _report_parts(final_state: dict) -> list[tuple[str, str, list[tuple[str, str, str]]]]:
    """The sections with something to say: (heading, folder, [(agent, file, text)])."""
    parts = []
    for heading, folder, agents in _SECTIONS:
        written = []
        for agent, filename, path in agents:
            value = final_state
            for key in path:
                value = (value or {}).get(key)
            if value:
                written.append((agent, filename, value))
        if written:
            parts.append((heading, folder, written))
    return parts


def write_report_tree(final_state: dict, ticker: str, save_path, settings: dict | None = None,
                      html: bool = True, pdf: bool = True) -> Path:
    """Save a completed run's reports to ``save_path``; return the complete-report path.

    ``settings`` (``TradingAgentsGraph.run_settings()``) adds what produced the run
    to the report's header. ``html`` also writes ``complete_report.html``, one
    self-contained page of the same report (#1419); ``pdf`` prints that page to
    ``complete_report.pdf`` when a renderer is there (see ``report_pdf``). Why a
    PDF was not written is left in ``pdf_report_note`` on the result's path via
    ``last_pdf_note()``.
    Reusing a directory replaces the generated report files, removing sections
    absent from this run and a disabled HTML page or PDF. Other files and
    directories are kept.
    """
    save_path = Path(save_path)
    save_path.mkdir(parents=True, exist_ok=True)
    parts = _report_parts(final_state)
    for _heading, folder, written in parts:
        (save_path / folder).mkdir(exist_ok=True)
        for _agent, filename, text in written:
            (save_path / folder / filename).write_text(text, encoding="utf-8")

    (save_path / "complete_report.md").write_text(
        complete_report_markdown(final_state, ticker, settings, parts), encoding="utf-8"
    )
    global _last_pdf_note
    _last_pdf_note = None
    if html:
        from tradingagents.report_html import render_report

        page = save_path / "complete_report.html"
        page.write_text(render_report(ticker, final_state, settings, parts), encoding="utf-8")
        if pdf:
            from tradingagents.report_pdf import render_pdf

            _written, _last_pdf_note = render_pdf(page)
        else:
            page.with_suffix(".pdf").unlink(missing_ok=True)
    else:
        (save_path / "complete_report.html").unlink(missing_ok=True)
        (save_path / "complete_report.pdf").unlink(missing_ok=True)
        if pdf:
            _last_pdf_note = "the PDF is printed from the HTML page, which was not written"

    # Reconcile only the filenames owned by this writer; never clear the tree,
    # since callers may keep notes or other artifacts alongside the reports.
    current_files = {
        (folder, filename)
        for _heading, folder, written in parts
        for _agent, filename, _text in written
    }
    for _heading, folder, agents in _SECTIONS:
        for _agent, filename, _path in agents:
            if (folder, filename) not in current_files:
                (save_path / folder / filename).unlink(missing_ok=True)
    return save_path / "complete_report.md"


def complete_report_markdown(final_state: dict, ticker: str, settings: dict | None = None, parts=None) -> str:
    """The consolidated report: the header, then every section with its agents' reports."""
    sections = []
    for heading, _folder, written in _report_parts(final_state) if parts is None else parts:
        content = "\n\n".join(f"### {agent}\n{text}" for agent, _filename, text in written)
        sections.append(f"## {heading}\n\n{content}")
    return _header(ticker, final_state, settings) + "\n\n".join(sections)


def save_final_report(final_state: dict, ticker: str, dest_dir, settings: dict | None = None,
                      generated: datetime | None = None) -> Path | None:
    """Write the run's complete report into ``dest_dir`` as <ticker>_<YYYY-MM-DD>_<HH-MM-SS>.md.

    One flat folder of every run's final report, for a folder watcher (DocGraph)
    to index and for later runs of the ticker to read back. It only adds: a name
    already there is never overwritten. Returns the file written, or None.
    """
    dest_dir = Path(dest_dir).expanduser()
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = (generated or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    dest = dest_dir / f"{safe_ticker_component(ticker)}_{stamp}.md"
    if dest.exists():
        return None
    dest.write_text(complete_report_markdown(final_state, ticker, settings), encoding="utf-8")
    return dest


_last_pdf_note: str | None = None


def last_pdf_note() -> str | None:
    """Why the last ``write_report_tree`` wrote no PDF, or None when it did or was not asked to."""
    return _last_pdf_note

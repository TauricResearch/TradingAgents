"""DocGraph recall: every run's full analysis kept in a DocGraph server and searched by meaning.

The memory log keeps each decision and the lesson its outcome taught. DocGraph
(a local RAG server, ``docgraph serve``) keeps the whole analysis behind it: the analysts' reports, the research plan, the trader's plan
and the decision. A run publishes its analysis when it ends, and the next run of
the same ticker reads the passages of earlier analyses closest to the question,
each marked with its date and, once settled, its outcome.

With ``final_reports_dir`` set, every run writes its complete report there (see
``reporting.save_final_report``) and a DocGraph folder watcher indexes it; the
next run reads its track record (rating, summary and outcome per earlier
analysis date) straight from those files, and passages from DocGraph. Without
it, runs are published to DocGraph over HTTP and read back by their tags.

Passages are off unless ``docgraph_url`` is set. A server that is down never
stops a run: recall returns nothing and publishing is skipped with a warning.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import requests

from tradingagents.agents.rating import parse_rating
from tradingagents.dataflows.symbols import safe_ticker_component

logger = logging.getLogger(__name__)

# The sections of a run's state that make up its analysis, in reading order.
_SECTIONS = (
    ("final_trade_decision", "Portfolio Manager decision"),
    ("investment_plan", "Research Manager plan"),
    ("trader_investment_plan", "Trader plan"),
    ("market_report", "Market analysis"),
    ("fundamentals_report", "Fundamentals analysis"),
    ("news_report", "News analysis"),
    ("sentiment_report", "Sentiment analysis"),
)

_DATE_TAG = re.compile(r"^date:(\d{4}-\d{2}-\d{2})$")
_STATE_LOG = re.compile(r"^full_states_log_(\d{4}-\d{2}-\d{2})\.json$")
_REPORT_HEADER = re.compile(r"^- (Analysis date|Rating|Generated): (.+)$", re.M)
_PM_SECTION = re.compile(r"^## V\. Portfolio Manager Decision\s*(?:### Portfolio Manager\s*)?", re.M)
_SUMMARY = re.compile(r"\*\*Executive Summary\*\*:?\s*(.+?)(?=\n\s*\n|\n\*\*|\Z)", re.S)
_SUMMARY_CHARS = 700
# A watched report is chunked by section, and one chunk can be a whole debate turn.
_PASSAGE_CHARS = 1200


def saved_reports(reports_dir, ticker: str, before: str) -> list[dict]:
    """This ticker's final reports in ``reports_dir`` analysed before ``before``, oldest first.

    Each is {date, rating, generated, filename, decision}; the dates come from the
    report header, so a backtest never reads an analysis of its own future.
    """
    reports = []
    for path in sorted(Path(reports_dir).expanduser().glob(f"{safe_ticker_component(ticker)}_*.md")):
        text = path.read_text(encoding="utf-8")
        head = {k: v.strip() for k, v in _REPORT_HEADER.findall(text[:2000])}
        date = head.get("Analysis date", "")
        if not date or date >= str(before):
            continue
        pm = _PM_SECTION.search(text)
        reports.append({"date": date, "rating": head.get("Rating", "n/a"), "generated": head.get("Generated", ""),
                        "filename": path.name, "decision": text[pm.end():].strip() if pm else ""})
    return sorted(reports, key=lambda r: (r["date"], r["generated"]))


def _summary(decision: str) -> str:
    m = _SUMMARY.search(decision)
    return _clip(" ".join((m.group(1) if m else decision).split()), _SUMMARY_CHARS)


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


def render_analysis(state: dict) -> str:
    """One run's analysis as a markdown document, from a final state or its saved JSON log."""
    ticker = state["company_of_interest"]
    date = str(state["trade_date"])
    rating = state.get("final_rating") or parse_rating(state.get("final_trade_decision") or "")
    parts = [f"# {ticker} analysis of {date}", f"Ticker: {ticker}. Analysis date: {date}. Rating: {rating}."]
    for key, title in _SECTIONS:
        text = (state.get(key) or "").strip()
        if text:
            parts.append(f"## {title}\n\n{text}")
    return "\n\n".join(parts) + "\n"


class DocgraphMemory:
    """Publishes run analyses to a DocGraph server and recalls past ones."""

    def __init__(self, config: dict | None = None):
        cfg = config or {}
        self.url = (cfg.get("docgraph_url") or "").rstrip("/")
        self.folder = cfg.get("docgraph_folder") or "tradingagents"
        self.top_k = int(cfg.get("docgraph_top_k") or 6)
        self.timeout = float(cfg.get("docgraph_timeout") or 15)
        self.reports_dir = cfg.get("final_reports_dir")
        self.track_record_size = int(cfg.get("docgraph_track_record") or 5)

    @property
    def enabled(self) -> bool:
        return bool(self.url)

    # --- Write ---

    @staticmethod
    def filename(ticker: str, trade_date: str) -> str:
        return f"{safe_ticker_component(ticker)}_{trade_date}.md"

    def publish(self, state: dict, replace: bool = True) -> str | None:
        """Index one run's analysis; a re-run of the same ticker and date replaces the old one.

        Returns the new document id, or None when disabled or already indexed
        (``replace=False``). Indexing finishes in the background on the server.
        """
        if not self.enabled:
            return None
        ticker, date = state["company_of_interest"], str(state["trade_date"])
        name = self.filename(ticker, date)
        existing = [d for d in self._list() if d.get("filename") == name]
        if existing and not replace:
            return None
        for doc in existing:
            requests.delete(f"{self.url}/api/documents/{doc['id']}", timeout=self.timeout).raise_for_status()
        rating = state.get("final_rating") or parse_rating(state.get("final_trade_decision") or "")
        tags = [ticker, f"date:{date}", f"rating:{rating}"]
        resp = requests.post(
            f"{self.url}/api/documents",
            files={"file": (name, render_analysis(state).encode("utf-8"), "text/markdown")},
            data={"folder": self.folder, "tags": ",".join(tags)},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json().get("doc_id")

    def sync_logs(self, results_dir: str | Path, replace: bool = False) -> tuple[int, int]:
        """Index every saved run under ``results_dir`` (``<ticker>/TradingAgentsStrategy_logs``).

        For analyses made before DocGraph was set up. Runs already indexed are
        skipped unless ``replace``. Returns (published, skipped).
        """
        published = skipped = 0
        for path in sorted(Path(results_dir).expanduser().glob("*/TradingAgentsStrategy_logs/full_states_log_*.json")):
            if not _STATE_LOG.match(path.name):
                continue
            state = json.loads(path.read_text(encoding="utf-8"))
            if not state.get("final_trade_decision"):
                skipped += 1
                continue
            if self.publish(state, replace=replace):
                published += 1
            else:
                skipped += 1
        return published, skipped

    # --- Read ---

    def recall(self, ticker: str, trade_date: str, query: str | None = None,
               log_entries: list[dict] | None = None, as_of: str | None = None) -> str:
        """Passages from this ticker's analyses dated before ``trade_date``, for agent prompts.

        Only analyses made before the trade date are read, so a backtest never
        sees its own future. Each analysis is headed by its date, its rating and,
        when ``log_entries`` (the memory log) holds its settled outcome known by
        ``as_of``, the return it made.
        """
        if not self.enabled:
            return ""
        query = query or (f"{ticker} investment thesis, key assumptions, key risks, price target, catalysts. "
                          f"{ticker} luận điểm đầu tư, giả định chính, rủi ro, giá mục tiêu, cắt lỗ, chất xúc tác")
        if self.reports_dir:
            # The watcher indexes files untagged: tell this ticker's earlier reports by name.
            dates = {r["filename"]: r["date"] for r in saved_reports(self.reports_dir, ticker, trade_date)}
            if not dates:
                return ""
            body = {"query": query, "top_k": self.top_k * 5}
        else:
            dates = None
            body = {"query": query, "tags": [ticker], "folder": self.folder, "top_k": self.top_k * 3}
        resp = requests.post(f"{self.url}/api/search", json=body, timeout=self.timeout)
        resp.raise_for_status()

        by_date: dict[str, list[str]] = {}
        for hit in resp.json().get("results", []):
            if dates is not None:
                date = dates.get(hit.get("filename"))
            else:
                date = next((m.group(1) for t in hit.get("tags") or [] if (m := _DATE_TAG.match(t))), None)
            if date is None or date >= str(trade_date):
                continue
            if sum(len(v) for v in by_date.values()) >= self.top_k:
                break
            text = _clip(hit.get("text", "").strip(), _PASSAGE_CHARS)
            by_date.setdefault(date, [])
            if text and text not in by_date[date]:
                by_date[date].append(text)
        if not by_date:
            return ""

        outcomes = self._outcomes(ticker, log_entries or [], as_of)
        parts = []
        for date in sorted(by_date, reverse=True):
            parts.append(f"[{ticker} analysis of {date} | {outcomes.get(date, 'outcome not yet known')}]")
            parts.extend(by_date[date])
        return "\n\n".join(parts)

    def track_record(self, ticker: str, trade_date: str, log_entries: list[dict] | None = None,
                     as_of: str | None = None) -> str:
        """This ticker's latest calls before ``trade_date``, read from ``final_reports_dir``.

        One line per analysis date (its latest report): the rating, the Portfolio
        Manager's summary and, when the memory log has settled it by ``as_of``, the
        return it made and the lesson drawn. Needs no server; empty when off.
        """
        if not self.reports_dir:
            return ""
        latest = {r["date"]: r for r in saved_reports(self.reports_dir, ticker, trade_date)}
        if not latest:
            return ""
        settled = self._settled(ticker, log_entries or [], as_of)
        parts = []
        for date in sorted(latest, reverse=True)[: self.track_record_size]:
            r, e = latest[date], settled.get(date)
            outcome = (f"then {e['raw']} raw, {e['alpha'] or 'n/a'} alpha over {e['holding'] or 'n/a'}"
                       if e else "outcome not yet known")
            lines = [f"[{date} | rated {r['rating']} | {outcome}]", f"Summary: {_summary(r['decision'])}"]
            if e and e.get("reflection"):
                lines.append(f"Lesson: {' '.join(e['reflection'].split())}")
            parts.append("\n".join(lines))
        return "\n\n".join(parts)

    @staticmethod
    def _settled(ticker: str, entries: list[dict], as_of: str | None) -> dict[str, dict]:
        out = {}
        for e in entries:
            if e.get("ticker") != ticker or e.get("pending"):
                continue
            if as_of is not None and not (e.get("resolved") and e["resolved"] <= as_of):
                continue
            out[e["date"]] = e
        return out

    @classmethod
    def _outcomes(cls, ticker: str, entries: list[dict], as_of: str | None) -> dict[str, str]:
        return {date: (f"rated {e['rating']}, then {e['raw']} raw, "
                       f"{e['alpha'] or 'n/a'} alpha over {e['holding'] or 'n/a'}")
                for date, e in cls._settled(ticker, entries, as_of).items()}

    def _list(self) -> list[dict]:
        resp = requests.get(f"{self.url}/api/documents", params={"folder": self.folder}, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

"""Brokers' research reports as notes the rankings read.

Vietnamese brokers (Vietcap, SSI Research, VNDIRECT, MBS, KBSV, BSC, TCBS and others)
publish their company, sector and strategy reports as PDFs. Drop them into
``<research_dir>/inbox`` and ``tradingagents research-ingest`` reads each one, has a
quick model take out what it says (the broker, the date, each listing's rating and
target price, the market view, the thesis and the risks), and keeps:

- a note per report as markdown in ``<research_dir>/reports`` (with the report's text,
  for a DocGraph folder watcher to index),
- every note in ``<research_dir>/index.json``, which the rankings read without a server,
- the original moved to ``<research_dir>/archive``.

A ranking reads, for each listing, the latest call of each broker dated before its
day (point in time), with the target's distance from today's price; the Market
Strategist reads the strategy reports of the last month; the morning check names the
reports ingested since the last morning about a listing held or planned.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from tradingagents.agents.context import get_language_instruction
from tradingagents.agents.structured import NO_EXTERNAL_TOOLS

logger = logging.getLogger(__name__)

SUFFIXES = (".pdf", ".md", ".txt")
_PROMPT_CHARS = 40_000       # what the model reads of a report: the first pages carry the calls
_KEEP_CHARS = 60_000         # what the note keeps of the text, for DocGraph
_MIN_CHARS = 200             # less than this is a scanned PDF with no text layer
CALL_DAYS = 180              # a broker's call older than this is not read as current
MARKET_DAYS = 30


class StockCall(BaseModel):
    symbol: str = Field(description="The listing's exchange code, e.g. HPG")
    rating: Literal["buy", "outperform", "hold", "underperform", "sell", "n/a"] = Field(
        description="The broker's rating, mapped: Mua/Buy/Add -> buy; Khả quan/Outperform/Overweight -> outperform; "
                    "Trung lập/Nắm giữ/Hold/Neutral -> hold; Kém khả quan/Underperform/Reduce -> underperform; "
                    "Bán/Sell -> sell; none given -> n/a")
    target_price: float | None = Field(default=None, description="The 12-month target price in VND (a full price, "
                                                                 "e.g. 32500, not 32.5); null when none")
    price_at_report: float | None = Field(default=None, description="The price the report quotes, in VND; null when none")


class ResearchNote(BaseModel):
    broker: str = Field(description="The broker that wrote it, short name, e.g. Vietcap, SSI, VNDIRECT, TCBS")
    report_date: str = Field(description="The report's date, YYYY-MM-DD")
    kind: Literal["company", "sector", "market", "macro", "other"] = Field(
        description="company: about one listing; sector: an industry; market: strategy or market outlook; macro")
    title: str
    calls: list[StockCall] = Field(default_factory=list, description="Every listing it rates, with its target")
    market_view: str = Field(default="", description="For a market or macro report: its view of the market, with "
                                                     "its VN-Index target or range and timing; empty otherwise")
    thesis: str = Field(description="Three to five sentences: what it argues, with its numbers")
    risks: list[str] = Field(default_factory=list, description="Up to four risks it names")


def research_dir(config: dict) -> Path:
    """``research_dir`` (the default config puts it at ~/.tradingagents/research), else a folder in ``results_dir``."""
    given = config.get("research_dir")
    return Path(given).expanduser() if given else Path(config["results_dir"]).expanduser() / "research"


# --- reading a report ---------------------------------------------------------------------------

def read_text(path: Path) -> str:
    """A report's text: a PDF's text layer (pypdf), or a markdown or text file as it is."""
    if path.suffix.lower() != ".pdf":
        return path.read_text(encoding="utf-8", errors="replace")
    try:
        from pypdf import PdfReader
    except ImportError:
        raise RuntimeError('reading PDFs needs pypdf: pip install "tradingagents[research]"') from None
    return "\n\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


def extract(llm, text: str, filename: str) -> ResearchNote | None:
    """What a report says, as a note; None when the model's answer cannot be read."""
    from tradingagents.rank import ask_model

    prompt = f"""You read a Vietnamese broker's research report (file "{filename}") and take out what it says.
Fill every field from the report only: the broker, its date, the kind of report, each listing it rates with
its rating and 12-month target price in VND, the market view for a strategy or macro report, the thesis in
three to five sentences with its numbers, and the risks it names. Prices in Vietnamese reports are often
written in thousands ("32,5" or "32.5 nghìn đồng"): give full VND (32500).

The report:
{text[:_PROMPT_CHARS]}

{NO_EXTERNAL_TOOLS}""" + get_language_instruction()
    return ask_model(llm, prompt, ResearchNote, "Research Note")


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")[:40] or "report"


def render(note: ResearchNote, text: str, source: str) -> str:
    """The note as markdown: a header the rankings and DocGraph can read, then the report's text."""
    calls = [f"| {c.symbol} | {c.rating} | {'n/a' if c.target_price is None else f'{c.target_price:,.0f}'} |"
             for c in note.calls]
    lines = [f"# Research: {note.title}", "", f"- Broker: {note.broker}", f"- Report date: {note.report_date}",
             f"- Kind: {note.kind}", f"- Symbols: {', '.join(c.symbol for c in note.calls) or 'n/a'}",
             f"- Source file: {source}", ""]
    if calls:
        lines += ["| Symbol | Rating | Target (VND) |", "|---|---|---|", *calls, ""]
    if note.market_view:
        lines += [f"**Market view**: {note.market_view}", ""]
    lines += [f"**Thesis**: {note.thesis}", ""]
    if note.risks:
        lines += ["**Risks**: " + "; ".join(note.risks), ""]
    lines += ["## Report text", "", text[:_KEEP_CHARS]]
    return "\n".join(lines)


def _valid_date(value: str, fallback: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return fallback


# --- the index ----------------------------------------------------------------------------------

def load_notes(config: dict) -> list[dict]:
    path = research_dir(config) / "index.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    except (OSError, ValueError) as exc:
        logger.warning("Research index unreadable: %s", exc)
        return []


def _save_notes(config: dict, notes: list[dict]) -> None:
    path = research_dir(config) / "index.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")


def ingest(config: dict, llm=None, inbox: Path | None = None) -> list[tuple[str, ResearchNote | None, str]]:
    """Read every report in the inbox into a note; returns ``(file, note, problem)`` for each,
    ``problem`` empty when it was ingested. A report that cannot be read stays in the inbox."""
    root = research_dir(config)
    inbox = Path(inbox).expanduser() if inbox else root / "inbox"
    files = sorted(p for p in inbox.glob("*") if p.is_file() and p.suffix.lower() in SUFFIXES) if inbox.is_dir() else []
    if not files:
        return []
    if llm is None:
        from tradingagents.llm_clients import create_tier_client

        llm = create_tier_client(config, "quick").get_llm()
    notes, out = load_notes(config), []
    for path in files:
        try:
            text = read_text(path)
        except Exception as exc:  # noqa: BLE001 — one unreadable file does not stop the rest
            out.append((path.name, None, f"unreadable: {exc}"))
            continue
        if len(text.strip()) < _MIN_CHARS:
            out.append((path.name, None, "no text layer (a scanned PDF?)"))
            continue
        note = extract(llm, text, path.name)
        if note is None:
            out.append((path.name, None, "the model's answer could not be read"))
            continue
        fallback = date.fromtimestamp(path.stat().st_mtime).isoformat()
        note = note.model_copy(update={
            "report_date": _valid_date(note.report_date, fallback),
            "calls": [c.model_copy(update={"symbol": c.symbol.upper().removesuffix(".VN")}) for c in note.calls]})
        stem = f"{note.report_date}_{_slug(note.broker)}_{_slug('-'.join(c.symbol for c in note.calls) or note.kind)}"
        md = root / "reports" / f"{stem}.md"
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(render(note, text, path.name), encoding="utf-8")
        archive = root / "archive" / path.name
        archive.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(archive))
        notes.append({**note.model_dump(), "source": path.name, "note": md.name,
                      "ingested_at": datetime.now().isoformat(timespec="seconds")})
        out.append((path.name, note, ""))
    _save_notes(config, notes)
    return out


# --- what the rankings read ----------------------------------------------------------------------

def calls_for(config: dict, symbol: str, as_of: str, days: int = CALL_DAYS) -> list[dict]:
    """Each broker's latest call on the listing dated on or before ``as_of`` and within ``days``,
    newest first: ``{broker, date, rating, target_price, title}``."""
    floor = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
    latest: dict[str, dict] = {}
    for n in sorted(load_notes(config), key=lambda n: n["report_date"]):
        if not floor <= n["report_date"] <= as_of:
            continue
        for c in n.get("calls") or []:
            if c["symbol"] == symbol.upper():
                latest[n["broker"]] = {"broker": n["broker"], "date": n["report_date"], "rating": c["rating"],
                                       "target_price": c.get("target_price"), "title": n["title"]}
    return sorted(latest.values(), key=lambda c: c["date"], reverse=True)


def broker_views(config: dict, symbol: str, as_of: str, price_vnd: float | None = None) -> str:
    """The brokers' current calls on the listing, one line each, with the consensus and the mean
    target's distance from ``price_vnd``; empty when no broker has a call."""
    calls = calls_for(config, symbol, as_of)
    if not calls:
        return ""

    def upside(target):
        return f" ({target / price_vnd - 1:+.0%} from {price_vnd:,.0f})" if target and price_vnd else ""

    lines = [f"- {c['broker']} {c['date']}: {c['rating']}"
             + (f", target {c['target_price']:,.0f}{upside(c['target_price'])}" if c["target_price"] else "")
             for c in calls]
    counts: dict[str, int] = {}
    for c in calls:
        counts[c["rating"]] = counts.get(c["rating"], 0) + 1
    targets = [c["target_price"] for c in calls if c["target_price"]]
    mean = sum(targets) / len(targets) if targets else None
    head = (f"Brokers' calls on {symbol} ({len(calls)}): " + ", ".join(f"{n} {r}" for r, n in counts.items())
            + (f"; mean target {mean:,.0f}{upside(mean)}" if mean else ""))
    return head + "\n" + "\n".join(lines)


def market_reports(config: dict, as_of: str, days: int = MARKET_DAYS, limit: int = 5) -> str:
    """The brokers' market and macro views of the last ``days`` before ``as_of``, newest first."""
    floor = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
    picked = [n for n in load_notes(config)
              if floor <= n["report_date"] <= as_of and (n["kind"] in ("market", "macro") or n.get("market_view"))]
    picked.sort(key=lambda n: n["report_date"], reverse=True)
    return "\n".join(f"- {n['broker']} {n['report_date']}, {n['title']}: {n.get('market_view') or ''} {n['thesis']}".strip()
                     for n in picked[:limit])


def new_since(config: dict, since: str | None, symbols: list[str]) -> list[dict]:
    """The notes ingested after ``since`` (an ISO time; every note when None) that rate one of
    ``symbols`` or read the market."""
    wanted = {s.upper() for s in symbols}
    return [n for n in load_notes(config)
            if (since is None or n.get("ingested_at", "") > since)
            and (n["kind"] in ("market", "macro") or wanted & {c["symbol"] for c in n.get("calls") or []})]

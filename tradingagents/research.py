"""Brokers' research reports as notes the rankings read.

Vietnamese brokers (Vietcap, SSI Research, VNDIRECT, MBS, KBSV, BSC, TCBS and others)
publish their company, sector and strategy reports as PDFs. Drop them into
``<research_dir>/inbox``, or pass their links with ``--url``, and
``tradingagents research-ingest`` reads each one, has a quick model take out what it
says (the broker, the date, each listing's rating and target price, the listings it
discusses without rating them, the market view, the thesis and the risks), and keeps:

- a note per report as markdown in ``<research_dir>/reports`` (with the report's text,
  for a DocGraph folder watcher to index),
- every note in ``<research_dir>/index.json``, which the rankings read without a server,
- the original moved to ``<research_dir>/archive``.

A ranking reads, for each listing, the latest call of each broker dated before its
day (point in time), with the target's distance from today's price, the report's thesis
and risks, and what sector reports say of it; the Market Strategist reads the strategy
and sector reports of the last month; the morning check names the reports ingested since
the last morning about a listing held or planned.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import unescape
from pathlib import Path, PurePosixPath
from typing import Literal
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

import requests
from pydantic import BaseModel, Field

from tradingagents import tracing
from tradingagents.agents.context import get_language_instruction
from tradingagents.agents.structured import NO_EXTERNAL_TOOLS
from tradingagents.dataflows.files import write_json

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 2
SUFFIXES = (".pdf", ".md", ".txt")
_PROMPT_CHARS = 80_000       # what the model reads of a report: a sector report's comparisons come late
_KEEP_CHARS = 120_000        # what the note keeps of the text, for DocGraph
_MIN_CHARS = 200             # less than this is a scanned PDF with no text layer
_VIEW_CHARS = 900            # what a card reads of a report's thesis
_MAX_DOWNLOAD = 60 * 1024 * 1024
_SYMBOL = re.compile(r"[A-Z0-9]{3,5}")
_TRACKED_LINK = re.compile(r"^https?://[^/]*\.awstrack\.me/L0/([^/]+)")   # an email's click tracker around the link
LISTING_URL = "https://www.tcbs.com.vn/thong-tin/bao-cao-phan-tich/"
_LISTING_FILE = re.compile(r"^\d{8}_([A-Z0-9]{3,4})_")   # 20261103_HPG_Bao_cao...pdf
_NOT_LISTINGS = {"TPVN"}     # TCBS's name for its bond market report
# A broker's view of its own group is not independent: (words in its name, the listings of the group).
_RELATED = ((("TCBS", "TECHCOM"), {"TCB", "TCX"}),)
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


class StockMention(BaseModel):
    symbol: str = Field(description="The listing's exchange code, e.g. SSI")
    view: str = Field(description="One sentence: what the report says of it, with its numbers")


class ResearchNote(BaseModel):
    broker: str = Field(description="The broker that wrote it, short name, e.g. Vietcap, SSI, VNDIRECT, TCBS")
    report_date: str = Field(description="The report's date, YYYY-MM-DD")
    kind: Literal["company", "sector", "market", "macro", "other"] = Field(
        description="company: about one listing; sector: an industry; market: strategy or market outlook; macro")
    title: str
    calls: list[StockCall] = Field(default_factory=list, description="Every listing it rates, with its target")
    mentions: list[StockMention] = Field(default_factory=list, description="Up to 12 listings it discusses by name "
                                                                           "without rating them, such as a sector "
                                                                           "report's comparisons; none in calls")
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
    """A report's text: a PDF's text layer (pdfplumber), or a markdown or text file as it is."""
    if path.suffix.lower() != ".pdf":
        return path.read_text(encoding="utf-8", errors="replace")
    try:
        import pdfplumber
    except ImportError:
        raise RuntimeError('reading PDFs needs pdfplumber: pip install "tradingagents[research]"') from None
    logging.getLogger("pdfminer").setLevel(logging.ERROR)   # else a warning per font it cannot measure
    with pdfplumber.open(path) as pdf:
        text = "\n\n".join(page.extract_text() or "" for page in pdf.pages)
    return unicodedata.normalize("NFC", text)


def extract(llm, text: str, filename: str) -> ResearchNote | None:
    """What a report says, as a note; None when the model's answer cannot be read."""
    from tradingagents.agents.structured import ask_model

    prompt = f"""You read a Vietnamese broker's research report (file "{filename}") and take out what it says.
Fill every field from the report only: the broker, its date, the kind of report, each listing it rates with
its rating and 12-month target price in VND, the listings it discusses by name without rating them with one
sentence each, the market view for a strategy or macro report, the thesis in three to five sentences with its
numbers, and the risks it names. A rating is a stance the report takes on the stock itself ("Trung lập", "phù hợp để tiếp tục nắm giữ"). A view of
the company's results or outlook ("đánh giá khả quan với kết quả kinh doanh") is not one unless the report also
says what to do with the stock: use what it says of the stock, else n/a. "buy" needs the word itself (Mua, Buy,
Add); "ưu tiên nắm giữ" or "đánh giá cao" is hold. Leave a target empty when the report gives none; never infer one.
Prices in Vietnamese reports are often written in thousands ("32,5" or "32.5 nghìn đồng"): give full VND (32500).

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
             f"- Kind: {note.kind}",
             f"- Symbols: {', '.join(c.symbol for c in [*note.calls, *note.mentions]) or 'n/a'}",
             f"- Source file: {source}", ""]
    if calls:
        lines += ["| Symbol | Rating | Target (VND) |", "|---|---|---|", *calls, ""]
    if note.mentions:
        lines += [*(f"- {m.symbol}: {m.view}" for m in note.mentions), ""]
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
    write_json(research_dir(config) / "index.json", notes)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _archive(path: Path, root: Path, digest: str) -> None:
    """Move a report to the archive; an identical copy already there is dropped, and another
    report of the same name keeps both."""
    target = root / "archive" / path.name
    if target == path:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if _digest(target) == digest:
            path.unlink()
            return
        target = target.with_name(f"{path.stem}_{digest[:8]}{path.suffix}")
    shutil.move(str(path), str(target))


def _clean_note(note: ResearchNote, fallback_date: str) -> ResearchNote:
    calls = [c.model_copy(update={"symbol": c.symbol.upper().removesuffix(".VN")}) for c in note.calls]
    rated = {c.symbol for c in calls}
    mentions = [m.model_copy(update={"symbol": m.symbol.upper().removesuffix(".VN")}) for m in note.mentions]
    return note.model_copy(update={
        "report_date": _valid_date(note.report_date, fallback_date), "calls": calls,
        "mentions": [m for m in mentions if _SYMBOL.fullmatch(m.symbol) and m.symbol not in rated][:12]})


@tracing.run("research")
def ingest(config: dict, llm=None, inbox: Path | None = None, reread: bool = False,
           only: list[str] | None = None) -> list[tuple[str, ResearchNote | None, str]]:
    """Read every report in the inbox into a note; returns ``(file, note, problem)`` for each,
    ``problem`` empty when it was ingested. The index is written after each report, so a failure
    keeps what was read. A report that cannot be read stays where it is; one already read is
    not paid for twice. ``reread`` reads the archive again and replaces those reports' notes,
    for when the reading itself has improved; ``only`` keeps the files whose name holds one of
    its words."""
    root = research_dir(config)
    folder = root / "archive" if reread else (Path(inbox).expanduser() if inbox else root / "inbox")
    files = sorted(p for p in folder.glob("*") if p.is_file() and not p.name.startswith(".")) if folder.is_dir() else []
    if only:
        files = [p for p in files if any(word.upper() in p.name.upper() for word in only)]
    notes, out = load_notes(config), []
    for path in files:
        if path.suffix.lower() not in SUFFIXES:
            out.append((path.name, None, f"not read: only {', '.join(SUFFIXES)}"))
            continue
        digest = _digest(path)
        if not reread and any(n.get("sha256") == digest for n in notes):
            _archive(path, root, digest)
            out.append((path.name, None, "already read"))
            continue
        try:
            text = read_text(path)
        except Exception as exc:  # noqa: BLE001 — one unreadable file does not stop the rest
            out.append((path.name, None, f"unreadable: {exc}"))
            continue
        if len(text.strip()) < _MIN_CHARS:
            out.append((path.name, None, "no text layer (a scanned PDF?)"))
            continue
        if llm is None:
            from tradingagents.llm_clients import create_tier_client

            llm = create_tier_client(config, "quick").get_llm()
        try:
            note = extract(llm, text, path.name)
        except Exception as exc:  # noqa: BLE001 — a spent quota leaves the report for the next pass
            out.append((path.name, None, f"the model failed: {exc}"))
            continue
        if note is None:
            out.append((path.name, None, "the model's answer could not be read"))
            continue
        note = _clean_note(note, date.fromtimestamp(path.stat().st_mtime).isoformat())
        replaced = [n for n in notes if n.get("sha256") == digest or (not n.get("sha256") and n.get("source") == path.name)]
        notes = [n for n in notes if n not in replaced]
        stem = f"{note.report_date}_{_slug(note.broker)}_{_slug('-'.join(c.symbol for c in note.calls) or note.kind)}"
        if f"{stem}.md" in {n.get("note") for n in notes}:     # the same day's second report on the same names
            stem += f"_{digest[:8]}"
        md = root / "reports" / f"{stem}.md"
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(render(note, text, path.name), encoding="utf-8")
        for old in replaced:
            if old.get("note") and old["note"] != md.name:
                (root / "reports" / old["note"]).unlink(missing_ok=True)
        first_read = min((n["ingested_at"] for n in replaced if n.get("ingested_at")), default=None)
        notes.append({**note.model_dump(), "schema_version": SCHEMA_VERSION, "source": path.name, "sha256": digest,
                      "note": md.name, "ingested_at": first_read or datetime.now().isoformat(timespec="seconds")})
        _save_notes(config, notes)
        _archive(path, root, digest)
        out.append((path.name, note, ""))
    return out


# --- reports by link -----------------------------------------------------------------------------

def split_urls(values: list[str]) -> list[str]:
    """The links in what was pasted: one per value, or several separated by commas or spaces."""
    return [u for v in values for u in re.split(r"[,\s]+(?=https?://)", v.strip()) if u]


def clean_url(url: str) -> str:
    """The report's own link: an email tracker's wrapper taken off, and the utm_ parameters."""
    wrapped = _TRACKED_LINK.match(url)
    inner = unquote(wrapped.group(1)) if wrapped else url
    parts = urlsplit(inner)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return url
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def _fetch(url: str) -> tuple[bytes, str]:
    with requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60, stream=True) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_content(1 << 16):
            body += chunk
            if len(body) > _MAX_DOWNLOAD:
                raise ValueError(f"larger than {_MAX_DOWNLOAD // (1024 * 1024)} MB")
        return bytes(body), response.url


def _file_name(url: str) -> str:
    name = re.sub(r"[^\w.-]+", "_", unquote(PurePosixPath(urlsplit(url).path).name)).lstrip(".") or "report"
    return name if name.lower().endswith(".pdf") else f"{name}.pdf"


def download(url: str, folder: Path, fetch=None) -> tuple[Path | None, str]:
    """A report's PDF saved in ``folder``: ``(path, "")``, or ``(None, problem)``."""
    try:
        body, final = (fetch or _fetch)(clean_url(url))
    except Exception as exc:  # noqa: BLE001 — one dead link does not stop the rest
        return None, f"download failed: {exc}"
    if b"%PDF-" not in body[:1024]:
        return None, "not a PDF (the link may need signing in)"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / _file_name(final)
    if path.exists() and path.read_bytes() != body:
        path = path.with_name(f"{path.stem}_{hashlib.sha256(body).hexdigest()[:8]}.pdf")
    path.write_bytes(body)
    return path, ""


def fetch_urls(config: dict, urls: list[str], inbox: Path | None = None, fetch=None) -> list[tuple[str, None, str]]:
    """Download each link into the inbox, ready to read; returns the ones that failed, in the
    shape ``ingest`` reports."""
    folder = Path(inbox).expanduser() if inbox else research_dir(config) / "inbox"
    failed = []
    for url in split_urls(urls):
        path, problem = download(url, folder, fetch)
        if path is None:
            failed.append((clean_url(url), None, problem))
    return failed


# --- the broker's list of reports ----------------------------------------------------------------

@dataclass
class Scan:
    """One look at a broker's list: what it brought in, what it left out, what went wrong."""
    read: list[dict] = field(default_factory=list)       # {file, title, symbols}
    failed: list[dict] = field(default_factory=list)     # {file, problem}
    seen: int = 0                                        # already read, so not fetched again
    skipped: list[str] = field(default_factory=list)     # about listings neither in the basket nor held
    problem: str = ""                                    # the list itself could not be read


def listing_links(html: str, base: str = LISTING_URL) -> list[str]:
    """The list's PDF links, in the page's order (newest first)."""
    found = re.findall(r"""href\s*=\s*["']([^"']+?\.pdf(?:\?[^"']*)?)["']""", html, re.I)
    return list(dict.fromkeys(urljoin(base, unescape(link)) for link in found))


def _about(name: str) -> str | None:
    """The listing a report's file name says it is about; None for a market or sector report."""
    match = _LISTING_FILE.match(name)
    return match.group(1) if match and match.group(1) not in _NOT_LISTINGS else None


def scan_listing(config: dict, symbols: list[str], llm=None, fetch=None, url: str = LISTING_URL,
                 limit: int = 10) -> Scan:
    """Read what is new on a broker's list: a report on a listing of ``symbols``, and every market
    or sector report, at most ``limit``. One already read is known by its file name and is not
    fetched at all. A list that cannot be read is said so in ``problem``, with no retry."""
    result = Scan()
    try:
        body, _final = (fetch or _fetch)(url)
        links = listing_links(body.decode("utf-8", errors="replace"), url)
    except Exception as exc:  # noqa: BLE001 — the routine goes on and shows the gap
        result.problem = str(exc)
        return result
    if not links:
        result.problem = "the page lists no PDF"
        return result
    known = {n.get("source") for n in load_notes(config)}
    wanted, upper = [], {s.upper() for s in symbols}
    for link in links:
        name = _file_name(link)
        about = _about(name)
        if name in known:
            result.seen += 1
        elif about is not None and about not in upper:
            result.skipped.append(about)
        else:
            wanted.append(link)
    folder = research_dir(config) / "scan"
    for link in wanted[:limit]:
        _path, problem = download(link, folder, fetch)
        if problem:
            result.failed.append({"file": _file_name(link), "problem": problem})
    for name, note, problem in ingest(config, llm=llm, inbox=folder):
        if note is None:
            result.failed.append({"file": name, "problem": problem})
        else:
            result.read.append({"file": name, "title": note.title,
                                "symbols": [c.symbol for c in note.calls] + [m.symbol for m in note.mentions]})
    return result


# --- what the rankings read ----------------------------------------------------------------------

def calls_for(config: dict, symbol: str, as_of: str, days: int = CALL_DAYS) -> list[dict]:
    """Each broker's latest call on the listing dated before ``as_of`` and within ``days``,
    newest first: ``{broker, date, rating, target_price, title, thesis, risks}``."""
    floor = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
    latest: dict[str, dict] = {}
    for n in sorted(load_notes(config), key=lambda n: n["report_date"]):
        if not floor <= n["report_date"] < as_of:
            continue
        for c in n.get("calls") or []:
            if c["symbol"] == symbol.upper():
                latest[n["broker"]] = {"broker": n["broker"], "date": n["report_date"], "rating": c["rating"],
                                       "target_price": c.get("target_price"), "title": n["title"],
                                       "thesis": n.get("thesis") or "", "risks": n.get("risks") or []}
    return sorted(latest.values(), key=lambda c: c["date"], reverse=True)


def mentions_for(config: dict, symbol: str, as_of: str, days: int = CALL_DAYS, limit: int = 4) -> list[dict]:
    """What the reports naming the listing without rating it say of it, newest first and, on a day,
    a market or sector report before a peer table in another listing's: ``{broker, date, kind, title, view}``."""
    floor = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
    found = [{"broker": n["broker"], "date": n["report_date"], "kind": n["kind"], "title": n["title"], "view": m["view"]}
             for n in load_notes(config) if floor <= n["report_date"] < as_of
             for m in n.get("mentions") or [] if m["symbol"] == symbol.upper()]
    found.sort(key=lambda m: m["kind"] == "company")
    found.sort(key=lambda m: m["date"], reverse=True)
    return found[:limit]


def _short(text: str, limit: int = _VIEW_CHARS) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def _not_independent(broker: str, symbol: str) -> bool:
    return any(symbol.upper() in listings and any(word in broker.upper() for word in words)
               for words, listings in _RELATED)


def broker_views(config: dict, symbol: str, as_of: str, price_vnd: float | None = None) -> str:
    """The brokers' current calls on the listing, each with its thesis and risks, then the consensus
    of those that rate it and the mean target's distance from ``price_vnd``, then what reports
    naming it without a rating say, with a warning when a broker writes of its own group; empty
    when no report speaks of it."""
    calls, mentions = calls_for(config, symbol, as_of), mentions_for(config, symbol, as_of)
    if not calls and not mentions:
        return ""

    def upside(target):
        return f" ({target / price_vnd - 1:+.0%} from {price_vnd:,.0f})" if target and price_vnd else ""

    lines: list[str] = []
    counts: dict[str, int] = {}
    for c in calls:
        rating = "no rating" if c["rating"] == "n/a" else c["rating"]
        counts[rating] = counts.get(rating, 0) + 1
        lines.append(f"- {c['broker']} {c['date']}: {rating}"
                     + (f", target {c['target_price']:,.0f}{upside(c['target_price'])}" if c["target_price"] else ""))
        if c["thesis"]:
            lines.append(f"  Thesis: {_short(c['thesis'])}")
        if c["risks"]:
            lines.append("  Risks: " + "; ".join(c["risks"]))
    targets = [c["target_price"] for c in calls if c["target_price"]]
    mean = sum(targets) / len(targets) if targets else None
    parts = []
    if calls:
        counted = sorted(counts.items(), key=lambda item: item[0] == "no rating")   # the consensus first
        parts.append(f"Brokers' calls on {symbol} ({len(calls)}): " + ", ".join(f"{n} {r}" for r, n in counted)
                     + (f"; mean target {mean:,.0f}{upside(mean)}" if mean else "") + "\n" + "\n".join(lines))
    if mentions:
        parts.append(f"Brokers' reports naming {symbol} without rating it:\n" + "\n".join(
            f"- {m['broker']} {m['date']}, {m['title']}: {_short(m['view'])}" for m in mentions))
    related = sorted({r["broker"] for r in [*calls, *mentions] if _not_independent(r["broker"], symbol)})
    if related:
        parts.insert(0, f"Not independent: {', '.join(related)} belongs to the same group as {symbol.upper()}. "
                        "Read its view as a related party's, and do not count it as outside support.")
    return "\n".join(parts)


def market_reports(config: dict, as_of: str, days: int = MARKET_DAYS, limit: int = 5, sectors: int = 3) -> str:
    """The brokers' market and macro views of the last ``days`` before ``as_of``, newest first,
    then their sector reports, which have a quota of their own so as not to crowd those out."""
    floor = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
    recent = sorted((n for n in load_notes(config) if floor <= n["report_date"] < as_of),
                    key=lambda n: n["report_date"], reverse=True)
    market = [n for n in recent if n["kind"] in ("market", "macro") or n.get("market_view")]
    sector = [n for n in recent if n["kind"] == "sector" and n not in market]
    return "\n".join(f"- {n['broker']} {n['report_date']}, {n['title']}: {n.get('market_view') or ''} {n['thesis']}".strip()
                     for n in market[:limit] + sector[:sectors])


def new_since(config: dict, since: str | None, symbols: list[str]) -> list[dict]:
    """The notes ingested after ``since`` (an ISO time; every note when None) that rate or name one
    of ``symbols``, or read the market."""
    wanted = {s.upper() for s in symbols}
    return [n for n in load_notes(config)
            if (since is None or n.get("ingested_at", "") > since)
            and (n["kind"] in ("market", "macro")
                 or wanted & {c["symbol"] for c in [*(n.get("calls") or []), *(n.get("mentions") or [])]})]

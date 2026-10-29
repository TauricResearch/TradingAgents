"""Retail-investor chatter about a Vietnamese listing from the F319 forum (newf319.com).

F319 is the long-running Vietnamese stock forum; the original f319.com closed on
2026-06-11 and the community moved to newf319.com, a XenForo 1.x board. The
Sentiment Analyst reads it for Vietnamese listings in place of StockTwits, which
lists no ``.VN`` symbol.

The forum's robots.txt allows the thread listing (``/forums/``) and thread pages
(``/threads/``) and disallows ``/search/`` and ``/posts/``, so this reads only the
first pages of the market board, keeps the threads whose title names the ticker,
and reads the latest page of each. Requests are paced, and the pages read are
capped, so a run touches a handful of pages.

Posts carry no sentiment tag; every post is listed as ``no-label`` so the block
reads like the StockTwits one, and a Jev screen (``post_screen``) can add a
stance count. Post times are Hanoi local time (UTC+7).
"""

from __future__ import annotations

import html
import http.client
import logging
import re
import time
from datetime import UTC, datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tradingagents.dataflows.date_window import coverage_gap, in_window

logger = logging.getLogger(__name__)

BASE_URL = "https://newf319.com/"
BOARD = "forums/thi-truong-chung-khoan.3/"
_UA = "tradingagents/0.7 (+https://github.com/TauricResearch/TradingAgents)"
HANOI = timezone(timedelta(hours=7))
# Listing pages scanned for the ticker, threads read, and pages read per thread.
MAX_LISTING_PAGES = 10        # about ten days of threads by last post
MAX_THREADS = 3
MAX_THREAD_PAGES = 2
PAUSE_SECONDS = 0.5           # between requests, so a run is a slow reader
_MAX_PAGE_BYTES = 3 * 1024 * 1024

_ITEM = re.compile(
    r'<li id="thread-(?P<id>\d+)" class="discussionListItem(?P<classes>[^"]*)"[^>]*'
    r'data-author="(?P<author>[^"]*)"(?P<body>.*?)(?=<li id="thread-|</ol>|\Z)', re.S)
_TITLE = re.compile(r'<h3 class="title">.*?<a href="(?P<href>threads/[^"]+?)"[^>]*>(?P<title>.*?)</a>', re.S)
_LAST_POST = re.compile(r'class="lastPostInfo".*?<(?:abbr|span) class="DateTime"(?P<attrs>[^>]*)>(?P<text>[^<]*)', re.S)
_PAGE_LINK = re.compile(r'href="threads/[^"]*?/page-(\d+)"')
_POST = re.compile(
    r'<li id="post-(?P<id>\d+)" class="message[^"]*" data-author="(?P<author>[^"]*)"(?P<body>.*?)(?=<li id="post-|\Z)', re.S)
_POST_DATE = re.compile(r'class="datePermalink"[^>]*>\s*(\d{2}/\d{2}/\d{4}),\s*(\d{2}:\d{2})')
_POST_TEXT = re.compile(r'<blockquote class="messageText[^"]*">(?P<text>.*?)</blockquote>\s*</article>', re.S)
_POST_TEXT_SHORT = re.compile(r'<blockquote class="messageText[^"]*">(?P<text>.*?)</blockquote>', re.S)
# A quoted post: XenForo 1 wraps it in <aside> with the attribution and a quoteContainer blockquote.
_QUOTE = re.compile(r'<div class="bbCodeBlock bbCodeQuote".*?</blockquote>\s*(?:</aside>\s*)?</div>', re.S)
_TAG = re.compile(r"<[^>]+>")


# --- reading pages --------------------------------------------------------------------

def _get(path: str, timeout: float) -> str:
    """One page as text; raises OSError / HTTPException on a failed fetch."""
    req = Request(BASE_URL + path, headers={"User-Agent": _UA, "Accept": "text/html"})
    with urlopen(req, timeout=timeout) as resp:
        data = resp.read(_MAX_PAGE_BYTES + 1)
    if len(data) > _MAX_PAGE_BYTES:
        raise http.client.HTTPException(f"F319 page exceeded {_MAX_PAGE_BYTES} bytes; refusing to parse")
    return data.decode("utf-8", errors="replace")


def _pause(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


# --- parsing ---------------------------------------------------------------------------

def _plain(fragment: str) -> str:
    return html.unescape(" ".join(_TAG.sub(" ", fragment).split()))


def _hanoi(date_text: str, time_text: str = "00:00") -> datetime | None:
    try:
        return datetime.strptime(f"{date_text} {time_text}", "%d/%m/%Y %H:%M").replace(tzinfo=HANOI)
    except ValueError:
        return None


def _last_post_at(attrs: str, text: str) -> datetime | None:
    """When a thread's last post was made: an epoch for a recent one, else a dated label."""
    epoch = re.search(r'data-time="(\d+)"', attrs)
    if epoch:
        return datetime.fromtimestamp(int(epoch.group(1)), tz=UTC)
    dated = re.search(r'title="(\d{2}/\d{2}/\d{4})(?: lúc (\d{2}:\d{2}))?', attrs) or \
        re.search(r"(\d{2}/\d{2}/\d{4})(?: lúc (\d{2}:\d{2}))?", text)
    return _hanoi(dated.group(1), dated.group(2) or "00:00") if dated else None


def parse_listing(page: str) -> list[dict]:
    """The threads on a board listing page: id, href, title, author, last post time,
    last page number, and whether the thread is pinned (``sticky``)."""
    threads = []
    for item in _ITEM.finditer(page):
        title = _TITLE.search(item.group("body"))
        if not title:
            continue
        last = _LAST_POST.search(item.group("body"))
        pages = [int(n) for n in _PAGE_LINK.findall(item.group("body"))]
        threads.append({
            "id": item.group("id"),
            "href": title.group("href"),
            "title": _plain(title.group("title")),
            "author": html.unescape(item.group("author")),
            "last_post_at": _last_post_at(last.group("attrs"), last.group("text")) if last else None,
            "last_page": max(pages) if pages else 1,
            "sticky": "sticky" in item.group("classes"),
        })
    return threads


def parse_posts(page: str) -> list[dict]:
    """The posts on a thread page: id, author, time (Hanoi) and the author's own text,
    quoted posts removed."""
    posts = []
    for post in _POST.finditer(page):
        body = post.group("body")
        when = _POST_DATE.search(body)
        text = _POST_TEXT.search(body) or _POST_TEXT_SHORT.search(body)
        posts.append({
            "id": post.group("id"),
            "author": html.unescape(post.group("author")),
            "created_at": _hanoi(when.group(1), when.group(2)) if when else None,
            "body": _plain(_QUOTE.sub(" ", text.group("text"))) if text else "",
        })
    return posts


# What a VN30 futures thread is called on the board: the contract family, or the word for derivatives.
FUTURES_KEYS = ("VN30F", "PHÁI SINH", "PHAI SINH")


def mentions(title: str, code: str) -> bool:
    """Whether a thread title names the ticker as a word of its own (``FPT``, ``$FPT``,
    ``FPT:``), not inside another code (``FPTS``). A VN30 future is named by its
    family (``VN30F``) or by the derivatives word, since contracts roll monthly."""
    upper = title.upper()
    if code.startswith("VN30F"):
        return any(key in upper for key in FUTURES_KEYS)
    return re.search(rf"(?<![A-Z0-9]){re.escape(code)}(?![A-Z0-9])", upper) is not None


def rank(title: str, code: str) -> int:
    """How surely a title is about the ticker: 0 when it opens with the code or writes it
    as a code (``(HPG)``, ``$HPG``, ``HPG:``, ``HPG -``), 1 when the code is a word of a
    company name (``FPT ONLINE`` is FOC's thread). Lower ranks are read first."""
    upper = title.upper().strip()
    code = re.escape(code)
    opens_with = rf"(?:^|\(|\$|\[)\s*{code}(?![A-Z0-9])"
    written_as_code = rf"(?<![A-Z0-9]){code}\s*(?:\)|\]|:|-|–|_|,|/)"
    return 0 if re.search(opens_with, upper) or re.search(written_as_code, upper) else 1


# --- the fetch -------------------------------------------------------------------------

def fetch_f319_posts(
    ticker: str,
    limit: int = 30,
    timeout: float = 10.0,
    start_date: str | None = None,
    end_date: str | None = None,
    screen=None,
    *,
    pause: float = PAUSE_SECONDS,
) -> str:
    """Recent F319 posts in threads about ``ticker``, as a plaintext block for the prompt.

    With a ``start_date``/``end_date`` window (yyyy-mm-dd), posts are trimmed to it
    and the scan stops at threads last posted in before the window. The board
    lists its latest threads only, so a window it cannot reach is reported as
    unavailable, not as silence. ``screen`` (see ``post_screen``) takes the post
    texts and returns a keep flag per post and a note line. A failed fetch
    returns a placeholder; nothing raises.
    """
    from tradingagents.dataflows.vendors.tcbs import vn_symbol

    code = vn_symbol(ticker)[0]
    start_dt = datetime.strptime(start_date, "%Y-%m-%d") if start_date else None
    end_dt = datetime.strptime(end_date, "%Y-%m-%d") if end_date else None
    floor = start_dt.replace(tzinfo=HANOI) if start_dt else None

    def read(path: str) -> str | None:
        """A page, or None when it could not be read (logged)."""
        try:
            return _get(path, timeout)
        except (OSError, http.client.HTTPException) as exc:
            logger.warning("F319 fetch failed for %s at %s: %s", ticker, path, exc)
            reason = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
            failures.append(reason)
            return None

    failures: list[str] = []
    matching, scanned, oldest_seen = [], 0, None
    for number in range(1, MAX_LISTING_PAGES + 1):
        if number > 1:
            _pause(pause)
        page = read(BOARD if number == 1 else f"{BOARD}page-{number}")
        if page is None:
            break
        threads = parse_listing(page)
        if not threads:
            break
        scanned += len(threads)
        for thread in threads:
            if thread["last_post_at"] is not None and not thread["sticky"]:
                oldest_seen = min(oldest_seen or thread["last_post_at"], thread["last_post_at"])
            if mentions(thread["title"], code) and not any(t["id"] == thread["id"] for t in matching):
                matching.append(thread)
        live = [t["last_post_at"] for t in threads if t["last_post_at"] and not t["sticky"]]
        if sum(rank(t["title"], code) == 0 for t in matching) >= MAX_THREADS or (floor and live and max(live) < floor):
            break
    if scanned == 0:
        return f"<f319 unavailable: {failures[0] if failures else 'no threads listed'}>"
    # The surest threads first, the latest post first among equals; the listing is already by last post.
    matching.sort(key=lambda t: rank(t["title"], code))

    posts = []
    for thread in matching[:MAX_THREADS]:
        for page_number in range(thread["last_page"], max(thread["last_page"] - MAX_THREAD_PAGES, 0), -1):
            _pause(pause)
            path = thread["href"] if page_number == 1 else f"{thread['href']}page-{page_number}"
            page = read(path)
            if page is None:
                break
            for post in parse_posts(page):
                posts.append({**post, "thread": thread["title"], "href": path})
            if floor and any(p["created_at"] and p["created_at"] < floor for p in posts):
                break
    if matching and not posts and failures:
        return f"<f319 unavailable: {failures[-1]} while reading the threads about {code}>"

    posts.sort(key=lambda p: p["created_at"] or datetime.min.replace(tzinfo=HANOI), reverse=True)
    if start_dt and end_dt:
        posts = [p for p in posts if in_window(p["created_at"], start_dt, end_dt)]
    if not posts:
        if not matching:
            if start_dt and end_dt:
                gap = coverage_gap([oldest_seen] if oldest_seen else (), start_date, end_date,
                                   "F319", f"threads about {code}")
                if gap:
                    return gap
            return (f"<no F319 thread names {code} among the {scanned} latest threads on the market board; "
                    f"this is not an absence of discussion elsewhere>")
        if start_dt and end_dt:
            return (f"<F319 threads about {code} exist but none of their latest posts falls in "
                    f"{start_date}..{end_date}: " + "; ".join(t["title"][:60] for t in matching[:MAX_THREADS]) + ">")
        return f"<no posts read from the F319 threads about {code}>"

    note = ""
    if screen:
        keep, note = screen([p["body"] for p in posts])
        screened = len(posts)
        posts = [p for p, kept in zip(posts, keep, strict=True) if kept]
        if not posts:
            return f"{note}\n\n<none of the {screened} F319 posts is about {code}>"

    lines = []
    for p in posts[:limit]:
        when = p["created_at"].strftime("%Y-%m-%d %H:%M") if p["created_at"] else "undated"
        body = p["body"] if len(p["body"]) <= 280 else p["body"][:280] + "…"
        lines.append(f"[{when} · @{p['author']} · no-label · thread: {p['thread'][:50]}] {body}")
    threads_named = "; ".join(f"{t['title'][:60]} ({BASE_URL}{t['href']})" for t in matching[:MAX_THREADS])
    summary = (f"Total: {len(posts)} most-recent posts from {min(len(matching), MAX_THREADS)} F319 thread(s) "
               f"named for {code}: {threads_named}. Posts carry no sentiment tag.")
    return (f"{note}\n\n" if note else "") + summary + "\n\n" + "\n".join(lines)

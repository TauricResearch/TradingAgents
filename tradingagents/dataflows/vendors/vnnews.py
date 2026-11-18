"""Company news for a Vietnamese listing from the Vietnamese financial press.

Yahoo tags almost no article with a ``.VN`` symbol, so for a Vietnamese listing
the news comes from the RSS feeds the major outlets publish: CafeF, Vietstock,
VnEconomy, VnExpress, VTV, Thanh Niên and Tuổi Trẻ. The feeds are by section, not
by company, so every feed is read (in parallel, once per call) and an article
is kept when its title or summary names the ticker as a word of its own, or
the company's Vietnamese name or short name (``Techcombank``, ``Hòa Phát``),
read once from vnstock's company overview when it is installed.

The feeds hold the latest few days, so a window they cannot reach is reported
as unavailable, not as silence. The block also carries the market's latest
headlines from the stock-market sections, so the analyst has the backdrop a
Vietnamese reader would. A symbol that is not a Vietnamese listing is reported
as no data without a request.
"""

from __future__ import annotations

import email.utils
import html
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import requests

from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.date_window import coverage_gap, in_window
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError
from tradingagents.dataflows.vendors.tcbs import listing_code, vn_symbol

logger = logging.getLogger(__name__)

HANOI = timezone(timedelta(hours=7))
_UA = "tradingagents/0.7 (+https://github.com/TauricResearch/TradingAgents)"
TIMEOUT = 12.0
MARKET_HEADLINES = 8
# A pass over the feeds serves every call for this long: a basket ranking asks for
# thirty listings' news within a minute, and Vietstock refuses a reader that
# fetches its feeds thirty times over.
FEED_TTL_SECONDS = 600
_feeds_read: dict[tuple, tuple[float, tuple[list[dict], int]]] = {}
_feeds_lock = threading.Lock()

# (outlet, section, url). Stock-market sections feed the market headlines.
FEEDS = (
    ("CafeF", "chứng khoán", "https://cafef.vn/thi-truong-chung-khoan.rss"),
    ("CafeF", "doanh nghiệp", "https://cafef.vn/doanh-nghiep.rss"),
    ("CafeF", "tài chính ngân hàng", "https://cafef.vn/tai-chinh-ngan-hang.rss"),
    ("CafeF", "thị trường", "https://cafef.vn/thi-truong.rss"),
    ("CafeF", "bất động sản", "https://cafef.vn/bat-dong-san.rss"),
    ("CafeF", "vĩ mô", "https://cafef.vn/vi-mo-dau-tu.rss"),
    ("Vietstock", "chứng khoán", "https://vietstock.vn/144/chung-khoan.rss"),
    ("Vietstock", "cổ phiếu", "https://vietstock.vn/830/chung-khoan/co-phieu.rss"),
    ("Vietstock", "giao dịch nội bộ", "https://vietstock.vn/739/chung-khoan/giao-dich-noi-bo.rss"),
    ("Vietstock", "niêm yết", "https://vietstock.vn/741/chung-khoan/niem-yet.rss"),
    ("Vietstock", "doanh nghiệp", "https://vietstock.vn/737/doanh-nghiep.rss"),
    ("Vietstock", "tài chính", "https://vietstock.vn/757/tai-chinh.rss"),
    ("Vietstock", "kinh tế", "https://vietstock.vn/761/kinh-te.rss"),
    ("Vietstock", "nhận định thị trường", "https://vietstock.vn/1636/nhan-dinh-phan-tich/nhan-dinh-thi-truong.rss"),
    ("Vietstock", "phân tích kỹ thuật", "https://vietstock.vn/585/nhan-dinh-phan-tich/phan-tich-ky-thuat.rss"),
    ("Vietstock", "ý kiến chuyên gia", "https://vietstock.vn/145/chung-khoan/y-kien-chuyen-gia.rss"),
    ("Vietstock", "phân tích cơ bản", "https://vietstock.vn/582/nhan-dinh-phan-tich/phan-tich-co-ban.rss"),
    ("Vietstock", "cổ tức", "https://vietstock.vn/738/doanh-nghiep/co-tuc.rss"),
    ("Vietstock", "tăng vốn - M&A", "https://vietstock.vn/764/doanh-nghiep/tang-von-m-a.rss"),
    ("VnEconomy", "chứng khoán", "https://vneconomy.vn/chung-khoan.rss"),
    ("VnEconomy", "tài chính", "https://vneconomy.vn/tai-chinh.rss"),
    ("VnExpress", "kinh doanh", "https://vnexpress.net/rss/kinh-doanh.rss"),
    ("VTV", "kinh tế", "https://vtv.vn/rss/kinh-te.rss"),
    ("VTV", "tài chính", "https://vtv.vn/rss/kinh-te/tai-chinh.rss"),
    ("Thanh Niên", "kinh tế", "https://thanhnien.vn/rss/kinh-te.rss"),
    ("Tuổi Trẻ", "kinh doanh", "https://tuoitre.vn/rss/kinh-doanh.rss"),
)
MARKET_SECTIONS = {"chứng khoán", "cổ phiếu"}
# Analysts' and experts' views on the market as a whole, read by the Market Strategist and the morning check.
COMMENTARY_SECTIONS = {"nhận định thị trường", "phân tích kỹ thuật", "ý kiến chuyên gia"}
# CafeF's news by listing: articles and the company's own disclosures, 20 a page,
# newest first, reaching a few months back. Its robots.txt allows the path.
CAFEF_SYMBOL_NEWS = "https://cafef.vn/du-lieu/Ajax/PageNew/News.ashx"
CAFEF_MAX_PAGES = 6

# Vietnamese names for the largest listings, used when vnstock is not there to ask.
KNOWN_NAMES = {
    "TCB": ("Techcombank",), "VCB": ("Vietcombank",), "BID": ("BIDV",), "CTG": ("VietinBank",),
    "MBB": ("MB Bank", "MBBank"), "VPB": ("VPBank",), "ACB": ("ACB",), "TPB": ("TPBank",), "STB": ("Sacombank",),
    "HDB": ("HDBank",), "VIB": ("VIB",), "SSB": ("SeABank",), "LPB": ("LPBank",), "SHB": ("SHB",),
    "FPT": ("FPT",), "HPG": ("Hòa Phát", "Hoa Phat"), "VNM": ("Vinamilk",), "VIC": ("Vingroup",),
    "VHM": ("Vinhomes",), "VRE": ("Vincom Retail",), "MSN": ("Masan",), "MWG": ("Thế Giới Di Động", "The Gioi Di Dong"),
    "SAB": ("Sabeco",), "GAS": ("PV Gas",), "PLX": ("Petrolimex",), "POW": ("PV Power",), "BVH": ("Bảo Việt",),
    "SSI": ("Chứng khoán SSI",), "VND": ("VNDirect",), "HCM": ("Chứng khoán HSC", "HSC"), "VJC": ("Vietjet",),
    "GVR": ("Cao su Việt Nam",), "BCM": ("Becamex",), "PNJ": ("PNJ",), "REE": ("REE",), "DGC": ("Hóa chất Đức Giang",),
}
# Words a short name can be that would match everything.
_GENERIC = {"công ty", "cổ phần", "tập đoàn", "ngân hàng", "việt nam", "corp", "group", "jsc", "bank"}

_TAG = re.compile(r"<[^>]+>")
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.S)


# --- feeds -------------------------------------------------------------------------------

def _text(fragment: str | None) -> str:
    if not fragment:
        return ""
    fragment = _CDATA.sub(lambda m: m.group(1), fragment)
    return html.unescape(" ".join(_TAG.sub(" ", html.unescape(fragment)).split()))


def parse_date(raw: str | None) -> datetime | None:
    """A feed's publication time as an aware datetime: RFC 2822 (two-digit years as
    CafeF writes them included), else Tuổi Trẻ's ``10/26/2026 2:22:00 PM``, in Hanoi time."""
    if not raw:
        return None
    text = " ".join(raw.replace(" ", " ").replace("\xa0", " ").split())
    # VTV ends with a bare "+07", which RFC 2822's parser reads as seven minutes.
    text = re.sub(r" ([+-]\d{2})$", r" \g<1>00", text)
    try:
        parsed = email.utils.parsedate_to_datetime(text)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=HANOI)
    except (TypeError, ValueError, IndexError):
        pass
    for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            parsed = datetime.strptime(text, fmt)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=HANOI)
        except ValueError:
            continue
    return None


def parse_feed(body: str, outlet: str, section: str) -> list[dict]:
    """The items of an RSS 2.0 feed: title, summary, link, published, outlet, section."""
    items = []
    for item in re.findall(r"<item>(.*?)</item>", body, re.S):
        title = _text(_field(item, "title"))
        if not title:
            continue
        items.append({"title": title, "summary": _text(_field(item, "description"))[:600],
                      "link": _text(_field(item, "link")) or _text(_field(item, "guid")),
                      "published": parse_date(_text(_field(item, "pubDate"))), "outlet": outlet, "section": section})
    return items


def _field(item: str, tag: str) -> str | None:
    match = re.search(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", item, re.S)
    return match.group(1) if match else None


def fetch_feed(outlet: str, section: str, url: str, timeout: float = TIMEOUT) -> list[dict] | None:
    """A feed's items, or None when it could not be read (logged)."""
    try:
        response = requests.get(url, headers={"User-Agent": _UA, "Accept": "application/rss+xml, application/xml, text/xml"},
                                timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        logger.warning("%s %s feed failed: %s%s", outlet, section, type(exc).__name__, f" {status}" if status else "")
        return None
    if response.apparent_encoding and response.encoding != response.apparent_encoding:
        response.encoding = response.apparent_encoding
    return parse_feed(response.text, outlet, section)


def _cafef_date(raw) -> datetime | None:
    """``/Date(1792743695000)/`` (milliseconds since the epoch) as a Hanoi time."""
    match = re.search(r"(-?\d+)", str(raw or ""))
    if not match:
        return None
    try:
        return datetime.fromtimestamp(int(match.group(1)) / 1000, tz=HANOI)
    except (OverflowError, OSError, ValueError):
        return None


def fetch_symbol_news(code: str, start_dt: datetime | None = None, max_pages: int = CAFEF_MAX_PAGES,
                      timeout: float = TIMEOUT) -> list[dict] | None:
    """CafeF's news for the listing, newest first, read page by page until a page ends
    before ``start_dt`` (or ``max_pages``); None when the first page cannot be read."""
    items = []
    floor = start_dt.replace(tzinfo=HANOI) if start_dt and start_dt.tzinfo is None else start_dt
    for page in range(1, max_pages + 1):
        try:
            response = requests.get(CAFEF_SYMBOL_NEWS, params={"Symbol": code.lower(), "NewsType": 0, "PageIndex": page,
                                                               "PageSize": 20},
                                    headers={"User-Agent": _UA, "Accept": "application/json, text/plain"}, timeout=timeout)
            response.raise_for_status()
            body = response.json()
        except (requests.RequestException, ValueError) as exc:
            logger.warning("CafeF news for %s, page %d failed: %s", code, page, type(exc).__name__)
            return None if page == 1 else items
        rows = body.get("Data") if isinstance(body, dict) else None
        if not isinstance(rows, list) or not rows:
            break
        for row in rows:
            if not isinstance(row, dict) or not row.get("Title"):
                continue
            link = str(row.get("LinkDetail") or "").split("?utm_", 1)[0]
            if link.startswith("/"):
                link = "https://cafef.vn" + link
            items.append({"title": _text(row["Title"]), "summary": _text(row.get("SubTitle"))[:600], "link": link,
                          "published": _cafef_date(row.get("DeployDate")), "outlet": "CafeF",
                          "section": "tin theo mã"})
        oldest = min((i["published"] for i in items if i["published"]), default=None)
        if len(rows) < 20 or (floor and oldest and oldest < floor):
            break
    return items


def fetch_all(feeds=None) -> tuple[list[dict], int]:
    """Every feed's items in one pass, and how many feeds answered. A pass in which a
    feed answered is kept for ``FEED_TTL_SECONDS``; callers meanwhile, concurrent ones
    included, share it rather than read the feeds again."""
    feeds = tuple(FEEDS if feeds is None else feeds)
    with _feeds_lock:
        kept = _feeds_read.get(feeds)
        if kept and time.monotonic() - kept[0] < FEED_TTL_SECONDS:
            return list(kept[1][0]), kept[1][1]
        items, answered = _read_feeds(feeds)
        if answered:
            _feeds_read[feeds] = (time.monotonic(), (items, answered))
    return list(items), answered


def _read_feeds(feeds) -> tuple[list[dict], int]:
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda f: fetch_feed(*f), feeds))
    answered = sum(1 for r in results if r is not None)
    # One article in several feeds is one item, carrying every section it was listed in
    # (an expert's view is also a stock-market story); ``section`` stays the first.
    seen: dict[str, dict] = {}
    items = []
    for result in results:
        for item in result or []:
            key = item["link"] or item["title"]
            if key in seen:
                if item["section"] not in seen[key]["sections"]:
                    seen[key]["sections"].append(item["section"])
                continue
            item = {**item, "sections": [item["section"]]}
            seen[key] = item
            items.append(item)
    return items, answered


def market_commentary(start_date: str, end_date: str, limit: int = 8) -> str:
    """The latest analysts' and experts' views on the market in the window, from the feeds'
    commentary sections: title, outlet, time and summary; empty when there are none."""
    start_dt, end_dt = datetime.strptime(start_date, "%Y-%m-%d"), datetime.strptime(end_date, "%Y-%m-%d")
    items, _answered = fetch_all()
    views = [i for i in items if COMMENTARY_SECTIONS & set(i.get("sections") or [i["section"]])
             and in_window(i["published"], start_dt, end_dt)]
    views.sort(key=lambda i: i["published"] or datetime.min.replace(tzinfo=HANOI), reverse=True)
    return _format(views[:limit])


# --- matching -----------------------------------------------------------------------------

@lru_cache(maxsize=256)
def company_names(code: str) -> tuple[str, ...]:
    """The company's Vietnamese name and short name, from vnstock when installed,
    else the built-in list; never the code itself or a generic word."""
    names = list(KNOWN_NAMES.get(code, ()))
    try:
        import vnstock

        overview = vnstock.Reference(source="fhsc").company(code).overview()
        for column in ("short_name", "name"):
            value = str(overview.iloc[0].get(column) or "").strip()
            if value and value not in names:
                names.append(value)
    except Exception as exc:  # noqa: BLE001 — the built-in names serve without vnstock
        logger.debug("No vnstock name for %s: %s", code, exc)
    return tuple(n for n in names if len(n) >= 4 and n.upper() != code and n.lower() not in _GENERIC)


def mentions(text: str, code: str, names: tuple[str, ...]) -> bool:
    """Whether the text names the ticker as a word of its own, or the company by name."""
    upper = text.upper()
    if re.search(rf"(?<![A-Z0-9]){re.escape(code)}(?![A-Z0-9])", upper):
        return True
    lower = text.lower()
    return any(name.lower() in lower for name in names)


# --- the block -----------------------------------------------------------------------------

def _format(items: list[dict]) -> str:
    out = []
    for item in items:
        when = item["published"].astimezone(HANOI).strftime("%Y-%m-%d %H:%M") if item["published"] else "undated"
        out.append(f"### {item['title']} (source: {item['outlet']}, {item['section']}, {when})")
        if item["summary"]:
            out.append(item["summary"])
        if item["link"]:
            out.append(f"Link: {item['link']}")
        out.append("")
    return "\n".join(out)


def get_news(ticker: str, start_date: str, end_date: str) -> str:
    """Press coverage of a Vietnamese listing in the window, with the market's latest headlines."""
    code = listing_code(ticker)
    if code is None or vn_symbol(ticker)[1] != "stock":
        raise NoMarketDataError(ticker, ticker, "not a Vietnamese company listing (write it as CODE.VN, or sign in to "
                                                "TCBS); a future or an index has no company news")
    limit = get_config().get("news_article_limit") or 10
    start_dt, end_dt = datetime.strptime(start_date, "%Y-%m-%d"), datetime.strptime(end_date, "%Y-%m-%d")
    items, answered = fetch_all()
    symbol_news = fetch_symbol_news(code, start_dt)
    if answered == 0 and symbol_news is None:
        raise VendorUnavailableError("none of the Vietnamese press feeds could be read")
    names = company_names(code)
    about = [i for i in items if mentions(f"{i['title']} {i['summary']}", code, names)]
    # CafeF's listing page is about the company by construction; the feeds add what it lacks.
    seen = {i["title"] for i in symbol_news or []} | {i["link"] for i in symbol_news or [] if i["link"]}
    about = list(symbol_news or []) + [i for i in about if i["title"] not in seen and i["link"] not in seen]
    about.sort(key=lambda i: i["published"] or datetime.min.replace(tzinfo=HANOI), reverse=True)
    in_range = [i for i in about if in_window(i["published"], start_dt, end_dt)]
    sources = f"CafeF's {code} page and {answered} of {len(FEEDS)} feeds" if symbol_news is not None \
        else f"{answered} of {len(FEEDS)} feeds; CafeF's {code} page unavailable"
    label = f"{ticker.upper()}" + ("" if ticker.strip().upper() == code else f" ({code})")
    named = f"{code}" + (f", {', '.join(names)}" if names else "")

    market = [i for i in items if i["section"] in MARKET_SECTIONS and in_window(i["published"], start_dt, end_dt)]
    market.sort(key=lambda i: i["published"] or datetime.min.replace(tzinfo=HANOI), reverse=True)
    backdrop = ""
    if market:
        backdrop = (f"\n## Vietnamese market headlines, {start_date} to {end_date} (latest {min(len(market), MARKET_HEADLINES)} "
                    f"of {len(market)} in the stock-market sections):\n\n"
                    + "\n".join(f"- {i['title']} ({i['outlet']}, "
                                f"{i['published'].astimezone(HANOI):%m-%d})" for i in market[:MARKET_HEADLINES]) + "\n")

    if in_range:
        body = (f"## {label} News from the Vietnamese press ({sources}; articles naming {named}), "
                f"from {start_date} to {end_date}:\n\n{_format(in_range[:limit])}")
        return body + backdrop
    # The window is observed when CafeF's page reaches past its start, else when the feeds do.
    reach = [i["published"] for i in (symbol_news or []) if i["published"]] or [i["published"] for i in items]
    gap = coverage_gap(reach, start_date, end_date, "Vietnamese press", f"news about {code}")
    if gap:
        return gap + backdrop
    return (f"No article naming {named} in the Vietnamese press between {start_date} and {end_date} "
            f"({sources}, {len(items) + len(symbol_news or [])} articles).") + backdrop

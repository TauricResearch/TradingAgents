"""Vietnamese press news for a Vietnamese listing: feeds parsed as the outlets
write them, articles kept by ticker or company name, windows honoured, the
market backdrop added, and the vendor's place before Yahoo. The feeds are fakes.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import pytest

from tradingagents.dataflows import router
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError
from tradingagents.dataflows.vendors import vnnews

CAFEF = """<rss><channel>
<item><title><![CDATA[Techcombank báo lãi 9 tháng hơn 20.000 tỷ]]></title>
<description><![CDATA[<a href="x"><img src="y"/></a>Ngân hàng &amp; lợi nhuận tăng 15%.]]></description>
<link>https://cafef.vn/tcb-1.chn</link><pubDate>Mon, 26 Oct 26 11:27:00 +0700</pubDate></item>
<item><title>Giá vàng hôm nay</title><description>vàng</description>
<link>https://cafef.vn/vang.chn</link><pubDate>Mon, 26 Oct 26 09:00:00 +0700</pubDate></item>
<item><title>TCBS mở rộng</title><description>Chứng khoán Kỹ thương</description>
<link>https://cafef.vn/tcbs.chn</link><pubDate>Mon, 26 Oct 26 08:00:00 +0700</pubDate></item>
<item><title>Bài cũ về TCB</title><description>x</description>
<link>https://cafef.vn/old.chn</link><pubDate>Mon, 05 Oct 26 08:00:00 +0700</pubDate></item>
</channel></rss>"""

VIETSTOCK = """<rss><channel>
<item><title>CTD, TCB và PNJ có gì đáng chú ý?</title><description>Khuyến nghị mua TCB giá mục tiêu 41,800</description>
<link>http://vietstock.vn/tcb-2.htm</link><pubDate>Mon, 26 Oct 2026 14:11:29 +0700</pubDate></item>
<item><title>VN-Index vượt 1.700</title><description>thị trường</description>
<link>http://vietstock.vn/vni.htm</link><pubDate>Sun, 25 Oct 2026 16:00:00 +0700</pubDate></item>
<item><title>Techcombank báo lãi 9 tháng hơn 20.000 tỷ</title><description>dup by title</description>
<link>https://cafef.vn/tcb-1.chn</link><pubDate>Mon, 26 Oct 2026 11:30:00 +0700</pubDate></item>
</channel></rss>"""

TUOITRE = """<rss><channel>
<item><title>Ngân hàng tăng lãi suất</title><description>Techcombank và ACB nâng lãi suất huy động</description>
<link>https://tuoitre.vn/ls.htm</link><pubDate>10/24/2026 2:22:00 PM</pubDate></item>
</channel></rss>"""

FEEDS = (("CafeF", "chứng khoán", "u1"), ("Vietstock", "cổ phiếu", "u2"), ("Tuổi Trẻ", "kinh doanh", "u3"))
BODIES = {"u1": CAFEF, "u2": VIETSTOCK, "u3": TUOITRE}


@pytest.fixture
def feeds(monkeypatch):
    monkeypatch.setattr(vnnews, "FEEDS", FEEDS)
    monkeypatch.setattr(vnnews, "fetch_symbol_news", lambda code, start_dt=None, **k: None)
    monkeypatch.setattr(vnnews, "fetch_feed", lambda outlet, section, url, timeout=0: vnnews.parse_feed(BODIES[url], outlet, section))
    vnnews.company_names.cache_clear()
    monkeypatch.setattr(vnnews, "company_names", lambda code: ("Techcombank",) if code == "TCB" else ())
    monkeypatch.setattr(vnnews, "listing_code",
                        lambda t: t.upper().removesuffix(".VN") if t.upper() in ("TCB", "TCB.VN", "VNM") else None)


@pytest.mark.unit
def test_feeds_are_parsed_as_the_outlets_write_them():
    items = vnnews.parse_feed(CAFEF, "CafeF", "chứng khoán")
    assert items[0]["title"] == "Techcombank báo lãi 9 tháng hơn 20.000 tỷ"
    assert items[0]["summary"] == "Ngân hàng & lợi nhuận tăng 15%."          # tags and entities gone
    assert items[0]["published"] == datetime(2026, 10, 26, 11, 27, tzinfo=vnnews.HANOI)   # two-digit year
    tuoitre = vnnews.parse_feed(TUOITRE, "Tuổi Trẻ", "kinh doanh")
    assert tuoitre[0]["published"] == datetime(2026, 10, 24, 14, 22, tzinfo=vnnews.HANOI)
    assert vnnews.parse_date("not a date") is None


@pytest.mark.unit
@pytest.mark.parametrize("text, named", [
    ("CTD, TCB và PNJ có gì đáng chú ý?", True),
    ("Techcombank báo lãi", True),
    ("TCBS mở rộng", False),            # another code
    ("Giá vàng hôm nay", False),
    ("$TCB tăng trần", True),
])
def test_an_article_names_the_ticker_or_the_company(text, named):
    assert vnnews.mentions(text, "TCB", ("Techcombank",)) is named


@pytest.mark.unit
def test_the_names_never_include_the_code_or_a_generic_word(monkeypatch):
    with mock.patch.dict("sys.modules", {"vnstock": None}):
        vnnews.company_names.cache_clear()
        assert vnnews.company_names("HPG") == ("Hòa Phát", "Hoa Phat")
        assert vnnews.company_names("ACB") == ()           # its only name is its code
    vnnews.company_names.cache_clear()


@pytest.mark.unit
def test_the_window_s_articles_about_the_company_come_first_then_the_market_backdrop(feeds):
    out = vnnews.get_news("TCB.VN", "2026-10-20", "2026-10-26")
    head, backdrop = out.split("## Vietnamese market headlines")
    assert head.startswith("## TCB.VN (TCB) News from the Vietnamese press (3 of 3 feeds; CafeF's TCB page unavailable; "
                           "articles naming TCB, Techcombank)")
    titles = [line for line in head.splitlines() if line.startswith("### ")]
    assert titles == [
        "### CTD, TCB và PNJ có gì đáng chú ý? (source: Vietstock, cổ phiếu, 2026-10-26 14:11)",
        "### Techcombank báo lãi 9 tháng hơn 20.000 tỷ (source: CafeF, chứng khoán, 2026-10-26 11:27)",
        "### Ngân hàng tăng lãi suất (source: Tuổi Trẻ, kinh doanh, 2026-10-24 14:22)",
    ]
    assert "Bài cũ" not in head and "TCBS mở rộng" not in head and "Giá vàng" not in head
    assert "Link: http://vietstock.vn/tcb-2.htm" in head
    assert "- VN-Index vượt 1.700 (Vietstock, 10-25)" in backdrop and "Giá vàng hôm nay (CafeF, 10-26)" in backdrop
    assert "Ngân hàng tăng lãi suất" not in backdrop        # not a stock-market section


@pytest.mark.unit
def test_a_window_the_feeds_do_not_reach_is_unavailable_not_silence(feeds):
    out = vnnews.get_news("TCB", "2026-09-01", "2026-09-07")
    assert out.startswith("<Vietnamese press unavailable for 2026-09-01..2026-09-07")
    assert "market headlines" not in out


@pytest.mark.unit
def test_no_article_in_a_covered_window_is_an_absence(feeds):
    out = vnnews.get_news("VNM", "2026-10-20", "2026-10-26")
    assert out.startswith("No article naming VNM in the Vietnamese press between 2026-10-20 and 2026-10-26")
    assert "3 of 3 feeds" in out and "VN-Index vượt 1.700" in out


@pytest.mark.unit
def test_feeds_that_cannot_be_read_are_unavailable(monkeypatch):
    monkeypatch.setattr(vnnews, "FEEDS", FEEDS)
    monkeypatch.setattr(vnnews, "fetch_feed", lambda *a, **k: None)
    monkeypatch.setattr(vnnews, "fetch_symbol_news", lambda *a, **k: None)
    # A bare code is Vietnamese only when a source on this machine (TCBS, vnstock) lists it.
    monkeypatch.setattr(vnnews, "listing_code", lambda t: "TCB")
    with pytest.raises(VendorUnavailableError):
        vnnews.get_news("TCB", "2026-10-20", "2026-10-26")


@pytest.mark.unit
@pytest.mark.parametrize("symbol", ["AAPL.US", "0700.HK", "^VNINDEX", "GC=F", "NVDA"])
def test_other_markets_are_no_data_without_a_request(symbol, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    tcbs.listing_code.cache_clear()
    monkeypatch.setattr(tcbs, "signed_in", lambda: False)
    monkeypatch.setattr(vnnews, "fetch_all", lambda: pytest.fail("no feed must be read"))
    with mock.patch.dict("sys.modules", {"vnstock": None}), pytest.raises(NoMarketDataError):
        vnnews.get_news(symbol, "2026-10-20", "2026-10-26")
    tcbs.listing_code.cache_clear()


@pytest.mark.unit
def test_the_press_leads_the_news_chain_and_yahoo_serves_the_rest(feeds, monkeypatch):
    from tradingagents.default_config import DEFAULT_CONFIG

    assert DEFAULT_CONFIG["data_vendors"]["news_data"] == "vnnews,yfinance"
    monkeypatch.setitem(router.VENDOR_METHODS["get_news"], "yfinance", lambda *a: "yahoo news")
    assert router.route_to_vendor("get_news", "TCB.VN", "2026-10-20", "2026-10-26").startswith("## TCB.VN (TCB) News")
    assert router.route_to_vendor("get_news", "NVDA", "2026-10-20", "2026-10-26") == "yahoo news"


# --- CafeF's news by listing ------------------------------------------------------------------

def _cafef_page(rows):
    return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"Data": rows, "Success": True})


def _cafef_row(title, epoch_ms, link="/du-lieu/TCX-1/x.chn?utm_source=du-lieu", sub=""):
    return {"Symbol": "TCX", "Title": title, "SubTitle": sub, "NewsType": 0, "DeployDate": f"/Date({epoch_ms})/",
            "LinkDetail": link}


@pytest.mark.unit
def test_cafef_listing_news_is_read_page_by_page_until_the_window_start(monkeypatch):
    oct_24 = int(datetime(2026, 10, 24, 9, 0, tzinfo=vnnews.HANOI).timestamp() * 1000)
    day = 86_400_000
    pages = {1: [_cafef_row(f"TCX: tin {i}", oct_24 - i * day) for i in range(20)],
             2: [_cafef_row(f"TCX: tin {i}", oct_24 - i * day) for i in range(20, 40)],
             3: [_cafef_row("quá cũ", oct_24 - 60 * day)]}
    asked = []

    def get(url, params=None, headers=None, timeout=None):
        asked.append(params["PageIndex"])
        assert url == vnnews.CAFEF_SYMBOL_NEWS and params["Symbol"] == "tcx"
        return _cafef_page(pages[params["PageIndex"]])

    with mock.patch.object(vnnews.requests, "get", get):
        items = vnnews.fetch_symbol_news("TCX", datetime(2026, 10, 1))
    assert asked == [1, 2]                           # page 2 ends before 1 October, so page 3 is not asked
    assert items[0]["title"] == "TCX: tin 0" and items[0]["link"] == "https://cafef.vn/du-lieu/TCX-1/x.chn"
    assert items[0]["published"] == datetime(2026, 10, 24, 9, 0, tzinfo=vnnews.HANOI)
    assert items[0]["outlet"] == "CafeF" and items[0]["section"] == "tin theo mã"
    assert vnnews._cafef_date("/Date(abc)/") is None


@pytest.mark.unit
def test_a_failed_first_page_is_none_and_a_later_one_keeps_what_was_read(monkeypatch):
    with mock.patch.object(vnnews.requests, "get", side_effect=vnnews.requests.ConnectionError("down")):
        assert vnnews.fetch_symbol_news("TCX") is None
    calls = {"n": 0}

    def get(url, params=None, headers=None, timeout=None):
        calls["n"] += 1
        if params["PageIndex"] == 2:
            raise vnnews.requests.ConnectionError("down")
        return _cafef_page([_cafef_row(f"t{i}", 1_792_000_000_000) for i in range(20)])

    with mock.patch.object(vnnews.requests, "get", get):
        assert len(vnnews.fetch_symbol_news("TCX")) == 20


@pytest.mark.unit
def test_listing_news_leads_the_block_and_the_feeds_add_what_it_lacks(monkeypatch):
    monkeypatch.setattr(vnnews, "FEEDS", FEEDS)
    monkeypatch.setattr(vnnews, "fetch_feed", lambda outlet, section, url, timeout=0: vnnews.parse_feed(BODIES[url], outlet, section))
    monkeypatch.setattr(vnnews, "company_names", lambda code: ("Techcombank",))
    monkeypatch.setattr(vnnews, "listing_code", lambda t: "TCB")
    listing = [{"title": "TCB: Công bố báo cáo tài chính quý 3", "summary": "lãi kỷ lục", "link": "https://cafef.vn/du-lieu/TCB-1/a.chn",
                "published": datetime(2026, 10, 25, 8, 0, tzinfo=vnnews.HANOI), "outlet": "CafeF", "section": "tin theo mã"},
               {"title": "CTD, TCB và PNJ có gì đáng chú ý?", "summary": "", "link": "http://vietstock.vn/tcb-2.htm",
                "published": datetime(2026, 10, 26, 14, 11, tzinfo=vnnews.HANOI), "outlet": "CafeF", "section": "tin theo mã"}]
    monkeypatch.setattr(vnnews, "fetch_symbol_news", lambda code, start_dt=None, **k: listing)
    out = vnnews.get_news("TCB.VN", "2026-10-20", "2026-10-26")
    assert "(CafeF's TCB page and 3 of 3 feeds" in out
    titles = [line for line in out.split("## Vietnamese market")[0].splitlines() if line.startswith("### ")]
    assert titles[0].startswith("### CTD, TCB và PNJ có gì đáng chú ý? (source: CafeF, tin theo mã")   # deduplicated
    assert any("Công bố báo cáo tài chính quý 3" in t for t in titles)
    assert any("Techcombank báo lãi 9 tháng" in t for t in titles)
    assert sum("CTD, TCB" in t for t in titles) == 1


@pytest.mark.unit
def test_a_past_window_the_listing_page_reaches_is_served(monkeypatch):
    monkeypatch.setattr(vnnews, "FEEDS", FEEDS)
    monkeypatch.setattr(vnnews, "fetch_feed", lambda outlet, section, url, timeout=0: vnnews.parse_feed(BODIES[url], outlet, section))
    monkeypatch.setattr(vnnews, "company_names", lambda code: ())
    monkeypatch.setattr(vnnews, "listing_code", lambda t: "TCX")
    listing = [{"title": "TCX: Thông báo chào bán trái phiếu", "summary": "", "link": "https://cafef.vn/du-lieu/TCX-2/b.chn",
                "published": datetime(2026, 9, 10, 8, 0, tzinfo=vnnews.HANOI), "outlet": "CafeF", "section": "tin theo mã"}]
    monkeypatch.setattr(vnnews, "fetch_symbol_news", lambda code, start_dt=None, **k: listing)
    out = vnnews.get_news("TCX", "2026-09-07", "2026-09-14")
    assert "### TCX: Thông báo chào bán trái phiếu" in out and "unavailable" not in out
    out = vnnews.get_news("TCX", "2026-09-20", "2026-09-27")
    assert out.startswith("No article naming TCX in the Vietnamese press between 2026-09-20 and 2026-09-27")


@pytest.mark.unit
def test_a_pass_over_the_feeds_serves_the_calls_after_it(monkeypatch):
    reads = []

    def feed(outlet, section, url, timeout=0):
        reads.append(url)
        return [{"title": f"{outlet} {section}", "summary": "", "link": url, "published": None,
                 "outlet": outlet, "section": section}]

    monkeypatch.setattr(vnnews, "fetch_feed", feed)
    first = vnnews.fetch_all()
    assert vnnews.fetch_all() == first and len(reads) == len(vnnews.FEEDS)     # one read for both calls
    monkeypatch.setattr(vnnews, "FEED_TTL_SECONDS", 0)
    vnnews.fetch_all()
    assert len(reads) == 2 * len(vnnews.FEEDS)                                 # read again once it is stale


@pytest.mark.unit
def test_a_pass_in_which_no_feed_answered_is_not_kept(monkeypatch):
    calls = []
    monkeypatch.setattr(vnnews, "fetch_feed", lambda *a, **k: calls.append(1))
    assert vnnews.fetch_all() == ([], 0) and vnnews.fetch_all() == ([], 0)
    assert len(calls) == 2 * len(vnnews.FEEDS)


@pytest.mark.unit
def test_market_commentary_reads_the_analysts_sections_only(monkeypatch):
    def item(section, title, when):
        return {"title": title, "summary": f"{title} summary", "link": f"https://x/{title}", "outlet": "Vietstock",
                "section": section, "published": datetime(2026, 11, int(when), 19, 0, tzinfo=vnnews.HANOI)}

    items = [item("ý kiến chuyên gia", "Góc nhìn 03/11", 2), item("nhận định thị trường", "Nhận định 02/11", 1),
             item("cổ tức", "DBT trả cổ tức", 2), item("phân tích kỹ thuật", "PTKT tháng trước", 1)]
    items[3]["published"] = datetime(2026, 10, 1, tzinfo=vnnews.HANOI)                    # outside the window
    monkeypatch.setattr(vnnews, "fetch_all", lambda: (items, 3))
    out = vnnews.market_commentary("2026-10-31", "2026-11-03")
    assert out.index("Góc nhìn 03/11") < out.index("Nhận định 02/11")                       # newest first
    assert "DBT" not in out and "PTKT" not in out and "(source: Vietstock, ý kiến chuyên gia" in out


@pytest.mark.unit
def test_an_article_in_several_feeds_keeps_every_section(monkeypatch):
    def feed(outlet, section, url, timeout=0):
        return [{"title": "Góc nhìn 03/11", "summary": "", "link": "https://x/1", "outlet": outlet,
                 "section": section, "published": datetime(2026, 11, 2, 19, 36, tzinfo=vnnews.HANOI)}]

    monkeypatch.setattr(vnnews, "fetch_feed", feed)
    items, _ = vnnews.fetch_all([("Vietstock", "chứng khoán", "a"), ("Vietstock", "ý kiến chuyên gia", "b")])
    assert len(items) == 1 and items[0]["section"] == "chứng khoán"
    assert items[0]["sections"] == ["chứng khoán", "ý kiến chuyên gia"]
    monkeypatch.setattr(vnnews, "fetch_all", lambda: (items, 2))
    assert "Góc nhìn 03/11" in vnnews.market_commentary("2026-11-02", "2026-11-03")


@pytest.mark.unit
def test_a_bare_two_digit_offset_is_hours():
    parsed = vnnews.parse_date("Wed, 04 Nov 2026 21:49:00 +07")
    assert parsed.utcoffset().total_seconds() == 7 * 3600 and parsed.hour == 21
    assert vnnews.parse_date("Wed, 04 Nov 2026 21:49:00 +0700") == parsed
    assert vnnews.parse_date("Wed, 04 Nov 2026 14:49:00 GMT") == parsed


@pytest.mark.unit
def test_the_vtv_feeds_are_read():
    assert {("VTV", "kinh tế"), ("VTV", "tài chính")} <= {(o, s) for o, s, _u in vnnews.FEEDS}

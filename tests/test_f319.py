"""F319 forum posts for a Vietnamese listing: the board and thread pages are parsed
as newf319.com serves them (XenForo 1.x), only robots-allowed paths are read,
posts are trimmed to the window, and the Sentiment Analyst reads F319 in place
of StockTwits for a Vietnamese listing.
"""

from __future__ import annotations

from datetime import datetime
from unittest import mock

import pytest

from tradingagents.dataflows.vendors import f319

# Markup as the board serves it, trimmed to what the parsers read.
LISTING = """
<ol class="discussionListItems">
<li id="thread-1804467" class="discussionListItem visible sticky  " data-author="tio361">
 <h3 class="title"><a href="threads/quy-dinh-dien-dan.1804467/" class="PreviewTooltip">Quy định diễn đàn F319.COM</a></h3>
 <span class="itemPageNav"><a href="threads/quy-dinh-dien-dan.1804467/page-98">98</a></span>
 <div class="listBlock lastPost posterAvatar"><dl class="lastPostInfo"><dd class="muted"><a class="dateTime">
 <abbr class="DateTime" data-time="{recent}" data-datestring="26/10/2026">26/10/2026 lúc 10:32</abbr></a></dd></dl></div>
</li>
<li id="thread-1957500" class="discussionListItem visible  " data-author="bia_sg">
 <h3 class="title"><a href="threads/fpt-cong-nghe-dan-song.1957500/" class="PreviewTooltip">FPT &amp; c&#244;ng ngh&#7879; d&#7851;n s&#243;ng 2026</a></h3>
 <span class="itemPageNav"><a href="threads/fpt-cong-nghe-dan-song.1957500/page-2">2</a><a href="threads/fpt-cong-nghe-dan-song.1957500/page-3">3</a></span>
 <div class="listBlock lastPost posterAvatar"><dl class="lastPostInfo"><dd class="muted"><a class="dateTime">
 <abbr class="DateTime" data-time="{recent}" data-datestring="26/10/2026">26/10/2026 lúc 10:30</abbr></a></dd></dl></div>
</li>
<li id="thread-1835579" class="discussionListItem visible  " data-author="timestock">
 <h3 class="title"><a href="threads/fpts-chung-khoan.1835579/">FPTS - Chứng khoán FPT bứt phá</a></h3>
 <div class="listBlock lastPost posterAvatar"><dl class="lastPostInfo"><dd class="muted"><a class="dateTime">
 <span class="DateTime" title="14/10/2026 lúc 09:01">14/10/2026</span></a></dd></dl></div>
</li>
</ol>
"""

THREAD_PAGE = """
<li id="post-1" class="message  " data-author="bia_sg">
 <a href="threads/x/page-3#post-1" title="Permalink" class="datePermalink">24/10/2026, 09:15</a>
 <div class="messageContent"><article><blockquote class="messageText ugc baseHtml">
 <div class="bbCodeBlock bbCodeQuote" data-author="ai_do"> <aside> <div class="attribution type">ai_do đã viết:
 <a href="goto/post?id=1" class="AttributionLink">&uarr;</a></div>
 <blockquote class="quoteContainer"><div class="quote">người khác nói gì đó</div><div class="quoteExpand">Xem tất cả</div></blockquote>
 </aside> </div>FPT về 56 là múc, quý 3 lợi nhuận tăng 20%<br /> giữ dài hạn</blockquote></article></div>
</li>
<li id="post-2" class="message  " data-author="gau_den">
 <a href="threads/x/page-3#post-2" title="Permalink" class="datePermalink">25/10/2026, 16:51</a>
 <div class="messageContent"><article><blockquote class="messageText ugc baseHtml">Khối ngoại xả mạnh, cẩn thận &amp; chờ tín hiệu</blockquote></article></div>
</li>
<li id="post-3" class="message  " data-author="old_hand">
 <a href="threads/x/page-3#post-3" title="Permalink" class="datePermalink">01/09/2026, 08:00</a>
 <div class="messageContent"><article><blockquote class="messageText ugc baseHtml">bài cũ</blockquote></article></div>
</li>
"""

RECENT = int(datetime(2026, 10, 26, 3, 30).timestamp())


def _pages(**overrides):
    """A fake ``_get``: the board listing, the FPT thread's pages, and 404 elsewhere."""
    pages = {
        f319.BOARD: LISTING.format(recent=RECENT),
        **{f"{f319.BOARD}page-{n}": "<ol class=\"discussionListItems\"></ol>" for n in range(2, 11)},
        "threads/fpt-cong-nghe-dan-song.1957500/page-3": THREAD_PAGE,
        "threads/fpt-cong-nghe-dan-song.1957500/page-2": "",
        "threads/fpts-chung-khoan.1835579/": "",      # names FPT in its title; no posts read from it
        **overrides,
    }
    seen = []

    def get(path, timeout):
        seen.append(path)
        if path not in pages:
            raise OSError(f"no such page {path}")
        return pages[path]

    return get, seen


@pytest.mark.unit
def test_the_board_listing_is_parsed():
    threads = f319.parse_listing(LISTING.format(recent=RECENT))
    assert [t["id"] for t in threads] == ["1804467", "1957500", "1835579"]
    sticky, fpt, fpts = threads
    assert sticky["sticky"] and not fpt["sticky"]
    assert fpt["title"] == "FPT & công nghệ dẫn sóng 2026"
    assert fpt["href"] == "threads/fpt-cong-nghe-dan-song.1957500/"
    assert fpt["last_page"] == 3 and fpts["last_page"] == 1
    assert fpt["last_post_at"].timestamp() == RECENT
    assert fpts["last_post_at"] == datetime(2026, 10, 14, 9, 1, tzinfo=f319.HANOI)


@pytest.mark.unit
def test_posts_are_parsed_without_quoted_text():
    posts = f319.parse_posts(THREAD_PAGE)
    assert [p["author"] for p in posts] == ["bia_sg", "gau_den", "old_hand"]
    assert posts[0]["body"] == "FPT về 56 là múc, quý 3 lợi nhuận tăng 20% giữ dài hạn"
    assert "người khác" not in posts[0]["body"] and "đã viết" not in posts[0]["body"]
    assert posts[1]["body"] == "Khối ngoại xả mạnh, cẩn thận & chờ tín hiệu"
    assert posts[1]["created_at"] == datetime(2026, 10, 25, 16, 51, tzinfo=f319.HANOI)


@pytest.mark.unit
@pytest.mark.parametrize("title, code, named", [
    ("FPT & công nghệ dẫn sóng", "FPT", True),
    ("$FPT: múc", "FPT", True),
    ("FPTS - Chứng khoán FPT", "FPT", True),
    ("FPTS bứt phá", "FPT", False),
    ("Hòa Phát (HPG)", "HPG", True),
    ("VN-Index 1500", "FPT", False),
])
def test_a_title_names_the_ticker_as_its_own_word(title, code, named):
    assert f319.mentions(title, code) is named


@pytest.mark.unit
@pytest.mark.parametrize("title, code, surest", [
    ("HPG - Đón chào kỷ nguyên mới", "HPG", True),
    ("Hòa Phát (HPG) tăng tốc", "HPG", True),
    ("$FPT về 56 là múc", "FPT", True),
    ("Tôi mua SSI", "SSI", False),
    ("FOC _ CTCP Dịch vụ Trực tuyến FPT ONLINE", "FPT", False),
    ("TCB trả cổ tức", "TCB", True),
])
def test_titles_that_write_the_code_as_a_code_are_read_first(title, code, surest):
    assert (f319.rank(title, code) == 0) is surest


@pytest.mark.unit
def test_posts_in_the_window_are_listed_from_the_threads_named_for_the_ticker():
    get, seen = _pages()
    with mock.patch.object(f319, "_get", get):
        out = f319.fetch_f319_posts("FPT.VN", start_date="2026-10-19", end_date="2026-10-26", pause=0)
    assert out.startswith("Total: 2 most-recent posts from 2 F319 thread(s) named for FPT")
    assert "[2026-10-25 16:51 · @gau_den · no-label · thread: FPT & công nghệ dẫn sóng 2026] Khối ngoại" in out
    assert "bài cũ" not in out                     # before the window
    assert "FPTS" not in out.split("\n\n", 1)[1]   # the FPTS thread is another listing
    assert seen[0] == f319.BOARD and "threads/fpt-cong-nghe-dan-song.1957500/page-3" in seen
    assert not any("search" in path or "posts/" in path for path in seen)


@pytest.mark.unit
def test_a_window_before_the_board_s_reach_is_unavailable_not_silence():
    get, _ = _pages()
    with mock.patch.object(f319, "_get", get):
        out = f319.fetch_f319_posts("FPT", start_date="2026-05-01", end_date="2026-05-08", pause=0)
    assert "none of their latest posts falls in 2026-05-01..2026-05-08" in out


@pytest.mark.unit
def test_a_ticker_no_thread_names_is_reported_as_not_found_on_the_board():
    listing = LISTING.format(recent=RECENT)
    pages = {f319.BOARD: listing, **{f"{f319.BOARD}page-{n}": listing for n in range(2, 11)}}
    with mock.patch.object(f319, "_get", lambda path, timeout: pages[path]):
        out = f319.fetch_f319_posts("VNM", pause=0)
    assert out.startswith("<no F319 thread names VNM among the 30 latest threads")


@pytest.mark.unit
def test_a_failed_fetch_is_a_placeholder_never_an_error():
    with mock.patch.object(f319, "_get", side_effect=TimeoutError("slow")):
        assert f319.fetch_f319_posts("FPT", pause=0) == "<f319 unavailable: TimeoutError>"


@pytest.mark.unit
def test_a_thread_page_that_fails_after_the_board_was_read_is_reported():
    get, _ = _pages(**{"threads/fpt-cong-nghe-dan-song.1957500/page-3": None})
    with mock.patch.object(f319, "_get", lambda path, timeout: get(path, timeout) or (_ for _ in ()).throw(OSError("down"))):
        out = f319.fetch_f319_posts("FPT", pause=0)
    assert out == "<f319 unavailable: OSError while reading the threads about FPT>"


@pytest.mark.unit
def test_a_bare_code_reads_as_vietnamese_only_when_tcbs_lists_it(monkeypatch):
    from tradingagents.agents.analysts import sentiment_analyst
    from tradingagents.dataflows.vendors import tcbs

    tcbs.listing_code.cache_clear()
    with mock.patch.dict("sys.modules", {"vnstock": None}):
        monkeypatch.setattr(tcbs, "signed_in", lambda: False)
        assert not sentiment_analyst._ticker_names_vietnam("FPT")
        assert sentiment_analyst._ticker_names_vietnam("FPT.VN")
        tcbs.listing_code.cache_clear()
        monkeypatch.setattr(tcbs, "signed_in", lambda: True)
        monkeypatch.setattr(tcbs, "fetch_security", lambda code: {"symbol": "FPT"} if code == "FPT" else {})
        assert sentiment_analyst._ticker_names_vietnam("FPT")
        assert not sentiment_analyst._ticker_names_vietnam("NVDA")
    tcbs.listing_code.cache_clear()


@pytest.mark.unit
def test_the_screen_drops_off_topic_posts_and_heads_the_block():
    get, _ = _pages()
    with mock.patch.object(f319, "_get", get):
        out = f319.fetch_f319_posts("FPT", start_date="2026-10-19", end_date="2026-10-26", pause=0,
                                    screen=lambda posts: ([False, True], "Screened by Jev: 1 of 2"))
    assert out.startswith("Screened by Jev: 1 of 2\n\nTotal: 1 most-recent posts")
    assert "bia_sg" in out and "gau_den" not in out      # posts are newest first; the first was dropped


@pytest.mark.unit
def test_a_symbol_tcbs_cannot_hold_is_not_a_vietnamese_listing():
    from tradingagents.agents.analysts import sentiment_analyst

    assert sentiment_analyst.is_vietnamese_listing("FPT.VN")
    assert sentiment_analyst.is_vietnamese_listing("AMD")       # spelled like one; the vendor chain decides
    assert not sentiment_analyst.is_vietnamese_listing("0700.HK")
    assert not sentiment_analyst.is_vietnamese_listing("BTC-USD")
    assert sentiment_analyst._ticker_names_vietnam("FPT.VN")


@pytest.mark.unit
def test_the_sentiment_analyst_reads_f319_for_a_vietnamese_listing(monkeypatch):
    from langchain_core.messages import AIMessage

    from tradingagents.agents.analysts import sentiment_analyst

    calls = []
    monkeypatch.setattr(sentiment_analyst, "_ticker_names_vietnam", lambda t: t.upper().endswith(".VN"))
    monkeypatch.setattr(sentiment_analyst, "jev_screen", lambda ticker: None)
    monkeypatch.setattr(sentiment_analyst.get_news, "func", lambda *a: "news")
    monkeypatch.setattr(sentiment_analyst, "fetch_f319_posts", lambda *a, **k: calls.append("f319") or "f319 posts")
    monkeypatch.setattr(sentiment_analyst, "fetch_stocktwits_messages",
                        lambda *a, **k: calls.append("stocktwits") or "st")
    monkeypatch.setattr(sentiment_analyst, "fetch_reddit_posts", lambda *a, **k: calls.append("reddit") or "rd")
    prompts = []

    class _LLM:
        def with_structured_output(self, *a, **k):
            raise NotImplementedError

        def invoke(self, messages):
            prompts.append(messages[0].content)
            return AIMessage(content="report")

    node = sentiment_analyst.create_sentiment_analyst(_LLM())
    node({"company_of_interest": "FPT.VN", "trade_date": "2026-10-24", "messages": []})
    assert calls == ["f319"]
    assert "F319 forum posts" in prompts[0] and "f319 posts" in prompts[0]
    assert "reddit skipped" in prompts[0] and "StockTwits" not in prompts[0]

    calls.clear()
    node({"company_of_interest": "NVDA", "trade_date": "2026-10-24", "messages": []})
    assert calls == ["stocktwits", "reddit"]
    assert "StockTwits messages" in prompts[1] and "F319" not in prompts[1]

"""Brokers' research reports: read into notes, then each listing's calls point in time,
the strategy reports, and what is new since the morning."""

import json
from datetime import date

import pytest

from tests.test_rank import FakeLLM
from tradingagents import daily, rank, research

REPORT = "VIETCAP RESEARCH — HPG: Mua, giá mục tiêu 32,5 nghìn đồng. " * 20


def _note(broker="Vietcap", day="2026-10-20", calls=(("HPG", "buy", 32_500),), kind="company", view=""):
    return research.ResearchNote(broker=broker, report_date=day, kind=kind, title=f"{broker} on {day}",
                                 calls=[research.StockCall(symbol=s, rating=r, target_price=t) for s, r, t in calls],
                                 market_view=view, thesis="Steel margins recover.", risks=["China exports"])


@pytest.fixture
def config(tmp_path):
    return {"research_dir": str(tmp_path / "research")}


def _seed(config, *notes):
    research._save_notes(config, [{**n.model_dump(), "source": "x.pdf", "note": f"{i}.md",
                                   "ingested_at": f"2026-11-0{i + 1}T08:00:00"} for i, n in enumerate(notes)])


@pytest.mark.unit
def test_ingest_reads_each_report_into_a_note_and_archives_it(config):
    inbox = research.research_dir(config) / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "vietcap_hpg.md").write_text(REPORT, encoding="utf-8")
    (inbox / "scan.txt").write_text("tiny", encoding="utf-8")                      # no text to read
    (inbox / "notes.docx").write_text("ignored", encoding="utf-8")                 # not a report kind
    (inbox / ".DS_Store").write_text("ignored", encoding="utf-8")                  # not even worth a line
    answers = {"Research Note": _note(calls=(("hpg.vn", "buy", 32_500),), day="20/10/2026")}
    llm = FakeLLM(lambda prompt, schema: answers["Research Note"])

    results = research.ingest(config, llm=llm)
    assert [(name, problem) for name, _, problem in results] == [
        ("notes.docx", "not read: only .pdf, .md, .txt"), ("scan.txt", "no text layer (a scanned PDF?)"),
        ("vietcap_hpg.md", "")]
    root = research.research_dir(config)
    assert not (inbox / "vietcap_hpg.md").exists() and (root / "archive" / "vietcap_hpg.md").exists()
    assert (inbox / "scan.txt").exists()                                            # left for a look
    [entry] = json.loads((root / "index.json").read_text())
    assert entry["calls"][0]["symbol"] == "HPG" and entry["source"] == "vietcap_hpg.md"
    assert entry["report_date"] == date.today().isoformat()                          # unreadable date: the file's
    md = (root / "reports" / entry["note"]).read_text()
    assert "- Broker: Vietcap" in md and "| HPG | buy | 32,500 |" in md and "## Report text" in md
    assert "32,5 nghìn" in llm.prompts[0]


@pytest.mark.unit
def test_each_broker_s_latest_call_before_the_day_with_the_target_s_distance(config):
    _seed(config, _note("Vietcap", "2026-06-01", (("HPG", "hold", 28_000),)),
          _note("Vietcap", "2026-10-20", (("HPG", "buy", 32_500),)),
          _note("SSI", "2026-10-25", (("HPG", "outperform", 30_000), ("HSG", "hold", None))),
          _note("MBS", "2026-11-10", (("HPG", "sell", 18_000),)),                   # after the day: unseen
          _note("KBSV", "2026-01-02", (("HPG", "sell", 15_000),)))                  # too old to be current
    calls = research.calls_for(config, "HPG", "2026-11-03")
    assert [(c["broker"], c["rating"]) for c in calls] == [("SSI", "outperform"), ("Vietcap", "buy")]
    text = research.broker_views(config, "HPG", "2026-11-03", 25_000)
    assert text.startswith("Brokers' calls on HPG (2): 1 outperform, 1 buy; mean target 31,250 (+25% from 25,000)")
    assert "- Vietcap 2026-10-20: buy, target 32,500 (+30% from 25,000)" in text
    assert research.broker_views(config, "FPT", "2026-11-03") == ""


@pytest.mark.unit
def test_market_reports_and_what_is_new_since_the_morning(config):
    _seed(config, _note("SSI", "2026-10-28", (), kind="market", view="VN-Index 1,650-1,800 in Q4"),
          _note("Vietcap", "2026-10-30", (("HPG", "buy", 32_500),)),
          _note("BSC", "2026-10-30", (("FPT", "buy", 120_000),)))
    assert "SSI 2026-10-28, SSI on 2026-10-28: VN-Index 1,650-1,800 in Q4" in research.market_reports(config, "2026-11-03")
    assert research.market_reports(config, "2026-12-30") == ""                       # older than a month
    new = research.new_since(config, "2026-11-01T12:00:00", ["HPG", "TCB"])
    assert [n["broker"] for n in new] == ["Vietcap"]                                   # FPT is not held or planned
    assert len(research.new_since(config, None, ["HPG"])) == 2                         # the market report too


@pytest.mark.unit
def test_the_card_and_the_committee_read_the_brokers(config):
    _seed(config, _note("Vietcap", "2026-10-20", (("HPG", "buy", 32_500),)))
    row = {"symbol": "HPG", "price_vnd": 26_000, "combined": 0.6}
    views = rank.broker_views(config, "HPG", "2026-11-03", row)
    assert "Brokers' calls on HPG (1): 1 buy; mean target 32,500 (+25% from 26,000)" in views
    assert views in rank.card_prompt(row, "", "", "", "2026-11-03", views)
    card = rank.Card(symbol="HPG", verdict="candidate", conviction=4, thesis="t", strengths=[], risks=[])
    brief = rank.committee_brief(["HPG"], {"HPG": row}, {"HPG": card}, {}, "", "", "", brokers={"HPG": views})
    assert "- Brokers' calls on HPG (1)" in brief


def _drop(config, **reports):
    inbox = research.research_dir(config) / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for name, text in reports.items():
        (inbox / f"{name}.md").write_text(text, encoding="utf-8")
    return inbox


@pytest.mark.unit
def test_a_failure_midway_keeps_what_was_read_and_leaves_the_rest(config):
    inbox = _drop(config, a=REPORT, b=REPORT + "b", c=REPORT + "c")

    def answer(prompt, schema):
        if '"b.md"' in prompt:
            raise RuntimeError("quota spent")
        return _note()

    results = research.ingest(config, llm=FakeLLM(answer))
    assert [(name, problem) for name, _, problem in results] == [
        ("a.md", ""), ("b.md", "the model failed: quota spent"), ("c.md", "")]
    assert sorted(n["source"] for n in research.load_notes(config)) == ["a.md", "c.md"]
    assert [p.name for p in inbox.glob("*")] == ["b.md"]


@pytest.mark.unit
def test_a_report_already_read_costs_nothing_and_leaves_one_note(config):
    llm = FakeLLM(lambda prompt, schema: _note())
    inbox = _drop(config, first=REPORT)
    research.ingest(config, llm=llm)
    _drop(config, first=REPORT, copy=REPORT)
    assert [(n, p) for n, _, p in research.ingest(config, llm=llm)] == [("copy.md", "already read"), ("first.md", "already read")]
    assert len(llm.prompts) == 1 and len(research.load_notes(config)) == 1
    assert not list(inbox.glob("*"))
    assert research.load_notes(config)[0]["schema_version"] == research.SCHEMA_VERSION


@pytest.mark.unit
def test_two_reports_of_a_name_and_a_day_keep_their_own_files(config):
    root = research.research_dir(config)
    llm = FakeLLM(lambda prompt, schema: _note())
    _drop(config, same=REPORT)
    research.ingest(config, llm=llm)
    _drop(config, same=REPORT + " another")
    research.ingest(config, llm=llm)
    assert len(list((root / "archive").glob("*"))) == 2 and len(list((root / "reports").glob("*"))) == 2
    assert len({n["note"] for n in research.load_notes(config)}) == 2


@pytest.mark.unit
def test_reread_replaces_the_notes_and_keeps_when_they_first_arrived(config):
    root = research.research_dir(config)
    _drop(config, old=REPORT)
    research.ingest(config, llm=FakeLLM(lambda prompt, schema: _note()))
    [entry] = research.load_notes(config)
    legacy = {k: v for k, v in entry.items() if k != "sha256"}                        # a note from before the digest
    research._save_notes(config, [{**legacy, "ingested_at": "2026-11-01T08:00:00"}])

    mention = research.StockMention(symbol="ssi.vn", view="P/E 13.8x")
    better = _note(broker="TCBS", calls=(), kind="sector").model_copy(update={"mentions": [mention]})
    results = research.ingest(config, llm=FakeLLM(lambda prompt, schema: better), reread=True)
    assert [p for _, _, p in results] == [""]
    [entry] = research.load_notes(config)
    assert entry["mentions"] == [{"symbol": "SSI", "view": "P/E 13.8x"}] and entry["sha256"]
    assert entry["ingested_at"] == "2026-11-01T08:00:00"                              # not news to the morning again
    assert [p.name for p in (root / "reports").glob("*")] == [entry["note"]]          # the old note's file is gone
    assert (root / "archive" / "old.md").exists()


@pytest.mark.unit
def test_a_mention_needs_a_listing_s_code_and_is_not_also_a_call(config):
    note = _note(calls=(("HPG", "buy", 32_500),)).model_copy(update={"mentions": [
        research.StockMention(symbol="HPG", view="rated already"), research.StockMention(symbol="Top 10", view="no code"),
        research.StockMention(symbol="hsg.vn", view="kept")]})
    assert [m.symbol for m in research._clean_note(note, "2026-11-05").mentions] == ["HSG"]


@pytest.mark.unit
def test_the_card_reads_the_thesis_and_risks_and_no_rating_is_no_vote(config):
    _seed(config, _note("TCBS", "2026-11-05", (("PVT", "n/a", None),)),
          _note("Vietcap", "2026-10-20", (("PVT", "buy", 30_000),)))
    text = research.broker_views(config, "PVT", "2026-11-06", 21_000)
    assert text.startswith("Brokers' calls on PVT (2): 1 buy, 1 no rating; mean target 30,000 (+43% from 21,000)")
    assert "- TCBS 2026-11-05: no rating\n  Thesis: Steel margins recover.\n  Risks: China exports" in text
    _seed(config, _note("TCBS", "2026-11-05", (("PVD", "n/a", None),)))
    assert research.broker_views(config, "PVD", "2026-11-06").startswith("Brokers' calls on PVD (1): 1 no rating\n")


@pytest.mark.unit
def test_a_long_thesis_is_cut_at_a_word(config):
    assert research._short("word " * 1000, 20) == "word word word word…"
    assert research._short("a  b\nc") == "a b c"


@pytest.mark.unit
def test_a_sector_report_reaches_the_listings_it_names_the_strategist_and_the_morning(config):
    mention = research.StockMention(symbol="SSI", view="P/E 13.8x below the sector's 16.5x")
    sector = _note("TCBS", "2026-11-05", (), kind="sector").model_copy(update={"mentions": [mention]})
    _seed(config, sector, *[_note(f"B{i}", f"2026-11-0{i}", (), kind="market", view="flat") for i in range(1, 7)])
    text = research.broker_views(config, "SSI", "2026-11-06", 30_000)
    assert text == ("Brokers' reports naming SSI without rating it:\n"
                    "- TCBS 2026-11-05, TCBS on 2026-11-05: P/E 13.8x below the sector's 16.5x")
    assert research.broker_views(config, "SSI", "2026-11-04") == ""                     # point in time
    lines = research.market_reports(config, "2026-11-06").splitlines()
    assert len(lines) == 6 and lines[-1].startswith("- TCBS 2026-11-05")                 # five views, then the sector's
    assert "TCBS" in [n["broker"] for n in research.new_since(config, None, ["SSI"])]
    assert "TCBS" not in [n["broker"] for n in research.new_since(config, None, ["HPG"])]


EMAIL_LINK = ("https://y1ghrnzq.r.ap-southeast-1.awstrack.me/L0/https:%2F%2Fwww.tcbs.com.vn%2Fwp-content%2Fuploads%2F2026"
              "%2F11%2F20261105_PVT_Bao_cao.pdf%3Futm_source=email%26utm_campaign=701G%26utm_medium=all-kh"
              "/1/010e01a1abcf11b6-2e7ba184-000000/lPCmxY7_UpnzQbZm5pSccRJUdmU=258")
REPORT_LINK = "https://www.tcbs.com.vn/wp-content/uploads/2026/11/20261105_PVT_Bao_cao.pdf"


@pytest.mark.unit
def test_an_email_s_link_comes_down_to_the_report_s_own():
    assert research.clean_url(EMAIL_LINK) == REPORT_LINK
    assert research.clean_url("https://x.vn/a.pdf?id=7&utm_source=e") == "https://x.vn/a.pdf?id=7"
    assert research.split_urls([f"{EMAIL_LINK}, {REPORT_LINK}", "https://x.vn/a,b.pdf"]) == [
        EMAIL_LINK, REPORT_LINK, "https://x.vn/a,b.pdf"]


@pytest.mark.unit
def test_links_are_saved_to_the_inbox_and_a_bad_one_is_reported(config):
    asked = []

    def fetch(url):
        asked.append(url)
        if "login" in url:
            return b"<html>sign in</html>", url
        if "dead" in url:
            raise OSError("404")
        return b"%PDF-1.4 body", url

    failed = research.fetch_urls(config, [f"{EMAIL_LINK}, https://x.vn/login.pdf", "https://x.vn/dead.pdf"], fetch=fetch)
    assert asked[0] == REPORT_LINK
    assert [(u, p) for u, _, p in failed] == [("https://x.vn/login.pdf", "not a PDF (the link may need signing in)"),
                                              ("https://x.vn/dead.pdf", "download failed: 404")]
    inbox = research.research_dir(config) / "inbox"
    assert [p.name for p in inbox.glob("*")] == ["20261105_PVT_Bao_cao.pdf"]


@pytest.mark.unit
def test_a_link_s_name_cannot_leave_the_folder_and_a_new_file_keeps_the_old(config, tmp_path):
    folder = tmp_path / "in"
    path, _ = research.download("https://x.vn/..%2F..%2Fevil", folder, fetch=lambda u: (b"%PDF-a", u))
    assert path.parent == folder and "/" not in path.name and path.suffix == ".pdf"
    other, _ = research.download("https://x.vn/evil.pdf", folder, fetch=lambda u: (b"%PDF-b", u))
    assert other != path and path.read_bytes() == b"%PDF-a" and other.read_bytes() == b"%PDF-b"


def _pdf_with_text(text: str) -> bytes:
    """A one-page PDF in the plainest form a reader accepts."""
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % xref


@pytest.mark.unit
def test_a_pdf_s_text_layer_is_read(tmp_path):
    pytest.importorskip("pdfplumber")
    path = tmp_path / "r.pdf"
    path.write_bytes(_pdf_with_text("HPG target 32500"))
    assert "HPG target 32500" in research.read_text(path)


@pytest.mark.unit
def test_the_morning_names_what_a_report_only_mentions(config):
    mention = research.StockMention(symbol="SSI", view="P/E 13.8x")
    sector = _note("TCBS", "2026-11-05", (), kind="sector").model_copy(update={"mentions": [mention]})
    _seed(config, sector)
    morning = daily.Morning("VN30", "2026-11-06", None, research=research.new_since(config, None, ["SSI"]))
    assert "- TCBS 2026-11-05: TCBS on 2026-11-05; nhắc đến SSI" in str(daily.morning_parts(morning))


@pytest.mark.unit
def test_one_broker_s_several_reports_on_a_listing_all_reach_its_card(config):
    def naming(day, kind, view):
        return _note("TCBS", day, (), kind=kind).model_copy(update={
            "title": view, "mentions": [research.StockMention(symbol="TCB", view=view)]})

    _seed(config, naming("2026-10-30", "company", "peer table"), naming("2026-10-30", "market", "allocation"),
          naming("2026-10-19", "sector", "circular"), naming("2026-10-14", "sector", "credit"),
          naming("2026-10-01", "sector", "oldest"))
    assert [m["view"] for m in research.mentions_for(config, "TCB", "2026-11-06")] == [
        "allocation", "peer table", "circular", "credit"]


@pytest.mark.unit
def test_a_report_of_the_day_itself_waits_for_the_next_day(config):
    mention = research.StockMention(symbol="SSI", view="cheap")
    _seed(config, _note("TCBS", "2026-11-05", (("HPG", "buy", 32_500),)).model_copy(update={"mentions": [mention]}),
          _note("SSI", "2026-11-05", (), kind="market", view="flat"))
    assert research.calls_for(config, "HPG", "2026-11-05") == []
    assert research.mentions_for(config, "SSI", "2026-11-05") == []
    assert research.market_reports(config, "2026-11-05") == ""
    assert research.calls_for(config, "HPG", "2026-11-06") and research.market_reports(config, "2026-11-06")


@pytest.mark.unit
def test_a_rating_needs_a_stance_on_the_stock_itself():
    llm = FakeLLM(lambda prompt, schema: _note())
    research.extract(llm, REPORT, "r.md")
    assert "is not one unless the report also" in llm.prompts[0]
    assert '"buy" needs the word itself' in llm.prompts[0]


@pytest.mark.unit
def test_reread_only_the_named_reports(config):
    _drop(config, MWG_report=REPORT, HPG_report=REPORT + "x")
    research.ingest(config, llm=FakeLLM(lambda prompt, schema: _note()))
    llm = FakeLLM(lambda prompt, schema: _note())
    assert [n for n, _, _ in research.ingest(config, llm=llm, reread=True, only=["mwg"])] == ["MWG_report.md"]
    assert len(llm.prompts) == 1 and len(research.load_notes(config)) == 2


PAGE = """<a href="/wp-content/uploads/2026/11/20261106_HPG_Bao_cao.pdf">Tải</a>
<a href='https://www.tcbs.com.vn/wp-content/uploads/2026/11/20261106_HPG_Bao_cao.pdf'>Xem</a>
<a href="https://www.tcbs.com.vn/wp-content/uploads/2026/11/20261106_XYZ_Bao_cao.pdf">Tải</a>
<a href="https://www.tcbs.com.vn/wp-content/uploads/2026/11/20261106_Bao_cao_nganh_Thep.pdf">Tải</a>
<a href="https://www.tcbs.com.vn/wp-content/uploads/2026/11/20261106_TPVN_Trai_phieu.pdf">Tải</a>
<a href="https://www.tcbs.com.vn/wp-content/uploads/2026/11/20261105_FPT_Bao_cao.pdf">Tải</a>
<a href="/thong-tin/khac/">Khác</a>"""


def _site(fetched):
    def fetch(url):
        fetched.append(url)
        if url == research.LISTING_URL:
            return PAGE.encode(), url
        return b"%PDF-1.4 " + url.encode(), url
    return fetch


@pytest.fixture
def pdf_text(monkeypatch):
    monkeypatch.setattr(research, "read_text", lambda path: f"{path.name} " + REPORT)


@pytest.mark.unit
def test_the_list_s_links_are_absolute_and_once_each():
    links = research.listing_links(PAGE)
    assert links[0] == "https://www.tcbs.com.vn/wp-content/uploads/2026/11/20261106_HPG_Bao_cao.pdf" and len(links) == 5


@pytest.mark.unit
def test_a_scan_reads_what_matters_once_and_never_fetches_it_again(config, pdf_text):
    _seed(config, _note())
    research._save_notes(config, [{**research.load_notes(config)[0], "source": "20261105_FPT_Bao_cao.pdf"}])
    fetched = []
    llm = FakeLLM(lambda prompt, schema: _note("TCBS", "2026-11-06", (("HPG", "n/a", None),)))
    scan = research.scan_listing(config, ["HPG", "FPT"], llm=llm, fetch=_site(fetched))
    assert sorted(r["file"] for r in scan.read) == ["20261106_Bao_cao_nganh_Thep.pdf", "20261106_HPG_Bao_cao.pdf",
                                                    "20261106_TPVN_Trai_phieu.pdf"]
    assert scan.seen == 1 and scan.skipped == ["XYZ"] and not scan.failed and not scan.problem
    assert not any("FPT" in u or "XYZ" in u for u in fetched)                          # not even downloaded
    calls = len(llm.prompts)

    fetched.clear()
    again = research.scan_listing(config, ["HPG", "FPT"], llm=llm, fetch=_site(fetched))
    assert fetched == [research.LISTING_URL] and again.read == [] and again.seen == 4
    assert len(llm.prompts) == calls


@pytest.mark.unit
def test_a_scan_takes_at_most_its_limit_and_the_rest_wait_for_the_next(config, pdf_text):
    llm = FakeLLM(lambda prompt, schema: _note("TCBS", "2026-11-06", (), kind="sector"))
    first = research.scan_listing(config, ["HPG"], llm=llm, fetch=_site([]), limit=1)
    assert [r["file"] for r in first.read] == ["20261106_HPG_Bao_cao.pdf"]
    second = research.scan_listing(config, ["HPG"], llm=llm, fetch=_site([]), limit=1)
    assert [r["file"] for r in second.read] == ["20261106_Bao_cao_nganh_Thep.pdf"] and second.seen == 1


@pytest.mark.unit
def test_a_blocked_list_is_reported_once_and_nothing_else_is_tried(config):
    asked = []

    def fetch(url):
        asked.append(url)
        raise OSError("403 Client Error: Forbidden")

    scan = research.scan_listing(config, ["HPG"], llm=FakeLLM(lambda p, s: _note()), fetch=fetch)
    assert scan.problem == "403 Client Error: Forbidden" and asked == [research.LISTING_URL] and not scan.read
    assert "Không quét được danh sách báo cáo" in daily.reports_markdown(scan)
    assert "Không có" not in daily.reports_markdown(research.Scan(seen=2))


@pytest.mark.unit
def test_the_page_says_what_the_evening_found():
    text = daily.reports_markdown(research.Scan(
        read=[{"file": "a.pdf", "title": "HPG Q3", "symbols": ["HPG"]}], failed=[{"file": "b.pdf", "problem": "unreadable"}],
        seen=3, skipped=["XYZ"]))
    assert "- HPG Q3 (HPG)" in text and "**Chưa đọc được** b.pdf: unreadable" in text
    assert "Mới nạp 1; đã có từ trước 3; bỏ qua 1 báo cáo về mã ngoài rổ và ngoài danh mục (XYZ)." in text


@pytest.mark.unit
def test_a_broker_on_its_own_group_is_marked_as_not_independent(config):
    mention = research.StockMention(symbol="TCX", view="record profit")
    _seed(config, _note("TCBS", "2026-10-20", (("TCB", "hold", None), ("VCB", "hold", None))).model_copy(
        update={"mentions": [mention]}), _note("Vietcap", "2026-10-21", (("FPT", "buy", None), ("VIB", "hold", None))))
    tcb = research.broker_views(config, "TCB", "2026-11-06")
    assert tcb.startswith("Not independent: TCBS belongs to the same group as TCB.")
    assert "Brokers' calls on TCB (1): 1 hold" in tcb
    assert research.broker_views(config, "tcx", "2026-11-06").startswith("Not independent: TCBS")
    assert "Not independent" not in research.broker_views(config, "VCB", "2026-11-06")      # another bank, same broker


@pytest.mark.unit
def test_another_broker_on_the_group_carries_no_warning(config):
    _seed(config, _note("Vietcap", "2026-10-20", (("TCB", "buy", None),)))
    assert "Not independent" not in research.broker_views(config, "TCB", "2026-11-06")

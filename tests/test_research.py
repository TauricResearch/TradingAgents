"""Brokers' research reports: read into notes, then each listing's calls point in time,
the strategy reports, and what is new since the morning."""

import json
from datetime import date

import pytest

from tests.test_rank import FakeLLM
from tradingagents import rank, research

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
    answers = {"Research Note": _note(calls=(("hpg.vn", "buy", 32_500),), day="20/10/2026")}
    llm = FakeLLM(lambda prompt, schema: answers["Research Note"])

    results = research.ingest(config, llm=llm)
    assert [(name, problem) for name, _, problem in results] == [
        ("scan.txt", "no text layer (a scanned PDF?)"), ("vietcap_hpg.md", "")]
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

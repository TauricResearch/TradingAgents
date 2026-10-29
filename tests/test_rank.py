"""Basket ranking: cards, shortlist, committee and CIO, the report, and settling outcomes."""

import json
import re
from types import SimpleNamespace

import pandas as pd
import pytest

from tradingagents import rank


class FakeLLM:
    """Answers each prompt from ``respond(prompt, schema)``; ``schema`` is None for free text."""

    def __init__(self, respond, structured=True):
        self.respond, self.structured, self.prompts = respond, structured, []

    def with_structured_output(self, schema):
        if not self.structured:
            raise NotImplementedError("no tools")
        outer = self

        class Bound:
            def invoke(self, prompt):
                outer.prompts.append(prompt)
                return outer.respond(prompt, schema)

        return Bound()

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return SimpleNamespace(content=self.respond(prompt, None))


ROWS = [
    {"symbol": "HDB", "combined": 0.74, "short": 0.84, "long": 0.65, "ret_20d": 0.054, "pe": 5.9, "foreign_net_ratio": 0.02},
    {"symbol": "VPB", "combined": 0.71, "short": 0.75, "long": 0.66, "ret_20d": -0.004, "pe": 7.8},
    {"symbol": "MWG", "combined": 0.66, "short": 0.74, "long": 0.59, "ret_20d": 0.058, "pe": 11.4},
    {"symbol": "HPG", "combined": 0.66, "short": 0.59, "long": 0.73, "ret_20d": 0.057, "pe": 7.7},
    {"symbol": "VIC", "combined": 0.20, "short": 0.10, "long": 0.30, "ret_20d": -0.09, "pe": 40.0},
]


def _respond(prompt, schema):
    if schema is rank.Card:
        symbol = re.search(r"first-look card for (\w+)\.VN", prompt).group(1)
        verdict = "drop" if symbol == "VIC" else "candidate" if symbol in ("HDB", "HPG") else "watch"
        return rank.Card(symbol="??", verdict=verdict, conviction=4 if symbol == "HPG" else 3,
                         thesis=f"{symbol} thesis", strengths=["s"], risks=["r"])
    if schema is rank.RankingDecision:
        return rank.RankingDecision(
            summary="Banks and steel lead.",
            picks=[rank.Pick(rank=i + 1, symbol=s, weight_pct=w, entry_zone="1-2", stop="0.9", reason=f"{s} why")
                   for i, (s, w) in enumerate((("HPG", 40), ("HDB", 35), ("MWG", 25)))],
            reserves=[rank.Note(symbol="VPB", reason="on a pullback")],
            excluded=[], sector_exposure="Banks 35%", changes="first ranking", risks="rates")
    openings = {"You are the Growth Advocate": "growth list", "You are the Value Advocate": "value list",
                "You are the Portfolio Critic": "critic swaps", "You are the judge on the cut line": "judge verdict"}
    return next((answer for opening, answer in openings.items() if prompt.startswith(opening)), "brief text")


@pytest.fixture
def ranked(tmp_path, monkeypatch):
    config = {"results_dir": str(tmp_path / "logs"), "final_reports_dir": str(tmp_path / "final"),
              "data_cache_dir": str(tmp_path / "cache"), "output_language": "English"}
    quick, deep = FakeLLM(_respond), FakeLLM(_respond)
    monkeypatch.setattr("tradingagents.llm_clients.create_tier_client",
                        lambda cfg, tier: SimpleNamespace(get_llm=lambda: quick if tier == "quick" else deep))
    monkeypatch.setattr(rank.screen, "run_screen", lambda basket, as_of=None: [dict(r) for r in ROWS])
    monkeypatch.setattr(rank, "_news", lambda symbol, as_of: f"{symbol} news")
    monkeypatch.setattr(rank, "_macro_data", lambda as_of: "macro data")
    return SimpleNamespace(config=config, quick=quick, deep=deep, tmp=tmp_path)


@pytest.mark.unit
def test_sectors_and_the_sector_table():
    assert rank.sector("HDB.VN") == "Ngân hàng" and rank.sector("HPG") == "Nguyên vật liệu"
    assert rank.sector("XYZ") == "Khác"
    table = rank.sector_table(ROWS)
    assert "| Ngân hàng | HDB, VPB |" in table


@pytest.mark.unit
def test_a_model_without_structured_output_is_read_from_its_json():
    card = {"symbol": "HDB", "verdict": "candidate", "conviction": 4, "thesis": "t", "strengths": [], "risks": []}
    llm = FakeLLM(lambda p, s: "Here it is: " + json.dumps(card), structured=False)
    assert rank.ask_model(llm, "card?", rank.Card, "Card").verdict == "candidate"
    assert rank.ask_model(FakeLLM(lambda p, s: "no json", structured=False), "x", rank.Card, "Card") is None


@pytest.mark.unit
def test_shortlist_takes_candidates_then_watch_and_drops_the_drops():
    cards = {r["symbol"]: c for r, c in zip(ROWS, (
        rank.Card(symbol="HDB", verdict="candidate", conviction=3, thesis="", strengths=[], risks=[]),
        rank.Card(symbol="VPB", verdict="watch", conviction=5, thesis="", strengths=[], risks=[]),
        rank.Card(symbol="MWG", verdict="watch", conviction=2, thesis="", strengths=[], risks=[]),
        rank.Card(symbol="HPG", verdict="candidate", conviction=4, thesis="", strengths=[], risks=[]),
        rank.Card(symbol="VIC", verdict="drop", conviction=5, thesis="", strengths=[], risks=[]),
    ), strict=True)}
    assert rank.shortlist(ROWS, cards, 10) == ["HPG", "HDB", "VPB", "MWG"]
    assert rank.shortlist(ROWS, cards, 2) == ["HPG", "HDB"]


@pytest.mark.unit
def test_a_ranking_runs_every_tier_and_writes_its_report_and_json(ranked):
    result = rank.run("VN30", as_of="2026-10-29", top=3, size=4, config=ranked.config)

    assert result.shortlist == ["HPG", "HDB", "VPB", "MWG"]          # VIC dropped by its card
    assert result.cards["HDB"].symbol == "HDB"                       # the code, not the model's echo
    assert [p.symbol for p in result.decision.picks] == ["HPG", "HDB", "MWG"]
    assert list(result.debate) == ["Growth Advocate", "Value Advocate", "Portfolio Critic", "Cut-line Judge"]

    report = result.report_path.read_text()
    assert result.report_path.name.startswith("VN30_2026-") and result.report_path.parent.name == "final"
    assert "- Analysis date: 2026-10-29" in report
    headings = re.findall(r"^## (.+)$", report, re.M)
    assert headings == ["I. Chief Investment Officer Decision", "II. Ranking Committee", "III. Listing Cards",
                        "IV. Market Context"]                          # the decision first
    assert "| 1 | HPG | Nguyên vật liệu | 40% |" in report
    assert "| VIC | Bất động sản | drop | 3/5 |" in report             # every card, in the summary table

    page = result.html_path.read_text()
    assert result.html_path.name == "complete_report.html" and result.html_path.parent.parent.name == "reports"
    assert result.html_path.parent.name.startswith("VN30_")
    assert "<table>" in page and "HPG" in page and "Chief Investment Officer Decision" in page
    assert page.index("Chief Investment Officer Decision") < page.index("Listing Cards")
    assert not list((ranked.tmp / "final").glob("*.html"))           # the watched folder keeps markdown only

    body = json.loads(result.json_path.read_text())
    assert body["as_of"] == "2026-10-29" and [p["symbol"] for p in body["picks"]] == ["HPG", "HDB", "MWG"]
    assert body["basket"] == ["HDB", "VPB", "MWG", "HPG", "VIC"]

    cio_prompt = ranked.deep.prompts[-1]
    assert "critic swaps" in cio_prompt and "judge verdict" in cio_prompt and "HDB news" not in cio_prompt
    assert "**Macro brief**" in cio_prompt and "first ranking" in cio_prompt


@pytest.mark.unit
def test_the_holdings_reach_the_committee(ranked):
    book = SimpleNamespace(positions=[SimpleNamespace(ticker="TCB.VN", quantity=100, average_price=21000)],
                           cash=500000, currency="VND")
    rank.run("VN30", as_of="2026-10-29", top=3, size=4, config=ranked.config, book=book, context=False)
    assert "TCB.VN: 100 units at 21,000" in ranked.deep.prompts[-1]
    assert "**Macro brief**" not in ranked.deep.prompts[-1]


def _bars(start_price, step, start="2026-10-01", n=60):
    days = pd.bdate_range(start, periods=n)
    return pd.DataFrame({"Date": days, "Close": [start_price + step * i for i in range(n)]})


def _ranking(config, as_of, picks):
    d = rank.rankings_dir(config)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"VN30_{as_of}_100000.json"
    path.write_text(json.dumps({"basket_name": "VN30", "as_of": as_of, "basket": ["HDB", "HPG", "VIC"],
                                "shortlist": [], "summary": "s", "reserves": [],
                                "picks": [{"rank": i + 1, "symbol": s, "weight_pct": w} for i, (s, w) in enumerate(picks)]}))
    return path


@pytest.mark.unit
def test_settle_measures_the_picks_against_the_basket_and_learns(tmp_path):
    config = {"results_dir": str(tmp_path)}
    path = _ranking(config, "2026-10-02", [("HDB", 60), ("HPG", 40)])
    data = {"HDB": {"bars": _bars(100, 1)}, "HPG": {"bars": _bars(100, 0)}, "VIC": {"bars": _bars(100, -1)}}
    llm = FakeLLM(lambda p, s: "Momentum held; keep the banks.")

    n = rank.settle(config, "VN30", llm, today="2026-12-31", load=lambda *a: data,
                    benchmark=lambda *a: pd.Series(dtype=float))

    assert n == 1
    body = json.loads(path.read_text())
    out = body["outcome"]
    # Entry is the first close after 2 Oct (the third bar), exit 20 sessions later.
    assert out["picks_return"] == pytest.approx(0.6 * 20 / 102, rel=1e-6)
    assert out["basket_return"] == pytest.approx((20 / 102 + 0 - 20 / 98) / 3, rel=1e-6)
    assert out["best"].startswith("HDB") and out["worst"].startswith("HPG")
    assert body["lesson"] == "Momentum held; keep the banks."
    assert rank.settle(config, "VN30", llm, today="2026-12-31", load=lambda *a: data) == 0   # once


@pytest.mark.unit
def test_a_ranking_is_not_settled_before_its_sessions_have_traded(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _ranking(config, "2026-10-28", [("HDB", 100)])
    assert rank.settle(config, "VN30", today="2026-11-05", load=lambda *a: pytest.fail("read too early")) == 0


@pytest.mark.unit
def test_history_reads_only_earlier_rankings_and_outcomes_known_by_then(tmp_path):
    config = {"results_dir": str(tmp_path)}
    early = _ranking(config, "2026-09-01", [("HDB", 100)])
    body = json.loads(early.read_text())
    body["outcome"] = {"exit_date": "2026-09-29", "picks_return": 0.05, "basket_return": 0.01,
                       "benchmark_return": 0.02, "best": "HDB +5.0%", "worst": "HDB +5.0%"}
    body["lesson"] = "Banks led."
    early.write_text(json.dumps(body))
    _ranking(config, "2026-10-29", [("VIC", 100)])

    seen = rank.ranking_history(config, "VN30", "2026-10-29")
    assert "[2026-09-01 | after 20 sessions: picks +5.0% weighted" in seen and "Lesson: Banks led." in seen
    assert "VIC" not in seen                                           # the same day's ranking is not history
    assert "outcome not yet known" in rank.ranking_history(config, "VN30", "2026-09-20")
    assert rank.ranking_history(config, "VN30", "2026-09-01") == ""


@pytest.mark.unit
def test_a_research_only_graph_ends_at_the_research_manager():
    from unittest.mock import MagicMock

    from tradingagents.graph.conditional_logic import ConditionalLogic
    from tradingagents.graph.setup import GraphSetup

    setup = GraphSetup(MagicMock(), MagicMock(), ConditionalLogic(1, 1), 3)
    nodes = set(setup.setup_graph(("market",), memory_node=lambda s: {}, through="research").compile().get_graph().nodes)
    assert "Research Manager" in nodes and not nodes & {"Trader", "Portfolio Manager", "Aggressive Analyst"}


@pytest.mark.unit
@pytest.mark.parametrize(("flags", "expected"), [(["--open"], [False]), (["--no-open"], []), ([], [])])
def test_the_rank_command_opens_the_page_when_asked(tmp_path, monkeypatch, flags, expected):
    from typer.testing import CliRunner

    import cli.run
    from cli.main import app

    page = tmp_path / "complete_report.html"
    page.write_text("<html></html>")
    monkeypatch.setattr(rank, "run", lambda *a, **k: rank.Ranking("VN30", "2026-10-29", None, {}, [], html_path=page))
    opened = []
    monkeypatch.setattr(cli.run, "_open_page", lambda path, ask=True: opened.append(ask))

    result = CliRunner().invoke(app, ["rank", *flags])

    assert result.exit_code == 0, result.output
    assert "HTML report:" in result.output
    assert opened == expected      # without a flag, a run with no terminal is not asked

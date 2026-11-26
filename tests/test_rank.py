"""Basket ranking: cards, shortlist, committee and CIO, the report, and settling outcomes."""

import json
import re
from types import SimpleNamespace

import pandas as pd
import pytest

from tradingagents import rank
from tradingagents.agents import structured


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
    if schema is rank.MarketStance:
        return rank.MarketStance(stance="defensive", exposure_pct=40, reduce_if="VN-Index closes below 1,650: cut to 20%",
                                 tranches=[rank.Tranche(pct=20, trigger="VN-Index back above 1,800"),
                                           rank.Tranche(pct=20, trigger="breadth above MA50 over 60%")],
                                 rationale="The index is 5% below its high.")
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


def _index(start, step, n=260, end="2026-10-29"):
    days = pd.bdate_range(end=end, periods=n)
    closes = [start + step * i for i in range(n)]
    return pd.DataFrame({"Date": days, "Close": closes, "Volume": [1e6] * n})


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
    monkeypatch.setattr(rank, "_index_bars", lambda code, as_of: _index(1500, 2))
    monkeypatch.setattr(rank, "market_views", lambda as_of, days=3, config=None: "### Góc nhìn: chưa chạm đáy (source: Vietstock)")
    monkeypatch.setattr(rank.screen, "listing_metrics",
                        lambda code, as_of=None: {"ret_20d": -0.03, "pe": 6.1, "price_vnd": 21_400, "last_close": 21.4})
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
    assert structured.ask_model(llm, "card?", rank.Card, "Card").verdict == "candidate"
    assert structured.ask_model(FakeLLM(lambda p, s: "no json", structured=False), "x", rank.Card, "Card") is None


@pytest.mark.unit
def test_ask_text_returns_a_string_for_list_content():
    assert structured.ask_text(SimpleNamespace(invoke=lambda p: SimpleNamespace(content=["a"])), "x") == "['a']"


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

    assert result.report_path.is_dir()
    assert result.report_path.name.startswith("VN30_2026-") and result.report_path.parent.name == "final"
    index = (result.report_path / "_index.md").read_text()
    all_text = "\n".join(p.read_text() for p in result.report_path.rglob("*.md"))
    assert "- Analysis date: 2026-10-29" in index
    headings = re.findall(r"^## (.+)$", index, re.M)
    assert headings == ["I. Chief Investment Officer Decision", "II. Ranking Committee", "III. Listing Cards",
                        "IV. Market Context"]                          # the decision first
    assert "| 1 | HPG | Nguyên vật liệu | 40% | buy | now | 16.0% | 32.0% |" in all_text
    assert "**Stance: defensive**: 40% of the capital in stocks now, 60% in cash; up to 80% on the tranches" in all_text
    assert "| 1 | 20% | VN-Index back above 1,800 |" in all_text and "| VNINDEX (2026-10-29) | 2,018.00 |" in all_text
    assert "| VIC | Bất động sản | drop | 3/5 |" in all_text           # every card, in the summary table

    page = result.html_path.read_text()
    assert result.html_path.name == "complete_report.html" and result.html_path.parent.parent.name == "reports"
    assert result.html_path.parent.name.startswith("VN30_")
    assert "<table>" in page and "HPG" in page and "Chief Investment Officer Decision" in page
    assert page.index("Chief Investment Officer Decision") < page.index("Listing Cards")
    assert not list((ranked.tmp / "final").glob("*.html"))           # the watched folder keeps markdown only

    body = json.loads(result.json_path.read_text())
    assert body["as_of"] == "2026-10-29" and [p["symbol"] for p in body["picks"]] == ["HPG", "HDB", "MWG"]
    assert body["basket"] == ["HDB", "VPB", "MWG", "HPG", "VIC"]
    assert body["stance"]["exposure_pct"] == 40 and body["stance"]["target_pct"] == 80

    cio_prompt = ranked.deep.prompts[-1]
    assert "critic swaps" in cio_prompt and "judge verdict" in cio_prompt and "HDB news" not in cio_prompt
    assert "**Macro brief**" in cio_prompt and "first ranking" in cio_prompt
    assert "puts 40% of the capital in stocks now (defensive)" in cio_prompt and "**Market stance**" in cio_prompt
    strategist = next(p for p in ranked.deep.prompts if p.startswith("You are the Market Strategist"))
    assert "| VNINDEX (2026-10-29) |" in strategist and "Breadth of the basket (5 listings)" in strategist
    assert "Analysts and experts in the Vietnamese press" in strategist and "Góc nhìn: chưa chạm đáy" in strategist
    assert result.failures == []


@pytest.mark.unit
def test_without_the_stance_the_picks_take_the_whole_capital(ranked):
    result = rank.run("VN30", as_of="2026-10-29", top=3, size=4, config=ranked.config, stance=False)
    assert result.stance is None and "stance" not in json.loads(result.json_path.read_text())
    assert not any(p.startswith("You are the Market Strategist") for p in ranked.deep.prompts)
    assert "| 1 | HPG | Nguyên vật liệu | 40% | 1-2 |" in "\n".join(
        p.read_text() for p in result.report_path.rglob("*.md"))


@pytest.mark.unit
def test_an_unreadable_index_leaves_the_strategist_the_breadth(ranked, monkeypatch):
    def refuse(code, as_of):
        raise OSError("down")

    monkeypatch.setattr(rank, "_index_bars", refuse)
    result = rank.run("VN30", as_of="2026-10-29", top=3, size=4, config=ranked.config)
    assert result.stance is not None and "| VNINDEX | unavailable |" in result.regime
    assert result.failures == ["index VNINDEX: down", "index VN30: down"]


@pytest.mark.unit
def test_index_metrics_and_breadth():
    falling = _index(2000, -2)
    m = rank.index_metrics(falling)
    assert m["date"] == "2026-10-29" and m["ret_20d"] < 0 and m["above_ma200"] < 0
    assert m["ma50"] == pytest.approx(falling["Close"].iloc[-50:].mean()) and m["high_1y"] == falling["Close"].iloc[-252]
    # From the high of the past year (252 sessions), not of the whole series.
    assert m["drawdown"] == pytest.approx(falling["Close"].iloc[-1] / falling["Close"].iloc[-252] - 1)
    assert rank.index_metrics(pd.DataFrame()) == {}
    width = rank.breadth([{"above_ma50": 0.1, "ret_20d": 0.02, "rsi": 60, "foreign_net_ratio": 0.04},
                          {"above_ma50": -0.1, "ret_20d": -0.01, "rsi": 40},
                          {"above_ma50": None}])
    assert width["above_ma50"] == 0.5 and width["up_20d"] == 0.5 and width["above_ma200"] is None
    assert width["foreign_net"] == 0.04 and width["listings"] == 3


@pytest.mark.unit
def test_a_stance_s_target_is_capped_at_the_whole_capital():
    stance = rank.MarketStance(stance="aggressive", exposure_pct=80, reduce_if="x", rationale="y",
                               tranches=[rank.Tranche(pct=30, trigger="t")])
    assert stance.target_pct == 100


def _pick(symbol, weight, buy=None, zone="1-2"):
    p = {"rank": 1, "symbol": symbol, "weight_pct": weight, "entry_zone": zone, "stop": "0.9"}
    return p if buy is None else {**p, "buy_on": buy}


@pytest.mark.unit
def test_the_part_put_in_now_goes_to_the_picks_bought_now_and_each_tranche_to_its_own():
    stance = rank.MarketStance(stance="defensive", exposure_pct=30, reduce_if="x", rationale="y",
                               tranches=[rank.Tranche(pct=15, trigger="a"), rank.Tranche(pct=20, trigger="b"),
                                         rank.Tranche(pct=10, trigger="c")])
    picks = [_pick("HDB", 40, 0), _pick("MWG", 20, 0), _pick("BSR", 10, 1), _pick("GAS", 30, 1), _pick("VIC", 10, 2)]
    now = rank.allocate(picks, stance)
    assert now == {"HDB": 20.0, "MWG": 10.0, "BSR": 0.0, "GAS": 0.0, "VIC": 0.0}
    one = rank.allocate(picks, stance, {1})
    assert one["BSR"] == pytest.approx(3.75) and one["GAS"] == pytest.approx(11.25) and one["VIC"] == 0
    # Tranche 3 has no pick of its own: it tops up the picks already open, by weight.
    three = rank.allocate(picks, stance, {1, 3})
    assert three["HDB"] == pytest.approx(20 + 10 * 40 / 100) and sum(three.values()) == pytest.approx(55)
    assert rank.allocate(picks, None) == {"HDB": 40, "MWG": 20, "BSR": 10, "GAS": 30, "VIC": 10}


@pytest.mark.unit
def test_a_ranking_written_before_buy_on_is_read_from_its_entry_zone():
    assert rank.buy_on(_pick("BSR", 10, zone="26.500-27.300 khi có tranche 1")) == 1
    assert rank.buy_on(_pick("VIC", 6, zone="chỉ khi có Đợt 2")) == 2
    assert rank.buy_on(_pick("HDB", 15, zone="21.600-22.000")) == 0
    assert rank.buy_on(_pick("HDB", 15, 3, zone="khi có tranche 1")) == 3     # the field wins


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
def test_settle_counts_the_stance_s_cash_and_the_next_ranking_reads_it(tmp_path):
    config = {"results_dir": str(tmp_path)}
    path = _ranking(config, "2026-10-02", [("HDB", 100)])
    body = json.loads(path.read_text())
    body["stance"] = {"stance": "defensive", "exposure_pct": 40, "tranches": [], "reduce_if": "x", "rationale": "y"}
    path.write_text(json.dumps(body))
    data = {"HDB": {"bars": _bars(100, 1)}, "HPG": {"bars": _bars(100, 0)}, "VIC": {"bars": _bars(100, -1)}}
    llm = FakeLLM(lambda p, s: "Cash cost the rise.")

    assert rank.settle(config, "VN30", llm, today="2026-12-31", load=lambda *a: data,
                       benchmark=lambda *a: pd.Series(dtype=float)) == 1
    out = json.loads(path.read_text())["outcome"]
    assert out["capital_return"] == pytest.approx(0.4 * 20 / 102, rel=1e-6)
    assert "held 40% in stocks (defensive)" in llm.prompts[-1] and "fully invested" in llm.prompts[-1]
    history = rank.ranking_history(config, "VN30", "2026-12-31")
    assert "Stance: defensive, 40% in stocks" in history and "with the stance's cash, +7.8%" in history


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


@pytest.mark.unit
def test_the_command_prints_the_stance_and_each_pick_s_share_of_the_capital(monkeypatch):
    from typer.testing import CliRunner

    from cli.main import app

    stance = _respond("", rank.MarketStance)
    decision = _respond("", rank.RankingDecision)
    seen = {}

    def fake_run(basket, **kwargs):
        seen.update(kwargs)
        return rank.Ranking("VN30", "2026-10-29", decision, {}, [], stance=stance)

    monkeypatch.setattr(rank, "run", fake_run)
    import cli.main

    monkeypatch.setattr(cli.main.console, "width", 300)
    out = CliRunner().invoke(app, ["rank", "VN30", "--no-open"], terminal_width=200).output
    assert seen["stance"] is True
    assert "Giải ngân: 40% cổ phiếu ngay, 60% tiền mặt" in out and "tối đa 80% theo các đợt" in out
    assert "Đợt 1: +20% khi VN-Index back above 1,800" in out and "Giảm tỷ trọng nếu: VN-Index closes below" in out
    assert "Vốn ngay" in out and "16.0%" in out and "32.0%" in out and "mua mới" in out
    CliRunner().invoke(app, ["rank", "VN30", "--no-stance", "--no-open"])
    assert seen["stance"] is False


def _closes(values, start="2026-10-29"):
    days = pd.bdate_range(start, periods=len(values))
    return pd.DataFrame({"Date": days, "Close": values})


@pytest.mark.unit
def test_a_rule_is_met_by_its_run_of_closes_after_the_ranking():
    bars = _closes([1810, 1790, 1805, 1795, 1802, 1806])     # Thu 29 Oct (the ranking's day) to Thu 5 Nov
    above = rank.PriceRule(index="VNINDEX", direction="above", level=1800, sessions=2)
    assert rank.first_hit(bars, "2026-10-29", above) == "2026-11-05"   # 29 Oct's close does not count
    assert rank.first_hit(bars, "2026-10-29", above.model_copy(update={"sessions": 1})) == "2026-11-02"
    below = rank.PriceRule(index="VNINDEX", direction="below", level=1790)
    assert rank.first_hit(bars, "2026-10-29", below) == "2026-10-30"
    assert rank.first_hit(bars, "2026-10-29", below.model_copy(update={"level": 1700})) is None
    assert above.describe() == "VNINDEX >= 1,800.00, 2 closes in a row"


def _stance_ranking(config, as_of="2026-10-29"):
    path = _ranking(config, as_of, [("HDB", 100)])
    body = json.loads(path.read_text())
    stance = rank.MarketStance(
        stance="defensive", exposure_pct=30, rationale="r", reduce_if="VN-Index under 1,620: cut to 10%",
        reduce_rule=rank.PriceRule(index="VNINDEX", direction="below", level=1620), reduce_to_pct=10,
        tranches=[rank.Tranche(pct=15, trigger="pullback to 1,650-1,680",
                               rule=rank.PriceRule(index="VNINDEX", direction="below", level=1680)),
                  rank.Tranche(pct=20, trigger="VN30 above 1,950",
                               rule=rank.PriceRule(index="VN30", direction="above", level=1950, sessions=2)),
                  rank.Tranche(pct=15, trigger="five sessions of foreign buying")])
    body["stance"] = {**stance.model_dump(), "target_pct": stance.target_pct}
    path.write_text(json.dumps(body))


@pytest.mark.unit
def test_watch_adds_the_tranches_met_and_applies_the_cut(tmp_path):
    config = {"results_dir": str(tmp_path)}
    _stance_ranking(config)
    index = {"VNINDEX": _closes([1740, 1700, 1675, 1690, 1610]), "VN30": _closes([1855, 1900, 1960, 1955, 1940])}
    asked = []

    def bars(code, today):
        asked.append(code)
        return index[code]

    w = rank.watch(config, "VN30", today="2026-11-04", index_bars=bars)
    assert w.ranked_on == "2026-10-29" and sorted(asked) == ["VN30", "VNINDEX"]
    hits = {t.label: t.hit for t in w.triggers}
    assert hits == {"1": "2026-11-02", "2": "2026-11-03", "3": None, "cut": "2026-11-04"}
    assert w.exposure_pct == 10                                   # 30 + 15 + 20, then cut to 10
    assert w.holdings == {"HDB": pytest.approx(10)}               # the one pick, scaled down by the cut
    assert w.triggers[2].rule is None and w.triggers[0].last_close == 1610

    w = rank.watch(config, "VN30", today="2026-11-03", index_bars=lambda c, t: index[c].iloc[:4])
    assert w.exposure_pct == 65 and w.triggers[-1].hit is None
    assert w.triggers[-1].distance == pytest.approx(1620 / 1690 - 1)


@pytest.mark.unit
def test_watch_needs_a_ranking_with_a_plan(tmp_path):
    config = {"results_dir": str(tmp_path)}
    assert rank.watch(config, "VN30", today="2026-11-04") is None
    _ranking(config, "2026-10-29", [("HDB", 100)])                 # made with --no-stance
    assert rank.watch(config, "VN30", today="2026-11-04") is None


@pytest.mark.unit
def test_the_watch_command_prints_each_trigger_s_status(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from cli.main import app

    config = {"results_dir": str(tmp_path)}
    _stance_ranking(config)
    index = {"VNINDEX": _closes([1740, 1700, 1675]), "VN30": _closes([1855, 1900, 1910])}
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(rank, "_index_bars", lambda code, today: index[code])
    import cli.main

    monkeypatch.setattr(cli.main.console, "width", 300)       # each status on one line
    out = CliRunner().invoke(app, ["rank-watch", "VN30", "--as-of", "2026-11-02"], terminal_width=300).output
    assert "Kế hoạch từ xếp hạng VN30 ngày 2026-10-29" in out and "đạt ngày 2026-11-02" in out
    assert "tự kiểm tra" in out and "chưa đạt (VN30 1,910.00" in out
    assert "giữ 45% vốn bằng cổ phiếu, 55% tiền mặt" in out
    assert "Danh mục theo kế hoạch hôm nay" in out and "│ HDB │ mua mới" in out and "45.0%" in out
    assert CliRunner().invoke(app, ["rank-watch", "VN100"]).exit_code == 1


@pytest.mark.unit
def test_a_pass_that_ends_past_midnight_is_still_the_latest(tmp_path):
    import os

    config = {"results_dir": str(tmp_path)}
    evening = _ranking(config, "2026-11-02", [("HDB", 100)])
    after_midnight = evening.with_name("VN30_2026-11-02_000256.json")      # sorts first by name
    after_midnight.write_text(evening.read_text().replace('"HDB"', '"HPG"'))
    os.utime(evening, (1_000, 1_000))
    os.utime(after_midnight, (2_000, 2_000))
    assert [r["picks"][0]["symbol"] for _, r in rank.load_rankings(config, "VN30")] == ["HDB", "HPG"]


@pytest.mark.unit
def test_watch_reads_only_the_latest_ranking_s_plan(tmp_path):
    import os

    config = {"results_dir": str(tmp_path)}
    _stance_ranking(config, "2026-10-28")
    later = _ranking(config, "2026-10-29", [("HPG", 100)])                 # made with --no-stance
    os.utime(later, (4_000_000_000, 4_000_000_000))
    assert rank.watch(config, "VN30", today="2026-11-04", index_bars=lambda c, t: _closes([1700])) is None


@pytest.mark.unit
def test_the_brief_carries_each_listing_s_price_and_averages():
    row = {"symbol": "MSN", "price_vnd": 76_500, "last_close": 76.0, "above_ma50": -0.05, "above_ma200": 0.0}
    assert rank.price_line(row) == "Price (VND): 76,500, MA50 80,000, MA200 76,000"
    assert rank.price_line({"symbol": "MSN"}) == ""
    card = rank.Card(symbol="MSN", verdict="candidate", conviction=3, thesis="t", strengths=[], risks=[])
    brief = rank.committee_brief(["MSN"], {"MSN": row}, {"MSN": card}, {}, "", "", "")
    assert "- Price (VND): 76,500, MA50 80,000" in brief
    assert "Price (VND): 76,500" in rank.card_prompt(row, "", "", "", "2026-11-02")


@pytest.mark.unit
def test_a_held_pick_is_kept_or_trimmed_not_bought():
    assert rank.action(_pick("TCB", 6, zone="Không mua thêm; giữ khoảng 9–10 cổ còn lại sau khi bán")) == "hold"
    assert rank.action(_pick("TCB", 6, zone="Bán bớt, giảm về 6% phần cổ phiếu")) == "trim"
    assert rank.action(_pick("HDB", 15, zone="21.600-22.000")) == "buy"
    assert rank.action({**_pick("TCB", 6, zone="Không mua thêm"), "action": "add"}) == "add"   # the field wins


def _book(cash, **held):
    from tradingagents.portfolio import PortfolioContext, Position

    return PortfolioContext(cash=cash, currency="VND",
                            positions=[Position(ticker=s, quantity=q, average_price=None) for s, q in held.items()])


def _watch(picks, holdings, met=()):
    stance = rank.MarketStance(stance="defensive", exposure_pct=30, reduce_if="x", rationale="y",
                               tranches=[rank.Tranche(pct=15, trigger="a")])
    triggers = [rank.Trigger("1", "+15%", "a", None, hit="2026-11-03" if 1 in met else None)]
    return rank.Watch("VN30", "2026-11-03", "2026-11-04", stance, triggers, 30, picks, holdings)


@pytest.mark.unit
def test_vnd_levels_read_vietnamese_prices():
    assert rank.vnd_levels("21.600-22.000") == [21600, 22000]
    assert rank.vnd_levels("Đóng cửa dưới 20,700 (MA200)") == [20700]
    assert rank.vnd_levels("VN-Index 1.660, -8%") == [1660]
    assert rank.vnd_levels("thấp hơn giá vốn 8%") == []


@pytest.mark.unit
def test_rebalance_turns_the_plan_into_orders_on_the_real_account():
    picks = [{"rank": 1, "symbol": "HDB", "weight_pct": 50, "entry_zone": "21.600-22.000", "stop": "20.700"},
             {"rank": 2, "symbol": "TCB", "weight_pct": 20, "entry_zone": "Không mua thêm", "stop": "20.300"},
             {"rank": 3, "symbol": "BSR", "weight_pct": 30, "entry_zone": "26.500-27.300 khi có tranche 1",
              "stop": "25.400"}]
    w = _watch(picks, {"HDB": 20.0, "TCB": 8.0, "BSR": 0.0})
    book = _book(10_000_000, TCB=4_000, TCX=150, BSR=0)
    prices = {"HDB": 21_800, "TCB": 21_000, "TCX": 40_000, "BSR": 27_000}
    plan = rank.rebalance(w, book, price=prices.get)

    assert plan.capital == 10_000_000 + 4_000 * 21_000 + 150 * 40_000            # 100,000,000
    o = {x.symbol: x for x in plan.orders}
    # HDB: 20% of 100m is 20m at 21,800 = 917 shares -> 900 and 17 odd.
    assert (o["HDB"].side, o["HDB"].shares, o["HDB"].odd) == ("buy", 900, 17)
    assert o["HDB"].notes == ["in the entry zone"] and o["HDB"].plan == "buy, now"
    # TCB: 84% held, 8% planned: sell 76m at 21,000 = 3,619 shares.
    assert (o["TCB"].side, o["TCB"].shares, o["TCB"].odd) == ("sell", 3_600, 19)
    assert o["TCB"].plan == "hold, now"
    # TCX: held, not in the plan: every share sold, odd lot included.
    assert (o["TCX"].side, o["TCX"].shares, o["TCX"].odd, o["TCX"].plan) == ("sell", 100, 50, "not in the plan: sell")
    # BSR waits for tranche 1: nothing bought yet.
    assert o["BSR"].side == "" and o["BSR"].plan == "buy, tranche 1 (waiting)"
    assert plan.sells == pytest.approx(3_619 * 21_000 + 150 * 40_000) and plan.buys == pytest.approx(917 * 21_800)


@pytest.mark.unit
def test_rebalance_notes_a_stop_broken_a_price_off_its_zone_and_a_hold_under_its_share():
    picks = [{"rank": 1, "symbol": "HDB", "weight_pct": 50, "entry_zone": "21.600-22.000", "stop": "20.700"},
             {"rank": 2, "symbol": "TCB", "weight_pct": 50, "entry_zone": "Không mua thêm", "stop": "20.300"}]
    plan = rank.rebalance(_watch(picks, {"HDB": 15.0, "TCB": 15.0}), _book(100_000_000, TCB=100),
                          price={"HDB": 20_000, "TCB": 21_000}.get)
    o = {x.symbol: x for x in plan.orders}
    assert o["HDB"].side == "buy" and o["HDB"].notes == ["under its stop 20,700", "below the entry zone 21,600-22,000"]
    assert o["TCB"].side == "" and o["TCB"].notes == ["hold: under its share, but the plan buys no more"]
    picks[0]["stop"] = "VN-Index đóng cửa dưới 1.620"                      # an index level, not HDB's price
    o = {x.symbol: x for x in rank.rebalance(_watch(picks, {"HDB": 15.0, "TCB": 15.0}), _book(100_000_000),
                                             price={"HDB": 20_000, "TCB": 21_000}.get).orders}
    assert "under its stop" not in "; ".join(o["HDB"].notes)


@pytest.mark.unit
def test_a_small_gap_and_an_unpriced_listing_get_no_order():
    picks = [{"rank": 1, "symbol": "HDB", "weight_pct": 100, "entry_zone": "", "stop": ""}]
    plan = rank.rebalance(_watch(picks, {"HDB": 30.0}), _book(70_000_000, HDB=1_390, XYZ=10),
                          price={"HDB": 21_800}.get)                          # held 30.3%, gap 0.3%
    o = {x.symbol: x for x in plan.orders}
    assert o["HDB"].side == "" and plan.unpriced == ["XYZ"] and o["XYZ"].notes == ["no price"]


@pytest.mark.unit
def test_the_watch_command_lists_the_orders_for_the_account(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app

    config = {"results_dir": str(tmp_path)}
    _stance_ranking(config)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(rank, "_index_bars", lambda code, today: _closes([1740, 1700]))
    monkeypatch.setattr(rank, "last_price", {"HDB": 21_800, "TCB": 21_000}.get)
    monkeypatch.setattr(cli.main, "_load_book", lambda p: _book(50_000_000, TCB=2_000))
    monkeypatch.setattr(cli.main.console, "width", 300)
    out = CliRunner().invoke(app, ["rank-watch", "VN30", "--as-of", "2026-10-30", "--portfolio", "tcbs"]).output
    assert "Tài khoản thật so với kế hoạch" in out and "không có trong kế hoạch: bán" in out
    assert "MUA" in out and "BÁN" in out and "Tổng tài sản 92,000,000 VND" in out


@pytest.mark.unit
def test_an_unreadable_account_still_shows_the_plan(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    import cli.main
    from cli.main import app
    from tradingagents.dataflows.errors import VendorUnavailableError

    config = {"results_dir": str(tmp_path)}
    _stance_ranking(config)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: config)
    monkeypatch.setattr(rank, "_index_bars", lambda code, today: _closes([1740, 1700]))

    def down(portfolio):
        raise VendorUnavailableError("TCBS could not serve the whole book")

    monkeypatch.setattr(cli.main, "_load_book", down)
    monkeypatch.setattr(cli.main.console, "width", 300)
    result = CliRunner().invoke(app, ["rank-watch", "VN30", "--as-of", "2026-10-30", "--portfolio", "tcbs"])
    assert result.exit_code == 1 and "Danh mục theo kế hoạch hôm nay" in result.output
    assert "The account could not be read, so no orders are listed" in result.output
    assert "Traceback" not in result.output


@pytest.mark.unit
def test_the_ranking_reads_docgraph_for_the_shortlist_and_the_strategist(ranked, monkeypatch):
    from tradingagents.memory.docgraph import DocgraphMemory

    asked, records = [], []

    def recall(self, ticker, trade_date, query=None, log_entries=None, as_of=None):
        asked.append((ticker, query, log_entries))
        return f"{ticker} passage: target 25,000, stop 19,000"

    def track_record(self, ticker, trade_date, log_entries=None, as_of=None):
        records.append((ticker, log_entries, as_of))
        return f"[{ticker} rated Buy | then +4% raw]\nLesson: wait for the pullback"

    monkeypatch.setattr(DocgraphMemory, "recall", recall)
    monkeypatch.setattr(DocgraphMemory, "track_record", track_record)
    monkeypatch.setattr(rank, "_memory_entries", lambda config: [{"ticker": "HPG.VN"}])
    config = {**ranked.config, "docgraph_url": "http://127.0.0.1:8088"}
    rank.run("VN30", as_of="2026-10-29", top=3, size=4, config=config)

    # Every card reads its listing's calls with the memory log, so outcomes and lessons come along.
    assert {r[0] for r in records} == {"HDB.VN", "VPB.VN", "MWG.VN", "HPG.VN", "VIC.VN"}
    assert all(r[1] == [{"ticker": "HPG.VN"}] and r[2] == "2026-10-29" for r in records)
    card = next(p for p in ranked.quick.prompts if "first-look card for HPG.VN" in p)
    assert "Lesson: wait for the pullback" in card
    # The strategist reads earlier rankings of the basket; the shortlist reads its listings' analyses.
    assert ("VN30", rank._MARKET_QUERY, None) in asked
    assert sorted(t for t, q, _ in asked if q is None) == ["HDB.VN", "HPG.VN", "MWG.VN", "VPB.VN"]
    strategist = next(p for p in ranked.deep.prompts if p.startswith("You are the Market Strategist"))
    assert "Passages of earlier rankings" in strategist and "VN30 passage" in strategist
    cio = ranked.deep.prompts[-1]
    assert "Earlier analyses of HPG (DocGraph" in cio and "HPG.VN passage: target 25,000" in cio
    assert "VIC.VN passage" not in cio                                       # dropped by its card


@pytest.mark.unit
def test_docgraph_down_or_off_leaves_the_ranking_without_recall(ranked, monkeypatch):
    from tradingagents.memory.docgraph import DocgraphMemory

    def down(self, *a, **k):
        raise OSError("connection refused")

    monkeypatch.setattr(DocgraphMemory, "recall", down)
    assert rank._recall("HPG.VN", "2026-10-29", {"docgraph_url": "http://127.0.0.1:8088"}) == ""
    assert rank._recall("HPG.VN", "2026-10-29", {}) == ""                    # off: no request at all
    result = rank.run("VN30", as_of="2026-10-29", top=3, size=4,
                      config={**ranked.config, "docgraph_url": "http://127.0.0.1:8088"})
    assert result.decision is not None and "Earlier analyses of" not in ranked.deep.prompts[-1]


@pytest.mark.unit
def test_a_holding_off_the_shortlist_reaches_the_committee_with_its_card(ranked):
    book = SimpleNamespace(positions=[SimpleNamespace(ticker="VIC", quantity=24, average_price=None),       # dropped
                                      SimpleNamespace(ticker="HPG", quantity=10, average_price=None),       # shortlisted
                                      SimpleNamespace(ticker="TCB.VN", quantity=433, average_price=21000),  # off the basket
                                      SimpleNamespace(ticker="VN30F2611", quantity=1, average_price=None)],  # a future
                           cash=192_716, currency="VND")
    result = rank.run("VN30", as_of="2026-10-29", top=3, size=4, config=ranked.config, book=book)
    cio = ranked.deep.prompts[-1]
    section = cio[cio.index("**Holdings outside the shortlist**"):]
    assert "**VIC** (Bất động sản) | drop" in section and "**TCB** (Ngân hàng)" in section
    assert "**HPG**" not in section and "VN30F" not in section          # shortlisted once; a future is no listing
    assert "- Price (VND): 21,400" in section and "TCB" in result.cards and result.failures == []
    assert "| TCB | Ngân hàng |" in "\n".join(
        p.read_text() for p in result.report_path.rglob("*.md"))       # its card is in the report too


@pytest.mark.unit
def test_held_codes_keep_the_listings_only():
    book = SimpleNamespace(positions=[SimpleNamespace(ticker="TCB.VN", quantity=433),
                                      SimpleNamespace(ticker="TCB", quantity=10),
                                      SimpleNamespace(ticker="VN30F1M", quantity=-1),
                                      SimpleNamespace(ticker="FPT", quantity=0),
                                      SimpleNamespace(ticker="AAPL.US", quantity=5)])
    assert rank.held_codes(book) == ["TCB"] and rank.held_codes(None) == []


@pytest.mark.unit
def test_a_trim_never_buys_a_listing_not_held():
    picks = [{"rank": 1, "symbol": "TCB", "weight_pct": 100, "entry_zone": "Bán bớt về mức này", "stop": "20.350",
              "action": "trim"}]
    plan = rank.rebalance(_watch(picks, {"TCB": 4.3}), _book(10_000_000), price={"TCB": 21_400}.get)
    [o] = plan.orders
    assert o.side == "" and o.notes == ["trim: under its share, but the plan buys no more"]
    held = rank.rebalance(_watch(picks, {"TCB": 4.3}), _book(1_000_000, TCB=433), price={"TCB": 21_400}.get)
    assert held.orders[0].side == "sell"                                   # held above its share: trimmed

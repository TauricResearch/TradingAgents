"""The decision memo's structure: the thesis, its assumptions, catalysts, risks,
valuation and invalidation are asked for, parsed and rendered; and the prompts
ask for concise, evidence-led writing rather than length or conversation.
"""

from __future__ import annotations

import inspect

import pytest

from tradingagents.agents import context
from tradingagents.agents.analysts import fundamentals_analyst, market_analyst, news_analyst
from tradingagents.agents.managers import portfolio_manager, research_manager
from tradingagents.agents.researchers import bear_researcher, bull_researcher
from tradingagents.agents.risk_mgmt import aggressive_debator, conservative_debator, neutral_debator
from tradingagents.agents.schemas import (
    PortfolioDecision,
    PortfolioRating,
    ResearchPlan,
    render_pm_decision,
    render_research_plan,
)


@pytest.mark.unit
def test_the_decision_memo_renders_every_section_in_order():
    decision = PortfolioDecision(
        rating=PortfolioRating.OVERWEIGHT,
        executive_summary="Buy 5% at 29,000, stop 27,500, target 33,000, 2-3 quarters.",
        investment_thesis="Brokerage earnings are underpriced against record Q3 profit.",
        key_assumptions=["Q4 net profit grows >15% YoY, reported by late January",
                         "Margin lending stays above 30 trillion VND"],
        catalysts=["Q4 results, late January", "Bond listing on HNX, November"],
        key_risks=["Market turnover falls 30%: brokerage income drops; watch daily value under 15 trillion"],
        valuation="15x 2027 EPS of 2,200 VND gives 33,000, against 15.8x trailing today.",
        price_target=33000,
        time_horizon="2-3 quarters",
        invalidation="A close below 27,500 or Q4 profit growth under 5%.",
    )
    md = render_pm_decision(decision)
    order = ["**Rating**: Overweight", "**Executive Summary**:", "**Investment Thesis**:", "**Key Assumptions**:",
             "- Q4 net profit grows", "**Catalysts**:", "**Key Risks**:", "**Valuation**: 15x", "**Price Target**: 33000",
             "**Time Horizon**: 2-3 quarters", "**Invalidation**: A close below 27,500"]
    positions = [md.index(part) for part in order]
    assert positions == sorted(positions)


@pytest.mark.unit
def test_the_memo_s_optional_sections_are_left_out_when_empty_but_the_target_is_named():
    md = render_pm_decision(PortfolioDecision(rating=PortfolioRating.HOLD, executive_summary="s",
                                              investment_thesis="t"))
    assert "Key Assumptions" not in md and "Catalysts" not in md and "Valuation" not in md
    assert "**Price Target**: not provided" in md


@pytest.mark.unit
@pytest.mark.parametrize("raw, expected", [
    ("- first\n- second\n* third", ["first", "second", "third"]),
    ("one assumption only", ["one assumption only"]),
    (["a", "", None, " b "], ["a", "b"]),
    (None, []),
])
def test_list_sections_accept_a_bulleted_string_from_the_model(raw, expected):
    decision = PortfolioDecision(rating=PortfolioRating.BUY, executive_summary="s", investment_thesis="t",
                                 key_risks=raw)
    assert decision.key_risks == expected


@pytest.mark.unit
def test_the_research_plan_carries_assumptions_and_risks_between_its_sections():
    md = render_research_plan(ResearchPlan(recommendation=PortfolioRating.BUY, rationale="Thesis.",
                                           key_assumptions=["A1"], key_risks=["R1"], strategic_actions="Act."))
    assert md.index("**Rationale**: Thesis.") < md.index("**Key Assumptions**:") < md.index("- A1") \
        < md.index("**Key Risks**:") < md.index("- R1") < md.index("**Strategic Actions**: Act.")


@pytest.mark.unit
def test_the_managers_ask_for_the_thesis_structure():
    pm = inspect.getsource(portfolio_manager)
    for section in ("Key Assumptions", "Catalysts", "Key Risks", "Valuation", "Invalidation", "Price Target"):
        assert f"**{section}**" in pm
    rm = inspect.getsource(research_manager)
    assert "**Key Assumptions**" in rm and "**Key Risks**" in rm and "not a recap" in rm


@pytest.mark.unit
@pytest.mark.parametrize("module", [market_analyst, fundamentals_analyst, news_analyst])
def test_analysts_write_concisely_for_a_portfolio_manager(module):
    source = inspect.getsource(module)
    assert "ANALYST_STYLE" in source
    assert "very detailed" not in source and "as much detail as possible" not in source
    assert "under about 500 words" in context.ANALYST_STYLE


@pytest.mark.unit
@pytest.mark.parametrize("module", [bull_researcher, bear_researcher, aggressive_debator, conservative_debator,
                                    neutral_debator])
def test_debaters_argue_with_structure_and_numbers_not_conversation(module):
    source = inspect.getsource(module)
    assert "conversational" not in source.lower()
    assert "words" in source           # each carries a length bound

from tradingagents.agents.context import (
    get_instrument_context_from_state,
    get_language_instruction,
    get_recalled_analyses_from_state,
    opponent_argument_or_opening,
    report_or_absent,
)


def create_bear_researcher(llm):
    def bear_node(state) -> dict:
        investment_debate_state = state["investment_debate_state"]
        history = investment_debate_state.get("history", "")
        bear_history = investment_debate_state.get("bear_history", "")

        current_response = opponent_argument_or_opening(
            investment_debate_state.get("current_response", ""), "bull analyst"
        )
        market_research_report = report_or_absent(state["market_report"], "market")
        sentiment_report = report_or_absent(state["sentiment_report"], "sentiment")
        news_report = report_or_absent(state["news_report"], "news")
        fundamentals_report = report_or_absent(state["fundamentals_report"], "fundamentals")
        instrument_context = get_instrument_context_from_state(state)
        recalled = get_recalled_analyses_from_state(state)
        asset_type = state.get("asset_type", "stock")
        target_label = "stock" if asset_type == "stock" else "asset"
        fundamentals_label = (
            "Company fundamentals report"
            if asset_type == "stock"
            else "Asset fundamentals report (may be unavailable for crypto)"
        )

        prompt = f"""You are the Bear Analyst on an investment committee. Make the case against owning the {target_label} that a portfolio manager could act on: an argument, not a speech. Use only figures from the reports below.

Write under about 300 words, in this structure:
1. **Thesis**: one sentence: why the {target_label} should underperform over the horizon, or what the price already assumes that will not happen.
2. **Evidence**: the three strongest arguments, strongest first, each tied to a number from the reports (slowing growth, margin pressure, a stretched multiple, outflows, a broken level).
3. **Key assumption**: the bull assumption you think is wrong, and the evidence that would show it.
4. **Rebuttal**: the bull's strongest point, if there is one, and why it does not save the case; concede what is true in it.
Do not repeat points already made in the debate except to rebut them.
If earlier calls on this instrument are given, use them as evidence: say whether today's data confirms or breaks the key assumption of the latest call. Where those calls went against your side, name what today's data shows that they missed; where the price since has proven them right, concede it in the Rebuttal instead of ignoring it. Do not restate a case that already lost money unless something has changed.

Resources available:

{instrument_context}
Market research report: {market_research_report}
Social media sentiment report: {sentiment_report}
Latest world affairs news: {news_report}
{fundamentals_label}: {fundamentals_report}
{recalled}Conversation history of the debate: {history}
Last bull argument: {current_response}
Deliver the bear case in the structure above.
""" + get_language_instruction()

        response = llm.invoke(prompt)

        argument = f"Bear Analyst: {response.content}"

        new_investment_debate_state = {
            "history": history + "\n" + argument,
            "bear_history": bear_history + "\n" + argument,
            "bull_history": investment_debate_state.get("bull_history", ""),
            "current_response": argument,
            "count": investment_debate_state["count"] + 1,
        }

        return {"investment_debate_state": new_investment_debate_state}

    return bear_node

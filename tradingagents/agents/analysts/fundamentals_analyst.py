from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from tradingagents.agents.analysts.turn import take_turn
from tradingagents.agents.context import (
    ANALYST_STYLE,
    get_instrument_context_from_state,
    get_language_instruction,
)
from tradingagents.agents.tools import (
    get_balance_sheet,
    get_cashflow,
    get_fundamentals,
    get_income_statement,
    get_insider_transactions,
)

# The tools this analyst is offered; its tool node is built from the same tuple.
TOOLS = (
    get_fundamentals,
    get_balance_sheet,
    get_cashflow,
    get_income_statement,
    get_insider_transactions,
)


def create_fundamentals_analyst(llm):
    def fundamentals_analyst_node(state):
        current_date = state["trade_date"]
        instrument_context = get_instrument_context_from_state(state)

        system_message = (
            "You are an equity research analyst assessing whether the company's fundamentals support owning the stock."
            " Use the tools: `get_fundamentals` for the profile and valuation, `get_income_statement`, `get_balance_sheet`"
            " and `get_cashflow` for the quarterly statements, and `get_insider_transactions` for insider dealing."
            " Cover, in this order: (1) what drives earnings, in two lines; (2) growth and margins over the last four to"
            " eight quarters, with the year-on-year figures; (3) earnings quality: operating cash flow against profit and"
            " any one-off items; (4) the balance sheet: leverage and liquidity, and for a bank or broker its funding and"
            " asset quality where the statements show them; (5) valuation: P/E, P/B, EPS and ROE as the tools give them,"
            " against the company's own recent levels and the growth the price implies; do not invent peer or historical"
            " multiples you were not given. Close with the two or three fundamental facts that matter most for the"
            " investment case and the metric to watch in the next report."
            + ANALYST_STYLE
            + get_language_instruction()
        )

        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "You are a helpful AI assistant, collaborating with other assistants."
                    " Use the provided tools to progress towards answering the question."
                    " If you are unable to fully answer, that's OK; another assistant with different tools"
                    " will help where you left off. Execute what you can to make progress."
                    " Report what your tools support; another agent decides the trade."
                    " You have access to the following tools: {tool_names}."
                    " Today's date is {current_date}; treat it as 'now' for all analysis and tool-call date ranges. {instrument_context}\n"
                    "{system_message}",
                ),
                MessagesPlaceholder(variable_name="messages"),
            ]
        )

        prompt = prompt.partial(system_message=system_message)
        prompt = prompt.partial(tool_names=", ".join([tool.name for tool in TOOLS]))
        prompt = prompt.partial(current_date=current_date)
        prompt = prompt.partial(instrument_context=instrument_context)

        result, report = take_turn(prompt, llm, TOOLS, state["messages"])

        return {
            "messages": [result],
            "fundamentals_report": report,
        }

    return fundamentals_analyst_node

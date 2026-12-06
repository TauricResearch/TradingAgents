"""The data tools the analysts call.

Each dated tool takes the run's ``trade_date`` from graph state (``InjectedState``)
and never serves data past it, whatever date the model asks for.
"""

from typing import Annotated

from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState

from tradingagents.dataflows.date_window import as_of, as_of_window, is_historical
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError
from tradingagents.dataflows.provenance import Observation, observation, observation_text
from tradingagents.dataflows.router import no_data_available, route_to_vendor, vendor_unavailable
from tradingagents.dataflows.vendors.yahoo.snapshot import build_verified_market_snapshot


@tool
def get_stock_data(
    symbol: Annotated[str, InjectedState("company_of_interest")],
    start_date: Annotated[str, "Start date in yyyy-mm-dd format"] = "",
    end_date: Annotated[str, "End date in yyyy-mm-dd format"] = "",
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve stock price data (OHLCV) for the instrument under analysis.
    Uses the configured core_stock_apis vendor.
    Args:
        start_date (str): Start date in yyyy-mm-dd format
        end_date (str): End date in yyyy-mm-dd format
    Returns:
        str: A formatted dataframe containing the price data for the instrument over the date range.
    """
    from datetime import datetime, timedelta

    if not end_date:
        end_date = trade_date or datetime.now().strftime("%Y-%m-%d")
    if not start_date:
        try:
            start_date = (datetime.strptime(end_date, "%Y-%m-%d") - timedelta(days=30)).strftime(
                "%Y-%m-%d"
            )
        except Exception:
            start_date = end_date
    try:
        start_date, end_date = as_of_window(start_date, end_date, trade_date)
    except ValueError as e:
        return str(e)
    return route_to_vendor("get_stock_data", symbol, start_date, end_date)


@tool
def get_indicators(
    symbol: Annotated[str, InjectedState("company_of_interest")],
    indicator: Annotated[str, "technical indicator to get the analysis and report of"],
    curr_date: Annotated[str, "The current trading date you are trading on, YYYY-mm-dd"] = "",
    look_back_days: Annotated[int, "how many days to look back"] = 30,
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve a single technical indicator for the instrument under analysis.
    Uses the configured technical_indicators vendor.
    Args:
        indicator (str): A single technical indicator name, e.g. 'rsi', 'macd'. Call this tool once per indicator.
        curr_date (str): The current trading date you are trading on, YYYY-mm-dd
        look_back_days (int): How many days to look back, default is 30
    Returns:
        str: A formatted dataframe containing the technical indicators for the instrument and indicator.
    """
    # LLMs sometimes pass multiple indicators as a comma-separated string;
    # split and process each individually.
    curr_date = as_of(curr_date, trade_date)
    indicators = [i.strip().lower() for i in indicator.split(",") if i.strip()]
    results = []
    for ind in indicators:
        try:
            results.append(
                route_to_vendor("get_indicators", symbol, ind, curr_date, look_back_days)
            )
        except ValueError as e:
            results.append(str(e))
    return "\n\n".join(results)


@tool
def get_verified_market_snapshot(
    symbol: Annotated[str, InjectedState("company_of_interest")],
    curr_date: Annotated[str, "the current trading date, YYYY-mm-dd"] = "",
    look_back_days: Annotated[
        int, "number of recent trading rows to include for sanity-checking"
    ] = 30,
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """Deterministic verification snapshot for exact market-data claims.

    Returns the latest OHLCV row on or before curr_date, common technical
    indicators, and recent closes. Call this before making exact claims about
    price levels, Bollinger bands, RSI, MACD, moving averages, support /
    resistance, or historical comparisons, and treat it as the source of truth.
    """
    # An exception out of a tool would end the run.
    try:
        return build_verified_market_snapshot(symbol, as_of(curr_date, trade_date), look_back_days)
    except VendorUnavailableError as exc:
        return vendor_unavailable("get_verified_market_snapshot", exc)
    except NoMarketDataError as exc:
        return no_data_available(exc)


@tool
def get_fundamentals(
    ticker: Annotated[str, InjectedState("company_of_interest")],
    curr_date: Annotated[str, "current date you are trading at, yyyy-mm-dd"] = "",
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve comprehensive fundamental data for the instrument under analysis.
    Uses the configured fundamental_data vendor.
    Args:
        curr_date (str): Current date you are trading at, yyyy-mm-dd
    Returns:
        str: A formatted report containing comprehensive fundamental data
    """
    return route_to_vendor("get_fundamentals", ticker, as_of(curr_date, trade_date))


@tool
def get_balance_sheet(
    ticker: Annotated[str, InjectedState("company_of_interest")],
    freq: Annotated[str, "reporting frequency: annual/quarterly"] = "quarterly",
    curr_date: Annotated[str, "current date you are trading at, yyyy-mm-dd"] = None,
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve balance sheet data for the instrument under analysis.
    Uses the configured fundamental_data vendor.
    Args:
        freq (str): Reporting frequency: annual/quarterly (default quarterly)
        curr_date (str): Current date you are trading at, yyyy-mm-dd
    Returns:
        str: A formatted report containing balance sheet data
    """
    return route_to_vendor("get_balance_sheet", ticker, freq, as_of(curr_date, trade_date))


@tool
def get_cashflow(
    ticker: Annotated[str, InjectedState("company_of_interest")],
    freq: Annotated[str, "reporting frequency: annual/quarterly"] = "quarterly",
    curr_date: Annotated[str, "current date you are trading at, yyyy-mm-dd"] = None,
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve cash flow statement data for the instrument under analysis.
    Uses the configured fundamental_data vendor.
    Args:
        freq (str): Reporting frequency: annual/quarterly (default quarterly)
        curr_date (str): Current date you are trading at, yyyy-mm-dd
    Returns:
        str: A formatted report containing cash flow statement data
    """
    return route_to_vendor("get_cashflow", ticker, freq, as_of(curr_date, trade_date))


@tool
def get_income_statement(
    ticker: Annotated[str, InjectedState("company_of_interest")],
    freq: Annotated[str, "reporting frequency: annual/quarterly"] = "quarterly",
    curr_date: Annotated[str, "current date you are trading at, yyyy-mm-dd"] = None,
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve income statement data for the instrument under analysis.
    Uses the configured fundamental_data vendor.
    Args:
        freq (str): Reporting frequency: annual/quarterly (default quarterly)
        curr_date (str): Current date you are trading at, yyyy-mm-dd
    Returns:
        str: A formatted report containing income statement data
    """
    return route_to_vendor("get_income_statement", ticker, freq, as_of(curr_date, trade_date))


@tool
def get_news(
    ticker: Annotated[str, InjectedState("company_of_interest")],
    start_date: Annotated[str, "Start date in yyyy-mm-dd format"] = "",
    end_date: Annotated[str, "End date in yyyy-mm-dd format"] = "",
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve news data for the instrument under analysis.
    Uses the configured news_data vendor.
    Args:
        start_date (str): Start date in yyyy-mm-dd format
        end_date (str): End date in yyyy-mm-dd format
    Returns:
        str: A formatted string containing news data
    """
    from datetime import datetime, timedelta

    if not end_date:
        end_date = trade_date or datetime.now().strftime("%Y-%m-%d")
    if not start_date:
        try:
            start_date = (datetime.strptime(end_date, "%Y-%m-%d") - timedelta(days=7)).strftime(
                "%Y-%m-%d"
            )
        except Exception:
            start_date = end_date
    try:
        start_date, end_date = as_of_window(start_date, end_date, trade_date)
    except ValueError as e:
        return str(e)
    return route_to_vendor("get_news", ticker, start_date, end_date)


@tool
def get_global_news(
    curr_date: Annotated[str, "Current date in yyyy-mm-dd format"] = "",
    look_back_days: Annotated[
        int | None, "Days to look back; omit to use the configured default"
    ] = None,
    limit: Annotated[
        int | None, "Max articles to return; omit to use the configured default"
    ] = None,
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve global news data.
    Uses the configured news_data vendor. Defaults for look_back_days and
    limit come from DEFAULT_CONFIG (global_news_lookback_days,
    global_news_article_limit); pass explicit values to override.

    Args:
        curr_date (str): Current date in yyyy-mm-dd format
        look_back_days (int): Number of days to look back; omit to inherit config
        limit (int): Maximum number of articles to return; omit to inherit config

    Returns:
        str: A formatted string containing global news data
    """
    return route_to_vendor("get_global_news", as_of(curr_date, trade_date), look_back_days, limit)


@tool
def get_insider_transactions(
    ticker: Annotated[str, InjectedState("company_of_interest")],
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve insider transaction information about a company.
    Uses the configured news_data vendor.
    Returns:
        str: A report of insider transaction data
    """
    return route_to_vendor("get_insider_transactions", ticker, trade_date or None)


@tool
def get_macro_indicators(
    indicator: Annotated[
        str,
        "Macro indicator: a friendly alias such as 'cpi', 'core_pce', "
        "'unemployment', 'fed_funds_rate', '10y_treasury', 'yield_curve', "
        "'real_gdp', 'vix', euro-area aliases such as 'ecb_deposit_rate', "
        "'euro_hicp', 'euro_core_hicp', 'euro_real_gdp', 'germany_10y', "
        "'france_10y', 'eur_usd', or a raw FRED series ID such as 'CPIAUCSL'.",
    ],
    curr_date: Annotated[str, "Current date in yyyy-mm-dd format; the end of the window"] = "",
    look_back_days: Annotated[
        int | None, "Trailing window length in days; omit for a 1-year window"
    ] = None,
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve a macroeconomic indicator time series from FRED (Federal Reserve
    Economic Data): policy rates, Treasury yields, inflation, labor, and growth,
    for the US and, through FRED's mirrored series, the euro area.
    Returns the series title, units, frequency, the latest value, the change
    over the window, and a recent observation table. Uses the configured
    macro_data vendor.

    Args:
        indicator (str): Friendly alias or raw FRED series ID
        curr_date (str): Current date in yyyy-mm-dd format
        look_back_days (int): Trailing window length; omit for a 1-year window

    Returns:
        str: A formatted markdown report of the macro series
    """
    return route_to_vendor(
        "get_macro_indicators", indicator, as_of(curr_date, trade_date), look_back_days
    )


@tool
def get_prediction_markets(
    topic: Annotated[
        str,
        "Event topic/keyword, e.g. 'Fed rate cut', 'recession 2026', "
        "'US election', or a sector/company event.",
    ],
    limit: Annotated[int | None, "Max markets to return; omit for a default of 6"] = None,
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """
    Retrieve live, market-implied probabilities for forward-looking events from
    prediction markets (Polymarket): Fed decisions, recession, elections,
    geopolitics, crypto. Returns the most-traded open markets matching the
    topic, each with its implied probability, traded volume, resolution date,
    and recent move. Uses the configured prediction_markets vendor.

    Args:
        topic (str): Event keyword(s) to search
        limit (int): Max markets to return; omit for a default of 6

    Returns:
        str: A formatted markdown report of matching prediction markets
    """
    return route_to_vendor("get_prediction_markets", topic, limit, trade_date or None)


@tool(response_format="content_and_artifact")
def get_mutual_fund_info(
    scheme: Annotated[str, InjectedState("company_of_interest")],
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> tuple[str, list[str]]:
    """Retrieve detailed Net Asset Value (NAV), trailing historical returns (1M, 6M, 1Y, 3Y, 5Y),
    fund house (AMC), and category classification for an Indian Mutual Fund scheme from AMFI.

    Args:
        scheme (str): AMFI scheme code (e.g. 122639) or mutual fund scheme name.
    Returns:
        str: A formatted markdown report containing mutual fund performance and metadata.
    """
    if is_historical(trade_date):
        return (
            f"Current fund NAV and trailing returns for {scheme} are withheld for {trade_date}. Use dated NAV history.",
            [],
        )

    from tradingagents.dataflows.vendors.amfi_mf import (
        format_mutual_fund_report,
        get_mutual_fund_details,
    )

    try:
        details = get_mutual_fund_details(scheme)
        values = {
            "latest_nav": details.get("latest_nav"),
            **{f"return_{period}": value for period, value in details["returns_cagr"].items()},
        }
        return format_mutual_fund_report(details), _observation_lines(
            details.get("provenance", {}), values
        )
    except Exception as exc:
        return f"Error fetching mutual fund data for {scheme}: {exc}", _observation_lines(
            {"latest_nav": observation("MFAPI AMFI NAV history", None)}, {}
        )


@tool(response_format="content_and_artifact")
def get_etf_info(
    ticker: Annotated[str, InjectedState("company_of_interest")],
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> tuple[str, list[str]]:
    """Retrieve key metrics for an Indian exchange-traded fund (ETF): underlying benchmark index,
    current market price, 52-week range, trading volume, and liquidity.

    Args:
        ticker (str): ETF ticker symbol (e.g. NIFTYBEES, GOLDBEES, BANKBEES).
    Returns:
        str: A formatted markdown report containing ETF metrics.
    """
    if is_historical(trade_date):
        return (
            f"Current ETF price, NAV and profile for {ticker} are withheld for {trade_date}. Use dated OHLCV data.",
            [],
        )

    from tradingagents.dataflows.vendors.etf_vendor import format_etf_report, get_etf_details

    try:
        details = get_etf_details(ticker)
        return format_etf_report(details), _observation_lines(details.get("provenance", {}), details)
    except Exception as exc:
        return f"Error fetching ETF data for {ticker}: {exc}", _observation_lines(
            {
                "current_price": observation("Yahoo Finance", None),
                "nav": observation("NSE India ETF directory", None),
            },
            {},
        )


MARKET_OBSERVATION_TOOLS = {get_mutual_fund_info.name, get_etf_info.name}


def _observation_lines(entries: dict[str, Observation], values: dict) -> list[str]:
    lines = []
    for metric, entry in entries.items():
        value = values.get(metric)
        shown = f" {value:g}{'%' if metric.startswith('return_') else ' INR'}" if value is not None else ""
        lines.append(f"- **{metric.replace('_', ' ').capitalize()}**{shown} — {observation_text(entry)}")
    return lines


@tool
def get_peer_comparison(
    symbol: Annotated[str, InjectedState("company_of_interest")],
) -> str:
    """Retrieve sector and industry peer comparisons comparing valuation multiples (P/E, Market Cap, ROCE, Div Yield) against direct competitors.

    Args:
        symbol (str): Stock ticker symbol under analysis.
    Returns:
        str: A formatted markdown comparison table of the instrument against its direct industry peers.
    """
    return route_to_vendor("get_peer_comparison", symbol)


@tool
def get_analyst_consensus(
    symbol: Annotated[str, InjectedState("company_of_interest")],
) -> str:
    """Retrieve Wall Street and institutional broker consensus: overall recommendation (Buy/Hold/Sell), price target range (Low/Mean/High), and analyst count.

    Args:
        symbol (str): Stock ticker symbol under analysis.
    Returns:
        str: A report detailing institutional analyst price targets, implied upside %, and ratings distribution.
    """
    return route_to_vendor("get_analyst_consensus", symbol)


@tool
def get_technical_consensus(
    symbol: Annotated[str, InjectedState("company_of_interest")],
    curr_date: Annotated[str, "Current date in yyyy-mm-dd format"] = "",
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """Retrieve an aggregate technical consensus matrix tallying 15+ indicators across Moving Averages and Momentum Oscillators into an overall verdict (Strong Buy / Buy / Neutral / Sell / Strong Sell).

    Args:
        symbol (str): Stock ticker symbol under analysis.
        curr_date (str): Current trading date in yyyy-mm-dd format.
    Returns:
        str: A formatted markdown table with individual indicator signals and the aggregate consensus verdict.
    """
    return route_to_vendor("get_technical_consensus", symbol, as_of(curr_date, trade_date))


@tool
def get_institutional_flow(
    symbol: Annotated[str, InjectedState("company_of_interest")],
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """Retrieve institutional flow, FII/DII multi-quarter shareholding trends, and large NSE bulk/block deal disclosures.

    Args:
        symbol (str): Stock ticker symbol under analysis.
    Returns:
        str: A report detailing FII/DII accumulation or dumping, major institutional holders, and recent single-day bulk/block deals.
    """
    return route_to_vendor("get_institutional_flow", symbol, trade_date or None)


@tool
def search_market_news(
    query: Annotated[
        str, "Search terms (e.g. 'quarterly results turnaround', 'earnings report', 'target price')"
    ],
    ticker: Annotated[str, InjectedState("company_of_interest")] = "",
) -> str:
    """Search live web & market news via public search engines (Google News RSS & DuckDuckGo).
    Use this to find breaking earnings releases, corporate turnarounds, or broker updates when standard feeds return empty.

    Args:
        query (str): Specific news keywords or search phrase.
        ticker (str): Stock ticker symbol under analysis.
    Returns:
        str: A formatted digest of recent news articles with titles, summaries, and source links.
    """
    return route_to_vendor("search_market_news", query, ticker=ticker)


@tool
def get_reddit_global_sentiment(
    query: Annotated[
        str,
        "Company name or conversational name (e.g. 'Vedanta Power', 'Hindustan Zinc', 'Reliance')",
    ] = "",
    ticker: Annotated[str, InjectedState("company_of_interest")] = "",
) -> str:
    """Retrieve discussions globally across all Reddit subreddits using company name or ticker.
    Bypasses subreddit silos to capture retail sentiment across the entire Reddit network.

    Args:
        query (str): Company name or phrase to search globally.
        ticker (str): Stock ticker symbol.
    Returns:
        str: Extracted Reddit discussions with subreddit communities, post dates, titles, and excerpts.
    """
    return route_to_vendor("get_reddit_global_sentiment", query, ticker=ticker)


@tool
def get_x_sentiment(
    query: Annotated[
        str, "Company name or conversational name (e.g. 'Hindustan Zinc', 'Reliance')"
    ] = "",
    ticker: Annotated[str, InjectedState("company_of_interest")] = "",
) -> str:
    """Retrieve recent financial commentary, retail sentiment, and trader chatter on X / Twitter.

    Args:
        query (str): Company or asset name.
        ticker (str): Stock ticker symbol.
    Returns:
        str: Extracted tweets and trader commentary from X / Twitter.
    """
    return route_to_vendor("get_x_sentiment", query, ticker=ticker)


@tool
def get_macro_snapshot(
    as_of_date: Annotated[
        str, "Current date in yyyy-mm-dd format; defaults to latest available"
    ] = "",
    sector: Annotated[
        str,
        "Company sector or industry (e.g. 'Metals & Mining', 'Utilities', 'Energy', 'Technology')",
    ] = "",
    trade_date: Annotated[str, InjectedState("trade_date")] = "",
) -> str:
    """Retrieve a unified global macro regime dashboard (US 10Y Yields, US Dollar Index DXY, LME/Commodities, VIX).
    Provides sector-specific Headwind and Tailwind classification to assess global macro transmission.

    Args:
        as_of_date (str): Date for the snapshot.
        sector (str): Sector or industry of the company under analysis.
    Returns:
        str: Markdown table with macro readings, 30-day trends, and sector transmission impact.
    """
    return route_to_vendor("get_macro_snapshot", as_of(as_of_date, trade_date), sector=sector)

"""
Lookout instrumentation for TradingAgents.

Usage:
    from instrument import run_with_lookout

    handler = LookoutCallbackHandler()
    graph = TradingAgentsGraph(config=my_config, callbacks=[handler])
    result = run_with_lookout(graph, "AAPL", "2026-01-15")

Requires:
    pip install lookout-sdk[langchain]
"""
from lookout import configure, log, observe, shutdown
from lookout.langchain import LookoutCallbackHandler  # noqa: F401 - re-exported for callers, see Usage


def run_with_lookout(graph, ticker: str, trade_date: str, **kwargs):
    """Wrap a TradingAgentsGraph.propagate() call with Lookout observability."""
    configure()

    @observe("trading-agent")
    def _run():
        log("info", "starting analysis", {"ticker": ticker, "date": trade_date})
        result = graph.propagate(ticker, trade_date, **kwargs)
        final_state, signal = result
        log("info", "analysis complete", {"signal": signal, "ticker": ticker})
        return result

    result = _run()
    shutdown()
    return result

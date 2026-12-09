---
name: tradex-development
description: Trace, plan, and verify Tradex Agent changes that cross its dashboard, CLI, market data vendors, LangGraph workflows, or reports.
---

# Tradex development

1. Start from the user-facing entry point. For web changes, inspect the browser fetch and its matching `WebDashboardHandler` branch in `cli/web_app.py`. The dashboard currently uses a threaded HTTP server and status polling. If documentation and source diverge, verify the running contract in code and tests. For CLI changes, start at `cli/main.py`.
2. Trace the affected route. Equity research uses `tradingagents/graph/trading_graph.py` and the vendor router. IPOs have a separate committee in `tradingagents/dataflows/vendors/ipo_vendor.py`. Dashboard fund and ETF detail handlers call asset-specific providers. Portfolio evaluation lives in `tradingagents/analysis/portfolio_analyzer.py`.
3. Preserve the meaning of the data. Keep missing, stale, and undisclosed values distinguishable from zero. For historical decisions, verify when each input became available and preserve existing point-in-time behavior. Historical sweeps use a separate decision log in `tradingagents/backtest.py`.
4. Follow the result through its normal entry point and report output. For dashboard run changes, follow submission, status polling, terminal state, and report retrieval. When modifying shared state, verify overlapping requests and what happens when a worker fails to start.
5. Run the nearest existing offline tests first. Useful starting points include `tests/test_web_dashboard.py`, `tests/test_ipo_pipeline.py`, `tests/test_vendor_routing.py`, and `tests/test_backtest.py`. Follow the repository's validation guidance for broader checks. Keep vendor and model calls offline unless the task calls for live verification.

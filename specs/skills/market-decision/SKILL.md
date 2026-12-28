---
name: market-decision
description: A daily decision for US ETFs and indices, with a cited thesis, horizon, confidence, risks, invalidation triggers, and paper-trading rules. Use it when the user asks for a market view, an ETF or index rating, or what to add or reduce in a paper portfolio.
metadata:
  group: Markets
---

A market decision weighs an instrument or a small watchlist at the latest completed session. It is decision support, not a guarantee or authorization for real-money trades. It has no broker, margin, short, options, or live-order capability.

Use recall_memory first for each instrument. Brief Macro Strategy for rates, yield, credit, volatility, and cross-asset context; Quant Research for trend, returns, drawdowns, technicals, and relative performance; and Risk Analysis for tail loss, concentration, and invalidation conditions. Brief each specialist in one parallel step when they have data for the instrument. Risk Analysis can use their reports through evidence.

Gather the latest completed quote and enough daily bars for short- and medium-term windows. Tauric data is preferred when it serves the requested facts; Yahoo fallback is for available listed instruments. State the source and date for each market figure. A market-implied number is a price, not a forecast.

The result uses the rating scale:

- Buy: strong evidence to establish or add
- Overweight: favorable, gradual increase
- Hold: maintain the current exposure
- Underweight: reduce or take partial profits
- Sell: exit or avoid

Every rating carries a horizon and must include:

- investment summary
- evidence-based thesis
- confidence range, not a false-precision percentage
- key risks and the earliest signs that they are materializing
- invalidation triggers with observable levels or events
- proposed paper-trade size only if the paper portfolio is in scope
- explicitly missing data or conflicting evidence

For paper trading, use paper_trade only after the rating and risk limits are clear. Long-only positions only. Cash and quantity are the quantities on record. A proposed size must respect the configurable maximum weight, defaulting conservatively to 25% of paper equity per instrument. Never simulate leverage or shorts. Use paper_mark at the completed close and paper_status to report the mark-to-market result.

Record an explicit rating with record_decision when the user asked for one. The decision's thesis should include the reasons and horizon, not paper-trade execution details.

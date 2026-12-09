# Indian Market Stock Analysis Agent - Extension Summary

This document summarizes the comprehensive extensions made to the TradingAgents framework to create a production-grade Indian market and multi-asset intelligence engine.

---

## 🏛️ Overview & Scope

The TradingAgents framework has been extensively extended with deep Indian market capabilities covering:
- **Secondary Equities (NSE/BSE)**: Screener.in, Moneycontrol, TradingView, and yfinance fallback.
- **Indian Mutual Funds (AMFI)**: Direct AMFI India API (`portal.amfiindia.com`) for real-time NAV, 1M–5Y CAGR returns, TER, and exit load.
- **Exchange-Traded Funds (ETFs)**: Live NSE India orderflow turnover (`trdVal`), CMP vs. NAV premium/discount %, 50/200 DMA, 14-day RSI, and asset clustering.
- **Indian IPO Intelligence (DRHP)**: Live feed from public IPO tables, deep scraping of 10 prospectus tables (implied cap, objects of issue, restated financials, KPIs, peers), secondary exchange listing detector (`ALREADY LISTED — SWITCH TO STOCK ANALYSIS`), and an optimized 3-Agent IPO Committee.
- **Multi-Asset Portfolio Health Engine**: Real-time valuation, unrealized P&L, Herfindahl-Hirschman Index (HHI) concentration skew rating, and automated AI rebalancing.
- **Institutional Web UI Dashboard**: Single-page browser terminal (`cli/web_app.py`) providing streaming SSE logs, interactive charts, and downloadable reports.
- **Brokerage Integrations**: Kotak Neo API and Interactive Brokers API for live and simulated execution.

---

## 📁 Directory Structure & Architecture

```
tradingagents/
├── dataflows/vendors/
│   ├── ipo_vendor.py               # Live IPO feed, DRHP table parser, exchange listing checker
│   ├── amfi_mf.py                  # AMFI Mutual Funds live directory & historical NAV parser
│   ├── etf_vendor.py               # NSE India live orderflow turnover & ETF clustering
│   ├── screener_in/                # Screener.in fundamental scraping for Indian stocks
│   ├── moneycontrol/               # Moneycontrol fundamental data
│   ├── tradingview/                # TradingView technical indicator consensus
│   ├── kotak_neo/                  # Kotak Neo brokerage integration
│   ├── interactive_brokers/        # Interactive Brokers API integration
│   └── web_search.py               # Free DuckDuckGo & Google News RSS search
├── analysis/
│   ├── portfolio_analyzer.py       # Portfolio P&L, HHI concentration skew, AI rebalancing
│   ├── institutional/
│   │   └── flow_analyzer.py        # FII/DII flows, bulk/block deals, mutual fund flows
│   └── mutual_funds/
│       └── analyzer.py             # Mutual fund NAV, returns, expense ratio metrics
├── wallet/
│   └── manager.py                  # Central portfolio, risk rules, position sizing, live & paper modes
├── strategies/
│   ├── intraday.py                 # Intraday technical momentum strategy
│   └── long_term.py                # Long-term fundamental value strategy
├── alerting/
│   └── manager.py                  # Alerting & notification system (Email, Slack, Telegram)
├── report_html.py                  # Standalone vector HTML report generator
├── default_config.py               # Configuration including Indian market vendors & benchmarks
└── main.py                         # Updated main entry point with demonstration
cli/
├── web_app.py                      # Production FastAPI server & Web UI terminal (Tailwind CSS)
├── main.py                         # Typer CLI application (`tradingagents run`, `ui`)
└── display.py                      # Rich terminal console formatting
```

---

## 🚀 Key Modules & Capabilities

### 1. 🚀 Indian IPO (DRHP) Intelligence (`ipo_vendor.py`)
- **Zero Dummy Data Mandate:** No synthetic placeholder numbers or static fallback dictionaries (`_FALLBACK_SEED_IPOS` deleted).
- **Live Scraper:** Pulls active Mainboard and SME IPOs with live GMP, price band, and bidding dates.
- **10 Prospectus Tables Extracted:** Implied post-issue market cap ($(\text{Post Shares} \times \text{Cut-Off}) / 10^7$), objects of the issue (CapEx, Debt Prepayment, General Corporate), restated trailing financials, balance sheet solvency (Debt/Equity), and listed peer comparison.
- **Secondary Listing Detection:** Verifies whether a stock already trades on NSE/BSE (e.g. Swiggy, NTPC Green Energy) and routes to secondary stock analysis.
- **3-Agent Committee:** Prospectus Auditor, Devil's Advocate Debate, and Lead Portfolio Manager with 4 Action Verdicts (`DUAL CHAMPION`, `FLIP ONLY`, `LONG-TERM SLEEPER`, `COMPLETE AVOID`).

### 2. 🪙 Mutual Fund Intelligence (`amfi_mf.py`)
- Live directory search across 2,000+ registered AMFI schemes via `portal.amfiindia.com`.
- Historical NAV time-series parsing computing 1M, 6M, 1Y, 3Y, 5Y CAGR returns.
- Scheme details: AMC / Fund House, ISIN, Category, Total Expense Ratio (TER), and Exit Load.
- Peer alternative comparisons within the same AMFI category.

### 3. 📊 ETF Screener & Comparator (`etf_vendor.py`)
- Live orderflow turnover (`trdVal`) scraped directly from NSE India.
- Real-time valuation spread: CMP vs. NAV premium/discount percentage.
- Technical health: 52-Week High/Low range visual bar, 50 DMA, 200 DMA, and 14-day RSI.
- Clustering across asset categories: Gold, Silver, Banking, IT, Auto, Pharma, CPSE/PSU, and Nifty 50.

### 4. 💼 Portfolio Health & Strategy Engine (`portfolio_analyzer.py`)
- Interactive holdings grid with CSV import and export.
- Real-time valuation, invested capital, and unrealized P&L.
- Herfindahl-Hirschman Index (HHI) concentration skew rating:
  - $HHI < 1,500$: Healthy diversification.
  - $1,500 \le HHI \le 2,500$: Moderate concentration risk.
  - $HHI > 2,500$: High idiosyncratic concentration danger.
- AI-driven rebalancing recommendations (BUY / HOLD / SELL).

### 5. 🖥️ Institutional Web UI Terminal (`cli/web_app.py`)
- Fast, zero-npm single-page application built with modern Tailwind CSS and vanilla JavaScript.
- Dual-tier LLM host toggle: Google Colab (`OLLAMA_NUM_PARALLEL=4`) vs. Local Ollama.
- Complete REST API suite (`/api/analyze`, `/api/mf/...`, `/api/etf/...`, `/api/ipo/...`, `/api/portfolio/...`).

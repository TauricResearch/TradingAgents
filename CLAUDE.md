# CLAUDE.md

This file provides architectural guidance and operational standards to Claude Code (claude.ai/code) when working within the `tradex-agent` repository.

---

## 🔧 Common Development Commands

### Installation & Virtual Environment
```bash
# Windows PowerShell
.tradex\Scripts\activate

# Install with development dependencies
pip install -e ".[dev]"
```

### Running the Application
```bash
# Launch Institutional Web UI Terminal (http://localhost:8080)
$env:PYTHONUTF8=1; .tradex\Scripts\python.exe -m cli.main ui

# Run CLI Multi-Agent Analysis with Colab LLM
$env:PYTHONUTF8=1; .tradex\Scripts\python.exe -m cli.main run --ticker RELIANCE.NS --colab

# Run CLI Multi-Agent Analysis with Local Ollama
$env:PYTHONUTF8=1; .tradex\Scripts\python.exe -m cli.main run --ticker VEDPOWER --local
```

### Testing & Verification
```bash
# Run isolated unit tests (all external network calls mocked)
pytest -m "not integration"

# Run specific test file
pytest tests/test_ipo_pipeline.py
pytest tests/test_web_dashboard.py
```

### Linting & Formatting
```bash
# Check code style with ruff
ruff check .

# Automatically fix fixable issues
ruff check --fix .

# Format code
ruff format .
```

---

## 🏛️ System Architecture & Data Flow

Tradex Agent is a multi-agent financial intelligence framework built on **LangGraph**, providing deep reasoning across Indian (NSE/BSE) and global secondary equities, unlisted IPOs, mutual funds, ETFs, and multi-asset portfolios.

### End-to-End Pipeline Overview

```mermaid
flowchart TD
    subgraph INGESTION["1. Data Ingestion & Vendor Router (Live Scraping & APIs)"]
        D1["Secondary Equities<br>(Screener.in, Moneycontrol, TV, yfinance)"]
        D2["Indian Mutual Funds<br>(AMFI India portal.amfiindia.com)"]
        D3["ETFs<br>(NSE India trdVal Orderflow, yfinance)"]
        D4["Indian IPOs & DRHP<br>(IPOWatch Live Feed & 10 Prospectus Tables)"]
        D5["Macro & Sentiment<br>(FRED, Google News RSS, DuckDuckGo, Reddit)"]
    end

    subgraph LLM_TIERS["2. Dual-Tier LLM Architecture (16k Context Window)"]
        HOST["Host Switch: Local Ollama vs. Google Colab (Cloudflare Tunnel)"]
        Q_TIER["Quick Think Tier (Ollama/Qwen3:8b)<br>Fast Tool Execution & Analyst Reports"]
        D_TIER["Deep Think Tier (DeepSeek-R1 / Qwen3:30b)<br>Structured Debate, Risk Management & Sizing"]
    end

    subgraph SWARMS["3. Multi-Agent Reasoning Engines"]
        direction TB
        subgraph SWARM_EQ["12-Agent Secondary Equity Swarm (LangGraph)"]
            A1["Parallel Analysts (Market, News, Fundamentals, Sentiment)"]
            A2["Bull vs. Bear Researchers (Structured Debate)"]
            A3["Research Manager (Synthesis)"]
            A4["Trader (Order Proposal & Target/SL)"]
            A5["Risk Committee (Market, Volatility, Liquidity)"]
            A6["Portfolio Manager (Final Decision & Execution Verdict)"]
            A1 --> A2 --> A3 --> A4 --> A5 --> A6
        end

        subgraph SWARM_IPO["3-Agent IPO Committee (Parallel / Sequential)"]
            I1["Prospectus Auditor (Tables 0-9 Restated Financials & Balance Sheet)"]
            I2["Devil's Advocate Debate (GMP vs. OFS Dilution Risk)"]
            I3["Lead Portfolio Manager (4 Action Verdicts / Already Listed Route)"]
            I1 --> I2 --> I3
        end
    end

    subgraph PRESENTATION["4. Presentation Layer"]
        CLI["Typer & Rich CLI (tradingagents run)"]
        WEB["Institutional Web UI (cli/web_app.py - http://localhost:8080)"]
        API["Threaded HTTP API and status polling (/api/...)"]
    end

    INGESTION --> LLM_TIERS
    LLM_TIERS --> SWARMS
    SWARMS --> PRESENTATION
```

---

## 📦 Directory Structure & Code Responsibilities

```
tradex-agent/
├── cli/                                # CLI & Web Application layer
│   ├── main.py                         # Typer CLI entrypoint (`tradingagents run`, `ui`)
│   ├── web_app.py                      # Threaded HTTP server & Web UI terminal (Tailwind CSS, zero-node JS)
│   ├── prefs.py                        # Persistent CLI user preferences
│   └── display.py                      # Rich terminal console formatting
├── tradingagents/                      # Core Multi-Agent Trading Framework
│   ├── graph/                          # LangGraph stateful graph definitions
│   │   ├── trading_graph.py            # Primary 12-agent state machine & propagation
│   │   └── propagation.py              # Node-to-node execution logic
│   ├── agents/                         # Individual LLM Agent implementations
│   │   ├── analysts/                   # Market, Fundamentals, News, Sentiment analysts
│   │   ├── researchers/                # Bull and Bear debate researchers
│   │   ├── managers/                   # Research Manager & Lead Portfolio Manager
│   │   ├── trader/                     # Order proposition & position sizing
│   │   └── risk/                       # Risk management committee
│   ├── dataflows/vendors/              # Market data ingestion layer (Truth-in-Reporting)
│   │   ├── ipo_vendor.py               # Live IPO feed, DRHP table parser, exchange listing checker
│   │   ├── amfi_mf.py                  # AMFI Mutual Funds live directory & historical NAV parser
│   │   ├── etf_vendor.py               # NSE India live orderflow turnover & ETF clustering
│   │   ├── screener_in/                # Screener.in fundamental scraping for Indian stocks
│   │   ├── moneycontrol/               # Moneycontrol fundamental data
│   │   ├── tradingview/                # TradingView technical indicator consensus
│   │   ├── kotak_neo/                  # Kotak Neo brokerage integration
│   │   ├── interactive_brokers/        # Interactive Brokers API integration
│   │   └── web_search.py               # Free DuckDuckGo & Google News RSS search
│   ├── analysis/                       # Specialized quantitative engines
│   │   ├── portfolio_analyzer.py       # Portfolio P&L, HHI concentration skew, AI rebalancing
│   │   ├── institutional/              # FII/DII institutional flow analyzer
│   │   └── mutual_funds/               # Mutual fund metrics analyzer
│   ├── wallet/                         # Portfolio & risk state
│   │   └── manager.py                  # WalletManager, paper trading & live order dispatch
│   ├── strategies/                     # Intraday momentum & long-term value strategies
│   ├── alerting/                       # Notification & alert delivery (Email, Slack, Telegram)
│   ├── default_config.py               # Master configuration dictionary & environment mapping
│   └── report_html.py                  # Standalone vector HTML report generator
└── tests/                              # Pytest test suite (100% test isolation, 1,300+ tests)
    ├── test_ipo_pipeline.py            # IPO table parser, listing detector, committee tests
    ├── test_web_dashboard.py           # Web dashboard API endpoints tests
    └── conftest.py                     # Offline socket blocker (`_no_network`) fixture
```

---

## 🌐 Complete Backend REST API Reference

The dashboard runs on a threaded HTTP server at `127.0.0.1:8080` by default. It starts analysis with `POST /api/run` or `POST /api/ipo/analyze` and polls `GET /api/status` for progress. See the [dashboard API reference](README.md#complete-backend-rest-api-reference) for the full route and parameter list.

---

## 🖥️ Web UI Dashboard Architecture

The frontend is a zero-dependency single-page application built directly into [`cli/web_app.py`](file:///c:/Users/Naman/tradex-agent/cli/web_app.py) using Tailwind CSS and native JavaScript:

1. **📈 Ticker Analysis (`#view-ticker`)**: 5-stage progress pipeline, live uncropped streaming thought terminal, in-page HTML/MD report viewer & download.
2. **🪙 Mutual Fund Intelligence (`#view-mf`)**: 2,000+ AMFI scheme directory, real-time NAV, CAGR horizon table, category peer comparison, 1-click 12-agent analysis.
3. **📊 ETF Screener & Comparator (`#view-etf`)**: NSE live turnover ranking, CMP vs. NAV spread meter, 52-week range bar, technical indicators, 1-click 12-agent analysis.
4. **🚀 Indian IPO (DRHP) Intelligence (`#view-ipo`)**: Categorized auto-discovered dropdown, live GMP meter, Fresh vs. OFS capital dilution bar, objects of issue, QoQ financials, peer valuation, 4 Action Verdicts.
5. **💼 Portfolio Health Engine (`#view-portfolio`)**: Interactive holdings grid, CSV import/export, unrealized P&L, HHI concentration skew rating, automated rebalancing, HTML report export.

---

## 🛡️ Truth-in-Reporting Mandate

- **Never populate mock or simulated placeholder numbers** for live financial assets.
- If a metric is not yet disclosed in a company's DRHP or RHP filing, report explicitly as `"Disclosed in RHP / TBA"` or `"Awaiting Prospectus Disclosure"`.
- Zero hardcoded fallback registries (no static dictionaries masking live scraping failures).

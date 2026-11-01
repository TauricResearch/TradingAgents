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
        API["FastAPI REST & SSE Server (/api/...)"]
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
│   ├── web_app.py                      # FastAPI server & Web UI terminal (Tailwind CSS, zero-node JS)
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

The Web UI server in [`cli/web_app.py`](file:///c:/Users/Naman/tradex-agent/cli/web_app.py) runs on port `8080` and exposes the following production endpoints:

| Endpoint | Method | Parameters / Body | Description |
| :--- | :---: | :--- | :--- |
| `/` | `GET` | None | Serves the full single-page institutional terminal HTML/CSS/JS. |
| `/api/config` | `GET` | None | Returns current LLM host mode (`colab` vs `local`), tunnel URL, and active models. |
| `/api/config` | `POST` | `{"host_mode": "colab"\|"local"}` | Switches active LLM host mode at runtime without restarting server. |
| `/api/analyze` | `GET` | `ticker`, `date`, `analysts`, `depth` | **Server-Sent Events (SSE)** streaming live 12-agent thought logs and final report. |
| `/api/mf/search` | `GET` | `q` (search query, min 2 chars) | Searches 2,000+ Indian mutual funds by scheme name or AMC. |
| `/api/mf/details` | `GET` | `code` (AMFI scheme code, e.g. `122639`) | Returns real-time NAV, 1M–5Y CAGR returns, TER, exit load, and peer alternatives. |
| `/api/etf` | `GET` | None | Returns all active NSE ETFs ranked by live orderflow turnover (`trdVal`). |
| `/api/etf/details` | `GET` | `ticker` (e.g. `NIFTYBEES`) | Returns live turnover, CMP vs. NAV premium/discount %, 50/200 DMA, RSI, and peers. |
| `/api/ipo/directory` | `GET` | None | Returns live auto-discovered Indian IPOs (Mainboard & SME) with GMP & status. |
| `/api/ipo/details` | `GET` | `symbol` or `company_name` | Deep-parses prospectus tables (implied cap, objects, financials, peers, listing check). |
| `/api/ipo/analyze` | `POST` | `{"symbol": "..."}` | Runs the 3-Agent IPO Investment Committee with streaming SSE progress logs. |
| `/api/portfolio/analyze` | `POST` | `{"holdings": [{"ticker": "...", "shares": ..., "buy_price": ...}]}` | Computes live market valuation, P&L, HHI concentration index, and rebalancing plan. |
| `/api/reports/view` | `GET` | `path` | Renders a generated HTML report securely inside the dashboard viewer. |
| `/api/reports/download`| `GET` | `path`, `format` (`html` or `md`) | Triggers instant browser file download of analysis report. |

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

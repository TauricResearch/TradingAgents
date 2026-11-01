# AGENTS.md - Tradex Agent Development & Architectural Guide

This file is the primary onboarding and operational guide for all AI agents working within the `tradex-agent` repository. Any autonomous agent (Gemini, Claude, Antigravity, etc.) must read this file to understand the architecture, data flows, multi-agent swarms, REST APIs, and Web UI capabilities.

---

## 🚀 Core Mandate: Specialized Skills Activation

Whenever you perform coding, design, testing, debugging, or strategy work in this repository, **you must proactively reference and adhere to the specialized skills** installed under `.agents/skills/` (sourced from `agentic-awesome-skills`).

### Domain Skill Mapping

| Task Domain | Activated Skills (`.agents/skills/`) | Primary Focus & Principles |
| :--- | :--- | :--- |
| **LangGraph & Multi-Agent** | `langgraph`<br>`multi-agent-architect`<br>`llm-application-dev-langchain-agent`<br>`langchain-architecture`<br>`multi-agent-patterns` | Stateful graph construction, node/edge routing, checkpointers (`SqliteSaver`), supervisor & swarm patterns, state isolation, cycle handling, ReAct loops. |
| **Agent Evals, Memory & Security** | `agent-observability`<br>`agent-evals`<br>`agent-memory-systems`<br>`ai-agent-security`<br>`ai-engineer`<br>`llm-prompt-optimizer` | Traceability, token & cost metrics, automated eval rubrics, defense against prompt injection and tool abuse, prompt token optimization. |
| **Trading, Quant & Backtesting** | `backtesting-frameworks`<br>`quant-analyst`<br>`calibrate-first`<br>`krexa` | Rigorous backtesting without lookahead bias or survivorship bias, slippage & fee modeling, risk metrics (Sharpe, Sortino, max drawdown), signal detection floors. |
| **Python 3.11+ & Async Core** | `python-pro`<br>`async-python-patterns`<br>`python-development` | Modern Python features, strict type hinting (`typing`), `asyncio` streaming dataflows, resilient error handling, package structure. |
| **Testing & TDD** | `pytest-skill`<br>`python-testing-patterns`<br>`tdd`<br>`agentic-test-audit`<br>`agentic-verify` | Red-Green-Refactor, parameterized unit tests, mock external broker/dataflow APIs, test isolation, mutant testing, verifying coverage. |
| **Systematic Debugging** | `systematic-debugging`<br>`debugging-and-error-recovery` | 4-phase root cause analysis before making code edits. Hypothesize, isolate, reproduce with test, fix root cause, verify. |
| **Code Quality & Architecture** | `clean-code`<br>`clean-code-guard`<br>`code-refactoring-refactor-clean`<br>`code-review-checklist`<br>`architecture-patterns` | Robert C. Martin ("Uncle Bob") Clean Code, SOLID, DRY, Hexagonal / Clean Architecture, refactoring tech debt, pre-commit checklists. |
| **API, DevOps & Workflows** | `api-design-principles`<br>`container-hardening`<br>`git-pr-workflows-git-workflow` | REST API standards, Dockerfile minimal attack surface, structured Git branch & PR workflows. |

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

## 📦 Directory Structure & Responsibilities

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

The Web UI server in [`cli/web_app.py`](file:///c:/Users/Naman/tradex-agent/cli/web_app.py) runs on port `8080` (or `PORT` env var) and exposes the following production REST and SSE endpoints:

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

The frontend is a zero-dependency, ultra-fast single-page application built directly into [`cli/web_app.py`](file:///c:/Users/Naman/tradex-agent/cli/web_app.py) using Tailwind CSS and native modern JavaScript.

### The 5 Operational Views

1. **📈 Ticker Analysis (`#view-ticker`)**:
   - 5-stage visual execution pipeline: Analysts $\to$ Bull/Bear Debate $\to$ Trader $\to$ Risk Committee $\to$ Portfolio Manager.
   - Live uncropped streaming terminal displaying agent reasoning, reflections, and tool invocations.
   - In-page action banner: 1-click **Read Report**, **Download HTML**, and **Download Markdown**.
2. **🪙 Mutual Fund Intelligence (`#view-mf`)**:
   - Search across 2,000+ AMFI schemes with auto-suggest.
   - Comprehensive performance card: 1M, 6M, 1Y, 3Y, 5Y CAGR returns, TER, Fund House, and Category.
   - **"Run 12-Agent Analysis"** launches deep multi-agent committee investigation on the fund holdings.
3. **📊 ETF Screener & Comparator (`#view-etf`)**:
   - Real-time orderflow tracking from NSE India sorted by live trading turnover.
   - Valuation spread tracking: CMP vs. NAV premium/discount percentage.
   - 52-Week High/Low range visual meter, 50/200 DMA, and 14-day RSI.
4. **🚀 Indian IPO (DRHP) Intelligence (`#view-ipo`)**:
   - Organized live dropdown categorized into **🔥 Open for Bidding**, **📅 Upcoming**, and **📋 Listed Benchmarks**.
   - **Secondary Market Listing Detector**: If an IPO is already trading on NSE/BSE (e.g. Swiggy, NTPC Green), it warns the user and provides a 1-click router to Stock Analysis.
   - **4 Action Verdicts**: `DUAL CHAMPION`, `FLIP ONLY`, `LONG-TERM SLEEPER`, or `COMPLETE AVOID`.
   - 10 Visual Pillars: Live GMP meter, Fresh vs. OFS Dilution bar, Objects of Issue (CapEx vs. Debt Prepayment), Trailing Restated Financials, and Peer Valuation.
5. **💼 Portfolio Health Engine (`#view-portfolio`)**:
   - Interactive holdings grid with CSV import and export.
   - Live calculation of Invested Value, Current Market Value, and Unrealized P&L.
   - Herfindahl-Hirschman Index (HHI) concentration skew rating:
     - $HHI < 1,500$: Healthy diversification.
     - $1,500 \le HHI \le 2,500$: Moderate concentration risk.
     - $HHI > 2,500$: High idiosyncratic concentration danger.
   - Automated AI-driven portfolio rebalancing recommendations (BUY / HOLD / SELL).

---

## 🛡️ Truth-in-Reporting Mandate (Zero Dummy Data)

A core rule established across the codebase:
- **Never populate mock or simulated placeholder numbers** for live financial assets.
- If a metric is not yet disclosed in a company's DRHP or RHP filing, report explicitly as `"Disclosed in RHP / TBA"` or `"Awaiting Prospectus Disclosure"`.
- Never use static fallback registries (such as the legacy `_FALLBACK_SEED_IPOS`) that mask live scraping failures.

---

## 🔧 Workflow Execution & Testing Standards

1. **Before Modifying Code**:
   - For bugs: Follow `systematic-debugging`. Formulate a hypothesis and create a reproducing test.
   - For multi-agent graphs: Follow `langgraph` and `multi-agent-architect`. Ensure state schemas and nodes are cleanly typed.

2. **Writing Code**:
   - Follow `clean-code` and `python-pro`. Use explicit typing (`from typing import Any`, `dict[str, Any]`, etc.).
   - Follow `async-python-patterns` for asynchronous I/O and streaming endpoints.

3. **Verifying Code**:
   - **Offline Unit Testing**: Run `pytest -m "not integration"`. Unit tests must NOT touch the live network; mock external HTTP calls (`requests.get`) and `yfinance.Ticker` using pytest fixtures or monkeypatching as demonstrated in `tests/test_ipo_pipeline.py`.
   - **Linting & Formatting**: Run `ruff check .` and `ruff format .` to maintain zero-lint status.
   - **Knowledge Graph Updates**: After editing code, run `graphify update .` to keep the codebase graph synchronized.

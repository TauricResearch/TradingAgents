<p align="center">
  <img src="tradingagents/assets/tauric-logo.svg" width="60%" alt="Tauric Research">
</p>

<div align="center" style="line-height: 1;">
  <a href="https://arxiv.org/abs/2412.20138" target="_blank"><img alt="arXiv" src="https://img.shields.io/badge/arXiv-2412.20138-B31B1B?logo=arxiv"/></a>
  <a href="https://discord.com/invite/hk9PGKShPK" target="_blank"><img alt="Discord" src="https://img.shields.io/badge/Discord-TradingResearch-7289da?logo=discord&logoColor=white&color=7289da"/></a>
  <a href="https://x.com/TauricResearch" target="_blank"><img alt="X Follow" src="https://img.shields.io/badge/X-TauricResearch-white?logo=x&logoColor=white"/></a>
  <a href="https://github.com/TauricResearch/" target="_blank"><img alt="Community" src="https://img.shields.io/badge/GitHub_Community-TauricResearch-14C290?logo=discourse"/></a>
</div>
<br>
<div align="center">
  <a href="https://github.com/TauricResearch" target="_blank"><img alt="TradingAgents #1 Repository of the Day" src="https://trendshift.io/api/badge/repositories/16192" width="250" height="55"/></a>
</div>
<br>
<div align="center">
  <!-- Keep these links. Translations will automatically update with the README. -->
  <a href="https://www.readme-i18n.com/TauricResearch/TradingAgents?lang=de">Deutsch</a> | 
  <a href="https://www.readme-i18n.com/TauricResearch/TradingAgents?lang=es">Español</a> | 
  <a href="https://www.readme-i18n.com/TauricResearch/TradingAgents?lang=fr">français</a> | 
  <a href="https://www.readme-i18n.com/TauricResearch/TradingAgents?lang=ja">日本語</a> | 
  <a href="https://www.readme-i18n.com/TauricResearch/TradingAgents?lang=ko">한국어</a> | 
  <a href="https://www.readme-i18n.com/TauricResearch/TradingAgents?lang=pt">Português</a> | 
  <a href="https://www.readme-i18n.com/TauricResearch/TradingAgents?lang=ru">Русский</a> | 
  <a href="https://www.readme-i18n.com/TauricResearch/TradingAgents?lang=zh">中文</a>
</div>

---

# TradingAgents: Multi-Agents LLM Financial Trading Framework

## News

<!-- news:start -->
- [2026-10] **TradingAgents v0.6.0** released with reports saved as one HTML page, a provider per model tier so the managers and analysts can run on different models, past decisions settled for every ticker while the analysts work, and company news read from Yahoo search while Yahoo's news feed is down.
- [2026-09] **TradingAgents v0.5.2** released with parallel analysts for a faster analysis, a CLI that runs without prompts from flags such as `--ticker` and `--date`, the run's settings recorded in every report, and backtests that see only data published by each analysis date.
- [2026-09] **TradingAgents v0.5.1** released with a package layout organised by what each module holds (import paths moved), optional Jev screening of social posts, GPT-6 Sol and Luna as the default models, and fixes to run isolation and SEC EDGAR statements.

Full release notes are in [CHANGELOG.md](CHANGELOG.md).

<details>
<summary>Earlier news</summary>

- [2026-09] **TradingAgents v0.5.0** released with point-in-time integrity across every dated path, SEC EDGAR fundamentals served as filed, backtesting over a ticker and date grid, portfolio-aware runs, and current model lineups across every provider.
- [2026-08] **TradingAgents v0.4.0** released with look-ahead / point-in-time fixes across FRED macro, social sentiment, and the decision-log memory; clearer decision signals; working CLI checkpoint resume; Trader price grounding; and the GPT-5.6 and GLM-5.3 models.
- [2026-07] **TradingAgents v0.3.1** released with correctness and stability fixes: Alpha Vantage look-ahead filtering, graph-router crash-safety, graph-shape-aware checkpoint resume, working crypto sentiment sources, a configurable LLM retry budget, Bedrock API-key auth, and Claude Sonnet 5 / Fable 5 support.
- [2026-06] **TradingAgents v0.3.0** released with a verified data-access contract, an expanded provider registry (NVIDIA, Kimi, Groq, Mistral, Bedrock, and any OpenAI-compatible endpoint), FRED and Polymarket data vendors, a current-generation model catalog, and a CI gate.
- [2026-05] **TradingAgents v0.2.5** released with the grounded Sentiment Analyst, GPT-5.5 etc. model coverage, Qwen/GLM/MiniMax dual-region support, `TRADINGAGENTS_*` env-var configurability with API-key auto-detection, remote Ollama support, non-US alpha benchmarks, and ticker path-traversal hardening.
- [2026-04] **TradingAgents v0.2.4** released with structured-output agents (Research Manager, Trader, Portfolio Manager), LangGraph checkpoint resume, persistent decision log, DeepSeek/Qwen/GLM/Azure provider support, Docker, and a Windows UTF-8 encoding fix.
- [2026-03] **TradingAgents v0.2.3** released with multi-language support, GPT-5.4 family models, unified model catalog, backtesting date fidelity, and proxy support.
- [2026-03] **TradingAgents v0.2.2** released with GPT-5.4/Gemini 3.1/Claude 4.6 model coverage, five-tier rating scale, OpenAI Responses API, Anthropic effort control, and cross-platform stability.
- [2026-02] **TradingAgents v0.2.0** released with multi-provider LLM support (GPT-5.x, Gemini 3.x, Claude 4.x, Grok 4.x) and improved system architecture.
- [2026-01] **Trading-R1** [Technical Report](https://arxiv.org/abs/2509.11420) released, with [Terminal](https://github.com/TauricResearch/Trading-R1) expected to land soon.

</details>
<!-- news:end -->

<div align="center">

🚀 [TradingAgents](#tradingagents-framework) | ⚡ [Installation & CLI](#installation-and-cli) | 🎬 [Demo](https://www.youtube.com/watch?v=90gr5lwjIho) | 📦 [Package Usage](#tradingagents-package) | 🤝 [Contributing](#contributing) | 📄 [Citation](#citation)

</div>

> 🎉 **TradingAgents** officially released! We have received numerous inquiries about the work, and we would like to express our thanks for the enthusiasm in our community.
>
> So we decided to fully open-source the framework. Looking forward to building impactful projects with you!

## TradingAgents Framework

TradingAgents is a multi-agent trading framework that mirrors the dynamics of real-world trading firms. By deploying specialized LLM-powered agents: from fundamental analysts, sentiment experts, and technical analysts, to trader, risk management team, the platform collaboratively evaluates market conditions and informs trading decisions. Moreover, these agents engage in dynamic discussions to pinpoint the optimal strategy.

<p align="center">
  <img src="assets/schema.png" style="width: 100%; height: auto;">
</p>

> TradingAgents framework is designed for research purposes. Trading performance may vary based on many factors, including the chosen backbone language models, model temperature, trading periods, the quality of data, and other non-deterministic factors. [It is not intended as financial, investment, or trading advice.](https://tauric.ai/disclaimer/)

Our framework decomposes complex trading tasks into specialized roles.

### Analyst Team
- Fundamentals Analyst: Evaluates company financials and performance metrics, identifying intrinsic values and potential red flags.
- Sentiment Analyst: Aggregates news headlines, StockTwits, and Reddit chatter into a single sentiment read to gauge short-term market mood.
- News Analyst: Monitors global news and macroeconomic indicators, interpreting the impact of events on market conditions.
- Technical Analyst: Utilizes technical indicators (like MACD and RSI) to detect trading patterns and forecast price movements.

The selected analysts work at the same time, each on its own tools, and the research debate starts once all of their reports are in.

<p align="center">
  <img src="assets/analyst.png" width="100%" style="display: inline-block; margin: 0 2%;">
</p>

### Researcher Team
- Comprises both bullish and bearish researchers who critically assess the insights provided by the Analyst Team. Through structured debates, they balance potential gains against inherent risks.

<p align="center">
  <img src="assets/researcher.png" width="70%" style="display: inline-block; margin: 0 2%;">
</p>

### Trader Agent
- Composes reports from the analysts and researchers to make informed trading decisions, determining the timing and magnitude of trades.

<p align="center">
  <img src="assets/trader.png" width="70%" style="display: inline-block; margin: 0 2%;">
</p>

### Risk Management and Portfolio Manager
- Continuously evaluates portfolio risk by assessing market volatility, liquidity, and other risk factors. The risk management team evaluates and adjusts trading strategies, providing assessment reports to the Portfolio Manager for final decision.
- The Portfolio Manager approves/rejects the transaction proposal. If approved, the order will be sent to the simulated exchange and executed.

<p align="center">
  <img src="assets/risk.png" width="70%" style="display: inline-block; margin: 0 2%;">
</p>

## Installation and CLI

### Prerequisites

| What you plan to run | What you need |
| --- | --- |
| CLI or dashboard | Python 3.11+, pip, the project dependencies, and writable results, cache, and memory directories. The dashboard defaults to port 8080. |
| Analysis | One configured LLM provider and the selected models. See [provider credentials](#required-apis). For local Ollama, start the service and pull the configured models. For Colab, start the notebook and configure the tunnel endpoint and token. [Ollama and Colab setup](#local--remote-hosted-llms-ollama--google-colab) |
| Live market data | Network access to the selected sources. Yahoo Finance is the equity fallback. FRED, Alpha Vantage, TypeSafe, and SEC EDGAR use optional provider settings documented in `.env.example`. |
| NSE MCP or local BSE MCP | The Python `indian-market` extra. The free BSE wrapper also needs Node.js 22+, npm, the pinned packages, and a running local launcher. A licensed BSE gateway can be configured separately. [Exchange setup](#exchange-first-indian-equity-data) |
| AWS Bedrock | The Python `bedrock` extra and AWS credentials available to the SDK. |
| Development and tests | The Python `dev` extra. |

Keep credentials in an ignored local `.env` or `.env.enterprise` file as documented in the examples.

### Verify your setup

Run the doctor from the repository root with the same Python interpreter you use for Tradex. It can diagnose missing dependencies before installation. An installed copy also provides `tradingagents-doctor`.

```powershell
python -m cli.doctor
.\.tradex\Scripts\python.exe -m cli.doctor
python -m cli.doctor --dev
python -m cli.doctor --host colab --online
python -m cli.doctor --host local --port 8081 --json --strict
```

By default, the doctor checks installed requirements, CLI and dashboard imports, secret-file Git status, directory permissions, the dashboard port, LLM settings, and configured local services. Use `--host local` or `--host colab` to check a dashboard host profile. The default checks the provider configured for the CLI. Use `--online` to probe supported remote LLM endpoints, configured exchange services, and Yahoo Finance. These probes neither run inference nor submit trades. The doctor omits credentials and configured endpoint URLs from its output.

A `FAIL` exits with status 1. `--strict` also treats warnings as failures. `SKIP` indicates a disabled integration or a probe that requires `--online`. A successful service probe confirms reachability or tool availability. Quote freshness is checked during analysis.

### Installation

Clone TradingAgents:
```bash
git clone https://github.com/TauricResearch/TradingAgents.git
cd TradingAgents
```

TradingAgents needs Python 3.11 or later. Create a virtual environment in any of your favorite environment managers:
```bash
conda create -n tradingagents python=3.13
conda activate tradingagents
```

Or with [uv](https://docs.astral.sh/uv/):
```bash
uv venv --python 3.13
source .venv/bin/activate
```

Install the package and its dependencies (`uv pip install .` with uv):
```bash
pip install .
```

### Docker

Alternatively, run with Docker:
```bash
cp .env.example .env  # add your API keys
docker compose run --rm tradingagents
```

After updating the repository, rebuild the image with `docker compose build`.

Results, reports, the memory log and the cache live in the `tradingagents_data` volume. To keep them in a folder on the host instead, create the folder and point `TRADINGAGENTS_DATA_DIR` at it, in `.env` or the shell: `mkdir -p data && TRADINGAGENTS_DATA_DIR=./data docker compose run --rm tradingagents`.

For local models with Ollama:
```bash
docker compose --profile ollama run --rm tradingagents-ollama
```

### Required APIs

TradingAgents supports multiple LLM providers. Set the API key for your chosen provider:

```bash
export OPENAI_API_KEY=...          # OpenAI (GPT)
export GOOGLE_API_KEY=...          # Google (Gemini)
export ANTHROPIC_API_KEY=...       # Anthropic (Claude)
export XAI_API_KEY=...             # xAI (Grok)
export DEEPSEEK_API_KEY=...        # DeepSeek
export DASHSCOPE_API_KEY=...       # Qwen (international, dashscope-intl.aliyuncs.com)
export DASHSCOPE_CN_API_KEY=...    # Qwen (China, dashscope.aliyuncs.com)
export ZHIPU_API_KEY=...           # GLM via Z.AI (international)
export ZHIPU_CN_API_KEY=...        # GLM via BigModel (China, open.bigmodel.cn)
export MINIMAX_API_KEY=...         # MiniMax (global, api.minimax.io)
export MINIMAX_CN_API_KEY=...      # MiniMax (China, api.minimaxi.com)
export OPENROUTER_API_KEY=...      # OpenRouter
export MISTRAL_API_KEY=...         # Mistral
export MOONSHOT_API_KEY=...        # Kimi (Moonshot)
export GROQ_API_KEY=...            # Groq
export NVIDIA_API_KEY=...          # NVIDIA NIM
export FRED_API_KEY=...            # FRED macro data (free, optional)
export ALPHA_VANTAGE_API_KEY=...   # Alpha Vantage
export TYPESAFE_API_KEY=...        # Jev social-post screening (optional)
```

For Azure OpenAI, copy `.env.enterprise.example` to `.env.enterprise` and fill in your credentials.

For AWS Bedrock, install the extra with `pip install ".[bedrock]"`, set `llm_provider: "bedrock"`, configure AWS credentials (environment variables, `~/.aws/credentials`, or an IAM role) and `AWS_DEFAULT_REGION`, and use a Bedrock model ID, e.g. `us.anthropic.claude-opus-5-5`.

### Local & Remote Hosted LLMs (Ollama & Google Colab)

TradingAgents allows running fully self-hosted, private LLM agents without cloud API billing. You can run locally on your own GPU/CPU or offload inference to a free **Google Colab** instance (T4 GPU with 16 GB VRAM) exposed securely via Cloudflare Tunnel.

#### 1. Self-Hosted Local Ollama (Local GPU / CPU)

Ideal if you have local GPU/CPU resources. Recommended model pairing:
- **Quick Think Model:** `qwen2.5-coder:1.5b` (under 1 GB, fits directly in GPU VRAM for instantaneous analyst/tool operations)
- **Deep Think Model:** `qwen2.5-coder:7b` (4.7 GB, fast reasoning for debate managers and portfolio sizing)

**Setup:**
```bash
ollama pull qwen2.5-coder:1.5b
ollama pull qwen2.5-coder:7b
```

**Configure `.env`:**
```env
TRADINGAGENTS_LLM_HOST=local
OLLAMA_BASE_URL=http://localhost:11434/v1
LOCAL_QUICK_THINK_LLM=qwen2.5-coder:1.5b
LOCAL_DEEP_THINK_LLM=qwen2.5-coder:7b
```

**Run Commands:**
```bash
# Explicit flag to use local Ollama
tradingagents run --ticker VEDPOWER --local

# Alternative alias:
tradingagents run --ticker NVDA --self-hosted
```

#### 2. Google Colab Hosted LLM (Cloudflare Tunnel + FastAPI Auth Proxy)

Ideal for running high-capacity models (e.g. `deepseek-r1:14b` and `qwen3:8b`) on Google Colab's free 16 GB T4 GPU, completely offloading your local machine.

**Colab Host Setup Script:**
Run this in a Google Colab notebook cell (T4 GPU runtime):
```python
# 1. Install Ollama, Cloudflare Tunnel & Proxy dependencies
!curl -fsSL https://ollama.com/install.sh | sh > /dev/null 2>&1
!wget -q -nc https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
!dpkg -i cloudflared-linux-amd64.deb > /dev/null 2>&1
!pip install -q fastapi uvicorn httpx

import os, time, subprocess, threading, re, httpx
from fastapi import FastAPI, Request, Response, HTTPException, status
import uvicorn

# 2. Start Ollama with single-model memory safeguard and 16k context window
env = os.environ.copy()
env["OLLAMA_HOST"] = "127.0.0.1:11434"
env["OLLAMA_MAX_LOADED_MODELS"] = "1"
env["OLLAMA_NUM_PARALLEL"] = "1"
env["OLLAMA_CONTEXT_LENGTH"] = "16384"
subprocess.Popen(["ollama", "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(5)

# Pull models on Colab
subprocess.run(["ollama", "pull", "deepseek-r1:14b"], check=True)
subprocess.run(["ollama", "pull", "qwen3:8b"], check=True)

# 3. Start FastAPI Bearer Auth Proxy (Port 8000)
API_SECRET_TOKEN = "sk-colab-secret-key-12345"  # Match this in your local .env
app = FastAPI()
client = httpx.AsyncClient(base_url="http://127.0.0.1:11434", timeout=600.0)

@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS"])
async def proxy(request: Request, path: str):
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or malformed Authorization header.")
    if auth_header.split(" ", 1)[1].strip() != API_SECRET_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid API Secret Token.")
    
    body = await request.body()
    # Ensure 16k context window for chat completions on Colab Ollama
    if request.method == "POST" and ("chat/completions" in path or "generate" in path):
        try:
            import json
            data = json.loads(body)
            options = data.setdefault("options", {})
            options.setdefault("num_ctx", 16384)
            data.setdefault("num_ctx", 16384)
            body = json.dumps(data).encode("utf-8")
        except Exception:
            pass

    url = httpx.URL(path=f"/{path}", query=request.url.query.encode("utf-8"))
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ("content-length", "host")}
    req = client.build_request(request.method, url, headers=headers, content=body)
    res = await client.send(req, stream=True)
    return Response(content=await res.aread(), status_code=res.status_code, headers=dict(res.headers))

threading.Thread(target=uvicorn.run, kwargs={"app": app, "host": "127.0.0.1", "port": 8000, "log_level": "warning"}, daemon=True).start()
time.sleep(2)

# 4. Expose via Cloudflare Tunnel
tunnel = subprocess.Popen(["cloudflared", "tunnel", "--url", "http://127.0.0.1:8000"], stderr=subprocess.PIPE, text=True)
for line in tunnel.stderr:
    match = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", line)
    if match:
        print(f"\n✅ SECURE OLLAMA ENDPOINT IS LIVE!\n🌐 Base URL: {match.group(0)}\n🔑 API Key:  {API_SECRET_TOKEN}\n")
        break
```

**Configure `.env` locally:**
```env
TRADINGAGENTS_LLM_HOST=colab
COLAB_LLM_URL=https://your-tunnel-subdomain.trycloudflare.com
COLAB_LLM_API_KEY=sk-colab-secret-key-12345
COLAB_QUICK_THINK_LLM=qwen3:8b
COLAB_DEEP_THINK_LLM=deepseek-r1:14b
```

**Run Commands:**
```bash
# Explicit flag to use Google Colab hosted LLM
tradingagents run --ticker VEDPOWER --colab

# Analyze Indian Mutual Funds or ETFs with Colab LLM
tradingagents run --ticker 122639 --colab
tradingagents run --ticker NIFTYBEES --colab
```

---

For any other OpenAI-compatible server (vLLM, LM Studio, llama.cpp, or a custom relay), use `llm_provider: "openai_compatible"` and set the endpoint via `backend_url` (or `TRADINGAGENTS_LLM_BACKEND_URL`), e.g. `http://localhost:8000/v1` for vLLM or `http://localhost:1234/v1` for LM Studio. The model is whatever your server serves. No key is needed for local servers; set `OPENAI_COMPATIBLE_API_KEY` when the endpoint requires one.

With `TYPESAFE_API_KEY` set, the Sentiment Analyst screens StockTwits and Reddit posts with TypeSafe's Jev before reading them. Posts that are not about the company are dropped, and each source opens with a count of the remaining posts by stance: bullish, bearish, neutral, or unclear. Without the key, posts pass through unscreened. `jev-latest` moves with new releases; set `TYPESAFE_DEFAULT_MODEL` to a versioned ID such as `jev-1.13.0` to hold it fixed across runs. To reach Jev through OpenRouter, put an OpenRouter key in `TYPESAFE_API_KEY` and set `TYPESAFE_BASE_URL=https://openrouter.ai/api`.

Alternatively, copy `.env.example` to `.env` and fill in your keys:
```bash
cp .env.example .env
```

### Interactive Web UI Dashboard

If you prefer a rich institutional interface in your browser rather than the terminal CLI (avoiding terminal character cropping, column truncation, or cramped buffers), launch the live Web Dashboard:

```powershell
# Windows PowerShell
$env:PYTHONUTF8=1; .tradex\Scripts\python.exe -m cli.main ui
```
```bash
# Bash / Linux / macOS
tradingagents ui
# or
python -m cli.main ui
```

This starts the production web server at `http://127.0.0.1:8080` and automatically opens your browser.

#### The 5 Operational Dashboard Views

Use **India / Global** in the dashboard navigation to switch markets. India includes Ticker Analysis, Mutual Funds, ETF Screener, IPO Intelligence, and Portfolio Audit. Global uses Ticker Analysis for foreign stocks and ETF price history. Use full Yahoo Finance symbols such as `0700.HK` or `AZN.L` for foreign exchanges. Explicit `.NS` and `.BO` suffixes select India, and other exchange suffixes select Global. Bare stock symbols entered in India use NSE by default.

Dedicated foreign ETF details and mixed-currency portfolio valuation remain separate development items.

1. **📈 Secondary Ticker Analysis (`#view-ticker`)**:
   - **5-Stage Visual Progress Pipeline:** Visually tracks execution from Analysts $\to$ Bull/Bear Debate $\to$ Trader $\to$ Risk Committee $\to$ Portfolio Manager.
   - **One-Click Host Toggle:** Switch between **Google Colab Hosted LLM** (`OLLAMA_NUM_PARALLEL=4`) and **Local Ollama** (`localhost:11434`) seamlessly.
   - **Uncropped Live Stream:** Full real-time thought stream and tool execution logs without terminal truncation.
   - **In-Page Report Actions:** Direct 1-click **Read Report**, **Download HTML**, and **Download Markdown**.
2. **🪙 Mutual Fund Intelligence (`#view-mf`)**:
   - Search across 2,000+ registered Indian mutual fund schemes via `/api/mf/search`.
   - Real-time NAV, NAV date, and CAGR returns across 1M, 6M, 1Y, 3Y, 5Y horizons.
   - Metadata breakdown: Fund House, ISIN, Category, Total Expense Ratio (TER), and Exit Load.
   - **1-Click 12-Agent Swarm:** Instant deep multi-agent committee investigation on underlying fund holdings.
3. **📊 ETF Screener & Comparator (`#view-etf`)**:
   - Live orderflow turnover (`trdVal`) scraped directly from NSE India, ranking active ETFs.
   - Valuation spread tracking: CMP vs. NAV premium/discount percentage.
   - Technical health metrics: 52-Week High/Low range visual bar, 50 DMA, 200 DMA, and 14-day RSI.
   - Dynamic peer discovery clustering alternatives across Gold, Silver, Banking, IT, Auto, and CPSE/PSU.
4. **🚀 Indian IPO (DRHP) Intelligence (`#view-ipo`)**:
   - Categorized live auto-discovered dropdown (🔥 Open for Bidding, 📅 Upcoming, 📋 Listed Benchmarks).
   - **Secondary Market Listing Detector:** Checks whether an IPO is already actively trading on NSE/BSE (e.g. Swiggy, NTPC Green) and provides a 1-click router to Stock Analysis.
   - **The 4 Action Verdicts:** `DUAL CHAMPION`, `FLIP ONLY`, `LONG-TERM SLEEPER`, or `COMPLETE AVOID`.
   - **10 Visual Pillars:** Live GMP meter, Fresh Growth vs. OFS Dilution bar, Objects of the Issue (CapEx vs. Debt Prepayment), Trailing Restated Financials, and Listed Peer Valuation.
5. **💼 Multi-Asset Portfolio Health Engine (`#view-portfolio`)**:
   - Interactive holdings grid with CSV import and export capabilities.
   - Real-time valuation: Invested Capital, Current Market Value, and Unrealized P&L.
   - Herfindahl-Hirschman Index (HHI) concentration skew rating for idiosyncratic risk detection.
   - AI-driven rebalancing recommendations (BUY / HOLD / SELL) and downloadable HTML portfolio reports.

---

### System Architecture & Reasoning Pipelines

Tradex Agent coordinates specialized LLM agent swarms built on top of **LangGraph**:

```mermaid
flowchart TD
    subgraph INGESTION["1. Data Ingestion & Live Scrapers (Truth-in-Reporting)"]
        D1["Secondary Equities<br>(Screener.in, Moneycontrol, TV, yfinance)"]
        D2["Indian Mutual Funds<br>(AMFI India live directory & historical NAV)"]
        D3["ETFs<br>(NSE India live trdVal orderflow)"]
        D4["Indian IPOs & DRHP<br>(IPOWatch feed & 10 Prospectus Tables)"]
        D5["Macro & Social Sentiment<br>(FRED, Google News RSS, DuckDuckGo, Reddit)"]
    end

    subgraph LLM_TIERS["2. Dual-Tier LLM Architecture (16k Context Window)"]
        HOST["Host Switch: Local Ollama vs. Google Colab (Cloudflare Tunnel)"]
        Q_TIER["Quick Think Tier (Ollama/Qwen3:8b)<br>Fast Tool Execution & Analyst Reports"]
        D_TIER["Deep Think Tier (DeepSeek-R1 / Qwen3:30b)<br>Structured Debate, Risk Management & Sizing"]
    end

    subgraph SWARMS["3. Multi-Agent Reasoning Swarms"]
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

        subgraph SWARM_IPO["3-Agent IPO Investment Committee"]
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

#### Truth-in-Reporting Mandate (Zero Dummy Data)
- **Zero Mock Data:** The engine never populates mock or simulated placeholder numbers.
- **Truthful Disclosures:** If an IPO has not yet filed its objects of issue or financial statements, the system explicitly states `"Disclosed in RHP / TBA"` with zero simulated numbers.
- **No Static Fallback Dictionaries:** All static registries (e.g. `_FALLBACK_SEED_IPOS`) have been eliminated in favor of real-time market feeds and exchange verification.

---

### Complete Backend REST API Reference

The dashboard uses Python's threaded HTTP server. Start it with `tradingagents ui` to listen on `127.0.0.1:8080` by default. Use `--host` and `--port` to change the bind address.

| Endpoint | Method | Parameters / Body | Description |
| :--- | :---: | :--- | :--- |
| `/` or `/index.html` | GET | | Dashboard HTML. |
| `/api/config` | GET | | Configured local and Colab URLs and model names. |
| `/api/run` | POST | JSON with `ticker` and optional `date`, `host`, `asset_type`, `analysts`, and `depth` | Starts a background analysis. |
| `/api/ipo/analyze` | POST | JSON with `symbol` or `ticker`, plus optional run settings | Starts a background IPO analysis. |
| `/api/status` | GET | `offset` (default `0`) | Polls run status and returns log messages from the offset. |
| `/api/log` | GET | | Reads the current run's raw log. |
| `/api/report` | GET | | Views the current HTML report. |
| `/api/report/download` | GET | `format=html` or `md` | Downloads the current report. |
| `/api/reports/list` | GET | | Lists saved analysis reports. |
| `/api/reports/saved` | GET | `folder`, `format=html` or `md`, optional `download=1` | Views or downloads a saved report. |
| `/api/mf/search` | GET | `q` | Searches AMFI schemes. |
| `/api/mf/details` | GET | `code` | Returns NAV, returns, expenses, and peers when available. |
| `/api/etf/details` | GET | `ticker` | Returns ETF trading, price, NAV, and peer data when available. |
| `/api/equity/quote` | GET | Exchange-qualified `ticker` (for example `RELIANCE.NS` or `500325.BO`) | Returns a checked quote with exchange, source, timestamp, and fallback status. |
| `/api/ipo/directory` | GET | | Returns the live IPO directory. |
| `/api/ipo/details` | GET | `symbol` (aliases `ticker`, `code`, and `q`) | Returns the IPO dossier and listing check. |
| `/api/portfolio/analyze` | POST | JSON with `holdings` entries containing `ticker`, `quantity`, and `buy_price`, plus optional `cash` | Returns valuation, concentration, and the HTML report. |
| `/api/portfolio/download` | GET | | Downloads the latest portfolio report. |

Both launch routes return `200` when the worker starts, `400` for invalid input, `409` when a run is active, and `500` if the worker cannot start. Poll `/api/status` for completion or failure. The dashboard uses one shared analysis slot.

IPO, ETF, and mutual-fund detail responses include per-metric `provenance`. Portfolio holdings include `price_observation`. An observation records its provider or source URL, the provider's observation date when supplied, and an availability status. Dated market values more than 10 calendar days old are marked stale. A missing IPO disclosure is labeled undisclosed, and a lookup that cannot verify a listing is labeled unverified. Portfolio reports identify holdings valued using purchase price because a quote was missing. Saved research reports include market observations returned by the ETF and fund tools. Historical research withholds live-only snapshots.

### Exchange-first Indian equity data

Install the `indian-market` extra and set `TRADINGAGENTS_NSE_MCP_ENABLED=1` in your ignored `.env` to enable NSE MCP for permitted informational research. Use a qualified symbol such as `RELIANCE.NS` or `500325.BO` to select an exchange explicitly. Stock history, technical indicators, verified snapshots, portfolio quotes, and the dashboard quote route share the exchange-provider logic. If exchange data is unavailable, Yahoo Finance is tried for the same listing. History uses one source per result and distinguishes unadjusted NSE Bhavcopy bars from adjusted Yahoo data. Saved reports for current equity runs include a quote check at completion.

NSE cash-market quotes are delayed and display their actual exchange timestamp. NSE describes use of the public MCP data as informational and non-commercial. [NSE market-data MCP](https://www.nseindia.in/nse-mcp)

For free local BSE equity quotes, install the pinned community wrapper and run Tradex's launcher from the repository root. The launcher binds to localhost and preserves the BSE quote's own timestamp and scrip code. [Community BSE MCP](https://github.com/bshada/nse-bse-mcp)

```powershell
npm.cmd install --prefix .tradex/bse-mcp --save-exact --ignore-scripts nse-bse-mcp@0.1.5 nse-bse-api@0.1.3
node scripts/start-bse-mcp.mjs
```

Set `TRADINGAGENTS_BSE_MCP_QUOTE_URL=http://127.0.0.1:3000/mcp` in the ignored `.env`, then start Tradex in a separate terminal. This community source is for BSE stock quotes. BSE stock history continues through Yahoo unless a separate gateway is configured. Missing, stale, or mismatched quotes fall back to Yahoo for the same `.BO` listing.

If you have a licensed BSE feed, configure `TRADINGAGENTS_BSE_DATA_URL` to its gateway and set `TRADINGAGENTS_BSE_DATA_TOKEN` in `.env` if the gateway uses bearer authentication. This gateway takes priority over the local MCP and exposes these JSON endpoints. It maps the BSE scrip code or symbol to the upstream provider's identifier.

| Gateway endpoint | Query parameters | JSON response |
| --- | --- | --- |
| `GET /quote` | `symbol` | `symbol`, `exchange` (`BSE`), `price`, ISO 8601 `observed_at` |
| `GET /history` | `symbol`, `start`, `end` | `symbol`, `exchange` (`BSE`), `price_basis` (`adjusted` or `unadjusted`), and `data` rows with `date`, `open`, `high`, `low`, `close`, `volume` |

With neither BSE source configured, Tradex uses Yahoo Finance for the requested `.BO` listing.

---

### CLI Usage

Launch the interactive CLI:
```bash
tradingagents run           # installed command
python -m cli.main run      # alternative: run directly from source
```
You will see a screen where you can select your desired tickers, analysis date, LLM provider, research depth, and more. Your previous run's answers come back as the defaults, so pressing Enter accepts them. The `TRADINGAGENTS_*` variables in `.env` still skip their step entirely.

#### Windows PowerShell Usage
```powershell
# Run with Google Colab LLM
$env:PYTHONUTF8=1; .tradex\Scripts\python.exe -m cli.main run --ticker VEDPOWER --colab

# Run with local Ollama
$env:PYTHONUTF8=1; .tradex\Scripts\python.exe -m cli.main run --ticker VEDPOWER --local
```

#### Non-Interactive / Unattended Runs
To run without questions, for a scheduled job or a script, answer the per-run steps with flags and the rest with `TRADINGAGENTS_*` variables:
```bash
# Headless run using Google Colab
tradingagents run --ticker VEDPOWER --colab --save --no-show

# Headless run using local Ollama
tradingagents run --ticker VEDPOWER --local --save --no-show
```
Each flag skips only its own question. Run without a terminal, a missing answer stops the run before it starts and names the flag or variable to set.

A saved report also includes `complete_report.html`, the report as one page with its sections listed beside the text, for reading in a browser, on a phone or in print. Answering the save question at the prompt also asks about the page and can open it in your browser; `--no-html` skips it, and so does `ta.save_reports(state, "NVDA", html=False)` from Python.

### Command Reference Guide

| Goal | Command | Description |
| :--- | :--- | :--- |
| **Interactive Web UI** | `tradingagents ui` | Launches full graphical web dashboard in your browser (`http://localhost:8080`). |
| **Interactive Terminal Wizard** | `tradingagents run` | Launches interactive CLI for ticker, date, analysts, models. |
| **Use Google Colab LLM** | `tradingagents run --ticker <TICKER> --colab` | Offloads inference to Colab GPU via Cloudflare tunnel. |
| **Use Local Ollama** | `tradingagents run --ticker <TICKER> --local` | Routes to local Ollama daemon (`localhost:11434`). |
| **Explicit Host Flag** | `tradingagents run --ticker <TICKER> --host colab` | Explicitly targets `colab` or `local` host mode. |
| **Indian Equity (NSE/BSE)** | `tradingagents run --ticker VEDPOWER --colab` | Auto-routes through Screener.in, Moneycontrol & Yahoo fallback. |
| **Indian Mutual Fund** | `tradingagents run --ticker 122639 --colab` | AMFI scheme evaluation (NAV, expense ratio, category). |
| **ETF Analysis** | `tradingagents run --ticker NIFTYBEES --colab` | Real-time momentum, index tracking & volume checks. |
| **Headless / Automated** | `tradingagents run --ticker NVDA --colab --save --no-show` | Generates markdown & HTML reports without terminal prompts. |
| **Filtered Analysts** | `tradingagents run --ticker RELIANCE.NS --analysts market,news,fundamentals --colab` | Runs only specified analysts. |
| **Portfolio-Aware Sizing** | `tradingagents run --ticker VEDPOWER --portfolio book.json --colab` | Sizes positions against actual holdings and free cash. |
| **Checkpoint Resume** | `tradingagents run --ticker VEDPOWER --checkpoint --colab` | Resumes a crashed or interrupted run from last node. |
| **Clear Checkpoints** | `tradingagents run --clear-checkpoints` | Deletes all saved checkpoint databases for a fresh run. |
| **Backtesting Grid** | `tradingagents backtest NVDA,AAPL --start 2026-06-01 --end 2026-08-01 --every 7` | Backtests past decisions with point-in-time data fidelity. |

### Markets and tickers

TradingAgents works with any market Yahoo Finance covers, using the exchange-suffixed ticker. Company identity and the alpha benchmark resolve automatically per market.

- US: `AAPL`, `SPY`
- Hong Kong: `0700.HK` · Tokyo: `7203.T` · London: `AZN.L`
- India: `RELIANCE.NS`, `.BO` · Canada: `.TO` · Australia: `.AX`
- China A-shares: Shanghai `.SS`, Shenzhen `.SZ` (e.g. `600519.SS` for Kweichow Moutai)
- Crypto: `BTC-USD`, `ETH-USD`

<p align="center">
  <img src="assets/cli/cli_init.png" width="100%" style="display: inline-block; margin: 0 2%;">
</p>

An interface will appear showing results as they load, letting you track the agent's progress as it runs.

<p align="center">
  <img src="assets/cli/cli_news.png" width="100%" style="display: inline-block; margin: 0 2%;">
</p>

<p align="center">
  <img src="assets/cli/cli_transaction.png" width="100%" style="display: inline-block; margin: 0 2%;">
</p>

## TradingAgents Package

### Implementation Details

We built TradingAgents with LangGraph to ensure flexibility and modularity. The framework supports multiple LLM providers: OpenAI, Google, Anthropic, xAI, DeepSeek, Qwen (Alibaba DashScope, international and China endpoints), GLM (Zhipu), MiniMax (global + China), OpenRouter, Ollama for local models, and Azure OpenAI for enterprise.

### Python Usage

To use TradingAgents inside your code, you can import the `tradingagents` module and initialize a `TradingAgentsGraph()` object. The `.propagate()` function will return a decision. You can run `main.py`, here's also a quick example:

```python
from tradingagents.graph.trading_graph import TradingAgentsGraph
from tradingagents.default_config import DEFAULT_CONFIG

ta = TradingAgentsGraph(debug=True, config=DEFAULT_CONFIG.copy())

# forward propagate
state, decision = ta.propagate("NVDA", "2026-09-01")
print(decision)

# the same report tree the CLI saves, under results_dir/reports
ta.save_reports(state, "NVDA")
```

You can also adjust the default configuration to set your own choice of LLMs, debate rounds, etc.

```python
from tradingagents.graph.trading_graph import TradingAgentsGraph
from tradingagents.default_config import DEFAULT_CONFIG

config = DEFAULT_CONFIG.copy()
config["llm_provider"] = "openai"        # e.g. openai, google, anthropic, deepseek, groq, ollama; openai_compatible covers any OpenAI-compatible endpoint (vLLM, LM Studio, llama.cpp, ...)
config["deep_think_llm"] = "gpt-6-sol"    # Model for complex reasoning
config["quick_think_llm"] = "gpt-6-luna"   # Model for quick tasks
config["max_debate_rounds"] = 2

ta = TradingAgentsGraph(debug=True, config=config)
_, decision = ta.propagate("NVDA", "2026-09-01")
print(decision)
```

The quick model serves the analysts, researchers, debaters and trader; the deep model serves the research and portfolio managers. Each can run on its own provider, for example the managers on Claude while the rest run on OpenAI:

```python
config["deep_think_provider"] = "anthropic"
config["deep_think_llm"] = "claude-opus-5-5"
```

A tier on its own provider uses that provider's key and default endpoint; set `quick_think_backend_url` or `deep_think_backend_url` for a local or relay endpoint. The `TRADINGAGENTS_DEEP_THINK_PROVIDER` and `TRADINGAGENTS_QUICK_THINK_PROVIDER` variables set them for the CLI, together with the tier's model variable.

See `tradingagents/default_config.py` for all configuration options.

### Fundamentals as filed

US company statements come from SEC EDGAR, which records the date every figure was filed. A run dated in the past reads the statements exactly as they stood that day: a fiscal year that has ended but has not been filed yet is not served, and a figure restated later still reads as first reported. Apple's 2008 total assets were filed as $39.6B and restated to $36.2B in 2010, so a run dated in between reads $39.6B. EDGAR needs no account or API key.

Other companies' statements come from Yahoo Finance, which dates a statement by the period it covers rather than by when it was published. A run dated today reads them; a run dated in the past is told they are withheld, since Yahoo cannot say which figures were public by then.

Insider trades are dated by when they happened, not when they were filed, so a run dated in the past is told they are withheld as well.

SEC asks callers to identify themselves and refuses requests that carry no contact address, so a default one is sent. Set your own so SEC can reach you rather than the project:

```bash
SEC_EDGAR_USER_AGENT="Your Name your@email.com"
```

It covers companies that file with the SEC, including foreign companies listed in the US. Anything else, such as Hong Kong or A-share listings, falls through to the next vendor in the chain. EDGAR's machine-readable filings begin in 2009, and a fourth quarter is reported as unavailable rather than derived, because filers publish it only inside the annual figure.

### Current holdings

By default the agents do not know what you hold, so their guidance is written for a reader who applies it to their own position. Pass a portfolio to have the trader, the risk analysts and the portfolio manager work against your actual book.

```python
from tradingagents.portfolio import PortfolioContext

portfolio = PortfolioContext.model_validate({
    "cash": 25000.0,
    "currency": "USD",
    "positions": [{"ticker": "NVDA", "quantity": 120, "average_price": 150.0}],
})
_, decision = ta.propagate("NVDA", "2026-09-01", portfolio=portfolio)
```

The CLI takes the same content as a JSON file: `tradingagents --portfolio my_book.json`.

An empty `positions` list means a flat book, which is different from passing nothing. A run without a portfolio is never treated as flat.

## Persistence and Recovery

TradingAgents persists two kinds of state across runs.

### Memory log

The memory log is always on. Each completed run appends its decision to `~/.tradingagents/memory/trading_memory.md`. While the analysts of a later run work, TradingAgents settles every logged decision whose holding period has passed: it fetches the realised return (raw, and alpha against the instrument's regional benchmark) and generates a one-paragraph reflection. The Portfolio Manager then reads the most recent decisions for the same ticker plus recent lessons from other tickers, so each analysis carries forward what worked and what didn't. If settling fails, the run goes on and its report says so.

Override the path with `TRADINGAGENTS_MEMORY_LOG_PATH`.

To settle decisions without running an analysis, for a scheduled job, call `ta.settle_all_pending()`; it returns the decisions it settled and any it could not.

### Checkpoint resume

Checkpoint resume is opt-in via `--checkpoint`. When enabled, LangGraph saves state after each node so a crashed or interrupted run resumes from the last successful step instead of starting over. The run view says whether it resumed a saved run or started fresh. Checkpoints are cleared automatically on successful completion.

Per-ticker SQLite databases live at `~/.tradingagents/cache/checkpoints/<TICKER>.db` (override the base with `TRADINGAGENTS_CACHE_DIR`). Use `--clear-checkpoints` to reset all of them before a run.

```bash
tradingagents --checkpoint           # enable for this run
tradingagents --clear-checkpoints    # reset before running
```

```python
config = DEFAULT_CONFIG.copy()
config["checkpoint_enabled"] = True
ta = TradingAgentsGraph(config=config)
_, decision = ta.propagate("NVDA", "2026-09-01")
```

## Evaluating decisions over time

One run gives one decision, which cannot tell you whether the system decides well. `run_backtest` runs the same pipeline over a grid of tickers and dates, writes to a memory log of its own, and scores the decisions whose holding window has since traded.

```python
from tradingagents.backtest import iter_grid, run_backtest, summarize

dates = iter_grid("2026-06-01", "2026-08-01", every_n_days=7)
result = run_backtest(["NVDA", "AAPL"], dates, config, selected_analysts=["market", "news"])
print(summarize(result).render())
```

From the CLI:

```bash
tradingagents backtest NVDA,AAPL --start 2026-06-01 --end 2026-08-01 --every 7
```

Each cell is scored on realized alpha against the instrument's regional benchmark, grouped by rating. Your own memory log is never written to, and re-running the same grid with `run_id=result.run_id` skips the cells that already ran, so an interrupted sweep continues where it stopped.

## Reproducibility

TradingAgents is LLM-driven, so two runs of the same ticker and date can differ. This is expected for a research tool built on language models, not a defect. The variation comes from a few distinct sources, and it helps to separate them.

Language model sampling is non-deterministic. Even at a fixed temperature, providers do not guarantee byte-identical output across calls, and reasoning models (the default GPT-6 family, and any thinking-mode model) vary the most because their internal reasoning is itself sampled.

Live data moves. News, StockTwits, and Reddit return different content as time passes, so a run today sees different inputs than a run last week even for the same historical trade date. Pin the analysis date to hold the price and indicator window fixed, but the social and news sources still reflect "now".

To reduce variation you can lower the sampling temperature. Set `temperature` in your config (or `TRADINGAGENTS_TEMPERATURE` in `.env`); lower values make models that honor it more repeatable. The current curated models are reasoning-first and largely ignore temperature, so for tighter reproducibility name a non-reasoning model in your config, or in `TRADINGAGENTS_DEEP_THINK_LLM` and `TRADINGAGENTS_QUICK_THINK_LLM`. Any model ID your provider serves is accepted, whether or not the picker lists it.

```python
config = DEFAULT_CONFIG.copy()
config["llm_provider"] = "openai"
config["temperature"] = 0.0
# Reasoning models ignore temperature. For tighter reproducibility, name a
# non-reasoning model in deep_think_llm / quick_think_llm.
```

What does not vary anymore: the analyzed company identity is resolved deterministically from the ticker before any agent runs, and the market analyst grounds exact price and indicator claims in a verified data snapshot. Earlier reports of "different companies" or fabricated price levels across runs are addressed by these two mechanisms.

Backtest results are not guaranteed to match any published figure. Returns depend on the model, the temperature, the date range, data quality, and the sampling above. Treat the framework as a research scaffold for studying multi-agent analysis, not as a strategy with a fixed, replicable return.

## Contributing

Contributions are welcome: bug fixes, documentation, and feature ideas; past contributions are credited per release in [`CHANGELOG.md`](CHANGELOG.md).

## Citation

Please reference our work if you find *TradingAgents* provides you with some help :)

```
@misc{xiao2025tradingagentsmultiagentsllmfinancial,
      title={TradingAgents: Multi-Agents LLM Financial Trading Framework}, 
      author={Yijia Xiao and Edward Sun and Di Luo and Wei Wang},
      year={2025},
      eprint={2412.20138},
      archivePrefix={arXiv},
      primaryClass={q-fin.TR},
      url={https://arxiv.org/abs/2412.20138}, 
}
```

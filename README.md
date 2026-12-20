# Tradex Agent | Indian market research dashboard

An Indian-market researcher often has to reconcile a company name, two exchange listings, a fund scheme code and an IPO disclosure across different sites. Tradex Agent brings those lookups into a local dashboard. Select a venue, inspect the dated evidence, then ask a configured model a follow-up question and export the result with its sources. A mismatched or stale quote cannot verify an IPO listing.

**For judges** | [Codex evidence pack](CODEX_EVIDENCE_PACK.md) | [Agent guide](AGENTS.md) | [Downloadable release](https://github.com/namanthapliyal/TradingAgents/releases/latest) | [Open local deployment after startup](http://127.0.0.1:8000)

The dashboard runs on the evaluator's machine. Version 1.0.3 includes report downloads and the provider editor. This project extends [Tauric Research's TradingAgents](https://github.com/TauricResearch/TradingAgents).

## Run from a fresh clone

Use Git, a current Node 22 LTS patch or newer, and npm. Run these commands in one terminal.

```sh
git clone https://github.com/namanthapliyal/TradingAgents.git
cd TradingAgents
npm run ci:install
npm run build
npm run web
```

Open [the dashboard](http://127.0.0.1:8000). For a quick walkthrough, open **Mutual funds**, search for a scheme, then inspect its NAV date and chart. This path needs internet access to the data provider. For an offline check, run `npm test` on the submission revision. For generated research, select a provider and model in **Configuration**, save the connection and supply the provider credential if required. The app can also use a running Ollama instance. See [configuration](docs/configuration.md) and the [optional environment template](.env.example).

```mermaid
flowchart LR
    Browser[React dashboard] --> HTTP[Loopback HTTP API]
    HTTP --> Data[Market data router]
    HTTP --> Queue[Research job queue]
    Queue --> Engine[Session and agent loop]
    CLI[Terminal] --> Engine
    Engine --> Models[Hosted models or Ollama]
    Engine --> Tools[Research tools]
    Tools --> Data
    Data --> Sources[Exchange feeds, MFAPI, Yahoo and other sources]
    Engine --> Store[Local sessions]
    Queue --> Reports[Saved jobs and HTML or Markdown reports]
```

## Models

| Provider                                        | Needs                                      |
| ----------------------------------------------- | ------------------------------------------ |
| Tauric AI                                       | [Tauric API key](https://tauric.ai/signup) |
| OpenAI, Anthropic, Google, DeepSeek, OpenRouter | their API key                              |
| Self-hosted models (vLLM, Ollama)               | its address and model                      |
| AI subscriptions (ChatGPT)                      | `tradingagents login chatgpt`              |

With another provider, `/login` adds a Tauric API key for filings, statements and news. See
[docs/models.md](docs/models.md).

## Usage

Type a question and press Enter. Follow the numbered sources to check the answer. Dashboard reports show a
warning when a run records no citations and retain the status of partial runs.

| Command   | Does                                                             |
| --------- | ---------------------------------------------------------------- |
| `/`       | Open the commands                                                |
| `/model`  | Choose the model and how hard it reasons                         |
| `/resume` | Resume an earlier session                                        |
| `/export` | Save the last answer as a PDF report, or the session as Markdown |
| `/copy`   | Copy the last answer                                             |
| `/help`   | List every command and key                                       |

Shift+Tab switches to plan mode, where the agent proposes a research plan first.

## Local dashboard

Build and start the local browser interface from the repository root.

```powershell
npm run build
npm run web
```

Open `http://127.0.0.1:8000`. The first dashboard slice provides exchange-aware equity
quotes, price-history charts, daily observation tables, source details, editable model
connections and data-capability information. Data requests use the shared providers directly.
`node dist/cli/main.js ui` is an alias. Use `web --port 8123` to select another port.

The local dashboard also includes Indian mutual-fund scheme search by name or AMFI code, dated NAV, returns, and a NAV chart and table.

The dashboard includes Indian ETF and IPO directories and details. ETF snapshots link to price history. IPO listing verification can open a verified listed equity.

In the equities **Instrument** field, type at least two letters of a company
name to see listing suggestions for the selected market and exchange. Choose a
suggestion with the mouse or arrow keys and Enter, then select **Load instrument**.

The **Research** view submits questions to the configured model, shows queued/running
jobs and progress, supports cancellation, and reopens saved jobs after a restart.
**Continue session** asks a follow-up using the saved engine session.
Optional research preferences select asset, date, focus and report detail.
**Saved sessions** browses local CLI/dashboard conversations and can continue them.
Research jobs run one at a time. [Research API contracts](docs/web-research-contracts.md)
describe persistence, streaming and the remaining legacy compatibility work.

## Architecture

<p align="center">
  <img src="assets/taxonomy.svg" alt="What TradingAgents can call on: the main agent's tools, its data and compute tools, its agents and its skills" width="100%">
</p>

## Agents and skills

The main agent plans the research, reads what the question needs with its data tools, and works the numbers
with its compute tools. For depth, it briefs specialist agents, each in its own context:

| Agent           | Covers                                                                           |
| --------------- | -------------------------------------------------------------------------------- |
| Equity Research | a company's statements, filings, estimates, valuation, ownership and news        |
| Macro Strategy  | growth, inflation, rates and the yield curve, credit, sectors, cross-asset moves |
| Quant Research  | returns, volatility, drawdowns, correlation and beta, technical indicators       |
| Risk Analysis   | what could make a position lose, and what would show it early                    |

For a known kind of research it follows a skill:

| Area      | Skills                                                                                 |
| --------- | -------------------------------------------------------------------------------------- |
| Companies | company snapshot, earnings preview and review, filing review, full analysis            |
| Valuation | DCF, relative valuation, scenario analysis                                             |
| Markets   | macro outlook, market brief, performance comparison, sector review, technical analysis |
| Risk      | portfolio review, risk assessment, thesis review                                       |

You can add your own agents and skills as Markdown files ([docs/usage.md](docs/usage.md)). TradingAgents researches
and answers; it does not place trades.

## Documentation

- [Install](docs/install.md): the installer, npm, release files and updates.
- [Usage](docs/usage.md): the terminal, one-off questions, sessions, agents and skills, sources, sync and limits.
- [Models](docs/models.md): providers, keys, reasoning and OpenAI-compatible servers.
- [Configuration](docs/configuration.md): files and environment variables.

To report an issue or open a pull request, see [CONTRIBUTING.md](CONTRIBUTING.md); to report a security problem, [SECURITY.md](SECURITY.md).

## Citation

```bibtex
@article{xiao2024tradingagents,
  title={TradingAgents: Multi-agents LLM financial trading framework},
  author={Xiao, Yijia and Sun, Edward and Luo, Di and Wang, Wei},
  journal={arXiv preprint arXiv:2412.20138},
  year={2024}
}
```

## License

Apache-2.0. See [LICENSE](LICENSE).

### NSE market data

Set `TRADINGAGENTS_NSE_MCP_ENABLED=1` to enable direct NSE equity quotes and
Bhavcopy history. See [NSE market data configuration](docs/configuration.md#nse-market-data).

The terminal research tools also support BSE snapshots through a configured
gateway or local MCP bridge, and Indian mutual fund search and historical NAVs
through MFAPI. See the [market data configuration](docs/configuration.md#bse-market-data).

### Indian equity profiles

The `profile` tool accepts exchange-qualified Indian symbols. It reads
Screener.in consolidated financials and uses the standalone page to fill
missing fields. Market capitalization is in INR. Income statement fields
ending in `_inr_crore` are in crore rupees and carry the reported period.
These pages describe the current profile. The HTML parser is installed by
`npm ci` when building from source.

### Indian ETF research

The terminal offers `indian_etf_screen` for NSE turnover rankings and category
peers, and `indian_etf_details` for a single ETF's price, NAV comparison,
liquidity, moving averages, RSI and trailing price returns. Use a bare NSE
symbol such as `GOLDBEES`, a `.NS` or `.BO` symbol, or an `XNSE:` or `XBOM:` key.

The NSE directory refreshes every 15 minutes and retries with a session cookie
when the direct request fails. Results retain exchange observation and NAV
dates. Failed refreshes identify cached data as stale. Fee fields remain
unavailable until a dated source supplies them. BSE prices use their own listing
and carry no NSE NAV comparison. RSI uses 14-session simple-average gains and
losses to preserve the Python ETF workflow's calculation.

### Indian IPO disclosures

`indian_ipo_list` reads IPOWatch's current directory. `indian_ipo_details` reads
its pricing, lot size, issue structure, proceeds, financial periods, KPIs and
peer tables. Both tools retain retrieval dates and disclose unavailable values.
The directory cache lasts 30 minutes. Failed refreshes identify cached data as
stale. These public data sources require no API key.

Use `indian_listing_status` with an exchange symbol or supported company alias
to verify a secondary-market listing before IPO research. A matching, dated
NSE/BSE quote routes to stock analysis. Failed verification remains explicit.
Directory entry symbols identify feed entries and need exchange verification.
The built-in `ipo-analysis` skill coordinates Prospectus Auditor, IPO Devil's
Advocate and IPO Lead Portfolio Manager through the existing delegation engine.
It runs the first two roles together by default and passes both evidence records
to the manager. Sequential research is available through the same workflow.
Web discovery, deterministic fallback reports and dashboard parity remain in
progress.

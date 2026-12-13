# Configuration

Settings and data live in `~/.tauric/tradingagents/`, the configuration directory:

| Where                | What                                                                          |
| -------------------- | ----------------------------------------------------------------------------- |
| `config.json`        | the model, reasoning, provider settings, limits and sync                      |
| `credentials.json`   | stored keys, readable only by you                                             |
| `chatgpt-auth.json`  | a ChatGPT sign-in, readable only by you                                       |
| `history.jsonl`      | the last questions asked in the terminal                                      |
| `agents/`, `skills/` | your own agents and skills (see [usage](usage.md#your-own-agents-and-skills)) |
| `sessions/`          | sessions                                                                      |
| `memory/`            | notes and recorded decisions                                                  |

The update check's state is kept there too. `TRADINGAGENTS_HOME`, an absolute path, moves the whole directory. Skills shared between agent clients, in `~/.agents/skills/`, are read from there wherever the directory is.

A complete `config.json`:

```json
{
  "model": "anthropic/claude-sonnet-5-5",
  "reasoning": "high",
  "providers": {
    "openai-compatible": {
      "baseURL": "https://your-server/v1",
      "contextWindow": 131072
    }
  },
  "limits": { "question": { "time": "20m" } },
  "sync": "on"
}
```

| Environment variable                                                                              | Sets                                                                               |
| ------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| `TRADINGAGENTS_MODEL`                                                                             | the model, as `provider/id` (or the server's model, with `TRADINGAGENTS_BASE_URL`) |
| `TRADINGAGENTS_BASE_URL`                                                                          | an OpenAI-compatible server's address                                              |
| `TRADINGAGENTS_MODEL_API_KEY`                                                                     | that server's key                                                                  |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY` | a provider's key (see [models](models.md))                                         |
| `TAURIC_API_KEY`                                                                                  | the Tauric API key                                                                 |
| `TRADINGAGENTS_SYNC`                                                                              | `on` or `off`, over the setting in `config.json`                                   |
| `TRADINGAGENTS_HOME`                                                                              | one directory for configuration and data                                           |
| `TRADINGAGENTS_NO_UPDATE_CHECK`                                                                   | any non-empty value turns off the check for a newer release                        |

Settings come from the command line first, then the environment, then `config.json`.

## Dashboard settings

Open **Configuration** to edit the model connection. The provider selector includes
Tauric, ChatGPT, OpenAI, Anthropic, Google, DeepSeek, OpenRouter and OpenAI-compatible
servers. Hosted providers offer the application's catalog models and supported
reasoning levels. You can also enter a model ID. Leave configured context blank
to use model metadata, server detection or the application's default.

OpenAI-compatible connections expose the endpoint, automatic/OpenAI/Ollama API
selection, thinking mode, Ollama context allocation and optional sampling settings
for research steps and final answers/summaries. Native Ollama supports local and
remote endpoints. Blank sampling fields use the server defaults.

**Save connection** writes the model settings. The separate API-key forms store or
replace model credentials and the Tauric data/model credential. Existing key values
are represented by their configured status. ChatGPT uses its existing account
sign-in through `tradingagents login chatgpt`. **Refresh configuration** reloads
saved settings and sign-in status.

Each research job takes the effective settings when it starts, including a queued
job that starts after an update. Environment variables retain precedence and their
names appear in the configuration view when active. Settings use the same private
files as the CLI. Other provider blocks, limits and sync settings are preserved.

## NSE market data

Set `TRADINGAGENTS_NSE_MCP_ENABLED=1` to enable direct NSE cash-market quotes and
Bhavcopy daily history. The default endpoints are NSE's public Streamable HTTP
MCP services. To override them, set `TRADINGAGENTS_NSE_MCP_QUOTE_URL` and
`TRADINGAGENTS_NSE_MCP_HISTORY_URL`. The integration uses the MCP TypeScript SDK
installed by `npm ci` when developing from source.

The quote and history tools accept an exchange key such as `XNSE:RELIANCE` or
the familiar `RELIANCE.NS` spelling. For an enabled NSE listing, Yahoo supplies
the fallback when NSE cannot answer. The tool result identifies its source and
whether the history is unadjusted (Bhavcopy) or adjusted (Yahoo).

## BSE market data

Set `TRADINGAGENTS_BSE_MCP_QUOTE_URL` to a running BSE MCP bridge to read quote
snapshots by scrip code or symbol. For a configured BSE gateway, set
`TRADINGAGENTS_BSE_DATA_URL` and, if required, `TRADINGAGENTS_BSE_DATA_TOKEN`.
The gateway takes precedence and serves both quote and history requests. Its
`GET /quote?symbol=500325` response supplies the symbol, exchange, price, and
observation timestamp. Its `GET /history?symbol=500325&start=YYYY-MM-DD&end=YYYY-MM-DD`
response supplies the symbol, exchange, price basis, and dated OHLCV rows.
Exchange history uses a five-minute cache.

## Indian mutual funds

The research tools `indian_fund_search` and `indian_fund_details` read scheme
metadata and daily NAVs from MFAPI at `https://api.mfapi.in/mf/`. They work
without an API key. A historical `as_of` date limits the NAV observations used
for valuation and returns. The scheme description comes from the current
directory.

To run the community BSE MCP bridge locally, install its pinned packages from
the repository root and start the launcher in a separate terminal.

```sh
npm install --prefix .tradex/bse-mcp --save-exact --ignore-scripts nse-bse-mcp@0.1.5 nse-bse-api@0.1.3
node scripts/start-bse-mcp.mjs
```

Set `TRADINGAGENTS_BSE_MCP_QUOTE_URL=http://127.0.0.1:3000/mcp` in the shell
that starts TradingAgents. The launcher preserves the scrip code and exchange
timestamp for quote validation.

Local Ollama servers on port 11434 use the native `/api/chat` endpoint. Both
`http://localhost:11434` and `http://localhost:11434/v1` work. For a remote,
custom-port or Colab Ollama host, set `providers.openai-compatible.api` to
`"ollama"`. Set `api` to `"openai"` to select standard chat completions explicitly.

Ollama requests send `options.num_ctx` on every turn. Allocation uses `numCtx`,
then `contextWindow`, then the application's 32768-token default. The request
budget is capped at the allocation even when `contextWindow` is larger. This
also works before a model is loaded. Smaller settings can leave too little room
for the full research tool catalog, which is reported before the request runs.
Longer contexts require more memory and processing time.

Native Ollama requests default to `think: false` for local responsiveness. Set
`thinking` to `"ollama"` to enable thinking during research and disable it for
time-limited final answers. The existing `"chat-template"` setting also maps to
the native thinking switch on Ollama.

```json
{
  "model": "openai-compatible/qwen3:8b",
  "providers": {
    "openai-compatible": {
      "baseURL": "http://127.0.0.1:11434",
      "api": "ollama",
      "numCtx": 32768,
      "contextWindow": 32768
    }
  }
}
```

OpenAI-compatible servers can return tool calls as a complete JSON object, array,
or a single JSON code fence. Supported calls use `name` and `arguments`, including
OpenAI-style `function` and `tool_calls` envelopes. Recovery checks the offered
tool names and argument schemas before passing calls to the normal tool registry.
Native calls take precedence. Recovery requires a completed response with tool
use allowed. Structured-output requests, prose containing examples, and invalid
call batches retain their text handling.

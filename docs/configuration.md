# Configuration

Settings and data live in `~/.tauric/tradingagents/`, the configuration directory:

| Where                | What                                                                          |
| -------------------- | ----------------------------------------------------------------------------- |
| `config.json`        | the model, reasoning, provider settings, limits, sync and automatic updates   |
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
  "sync": "on",
  "autoUpdate": "on"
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

## Indian market data (NSE)

Quotes and daily price history for NSE cash-market listings come from two MCP servers: a live one for
the quote, a bhavcopy one for the history. Both are needed together, and `nse` is ignored unless both
carry a `url`:

```json
{
  "nse": {
    "live": { "url": "https://<cm-market-server>/mcp", "token": "<token>" },
    "history": { "url": "https://<bhavcopy-server>/mcp", "token": "<token>" }
  }
}
```

`token` is optional, for a server that takes none. A URL must be `http`/`https` and must not carry
credentials in it; put the token in `token`.

Ask for an Indian listing by a key that names the exchange, `NSE:RELIANCE`. A bare ticker is another
source's, so `RELIANCE` on its own does not reach NSE. Only quotes and daily history are served:
statements, filings, news, profiles and ownership have no Indian source, and say so when asked.

Prices are raw bhavcopy values with **no corporate-action adjustment** (`price_basis` says
`unadjusted` on every result), so a split or bonus appears as a step in the series rather than a
restated past. Indicators computed from this history inherit that.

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

## MCP data tools

To add external MCP tools, put an `mcpServers` object in `config.json`. Servers are contacted at startup using Streamable HTTP. Only the tools listed explicitly are offered to the agent; configure only servers and tools you trust, since tools can have side effects. For example:

```json
{
  "mcpServers": {
    "filings": {
      "url": "https://example.com/mcp",
      "headers": { "Authorization": "FILINGS_AUTH" },
      "tools": ["filing_text"]
    }
  }
}
```

Each header value in the file names an environment variable; set `FILINGS_AUTH` to the full header value outside the config file. Omit `headers` for a public server. URLs cannot contain credentials, query parameters or fragments. Servers with configured headers must use HTTPS, except for loopback addresses. The tool is offered as `mcp_filings_filing_text`; `/mcp` lists available MCP tool names. User-defined agents may name these tools or match them with patterns such as `mcp_filings_*`. Restart the application after changing configuration or server tools.

MCP results are treated as external data and recorded with the server name as their source. A server must provide its own effective date; a retrieval time does not establish when financial data was true. Server responses may be sent to the configured model. Skill `allowed-tools` is still informational and does not restrict tool access. OAuth, stdio transports and automatic reconnection during an existing session are not supported.

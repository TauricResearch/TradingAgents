# Research API contracts

Recovered from commit `4796a7ee2ac968d7cd0737f4636595dc20b7e6fe`, using `cli/web_app.py` and `tests/test_web_dashboard.py`. The recorded request fixtures contain the normalization and failure cases asserted by those tests. This recovery reads historical source and assertions. The Python pipeline was not executed. [Recorded fixtures](../tests/fixtures/legacy-web-research.json)

## Legacy surface

| Route                                             | Request and behavior                                                                                                                       | Response                                                                                               |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------ |
| `POST /api/run`                                   | Nonempty `ticker`. Optional `date`, `host`, `asset_type`, `market`, `analysts`, `depth`. Reserve the global slot before starting a thread. | 200 with `message`, 400 for invalid input, 409 while running, 500 if thread startup fails.             |
| `POST /api/ipo/analyze`                           | Uses `symbol` or `ticker`, forces IPO asset type. Shares the analysis slot.                                                                | Same statuses, IPO-specific acceptance message.                                                        |
| `GET /api/status?offset=0`                        | Slice messages from the integer offset. Returns global status, agent statuses and report availability.                                     | 200 with the fields recorded in the fixture.                                                           |
| `GET /api/report`                                 | Read the current HTML report.                                                                                                              | HTML, or 404 when absent.                                                                              |
| `GET /api/report/download?format=md`              | Download Markdown. Other formats select HTML.                                                                                              | 200 with attachment filename `TradingAgents_Report_{ticker}_{date}.md` or `.html`, or 404 when absent. |
| `GET /api/reports/list`, `GET /api/reports/saved` | Saved report inventory and retrieval.                                                                                                      | Require the later report-storage migration.                                                            |

Legacy defaults include host `colab`, empty date, asset type `auto`, analysts `market,news,fundamentals` and depth 1. Host accepts local/colab. Analysts accept an array or comma-separated string. Depth accepts a positive integer or decimal integer string, while booleans are rejected. Dates require valid trade dates. Tickers reject slashes, backslashes, colons, line breaks and NUL. Market rules can add the NSE suffix and reject unsupported market/asset combinations. The legacy global state uses idle/running/completed/error.

## Implemented job surface

| Route                                 | Behavior                                                                                                                                                                                       |
| ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /api/jobs`                      | Strict JSON with `question`, `idempotencyKey`, optional saved `session` ID and optional `research` context. Returns 202 and the job snapshot. Reusing a key for a changed request returns 409. |
| `GET /api/jobs`                       | List saved and current jobs, including session IDs and terminal outcomes.                                                                                                                      |
| `GET /api/jobs/{id}`                  | Poll the current snapshot.                                                                                                                                                                     |
| `GET /api/jobs/{id}/events`           | SSE `job` snapshots with revision IDs. Reconnection accepts Last-Event-ID and returns the latest snapshot, including up to 500 retained progress events.                                       |
| `POST /api/jobs/{id}/cancel`          | Cancel queued or running work. Repeated cancellation returns the current snapshot.                                                                                                             |
| `GET /api/sessions?offset=0&limit=25` | Paginated local CLI/dashboard session summaries. Limit is 1–100. Returns `sessions` and `nextOffset`.                                                                                          |
| `GET /api/sessions/{id}`              | Top-level conversation, numbered sources and incomplete-response markers from the existing session log.                                                                                        |

Jobs use separate engine sessions and one process-wide queue. A retry retains its idempotency mapping across restart when its metadata was saved. A manager lock prevents two dashboard processes from dispatching the same store. Status is queued/running/completed/capped/failed/cancelled/interrupted. Stored queued/running jobs become interrupted on startup. A new submission can continue a saved session through the existing Session.resume behavior.

Browser disconnects close their subscriptions. Explicit cancellation aborts owned model work. Shutdown cancels active work and marks queued jobs interrupted. Session events/commits use the existing session store. Job metadata and bounded progress snapshots use private atomic JSON replacement under `web-jobs` in the application home. A write failure marks the job unsaved and shows a notice. The progress stream includes tool/agent activity, notices and errors. The final answer retains the engine's numbered source references.

Loopback Host/Origin checks apply to reads and writes. Creation requires application/json, a body of at most 64 KiB and a question of at most 12,000 characters. A queue holds up to 32 active jobs. The first UI increment renders plain text answers and supports saved job browsing and session continuation.

Optional `research` contains `instrument`, `market`, `exchange`, `asset`, optional `date`, `focus` and `detail`. Asset accepts stock/etf/mutual_fund/ipo. The structured India view supports all four. The global view supports stocks and ETFs. Listing symbols use the existing exchange resolver. Fund and offering identifiers retain their asset-specific meaning.

Focus accepts market/news/fundamentals/social. Detail accepts brief/standard/detailed. They guide the prompt and preserve configured execution limits. They do not implement the legacy analyst pipeline or integer debate-depth semantics. A valid nonfuture as-of date sets the engine clock and adds dated-evidence instructions. The clock uses the end of the requested market day, capped at the current instant. Historical provider coverage and point-in-time parity still require verification.

Saved-session reads use existing local session files. The transcript includes top-level user/assistant messages and source references, with partial-response markers for unfinished text. Reasoning, commit payloads and sub-agent transcripts stay within their existing session-storage workflows. Known credential strings are redacted from the API view. Session browsing works independently of model generation or job storage availability.

## Configuration editing

`GET /api/config` includes an `editor` object when the dashboard is started through
its CLI entry point. This contains the model connection, provider/model choices,
supported reasoning levels, credential-present flags, active environment override
names and configuration problems. Credentials and endpoint query values are omitted.

`PUT /api/config` saves provider, model, configured context and reasoning settings.
OpenAI-compatible connections also carry a `server` object with `baseURL`, `api`
(`auto`, `openai`, `ollama`), `thinking`, nullable `numCtx` and separate `thinking`
and `plain` sampling presets. Nullable context values clear an explicit override.
Sampling supports temperature, top P, top K and presence penalty within the same
bounds used by the CLI configuration loader. Known models accept their offered
reasoning levels. Native Ollama thinking requires an Ollama connection.

`PUT /api/config/credentials` accepts `name` and `value`, with an optional `endpoint`
for a compatible server's `model` key. Names are `model`, `tauric`, `openai`,
`anthropic`, `google`, `deepseek` and `openrouter`. Server keys remain endpoint-bound.
Connection settings and credentials have separate writes and save actions.

Writes require JSON, a body of at most 16 KiB and the existing local-origin checks.
Updates are serialized and use a private file lock. Invalid or unreadable existing
configuration is preserved on failure. Saved settings are reloaded into the
dashboard, and jobs take a settings snapshot as they start. Previously observed
credentials remain covered by the dashboard's redaction while it runs.

## Report preview and downloads

`GET /api/jobs/{id}/report` renders a saved run's answer as HTML. Optional `format`
accepts `html` (the default) or `md`. Set `download=1` for an attachment with a
filename derived from the run UUID. Unknown or repeated query fields return 400.
Running or queued jobs return 409. A terminal job without an answer returns 404.

Reports include the question, run status, update timestamp, optional instrument
and research date, notices, answer and numbered sources. Capped answers retain
their status. An answer without recorded sources carries a notice. Rendering
reuses the existing report Markdown parser. HTML text is escaped, links accept
HTTP(S), and exported HTML includes its styles for offline viewing. The report
endpoint uses the dashboard's existing local-origin checks and restricts HTML
content with a script-free Content Security Policy. Rendering reads saved job
snapshots and starts no model work.

## Remaining compatibility work

Legacy route aliases, analyst/debate-depth parity, host overrides, dedicated IPO committee entry points, legacy report inventory/retrieval contracts and account-session browsing remain pending. Interactive question/plan approval and configurable generation concurrency also remain pending.

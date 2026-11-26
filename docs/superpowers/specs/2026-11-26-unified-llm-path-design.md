# One path for every model call

## Intent
Every routine (rank, morning, evening, scan, research, a single-ticker analysis) creates its models,
calls them, and is traced in Lookout the same way. Today only the single-ticker graph has the
callbacks and the root span (the user's uncommitted `trading_graph.py` edit). The other routines
call `create_tier_client` themselves without callbacks, and `rank.ask_model` / `rank._text`
repeat what `agents/structured.py` already does.

## Goals
- One place that attaches the run's callbacks: `create_tier_client`.
- One root span per routine run, named after the routine (`rank`, `morning`, `evening`, `scan`,
  `research`, `analyze`), with every model call of the run nested under it.
- One call helper module: `ask_model` and `_text` (as `ask_text`) move into `agents/structured.py`;
  rank, daily, scan and research import them from there.

## Non-goals and anti-goals
- No change to what the routines do, their prompts, their records or their reports.
- No tool-calling for rank or daily agents (approach C, later, only if cards lack data).
- Lookout stays optional: not installed, or failing, means no tracing and the run goes on
  ("external calls degrade, they don't abort").
- Tests never send traces.

## Approaches
- **A (chosen): unify the plumbing.** Callbacks in the factory, a shared span helper, shared call helpers.
  Small diff, same behaviour.
- B: rewrite rank and daily as LangGraph graphs with tool nodes. Rejected: costly, slower, breaks
  point-in-time control and "code computes the numbers".
- C: A, plus read-only tools for some agents. Deferred.

## Design
- `tradingagents/tracing.py` (new, small):
  - `callbacks() -> list`: `[LookoutCallbackHandler()]` created once if `lookout` imports and configures,
    else `[]`. Any exception -> `[]` with one warning.
  - `run(name)`: a context manager that opens the root span (`lookout.run`, `lookout.type=agent`,
    `lookout.agent=<name>`), sets each handler's root context, and flushes on exit. No-op when
    `callbacks()` is empty. Built from the user's `_lookout_root_span` / `_lookout_end_span` code.
- `llm_clients/factory.create_tier_client`: merges `tracing.callbacks()` with any `callbacks` the caller passes.
- `TradingAgentsGraph`: drops its own Lookout block; `propagate` / `stream` wrap in `tracing.run("analyze")`
  and still pass the callbacks to the graph config so tool calls are traced. The rest of the user's
  edit there is kept.
- Entry points wrapped in `tracing.run(...)`: `rank.run`, `daily.morning`, `daily.evening`,
  `scan.run`, `research.ingest`. A deep analysis inside morning or rank nests under that routine's span.
- `tests/conftest.py`: an autouse fixture makes `tracing.callbacks` return `[]`.

## Acceptance
- With Lookout installed, a live read-only `morning` (scratch `results_dir`) shows one `morning` run
  with its News Watch and Holdings Review calls under it.
- Without Lookout (import fails), every routine runs as before.
- Unit tests: `create_tier_client` passes the tracing callbacks; `tracing.run` is a no-op without
  handlers; `ask_model` keeps its structured -> JSON -> None fallback.
- The full suite, ruff and the codegraph regenerate pass.

## Addendum (2026-11-26): data calls as tools (approach A')
- The routines' data calls show in Lookout as tool spans, through the same LangChain callback path the
  graph's tools use: `tracing.tool(name)` is a decorator that emits `on_tool_start` / `on_tool_end` /
  `on_tool_error` to `callbacks()` through `langchain_core.callbacks.CallbackManager`. No call site or
  test changes; the function's result is returned untouched.
- Input: the call's plain arguments (str, number, bool, None; anything else by its type name), output:
  `str(result)` cut to 2,000 characters.
- A tool span is sent only inside an open run; when the outer run ends, the handler's root is cleared, so
  a later call outside any run does not attach to a finished run.
- Tools: `rank._news`, `rank._index_bars`, `rank.market_views`, `rank._recall`, `rank._prior_calls`,
  `rank.broker_views`, `screen.run_screen`, `screen.listing_metrics`, `global_markets.snapshot`,
  `daily._commentary`, `daily.overnight_news`, `scan.quotes`.
- `scan` opens its run only with `review=True` (the only scan that calls a model); the UI's two-minute
  scans no longer make empty runs.
- Rejected: B (vendor-level spans, hundreds a screen, single-ticker traced twice); C (rank's inputs as
  LangChain tools called with `.invoke`: a second tool set, every call site and many tests changed).

## Left to the builder
- Whether `settle` and the Telegram bot get their own span names (they reach the routines above).
- `instrument.py` (untracked, the user's) is left alone.

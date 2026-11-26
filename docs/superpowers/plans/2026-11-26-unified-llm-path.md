# One path for every model call: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every routine (rank, morning, evening, scan, research, single-ticker analysis) creates, calls and traces its models the same way.

**Architecture:** A small `tradingagents/tracing.py` owns Lookout (callbacks + a root span per run). `create_tier_client` attaches those callbacks, so every model built anywhere is traced. Each routine's entry point opens `tracing.run(<name>)`. `ask_model`/`_text` move from `rank.py` into `agents/structured.py`.

**Tech Stack:** Python 3.13, LangChain callbacks, Lookout SDK (optional, `lookout.langchain.LookoutCallbackHandler`, `lookout._otel.get_tracer`), OpenTelemetry, pytest.

**Spec:** `docs/superpowers/specs/2026-11-26-unified-llm-path-design.md`

## Global Constraints
- Lookout is optional: an `ImportError` or any exception while configuring means `callbacks() == []`, one `logger.warning`, and the run goes on.
- No change to prompts, records, reports or routine results.
- Tests never send traces: an autouse conftest fixture sets `tracing.callbacks` to return `[]`.
- The user's uncommitted edits in `tradingagents/graph/trading_graph.py` and `tradingagents/llm_clients/*` are kept, except the Lookout block that moves to `tracing.py`. `instrument.py` is not touched.
- Commit only when the user asks (project rule); no commit steps below.
- Commands: `.venv/bin/python -m pytest -q`, `uvx ruff check tradingagents cli tests`, `.venv/bin/python scripts/codegraph.py`.

## Review Focus
- Lookout installed but its collector is down: the routine must finish; flush errors must not raise (Task 1: `run` swallows exceptions from span start/end/flush; test with a tracer whose `start_span` raises).
- A caller already passing `callbacks=` (TradingAgentsGraph, CLI stats handler): the tracing handler is added once, not twice (Task 2 test).
- Nested runs (a deep analysis inside morning; `dossier` inside rank): the inner `tracing.run` must not reset the handler's root to a new top-level run; it opens a child span instead (Task 1 test).
- A routine that raises: the span ends with error status and the exception propagates unchanged (Task 1 test).
- Models created before `tracing.run` (rank creates its models at L1282 before the run's work) still parent under the run because the handler reads its root context at call time (Task 4: open the span before creating the models anyway).

---

### Task 1: `tracing.py`

**Files:**
- Create: `tradingagents/tracing.py`
- Modify: `tests/conftest.py` (autouse fixture `_no_tracing`, next to `_no_vnstock_quant`)
- Test: `tests/test_tracing.py`

**Interfaces:**
- Produces: `callbacks() -> list` (cached; same handler list every call), `run(name: str)` context manager, `_tracer()` seam returning an OpenTelemetry tracer.

- [ ] **Step 1: Write the failing tests** (`@pytest.mark.unit`; they monkeypatch `tracing.callbacks` and `tracing._tracer`, the latter to `opentelemetry.trace.NoOpTracer()` or a fake)
  - `test_run_is_a_no_op_without_handlers`: `callbacks` → `[]`, `_tracer` raises if called; `with tracing.run("morning"): pass` succeeds.
  - `test_run_sets_the_root_context_on_each_handler`: fake handler records `set_root_context(ctx)`; after the `with`, called once.
  - `test_nested_run_keeps_the_outer_root`: inside `run("morning")`, `run("analyze")` does not call `set_root_context` again.
  - `test_run_survives_a_broken_tracer`: `_tracer().start_span` raises → body still runs, no exception.
  - `test_run_reraises_the_routine_error`: `ValueError` in the body propagates.
  - `test_callbacks_empty_when_lookout_missing`: `monkeypatch.setitem(sys.modules, "lookout", None)`, clear the cache, call the real `callbacks` → `[]`.
- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_tracing.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement** `tradingagents/tracing.py`: `callbacks` is `functools.cache`d, imports `lookout` lazily, calls `configure(auto_instrument=False)`, returns `[LookoutCallbackHandler()]`. `run` uses a module `ContextVar` depth to tell outer from nested; the outer run starts span `name` with attributes `lookout.agent=name`, `lookout.run=True`, `lookout.type="agent"` (the user's `_lookout_root_span` values), sets the handlers' root context, and on exit sets status OK/ERROR, ends the span and `force_flush`es the provider. Every Lookout/OTel call is wrapped so a failure only logs.
- [ ] **Step 4:** add `_no_tracing` to `tests/conftest.py` (`monkeypatch.setattr(tracing, "callbacks", lambda: [])`), rerun → PASS; then the full suite → PASS.

### Task 2: `create_tier_client` attaches the tracing callbacks

**Files:**
- Modify: `tradingagents/llm_clients/factory.py:148-162`
- Test: `tests/test_tracing.py`

**Interfaces:**
- Consumes: `tracing.callbacks()`.
- Produces: `create_tier_client(config, tier, **extra)` unchanged signature; the client's kwargs carry `callbacks = caller's + tracing's` (no duplicates), or no `callbacks` key when both are empty.

- [ ] **Step 1: Failing tests**
  - `test_tier_client_carries_the_tracing_callbacks`: `tracing.callbacks` → `[h]`; monkeypatch `factory.create_llm_client` to capture kwargs; `create_tier_client(cfg, "quick")` → `kwargs["callbacks"] == [h]`.
  - `test_tier_client_merges_without_duplicates`: caller passes `callbacks=[s, h]` → `[s, h]`.
  - `test_tier_client_without_callbacks`: both empty → no `callbacks` key.
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** implement the merge in `create_tier_client` (lazy import of `tradingagents.tracing` to avoid an import cycle).
- [ ] **Step 4:** run → PASS.

### Task 3: one call-helper module

**Files:**
- Modify: `tradingagents/agents/structured.py` (add `ask_model`, `ask_text`), `tradingagents/rank.py:200-217` (remove both, import from structured; rename call sites `_text(` → `ask_text(` at L346, 355, 650, 658, 670, 685, 948), `tradingagents/daily.py:570,672`, `tradingagents/research.py:120`
- Test: `tests/test_rank.py:103-104` → move to `tests/test_structured.py` (or keep in place, importing from structured)

**Interfaces:**
- Produces: `ask_model(llm, prompt: str, schema: type[BaseModel], name: str) -> BaseModel | None` (body moved verbatim: structured → JSON read back → None), `ask_text(llm, prompt: str) -> str`.

- [ ] **Step 1:** point the two existing assertions at `structured.ask_model`, add `test_ask_text_returns_a_string_for_list_content` (fake reply content `["a"]` → `"['a']"`, as `_text` does today). Run → FAIL.
- [ ] **Step 2:** move the code; `daily` and `research` import `ask_model` from `agents.structured`. Grep `rank\.ask_model\|rank\._text` in `tradingagents tests cli` → nothing.
- [ ] **Step 3:** `pytest tests/test_rank.py tests/test_daily.py tests/test_research*.py -q` → PASS.

### Task 4: a root span for every routine

**Files:**
- Modify: `tradingagents/rank.py:1269` (`run`), `tradingagents/daily.py:329` (`evening`), `:679` (`morning`), `tradingagents/scan.py:247` (`run`), `tradingagents/research.py:214` (`ingest`), `tradingagents/graph/trading_graph.py` (remove `_lookout`, `_handler`, `_lookout_root_span`, `_lookout_end_span` and their calls; `propagate` and `stream` run inside `tracing.run("analyze")`; keep passing `self.callbacks + tracing.callbacks()` into the graph's invoke/stream config so tool calls are traced)
- Test: `tests/test_tracing.py`

**Interfaces:**
- Consumes: `tracing.run(name)`, `tracing.callbacks()`.
- Span names: `rank`, `morning`, `evening`, `scan`, `research`, `analyze`.

- [ ] **Step 1: Failing test** `test_routines_open_their_run`: monkeypatch `tracing.run` with a recorder; call `daily.morning` and `daily.evening` with the fakes `tests/test_daily.py` already uses (no network, `news=False`, `holdings=False`) → recorder saw `"morning"` and `"evening"`. Reuse an existing fake-driven call for `scan.run` → `"scan"`.
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** wrap each entry point's body in `with tracing.run("<name>"):` (the smallest diff: rename the existing body to `_<name>` only where the body is long and an indent would churn the diff; otherwise indent). In `rank.run`, open the span before the models are created.
- [ ] **Step 4:** `pytest -q` → PASS; `grep -n lookout tradingagents/graph/trading_graph.py` → nothing.

### Task 6: data calls as tool spans (addendum A')

**Files:** `tradingagents/tracing.py`, `tradingagents/rank.py`, `tradingagents/screen.py`, `tradingagents/global_markets.py`, `tradingagents/daily.py`, `tradingagents/scan.py`; Test: `tests/test_tracing.py`
**Produces:** `tracing.tool(name: str)` decorator; `scan.run(*args, review: bool = False, **kwargs)` thin wrapper over `scan._scan`.

- [ ] Failing tests: `test_tool_reports_start_and_end_inside_a_run` (fake handler records `on_tool_start` name `"news"`, input holding `'HDB'`, `on_tool_end` output), `test_tool_is_silent_outside_a_run`, `test_tool_reports_the_error_and_reraises`, `test_tool_output_is_cut_to_2000`, `test_the_root_is_cleared_after_the_run`, `test_scan_opens_a_run_only_with_review`, `test_routines_data_calls_are_tools` (each listed function has `__wrapped__`).
- [ ] Implement; full suite green (minus the known vnnews test); ruff clean on touched files.

### Task 5: verify and document

- [ ] `.venv/bin/python -m pytest -q` → all pass (report the counts).
- [ ] `uvx ruff check tradingagents cli tests` → only the known upstream warnings.
- [ ] `.venv/bin/python scripts/codegraph.py`, then `--check` → up to date.
- [ ] `HUONG_DAN.md`: one short section "Theo dõi bằng Lookout": every routine shows as its own run when `lookout` is installed; without it nothing changes.
- [ ] Live, read-only: `.venv/bin/tradingagents morning` against a scratch `results_dir`; in Lookout, one `morning` run with its News Watch / Holdings Review calls under it. If the Lookout collector is not running, record that as unverified.
- [ ] Review the diff: only the files above; the user's other edits intact.

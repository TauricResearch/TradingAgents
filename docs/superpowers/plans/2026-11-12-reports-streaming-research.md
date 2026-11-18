# Project F: Reports, Streaming Log, Research Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the user run morning/evening/research from the web UI with live log output, read generated reports in-browser, and always use the TCBS portfolio.

**Architecture:** Upgrade `CommandRunner` to capture stdout/stderr into a log buffer and accept a `portfolio` and `ticker` parameter. Add a report-listing API backed by `final_reports_dir`. Add a `marked` markdown renderer on the frontend. All commands pass `portfolio="tcbs"` by default from the UI.

**Tech Stack:** Python (FastAPI backend), React + TypeScript frontend, `marked` (CDN) for markdown rendering.

**Spec:** `docs/superpowers/specs/2026-11-12-reports-streaming-research-design.md`

## Global Constraints

- Do not modify `tradingagents/llm_clients/`, `tradingagents/services.py`, `tests/test_services.py`, or `cli/main.py` services/up/down/status parts.
- Tests never reach the network; fakes are passed as parameters.
- One command at a time (existing `CommandRunner` invariant).
- Log buffer capped at 500 lines.
- Portfolio is always `"tcbs"` from the UI — no selector.
- Reports are read-only markdown files under `config["final_reports_dir"]`.

## Review Focus

1. **`final_reports_dir` missing or empty**: `GET /api/reports` should return `[]`, not error. → Task 3 test `test_reports_empty_dir`.
2. **Report filename with path traversal** (`../../etc/passwd`): `GET /api/reports/{filename}` must reject filenames containing `/` or `..`. → Task 3 test `test_report_path_traversal`.
3. **Log poll while idle** (`GET /api/run/log?since=0` with no command running): should return `{"lines": [], "total": 0}`. → Task 1 test `test_log_when_idle`.
4. **Research with blank ticker**: `POST /api/run/research` with `{"ticker": ""}` should return 400. → Task 4 test `test_research_blank_ticker`.
5. **TCBS not signed in when running morning**: the command fails with an exception; the runner should capture it as `status: "error"` with the message. Already handled by existing `_run` try/except, but verify log buffer gets the traceback. → Task 1 test `test_command_error_in_log`.

---

### Task 1: Streaming log + portfolio in CommandRunner

**Files:**
- Modify: `tradingagents/ui/runner.py`
- Modify: `tests/test_ui_runner.py`

**Interfaces:**
- Consumes: `daily.morning(config, basket, book)`, `daily.evening(config, basket, book)`, `collect.run(config, symbols)`, `tcbs.portfolio()` — existing signatures.
- Produces:
  - `CommandRunner.__init__(self, portfolio: str = "tcbs")` — stores portfolio.
  - `CommandRunner.start(self, command: str, config: dict, basket: str, ticker: str | None = None) -> dict` — starts command; `ticker` is for research only.
  - `CommandRunner.log(self, since: int = 0) -> dict` — returns `{"lines": [str, ...], "total": int}` from line `since`.
  - `CommandRunner._log_lines: collections.deque` — capped at `MAX_LOG_LINES = 500`.
  - `COMMANDS = {"morning", "evening", "collect", "research"}`.

- [ ] **Step 1: Write failing tests for log capture and portfolio**

```python
def test_morning_captures_log(monkeypatch):
    """morning() output appears in runner.log()."""
    def fake_morning(config, basket, book):
        print("loading world markets")
        print("done")
    monkeypatch.setattr("tradingagents.daily.morning", fake_morning)
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: "fake-book")
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {}, "VN30")
    _wait(r)
    log = r.log()
    assert log["total"] >= 2
    assert any("loading world markets" in l for l in log["lines"])

def test_log_when_idle():
    r = CommandRunner()
    assert r.log() == {"lines": [], "total": 0}

def test_command_error_in_log(monkeypatch):
    def exploding(*a, **kw):
        print("starting")
        raise RuntimeError("boom")
    monkeypatch.setattr("tradingagents.daily.morning", exploding)
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: "fake-book")
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {}, "VN30")
    _wait(r)
    assert r.status()["status"] == "error"
    assert r.log()["total"] >= 1

def test_log_since():
    r = CommandRunner()
    r._log_lines.extend(["a", "b", "c"])
    result = r.log(since=1)
    assert result == {"lines": ["b", "c"], "total": 3}

def test_log_buffer_capped():
    r = CommandRunner()
    for i in range(600):
        r._log_lines.append(f"line {i}")
    assert len(r._log_lines) == 500
    assert r._log_lines[0] == "line 100"
```

- [ ] **Step 2: Run tests — expect FAIL** (signature mismatch, `log` not defined)

Run: `.venv/bin/python -m pytest tests/test_ui_runner.py -v`

- [ ] **Step 3: Implement log capture and portfolio in `runner.py`**

- Add `MAX_LOG_LINES = 500`.
- `__init__` takes `portfolio: str = "tcbs"`, stores it, creates `self._log_lines = collections.deque(maxlen=MAX_LOG_LINES)`.
- `start()` clears `_log_lines`, accepts `ticker` param (stored for research).
- `log(since=0)` returns `{"lines": list(self._log_lines)[since:], "total": len(self._log_lines)}`.
- `_run()` wraps the command in `contextlib.redirect_stdout(self._writer)` and `redirect_stderr(self._writer)` where `_writer` is a small class whose `write(s)` splits on `\n` and appends each line to `_log_lines`, and whose `flush()` is a no-op.
- For morning/evening: `book = tcbs.portfolio()` when `self._portfolio == "tcbs"`, then `daily.morning(config, basket, book)` / `daily.evening(config, basket, book)`.
- For research: call `run_analysis(checkpoint=None, portfolio=book, flags={"ticker": ticker, "date": None, "analysts": None, "save": True, "show": False, "html": False, "pdf": False})` from `cli.run`.
- Add `"research"` to `COMMANDS`.

- [ ] **Step 4: Run tests — expect PASS**

Run: `.venv/bin/python -m pytest tests/test_ui_runner.py -v`

- [ ] **Step 5: Add log route to `app.py`**

In `create_app`, add:
- `GET /api/run/log` with query param `since: int = 0` → calls `runner.log(since)`.
- `POST /api/run/research` reads JSON body `{"ticker": "TCB.VN"}` → calls `runner.start("research", config, basket, ticker=body["ticker"])`. Returns 400 for blank ticker.

- [ ] **Step 6: Add route tests in `tests/test_ui_app.py`**

```python
def test_run_log_when_idle(client):
    r = client.get("/api/run/log")
    assert r.json() == {"lines": [], "total": 0}

def test_run_log_with_since(run_client):
    # after running a command, log has lines
    r = run_client.get("/api/run/log?since=0")
    assert r.json()["total"] >= 0

def test_research_route(run_client):
    r = run_client.post("/api/run/research", json={"ticker": "TCB.VN"})
    assert r.status_code == 200

def test_research_blank_ticker(run_client):
    r = run_client.post("/api/run/research", json={"ticker": ""})
    assert r.status_code == 400
```

- [ ] **Step 7: Run all backend tests**

Run: `.venv/bin/python -m pytest tests/test_ui_runner.py tests/test_ui_app.py -v`
Expected: all pass.

- [ ] **Step 8: Update `cli/main.py` `ui` command** to pass `portfolio="tcbs"` to `CommandRunner`:

Change `runner = CommandRunner()` → `runner = CommandRunner(portfolio="tcbs")`.

- [ ] **Step 9: Commit**

---

### Task 2: Frontend streaming log panel

**Files:**
- Modify: `ui/src/api.ts`
- Modify: `ui/src/Status.tsx`
- Modify: `ui/src/Status.test.tsx`
- Modify: `ui/src/styles.css`

**Interfaces:**
- Consumes: `GET /api/run/log?since=N` → `{lines: string[], total: number}` from Task 1.
- Consumes: `POST /api/run/research` body `{ticker: string}` from Task 1.
- Produces:
  - `getRunLog(since: number): Promise<{lines: string[], total: number}>` in `api.ts`.
  - `postResearch(ticker: string): Promise<RunStatus>` in `api.ts`.
  - Log panel component inside `Status.tsx` (monospace, auto-scroll, polls every 1s while running).
  - Research input (text field + button with confirm) inside the run panel.

- [ ] **Step 1: Add TS types and fetch functions in `api.ts`**

```typescript
export type RunLog = { lines: string[]; total: number };
export function getRunLog(since = 0): Promise<RunLog> {
  return getJSON(`/api/run/log?since=${since}`);
}
export function postResearch(ticker: string): Promise<RunStatus> {
  return fetch("/api/run/research", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ ticker }),
  }).then(r => { if (!r.ok) throw new Error(`research: ${r.status}`); return r.json(); });
}
```

- [ ] **Step 2: Add log panel and research input to `Status.tsx`**

- `StatusView` gets new props: `log?: RunLog`, `onResearch?: (ticker: string) => void`.
- Log panel: `<div className="run-log">` with `<pre>` showing `log.lines.join("\n")`, auto-scroll to bottom via `useEffect` + `ref.scrollTop = ref.scrollHeight`.
- Research input: text field (placeholder "Mã, VD: TCB.VN") + button "Research" with `window.confirm`.
- In `Status` default export: state `logLines` + `logTotal`, poll `getRunLog(logTotal)` every 1s while running, append new lines.
- Research button calls `postResearch(ticker)` then sets run state to running.

- [ ] **Step 3: Add styles in `styles.css`**

```css
.run-log { max-height: 300px; overflow-y: auto; background: var(--bg); border: 1px solid var(--line); border-radius: 6px; padding: 8px; margin-top: 8px; }
.run-log pre { margin: 0; font-size: 12px; white-space: pre-wrap; word-break: break-all; }
.research-input { display: flex; gap: 8px; margin-top: 8px; }
.research-input input { flex: 1; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); color: var(--text); font-size: 13px; }
```

- [ ] **Step 4: Write frontend tests in `Status.test.tsx`**

```typescript
test("log panel shows lines when running", () => {
  const log = { lines: ["loading world", "processing TCB"], total: 2 };
  render(<StatusView data={status} run={{...running, status: "running"}} log={log} />);
  expect(screen.getByText(/loading world/)).toBeInTheDocument();
});

test("research input and button exist", () => {
  render(<StatusView data={status} onResearch={() => {}} />);
  expect(screen.getByPlaceholderText(/VD: TCB.VN/)).toBeInTheDocument();
  expect(screen.getByText("Research")).toBeInTheDocument();
});

test("research button calls onResearch with ticker value", async () => {
  const fn = vi.fn();
  // mock window.confirm
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<StatusView data={status} onResearch={fn} />);
  await userEvent.type(screen.getByPlaceholderText(/VD: TCB.VN/), "FPT.VN");
  await userEvent.click(screen.getByText("Research"));
  expect(fn).toHaveBeenCalledWith("FPT.VN");
});
```

- [ ] **Step 5: Run frontend tests**

Run: `cd ui && npx vitest run`
Expected: all pass.

- [ ] **Step 6: Build**

Run: `cd ui && npm run build`

- [ ] **Step 7: Commit**

---

### Task 3: Report viewer (backend + frontend)

**Files:**
- Create: `tradingagents/ui/reports.py`
- Create: `tests/test_ui_reports.py`
- Modify: `tradingagents/ui/app.py`
- Modify: `tests/test_ui_app.py`
- Create: `ui/src/Reports.tsx`
- Create: `ui/src/Reports.test.tsx`
- Modify: `ui/src/App.tsx`
- Modify: `ui/src/App.test.tsx`
- Modify: `ui/src/api.ts`
- Modify: `ui/src/styles.css`

**Interfaces:**
- Consumes: `config["final_reports_dir"]` path — where markdown files live.
- Produces:
  - `reports.list_reports(config) -> list[dict]` — `[{filename, type, date, ticker, basket}, ...]` sorted newest first.
  - `reports.read_report(config, filename) -> str` — markdown content; raises `ValueError` on path traversal.
  - `reports.report_type(filename: str) -> str` — `"morning"`, `"evening"`, `"ranking"`, or `"research"`.
  - `GET /api/reports` → `list[dict]`
  - `GET /api/reports/{filename}` → `{"content": "...markdown..."}`; 400 on traversal, 404 on missing.
  - React component `Reports` at route `#/reports`, nav tab "Báo cáo".

- [ ] **Step 1: Write tests for `reports.py` in `tests/test_ui_reports.py`**

```python
def test_list_reports_newest_first(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "DAILY-VN30-morning_2026-11-10_08-00-00.md").write_text("# morning")
    (d / "TCB.VN_2026-11-11_14-00-00.md").write_text("# research")
    config = {"final_reports_dir": str(d)}
    result = reports.list_reports(config)
    assert len(result) == 2
    assert result[0]["filename"] == "TCB.VN_2026-11-11_14-00-00.md"  # newer
    assert result[0]["type"] == "research"
    assert result[0]["ticker"] == "TCB.VN"
    assert result[1]["type"] == "morning"

def test_report_type():
    assert reports.report_type("DAILY-VN30-morning_2026-11-10_08-00-00.md") == "morning"
    assert reports.report_type("DAILY-VN30-evening_2026-11-10_16-00-00.md") == "evening"
    assert reports.report_type("VN30_2026-11-03_00-02-56.md") == "ranking"
    assert reports.report_type("TCB.VN_2026-11-11_14-00-00.md") == "research"
    assert reports.report_type("random.md") == "other"

def test_read_report(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    (d / "test.md").write_text("# Hello")
    config = {"final_reports_dir": str(d)}
    assert reports.read_report(config, "test.md") == "# Hello"

def test_report_path_traversal(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    config = {"final_reports_dir": str(d)}
    with pytest.raises(ValueError):
        reports.read_report(config, "../etc/passwd")
    with pytest.raises(ValueError):
        reports.read_report(config, "sub/file.md")

def test_reports_empty_dir(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    config = {"final_reports_dir": str(d)}
    assert reports.list_reports(config) == []

def test_reports_missing_dir():
    config = {"final_reports_dir": "/nonexistent"}
    assert reports.list_reports(config) == []
```

- [ ] **Step 2: Run tests — expect FAIL**

Run: `.venv/bin/python -m pytest tests/test_ui_reports.py -v`

- [ ] **Step 3: Implement `reports.py`**

- `report_type(filename)`: parse from naming convention (`DAILY-*-morning*` → morning, `DAILY-*-evening*` → evening, matches `VN30_*` → ranking, has `.VN_` or other ticker pattern → research, else → other).
- `list_reports(config)`: glob `*.md` in `final_reports_dir`, extract date from filename (`_YYYY-MM-DD_`), sort descending by date then filename. Return list of dicts.
- `read_report(config, filename)`: reject if `"/" in filename or ".." in filename`, then read `final_reports_dir / filename`. Raise `ValueError` on traversal, `FileNotFoundError` on missing.

- [ ] **Step 4: Run tests — expect PASS**

Run: `.venv/bin/python -m pytest tests/test_ui_reports.py -v`

- [ ] **Step 5: Add routes to `app.py`**

```python
@app.get("/api/reports")
def report_list():
    from tradingagents.ui import reports as rpt
    return rpt.list_reports(config)

@app.get("/api/reports/{filename}")
def report_read(filename: str):
    from tradingagents.ui import reports as rpt
    try:
        return {"content": rpt.read_report(config, filename)}
    except ValueError:
        raise HTTPException(400, "invalid filename")
    except FileNotFoundError:
        raise HTTPException(404, "report not found")
```

- [ ] **Step 6: Add route tests in `test_ui_app.py`**

```python
def test_reports_list(client_with_reports):
    r = client_with_reports.get("/api/reports")
    assert r.status_code == 200
    assert isinstance(r.json(), list)

def test_report_read(client_with_reports):
    r = client_with_reports.get("/api/reports/test-morning.md")
    assert r.status_code == 200
    assert "content" in r.json()

def test_report_traversal(client):
    r = client.get("/api/reports/..%2Fetc%2Fpasswd")
    assert r.status_code == 400

def test_report_not_found(client):
    r = client.get("/api/reports/nonexistent.md")
    assert r.status_code == 404
```

- [ ] **Step 7: Run backend tests**

Run: `.venv/bin/python -m pytest tests/test_ui_reports.py tests/test_ui_app.py -v`

- [ ] **Step 8: Add frontend `Reports.tsx`**

- `api.ts`: add `getReports(): Promise<Report[]>` and `getReportContent(filename: string): Promise<{content: string}>`.
  Type `Report = {filename: string, type: string, date: string, ticker: string | null, basket: string | null}`.
- `Reports.tsx`:
  - Left panel: list of reports, each shows type badge + date + ticker/basket. Click selects.
  - Right panel: markdown rendered to HTML. Load `marked` from CDN (`https://cdn.jsdelivr.net/npm/marked/marked.min.js`) or bundle it as an npm dep.
  - Filter chips at top: All / Morning / Evening / Ranking / Research.
  - Decision for builder: add `marked` as npm dependency (`npm install marked`) — simpler than CDN, and it's small.
- `App.tsx`: add route `#/reports`, nav tab "Báo cáo" (before Backtest).

- [ ] **Step 9: Write frontend tests in `Reports.test.tsx`**

```typescript
test("report list renders items", () => {
  const reports = [
    { filename: "DAILY-VN30-morning_2026-11-12_07-00-35.md", type: "morning", date: "2026-11-12", ticker: null, basket: "VN30" },
    { filename: "TCB.VN_2026-11-11_14-00-00.md", type: "research", date: "2026-11-11", ticker: "TCB.VN", basket: null },
  ];
  render(<ReportsView reports={reports} selected={null} content={null} onSelect={() => {}} onFilter={() => {}} filter="all" />);
  expect(screen.getByText(/morning/i)).toBeInTheDocument();
  expect(screen.getByText(/TCB.VN/)).toBeInTheDocument();
});

test("selected report shows rendered content", () => {
  render(<ReportsView reports={[]} selected="test.md" content="# Hello\n\nWorld" onSelect={() => {}} onFilter={() => {}} filter="all" />);
  expect(screen.getByText("Hello")).toBeInTheDocument();
});

test("filter chips filter the list", () => {
  const fn = vi.fn();
  render(<ReportsView reports={[]} selected={null} content={null} onSelect={() => {}} onFilter={fn} filter="all" />);
  fireEvent.click(screen.getByText("Morning"));
  expect(fn).toHaveBeenCalledWith("morning");
});
```

- [ ] **Step 10: Run frontend tests + build**

Run: `cd ui && npx vitest run && npm run build`
Expected: all pass.

- [ ] **Step 11: Update HUONG_DAN.md**

Add under mục 3m: "**Báo cáo**: bấm **Báo cáo** để xem danh sách report đã tạo. Lọc theo loại (morning/evening/ranking/research). Bấm vào report để đọc nội dung."

- [ ] **Step 12: Commit**

---

### Task 4: Integration — wire research, docs, codegraph

**Files:**
- Modify: `ui/src/Status.tsx` (link to report after research completes)
- Modify: `tradingagents/ui/runner.py` (after research done, include report filename in status)
- Modify: `tests/test_ui_runner.py`
- Modify: `docs/superpowers/HANDOFF.md`
- Regenerate: `docs/codegraph/MODULES.md`, `docs/codegraph/SYMBOLS.md`

**Interfaces:**
- Consumes: `CommandRunner.status()` from Task 1, `reports.list_reports()` from Task 3, frontend from Task 2+3.
- Produces:
  - `CommandRunner.status()` gains `"report": filename | null` — the latest report written during the run.
  - Status frontend: when done + report exists, show link "Xem báo cáo" that navigates to `#/reports?file={filename}`.

- [ ] **Step 1: Add `report` field to runner status**

In `runner.py`, after a successful run, scan `final_reports_dir` for the newest file modified after `started_at`. Store in `self._report`.

Test:
```python
def test_runner_reports_new_file(monkeypatch, tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    def fake_morning(config, basket, book):
        (d / "DAILY-VN30-morning_2026-11-12_09-00-00.md").write_text("# test")
    monkeypatch.setattr("tradingagents.daily.morning", fake_morning)
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.portfolio", lambda: None)
    r = CommandRunner(portfolio="tcbs")
    r.start("morning", {"final_reports_dir": str(d)}, "VN30")
    _wait(r)
    assert r.status()["report"] == "DAILY-VN30-morning_2026-11-12_09-00-00.md"
```

- [ ] **Step 2: Run test — expect FAIL**

- [ ] **Step 3: Implement**

In `_run()`, record `start_time = time.time()` before the command. After success, find the newest `.md` in `config.get("final_reports_dir", "")` modified after `start_time`.

- [ ] **Step 4: Run test — expect PASS**

- [ ] **Step 5: Frontend — show report link when done**

In `Status.tsx`, when `run.status === "done" && run.report`, show a link:
`<a href={"#/reports?file=" + run.report}>Xem báo cáo</a>`.

In `Reports` default export, read `file` from URL search params and auto-select it on mount.

- [ ] **Step 6: Run full test suites**

Run: `.venv/bin/python -m pytest -q` and `cd ui && npx vitest run && npm run build`

- [ ] **Step 7: Update `HUONG_DAN.md`**

Update the "Chạy lệnh" bullet to mention streaming log and research.

- [ ] **Step 8: Regenerate codegraph**

Run: `.venv/bin/python scripts/codegraph.py`

- [ ] **Step 9: Update `docs/superpowers/HANDOFF.md`**

Add "Dự án F" section with what was built and what remains open.

- [ ] **Step 10: Commit**

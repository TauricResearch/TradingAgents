# Run Buttons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Morning / Evening / Collect buttons to the Status screen so the user can run them from the browser with confirmation for model-calling commands.

**Architecture:** A `CommandRunner` class in `tradingagents/ui/runner.py` runs one command at a time in a background thread. FastAPI routes in `app.py` expose `POST /api/run/{command}` and `GET /api/run`. The Status screen adds a panel with three buttons; morning/evening show a confirm dialog before firing.

**Tech Stack:** Python (existing `daily.morning`, `daily.evening`, `collect.run`), FastAPI, React 19

**Spec:** `docs/superpowers/specs/2026-11-12-run-buttons-design.md`

## Global Constraints

- Code in English, labels in Vietnamese.
- Do not touch `services.py`, `tests/test_services.py`, or the `up`/`down`/`status` parts of `cli/main.py`.
- Tests never reach the network; mock `daily.morning`, `daily.evening`, `collect.run`.
- Only accept the three fixed commands: `morning`, `evening`, `collect`. No eval, no subprocess.

## Review Focus

1. **An unknown command** (e.g. `POST /api/run/rank`) should return 400, not crash or run anything. Task 1 test: `test_run_invalid_command`.
2. **A second command while one is running** should return 409 and not start. Task 1 test: `test_run_conflict`.
3. **A command that raises an exception** should be caught and reported as error status, not crash the server. Task 1 test: `test_run_command_error`.
4. **Morning/evening with no TCBS token or no ranking** — the command itself handles degradation per CLAUDE.md ("External calls degrade, they don't abort"); the runner just catches any exception. Task 1 test: `test_run_command_error`.
5. **Concurrent GET /api/run while a command is running** should see `"running"` status. Task 2 test: `test_run_status_while_running`.

---

### Task 1: CommandRunner backend

**Files:**
- Create: `tradingagents/ui/runner.py`
- Create: `tests/test_ui_runner.py`

**Interfaces:**
- Consumes: `daily.morning(config, basket)`, `daily.evening(config, basket)`, `collect.run(config, symbols)` (symbols from `tcbs.list_symbols(basket)` + `rank.held_codes(book)`)
- Produces: `CommandRunner` with `.start(command: str, config: dict, basket: str) -> dict`, `.status() -> dict`, `.COMMANDS: set[str]`

- [ ] **Step 1: Write failing tests in `tests/test_ui_runner.py`**

```python
import time
import threading
import pytest

def test_run_morning(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner
    called = {}
    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket: called.update(config=config, basket=basket))
    runner = CommandRunner()
    config = {"results_dir": str(tmp_path)}
    result = runner.start("morning", config, "VN30")
    assert result["status"] == "started"
    _wait(runner)
    s = runner.status()
    assert s["status"] == "done" and s["command"] == "morning"
    assert called["basket"] == "VN30"

def test_run_collect(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.list_symbols", lambda basket: [{"symbol": "HDB"}])
    monkeypatch.setattr("tradingagents.rank.held_codes", lambda book: [])
    monkeypatch.setattr("tradingagents.collect.run", lambda config, symbols, **kw: None)
    runner = CommandRunner()
    runner.start("collect", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    assert runner.status()["status"] == "done"

def test_run_invalid_command(tmp_path):
    from tradingagents.ui.runner import CommandRunner
    runner = CommandRunner()
    with pytest.raises(ValueError, match="unknown"):
        runner.start("rank", {"results_dir": str(tmp_path)}, "VN30")

def test_run_conflict(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner
    gate = threading.Event()
    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket: gate.wait(5))
    runner = CommandRunner()
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    with pytest.raises(RuntimeError, match="already running"):
        runner.start("evening", {"results_dir": str(tmp_path)}, "VN30")
    gate.set()
    _wait(runner)

def test_run_command_error(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner
    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket: (_ for _ in ()).throw(RuntimeError("boom")))
    runner = CommandRunner()
    runner.start("morning", {"results_dir": str(tmp_path)}, "VN30")
    _wait(runner)
    s = runner.status()
    assert s["status"] == "error" and "boom" in s["error"]

def _wait(runner, timeout=10.0):
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if runner.status()["status"] in ("done", "error"):
            return
        time.sleep(0.05)
    raise TimeoutError("runner still running")
```

- [ ] **Step 2: Run tests — expect FAIL**

Run: `.venv/bin/python -m pytest tests/test_ui_runner.py -v`
Expected: FAIL — `runner` module does not exist

- [ ] **Step 3: Implement `CommandRunner` in `tradingagents/ui/runner.py`**

- `COMMANDS = {"morning", "evening", "collect"}`
- `start(command, config, basket)`: validate command ∈ COMMANDS (raise `ValueError`), check not already running (raise `RuntimeError`), record `command` + `started_at`, launch `_run` in a daemon thread, return `{"status": "started", "command": command}`.
- `_run`: call the appropriate function (`daily.morning`, `daily.evening`, or `collect.run`). For collect: get symbols from `tcbs.list_symbols(basket)` + `rank.held_codes(None)`. Catch all exceptions → set error. On success → set done + `finished_at`.
- `status()`: return `{"status", "command", "started_at", "finished_at", "error"}`.
- Thread-safe with a `threading.Lock`.

- [ ] **Step 4: Run tests — expect PASS**

Run: `.venv/bin/python -m pytest tests/test_ui_runner.py -v`
Expected: 5/5 PASS

- [ ] **Step 5: Lint**

Run: `uvx ruff check tradingagents/ui/runner.py`

---

### Task 2: API routes and frontend

**Files:**
- Modify: `tradingagents/ui/app.py` (add routes, accept `runner` parameter)
- Modify: `tests/test_ui_app.py` (add route tests)
- Modify: `ui/src/api.ts` (add types and fetch)
- Modify: `ui/src/Status.tsx` (add run panel)
- Create: `ui/src/Status.test.tsx` (test the run buttons)
- Modify: `ui/src/styles.css` (run panel styles)
- Modify: `HUONG_DAN.md`

**Interfaces:**
- Consumes: `CommandRunner` from Task 1 (`.start()`, `.status()`, `.COMMANDS`)
- Produces: `POST /api/run/{command}`, `GET /api/run`, `RunStatus` TS type, run panel in Status screen

- [ ] **Step 1: Add backend routes to `app.py`**

In `create_app`, add `runner=None` parameter. Routes:
- `GET /api/run`: return `runner.status()` if runner else `{"status": "idle"}`.
- `POST /api/run/{command}`: if no runner, 503. Try `runner.start(command, config, basket)` — catch `ValueError` → 400, `RuntimeError` → 409.

- [ ] **Step 2: Write backend route tests in `tests/test_ui_app.py`**

```python
@pytest.fixture
def run_client(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner
    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket: None)
    monkeypatch.setattr("tradingagents.daily.evening", lambda config, basket: None)
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.list_symbols", lambda basket: [])
    monkeypatch.setattr("tradingagents.rank.held_codes", lambda book: [])
    monkeypatch.setattr("tradingagents.collect.run", lambda config, symbols, **kw: None)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    runner = CommandRunner()
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no", runner=runner)
    return TestClient(app, base_url="http://127.0.0.1")

def test_run_idle(run_client):
    assert run_client.get("/api/run").json()["status"] == "idle"

def test_run_morning_and_done(run_client):
    r = run_client.post("/api/run/morning")
    assert r.status_code == 200
    assert r.json()["status"] == "started"
    import time; time.sleep(0.2)
    assert run_client.get("/api/run").json()["status"] == "done"

def test_run_invalid(run_client):
    assert run_client.post("/api/run/rank").status_code == 400

def test_run_without_runner(client):
    assert client.get("/api/run").json()["status"] == "idle"
    assert client.post("/api/run/morning").status_code == 503

def test_run_status_while_running(tmp_path, monkeypatch):
    # Uses a gate to hold the command running
    ...
```

- [ ] **Step 3: Run backend tests**

Run: `.venv/bin/python -m pytest tests/test_ui_app.py -v`

- [ ] **Step 4: Add TS types and fetch to `api.ts`**

```typescript
export type RunStatus = {
  status: "idle" | "started" | "running" | "done" | "error";
  command: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
};
export function getRun(): Promise<RunStatus> { return getJSON("/api/run"); }
export function postRun(command: string): Promise<RunStatus> {
  return fetch(`/api/run/${command}`, { method: "POST" }).then(r => {
    if (!r.ok) throw new Error(`run/${command}: ${r.status}`);
    return r.json();
  });
}
```

- [ ] **Step 5: Write frontend tests in `ui/src/Status.test.tsx`**

```tsx
test("run panel shows three buttons", () => {
  render(<StatusView data={statusData} run={idle} onRun={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Morning/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Evening/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Collect/ })).toBeInTheDocument();
});

test("morning button calls onRun with confirm", async () => {
  const onRun = vi.fn();
  window.confirm = vi.fn(() => true);
  render(<StatusView data={statusData} run={idle} onRun={onRun} />);
  await userEvent.click(screen.getByRole("button", { name: /Morning/ }));
  expect(window.confirm).toHaveBeenCalled();
  expect(onRun).toHaveBeenCalledWith("morning");
});

test("collect button calls onRun without confirm", async () => {
  const onRun = vi.fn();
  window.confirm = vi.fn(() => true);
  render(<StatusView data={statusData} run={idle} onRun={onRun} />);
  await userEvent.click(screen.getByRole("button", { name: /Collect/ }));
  expect(window.confirm).not.toHaveBeenCalled();
  expect(onRun).toHaveBeenCalledWith("collect");
});

test("buttons are disabled while running", () => {
  const running: RunStatus = { status: "running", command: "morning", started_at: "12:00", finished_at: null, error: null };
  render(<StatusView data={statusData} run={running} onRun={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Morning/ })).toBeDisabled();
});
```

- [ ] **Step 6: Implement run panel in `Status.tsx`**

Add `run: RunStatus` and `onRun: (cmd: string) => void` props to `StatusView`. Add a panel below the existing ones with three buttons. Morning/evening use `window.confirm("Lệnh này gọi model, tốn tiền. Chạy?")`. All buttons disabled when `run.status === "running"`. Show running indicator, done timestamp, or error.

`Status` (default export): fetch `getRun()` on mount, poll every 2s while running, pass to `StatusView`.

- [ ] **Step 7: Add styles to `styles.css`**

`.run-panel`, `.run-buttons`, `.run-status`.

- [ ] **Step 8: Run frontend tests**

Run: `cd ui && npx vitest run`

- [ ] **Step 9: Build**

Run: `cd ui && npm run build`

- [ ] **Step 10: Update `HUONG_DAN.md`**

Add under mục 3m, after the "Backtest" bullet:
```
- **Chạy lệnh**: trên trang Trạng thái, bấm Morning / Evening / Collect.
  Morning và evening gọi model (tốn tiền) nên cần xác nhận trước. Chỉ chạy
  được một lệnh tại một thời điểm; khi xong hiện giờ hoàn tất hoặc lỗi.
```

- [ ] **Step 11: Run full test suites**

Run: `.venv/bin/python -m pytest -q` and `cd ui && npx vitest run`

- [ ] **Step 12: Regenerate code graph**

Run: `.venv/bin/python scripts/codegraph.py`

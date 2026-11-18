# UX Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Consolidate the web UI from 6 tabs into 3 workflow-based screens (Dashboard, Điều khiển, Backtest), add TCBS OTP login on the UI, and a persistent status bar.

**Architecture:** The frontend replaces 4 existing components (Overview, Account, Alerts, Status, Reports) with 3 new ones (Dashboard, Control, StatusBar) plus rewires App.tsx routing. The backend gains 2 login routes, extends Tile with ranking-pick fields, and saves the API key in `tcbs.sign_in`. Existing API routes are unchanged (only backward-compatible field additions).

**Tech Stack:** React 19 + TypeScript 7 (Vite 8, Vitest 5), FastAPI, `marked` for markdown rendering, existing `lightweight-charts` for Chart/Replay (untouched).

**Spec:** `docs/superpowers/specs/2026-11-12-ux-redesign-design.md`

## Global Constraints

- UI only on `127.0.0.1:8700` — no external exposure.
- Passwords and API keys never stored in browser (no localStorage/cookie).
- OTP sent via POST body, never URL parameters.
- Existing API response schemas unchanged — only new fields added (backward-compatible).
- Tests never reach the network; fakes passed as parameters.
- Code, prompts, identifiers in English. CLI labels and reports in Vietnamese.
- Do not touch: `tradingagents/llm_clients/`, `tradingagents/services.py`, `tests/test_services.py`, services parts of `cli/main.py`.
- Commit only when asked.

## Review Focus

1. **TCBS login with expired/missing API key:** user submits OTP but auth file has no `api_key` and `TCBS_API_KEY` env is unset — should get a clear 400 with instructions, not a crash or generic error. Test in Task 1: `test_login_no_api_key`.
2. **Old hash URLs still work:** a bookmark to `#/alerts` or `#/reports?file=X` should redirect to `#/` or `#/control` respectively, not show a blank page. Test in Task 5: `test_old_hashes_redirect`.
3. **Dashboard with no ranking (fresh install):** tiles have `action: null`, `buy_on: null` — the "Mục tiêu" column should show only stop/zone from scan, not crash on null. Test in Task 3: `test_dashboard_no_ranking`.
4. **Control screen with TCBS signed in:** OTP banner should not appear when TCBS is healthy. Test in Task 4: `test_control_no_login_banner_when_signed_in`.
5. **Status bar with no scan loop (loop=None):** status bar should render gracefully with "Không chạy" for scan. Test in Task 6: `test_statusbar_no_loop`.

---

### Task 1: Backend — TCBS login routes and stored API key

**Files:**
- Modify: `tradingagents/dataflows/vendors/tcbs.py` (lines 266-293 `sign_in`, add `stored_api_key`)
- Modify: `tradingagents/ui/app.py` (add 2 routes after replay block)
- Test: `tests/test_tcbs.py` (add tests), `tests/test_ui_app.py` (add tests)

**Interfaces:**
- Consumes: `tcbs.sign_in(api_key, otp)` (existing), `tcbs._read_auth()` (existing)
- Produces:
  - `tcbs.stored_api_key() -> str | None` — reads `api_key` from auth file
  - `POST /api/login/tcbs` body `{"otp": "123456"}` → 200 `{"ok": true, "expires_at": "..."}` or 400/401 `{"detail": "..."}`
  - `GET /api/login/tcbs/ready` → `{"has_api_key": true/false}`

- [ ] **Step 1: Write failing test for `stored_api_key`**

```python
# tests/test_tcbs.py
def test_stored_api_key_from_auth_file(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "t", "api_key": "ak123", "signed_in_at": 1}')
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.AUTH_FILE", auth)
    from tradingagents.dataflows.vendors import tcbs
    assert tcbs.stored_api_key() == "ak123"

def test_stored_api_key_missing(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "t", "signed_in_at": 1}')
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.AUTH_FILE", auth)
    from tradingagents.dataflows.vendors import tcbs
    assert tcbs.stored_api_key() is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_tcbs.py::test_stored_api_key_from_auth_file tests/test_tcbs.py::test_stored_api_key_missing -v`
Expected: FAIL with `AttributeError: module 'tradingagents.dataflows.vendors.tcbs' has no attribute 'stored_api_key'`

- [ ] **Step 3: Implement `stored_api_key() -> str | None` in `tcbs.py`**

Read `_read_auth()` and return `data.get("api_key")` if it's a non-empty string, else `None`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_tcbs.py::test_stored_api_key_from_auth_file tests/test_tcbs.py::test_stored_api_key_missing -v`
Expected: PASS

- [ ] **Step 5: Write failing test for `sign_in` saving api_key**

```python
def test_sign_in_saves_api_key(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.AUTH_FILE", auth)
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.base_url", lambda: "http://fake")
    import requests_mock
    # Use monkeypatch on requests.post instead
    monkeypatch.setattr("requests.post", lambda *a, **kw: type("R", (), {
        "status_code": 200, "json": lambda self: {"token": "jwt123"}})())
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs._share_to_vnstock", lambda *a: None)
    from tradingagents.dataflows.vendors import tcbs
    record = tcbs.sign_in("my_api_key", "123456")
    saved = json.loads(auth.read_text())
    assert saved["api_key"] == "my_api_key"
    assert saved["token"] == "jwt123"
```

- [ ] **Step 6: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_tcbs.py::test_sign_in_saves_api_key -v`
Expected: FAIL — `saved["api_key"]` KeyError (not yet saved)

- [ ] **Step 7: Modify `sign_in` in `tcbs.py` to include `api_key` in the record dict**

In `sign_in`, add `"api_key": api_key` to the `record` dict (line ~290).

- [ ] **Step 8: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_tcbs.py::test_sign_in_saves_api_key -v`
Expected: PASS

- [ ] **Step 9: Write failing tests for login routes in `test_ui_app.py`**

```python
@pytest.fixture
def login_client(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "old", "api_key": "ak123", "signed_in_at": 1}')
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.AUTH_FILE", auth)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    return TestClient(app, base_url="http://127.0.0.1")

def test_login_ready_with_key(login_client):
    r = login_client.get("/api/login/tcbs/ready")
    assert r.json() == {"has_api_key": True}

def test_login_ready_without_key(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "old", "signed_in_at": 1}')
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.AUTH_FILE", auth)
    monkeypatch.delenv("TCBS_API_KEY", raising=False)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.get("/api/login/tcbs/ready").json() == {"has_api_key": False}

def test_login_success(login_client, monkeypatch):
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.sign_in",
                        lambda ak, otp: {"token": "new", "signed_in_at": 1.0})
    r = login_client.post("/api/login/tcbs", json={"otp": "123456"})
    assert r.status_code == 200
    assert r.json()["ok"] is True

def test_login_no_api_key(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "old", "signed_in_at": 1}')
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.AUTH_FILE", auth)
    monkeypatch.delenv("TCBS_API_KEY", raising=False)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    client = TestClient(app, base_url="http://127.0.0.1")
    r = client.post("/api/login/tcbs", json={"otp": "123456"})
    assert r.status_code == 400
    assert "API key" in r.json()["detail"]

def test_login_no_otp(login_client):
    r = login_client.post("/api/login/tcbs", json={})
    assert r.status_code == 400
```

- [ ] **Step 10: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ui_app.py::test_login_ready_with_key tests/test_ui_app.py::test_login_success -v`
Expected: FAIL — 404 (routes don't exist yet)

- [ ] **Step 11: Implement login routes in `app.py`**

Add before the report routes block:
- `GET /api/login/tcbs/ready`: import `tcbs`, return `{"has_api_key": bool(os.environ.get("TCBS_API_KEY") or tcbs.stored_api_key())}`.
- `POST /api/login/tcbs`: read body `{"otp"}`, find api_key from `os.environ.get("TCBS_API_KEY")` or `tcbs.stored_api_key()`, 400 if neither, call `tcbs.sign_in(api_key, otp)`, return `{"ok": True, "expires_at": ...}` on success, catch `VendorNotConfiguredError` → 401, `VendorUnavailableError` → 503.

- [ ] **Step 12: Run all login tests**

Run: `.venv/bin/python -m pytest tests/test_ui_app.py -k login tests/test_tcbs.py -k "stored_api_key or saves_api_key" -v`
Expected: PASS

- [ ] **Step 13: Run full test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass (existing tests unaffected)

- [ ] **Step 14: Commit**

```bash
git add tradingagents/dataflows/vendors/tcbs.py tradingagents/ui/app.py tests/test_tcbs.py tests/test_ui_app.py
git commit -m "feat(ui): add TCBS OTP login routes and store API key on sign-in"
```

---

### Task 2: Backend — Extend tiles with ranking-pick fields

**Files:**
- Modify: `tradingagents/ui/views.py` (`_tiles` function, ~line 183-215)
- Test: `tests/test_ui_views.py` (add test)

**Interfaces:**
- Consumes: `rank.load_rankings` → ranking dict with `picks` list of `{"symbol", "action", "buy_on", "entry_zone", "stop", ...}`
- Produces: each tile dict gains 3 new keys: `action: str | None`, `buy_on: int | None`, `entry_zone: list[float] | None`

- [ ] **Step 1: Write failing test**

```python
# tests/test_ui_views.py — add to existing test file
def test_tiles_carry_pick_action_and_buy_on(tmp_path):
    """Tiles built from a ranking with picks include the pick's action, buy_on and entry_zone."""
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    ranking = {"picks": [
        {"symbol": "TCB", "action": "hold", "buy_on": 0, "entry_zone": "24,000-24,500",
         "stop": "23,000", "weight_pct": 30, "rank": 1, "reason": ""},
        {"symbol": "MBB", "action": "buy", "buy_on": 1, "entry_zone": "18,500-19,000",
         "stop": "17,500", "weight_pct": 20, "rank": 2, "reason": ""},
    ]}
    acc = {"source": None, "rows": [
        {"symbol": "TCB", "price": 25000, "ref": 25200, "cost": 24000,
         "weight": 0.3, "stop": 23000, "shares": 400, "available": 400, "settling": 0}
    ]}
    tiles = views._tiles(config, {}, acc, ranking, "2026-11-12", "live")
    tcb = next(t for t in tiles if t["symbol"] == "TCB")
    assert tcb["action"] == "hold"
    assert tcb["buy_on"] == 0
    mbb = next(t for t in tiles if t["symbol"] == "MBB")
    assert mbb["action"] == "buy"
    assert mbb["buy_on"] == 1
    assert mbb["entry_zone"] is not None and len(mbb["entry_zone"]) == 2

def test_tiles_no_ranking_gives_null_pick_fields(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    acc = {"source": None, "rows": [
        {"symbol": "TCB", "price": 25000, "ref": 25200, "cost": 24000,
         "weight": 0.3, "stop": 23000, "shares": 400, "available": 400, "settling": 0}
    ]}
    tiles = views._tiles(config, {}, acc, {}, "2026-11-12", "live")
    tcb = next(t for t in tiles if t["symbol"] == "TCB")
    assert tcb["action"] is None
    assert tcb["buy_on"] is None
    assert tcb["entry_zone"] is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ui_views.py::test_tiles_carry_pick_action_and_buy_on tests/test_ui_views.py::test_tiles_no_ranking_gives_null_pick_fields -v`
Expected: FAIL — KeyError `action` (field doesn't exist on tiles yet)

- [ ] **Step 3: Modify `_tiles` in `views.py`**

Build a `picks` dict from `ranking.get("picks") or []` keyed by symbol. For each tile, look up `picks.get(symbol)` and set `action`, `buy_on` (as int), and `entry_zone` (from `_zones` or from `rank.vnd_levels(pick["entry_zone"])` — the `_zones` helper already does this, reuse it). Default all three to `None` when no pick exists.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_ui_views.py::test_tiles_carry_pick_action_and_buy_on tests/test_ui_views.py::test_tiles_no_ranking_gives_null_pick_fields -v`
Expected: PASS

- [ ] **Step 5: Run full backend test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass (existing tile consumers unaffected — new fields are additive)

- [ ] **Step 6: Commit**

```bash
git add tradingagents/ui/views.py tests/test_ui_views.py
git commit -m "feat(ui): extend tiles with action, buy_on and entry_zone from ranking picks"
```

---

### Task 3: Frontend — Dashboard component

**Files:**
- Create: `ui/src/Dashboard.tsx`
- Create: `ui/src/Dashboard.test.tsx`
- Modify: `ui/src/api.ts` (extend `Tile` type with `action`, `buy_on`, `entry_zone`)
- Modify: `ui/src/styles.css` (add dashboard styles)

**Interfaces:**
- Consumes: `useOverview()` from `api.ts`, `getJSON<Account>("/api/account")` from `api.ts`, `Tile` type (with new fields from Task 2)
- Produces: `Dashboard` default export (used by Task 5: App.tsx), `DashboardView` named export (for testing)

- [ ] **Step 1: Extend `Tile` type in `api.ts`**

Add to the `Tile` type: `action: string | null; buy_on: number | null; entry_zone: [number, number] | null;`

- [ ] **Step 2: Write failing test for DashboardView**

```typescript
// ui/src/Dashboard.test.tsx
import { render, screen } from "@testing-library/react";
import { test, expect } from "vitest";
import { DashboardView } from "./Dashboard";

const OVERVIEW = { /* minimal overview fixture with tiles, account, alerts, indices, plan, etc. */ };
const ACCOUNT_ROWS = [{ symbol: "TCB", unrealized: 3800000, unrealized_pct: 0.071, /* ... */ }];

test("dashboard shows holdings table with target column", () => {
  render(<DashboardView overview={OVERVIEW} accountRows={ACCOUNT_ROWS} />);
  expect(screen.getByText("TCB")).toBeInTheDocument();
  expect(screen.getByText(/cắt lỗ/)).toBeInTheDocument();
});

test("dashboard shows summary cards", () => {
  render(<DashboardView overview={OVERVIEW} accountRows={ACCOUNT_ROWS} />);
  expect(screen.getByText(/Tổng tài sản/)).toBeInTheDocument();
  expect(screen.getByText(/Lãi\/lỗ chưa chốt/)).toBeInTheDocument();
});

test("dashboard shows alerts section", () => {
  render(<DashboardView overview={OVERVIEW} accountRows={ACCOUNT_ROWS} />);
  expect(screen.getByText(/Cảnh báo/)).toBeInTheDocument();
});

test("dashboard shows market section", () => {
  render(<DashboardView overview={OVERVIEW} accountRows={ACCOUNT_ROWS} />);
  expect(screen.getByText(/Thị trường/)).toBeInTheDocument();
});

test("dashboard_no_ranking: null action renders stop only", () => {
  const ov = { ...OVERVIEW, tiles: [{ ...OVERVIEW.tiles[0], action: null, buy_on: null }] };
  render(<DashboardView overview={ov} accountRows={ACCOUNT_ROWS} />);
  expect(screen.getByText(/cắt lỗ/)).toBeInTheDocument();
});
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd ui && npx vitest run src/Dashboard.test.tsx`
Expected: FAIL — module `./Dashboard` not found

- [ ] **Step 4: Implement `Dashboard.tsx`**

Layout:
1. `Banners` — reuse logic from `Overview.tsx`, but TCBS expired banner links to `#/control`.
2. Summary cards row — 4 `div.panel` cards from `overview.account` and `overview.plan`.
3. Holdings table — `<table>` from `overview.tiles` merged with `accountRows` (by symbol). Columns: Mã, Giá, Hôm nay (%), Lãi/lỗ, %, Tỷ trọng, Mục tiêu hôm nay. Target column logic: `action === "trim"` → "Trim", `action === "buy"` → `"Mua đợt {buy_on}"`, `held && action !== "trim"` → "Giữ", then append stop and entry_zone. Rows clickable → `#/chart/{symbol}`.
4. Bottom 2-col grid: alerts left (from `overview.alerts`), market right (indices + world + breadth).
5. `DashboardView` is the pure component. `Dashboard` default export uses `useOverview()` + `getJSON<Account>("/api/account")` periodic fetch.

- [ ] **Step 5: Add dashboard CSS to `styles.css`**

Add `.dashboard-summary`, `.dashboard-table`, `.dashboard-table td`, `.dashboard-bottom`, `.dashboard-alerts`, `.dashboard-market`, `.target-col` styles.

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd ui && npx vitest run src/Dashboard.test.tsx`
Expected: PASS

- [ ] **Step 7: Run full Vitest suite**

Run: `cd ui && npx vitest run`
Expected: all pass

- [ ] **Step 8: Commit**

```bash
git add ui/src/Dashboard.tsx ui/src/Dashboard.test.tsx ui/src/api.ts ui/src/styles.css
git commit -m "feat(ui): add Dashboard component with holdings table and summary cards"
```

---

### Task 4: Frontend — Control component (run + log + reports + TCBS login)

**Files:**
- Create: `ui/src/Control.tsx`
- Create: `ui/src/Control.test.tsx`
- Modify: `ui/src/api.ts` (add `postLogin`, `getLoginReady`)

**Interfaces:**
- Consumes: `getRun`, `postRun`, `getRunLog`, `postResearch`, `getReports`, `getReportContent` from `api.ts`, `marked` npm package, `getJSON<Status>("/api/status")` for TCBS state
- Produces: `Control` default export (used by Task 5: App.tsx), `ControlView` named export (for testing)

- [ ] **Step 1: Add login API functions to `api.ts`**

```typescript
export function postLogin(otp: string): Promise<{ ok: boolean; expires_at: string | null }> {
  return fetch("/api/login/tcbs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ otp }),
  }).then((r) => {
    if (!r.ok) return r.json().then((b) => { throw new Error(b.detail || `login: ${r.status}`); });
    return r.json();
  });
}

export function getLoginReady(): Promise<{ has_api_key: boolean }> {
  return getJSON("/api/login/tcbs/ready");
}
```

- [ ] **Step 2: Write failing tests for ControlView**

```typescript
// ui/src/Control.test.tsx
import { render, screen } from "@testing-library/react";
import { test, expect } from "vitest";
import { ControlView } from "./Control";

const STATUS = { scan: { running: true }, tcbs: { signed_in: true, expired: false, expires_at: null, seconds_left: 3600 },
                 docgraph: { configured: false, url: null }, collect: null };
const IDLE_RUN = { status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null };

test("control shows run buttons", () => {
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]} hasApiKey={true} />);
  expect(screen.getByRole("button", { name: "Morning" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Evening" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Collect" })).toBeInTheDocument();
});

test("control shows OTP banner when TCBS expired", () => {
  const expired = { ...STATUS, tcbs: { ...STATUS.tcbs, expired: true, signed_in: false } };
  render(<ControlView status={expired} run={IDLE_RUN} reports={[]} hasApiKey={true} />);
  expect(screen.getByPlaceholderText(/······/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Đăng nhập/ })).toBeInTheDocument();
});

test("control_no_login_banner_when_signed_in: no OTP banner", () => {
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]} hasApiKey={true} />);
  expect(screen.queryByPlaceholderText(/······/)).toBeNull();
});

test("control shows no-api-key message when has_api_key is false and expired", () => {
  const expired = { ...STATUS, tcbs: { ...STATUS.tcbs, expired: true, signed_in: false } };
  render(<ControlView status={expired} run={IDLE_RUN} reports={[]} hasApiKey={false} />);
  expect(screen.getByText(/API key/)).toBeInTheDocument();
});

test("control shows streaming log when running", () => {
  const running = { ...IDLE_RUN, status: "running", command: "morning" };
  const log = { lines: ["Loading...", "Done"], total: 2 };
  render(<ControlView status={STATUS} run={running} log={log} reports={[]} hasApiKey={true} />);
  expect(screen.getByText("Loading...")).toBeInTheDocument();
});

test("control shows report content when selected", () => {
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]}
         hasApiKey={true} reportContent="# Hello" />);
  expect(screen.getByText("Hello")).toBeInTheDocument();
});

test("control shows report list with filter chips", () => {
  const reports = [{ filename: "f.md", type: "morning", date: "12/11", ticker: null, basket: "VN30" }];
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={reports} hasApiKey={true} />);
  expect(screen.getByText("VN30")).toBeInTheDocument();
  expect(screen.getByText("Tất cả")).toBeInTheDocument();
});
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd ui && npx vitest run src/Control.test.tsx`
Expected: FAIL — module `./Control` not found

- [ ] **Step 4: Implement `Control.tsx`**

Layout:
1. **TCBS login banner** (conditional: `status.tcbs.expired`): if `hasApiKey` → inline OTP input (6 digits, monospace, maxLength 6) + "Đăng nhập" button calling `onLogin(otp)`. If `!hasApiKey` → message to set `TCBS_API_KEY` or run CLI first. States: idle, submitting (disabled), success (green banner 5s), error (red text).
2. **Run buttons row**: Morning, Evening, Collect (disabled when `busy || status.tcbs.expired` for morning/evening), separator, Research input + button. Busy label when running.
3. **Two-column area**: left = log (`<pre>` auto-scroll) when running, report markdown when report selected, placeholder when idle. Right = report list with filter chips (reuse `FILTERS` and `badge` logic from the existing `Reports.tsx`). When run finishes with a report, auto-select it.

`ControlView` is pure. `Control` default export manages state: fetches `/api/status` every 30s, `/api/run` polling, `/api/run/log` polling, `/api/reports`, report content, login ready, login submission.

- [ ] **Step 5: Add control CSS to `styles.css`**

Add `.control-login`, `.control-buttons`, `.control-main`, `.control-log`, `.control-content`, `.control-reports` styles. Two-column grid: `grid-template-columns: 1fr 280px`.

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd ui && npx vitest run src/Control.test.tsx`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add ui/src/Control.tsx ui/src/Control.test.tsx ui/src/api.ts ui/src/styles.css
git commit -m "feat(ui): add Control component with run, log, reports and TCBS login"
```

---

### Task 5: Frontend — App.tsx rewire and StatusBar

**Files:**
- Create: `ui/src/StatusBar.tsx`
- Create: `ui/src/StatusBar.test.tsx`
- Modify: `ui/src/App.tsx`
- Modify: `ui/src/App.test.tsx`
- Modify: `ui/src/styles.css`

**Interfaces:**
- Consumes: `Dashboard` (Task 3), `Control` (Task 4), `Replay` (existing), `Chart` (existing), `Account` (existing, hidden route), `getJSON<Status>` from `api.ts`
- Produces: updated `App` component with 3 tabs + status bar + old-hash redirects

- [ ] **Step 1: Write failing test for StatusBar**

```typescript
// ui/src/StatusBar.test.tsx
import { render, screen } from "@testing-library/react";
import { test, expect } from "vitest";
import { StatusBarView } from "./StatusBar";

const STATUS = { scan: { running: true, last_ok: "10:32", next_at: "10:34" },
                 tcbs: { signed_in: true, expired: false, expires_at: "2026-11-13T10:32", seconds_left: 82800 },
                 docgraph: { configured: true, url: "http://localhost:9200" },
                 collect: { day: "2026-11-11", at: "2026-11-11T23:15" } };

test("statusbar shows all four items", () => {
  render(<StatusBarView status={STATUS} />);
  expect(screen.getByText(/TCBS/)).toBeInTheDocument();
  expect(screen.getByText(/Quét/)).toBeInTheDocument();
  expect(screen.getByText(/DocGraph/)).toBeInTheDocument();
  expect(screen.getByText(/Collect/)).toBeInTheDocument();
});

test("statusbar tcbs expired is red and links to control", () => {
  const expired = { ...STATUS, tcbs: { ...STATUS.tcbs, expired: true, signed_in: false } };
  render(<StatusBarView status={expired} />);
  const el = screen.getByText(/hết hạn/);
  expect(el.closest("a")?.getAttribute("href")).toBe("#/control");
});

test("statusbar_no_loop: scan shows not running", () => {
  const noLoop = { ...STATUS, scan: { running: false } };
  render(<StatusBarView status={noLoop} />);
  expect(screen.getByText(/Không chạy/)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd ui && npx vitest run src/StatusBar.test.tsx`
Expected: FAIL — module not found

- [ ] **Step 3: Implement `StatusBar.tsx`**

`StatusBarView` is a pure `<div className="statusbar">` with 4 spans:
- TCBS: green "còn X giờ" or red "hết hạn" (link to `#/control`). Use `expiryLabel` and `countdown` helpers (move from `Status.tsx` or re-implement — simple enough to inline).
- Quét: "mỗi 2 phút · lần cuối {last_ok}" / "tạm dừng" / "Không chạy".
- DocGraph: "✓" / "chưa cấu hình".
- Collect: "DD/MM lúc HH:MM" / "chưa chạy".

`StatusBar` default export: fetches `/api/status` every 30s.

- [ ] **Step 4: Run StatusBar tests**

Run: `cd ui && npx vitest run src/StatusBar.test.tsx`
Expected: PASS

- [ ] **Step 5: Write failing tests for App.tsx routing changes**

```typescript
// ui/src/App.test.tsx — rewrite
test("3 tabs in nav: Dashboard, Điều khiển, Backtest", () => {
  window.location.hash = "#/";
  render(<App />);
  expect(screen.getByText("Dashboard")).toBeInTheDocument();
  expect(screen.getByText("Điều khiển")).toBeInTheDocument();
  expect(screen.getByText("Backtest")).toBeInTheDocument();
  // Old tabs should NOT be in nav
  expect(screen.queryByText("Tổng quan")).toBeNull();
  expect(screen.queryByText("Trạng thái")).toBeNull();
  expect(screen.queryByText("Báo cáo")).toBeNull();
});

test("old_hashes_redirect: #/status goes to #/control", () => {
  window.location.hash = "#/status";
  render(<App />);
  expect(window.location.hash).toBe("#/control");
});

test("old_hashes_redirect: #/alerts goes to #/", () => {
  window.location.hash = "#/alerts";
  render(<App />);
  expect(window.location.hash).toBe("#/");
});

test("old_hashes_redirect: #/reports goes to #/control", () => {
  window.location.hash = "#/reports";
  render(<App />);
  expect(window.location.hash).toBe("#/control");
});

test("#/account still works (hidden route)", () => {
  window.location.hash = "#/account";
  render(<App />);
  // Should render Account component, not redirect
});
```

- [ ] **Step 6: Run App tests to verify they fail**

Run: `cd ui && npx vitest run src/App.test.tsx`
Expected: FAIL — old tab names still present

- [ ] **Step 7: Rewrite `App.tsx`**

```typescript
const SCREENS = [
  { hash: "#/", label: "Dashboard" },
  { hash: "#/control", label: "Điều khiển" },
  { hash: "#/replay", label: "Backtest" },
];

const REDIRECTS: Record<string, string> = {
  "#/status": "#/control",
  "#/alerts": "#/",
  "#/reports": "#/control",
};
```

Route logic:
- Check `REDIRECTS[base]` → if match, `window.location.hash = target; return`.
- `#/` → `<Dashboard />`
- `#/control` → `<Control />`
- `#/replay` → `<Replay />`
- `#/account` → `<Account />` (hidden, no tab)
- `#/chart/SYM` → `<Chart />` (unchanged)
- else → `<Dashboard />`

Wrap `<main>` and `<StatusBar />` at the bottom.

- [ ] **Step 8: Update App.test.tsx mocks**

Replace old mocks (`Overview`, `Alerts`, `Reports`, `Status`) with new ones (`Dashboard`, `Control`, `StatusBar`).

- [ ] **Step 9: Run all App tests**

Run: `cd ui && npx vitest run src/App.test.tsx`
Expected: PASS

- [ ] **Step 10: Add statusbar CSS to `styles.css`**

Add `.statusbar` — flex row, `border-top: 1px solid var(--border)`, `font-size: 11px`, items with gap. `.statusbar .tcbs-expired` in red, `.statusbar .tcbs-ok` in green.

- [ ] **Step 11: Run full Vitest suite**

Run: `cd ui && npx vitest run`
Expected: all pass

- [ ] **Step 12: Commit**

```bash
git add ui/src/StatusBar.tsx ui/src/StatusBar.test.tsx ui/src/App.tsx ui/src/App.test.tsx ui/src/styles.css
git commit -m "feat(ui): rewire App to 3 tabs with StatusBar and old-hash redirects"
```

---

### Task 6: Cleanup, build, docs

**Files:**
- Delete: `ui/src/Overview.tsx`, `ui/src/Overview.test.tsx`
- Delete: `ui/src/Status.tsx`, `ui/src/Status.test.tsx`
- Delete: `ui/src/Reports.tsx`, `ui/src/Reports.test.tsx`
- Delete: `ui/src/Alerts.tsx`, `ui/src/Alerts.test.tsx`
- Modify: `HUONG_DAN.md` (update mục 3m)
- Modify: `docs/superpowers/HANDOFF.md` (add Dự án G section)

**Interfaces:**
- Consumes: everything from Tasks 1-5

- [ ] **Step 1: Remove dead imports and files**

Delete the 4 old component files and their test files (8 files total). Remove their imports from `App.tsx` (already done in Task 5 if the new App.tsx doesn't import them). Verify no other file imports them.

- [ ] **Step 2: Run Vitest to confirm no broken imports**

Run: `cd ui && npx vitest run`
Expected: PASS (all old component tests are gone, new tests cover their functionality)

- [ ] **Step 3: Run build**

Run: `cd ui && npm run build`
Expected: success, no errors

- [ ] **Step 4: Run full Python test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass

- [ ] **Step 5: Run lint**

Run: `uvx ruff check tradingagents cli tests`
Expected: only pre-existing warnings

- [ ] **Step 6: Regenerate code graph**

Run: `.venv/bin/python scripts/codegraph.py`

- [ ] **Step 7: Update `HUONG_DAN.md` mục 3m**

Replace the current 6-tab description with the 3-tab layout: Dashboard (danh mục, tổng quan, cảnh báo, thị trường), Điều khiển (chạy lệnh, log, report, đăng nhập TCBS bằng OTP), Backtest. Status bar ở cuối mỗi màn.

- [ ] **Step 8: Update `docs/superpowers/HANDOFF.md`**

Add "Dự án G" section describing what was built, files changed, and open items.

- [ ] **Step 9: Commit**

```bash
git add -u  # stages deletions and modifications
git add docs/codegraph/
git commit -m "feat(ui): remove old 6-tab components, update docs for 3-tab UX"
```

---

*Self-review complete. Coverage: all 5 spec goals mapped to tasks. Types consistent across tasks (Tile fields, login API shapes, StatusBarView props). Review Focus items each pinned to a named test. Plan length proportional to spec — signatures and assertions, not transcripts.*

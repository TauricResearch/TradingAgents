# Replay / Backtest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replay market.db minute bars through the paper account system and show equity vs VN30 buy-and-hold on a dedicated web screen.

**Architecture:** A `ReplayEngine` class in `tradingagents/ui/replay.py` runs sessions one at a time in a background thread, calling `paper.place` → `paper.fill` with market.db data injected via their `minutes=` / `bar=` / `price=` parameters. The engine writes to a temp `results_dir` so the real paper account is untouched. FastAPI routes control play/pause/speed/seek, SSE pushes `event: replay` after each session tick. A React screen (`#/replay`) shows equity chart (two `LineSeries`), stats, positions, trades and alerts.

**Tech Stack:** Python (existing paper/guard/rank/scan), FastAPI SSE, React 19, lightweight-charts 5 (`LineSeries`)

**Spec:** `docs/superpowers/specs/2026-11-12-replay-backtest-design.md`

## Global Constraints

- No model calls — all decisions come from the plan's numbers.
- Paper state lives only in memory (temp `results_dir`), never overwrites the real account.
- `paper.fill` and `guard.check` are used as-is, not forked.
- Index bars (VN30 for benchmark, plus whatever the plan's triggers reference) are fetched once from vnstock and cached in memory for the whole replay.
- Each SSE `event: replay` payload ≤ 5 KB JSON.
- Code in English, labels in Vietnamese.

## Review Focus

1. **A replay that starts with no ranking** should show an error, not crash — `rank.watch` returns `None`. Task 1 test: `test_replay_no_ranking`.
2. **A symbol in the plan but missing from market.db** should degrade (order expires, no bar), not abort the session. Task 1 test: `test_replay_missing_symbol`.
3. **Seek to day 0 (the start)** should reset state, not fast-forward zero sessions. Task 1 test: `test_seek_to_start`.
4. **SSE client connects mid-replay** and must receive the current full state, not wait for the next tick. Task 2 test: `test_sse_replay_midway`.
5. **Starting a second replay while one is running** should stop the first, not run two threads. Task 1 test: `test_start_replaces_running`.

---

### Task 1: Replay Engine

**Files:**
- Create: `tradingagents/ui/replay.py`
- Test: `tests/test_ui_replay.py`

**Interfaces:**
- Consumes: `paper.start`, `paper.place`, `paper.fill`, `paper.load`, `rank.watch`, `scan.evaluate`, `scan.latest_levels`, `collect.db_path` (for market.db location), `rank._index_bars`
- Produces: `ReplayEngine` class with methods `start(config, basket, capital, speed, ranking_path?)`, `pause()`, `resume()`, `set_speed(n)`, `seek(day_index)`, `stop()`, `snapshot() -> dict`. Property `version: int` increments each tick. Used by Task 2 routes and SSE.

**Data helpers (private, in replay.py):**

- `_load_sessions(db_path) -> list[str]`: distinct days from `bars_1m`, sorted.
- `_db_minutes(con, symbol, day) -> list[dict] | None`: bars_1m rows as `[{time, open, high, low, close, volume}]` in VND (×1000), matching `paper.fill_minutes` format.
- `_db_bar(con, symbol, day) -> dict | None`: aggregated OHLC from bars_1m for the day, in VND.
- `_close_prices(con, day) -> dict[str, float]`: each symbol's last close of `day` from bars_1m, in VND. Used as `price=` for `paper.place`.
- `_vn30_closes(index_bars_df) -> dict[str, float]`: day → VN30 close from the cached index bars DataFrame.

- [ ] **Step 1: Write tests for data helpers**

```python
# tests/test_ui_replay.py
import sqlite3, pytest
from tradingagents.ui.replay import _load_sessions, _db_minutes, _db_bar, _close_prices

@pytest.fixture
def market_db(tmp_path):
    db = tmp_path / "market.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE bars_1m (symbol TEXT, ts TEXT, day TEXT, open REAL, high REAL, low REAL, close REAL, volume INT)")
    # HDB on 2026-10-01: two bars, prices in thousand VND
    con.execute("INSERT INTO bars_1m VALUES ('HDB','2026-10-01 09:15','2026-10-01', 22.0, 22.5, 21.8, 22.3, 1000)")
    con.execute("INSERT INTO bars_1m VALUES ('HDB','2026-10-01 09:16','2026-10-01', 22.3, 22.4, 22.1, 22.2, 800)")
    # TCB on 2026-10-01
    con.execute("INSERT INTO bars_1m VALUES ('TCB','2026-10-01 09:15','2026-10-01', 21.0, 21.5, 20.8, 21.3, 500)")
    # HDB on 2026-10-02
    con.execute("INSERT INTO bars_1m VALUES ('HDB','2026-10-02 09:15','2026-10-02', 22.5, 23.0, 22.4, 22.8, 900)")
    con.commit()
    con.close()
    return db

def test_load_sessions(market_db):
    assert _load_sessions(market_db) == ["2026-10-01", "2026-10-02"]

def test_db_minutes_returns_vnd(market_db):
    con = sqlite3.connect(market_db)
    mins = _db_minutes(con, "HDB", "2026-10-01")
    assert len(mins) == 2
    assert mins[0]["close"] == 22300.0  # ×1000
    assert mins[0]["time"] == "09:15"
    con.close()

def test_db_minutes_missing_symbol(market_db):
    con = sqlite3.connect(market_db)
    assert _db_minutes(con, "FPT", "2026-10-01") is None
    con.close()

def test_db_bar(market_db):
    con = sqlite3.connect(market_db)
    bar = _db_bar(con, "HDB", "2026-10-01")
    assert bar["Open"] == 22000.0
    assert bar["High"] == 22500.0
    assert bar["Low"] == 21800.0
    assert bar["Close"] == 22200.0  # last bar's close
    con.close()

def test_close_prices(market_db):
    con = sqlite3.connect(market_db)
    prices = _close_prices(con, "2026-10-01")
    assert prices["HDB"] == 22200.0
    assert prices["TCB"] == 21300.0
    con.close()
```

- [ ] **Step 2: Run tests — expect FAIL (module not found)**

Run: `.venv/bin/python -m pytest tests/test_ui_replay.py -v`

- [ ] **Step 3: Implement data helpers in `tradingagents/ui/replay.py`**

Query `bars_1m` with `con.execute`. Multiply prices by 1000 (vnstock stores in thousand VND). `_db_minutes` returns `None` when no rows. `_db_bar` aggregates first open, max high, min low, last close. `_close_prices` returns `{symbol: last_close_vnd}` for all symbols on a day.

- [ ] **Step 4: Run tests — expect PASS**

- [ ] **Step 5: Write tests for ReplayEngine core**

```python
def test_replay_runs_all_sessions(market_db, tmp_path, monkeypatch):
    """Engine runs through all sessions, equity curve has one entry per session."""
    config = _test_config(tmp_path, market_db)
    _seed_ranking(config)  # write a minimal ranking JSON
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=0)
    _wait_done(engine)
    snap = engine.snapshot()
    assert snap["status"] == "done"
    assert len(snap["equity_curve"]) == 2  # two sessions in fixture

def test_replay_no_ranking(market_db, tmp_path):
    config = _test_config(tmp_path, market_db)
    # no ranking → watch returns None → place returns [] → still runs, just no orders
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=0)
    _wait_done(engine)
    assert engine.snapshot()["trades"] == []

def test_replay_missing_symbol(market_db, tmp_path):
    """A pick for FPT (not in market.db) degrades: order expires."""
    config = _test_config(tmp_path, market_db)
    _seed_ranking(config, symbols=["FPT"])
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=0)
    _wait_done(engine)
    assert engine.snapshot()["status"] == "done"  # no crash

def test_pause_resume(market_db, tmp_path):
    config = _test_config(tmp_path, market_db)
    _seed_ranking(config)
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=100)
    engine.pause()
    assert engine.snapshot()["status"] == "paused"
    engine.resume()
    _wait_done(engine)
    assert engine.snapshot()["status"] == "done"

def test_seek_to_start(market_db, tmp_path):
    config = _test_config(tmp_path, market_db)
    _seed_ranking(config)
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=0)
    _wait_done(engine)
    engine.seek(0)
    _wait_done(engine)
    snap = engine.snapshot()
    # Re-ran from scratch: equity_curve has 2 entries, same as a fresh run
    assert len(snap["equity_curve"]) == 2

def test_start_replaces_running(market_db, tmp_path):
    config = _test_config(tmp_path, market_db)
    _seed_ranking(config)
    engine = ReplayEngine()
    engine.start(config, "VN30", capital=10_000_000, speed=100)
    engine.start(config, "VN30", capital=5_000_000, speed=0)
    _wait_done(engine)
    # Second start used 5M capital
    assert engine.snapshot()["equity_curve"][0]["equity"] <= 5_000_000
```

Test helpers `_test_config`, `_seed_ranking`, `_wait_done` are defined as fixtures/functions at the top of the test file. `_test_config` returns a config dict with `results_dir` pointing at `tmp_path` and `market_db_path` pointing at the fixture db. `_seed_ranking` writes a minimal ranking JSON to `tmp_path/rankings/`. `_wait_done` polls `engine.snapshot()["status"]` with a 5-second timeout.

- [ ] **Step 6: Run tests — expect FAIL**

- [ ] **Step 7: Implement `ReplayEngine`**

Class with a `threading.Thread`, a `threading.Event` for pause, and a `threading.Lock` for state. `start()` stops any existing thread, creates a fresh paper account via `paper.start(config, basket, capital, replace=True)` in the temp dir, fetches and caches index bars, then launches the thread. The thread loops over sessions:

1. `rank.watch(config, basket, day, index_bars=cached)` → `w`
2. Prev-day closes as `price=` callable: `paper.place(config, basket, w, day, price=lambda s: prev_closes.get(s), limits=limits)`
3. `paper.fill(config, basket, day, minutes=lambda s, d: _db_minutes(con, s, d), bar=lambda s, d: _db_bar(con, s, d), vn30_close=vn30_closes.get(day))`
4. Load paper state, build snapshot, increment `version`, sleep `delay`.

`snapshot()` returns the `ReplayState`-like dict (status, speed, day_index, days, equity_curve, positions from paper state lots, trades, alerts, decisions, vn30_benchmark). `seek(day_index)` stops the thread and re-runs from session 0 to `day_index` with `speed=0`.

Monkeypatch `rank.hanoi_now` inside the thread to return an evening time on the replay day (so `paper.place` sees the session as not yet closed for that day, then `fill` runs after).

- [ ] **Step 8: Run tests — expect PASS**

- [ ] **Step 9: Commit**

```
feat(replay): add the backtest engine on market.db data
```

---

### Task 2: API Routes and SSE

**Files:**
- Modify: `tradingagents/ui/app.py`
- Test: `tests/test_ui_app.py` (add replay route tests)

**Interfaces:**
- Consumes: `ReplayEngine` from Task 1 (`start`, `pause`, `resume`, `set_speed`, `seek`, `stop`, `snapshot`, `version`)
- Produces: Routes `POST /api/replay/start`, `POST /api/replay/pause`, `POST /api/replay/resume`, `POST /api/replay/speed`, `POST /api/replay/seek`, `POST /api/replay/stop`, `GET /api/replay`. SSE `event: replay` alongside existing `event: overview`.

- [ ] **Step 1: Write tests for replay routes**

```python
# In tests/test_ui_app.py, add:
def test_replay_start_and_get(client, tmp_path):
    r = client.post("/api/replay/start", json={"capital": 10_000_000})
    assert r.status_code == 200
    assert r.json()["status"] in ("running", "done")
    r = client.get("/api/replay")
    assert r.status_code == 200
    assert "equity_curve" in r.json()

def test_replay_pause_resume(client, tmp_path):
    client.post("/api/replay/start", json={"capital": 10_000_000, "speed": 100})
    r = client.post("/api/replay/pause")
    assert r.json()["status"] == "paused"
    r = client.post("/api/replay/resume")
    assert r.json()["status"] == "running"

def test_replay_speed(client):
    client.post("/api/replay/start", json={"capital": 10_000_000, "speed": 100})
    r = client.post("/api/replay/speed", json={"speed": 50})
    assert r.json()["speed"] == 50

def test_replay_stop(client):
    client.post("/api/replay/start", json={"capital": 10_000_000})
    r = client.post("/api/replay/stop")
    assert r.json()["status"] == "idle"

def test_replay_idle_before_start(client):
    r = client.get("/api/replay")
    assert r.json()["status"] == "idle"

def test_sse_replay_midway(client):
    """SSE connection mid-replay sends current state immediately."""
    # Tested by: start replay (speed=0, completes fast), then connect SSE,
    # first event: replay with status "done" and full equity_curve.
```

The test `client` fixture in `test_ui_app.py` already creates a `TestClient` from `create_app`. Add a `ReplayEngine` instance to the app fixture and pass it to `create_app`.

- [ ] **Step 2: Run tests — expect FAIL**

- [ ] **Step 3: Modify `create_app` to accept a `replay: ReplayEngine | None` parameter**

Add it to `create_app` signature. Store on `app.state.replay`. Add routes:
- `POST /api/replay/start`: read `{capital?, speed?}` from body, call `engine.start(config, basket, capital, speed)`, return `engine.snapshot()`.
- `POST /api/replay/pause`: call `engine.pause()`, return snapshot.
- `POST /api/replay/resume`: call `engine.resume()`, return snapshot.
- `POST /api/replay/speed`: read `{speed}`, call `engine.set_speed(speed)`, return snapshot.
- `POST /api/replay/seek`: read `{day_index}`, call `engine.seek(day_index)`, return snapshot.
- `POST /api/replay/stop`: call `engine.stop()`, return snapshot.
- `GET /api/replay`: return `engine.snapshot()` or `{"status": "idle"}`.

In the SSE stream, after emitting `event: overview`, also check `replay.version` and emit `event: replay` with `engine.snapshot()` when it changes.

- [ ] **Step 4: Run tests — expect PASS**

- [ ] **Step 5: Run full backend test suite**

Run: `.venv/bin/python -m pytest -q`

- [ ] **Step 6: Commit**

```
feat(replay): add API routes and SSE for the backtest
```

---

### Task 3: Frontend Screen, Styles and Docs

**Files:**
- Create: `ui/src/Replay.tsx`
- Create: `ui/src/Replay.test.tsx`
- Modify: `ui/src/api.ts` (add types and fetch functions)
- Modify: `ui/src/App.tsx` (add `#/replay` route and nav tab)
- Modify: `ui/src/styles.css` (add replay styles)
- Modify: `HUONG_DAN.md`

**Interfaces:**
- Consumes: `GET /api/replay`, `POST /api/replay/*` from Task 2, `event: replay` from SSE
- Produces: `<Replay />` component, `ReplayView` (pure, for testing)

**Types in `api.ts`:**

```typescript
export type ReplaySnapshot = {
  status: "idle" | "running" | "paused" | "done";
  speed: number;
  day_index: number;
  days: string[];
  current_day: string;
  equity_curve: { day: string; equity: number; cash: number; vn30_benchmark: number }[];
  positions: { symbol: string; shares: number; cost: number; price: number }[];
  trades: { day: string; symbol: string; side: string; shares: number; price: number; time: string | null }[];
  alerts: { at: string; level: string; symbol: string; kind: string; message: string }[];
  decisions: { symbol: string; side: string; shares: number; status: string; reasons: string[] }[];
  stats: { capital: number; equity: number; return_pct: number; vn30_pct: number; alpha: number; max_drawdown: number };
};

export async function replayAction(action: string, body?: object): Promise<ReplaySnapshot> { ... }
export async function getReplay(): Promise<ReplaySnapshot> { ... }
```

- [ ] **Step 1: Add types and fetch functions to `api.ts`**

`replayAction(action, body?)` POSTs to `/api/replay/${action}`. `getReplay()` GETs `/api/replay`.

- [ ] **Step 2: Write tests for `ReplayView`**

```tsx
// ui/src/Replay.test.tsx
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ReplayView } from "./Replay";
import type { ReplaySnapshot } from "./api";

const idle: ReplaySnapshot = { status: "idle", speed: 1, day_index: 0, days: [],
  current_day: "", equity_curve: [], positions: [], trades: [], alerts: [], decisions: [],
  stats: { capital: 10_000_000, equity: 10_000_000, return_pct: 0, vn30_pct: 0, alpha: 0, max_drawdown: 0 } };

const done: ReplaySnapshot = { ...idle, status: "done", days: ["2026-10-01", "2026-10-02"],
  day_index: 1, current_day: "2026-10-02",
  equity_curve: [
    { day: "2026-10-01", equity: 10_000_000, cash: 8_000_000, vn30_benchmark: 10_000_000 },
    { day: "2026-10-02", equity: 10_200_000, cash: 7_500_000, vn30_benchmark: 10_100_000 },
  ],
  positions: [{ symbol: "HDB", shares: 100, cost: 22000, price: 22500 }],
  trades: [{ day: "2026-10-01", symbol: "HDB", side: "buy", shares: 100, price: 22000, time: "09:16" }],
  stats: { capital: 10_000_000, equity: 10_200_000, return_pct: 2, vn30_pct: 1, alpha: 1, max_drawdown: 0.5 } };

test("idle state shows start button and disclaimer", () => {
  render(<ReplayView data={idle} onAction={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Bắt đầu/ })).toBeInTheDocument();
  expect(screen.getByText(/tham khảo/)).toBeInTheDocument();
});

test("done state shows equity stats and positions", () => {
  render(<ReplayView data={done} onAction={vi.fn()} />);
  expect(screen.getByText("+2,0%")).toBeInTheDocument();
  expect(screen.getByText("HDB")).toBeInTheDocument();
  expect(screen.getByText(/100/)).toBeInTheDocument();
});

test("running state shows pause button", () => {
  const running = { ...done, status: "running" as const };
  render(<ReplayView data={running} onAction={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Dừng/ })).toBeInTheDocument();
});

test("clicking start calls onAction", async () => {
  const onAction = vi.fn();
  render(<ReplayView data={idle} onAction={onAction} />);
  await userEvent.click(screen.getByRole("button", { name: /Bắt đầu/ }));
  expect(onAction).toHaveBeenCalledWith("start", expect.any(Object));
});
```

- [ ] **Step 3: Run tests — expect FAIL**

Run: `cd ui && npx vitest run`

- [ ] **Step 4: Implement `Replay.tsx`**

**`ReplayView` (pure):**
- Banner: "Backtest trên {days.length} phiên dữ liệu ({days[0]} → {days.at(-1)}). Kết quả chỉ mang tính tham khảo."
- Controls: Start (idle) / Pause+Stop (running) / Resume+Stop (paused) / Restart (done). Speed select (×1, ×10, ×50, ×100). Progress: `{day_index+1}/{days.length}` and `current_day`.
- Equity chart: `lightweight-charts` `LineSeries` with two lines: equity (green) and VN30 benchmark (muted). Chart container ref, `useEffect` to create/update.
- Stats row: Vốn, tài sản, lãi/lỗ %, VN30 %, alpha, max drawdown.
- Positions table: symbol, shares, cost, price, P&L.
- Trades table: day, time, symbol, side, shares, price.
- Alerts (if any) and decisions (if any).

**`Replay` (default export):** Fetches `getReplay()` on mount, listens to `event: replay` SSE, passes data + `onAction` callback to `ReplayView`.

- [ ] **Step 5: Wire route in `App.tsx`**

Add `{ hash: "#/replay", label: "Backtest" }` to `SCREENS`. Add `import Replay` and the route case. Mock in `App.test.tsx`.

- [ ] **Step 6: Add styles to `styles.css`**

`.replay-screen`, `.replay-banner`, `.replay-controls`, `.replay-stats`, `.replay-chart` (height: 300px), `.equity-line`, `.benchmark-line`.

- [ ] **Step 7: Run frontend build and tests**

Run: `cd ui && npm run build && npx vitest run`

- [ ] **Step 8: Update `HUONG_DAN.md`**

Add under mục 3m, after the "Cảnh báo" bullet:
```
- **Backtest**: bấm **Backtest** trên thanh điều hướng để phát lại dữ liệu
  1 phút từ market.db qua hệ thống paper account. Đặt vốn, bấm Bắt đầu,
  xem đường equity so với mua-và-giữ VN30. Tốc độ ×1 đến ×100. Bấm vào
  thanh tiến trình để nhảy đến phiên bất kỳ. Lưu ý: chỉ có {N} phiên dữ
  liệu, kết quả mang tính tham khảo.
```

- [ ] **Step 9: Run full test suites**

Run: `.venv/bin/python -m pytest -q` and `cd ui && npx vitest run`

- [ ] **Step 10: Regenerate code graph**

Run: `.venv/bin/python scripts/codegraph.py`

- [ ] **Step 11: Commit**

```
feat(replay): add the backtest screen with equity chart and VN30 comparison
```

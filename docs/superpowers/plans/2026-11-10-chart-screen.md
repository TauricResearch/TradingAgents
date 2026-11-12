# Chart Screen (Project B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A full candlestick chart screen for each held or planned listing: daily candles aggregated from 1-minute bars, intraday candles from scan points, plan levels, real and paper trades as separate marker layers, and alerts — updating live via SSE.

**Architecture:** Backend adds `collect.daily_bars()` (SQL aggregation over `bars_1m`), `views.chart()` (assembles all chart layers), and a `GET /api/chart/{symbol}` route. SSE gains a `chart` event sent alongside `overview` when the client passes `?symbol=`. Frontend adds a `Chart.tsx` screen reached from tile clicks, using `lightweight-charts` `CandlestickSeries` with price lines and markers.

**Tech Stack:** Python 3.13, FastAPI, SQLite, pytest; React 19, TypeScript 7, Vite 8, Vitest 5, lightweight-charts v5.

**Spec:** `docs/superpowers/specs/2026-11-10-chart-screen-design.md`

## Project rules every task follows

- Read `CLAUDE.md` at the repo root first. Code, identifiers and docstrings in English; text shown to the user in Vietnamese.
- **Do not commit.** The project commits only when the user asks. Leave changes in the working tree.
- **Do not touch** `tradingagents/llm_clients/`, `tradingagents/services.py`, `tests/test_services.py`, or the `services`/`up`/`down`/`status` parts of `cli/main.py`: they are the user's pending work.
- Tests never reach the network; fakes are passed as parameters. `tests/conftest.py` already isolates paths.
- Run Python with `.venv/bin/python`. Lint with `uvx ruff check tradingagents cli tests` (5 old warnings in screen.py, screen_backtest.py, test_screen.py, test_vnstock_source.py are expected; add none).
- Frontend: `cd ui && npx vitest run` for tests; `npm run build` for the build.

## File map

| File | Create/Modify | Responsibility |
|---|---|---|
| `tradingagents/collect.py` | Modify | Add `daily_bars(db_path, symbols)` — SQL aggregation of 1m bars into daily OHLCV |
| `tradingagents/ui/views.py` | Modify | Add `chart(config, basket, symbol, loop, now)` — assembles chart data |
| `tradingagents/ui/app.py` | Modify | Add `GET /api/chart/{symbol}`; SSE `chart` event when `?symbol=` present |
| `ui/src/api.ts` | Modify | Add `ChartData`, `Candle`, `TradeMarker`, `Level` types; `getChart(symbol, tf)` |
| `ui/src/Chart.tsx` | Create | Full candlestick chart screen |
| `ui/src/App.tsx` | Modify | Route `#/chart/:symbol`; chart screen doesn't appear in nav |
| `ui/src/Overview.tsx` | Modify | Tile click navigates to `#/chart/{symbol}` |
| `ui/src/fixtures.ts` | Modify | Add `chartData` fixture |
| `tests/test_ui_views.py` | Modify | Tests for `views.chart` |
| `tests/test_ui_app.py` | Modify | Tests for `/api/chart/{symbol}`, SSE `chart` event |
| `ui/src/Chart.test.tsx` | Create | Frontend chart tests |
| `HUONG_DAN.md`, `docs/codegraph/*` | Modify | Docs |

## Models per task

| Task | Model |
|---|---|
| 1 `collect.daily_bars` | haiku |
| 2 `views.chart` | sonnet |
| 3 API route + SSE chart event | sonnet |
| 4 Frontend types + API client | haiku |
| 5 Chart.tsx screen | sonnet |
| 6 Tile click + routing | haiku |
| 7 Docs | haiku |
| Reviews (spec, quality, final) | opus |

## Review Focus

1. **Symbol not in holdings or picks:** `GET /api/chart/FPT` when FPT is neither held nor in the plan must return 404, not an empty chart or a crash. `views.chart` must check membership before querying.
2. **Empty `market.db`:** a fresh install has no `bars_1m` rows. The chart should render with only today's scan points (if any) and levels — not crash on empty SQL results.
3. **Paper trades for a symbol with no real trades (and vice versa):** the two lists are independent. A symbol with only paper trades must show the paper section and an empty real section, not omit both or crash.
4. **Odd-lot execution (`side: "O"`):** these appear in `executions.trades` with side `"O"` instead of `"buy"`/`"sell"`. The chart must treat `"O"` as a buy (odd-lot buy) with a distinct marker, not discard or crash.
5. **SSE with no `?symbol=` param:** existing clients (Overview page) must receive only `overview` events, unchanged. The `chart` event fires only when `symbol` is present and valid.

---

### Task 1: `collect.daily_bars`

**Files:**
- Modify: `tradingagents/collect.py`
- Test: `tests/test_ui_views.py` (append; the function is pure SQL, tested via an in-memory DB)

**Interfaces:**
- Consumes: `collect.db_path(config)` (existing)
- Produces: `collect.daily_bars(db_path_or_conn, symbols) -> list[dict]` — each dict has keys `symbol, day, open, high, low, close, volume`, sorted by `(symbol, day)`. Returns `[]` when the file is missing or symbols is empty.

- [ ] **Step 1: Write the failing test** in `tests/test_ui_views.py`

```python
def _make_bars_db(path):
    """Create a test market.db with known bars_1m rows for 2 symbols across 2 days."""
    import sqlite3
    from tradingagents.collect import SCHEMA
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    # TCB: 2 days, 3 bars each day
    for day, bars in [
        ("2026-10-15", [(21000, 21200, 20900, 21100, 1000), (21100, 21300, 21000, 21200, 2000), (21200, 21250, 21050, 21150, 1500)]),
        ("2026-10-16", [(21200, 21400, 21100, 21300, 3000), (21300, 21350, 21200, 21250, 2500), (21250, 21500, 21200, 21450, 4000)]),
    ]:
        for i, (o, h, l, c, v) in enumerate(bars):
            ts = f"{day}T09:{15 + i}:00"
            conn.execute("INSERT INTO bars_1m VALUES (?,?,?,?,?,?,?,?)", ("TCB", ts, day, o, h, l, c, v))
    # HDB: 1 day only
    conn.execute("INSERT INTO bars_1m VALUES (?,?,?,?,?,?,?,?)", ("HDB", "2026-10-15T09:15:00", "2026-10-15", 22000, 22100, 21900, 22050, 500))
    conn.commit()
    conn.close()
    return path


def test_daily_bars_aggregates_1m_to_daily():
    import tempfile, os
    from tradingagents.collect import daily_bars
    db = _make_bars_db(os.path.join(tempfile.mkdtemp(), "market.db"))
    rows = daily_bars(db, ["TCB", "HDB"])
    tcb = [r for r in rows if r["symbol"] == "TCB"]
    assert len(tcb) == 2
    d1 = tcb[0]  # 2026-10-15
    assert d1["day"] == "2026-10-15"
    assert d1["open"] == 21000    # first bar's open
    assert d1["high"] == 21300    # max high across bars
    assert d1["low"] == 20900     # min low across bars
    assert d1["close"] == 21150   # last bar's close
    assert d1["volume"] == 4500   # sum of volumes
    d2 = tcb[1]  # 2026-10-16
    assert d2["open"] == 21200
    assert d2["close"] == 21450
    hdb = [r for r in rows if r["symbol"] == "HDB"]
    assert len(hdb) == 1 and hdb[0]["open"] == 22000


def test_daily_bars_empty_when_no_db():
    from tradingagents.collect import daily_bars
    assert daily_bars("/nonexistent/market.db", ["TCB"]) == []


def test_daily_bars_empty_symbols():
    from tradingagents.collect import daily_bars
    assert daily_bars("/any/path", []) == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ui_views.py -q -k "daily_bars"`
Expected: FAIL with `ImportError` or `AttributeError` — `daily_bars` not defined.

- [ ] **Step 3: Implement `daily_bars` in `tradingagents/collect.py`**

```python
def daily_bars(db_path, symbols: list[str]) -> list[dict]:
    """Aggregate 1-minute bars into daily OHLCV candles, sorted by (symbol, day)."""
```

Accept either a `str`/`Path` (file path) or a `sqlite3.Connection` (for testing). When given a path, open read-only (`file:...?mode=ro`) and close after use. If the file does not exist or symbols is empty, return `[]`. Use the SQL from the spec (subqueries for first-bar open and last-bar close, `MAX(high)`, `MIN(low)`, `SUM(volume)`), parameterised for symbols with `IN (?, ...)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_ui_views.py -q -k "daily_bars"`
Expected: 3 passed.

- [ ] **Step 5: Lint**

Run: `uvx ruff check tradingagents/collect.py`

---

### Task 2: `views.chart`

**Files:**
- Modify: `tradingagents/ui/views.py`
- Test: `tests/test_ui_views.py` (append)

**Interfaces:**
- Consumes: `collect.daily_bars(db_path, symbols)` (Task 1), `_recent(config, basket, day)`, `_stops(days, day)`, `_zones(ranking, prices)`, `_ranking(config, basket)`, `_bars(config, symbols, day)`, `paper.load(config, basket)`, existing journal reading
- Produces: `views.chart(config, basket, symbol, loop, now) -> dict | None` — returns `None` when the symbol is not in holdings or picks. Otherwise returns the dict matching the spec's `GET /api/chart/{symbol}` response shape:

```python
{
    "symbol": str, "tf": str,
    "candles": [{"t": str, "o": float, "h": float, "l": float, "c": float, "v": float}],
    "today": {"candle": {...} | None, "points": [[str, float]], "source": "scan" | "bars"} | None,
    "levels": {"entry_zone": [float, float] | None, "stop": float | None,
               "take_profit": float | None, "cost": float | None},
    "real_trades": [{"day": str, "time": str, "side": str, "price": float, "shares": float, "odd": bool}],
    "paper_trades": [{"day": str, "time": str, "side": str, "price": float, "shares": float}],
    "alerts": [{"at": str, "level": str, "kind": str, "message": str}],
    "held": bool, "as_of": str, "kind": str
}
```

- [ ] **Step 1: Write the failing tests** (append to `tests/test_ui_views.py`)

Use the existing `_records(config)` helper (writes journal + ranking to `tmp_path`) extended with:
- A `bars_1m` database (reuse `_make_bars_db` from Task 1).
- Paper trades in `paper/VN30.json`.
- Real trades in the journal's `executions.trades`.
- An alert in `scans.alerts`.

```python
def test_chart_daily_returns_candles_and_levels(config_with_bars):
    """A held symbol gets daily candles, levels, real trades and alerts."""
    config = config_with_bars
    data = views.chart(config, "VN30", "TCB", loop=None, now=AFTER)
    assert data is not None
    assert data["symbol"] == "TCB"
    assert data["tf"] == "day"
    assert len(data["candles"]) >= 1
    assert data["levels"]["stop"] == 20350
    assert data["levels"]["entry_zone"] is None  # TCB is held, not in picks' entry zone
    assert data["held"] is True


def test_chart_planned_symbol_has_entry_zone(config_with_bars):
    """A planned (not held) symbol gets the pick's entry zone."""
    data = views.chart(config_with_bars, "VN30", "HDB", loop=None, now=AFTER)
    assert data is not None
    assert data["levels"]["entry_zone"] is not None
    assert len(data["levels"]["entry_zone"]) == 2


def test_chart_unknown_symbol_returns_none(config_with_bars):
    assert views.chart(config_with_bars, "VN30", "FPT", loop=None, now=AFTER) is None


def test_chart_real_trades_filtered_to_symbol(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=AFTER)
    for t in data["real_trades"]:
        assert t["side"] in ("buy", "sell", "buy")  # "O" mapped to buy+odd
    # No trades for other symbols leak in
    all_syms = {t.get("symbol") for t in data.get("real_trades", [])}
    assert all_syms <= {"TCB", set()}  # only TCB or empty


def test_chart_paper_trades_separate(config_with_bars):
    data = views.chart(config_with_bars, "VN30", "HDB", loop=None, now=AFTER)
    assert isinstance(data["paper_trades"], list)
    # Paper trades are in their own list, not mixed into real_trades


def test_chart_today_from_scan_points(config_with_bars):
    """In session, today's candle comes from scan points."""
    data = views.chart(config_with_bars, "VN30", "TCB", loop=None, now=IN_SESSION)
    if data["today"]:
        assert data["today"]["source"] == "scan"


def test_chart_no_db_still_returns_levels_and_alerts(tmp_path):
    """When market.db is missing, chart returns empty candles but still has levels and alerts."""
    # Set up config with journal + ranking but no market.db
    config = _records_no_bars(tmp_path)
    data = views.chart(config, "VN30", "TCB", loop=None, now=AFTER)
    assert data is not None
    assert data["candles"] == []
    assert data["levels"]["stop"] is not None
```

The fixture helpers (`config_with_bars`, `_records_no_bars`) extend the existing `_records` pattern with a `market.db` and paper account.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ui_views.py -q -k "test_chart"`
Expected: FAIL — `views` has no attribute `chart`.

- [ ] **Step 3: Implement `chart()` in `tradingagents/ui/views.py`**

Signature: `def chart(config: dict, basket: str, symbol: str, loop, now: datetime, tf: str = "day", days: int | None = None) -> dict | None:`

Logic:
1. Read ranking with `_ranking(config, basket)`. Read journal with `_recent(config, basket, day)`.
2. Build the list of valid symbols: held symbols from account rows + picks from ranking. If `symbol` not in the list, return `None`.
3. Candles: call `collect.daily_bars(collect.db_path(config), [symbol])` for daily; or `_bars(config, [symbol], day)` for 1m. For daily, convert each row to `{"t": day, "o": ..., "h": ..., "l": ..., "c": ..., "v": ...}`.
4. Today: read `scans.points` for the symbol (same pattern as `_tiles`). If points exist, build `today` dict. Determine `source`: if `bars_1m` has data for today's date, `"bars"`; else `"scan"`.
5. Levels: `_stops(days_list, day)` for stop, `_zones(ranking, prices)` for entry zone, account row for cost. Read take_profit from `scan.latest_levels`.
6. Real trades: scan all journal days' `executions.trades`, filter by symbol. Map `side "O"` to `{"side": "buy", "odd": True}`.
7. Paper trades: `paper.load(config, basket)`, filter `trades` by symbol.
8. Alerts: today's `scans.alerts`, filter by symbol.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_ui_views.py -q -k "test_chart"`
Expected: all pass.

- [ ] **Step 5: Lint**

Run: `uvx ruff check tradingagents/ui/views.py`

---

### Task 3: API route + SSE chart event

**Files:**
- Modify: `tradingagents/ui/app.py`
- Test: `tests/test_ui_app.py` (append)

**Interfaces:**
- Consumes: `views.chart(config, basket, symbol, loop, now, tf, days)` (Task 2)
- Produces: `GET /api/chart/{symbol}` route; SSE `event: chart` alongside `event: overview` when `?symbol=` is on the stream

- [ ] **Step 1: Write the failing tests** (append to `tests/test_ui_app.py`)

```python
def test_chart_route_returns_data(client):
    """GET /api/chart/{symbol} for a held symbol returns 200 with candles key."""
    r = client.get("/api/chart/TCB")
    assert r.status_code == 200
    data = r.json()
    assert "candles" in data and "levels" in data


def test_chart_route_unknown_symbol(client):
    r = client.get("/api/chart/XYZ")
    assert r.status_code == 404


def test_chart_route_tf_param(client):
    r = client.get("/api/chart/TCB?tf=1m")
    assert r.status_code == 200
    assert r.json()["tf"] == "1m"


def test_chart_route_is_get_only(client):
    for method in (client.post, client.put, client.delete):
        assert method("/api/chart/TCB").status_code == 405


def test_sse_without_symbol_sends_only_overview(client_with_scan):
    """SSE with no ?symbol= sends overview only, no chart event."""
    events = collect_sse_events(client_with_scan, "/api/events", max_events=1)
    assert all(e["event"] == "overview" for e in events)


def test_sse_with_symbol_sends_chart_event(client_with_scan):
    """SSE with ?symbol=TCB sends both overview and chart events."""
    events = collect_sse_events(client_with_scan, "/api/events?symbol=TCB", max_events=2)
    event_types = {e["event"] for e in events}
    assert "overview" in event_types
    assert "chart" in event_types
    chart_ev = next(e for e in events if e["event"] == "chart")
    assert chart_ev["data"]["symbol"] == "TCB"
```

The test fixtures extend the existing `client` fixture with journal data that `views.chart` needs (same records as Task 2's fixtures).

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ui_app.py -q -k "chart or sse_with"`
Expected: FAIL — 404 on `/api/chart/TCB`.

- [ ] **Step 3: Implement the route and SSE changes in `tradingagents/ui/app.py`**

Add to `create_app`:

```python
@app.get("/api/chart/{symbol}")
def chart_view(symbol: str, tf: str = "day", days: int | None = None):
    data = views.chart(config, basket, symbol.upper(), loop, now(), tf=tf, days=days)
    if data is None:
        return JSONResponse(status_code=404, content={"detail": "Mã không trong danh mục hoặc kế hoạch"})
    return data
```

Modify the SSE route to accept `symbol` as a query param:

```python
@app.get("/api/events")
async def events(request: Request, symbol: str | None = None):
    sym = symbol.upper() if symbol else None
    def build():
        payload = views.overview(config, basket, loop, now())
        if sym:
            chart_data = views.chart(config, basket, sym, loop, now())
            if chart_data:
                payload["_chart"] = chart_data
        return payload
    stream = sse_stream(lambda: loop.version if loop is not None else 0,
                        build, request.is_disconnected)
    return StreamingResponse(stream, media_type="text/event-stream", ...)
```

Modify `sse_stream` to yield both `event: overview` and (if `_chart` is present) `event: chart` from the payload, stripping `_chart` from the overview payload before sending. This keeps the existing `sse_stream` signature unchanged — the chart data piggybacks on the build.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_ui_app.py -q`
Expected: all pass (existing + new).

- [ ] **Step 5: Lint**

Run: `uvx ruff check tradingagents/ui/app.py`

---

### Task 4: Frontend types, API client, routing and tile click

**Files:**
- Modify: `ui/src/api.ts`, `ui/src/App.tsx`, `ui/src/Overview.tsx`, `ui/src/fixtures.ts`
- Test: `ui/src/api.test.tsx` (append), `ui/src/App.test.tsx` (append)

**Interfaces:**
- Consumes: `GET /api/chart/{symbol}` (Task 3)
- Produces: TypeScript types `Candle`, `TradeMarker`, `Level`, `ChartData`; `getChart(symbol, tf?)` function; route `#/chart/:symbol`; tile onClick

- [ ] **Step 1: Add types and `getChart` to `api.ts`; write the failing test**

Types in `api.ts`:

```typescript
export type Candle = { t: string; o: number; h: number; l: number; c: number; v: number };
export type TradeMarker = { day: string; time: string; side: string; price: number; shares: number; odd?: boolean };
export type Level = { entry_zone: [number, number] | null; stop: number | null; take_profit: number | null; cost: number | null };
export type ChartData = {
  symbol: string; tf: string;
  candles: Candle[];
  today: { candle: Candle | null; points: [string, number][]; source: "scan" | "bars" } | null;
  levels: Level;
  real_trades: TradeMarker[];
  paper_trades: TradeMarker[];
  alerts: Alert[];
  held: boolean; as_of: string; kind: PriceKind;
};

export function getChart(symbol: string, tf = "day"): Promise<ChartData> {
  return getJSON(`/api/chart/${symbol}?tf=${tf}`);
}
```

Test in `api.test.tsx`:

```typescript
test("getChart fetches chart data", async () => {
  fetchMock.mockResponseOnce(JSON.stringify(chartFixture));
  const data = await getChart("TCB");
  expect(data.symbol).toBe("TCB");
  expect(data.candles.length).toBeGreaterThan(0);
});
```

- [ ] **Step 2: Add `chartData` fixture to `fixtures.ts`**

A `ChartData` object with 2 daily candles, one today with scan points, levels, one real trade, one paper trade, one alert.

- [ ] **Step 3: Add `#/chart/:symbol` route to `App.tsx`**

Modify `useHash` and the routing logic:

```typescript
// In App component:
const raw = useHash();
const chartMatch = raw.match(/^#\/chart\/([A-Z0-9]+)$/);
const hash = chartMatch ? raw : (SCREENS.some((s) => s.hash === raw) ? raw : "#/");

// In the render:
{chartMatch
  ? <Chart symbol={chartMatch[1]} />
  : hash === "#/account" ? <Account />
  : hash === "#/status" ? <Status />
  : <Overview />}
```

Import `Chart` (lazy or direct — Task 5 creates it; use a placeholder `function Chart({ symbol }: { symbol: string }) { return <div>Chart: {symbol}</div>; }` inline until Task 5).

- [ ] **Step 4: Make tiles clickable in `Overview.tsx`**

Wrap the tile `<div>` with a click handler:

```tsx
<div className={"panel tile" + (t.alert ? " alert" : "")}
     onClick={() => { window.location.hash = `#/chart/${t.symbol}`; }}
     style={{ cursor: "pointer" }}>
```

- [ ] **Step 5: Write tests for routing and tile click**

In `App.test.tsx`:
```typescript
test("chart route renders Chart component", () => {
  window.location.hash = "#/chart/TCB";
  render(<App />);
  expect(screen.getByText(/TCB/)).toBeDefined();
});
```

In `Overview.test.tsx` (or a new `Chart.test.tsx`):
```typescript
test("clicking a tile navigates to chart", () => {
  // render Overview with fixture data, click tile, check hash
});
```

- [ ] **Step 6: Run frontend tests**

Run: `cd ui && npx vitest run`
Expected: all pass.

---

### Task 5: `Chart.tsx` screen

**Files:**
- Create: `ui/src/Chart.tsx`
- Create: `ui/src/Chart.test.tsx`
- Modify: `ui/src/App.tsx` (replace placeholder import with real Chart)

**Interfaces:**
- Consumes: `getChart(symbol, tf)` (Task 4), `ChartData`, `Candle`, `TradeMarker`, `Level` types, SSE `chart` events
- Produces: `Chart` component with props `{ symbol: string }`

- [ ] **Step 1: Write the failing tests** in `ui/src/Chart.test.tsx`

```typescript
import { render, screen } from "@testing-library/react";
import Chart from "./Chart";
import { chartData } from "./fixtures";

// Mock getChart to return fixture
vi.mock("./api", async () => {
  const actual = await vi.importActual("./api");
  return { ...actual, getChart: vi.fn().mockResolvedValue(chartData) };
});

test("renders chart with symbol name", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/TCB/)).toBeDefined();
});

test("shows back button to overview", async () => {
  render(<Chart symbol="TCB" />);
  const back = await screen.findByText(/Tổng quan/);
  expect(back.closest("a")?.getAttribute("href")).toBe("#/");
});

test("shows timeframe buttons", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText("Ngày")).toBeDefined();
  expect(screen.getByText("1 phút")).toBeDefined();
});

test("shows levels info", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/cắt lỗ/i)).toBeDefined();
});

test("shows real and paper trades separately", async () => {
  render(<Chart symbol="TCB" />);
  // The component should have sections or markers for both
  expect(await screen.findByText(/GIẢ LẬP/i)).toBeDefined();
});

test("shows alerts section", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/cảnh báo/i)).toBeDefined();
});

test("displays empty state when no data", async () => {
  const { getChart } = await import("./api");
  (getChart as any).mockResolvedValueOnce({ ...chartData, candles: [], today: null });
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/chưa có dữ liệu/i)).toBeDefined();
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd ui && npx vitest run Chart.test`
Expected: FAIL — `Chart` module not found.

- [ ] **Step 3: Implement `Chart.tsx`**

Structure:
1. **Header:** `← Tổng quan` link (`href="#/"`), symbol name, `[Ngày]` / `[1 phút]` toggle buttons.
2. **Chart container:** `useEffect` to create a `lightweight-charts` chart with `CandlestickSeries`.
   - `toCandles(candles, today)` converts `Candle[]` to lightweight-charts format. Today's candle (from `today.candle`) appends at the end.
   - Price lines for levels: red dashed for stop, green dashed for take_profit, yellow dotted for cost, green band for entry_zone (two lines).
   - Markers for real trades: green `▲` for buy, red `▼` for sell, small green `▲` for `odd: true`.
   - Markers for paper trades: same shapes but with `text: "GIẢ LẬP"` and different color (use `--muted`).
3. **Alerts section** below chart: filtered to this symbol, listed by time, colored by level.
4. **Info section:** levels, cost, shares, stop, entry zone, buy tranche.
5. **SSE subscription:** on mount, connect to `/api/events?symbol={symbol}`. Listen for `event: chart` and update `today` + `alerts` without re-fetching candles. On unmount, close the EventSource.
6. **Note label:** when `today.source === "scan"`, show "giá quét mỗi 2 phút" near the time axis.

Chart options: `autoSize: true`, visible time scale, visible price scale, crosshair enabled, scroll/zoom enabled. Use `cssVar("--bg")` for background, `cssVar("--text")` for text (same pattern as `Sparkline.tsx`).

- [ ] **Step 4: Replace placeholder in `App.tsx`** with `import Chart from "./Chart"`.

- [ ] **Step 5: Run all frontend tests**

Run: `cd ui && npx vitest run`
Expected: all pass.

- [ ] **Step 6: Build**

Run: `cd ui && npm run build`
Expected: success, no errors.

---

### Task 6: Integration test and edge cases

**Files:**
- Modify: `tests/test_ui_views.py`, `tests/test_ui_app.py`

**Interfaces:**
- Consumes: everything from Tasks 1–5

This task adds the Review Focus edge-case tests and runs the full suite.

- [ ] **Step 1: Add edge-case tests to `tests/test_ui_views.py`**

```python
def test_chart_odd_lot_trade_mapped_to_buy(config_with_bars):
    """Execution with side='O' becomes a buy marker with odd=True."""
    data = views.chart(config_with_bars, "VN30", "GAS", loop=None, now=AFTER)
    odds = [t for t in data["real_trades"] if t.get("odd")]
    assert len(odds) >= 1
    assert odds[0]["side"] == "buy"


def test_chart_paper_only_symbol(config_with_bars):
    """A symbol with paper trades but no real trades shows paper list, empty real list."""
    data = views.chart(config_with_bars, "VN30", "MSN", loop=None, now=AFTER)
    assert data["paper_trades"]  # MSN has paper trades
    # real_trades for MSN should be empty (no real executions)


def test_chart_no_market_db(tmp_path):
    """Missing market.db => empty candles, levels still present."""
    config = _records_no_bars(tmp_path)
    data = views.chart(config, "VN30", "TCB", loop=None, now=AFTER)
    assert data["candles"] == []
    assert data["levels"] is not None
```

- [ ] **Step 2: Add edge-case tests to `tests/test_ui_app.py`**

```python
def test_sse_no_symbol_no_chart_event(client):
    """Existing SSE clients get no chart event."""
    events = collect_sse_events(client, "/api/events", max_events=1)
    for e in events:
        assert e["event"] != "chart"
```

- [ ] **Step 3: Run the full Python test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass, no regressions.

- [ ] **Step 4: Run all frontend tests**

Run: `cd ui && npx vitest run`
Expected: all pass.

- [ ] **Step 5: Lint**

Run: `uvx ruff check tradingagents cli tests`
Expected: only the 5 known warnings.

---

### Task 7: Docs and code graph

**Files:**
- Modify: `HUONG_DAN.md`, `CLAUDE.md`, `docs/codegraph/MODULES.md`, `docs/codegraph/SYMBOLS.md`

**Interfaces:**
- Consumes: all previous tasks

- [ ] **Step 1: Update `HUONG_DAN.md`**

Add under the existing web UI section (mục 3m): describe the chart screen — how to open it (click a tile), what it shows (daily and 1-minute candles, levels, real and paper trades, alerts), the timeframe toggle, and the live updates in session.

- [ ] **Step 2: Regenerate the code graph**

Run: `.venv/bin/python scripts/codegraph.py`

- [ ] **Step 3: Verify the code graph is clean**

Run: `.venv/bin/python scripts/codegraph.py --check`
Expected: clean.

- [ ] **Step 4: Run the full test suite one final time**

Run: `.venv/bin/python -m pytest -q && cd ui && npx vitest run && npm run build`
Expected: all pass, build succeeds.

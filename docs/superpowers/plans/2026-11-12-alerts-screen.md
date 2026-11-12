# Alerts Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A dedicated alerts screen (`#/alerts`) showing all of today's scan alerts with filtering by symbol and level, where tapping a row opens the chart for that symbol.

**Architecture:** Frontend-only addition. A new `Alerts.tsx` component reads the same `OverviewData` already fetched by Overview (via `useOverview` hook from `api.ts`). Filters are local React state. The Overview sidebar gets a "Xem tất cả →" link. No backend changes.

**Tech Stack:** React 19, TypeScript 7, Vitest 5 (existing stack)

**Spec:** `docs/superpowers/specs/2026-11-12-alerts-screen-design.md`

## Global Constraints

- Read-only UI: no write endpoints, no POST/PUT/DELETE.
- Vietnamese user-facing labels, English code identifiers.
- Existing `Alert` type: `{ at: string; level: "action" | "watch" | "info"; symbol: string; kind: string; message: string }`.
- SSE updates via the existing `overview` event; no new events or endpoints.
- Do not touch: `tradingagents/llm_clients/`, `tradingagents/services.py`, `tests/test_services.py`, services CLI commands, `.env.example`, `default_config.py`.
- Commit only when asked.

## Review Focus

1. **Filter state survives SSE update:** when an SSE event replaces `data.alerts`, the selected level toggles and symbol chips must remain unchanged. Tested in Task 1 step 1 (`test("filters survive SSE update")`).
2. **Empty alert list after filtering:** all alerts filtered out should show "Không có cảnh báo phù hợp.", not a blank screen. Tested in Task 1 step 1.
3. **Index alerts (VNINDEX, THỊ TRƯỜNG) are not clickable:** they have no chart route, so the row must not render as a link or navigate on click. Tested in Task 1 step 1.
4. **Toggling off the last level re-enables all:** the spec says "bấm tắt mức cuối cùng thì bật lại tất cả". Tested in Task 1 step 1.
5. **"Xem tất cả" link hidden when zero alerts:** Overview must not show the link when there are no alerts. Tested in Task 2 step 1.

---

### Task 1: Alerts component with filtering and navigation

**Files:**
- Create: `ui/src/Alerts.tsx`
- Create: `ui/src/Alerts.test.tsx`

**Interfaces:**
- Consumes: `useOverview()` from `api.ts` (existing), `Alert` type from `api.ts` (existing), `overview` fixture from `fixtures.ts` (existing)
- Produces: `export default function Alerts(): JSX.Element` — used by `App.tsx` in Task 2; `export function AlertsView({ data }: { data: OverviewData }): JSX.Element` — used by tests

- [ ] **Step 1: Write the tests in `ui/src/Alerts.test.tsx`**

```typescript
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AlertsView } from "./Alerts";
import { overview } from "./fixtures";
import type { OverviewData } from "./api";

test("renders all alerts from fixture data", () => {
  render(<AlertsView data={overview} />);
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
  expect(screen.getByText(/vùng mua/)).toBeInTheDocument();
});

test("filters by level: toggling off watch hides watch alerts", async () => {
  render(<AlertsView data={overview} />);
  await userEvent.click(screen.getByRole("button", { name: /watch/ }));
  expect(screen.queryByText(/cần bán/)).not.toBeInTheDocument();
  expect(screen.getByText(/vùng mua/)).toBeInTheDocument();
});

test("toggling off the last level re-enables all", async () => {
  // Default: action + watch on, info off. Fixture has watch + info alerts.
  render(<AlertsView data={overview} />);
  // Turn off action (only watch remains)
  await userEvent.click(screen.getByRole("button", { name: /action/ }));
  // Turn off watch (none remain → all re-enable)
  await userEvent.click(screen.getByRole("button", { name: /watch/ }));
  // All three levels on again → both alerts visible
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
  expect(screen.getByText(/vùng mua/)).toBeInTheDocument();
});

test("filters by symbol chip", async () => {
  render(<AlertsView data={overview} />);
  await userEvent.click(screen.getByRole("button", { name: "TCB" }));
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
  expect(screen.queryByText(/vùng mua/)).not.toBeInTheDocument();
});

test("combined filter: symbol + level", async () => {
  // Add more alerts to fixture for this test
  const data: OverviewData = {
    ...overview,
    alerts: [
      ...overview.alerts,
      { at: "14:00", level: "action", symbol: "TCB", kind: "stop", message: "chạm cắt lỗ" },
    ],
  };
  render(<AlertsView data={data} />);
  await userEvent.click(screen.getByRole("button", { name: "TCB" }));
  await userEvent.click(screen.getByRole("button", { name: /watch/ }));
  // Only TCB action alerts remain
  expect(screen.getByText(/chạm cắt lỗ/)).toBeInTheDocument();
  expect(screen.queryByText(/cần bán/)).not.toBeInTheDocument();
});

test("clicking a listing alert navigates to its chart", async () => {
  render(<AlertsView data={overview} />);
  const row = screen.getByText(/cần bán/).closest("a");
  expect(row).toHaveAttribute("href", "#/chart/TCB");
});

test("index alerts (VNINDEX) are not clickable", () => {
  const data: OverviewData = {
    ...overview,
    alerts: [{ at: "14:00", level: "action", symbol: "VNINDEX", kind: "fall", message: "giảm −1.2% trong ngày." }],
  };
  render(<AlertsView data={data} />);
  const row = screen.getByText(/giảm/).closest("[data-testid='alert-row']");
  expect(row!.tagName).not.toBe("A");
});

test("no alerts shows empty message", () => {
  render(<AlertsView data={{ ...overview, alerts: [] }} />);
  expect(screen.getByText(/Chưa có cảnh báo hôm nay/)).toBeInTheDocument();
});

test("all filtered out shows filtered-empty message", async () => {
  const data: OverviewData = {
    ...overview,
    alerts: [{ at: "14:00", level: "info", symbol: "HDB", kind: "in_zone", message: "trong vùng mua" }],
  };
  render(<AlertsView data={data} />);
  // Default has info OFF → all filtered out
  expect(screen.getByText(/Không có cảnh báo phù hợp/)).toBeInTheDocument();
});

test("filters survive when data prop changes (SSE update)", async () => {
  const { rerender } = render(<AlertsView data={overview} />);
  await userEvent.click(screen.getByRole("button", { name: "TCB" }));
  expect(screen.queryByText(/vùng mua/)).not.toBeInTheDocument(); // HDB filtered out
  // Simulate SSE update with new data
  const updated: OverviewData = {
    ...overview,
    alerts: [...overview.alerts, { at: "14:05", level: "watch", symbol: "TCB", kind: "move", message: "biến động +1.5%." }],
  };
  rerender(<AlertsView data={updated} />);
  // TCB filter still active
  expect(screen.getByText(/biến động/)).toBeInTheDocument();
  expect(screen.queryByText(/vùng mua/)).not.toBeInTheDocument();
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd ui && npx vitest run src/Alerts.test.tsx`
Expected: FAIL (module `./Alerts` not found)

- [ ] **Step 3: Implement `Alerts.tsx`**

Export `AlertsView` (pure component receiving `data: OverviewData`) and default export `Alerts` (fetches data via `useOverview()`).

State: `levels: Set<string>` (default `new Set(["action", "watch"])`), `symbols: Set<string>` (default empty = all).

Level filter: three `<button>` elements with `aria-pressed`. On click: toggle the level; if the resulting set is empty, reset to all three.

Symbol filter: derive the list of symbols that appear in today's alerts from `data.alerts`. Render a chip per symbol. Clicking a chip toggles it in/out of `symbols`. A "Tất cả" chip clears the set.

Filtered list: `data.alerts.filter(a => levels.has(a.level) && (symbols.size === 0 || symbols.has(a.symbol)))`.

Each row: if `symbol` matches `/^[A-Z0-9]{1,10}$/` and is not `VNINDEX` / `VN30` / `THỊ TRƯỜNG`, render as `<a href="#/chart/{symbol}">` with a `↗` suffix; otherwise render as a `<div>`. Both carry `data-testid="alert-row"`. Level badge colored by class: `level-action` (red), `level-watch` (yellow), `level-info` (gray).

Footer: count of visible alerts + `as_of` from `data.scan.last_ok`.

Back link: `← Tổng quan` linking to `#/`. Escape key handler via `useEffect` navigating to `#/`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd ui && npx vitest run src/Alerts.test.tsx`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add ui/src/Alerts.tsx ui/src/Alerts.test.tsx
git commit -m "feat(ui): add Alerts screen with filtering and chart navigation"
```

---

### Task 2: Wire Alerts into App and add "Xem tất cả" to Overview

**Files:**
- Modify: `ui/src/App.tsx`
- Modify: `ui/src/Overview.tsx`
- Modify: `ui/src/App.test.tsx`
- Modify: `ui/src/Overview.test.tsx`

**Interfaces:**
- Consumes: `Alerts` default export from `ui/src/Alerts.tsx` (Task 1)
- Produces: route `#/alerts` renders the Alerts component; Overview sidebar has "Xem tất cả →" link

- [ ] **Step 1: Write failing tests**

In `ui/src/App.test.tsx`, add:

```typescript
test("alerts route renders Alerts component", () => {
  window.location.hash = "#/alerts";
  render(<App />);
  expect(screen.getByText(/Cảnh báo hôm nay/)).toBeInTheDocument();
});
```

In `ui/src/Overview.test.tsx`, add:

```typescript
test("alerts sidebar shows 'Xem tất cả' link when there are alerts", () => {
  render(<OverviewView data={overview} />);
  const link = screen.getByText(/Xem tất cả/);
  expect(link).toHaveAttribute("href", "#/alerts");
});

test("alerts sidebar hides 'Xem tất cả' link when no alerts", () => {
  render(<OverviewView data={{ ...overview, alerts: [] }} />);
  expect(screen.queryByText(/Xem tất cả/)).not.toBeInTheDocument();
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd ui && npx vitest run src/App.test.tsx src/Overview.test.tsx`
Expected: FAIL

- [ ] **Step 3: Wire `#/alerts` route in `App.tsx`**

Import `Alerts` from `./Alerts`. Add `{ hash: "#/alerts", label: "Cảnh báo" }` to `SCREENS`. In the render switch, add `hash === "#/alerts" ? <Alerts />` before the Overview fallback. The `#/alerts` route is a plain hash match (not a regex like chart).

- [ ] **Step 4: Add "Xem tất cả →" link in `Overview.tsx`**

After the alerts list (after the `data.scan.next_at` line), add:

```tsx
{data.alerts.length > 0 && <a href="#/alerts" className="muted see-all">Xem tất cả →</a>}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd ui && npx vitest run src/App.test.tsx src/Overview.test.tsx`
Expected: PASS

- [ ] **Step 6: Run the full frontend test suite**

Run: `cd ui && npx vitest run`
Expected: all tests PASS (existing + new)

- [ ] **Step 7: Commit**

```bash
git add ui/src/App.tsx ui/src/Overview.tsx ui/src/App.test.tsx ui/src/Overview.test.tsx
git commit -m "feat(ui): wire Alerts route and add 'Xem tất cả' link to Overview"
```

---

### Task 3: Styles, docs and build verification

**Files:**
- Modify: `ui/src/styles.css`
- Modify: `HUONG_DAN.md` (the alerts screen section under mục 3m)

**Interfaces:**
- Consumes: `.level-action`, `.level-watch`, `.level-info`, `.see-all`, filter chip classes from Tasks 1–2
- Produces: visual styling; no code interface

- [ ] **Step 1: Add CSS for the alerts screen in `ui/src/styles.css`**

Add rules for:
- `.alerts-screen` layout (padding, max-width matching other screens).
- `.filter-bar` with flex wrap for level toggles and symbol chips.
- Level toggle buttons: `aria-pressed="true"` gets a filled background; `aria-pressed="false"` gets an outline. Colors: action = `var(--bad)`, watch = `var(--warn, #c90)`, info = `var(--muted)`.
- Symbol chips: small rounded buttons, filled when selected.
- `.alert-row` as a block link with hover background, flex layout for at / level badge / symbol / message / arrow.
- `.level-action` / `.level-watch` / `.level-info` badge colors matching Overview's existing `.alert.action`, `.alert.watch`, `.alert.info`.
- `.see-all` link style (right-aligned, small).
- Non-clickable rows (index alerts): no hover, no arrow, default cursor.

- [ ] **Step 2: Build frontend and verify**

Run: `cd ui && npm run build`
Expected: build succeeds with no errors

- [ ] **Step 3: Update `HUONG_DAN.md`**

Under mục 3m (giao diện web), add a line about the alerts screen: "Bấm **Cảnh báo** trên thanh điều hướng hoặc **Xem tất cả →** ở Tổng quan để xem toàn bộ cảnh báo hôm nay. Lọc theo mã hoặc mức độ; bấm vào dòng cảnh báo để mở chart."

- [ ] **Step 4: Run full test suites**

Run: `cd ui && npx vitest run` and `.venv/bin/python -m pytest -q`
Expected: all frontend tests PASS, all backend tests PASS (no backend changes, but verify nothing broke)

- [ ] **Step 5: Commit**

```bash
git add ui/src/styles.css HUONG_DAN.md
git commit -m "feat(ui): style the Alerts screen and update the guide"
```

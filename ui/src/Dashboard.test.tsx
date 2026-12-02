import { render, screen, act, fireEvent } from "@testing-library/react";
import { test, expect, vi, beforeEach, afterEach } from "vitest";
import Dashboard, { DashboardView } from "./Dashboard";
import type { Overview, AccountRow } from "./api";

const TILE = {
  symbol: "TCB", held: true, price: 25000, ref: 24800, points: [],
  kind: "live" as const, as_of: "2026-11-12 10:00", stop: 23000,
  zone: [24000, 24500] as [number, number], cost: 24000, weight: 0.3,
  alert: false, action: "hold", buy_on: 0,
  entry_zone: [24000, 24500] as [number, number],
};

const OVERVIEW: Overview = {
  day: "2026-11-12", now: "2026-11-12T10:00:00",
  indices: { VNINDEX: { last: 1740, prev: 1730, change: 0.006, kind: "live", as_of: "10:00" } },
  breadth: null, width: null, world: [],
  plan: { ranked_on: "2026-11-10", stance: "neutral", exposure_pct: 80, target_pct: 80, triggers: {} },
  rerank: [],
  alerts: [{ at: "10:05", level: "watch", symbol: "TCB", kind: "stop", message: "Giá gần cắt lỗ" }],
  account: { source: "live", as_of: "10:00", capital: 500_000_000, stocks: 400_000_000, cash: 100_000_000,
    unrealized: 38_000_000, unrealized_pct: 0.071, day: 5_000_000, if_sold: 35_000_000, sell_costs: 3_000_000 },
  tiles: [TILE],
  scan: { running: true },
  tcbs: { signed_in: true, expires_at: "2026-11-13T10:00", seconds_left: 86400, expired: false },
};

const ACCOUNT_ROWS: AccountRow[] = [{
  symbol: "TCB", shares: 400, available: 400, settling: 0, cost: 24000,
  price: 25000, ref: 24800, value: 10_000_000, day: 80_000,
  unrealized: 400_000, unrealized_pct: 0.04, weight: 0.3, stop: 23000,
  at_stop: -800_000, zone: [24000, 24500],
}];

test("dashboard shows holdings table with stop", () => {
  render(<DashboardView overview={OVERVIEW} accountRows={ACCOUNT_ROWS} />);
  expect(screen.getByText("TCB")).toBeInTheDocument();
  expect(screen.getByText(/23.000/)).toBeInTheDocument();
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

test("null action renders stop only", () => {
  const ov = { ...OVERVIEW, tiles: [{ ...TILE, action: null, buy_on: null }] };
  render(<DashboardView overview={ov} accountRows={ACCOUNT_ROWS} />);
  expect(screen.getByText(/23.000/)).toBeInTheDocument();
});

// ---- deep links (t39) ----
let mockState: { data: Overview | null; error: string | null } = { data: null, error: null };
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return {
    ...real,
    useOverview: () => mockState,
    getJSON: () => Promise.resolve({ rows: [] }),
  };
});

const TILE2 = { ...TILE, symbol: "FPT" };
const OV2: Overview = { ...OVERVIEW, tiles: [TILE, TILE2] };
const scroll = vi.fn();

function go(hash: string) {
  window.location.hash = hash;
}
async function show(hash: string, data: Overview | null = OV2, error: string | null = null) {
  go(hash);
  mockState = { data, error };
  const r = render(<Dashboard />);
  await act(async () => {});
  return r;
}
const marked = () => Array.from(document.querySelectorAll(".deep-target"));

beforeEach(() => {
  vi.useFakeTimers();
  scroll.mockClear();
  Element.prototype.scrollIntoView = scroll;
  go("");
});
afterEach(() => { vi.useRealTimers(); go(""); });

test("markup: data attributes, labels, no default tabindex", async () => {
  await show("#/");
  const t = document.querySelector(".dashboard-table")!;
  expect(t).toHaveAttribute("data-section", "holdings");
  expect(t).toHaveAttribute("aria-label", "Danh mục");
  expect(document.querySelector(".dashboard-alerts")).toHaveAttribute("data-section", "alerts");
  expect(document.querySelector(".dashboard-market")).toHaveAttribute("data-section", "market");
  expect(document.querySelector("tr[data-symbol='FPT']")).not.toBeNull();
  expect(document.querySelector("[tabindex]")).toBeNull();
});

test.each([["holdings", ".dashboard-table"], ["alerts", ".dashboard-alerts"], ["market", ".dashboard-market"]])(
  "section=%s is highlighted and focused", async (s, sel) => {
    await show(`#/?section=${s}`);
    const el = document.querySelector(sel)!;
    expect(marked()).toEqual([el]);
    expect(el).toHaveAttribute("tabindex", "-1");
    expect(el).toHaveFocus();
    expect(scroll).toHaveBeenCalledTimes(1);
    act(() => { vi.advanceTimersByTime(2500); });
    expect(marked()).toHaveLength(0);
  });

test("symbol matches case-insensitively and row click still opens the chart", async () => {
  await show("#/?symbol=fpt");
  const row = document.querySelector("tr[data-symbol='FPT']")!;
  expect(marked()).toEqual([row]);
  expect(row).toHaveFocus();
  fireEvent.click(row);
  expect(window.location.hash).toBe("#/chart/FPT");
});

test("valid symbol wins over valid section; invalid symbol falls back to section", async () => {
  const r = await show("#/?symbol=FPT&section=alerts");
  expect(marked()).toEqual([document.querySelector("tr[data-symbol='FPT']")]);
  r.unmount();
  await show("#/?symbol=ZZZ&section=alerts");
  expect(marked()).toEqual([document.querySelector(".dashboard-alerts")]);
});

test.each(["#/", "#/?foo=bar", "#/?symbol=ZZZ", "#/?symbol=", "#/?section=foo", "#/?section=HOLDINGS", "#/?section=%E0%A4%A"])(
  "%s highlights nothing", async (h) => {
    await show(h);
    expect(marked()).toHaveLength(0);
    expect(scroll).not.toHaveBeenCalled();
  });

test("nothing happens while loading or on error", async () => {
  const r = await show("#/?section=alerts", null);
  expect(scroll).not.toHaveBeenCalled();
  r.unmount();
  await show("#/?section=alerts", null, "boom");
  expect(scroll).not.toHaveBeenCalled();
});

test("applies after the overview loads, once; refresh does not re-highlight", async () => {
  go("#/?section=alerts");
  mockState = { data: null, error: null };
  const r = render(<Dashboard />);
  await act(async () => {});
  expect(scroll).not.toHaveBeenCalled();
  mockState = { data: OV2, error: null };
  r.rerender(<Dashboard />);
  expect(scroll).toHaveBeenCalledTimes(1);
  act(() => { vi.advanceTimersByTime(2500); });
  mockState = { data: { ...OV2, now: "later" }, error: null };
  r.rerender(<Dashboard />);
  expect(scroll).toHaveBeenCalledTimes(1);
  expect(marked()).toHaveLength(0);
});

test("same-screen hashchange moves the highlight", async () => {
  await show("#/?section=alerts");
  const alerts = document.querySelector(".dashboard-alerts")!;
  expect(marked()).toEqual([alerts]);
  act(() => { go("#/?section=market"); window.dispatchEvent(new HashChangeEvent("hashchange")); });
  expect(alerts).not.toHaveClass("deep-target");
  expect(marked()).toEqual([document.querySelector(".dashboard-market")]);
});

test("unmount cancels the highlight", async () => {
  const r = await show("#/?section=alerts");
  const alerts = document.querySelector(".dashboard-alerts")!;
  r.unmount();
  expect(alerts).not.toHaveClass("deep-target");
});

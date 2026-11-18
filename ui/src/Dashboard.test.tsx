import { render, screen } from "@testing-library/react";
import { test, expect } from "vitest";
import { DashboardView } from "./Dashboard";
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

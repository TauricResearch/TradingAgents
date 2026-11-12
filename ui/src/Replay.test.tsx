import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { test, expect, vi } from "vitest";
import { ReplayView } from "./Replay";
import type { ReplaySnapshot } from "./api";

const idle: ReplaySnapshot = {
  status: "idle", speed: 1, day_index: 0, days: [],
  current_day: "", equity_curve: [], positions: [], trades: [], alerts: [], decisions: [],
  stats: { capital: 10_000_000, equity: 10_000_000, return_pct: 0, vn30_pct: 0, alpha: 0, max_drawdown: 0 },
};

const done: ReplaySnapshot = {
  ...idle, status: "done", days: ["2026-10-01", "2026-10-02"],
  day_index: 1, current_day: "2026-10-02",
  equity_curve: [
    { day: "2026-10-01", equity: 10_000_000, cash: 8_000_000, vn30_benchmark: 10_000_000 },
    { day: "2026-10-02", equity: 10_200_000, cash: 7_500_000, vn30_benchmark: 10_100_000 },
  ],
  positions: [{ symbol: "HDB", shares: 100, cost: 22000, price: 22500 }],
  trades: [{ day: "2026-10-01", symbol: "HDB", side: "buy", shares: 100, price: 22000, time: "09:16" }],
  stats: { capital: 10_000_000, equity: 10_200_000, return_pct: 2, vn30_pct: 1, alpha: 1, max_drawdown: 0.5 },
};

test("idle state shows start button and disclaimer", () => {
  render(<ReplayView data={idle} onAction={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Bắt đầu/ })).toBeInTheDocument();
  expect(screen.getByText(/tham khảo/)).toBeInTheDocument();
});

test("done state shows equity stats and positions", () => {
  render(<ReplayView data={done} onAction={vi.fn()} />);
  expect(screen.getByText(/\+2,0%/)).toBeInTheDocument();
  expect(screen.getAllByText("HDB").length).toBeGreaterThanOrEqual(1);
  expect(screen.getAllByText("100").length).toBeGreaterThanOrEqual(1);
});

test("running state shows pause button", () => {
  const running: ReplaySnapshot = { ...done, status: "running" };
  render(<ReplayView data={running} onAction={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Dừng tạm/ })).toBeInTheDocument();
});

test("clicking start calls onAction", async () => {
  const onAction = vi.fn();
  render(<ReplayView data={idle} onAction={onAction} />);
  await userEvent.click(screen.getByRole("button", { name: /Bắt đầu/ }));
  expect(onAction).toHaveBeenCalledWith("start", expect.any(Object));
});

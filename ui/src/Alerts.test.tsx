import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AlertsView } from "./Alerts";
import { overview } from "./fixtures";
import type { Overview } from "./api";

test("renders all non-info alerts from fixture data (default: action+watch on)", () => {
  render(<AlertsView data={overview} />);
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
  // info alert hidden by default
  expect(screen.queryByText(/vùng mua/)).not.toBeInTheDocument();
});

test("toggling info on shows info alerts", async () => {
  render(<AlertsView data={overview} />);
  await userEvent.click(screen.getByRole("button", { name: /info/ }));
  expect(screen.getByText(/vùng mua/)).toBeInTheDocument();
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
});

test("toggling off watch hides watch alerts", async () => {
  render(<AlertsView data={overview} />);
  await userEvent.click(screen.getByRole("button", { name: /watch/ }));
  // watch alert (cần bán) hidden
  expect(screen.queryByText(/cần bán/)).not.toBeInTheDocument();
});

test("toggling off the last level re-enables all", async () => {
  render(<AlertsView data={overview} />);
  // Default: action + watch on. Turn off action, then watch.
  await userEvent.click(screen.getByRole("button", { name: /action/ }));
  await userEvent.click(screen.getByRole("button", { name: /watch/ }));
  // All re-enabled → both alerts visible (including info now)
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
  expect(screen.getByText(/vùng mua/)).toBeInTheDocument();
});

test("filters by symbol chip", async () => {
  render(<AlertsView data={overview} />);
  // Turn on info so HDB alert is visible first
  await userEvent.click(screen.getByRole("button", { name: /info/ }));
  await userEvent.click(screen.getByRole("button", { name: "TCB" }));
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
  expect(screen.queryByText(/vùng mua/)).not.toBeInTheDocument();
});

test("combined filter: symbol + level", async () => {
  const data: Overview = {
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

test("clicking a listing alert navigates to its chart", () => {
  render(<AlertsView data={overview} />);
  const row = screen.getByText(/cần bán/).closest("a");
  expect(row).toHaveAttribute("href", "#/chart/TCB");
});

test("index alerts (VNINDEX) are not clickable", () => {
  const data: Overview = {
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

test("all filtered out shows filtered-empty message", () => {
  const data: Overview = {
    ...overview,
    alerts: [{ at: "14:00", level: "info", symbol: "HDB", kind: "in_zone", message: "trong vùng mua" }],
  };
  render(<AlertsView data={data} />);
  // Default has info OFF → all filtered out
  expect(screen.getByText(/Không có cảnh báo phù hợp/)).toBeInTheDocument();
});

test("filters survive when data prop changes (SSE update)", async () => {
  const { rerender } = render(<AlertsView data={overview} />);
  // Enable info to see HDB, then filter to TCB only
  await userEvent.click(screen.getByRole("button", { name: /info/ }));
  await userEvent.click(screen.getByRole("button", { name: "TCB" }));
  expect(screen.queryByText(/vùng mua/)).not.toBeInTheDocument(); // HDB filtered out
  // Simulate SSE update
  const updated: Overview = {
    ...overview,
    alerts: [...overview.alerts, { at: "14:05", level: "watch", symbol: "TCB", kind: "move", message: "biến động +1.5%." }],
  };
  rerender(<AlertsView data={updated} />);
  // TCB filter still active
  expect(screen.getByText(/biến động/)).toBeInTheDocument();
  expect(screen.queryByText(/vùng mua/)).not.toBeInTheDocument();
});

import { render, screen } from "@testing-library/react";
import { beforeEach, test, expect, vi } from "vitest";
import App from "./App";

vi.mock("./Dashboard", () => ({ default: () => <div>Dashboard screen</div> }));
vi.mock("./Control", () => ({ default: () => <div>Control screen</div> }));
vi.mock("./Replay", () => ({ default: () => <div>Backtest screen</div> }));
vi.mock("./StatusBar", () => ({ default: () => <div data-testid="statusbar">status</div> }));
vi.mock("./Account", () => ({ default: () => <div>Account screen</div> }));
vi.mock("./Chart", () => ({ default: ({ symbol }: { symbol: string }) => <h1>{symbol}</h1> }));

beforeEach(() => { window.location.hash = "#/"; });

test("3 tabs in nav: Dashboard, Điều khiển, Backtest", () => {
  render(<App />);
  expect(screen.getByText("Dashboard")).toBeInTheDocument();
  expect(screen.getByText("Điều khiển")).toBeInTheDocument();
  expect(screen.getByText("Backtest")).toBeInTheDocument();
  expect(screen.queryByText("Tổng quan")).toBeNull();
  expect(screen.queryByText("Trạng thái")).toBeNull();
  expect(screen.queryByText("Báo cáo")).toBeNull();
});

test("statusbar is rendered", () => {
  render(<App />);
  expect(screen.getByTestId("statusbar")).toBeInTheDocument();
});

test("old hash #/status redirects to #/control", () => {
  window.location.hash = "#/status";
  render(<App />);
  expect(window.location.hash).toBe("#/control");
});

test("old hash #/alerts redirects to #/", () => {
  window.location.hash = "#/alerts";
  render(<App />);
  expect(window.location.hash).toBe("#/");
});

test("old hash #/reports redirects to #/control", () => {
  window.location.hash = "#/reports";
  render(<App />);
  expect(window.location.hash).toBe("#/control");
});

test("#/account still works as hidden route", () => {
  window.location.hash = "#/account";
  render(<App />);
  expect(screen.getByText("Account screen")).toBeInTheDocument();
});

test("chart route renders Chart component", () => {
  window.location.hash = "#/chart/TCB";
  render(<App />);
  expect(screen.getByRole("heading", { name: "TCB" })).toBeInTheDocument();
});

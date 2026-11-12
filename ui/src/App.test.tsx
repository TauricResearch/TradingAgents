import { render, screen } from "@testing-library/react";
import { beforeEach, test, expect, vi } from "vitest";
import App from "./App";

vi.mock("./Overview", () => ({ default: () => { throw new Error("boom"); } }));
vi.mock("./Alerts", () => ({ default: () => <div>Cảnh báo hôm nay</div> }));
vi.mock("./Replay", () => ({ default: () => <div>Backtest screen</div> }));

test("a screen that throws leaves the nav and a plain message", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.spyOn(console, "warn").mockImplementation(() => {});
  render(<App />);
  expect(screen.getByText(/Có lỗi khi hiển thị trang này/)).toBeInTheDocument();
  expect(screen.getByRole("navigation")).toBeInTheDocument();
  expect(screen.getByText("Tài khoản")).toBeInTheDocument();
});

test("chart route renders Chart component", () => {
  window.location.hash = "#/chart/TCB";
  render(<App />);
  expect(screen.getByRole("heading", { name: "TCB" })).toBeInTheDocument();
});

test("alerts route renders Alerts component", () => {
  window.location.hash = "#/alerts";
  render(<App />);
  expect(screen.getByText(/Cảnh báo hôm nay/)).toBeInTheDocument();
});

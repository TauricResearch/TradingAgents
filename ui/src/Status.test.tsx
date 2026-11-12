import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { test, expect, vi } from "vitest";
import { StatusView } from "./Status";
import type { Status as Data, RunStatus } from "./api";

const statusData: Data = {
  scan: { running: false },
  tcbs: { signed_in: false, expires_at: null, seconds_left: null, expired: false },
  docgraph: { configured: false, url: null },
  collect: null,
};

const idle: RunStatus = { status: "idle", command: null, started_at: null, finished_at: null, error: null };

test("run panel shows three buttons", () => {
  render(<StatusView data={statusData} run={idle} onRun={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Morning/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Evening/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Collect/ })).toBeInTheDocument();
});

test("morning button calls onRun with confirm", async () => {
  const onRun = vi.fn();
  window.confirm = vi.fn(() => true);
  render(<StatusView data={statusData} run={idle} onRun={onRun} />);
  await userEvent.click(screen.getByRole("button", { name: /Morning/ }));
  expect(window.confirm).toHaveBeenCalled();
  expect(onRun).toHaveBeenCalledWith("morning");
});

test("morning button does nothing on cancel", async () => {
  const onRun = vi.fn();
  window.confirm = vi.fn(() => false);
  render(<StatusView data={statusData} run={idle} onRun={onRun} />);
  await userEvent.click(screen.getByRole("button", { name: /Morning/ }));
  expect(window.confirm).toHaveBeenCalled();
  expect(onRun).not.toHaveBeenCalled();
});

test("collect button calls onRun without confirm", async () => {
  const onRun = vi.fn();
  window.confirm = vi.fn(() => true);
  render(<StatusView data={statusData} run={idle} onRun={onRun} />);
  await userEvent.click(screen.getByRole("button", { name: /Collect/ }));
  expect(window.confirm).not.toHaveBeenCalled();
  expect(onRun).toHaveBeenCalledWith("collect");
});

test("buttons are disabled while running", () => {
  const running: RunStatus = { status: "running", command: "morning", started_at: "12:00", finished_at: null, error: null };
  render(<StatusView data={statusData} run={running} onRun={vi.fn()} />);
  expect(screen.getByRole("button", { name: /Morning/ })).toBeDisabled();
  expect(screen.getByRole("button", { name: /Evening/ })).toBeDisabled();
  expect(screen.getByRole("button", { name: /Collect/ })).toBeDisabled();
});

test("done state shows finished time", () => {
  const done: RunStatus = { status: "done", command: "morning", started_at: "12:00", finished_at: "12:05", error: null };
  render(<StatusView data={statusData} run={done} onRun={vi.fn()} />);
  expect(screen.getByText(/12:05/)).toBeInTheDocument();
});

test("error state shows error message", () => {
  const err: RunStatus = { status: "error", command: "evening", started_at: "12:00", finished_at: "12:01", error: "token expired" };
  render(<StatusView data={statusData} run={err} onRun={vi.fn()} />);
  expect(screen.getByText(/token expired/)).toBeInTheDocument();
});

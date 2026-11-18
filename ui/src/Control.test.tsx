import { render, screen, fireEvent } from "@testing-library/react";
import { beforeEach, test, expect, vi } from "vitest";
import { ControlView } from "./Control";
import type { Status, RunStatus, RunLog, Report, TreeNode } from "./api";

beforeEach(() => { vi.spyOn(window, "confirm").mockReturnValue(true); });

const STATUS: Status = {
  scan: { running: true },
  tcbs: { signed_in: true, expired: false, expires_at: "2026-11-13T10:00", seconds_left: 86400 },
  docgraph: { configured: false, url: null },
  collect: null,
};
const IDLE_RUN: RunStatus = { status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null };

test("control shows run buttons", () => {
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]} hasApiKey={true} />);
  const buttons = screen.getAllByRole("button");
  const labels = buttons.map((b) => b.textContent);
  expect(labels).toContain("Morning");
  expect(labels).toContain("Evening");
  expect(labels).toContain("Collect");
});

test("control shows OTP banner when TCBS expired", () => {
  const expired = { ...STATUS, tcbs: { ...STATUS.tcbs, expired: true, signed_in: false } };
  render(<ControlView status={expired} run={IDLE_RUN} reports={[]} hasApiKey={true} />);
  expect(screen.getByPlaceholderText("······")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Đăng nhập/ })).toBeInTheDocument();
});

test("no OTP banner when signed in", () => {
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]} hasApiKey={true} />);
  expect(screen.queryByPlaceholderText("······")).toBeNull();
});

test("OTP banner shows when not signed in (even if not expired)", () => {
  const notSignedIn = { ...STATUS, tcbs: { ...STATUS.tcbs, signed_in: false, expired: false } };
  render(<ControlView status={notSignedIn} run={IDLE_RUN} reports={[]} hasApiKey={true} />);
  expect(screen.getByPlaceholderText("······")).toBeInTheDocument();
  expect(screen.getByText(/Chưa đăng nhập TCBS/)).toBeInTheDocument();
});

test("no-api-key message when has_api_key is false and expired", () => {
  const expired = { ...STATUS, tcbs: { ...STATUS.tcbs, expired: true, signed_in: false } };
  render(<ControlView status={expired} run={IDLE_RUN} reports={[]} hasApiKey={false} />);
  expect(screen.getByText(/API key/)).toBeInTheDocument();
});

test("control shows streaming log when running", () => {
  const running: RunStatus = { ...IDLE_RUN, status: "running", command: "morning" };
  const log: RunLog = { lines: ["Loading...", "Done"], total: 2 };
  render(<ControlView status={STATUS} run={running} log={log} reports={[]} hasApiKey={true} />);
  expect(screen.getByText(/Loading\.\.\./)).toBeInTheDocument();
});

test("control shows report content when selected", () => {
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]} hasApiKey={true} reportContent="# Hello" />);
  expect(screen.getByText("Hello")).toBeInTheDocument();
});

test("control shows report list with filter chips", () => {
  const reports: Report[] = [{ filename: "f.md", name: "f.md", type: "morning", date: "12/11", ticker: null, basket: "VN30", is_dir: false }];
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={reports} hasApiKey={true} />);
  expect(screen.getByText("VN30")).toBeInTheDocument();
  expect(screen.getByText("Tất cả")).toBeInTheDocument();
});

test("control shows tree when directory report selected", () => {
  const tree: TreeNode[] = [
    { type: "file", name: "_index.md", path: "_index.md" },
    { type: "dir", name: "1_holdings", path: "1_holdings", children: [
      { type: "file", name: "TCB.md", path: "1_holdings/TCB.md" },
      { type: "file", name: "HDB.md", path: "1_holdings/HDB.md" },
    ]},
  ];
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]} hasApiKey={true} reportTree={tree} reportContent="# Index" />);
  expect(screen.getByText("TCB.md")).toBeInTheDocument();
  expect(screen.getByText("HDB.md")).toBeInTheDocument();
});

test("control shows flat content for old md report", () => {
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]} hasApiKey={true} reportTree={undefined} reportContent="# Old" />);
  expect(screen.queryByText("TCB.md")).not.toBeInTheDocument();
  expect(document.querySelector(".markdown-body")).toBeInTheDocument();
});

test("clicking tree file calls onSelectFile", () => {
  const onSelectFile = vi.fn();
  const tree: TreeNode[] = [
    { type: "dir", name: "1_holdings", path: "1_holdings", children: [
      { type: "file", name: "TCB.md", path: "1_holdings/TCB.md" },
    ]},
  ];
  render(<ControlView status={STATUS} run={IDLE_RUN} reports={[]} hasApiKey={true} reportTree={tree} onSelectFile={onSelectFile} />);
  fireEvent.click(screen.getByText("TCB.md"));
  expect(onSelectFile).toHaveBeenCalledWith("1_holdings/TCB.md");
});

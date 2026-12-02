import { act, render, screen, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, test, expect, vi } from "vitest";
import Control, { ControlView } from "./Control";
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

describe("opening a report from #/control?report=<name>", () => {
  const report = (name: string, over: Partial<Report> = {}): Report =>
    ({ filename: name, name, type: "morning", date: "06/11", ticker: name, basket: null, is_dir: false, ...over });
  const SPACED = "VN30 basket/2026-11-06 10-00.md";
  const LIST = [report("a.md"), report(SPACED, { type: "research" }), report("dir_run", { is_dir: true })];
  const IDLE_TEXT = "Sẵn sàng. Bấm Morning hoặc Evening để bắt đầu.";

  let reportList: Report[];
  let runStatus: RunStatus;
  let holdList: boolean;
  let releaseList: () => void;
  let urls: string[];
  const scroll = vi.fn();

  const body = (url: string): unknown => {
    if (url === "/api/status") return STATUS;
    if (url === "/api/run") return runStatus;
    if (url === "/api/reports") return reportList;
    if (url.startsWith("/api/run")) return { lines: [], total: 0 };
    if (url.endsWith("/tree")) return [{ type: "file", name: "_index.md", path: "_index.md" }];
    if (url.startsWith("/api/reports/")) return { content: `Body of ${decodeURIComponent(url.split("/")[3])}` };
    return { has_api_key: true };
  };

  beforeEach(() => {
    reportList = LIST;
    runStatus = IDLE_RUN;
    holdList = false;
    urls = [];
    scroll.mockClear();
    Element.prototype.scrollIntoView = scroll;
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      urls.push(url);
      const res = { ok: true, status: 200, json: () => Promise.resolve(body(url)) } as Response;
      if (url === "/api/reports" && holdList) return new Promise<Response>((ok) => { releaseList = () => ok(res); });
      return Promise.resolve(res);
    }));
  });
  afterEach(() => {
    delete (Element.prototype as Partial<Element>).scrollIntoView;
    vi.useRealTimers();
    vi.unstubAllGlobals();
    window.location.hash = "";
  });

  const open = async (hash: string) => {
    window.location.hash = hash;
    render(<Control />);
    await act(async () => {});
  };
  const go = (hash: string) => act(async () => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  const markedRows = () => [...document.querySelectorAll(".report-item-active, .report-item[aria-current]")];
  const row = (name: string) => screen.getByText(name).closest(".report-item") as HTMLElement;
  const expectSelected = (name: string) => {
    expect(markedRows()).toEqual([row(name)]);
    expect(row(name)).toHaveClass("report-item-active");
    expect(row(name)).toHaveAttribute("aria-current", "true");
  };

  test("selects a listed report, loads it, marks and reveals its row without moving focus", async () => {
    await open("#/control?report=a.md");
    expect(await screen.findByText("Body of a.md")).toBeInTheDocument();
    expectSelected("a.md");
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith({ block: "nearest" });
    expect(scroll.mock.contexts[0]).toBe(row("a.md"));
    expect(document.activeElement).toBe(document.body);
    expect(document.querySelector("[aria-live]")).toBeNull();
    expect(screen.getByRole("button", { name: "Tất cả" })).toHaveClass("chip-active");
  });

  test("waits for the report list before selecting", async () => {
    holdList = true;
    await open("#/control?report=a.md");
    expect(screen.getByText(IDLE_TEXT)).toBeInTheDocument();
    expect(urls.filter((u) => u.startsWith("/api/reports/"))).toEqual([]);
    await act(async () => { releaseList(); });
    expect(await screen.findByText("Body of a.md")).toBeInTheDocument();
    expectSelected("a.md");
  });

  test("decodes a name with spaces and '/'", async () => {
    await open(`#/control?report=${encodeURIComponent(SPACED)}`);
    expect(window.location.hash).toContain("%20");
    expect(window.location.hash).toContain("%2F");
    expect(await screen.findByText(`Body of ${SPACED}`)).toBeInTheDocument();
    expectSelected(SPACED);
  });

  test("a directory report opens its tree and full view", async () => {
    await open("#/control?report=dir_run");
    expect(await screen.findByText("Body of dir_run")).toBeInTheDocument();
    expect(screen.getByText("_index.md")).toBeInTheDocument();
    expect(urls).toContain("/api/reports/dir_run/full");
    expectSelected("dir_run");
  });

  test.each(["#/control?report=missing.md", "#/control?report=", "#/control?report=%E0", "#/control"])(
    "%s selects nothing and shows no error", async (hash) => {
      await open(hash);
      expect(screen.getByText("a.md")).toBeInTheDocument();
      expect(markedRows()).toEqual([]);
      expect(screen.getByText(IDLE_TEXT)).toBeInTheDocument();
      expect(document.querySelector(".banner")).toBeNull();
      expect(urls.filter((u) => u.startsWith("/api/reports/"))).toEqual([]);
      expect(scroll).not.toHaveBeenCalled();
    });

  test("works where scrollIntoView does not exist", async () => {
    delete (Element.prototype as Partial<Element>).scrollIntoView;
    await open("#/control?report=a.md");
    expect(await screen.findByText("Body of a.md")).toBeInTheDocument();
  });

  test("a hash change selects the new report; plain #/control and clicks keep things as they are", async () => {
    await open("#/control?report=a.md");
    await go("#/control?report=dir_run");
    expect(await screen.findByText("Body of dir_run")).toBeInTheDocument();
    expectSelected("dir_run");
    await go("#/control");
    expectSelected("dir_run");
    expect(screen.getByText("Body of dir_run")).toBeInTheDocument();
    await go("#/control?report=a.md");
    expectSelected("a.md");
    fireEvent.click(row(SPACED));
    expect(await screen.findByText(`Body of ${SPACED}`)).toBeInTheDocument();
    expectSelected(SPACED);
    expect(window.location.hash).toBe("#/control?report=a.md");
  });

  test("a finished run still selects run.report, and the list reload does not re-apply the link", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    runStatus = { ...IDLE_RUN, status: "running", command: "morning" };
    await open("#/control?report=a.md");
    reportList = [...LIST, report("new.md")];
    runStatus = { ...IDLE_RUN, status: "done", command: "morning", report: "new.md" };
    await act(async () => { vi.advanceTimersByTime(2_000); });
    await waitFor(() => expectSelected("new.md"));
    expect(urls.filter((u) => u === "/api/reports")).toHaveLength(2);
  });
});

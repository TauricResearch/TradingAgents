import { render, screen, fireEvent, waitFor, act, cleanup, within } from "@testing-library/react";
import { beforeEach, afterEach, describe, test, expect, vi } from "vitest";
import Control from "./Control";
import * as api from "./api";
import type { Status, RunStatus, Report } from "./api";

vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return {
    ...real,
    getJSON: vi.fn(), getRun: vi.fn(), getRunLog: vi.fn(), getReports: vi.fn(), getReportContent: vi.fn(),
    getReportTree: vi.fn(), getReportFull: vi.fn(), getReportFile: vi.fn(), getLoginReady: vi.fn(),
  };
});

const STATUS: Status = {
  scan: { running: true },
  tcbs: { signed_in: true, expired: false, expires_at: "2026-11-13T10:00", seconds_left: 86400 },
  docgraph: { configured: false, url: null },
  collect: null,
};
const IDLE_RUN: RunStatus = { status: "idle", command: null, started_at: null, finished_at: null, error: null, report: null };
const m = (f: unknown) => f as ReturnType<typeof vi.fn>;
const REPORTS: Report[] = [
  { filename: "a.md", name: "a.md", type: "morning", date: "12/11", ticker: null, basket: "VN30", is_dir: false },
  { filename: "b.md", name: "b.md", type: "ranking", date: "11/11", ticker: null, basket: "HOSE", is_dir: false },
];
const SIGNED_OUT: Status = { ...STATUS, tcbs: { ...STATUS.tcbs, signed_in: false, expired: false } };
let scroll: ReturnType<typeof vi.fn>;

function setup(hash: string, status: Status = STATUS, reports: Report[] | Error = REPORTS) {
  window.location.hash = hash;
  m(api.getJSON).mockResolvedValue(status);
  m(api.getRun).mockResolvedValue(IDLE_RUN);
  m(api.getRunLog).mockResolvedValue({ lines: [], total: 0 });
  m(api.getLoginReady).mockResolvedValue({ has_api_key: true });
  if (reports instanceof Error) m(api.getReports).mockRejectedValue(reports);
  else m(api.getReports).mockResolvedValue(reports);
  m(api.getReportContent).mockResolvedValue({ content: "# Nội dung" });
  return render(<Control />);
}
const marked = () => Array.from(document.querySelectorAll(".deep-target"));
const chip = (name: string) => within(document.querySelector(".reports-filters") as HTMLElement).getByRole("button", { name });

describe("control deep links", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll as unknown as typeof Element.prototype.scrollIntoView;
  });
  afterEach(() => { cleanup(); vi.useRealTimers(); window.location.hash = ""; });

  test("AC-8 report opens and loads its content, row revealed (t38), no focus", async () => {
    setup("#/control?report=b.md");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("b.md"));
    expect(await screen.findByText("Nội dung")).toBeInTheDocument();
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(1));
    expect(document.activeElement).toBe(document.body);
  });

  test("AC-8 directory report loads tree and full", async () => {
    m(api.getReportTree).mockResolvedValue([]);
    m(api.getReportFull).mockResolvedValue({ content: "full" });
    setup("#/control?report=d", STATUS, [{ ...REPORTS[0], name: "d", is_dir: true }]);
    await waitFor(() => expect(api.getReportTree).toHaveBeenCalledWith("d"));
    expect(api.getReportFull).toHaveBeenCalledWith("d");
  });

  test.each(["#/control?report=nope", "#/control?report=", "#/control"])("AC-9 %s selects nothing", async (h) => {
    setup(h);
    await screen.findByText("VN30");
    expect(api.getReportContent).not.toHaveBeenCalled();
    expect(screen.getByText(/Sẵn sàng/)).toBeInTheDocument();
    expect(document.querySelector(".banner")).toBeNull();
  });

  test("AC-9 reports list error selects nothing", async () => {
    setup("#/control?report=a.md", STATUS, new Error("x"));
    await screen.findByRole("group", { name: "Chạy lệnh" });
    expect(api.getReportContent).not.toHaveBeenCalled();
  });

  test("AC-10/19 refreshes do not reselect, re-filter or re-highlight", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    setup("#/control?report=a.md&filter=ranking&section=run");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(1));
    fireEvent.click(chip("Morning"));
    fireEvent.click(await screen.findByText("VN30")); // the user picks a.md; then another
    fireEvent.click(chip("Ranking"));
    fireEvent.click(await screen.findByText("HOSE")); // b.md selected by the user
    m(api.getReportContent).mockClear();
    const calls = m(api.getJSON).mock.calls.length;
    await act(async () => { await vi.advanceTimersByTimeAsync(31_000); });
    expect(m(api.getJSON).mock.calls.length).toBeGreaterThan(calls);
    expect(api.getReportContent).not.toHaveBeenCalled();
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(chip("Ranking").className).toContain("chip-active");
  });

  test("AC-11 filter preselects chip and list", async () => {
    setup("#/control?filter=ranking");
    await screen.findByText("HOSE");
    expect(chip("Ranking").className).toContain("chip-active");
    expect(screen.queryByText("VN30")).toBeNull();
    expect(scroll).not.toHaveBeenCalled();
  });

  test.each(["foo", "", "Morning"])("AC-12 invalid filter %j keeps all", async (v) => {
    setup(`#/control?filter=${v}`);
    await screen.findByText("VN30");
    expect(chip("Tất cả").className).toContain("chip-active");
    expect(screen.getByText("HOSE")).toBeInTheDocument();
  });

  test("AC-13 chips still clickable", async () => {
    setup("#/control?filter=ranking");
    await screen.findByText("HOSE");
    fireEvent.click(chip("Morning"));
    expect(chip("Morning").className).toContain("chip-active");
    expect(chip("Ranking").className).not.toContain("chip-active");
    expect(screen.getByText("VN30")).toBeInTheDocument();
  });

  test.each([["run", ".control-buttons"], ["reports", ".control-reports"]])("AC-14/15 section=%s", async (v, sel) => {
    setup(`#/control?section=${v}`);
    await waitFor(() => expect(marked()).toHaveLength(1));
    const el = document.querySelector(sel)!;
    expect(marked()[0]).toBe(el);
    expect(document.activeElement).toBe(el);
    expect(el.getAttribute("tabindex")).toBe("-1");
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(el.getAttribute("aria-label")).toBeTruthy();
  });

  test("AC-16 login highlighted when banner visible, labelled by warning", async () => {
    setup("#/control?section=login", SIGNED_OUT);
    await waitFor(() => expect(marked()).toHaveLength(1));
    const el = document.querySelector(".control-login")!;
    expect(marked()[0]).toBe(el);
    const id = el.getAttribute("aria-labelledby")!;
    expect(document.getElementById(id)!.textContent).toMatch(/Chưa đăng nhập TCBS/);
  });

  test("AC-16 login ignored when signed in", async () => {
    setup("#/control?section=login");
    await screen.findByRole("group", { name: "Chạy lệnh" });
    expect(marked()).toHaveLength(0);
    expect(scroll).not.toHaveBeenCalled();
  });

  test.each(["foo", "", "RUN"])("AC-17 invalid section %j", async (v) => {
    setup(`#/control?section=${v}`);
    await screen.findByRole("group", { name: "Chạy lệnh" });
    expect(marked()).toHaveLength(0);
    expect(scroll).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(document.body);
  });

  test("AC-18 combined params; a bad one does not break others", async () => {
    setup("#/control?report=a.md&filter=ranking&section=reports");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("a.md"));
    expect(chip("Ranking").className).toContain("chip-active");
    await waitFor(() => expect(marked()[0]).toBe(document.querySelector(".control-reports")));
    cleanup();
    setup("#/control?report=a.md&filter=zzz&section=nope");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("a.md"));
    expect(chip("Tất cả").className).toContain("chip-active");
  });

  test("AC-19 nothing highlighted while loading or on error", async () => {
    window.location.hash = "#/control?section=run";
    m(api.getJSON).mockReturnValue(new Promise(() => {}));
    m(api.getRun).mockResolvedValue(IDLE_RUN);
    m(api.getReports).mockResolvedValue([]);
    m(api.getLoginReady).mockResolvedValue({ has_api_key: true });
    render(<Control />);
    expect(screen.getByText("Đang tải…")).toBeInTheDocument();
    expect(scroll).not.toHaveBeenCalled();
    cleanup();
    m(api.getJSON).mockRejectedValue(new Error("boom"));
    render(<Control />);
    await screen.findByText(/Không đọc được dữ liệu/);
    expect(scroll).not.toHaveBeenCalled();
  });

  test("AC-32/33 only the target gets tabindex", async () => {
    setup("#/control?section=run");
    await waitFor(() => expect(marked()).toHaveLength(1));
    expect(document.querySelectorAll("[tabindex]")).toHaveLength(1);
    cleanup();
    setup("#/control");
    await screen.findByText("VN30");
    expect(document.querySelectorAll("[tabindex]")).toHaveLength(0);
    expect(screen.getByRole("region", { name: "Danh sách báo cáo" })).toBeInTheDocument();
  });

  test("AC-35 unknown params leave the screen as before", async () => {
    setup("#/control?foo=bar");
    await screen.findByText("VN30");
    expect(scroll).not.toHaveBeenCalled();
    expect(marked()).toHaveLength(0);
    expect(api.getReportContent).not.toHaveBeenCalled();
    expect(chip("Tất cả").className).toContain("chip-active");
  });

  test("AC-36 hashchange applies new params and drops the old highlight", async () => {
    setup("#/control?section=run");
    await waitFor(() => expect(marked()).toHaveLength(1));
    act(() => { window.location.hash = "#/control?filter=evening&section=reports"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
    await waitFor(() => expect(chip("Evening").className).toContain("chip-active"));
    await waitFor(() => expect(marked()[0]).toBe(document.querySelector(".control-reports")));
    expect(marked()).toHaveLength(1);
  });

  test("unmount cancels the highlight", async () => {
    const { unmount } = setup("#/control?section=run");
    await waitFor(() => expect(marked()).toHaveLength(1));
    const el = marked()[0];
    unmount();
    expect(el.classList.contains("deep-target")).toBe(false);
  });
  test("AC-36 hashchange to another report selects it", async () => {
    setup("#/control?report=a.md");
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("a.md"));
    act(() => { window.location.hash = "#/control?report=b.md"; window.dispatchEvent(new HashChangeEvent("hashchange")); });
    await waitFor(() => expect(api.getReportContent).toHaveBeenCalledWith("b.md"));
    await waitFor(() => expect(scroll).toHaveBeenCalledTimes(2));
  });

  test("AC-17 invalid section does not move focus off the user's element", async () => {
    setup("#/control?section=foo");
    const input = await screen.findByPlaceholderText("Mã, VD: TCB.VN");
    input.focus();
    await screen.findByText("VN30");
    expect(document.activeElement).toBe(input);
  });
});

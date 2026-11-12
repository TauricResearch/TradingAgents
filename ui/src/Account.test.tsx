import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import Account, { AccountView } from "./Account";
import StatusScreen, { StatusView } from "./Status";
import { account, status } from "./fixtures";

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

test("the account lists each holding with its gain, its stop and the costs of selling", () => {
  render(<AccountView data={account} onMove={() => {}} />);
  expect(screen.getByText("−545.147")).toBeInTheDocument();
  expect(screen.getByText("−1.108.047")).toBeInTheDocument();
  expect(screen.getByText(/chưa trừ lãi vay margin/)).toBeInTheDocument();
  expect(screen.getByText(/phí 0,15% mỗi chiều, thuế 0,1%/)).toBeInTheDocument();
  expect(screen.getByText("so với 2026-11-05")).toBeInTheDocument();
});

test("a null capital prints a dash and a book error is a status banner", () => {
  render(<AccountView data={{ ...account, capital: null, book_error: "401" }} onMove={() => {}} />);
  expect(screen.getByRole("status")).toHaveTextContent("401");
  expect(screen.getAllByText("—").length).toBeGreaterThan(0);
});

test("a what-if result shows its change", () => {
  const moved = { ...account, change: -281450, rows: account.rows.map((r) => (r.symbol === "TCB" ? { ...r, price: 21000, change: -281450 } : r)) };
  render(<AccountView data={moved} onMove={() => {}} hypothetical />);
  expect(screen.getAllByText("−281.450").length).toBeGreaterThan(0);
});

test("the status shows the scan, the sign-in, DocGraph and the last collect", () => {
  render(<StatusView data={status} />);
  expect(screen.getByText(/13:14/)).toBeInTheDocument();
  expect(screen.getByText(/09:00 ngày 07\/11/)).toBeInTheDocument();
  expect(screen.getByText(/127.0.0.1:8088/)).toBeInTheDocument();
  expect(screen.getByText(/16:34 ngày 06\/11/)).toBeInTheDocument();
});

test("an expired sign-in says so instead of the expiry time", () => {
  render(<StatusView data={{ ...status, tcbs: { signed_in: true, expires_at: "2026-11-07T09:00", seconds_left: 0, expired: true } }} />);
  expect(screen.getByText(/Phiên đăng nhập đã hết hạn/)).toBeInTheDocument();
  expect(screen.getByText("tradingagents login tcbs")).toBeInTheDocument();
  expect(screen.queryByText(/09:00 ngày/)).toBeNull();
});

const reply = (body: unknown, status = 200) => ({ ok: status < 300, status, json: async () => body });

test("a 400 from the what-if shows its message and keeps the last table", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(reply(account))
    .mockResolvedValueOnce(reply({ detail: "pct.TCB: phải lớn hơn -100%" }, 400));
  vi.stubGlobal("fetch", fetchMock);
  render(<Account />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText("−545.147")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Giả sử TCB"), { target: { value: "5" } });
  await act(async () => { await vi.advanceTimersByTimeAsync(250); });
  expect(String(fetchMock.mock.calls[1][0])).toBe("/api/account/whatif?pct.TCB=5");
  expect(screen.getByRole("alert")).toHaveTextContent("Không tính được giả định: pct.TCB: phải lớn hơn -100%");
  expect(screen.getByText("−545.147")).toBeInTheDocument();
});

test("a stale what-if response does not overwrite a newer one", async () => {
  vi.useFakeTimers();
  const resolvers: ((v: unknown) => void)[] = [];
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(reply(account))
    .mockImplementation(() => new Promise((res) => { resolvers.push(res); }));
  vi.stubGlobal("fetch", fetchMock);
  render(<Account />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  const slider = screen.getByLabelText("Giả sử TCB");
  fireEvent.change(slider, { target: { value: "1" } });
  await act(async () => { await vi.advanceTimersByTimeAsync(250); });
  fireEvent.change(slider, { target: { value: "2" } });
  await act(async () => { await vi.advanceTimersByTimeAsync(250); });
  expect(resolvers.length).toBe(2);
  const mk = (change: number) => reply({ ...account, change, rows: account.rows.map((r) => ({ ...r, change })) });
  await act(async () => { resolvers[1](mk(222)); await vi.advanceTimersByTimeAsync(0); });
  await act(async () => { resolvers[0](mk(111)); await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getAllByText("+222").length).toBeGreaterThan(0);
  expect(screen.queryByText("+111")).toBeNull();
});

test("Đặt lại resets the moves and reloads the account", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn().mockResolvedValue(reply(account));
  vi.stubGlobal("fetch", fetchMock);
  render(<Account />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  fireEvent.change(screen.getByLabelText("Giả sử TCB"), { target: { value: "3" } });
  expect(screen.getByText("3%")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Đặt lại" }));
  await act(async () => { await vi.advanceTimersByTimeAsync(300); });
  expect((screen.getByLabelText("Giả sử TCB") as HTMLInputElement).value).toBe("0");
  expect(String(fetchMock.mock.calls.at(-1)![0])).toBe("/api/account");
});

test("the status screen loads from /api/status", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(status)));
  render(<StatusScreen />);
  expect(await screen.findByText(/127.0.0.1:8088/)).toBeInTheDocument();
});

test("a hypothetical table is labelled so and hides today's figure", () => {
  const moved = { ...account, change: -281450 };
  render(<AccountView data={moved} onMove={() => {}} hypothetical />);
  expect(screen.getByRole("alert")).toHaveTextContent(/GIẢ ĐỊNH: số dưới đây là nếu giá thay đổi/);
  expect(screen.getByText(/Tổng tài sản \(giả định\)/)).toBeInTheDocument();
  expect(screen.getByText(/Lãi\/lỗ chưa chốt \(giả định\)/)).toBeInTheDocument();
  expect(screen.getByText("Giá (giả định)")).toBeInTheDocument();
  expect(screen.getByText("Lãi/lỗ (giả định)")).toBeInTheDocument();
  expect(screen.getByText("Nếu bán hết bây giờ (giả định)")).toBeInTheDocument();
  expect(screen.queryByText(/giá đang khớp/)).toBeNull();
  expect(screen.queryByText("−129.900")).toBeNull();
  expect(screen.queryByText("so với 2026-11-05")).toBeNull();
});

test("the real account shows no hypothetical label", () => {
  render(<AccountView data={account} onMove={() => {}} />);
  expect(screen.queryByText(/GIẢ ĐỊNH/)).toBeNull();
  expect(screen.queryByText(/Chênh so với hiện tại/)).toBeNull();
});

const whatif = (change: number) => reply({ ...account, change, rows: account.rows.map((r) => ({ ...r, change })) });

test("a failed reset keeps the hypothetical banner while a what-if table is shown", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(reply(account))
    .mockResolvedValueOnce(whatif(-5))
    .mockRejectedValueOnce(new TypeError("Failed to fetch"));
  vi.stubGlobal("fetch", fetchMock);
  render(<Account />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  fireEvent.change(screen.getByLabelText("Giả sử TCB"), { target: { value: "5" } });
  await act(async () => { await vi.advanceTimersByTimeAsync(250); });
  expect(screen.getByText(/Tổng tài sản \(giả định\)/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Đặt lại" }));
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText(/GIẢ ĐỊNH/)).toBeInTheDocument();
  expect(screen.getByText(/Không đọc được tài khoản: Failed to fetch/)).toBeInTheDocument();
});

test("a row set back to 0 overrides the all-portfolio move", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn().mockResolvedValue(reply(account));
  vi.stubGlobal("fetch", fetchMock);
  render(<Account />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  fireEvent.change(screen.getByLabelText("Cả danh mục"), { target: { value: "5" } });
  expect((screen.getByLabelText("Giả sử TCB") as HTMLInputElement).value).toBe("5");
  fireEvent.change(screen.getByLabelText("Giả sử TCB"), { target: { value: "0" } });
  await act(async () => { await vi.advanceTimersByTimeAsync(250); });
  const url = String(fetchMock.mock.calls.at(-1)![0]);
  expect(url).toContain("all=5");
  expect(url).toContain("pct.TCB=0");
});

test("the account reloads every 120 s only when no move is active", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn().mockResolvedValue(reply(account));
  vi.stubGlobal("fetch", fetchMock);
  render(<Account />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  await act(async () => { await vi.advanceTimersByTimeAsync(120_000); });
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(String(fetchMock.mock.calls[1][0])).toBe("/api/account");
  fireEvent.change(screen.getByLabelText("Giả sử TCB"), { target: { value: "2" } });
  await act(async () => { await vi.advanceTimersByTimeAsync(250); });
  expect(fetchMock).toHaveBeenCalledTimes(3);
  await act(async () => { await vi.advanceTimersByTimeAsync(240_000); });
  expect(fetchMock).toHaveBeenCalledTimes(3);
});

test("Tải lại reloads the real account", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn().mockResolvedValue(reply(account));
  vi.stubGlobal("fetch", fetchMock);
  render(<Account />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  fireEvent.click(screen.getByRole("button", { name: "Tải lại" }));
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("a first load that fails shows the message and a retry button", async () => {
  const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValue(reply(account));
  vi.stubGlobal("fetch", fetchMock);
  render(<Account />);
  expect(await screen.findByText(/Không đọc được tài khoản: Failed to fetch/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
  expect(await screen.findByText("−545.147")).toBeInTheDocument();
});

test("a non-JSON 500 on a what-if falls back to the status line", async () => {
  vi.useFakeTimers();
  const bad = { ok: false, status: 500, json: async () => { throw new SyntaxError("x"); } };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(reply(account)).mockResolvedValueOnce(bad));
  render(<Account />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  fireEvent.change(screen.getByLabelText("Giả sử TCB"), { target: { value: "5" } });
  await act(async () => { await vi.advanceTimersByTimeAsync(250); });
  expect(screen.getByRole("alert")).toHaveTextContent("Không tính được giả định: /api/account/whatif?pct.TCB=5: 500");
});

test("the countdown is computed from the expiry at render", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-07T08:30:00"));
  const { unmount } = render(<StatusView data={status} />);
  expect(screen.getByText(/còn 30 phút/)).toBeInTheDocument();
  unmount();
  vi.setSystemTime(new Date("2026-11-07T08:59:30"));
  render(<StatusView data={status} />);
  expect(screen.getByText(/dưới 1 phút/)).toBeInTheDocument();
});

test("a signed-out TCBS says so", () => {
  render(<StatusView data={{ ...status, tcbs: { signed_in: false, expires_at: null, seconds_left: null, expired: false } }} />);
  expect(screen.getByText(/Chưa đăng nhập/)).toBeInTheDocument();
});

test("the status screen refetches every 30 s", async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn().mockResolvedValue(reply(status));
  vi.stubGlobal("fetch", fetchMock);
  render(<StatusScreen />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
  const statusCalls = fetchMock.mock.calls.filter((c: string[][]) => String(c[0]).includes("/api/status"));
  expect(statusCalls.length).toBe(2);
});

test("the reload button explains itself", () => {
  render(<AccountView data={account} onMove={() => {}} onReset={() => {}} />);
  expect(screen.getByRole("button", { name: "Tải lại" })).toHaveAttribute("title", "Tải số thật mới (đặt lại giả định)");
});

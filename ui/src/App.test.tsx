import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, test, expect, vi } from "vitest";
import App from "./App";
import { office } from "./fixtures";

vi.mock("./Office", () => ({ default: () => <div>Office screen</div> }));
vi.mock("./Dashboard", () => ({ default: () => <div>Dashboard screen</div> }));
vi.mock("./Control", () => ({ default: () => <div>Control screen</div> }));
vi.mock("./Replay", () => ({ default: () => <div>Backtest screen</div> }));
vi.mock("./StatusBar", () => ({ default: () => <div data-testid="statusbar">status</div> }));
vi.mock("./Account", () => ({ default: () => <div>Account screen</div> }));
vi.mock("./Chart", () => ({ default: ({ symbol }: { symbol: string }) => <h1>{symbol}</h1> }));

const answer = (body: unknown, ok = true) =>
  vi.fn(() => Promise.resolve({ ok, status: ok ? 200 : 500, json: () => Promise.resolve(body) } as Response));

beforeEach(() => {
  window.location.hash = "#/";
  vi.stubGlobal("fetch", answer(office));
});
afterEach(() => { vi.unstubAllGlobals(); });

const nav = () => screen.getByRole("navigation", { name: "Điều hướng chính" });
const go = (hash: string) => act(() => {
  window.location.hash = hash;
  window.dispatchEvent(new HashChangeEvent("hashchange"));
});

test("sidebar: title, groups and items in order with their hrefs", () => {
  const { container } = render(<App />);
  expect(container.querySelector("aside.sidebar#sidebar")).toContainElement(nav());
  expect(nav().textContent).toMatch(
    /TradingAgents.*TỔNG QUAN.*Văn phòng AI.*Dashboard.*GIAO DỊCH.*Điều khiển.*Backtest.*Tài khoản/);
  expect(within(nav()).getAllByRole("link").map((a) => a.getAttribute("href")))
    .toEqual(["#/office", "#/", "#/control", "#/replay", "#/account"]);
  expect(container.querySelector(".nav")).toBeNull();
});

test.each([
  ["", "Office screen", "Văn phòng AI"],
  ["#/office", "Office screen", "Văn phòng AI"],
  ["#/xyz", "Office screen", "Văn phòng AI"],
  ["#/", "Dashboard screen", "Dashboard"],
  ["#/control", "Control screen", "Điều khiển"],
  ["#/control?report=VN30%20basket%2Fa.md", "Control screen", "Điều khiển"],
  ["#/control?report=%E0", "Control screen", "Điều khiển"],
  ["#/replay", "Backtest screen", "Backtest"],
  ["#/account", "Account screen", "Tài khoản"],
])("hash %j shows %s and marks only %s as current", (hash, text, label) => {
  window.location.hash = hash;
  render(<App />);
  expect(screen.getByText(text)).toBeInTheDocument();
  const current = within(nav()).getAllByRole("link").filter((a) => a.hasAttribute("aria-current"));
  expect(current.map((a) => a.textContent)).toEqual([label]);
  expect(current[0]).toHaveAttribute("aria-current", "page");
  expect(current[0]).toHaveClass("on");
  expect(nav().querySelectorAll(".on")).toHaveLength(1);
});

test.each([
  ["#/control?report=x", "Control screen", "Điều khiển"],
  ["#/control?section=run", "Control screen", "Điều khiển"],
  ["#/?section=alerts", "Dashboard screen", "Dashboard"],
  ["#/?symbol=FPT", "Dashboard screen", "Dashboard"],
])("deep link %j shows %s and marks only %s as current (t39 AC-34)", (hash, text, label) => {
  window.location.hash = hash;
  render(<App />);
  expect(screen.getByText(text)).toBeInTheDocument();
  const current = within(nav()).getAllByRole("link").filter((a) => a.hasAttribute("aria-current"));
  expect(current.map((a) => a.textContent)).toEqual([label]);
  expect(current[0]).toHaveAttribute("aria-current", "page");
  expect(current[0]).toHaveClass("nav-item", "on");
  expect(nav().querySelectorAll(".on")).toHaveLength(1);
});

test("the current item follows the hash", () => {
  render(<App />);
  go("#/replay");
  expect(screen.getByText("Backtest screen")).toBeInTheDocument();
  expect(within(nav()).getByRole("link", { name: "Backtest" })).toHaveAttribute("aria-current", "page");
  expect(within(nav()).getByRole("link", { name: "Dashboard" })).not.toHaveAttribute("aria-current");
});

test.each(["", "#/", "#/control", "#/chart/TCB"])("statusbar is inside the content on %j", (hash) => {
  window.location.hash = hash;
  render(<App />);
  expect(screen.getByRole("main")).toContainElement(screen.getByTestId("statusbar"));
});

test.each([["#/status", "#/control"], ["#/alerts", "#/"], ["#/reports", "#/control"]])(
  "old hash %s redirects to %s", (from, to) => {
    window.location.hash = from;
    render(<App />);
    expect(window.location.hash).toBe(to);
  });

test("chart route renders Chart with no current item", () => {
  window.location.hash = "#/chart/TCB";
  render(<App />);
  expect(screen.getByRole("heading", { name: "TCB" })).toBeInTheDocument();
  expect(nav().querySelector(".on, [aria-current]")).toBeNull();
});

test("skip link focuses the content without changing the route", () => {
  window.location.hash = "#/control";
  render(<App />);
  fireEvent.click(screen.getByRole("link", { name: "Bỏ qua tới nội dung" }));
  expect(screen.getByRole("main")).toHaveFocus();
  expect(window.location.hash).toBe("#/control");
});

test("top bar shows the LLM provider, its models and the host", async () => {
  render(<App />);
  const pill = await screen.findByText("LLM: anthropic");
  expect(pill).toHaveAttribute("title", "Mô hình LLM — sâu: claude-opus-5-5, nhanh: claude-sonnet-5-5");
  expect(screen.getByText("127.0.0.1 · trên máy này")).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith("/api/office");
});

test("top bar: a null provider and missing models are dashes", async () => {
  vi.stubGlobal("fetch", answer({ ...office, llm: { provider: null, deep: null, quick: "q" } }));
  render(<App />);
  await screen.findByText("127.0.0.1 · trên máy này");
  expect(screen.getByText("LLM: —")).toHaveAttribute("title", "Mô hình LLM — sâu: —, nhanh: q");
});

test("top bar: a failed load shows LLM: — and no host", async () => {
  vi.stubGlobal("fetch", answer({}, false));
  render(<App />);
  await act(async () => {});
  expect(screen.getByText("LLM: —")).toHaveAttribute("title", "Chưa đọc được cấu hình LLM");
  expect(screen.queryByText("127.0.0.1 · trên máy này")).toBeNull();
});

const opener = () => screen.getByRole("button", { name: "Mở menu" });

test("drawer: opens from the menu button, focuses the current item and makes the rest inert", () => {
  const { container } = render(<App />);
  expect(opener()).toHaveAttribute("aria-expanded", "false");
  expect(opener()).toHaveAttribute("aria-controls", "sidebar");
  fireEvent.click(opener());
  expect(opener()).toHaveAttribute("aria-expanded", "true");
  expect(container.querySelector("#sidebar")).toHaveClass("open");
  expect(container.querySelector(".main-col")).toHaveAttribute("inert");
  expect(within(nav()).getByRole("link", { name: "Dashboard" })).toHaveFocus();
});

test.each([
  ["an item", () => fireEvent.click(within(nav()).getByRole("link", { name: "Điều khiển" }))],
  ["the overlay", () => fireEvent.click(screen.getByTestId("scrim"))],
  ["Escape", () => fireEvent.keyDown(window, { key: "Escape" })],
  ["the close button", () => fireEvent.click(screen.getByRole("button", { name: "Đóng menu" }))],
])("drawer: %s closes it and the focus returns to the menu button", (_, act_) => {
  const { container } = render(<App />);
  fireEvent.click(opener());
  act_();
  expect(opener()).toHaveAttribute("aria-expanded", "false");
  expect(container.querySelector("#sidebar")).not.toHaveClass("open");
  expect(screen.queryByTestId("scrim")).toBeNull();
  expect(opener()).toHaveFocus();
});

test("drawer: picking an item switches the screen", async () => {
  render(<App />);
  fireEvent.click(opener());
  fireEvent.click(within(nav()).getByRole("link", { name: "Điều khiển" }));
  expect(await screen.findByText("Control screen")).toBeInTheDocument();
});

test("drawer: Ctrl+K closes it and focuses the search", () => {
  render(<App />);
  fireEvent.click(opener());
  fireEvent.keyDown(window, { key: "k", ctrlKey: true });
  expect(screen.queryByTestId("scrim")).toBeNull();
  expect(screen.getByRole("combobox", { name: "Tìm trang" })).toHaveFocus();
});

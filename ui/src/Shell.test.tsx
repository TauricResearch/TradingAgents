import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, test, expect, vi } from "vitest";
import App from "./App";
import { office } from "./fixtures";
import ThemeButton from "./ThemeButton";
import TopbarInfo from "./TopbarInfo";
// @ts-ignore: no @types/node in this project; vitest strips CSS imports, so the sheet is read from disk
import { readFileSync } from "node:fs";

declare const __dirname: string;
const css: string = readFileSync(`${__dirname}/styles.css`, "utf8");

vi.mock("./Office", () => ({ default: () => <div>Office screen</div> }));
vi.mock("./Dashboard", () => ({ default: () => <div>Dashboard screen</div> }));
vi.mock("./Control", () => ({ default: () => <div>Control screen</div> }));
vi.mock("./Replay", () => ({ default: () => <div>Backtest screen</div> }));
vi.mock("./StatusBar", () => ({ default: () => <div data-testid="statusbar">status</div> }));
vi.mock("./Account", () => ({ default: () => <div>Account screen</div> }));
vi.mock("./Chart", () => ({ default: ({ symbol }: { symbol: string }) => <h1>Chart of {symbol}</h1> }));

const ok = (body: unknown) =>
  Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) } as Response);

beforeEach(() => {
  window.location.hash = "#/";
  localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(() => ok(office)));
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const nav = () => screen.getByRole("navigation", { name: "Điều hướng chính" });
const box = () => screen.getByRole("combobox", { name: "Tìm trang" });

test.each(["", "#/", "#/control", "#/replay", "#/account", "#/chart/TCB"])(
  "sidebar, search, theme button and status bar are on %j", (hash) => {
    window.location.hash = hash;
    render(<App />);
    expect(within(nav()).getAllByRole("link")).toHaveLength(5);
    expect(box()).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Giao diện:/ })).toBeInTheDocument();
    expect(screen.getByTestId("statusbar")).toBeInTheDocument();
  });

test.each([
  ["#/status", "Control screen"], ["#/alerts", "Dashboard screen"], ["#/reports", "Control screen"],
])("old hash %s ends on the new screen", async (from, text) => {
  window.location.hash = from;
  render(<App />);
  expect(await screen.findByText(text)).toBeInTheDocument();
});

test("the search reaches a chart from the app: Ctrl+K, type, Enter", async () => {
  render(<App />);
  fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });
  fireEvent.change(box(), { target: { value: "tcb" } });
  fireEvent.keyDown(box(), { key: "Enter" });
  expect(await screen.findByRole("heading", { name: "Chart of TCB" })).toBeInTheDocument();
  expect(nav().querySelector(".on, [aria-current]")).toBeNull();
});

test("top bar order: menu button, search, LLM, theme, host", async () => {
  const { container } = render(<App />);
  const host = await screen.findByText(office.host);
  const parts = [
    screen.getByRole("button", { name: "Mở menu" }), box(), screen.getByText("LLM: anthropic"),
    screen.getByRole("button", { name: /^Giao diện:/ }), host,
  ];
  for (const part of parts) expect(container.querySelector("header.topbar")).toContainElement(part);
  parts.slice(1).forEach((part, i) =>
    expect(parts[i].compareDocumentPosition(part) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy());
});

test("the LLM label's accessible name is its tooltip", async () => {
  render(<TopbarInfo />);
  expect(await screen.findByText("LLM: anthropic")).toHaveAttribute(
    "aria-label", "Mô hình LLM — sâu: claude-opus-5-5, nhanh: claude-sonnet-5-5");
});

test("a rejected request shows LLM: —", async () => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
  render(<TopbarInfo />);
  await act(async () => {});
  expect(screen.getByText("LLM: —")).toBeInTheDocument();
});

test("top bar info reloads every 60s only while visible, and stops after unmount", async () => {
  vi.useFakeTimers();
  const state = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  const { unmount } = render(<TopbarInfo />);
  const tick = () => act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  expect(fetch).toHaveBeenCalledTimes(1);
  await tick();
  expect(fetch).toHaveBeenCalledTimes(2);
  state.mockReturnValue("hidden");
  await tick();
  expect(fetch).toHaveBeenCalledTimes(2);
  unmount();
  expect(vi.getTimerCount()).toBe(0);
});

test("blocked storage: the theme still starts dark and cycles", () => {
  const blocked = () => { throw new Error("blocked"); };
  vi.stubGlobal("localStorage", { getItem: blocked, setItem: blocked });
  render(<ThemeButton />);
  expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  fireEvent.click(screen.getByRole("button"));
  expect(document.documentElement).toHaveAttribute("data-theme", "light");
});

test("AC-13: the shortcut works with an upper-case K (Caps Lock or Shift)", () => {
  render(<App />);
  expect(fireEvent.keyDown(document.body, { key: "K", ctrlKey: true })).toBe(false);
  expect(box()).toHaveFocus();
});

test("AC-15: the theme choice survives a screen change and a fresh mount", async () => {
  const { unmount } = render(<App />);
  fireEvent.click(screen.getByRole("button", { name: /^Giao diện:/ }));
  fireEvent.click(within(nav()).getByRole("link", { name: "Điều khiển" }));
  expect(await screen.findByText("Control screen")).toBeInTheDocument();
  expect(document.documentElement).toHaveAttribute("data-theme", "light");
  unmount();
  render(<App />);
  expect(screen.getByRole("button", { name: /^Giao diện: Sáng\./ })).toBeInTheDocument();
});

test("AC-16 / UX-14, UX-30: the skip link comes first and the status bar ends the content", () => {
  const { container } = render(<App />);
  expect(container.querySelector("a[href], button, input")).toHaveTextContent("Bỏ qua tới nội dung");
  expect(screen.getByRole("main").lastElementChild).toBe(screen.getByTestId("statusbar"));
});

test("AC-17: picking the current item also closes the drawer", () => {
  render(<App />);
  const opener = screen.getByRole("button", { name: "Mở menu" });
  fireEvent.click(opener);
  fireEvent.click(within(nav()).getByRole("link", { name: "Dashboard" }));
  expect(opener).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByTestId("scrim")).toBeNull();
});

test("AC-17: widening past 900px closes the open drawer", () => {
  let change: ((e: { matches: boolean }) => void) | undefined;
  const queries: string[] = [];
  vi.spyOn(window, "matchMedia").mockImplementation((query: string) => {
    queries.push(query);
    return {
      matches: true, media: query,
      addEventListener: (_: string, listener: typeof change) => { change = listener; },
      removeEventListener: () => {},
    } as unknown as MediaQueryList;
  });
  const { container } = render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Mở menu" }));
  expect(queries).toContain("(max-width: 899.98px)");
  act(() => change!({ matches: false }));
  expect(screen.queryByTestId("scrim")).toBeNull();
  expect(container.querySelector(".main-col")).not.toHaveAttribute("inert");
});

test("drawer on a chart route focuses the first item", () => {
  window.location.hash = "#/chart/TCB";
  render(<App />);
  fireEvent.click(screen.getByRole("button", { name: "Mở menu" }));
  expect(within(nav()).getByRole("link", { name: "Văn phòng AI" })).toHaveFocus();
});

describe("styles.css", () => {
  const sheet = css.replace(/\/\*[\s\S]*?\*\//g, "");
  /** The body of the block that starts at `head`, nested rules included. */
  const block = (head: string) => {
    const start = sheet.indexOf(`${head} {`);
    expect(start, head).toBeGreaterThanOrEqual(0);
    let depth = 0;
    for (let i = sheet.indexOf("{", start); i < sheet.length; i++) {
      if (sheet[i] === "{") depth++;
      if (sheet[i] === "}" && --depth === 0) return sheet.slice(sheet.indexOf("{", start) + 1, i);
    }
    throw new Error(`unclosed ${head}`);
  };
  const vars = (body: string) =>
    Object.fromEntries([...body.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]));

  const names = ["bg", "panel", "panel-2", "text", "muted", "line", "accent", "accent-bg", "info", "up", "down",
    "warn", "bad-bg", "warn-bg", "floor", "floor-line", "wall", "room-floor", "desk", "screen", "board-bg"];
  const palette = (values: string) =>
    Object.fromEntries(values.split(" ").map((v, i) => [`--${names[i]}`, `#${v}`]));
  const dark = palette("121110 1c1a17 24211c efe9df a39a8c 3a342b f0a640 3a2a12 6cb4ff 4cc27f ef6b6b e2a64a " +
    "3a1f1f 3a2f1c 15130f 221f19 5b5243 1f1b15 6e5a3c 2c4a68 060606");
  const light = palette("f7f7f5 ffffff f1efe9 1d1d1b 6b6b66 e2e1dc 9a5a00 fdf3e1 1f63b0 187a42 c93b3b 8a5a12 " +
    "fbe9e9 fdf3e1 e6e1d6 d6cfc0 857a68 faf6ee c4a274 3d5f84 161513");

  test("theme blocks hold the values of design §2.2", () => {
    expect(vars(block('[data-theme="dark"]'))).toEqual(dark);
    expect(vars(block('[data-theme="light"]'))).toEqual(light);
    expect(vars(block(":root:not([data-theme])"))).toEqual(light);
    expect(vars(block("@media (prefers-color-scheme: dark)"))).toEqual(dark);
    expect(sheet).not.toContain("--room-side");
  });

  test("below 900px the sidebar is hidden until opened, and the menu buttons show", () => {
    const narrow = block("@media (max-width: 899.98px)");
    expect(narrow).toMatch(/\.sidebar \{[^}]*translateX\(-100%\)[^}]*visibility: hidden/);
    expect(narrow).toMatch(/\.sidebar\.open \{[^}]*translateX\(0\)[^}]*visibility: visible/);
    expect(narrow).toMatch(/\.sidebar \.only-narrow, \.topbar \.only-narrow \{ display: inline-block/);
    expect(sheet).toMatch(/\.sidebar \.only-narrow, \.topbar \.only-narrow \{ display: none/);
    expect(block("@media (prefers-reduced-motion: reduce)")).toMatch(/\.sidebar[^{]*\{ transition: none/);
  });

  test("below 600px the host and the theme word are hidden", () => {
    expect(block("@media (max-width: 599.98px)")).toMatch(/\.topbar \.host, \.theme-word \{ display: none/);
  });

  test("shell: 48px sticky top bar, 1400px content, visible focus, no old nav", () => {
    expect(block(".topbar")).toMatch(/position: sticky[\s\S]*height: 48px/);
    expect(block(".content")).toContain("max-width: 1400px");
    expect(sheet).toMatch(/\.icon-btn:focus-visible[^{]*\{ outline: 2px solid var\(--accent\)/);
    expect(sheet).not.toMatch(/\.nav[\s{]/);
  });
});

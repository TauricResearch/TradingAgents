import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, test, expect, vi } from "vitest";
import html from "../index.html?raw";
import { office } from "./fixtures";
import PageSearch from "./PageSearch";
import TopbarInfo from "./TopbarInfo";

beforeEach(() => { window.location.hash = "#/"; });
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

test("AC-13: K alone or with Alt does not take the focus", () => {
  render(<><input aria-label="other" /><PageSearch /></>);
  const other = screen.getByLabelText("other");
  other.focus();
  for (const mod of [{}, { ctrlKey: true, altKey: true }]) {
    expect(fireEvent.keyDown(other, { key: "k", ...mod })).toBe(true);
    expect(other).toHaveFocus();
  }
});

test("AC-14: a reload that fails after a success falls back to LLM: —", async () => {
  vi.useFakeTimers();
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  const fetch = vi.fn()
    .mockResolvedValueOnce({ ok: true, status: 200, json: () => Promise.resolve(office) })
    .mockResolvedValue({ ok: false, status: 500, json: () => Promise.resolve({}) });
  vi.stubGlobal("fetch", fetch);
  render(<TopbarInfo />);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText("LLM: anthropic")).toBeInTheDocument();
  await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  expect(screen.getByText("LLM: —")).toBeInTheDocument();
  expect(screen.queryByText(office.host)).toBeNull();
});

test("AC-15: with storage blocked the head script still applies dark", () => {
  vi.stubGlobal("localStorage", { getItem: () => { throw new Error("blocked"); } });
  document.documentElement.removeAttribute("data-theme");
  new Function(/<script>([\s\S]*?)<\/script>/.exec(html)![1])();
  expect(document.documentElement).toHaveAttribute("data-theme", "dark");
});

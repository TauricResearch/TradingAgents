import { act, renderHook } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { hashParams, highlight, useHashParams } from "./hashParams";

const scroll = vi.fn();
const original = Element.prototype.scrollIntoView;
beforeEach(() => {
  scroll.mockReset();
  Element.prototype.scrollIntoView = scroll;
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  Element.prototype.scrollIntoView = original;
  document.body.innerHTML = "";
  window.location.hash = "";
});

test("reads the params after the ? (AC-1)", () => {
  const p = hashParams("#/control?report=abc&filter=morning");
  expect(p.get("report")).toBe("abc");
  expect(p.get("filter")).toBe("morning");
});

test.each(["#/control", "#/", ""])("%j has no params (AC-2)", (hash) => {
  const p = hashParams(hash);
  expect([...p]).toEqual([]);
  expect(p.get("report")).toBeNull();
});

test("values are URL-decoded and + is a space (AC-3)", () => {
  expect(hashParams("#/control?report=VN30%202026-11-30").get("report")).toBe("VN30 2026-11-30");
  expect(hashParams("#/control?report=VN30+2026-11-30").get("report")).toBe("VN30 2026-11-30");
});

test("a repeated key gives the first value (AC-4)", () => {
  expect(hashParams("#/control?filter=morning&filter=evening").get("filter")).toBe("morning");
});

test.each(["#/?symbol=%E0%A4%A", "#/??", "#/?&&="])("%j does not throw (AC-5)", (hash) => {
  expect(() => hashParams(hash).get("symbol")).not.toThrow();
});

test("without an argument it reads the current hash (AC-6)", () => {
  window.location.hash = "#/?symbol=FPT";
  expect(hashParams().get("symbol")).toBe("FPT");
});

test("the hook follows hashchange, even when only the query changes (AC-7)", () => {
  window.location.hash = "#/control?filter=morning";
  let mounts = 0;
  const { result } = renderHook(() => {
    const [id] = useState(() => ++mounts);
    return { id, ...useHashParams() };
  });
  expect(result.current.params.get("filter")).toBe("morning");
  expect(result.current.query).toBe("filter=morning");
  act(() => {
    window.location.hash = "#/control?filter=evening";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  expect(result.current.params.get("filter")).toBe("evening");
  expect(result.current.query).toBe("filter=evening");
  expect(result.current.id).toBe(1);
});

test("the hook stops listening on unmount", () => {
  const remove = vi.spyOn(window, "removeEventListener");
  renderHook(() => useHashParams()).unmount();
  expect(remove).toHaveBeenCalledWith("hashchange", expect.any(Function));
});

const block = () => document.body.appendChild(document.createElement("div"));

test("highlight scrolls, then focuses, then marks the target", () => {
  const el = block();
  const calls: string[] = [];
  scroll.mockImplementation(() => calls.push(`scroll ${el.className}|${document.activeElement === el}`));
  const focus = el.focus.bind(el);
  const spy = vi.spyOn(el, "focus").mockImplementation((options) => {
    calls.push(`focus ${el.className}`);
    focus(options);
  });
  const other = block();
  highlight(el);
  expect(calls).toEqual(["scroll |false", "focus "]);
  expect(spy).toHaveBeenCalledWith({ preventScroll: true });
  expect(el).toHaveClass("deep-target");
  expect(el).toHaveFocus();
  expect(el).toHaveAttribute("tabindex", "-1");
  expect(other).not.toHaveAttribute("tabindex");
});

test("the mark goes after exactly 2000 ms and the focus stays (AC-29)", () => {
  vi.useFakeTimers();
  const el = block();
  highlight(el);
  vi.advanceTimersByTime(1999);
  expect(el).toHaveClass("deep-target");
  vi.advanceTimersByTime(1);
  expect(el).not.toHaveClass("deep-target");
  expect(el).toHaveFocus();
});

test.each([[true, "auto"], [false, "smooth"]])("reduced motion %s scrolls with %s (AC-30)", (matches, behavior) => {
  const query = vi.fn(() => ({ matches }));
  vi.stubGlobal("matchMedia", query);
  highlight(block());
  expect(query).toHaveBeenCalledWith("(prefers-reduced-motion: reduce)");
  expect(scroll).toHaveBeenCalledWith({ behavior, block: "start" });
});

test("without matchMedia it scrolls smoothly", () => {
  vi.stubGlobal("matchMedia", undefined);
  highlight(block());
  expect(scroll).toHaveBeenCalledWith({ behavior: "smooth", block: "start" });
});

test("a new target drops the old mark and its timer", () => {
  vi.useFakeTimers();
  const first = block();
  const second = block();
  highlight(first);
  vi.advanceTimersByTime(1500);
  const cleared = vi.spyOn(globalThis, "clearTimeout");
  highlight(second);
  expect(first).not.toHaveClass("deep-target");
  expect(cleared).toHaveBeenCalledTimes(1);
  vi.advanceTimersByTime(1999);
  expect(second).toHaveClass("deep-target");
});

test("highlighting the same target again restarts the 2000 ms", () => {
  vi.useFakeTimers();
  const el = block();
  highlight(el);
  vi.advanceTimersByTime(1500);
  highlight(el);
  vi.advanceTimersByTime(1999);
  expect(el).toHaveClass("deep-target");
});

test("cancel clears the timer and the mark; a stale cancel leaves the newer target alone", () => {
  vi.useFakeTimers();
  const first = block();
  const second = block();
  const stale = highlight(first);
  const cancel = highlight(second);
  stale();
  expect(second).toHaveClass("deep-target");
  const cleared = vi.spyOn(globalThis, "clearTimeout");
  cancel();
  expect(second).not.toHaveClass("deep-target");
  expect(cleared).toHaveBeenCalledTimes(1);
  // the pending removal is gone: a class added afterwards is left alone
  second.classList.add("deep-target");
  vi.advanceTimersByTime(2000);
  expect(second).toHaveClass("deep-target");
});

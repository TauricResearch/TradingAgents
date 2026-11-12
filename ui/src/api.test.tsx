import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { useOverview, getChart } from "./api";
import { chartData } from "./fixtures";

class FakeES {
  static CLOSED = 2;
  static all: FakeES[] = [];
  readyState = 1;
  closed = false;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  listeners: Record<string, (e: MessageEvent) => void> = {};
  constructor(public url: string) { FakeES.all.push(this); }
  addEventListener(name: string, fn: (e: MessageEvent) => void) { this.listeners[name] = fn; }
  close() { this.closed = true; this.readyState = 2; }
  push(o: unknown) { this.listeners.overview({ data: JSON.stringify(o) } as MessageEvent); }
}

const ov = (day: string) => ({ day }) as never;
let resolvers: ((v: unknown) => void)[] = [];

beforeEach(() => {
  FakeES.all = [];
  resolvers = [];
  vi.stubGlobal("EventSource", FakeES);
  vi.stubGlobal("fetch", vi.fn(() => new Promise((res) => {
    resolvers.push((o) => res({ ok: true, status: 200, json: async () => o }));
  })));
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

test("a push replaces data and clears the error", async () => {
  const { result } = renderHook(() => useOverview());
  const es = FakeES.all[0];
  act(() => es.onerror!());
  expect(result.current.error).not.toBeNull();
  act(() => es.push(ov("push")));
  expect(result.current.data).toEqual(ov("push"));
  expect(result.current.error).toBeNull();
});

test("a slow first GET does not overwrite a later push", async () => {
  const { result } = renderHook(() => useOverview());
  act(() => FakeES.all[0].push(ov("push")));
  await act(async () => { resolvers[0](ov("stale")); });
  expect(result.current.data).toEqual(ov("push"));
});

test("a closed stream reconnects after 5 s; unmount closes it", () => {
  vi.useFakeTimers();
  const { unmount } = renderHook(() => useOverview());
  const es = FakeES.all[0];
  es.readyState = FakeES.CLOSED;
  act(() => es.onerror!());
  expect(es.closed).toBe(true);
  expect(FakeES.all).toHaveLength(1);
  act(() => { vi.advanceTimersByTime(5000); });
  expect(FakeES.all).toHaveLength(2);
  unmount();
  expect(FakeES.all[1].closed).toBe(true);
});

test("getChart fetches chart data", async () => {
  let fetchMock = vi.fn(() => Promise.resolve({
    ok: true,
    status: 200,
    json: async () => chartData,
  }));
  vi.stubGlobal("fetch", fetchMock);
  const data = await getChart("TCB");
  expect(data.symbol).toBe("TCB");
  expect(data.candles.length).toBeGreaterThan(0);
  vi.unstubAllGlobals();
});

import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Chart, { toCandles, toMarkers } from "./Chart";
import { chartData } from "./fixtures";

const { mockSeries, mockChart } = vi.hoisted(() => {
  const mockSeries = { setData: vi.fn(), createPriceLine: vi.fn(() => ({})), removePriceLine: vi.fn(), update: vi.fn() };
  const mockChart = { addSeries: vi.fn(() => mockSeries), remove: vi.fn(), timeScale: () => ({ fitContent: vi.fn() }) };
  return { mockSeries, mockChart };
});
vi.mock("lightweight-charts", () => ({
  createChart: vi.fn(() => mockChart),
  createSeriesMarkers: vi.fn(),
  CandlestickSeries: "Candlestick",
  LineStyle: { Dashed: 2, Dotted: 1 },
}));
vi.mock("./api", async () => {
  const actual = await vi.importActual<typeof import("./api")>("./api");
  return { ...actual, getChart: vi.fn() };
});

class FakeES {
  static CLOSED = 2;
  readyState = 1;
  addEventListener = vi.fn();
  close = vi.fn();
  static lastInstance: FakeES | null = null;
  constructor() { FakeES.lastInstance = this; }
}

beforeEach(async () => {
  vi.stubGlobal("EventSource", FakeES);
  mockSeries.createPriceLine.mockClear();
  const { getChart } = await import("./api");
  (getChart as any).mockReset().mockResolvedValue(chartData);
});

test("renders chart with symbol name", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/TCB/)).toBeDefined();
});

test("shows back button to overview", async () => {
  render(<Chart symbol="TCB" />);
  const back = await screen.findByText(/Tổng quan/);
  expect(back.closest("a")?.getAttribute("href")).toBe("#/");
});

test("shows timeframe buttons", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText("Ngày")).toBeDefined();
  expect(screen.getByText("1 phút")).toBeDefined();
});

test("shows levels info", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/cắt lỗ/i)).toBeDefined();
});

test("shows paper trades marked", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/GIẢ LẬP/i)).toBeDefined();
});

test("shows alerts section and the scan note", async () => {
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/cảnh báo/i)).toBeDefined();
  expect(screen.getByText(/giá quét mỗi 2 phút/)).toBeDefined();
});

test("displays empty state when no data", async () => {
  const { getChart } = await import("./api");
  (getChart as any).mockResolvedValueOnce({ ...chartData, candles: [], today: null });
  render(<Chart symbol="TCB" />);
  expect(await screen.findByText(/chưa có dữ liệu/i)).toBeDefined();
});

test("toCandles replaces the last candle with today's on the same day", () => {
  const out = toCandles(chartData.candles, chartData.today!.candle, "day");
  expect(out.length).toBe(2);
  expect(out[1].time).toBe("2026-11-06");
});

test("toMarkers builds real and paper markers", () => {
  const m = toMarkers(chartData.real_trades, chartData.paper_trades, "day");
  expect(m.length).toBe(2);
  expect(m.find((x) => x.text === "GIẢ LẬP")).toBeDefined();
  expect(m[0].shape).toBe("arrowUp");
});

test("creates price lines for levels", async () => {
  render(<Chart symbol="TCB" />);
  await screen.findByText(/Mức giá/);
  await waitFor(() => expect(mockSeries.createPriceLine).toHaveBeenCalled());
  const calls = mockSeries.createPriceLine.mock.calls as any[][];
  expect(calls.length).toBeGreaterThanOrEqual(3);
  expect(calls.some(([opts]) => opts.title === "Cắt lỗ")).toBe(true);
  expect(calls.some(([opts]) => opts.title === "Giá vốn")).toBe(true);
});

test("creates trade markers on the series", async () => {
  render(<Chart symbol="TCB" />);
  await screen.findByText(/Mức giá/);
  const { createSeriesMarkers } = await import("lightweight-charts");
  await waitFor(() => expect(createSeriesMarkers).toHaveBeenCalled());
});

test("closes EventSource on unmount", async () => {
  const { unmount } = render(<Chart symbol="TCB" />);
  await screen.findByText(/Mức giá/);
  const instance = FakeES.lastInstance!;
  unmount();
  expect(instance.close).toHaveBeenCalled();
});

test("toMarkers: odd lots are smaller and sells point down", () => {
  const real = [
    { day: "2026-11-05", time: "09:30", side: "sell", price: 22000, shares: 100 },
    { day: "2026-11-05", time: "10:00", side: "buy", price: 21900, shares: 10, odd: true },
  ] as any;
  const m = toMarkers(real, [], "day");
  expect(m[0].shape).toBe("arrowDown");
  expect(m[0].position).toBe("aboveBar");
  expect(m[1].size).toBe(0.6);
});

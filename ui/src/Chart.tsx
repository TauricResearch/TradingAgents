import { useEffect, useRef, useState } from "react";
import {
  CandlestickSeries, LineStyle, createChart, createSeriesMarkers,
  type IChartApi, type IPriceLine, type ISeriesApi, type SeriesMarker, type Time, type UTCTimestamp,
} from "lightweight-charts";
import { getChart, type Alert, type Candle, type ChartData, type TradeMarker } from "./api";

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

const utc = (day: string, hm = "00:00"): UTCTimestamp => {
  const [y, m, d] = day.split("-").map(Number);
  const [h, mi] = hm.split(":").map(Number);
  // A fake-UTC timestamp: the same on every machine, used for ordering and matching only.
  return (Date.UTC(y, m - 1, d, h || 0, mi || 0) / 1000) as UTCTimestamp;
};

/** A candle's time: the date for daily bars, a timestamp for minute bars ("YYYY-MM-DD HH:MM"). */
const timeOf = (t: string, tf: string): Time => {
  if (tf === "day") return t.slice(0, 10);
  const [day, hm] = t.split(/[ T]/);
  return utc(day, hm?.slice(0, 5));
};

/** Candles in chart format: sorted, one per time, with today's live candle replacing or following the last. */
export function toCandles(candles: Candle[], today: Candle | null | undefined, tf: string) {
  const byTime = new Map<string | number, { time: Time; open: number; high: number; low: number; close: number }>();
  for (const c of [...(candles ?? []), ...(today ? [today] : [])]) {
    if (![c.o, c.h, c.l, c.c].every((x) => typeof x === "number" && Number.isFinite(x))) continue;
    const time = timeOf(c.t, tf);
    byTime.set(time as string | number, { time, open: c.o, high: c.h, low: c.l, close: c.c });
  }
  return [...byTime.values()].sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
}

/** Trade markers: real ones in colour, paper ones muted and labelled; odd lots are smaller. */
export function toMarkers(real: TradeMarker[], paper: TradeMarker[], tf: string): SeriesMarker<Time>[] {
  const make = (t: TradeMarker, paperTrade: boolean): SeriesMarker<Time> => {
    const buy = t.side === "buy";
    return {
      time: tf === "day" ? t.day : utc(t.day, t.time),
      position: buy ? "belowBar" : "aboveBar",
      shape: buy ? "arrowUp" : "arrowDown",
      color: paperTrade ? cssVar("--muted") || "#888" : buy ? cssVar("--up") || "#2a2" : cssVar("--down") || "#d33",
      text: paperTrade ? "GIẢ LẬP" : "",
      size: t.odd ? 0.6 : 1,
    };
  };
  const all = [...(real ?? []).map((t) => make(t, false)), ...(paper ?? []).map((t) => make(t, true))];
  return all.sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
}

const LEVEL_COLOR: Record<Alert["level"], string> = { watch: "#daa520", info: "#888", action: "#d33" };
const fmt = (n: number | null | undefined) => (n == null ? "—" : n.toLocaleString("vi-VN"));

/** One listing's candles with the plan's levels, the trades and the alerts. */
export default function Chart({ symbol }: { symbol: string }) {
  const [tf, setTf] = useState<"day" | "1m">("day");
  const [data, setData] = useState<ChartData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);

  useEffect(() => {
    let alive = true;
    setData(null); setError(null);
    getChart(symbol, tf)
      .then((d) => { if (alive) setData(d); })
      .catch((e: Error) => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [symbol, tf]);

  // Live: only today and the alerts change; the candles stay.
  useEffect(() => {
    let alive = true, events: EventSource | null = null, retry: number | undefined;
    const connect = () => {
      if (typeof EventSource === "undefined") return;
      events = new EventSource(`/api/events?symbol=${encodeURIComponent(symbol)}`);
      events.addEventListener("chart", (e) => {
        if (!alive) return;
        try {
          const p = JSON.parse((e as MessageEvent).data);
          setData((d) => (d ? { ...d, today: p.today ?? d.today, alerts: p.alerts ?? d.alerts } : d));
        } catch { console.warn("bad chart event"); }
      });
      events.onerror = () => {
        if (!alive) return;
        if (events?.readyState === EventSource.CLOSED) {
          events.close();
          retry = window.setTimeout(connect, 5000);
        }
      };
    };
    connect();
    return () => { alive = false; events?.close(); window.clearTimeout(retry); };
  }, [symbol]);

  const candles = data ? toCandles(data.candles, data.today?.candle, tf) : [];
  const empty = !!data && candles.length === 0;

  useEffect(() => {
    if (!data || empty || !box.current) return;
    const c = createChart(box.current, {
      autoSize: true,
      layout: { background: { color: cssVar("--bg") || "transparent" }, textColor: cssVar("--text"), attributionLogo: false },
      timeScale: { visible: true, timeVisible: tf !== "day" },
      rightPriceScale: { visible: true },
      crosshair: {},
      handleScroll: true, handleScale: true,
    });
    const s: ISeriesApi<"Candlestick"> = c.addSeries(CandlestickSeries, {
      upColor: cssVar("--up"), downColor: cssVar("--down"),
      borderUpColor: cssVar("--up"), borderDownColor: cssVar("--down"),
      wickUpColor: cssVar("--up"), wickDownColor: cssVar("--down"),
    });
    try { s.setData(candles as any); } catch (e) { console.warn("chart data rejected", e); }
    chartRef.current = c; seriesRef.current = s;
    const lines: IPriceLine[] = [];
    const line = (price: number | null | undefined, color: string, lineStyle: number, title: string) => {
      if (price != null) lines.push(s.createPriceLine({ price, color, lineStyle, lineWidth: 1, axisLabelVisible: true, title }));
    };
    const lv = data.levels;
    line(lv.stop, cssVar("--down"), LineStyle.Dashed, "Cắt lỗ");
    line(lv.take_profit, cssVar("--up"), LineStyle.Dashed, "Chốt lời");
    line(lv.cost, "#daa520", LineStyle.Dotted, "Giá vốn");
    for (const z of lv.entry_zone ?? []) line(z, cssVar("--up"), LineStyle.Dotted, "Vùng mua");
    try { createSeriesMarkers(s, toMarkers(data.real_trades, data.paper_trades, tf)); } catch (e) { console.warn("markers rejected", e); }
    c.timeScale().fitContent();
    return () => { c.remove(); chartRef.current = null; seriesRef.current = null; };
    // today's candle is applied by the effect below, so a live tick does not rebuild the chart
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, tf, empty, data?.candles, data?.levels, data?.real_trades, data?.paper_trades]);

  // Live tick: update only the last bar; zoom and scroll stay.
  useEffect(() => {
    const bar = toCandles([], data?.today?.candle, tf)[0];
    if (bar && seriesRef.current) {
      try { seriesRef.current.update(bar as any); } catch (e) { console.warn("live bar rejected", e); }
    }
  }, [data?.today, tf]);

  const alerts = data?.alerts ?? [];
  const lv = data?.levels;
  const trades = [
    ...(data?.real_trades ?? []).map((t) => ({ ...t, paper: false })),
    ...(data?.paper_trades ?? []).map((t) => ({ ...t, paper: true })),
  ];

  return (
    <div>
      <div className="row" style={{ display: "flex", gap: 12, alignItems: "center", marginBottom: 8 }}>
        <a href="#/">← Tổng quan</a>
        <h2 style={{ margin: 0 }}>{symbol}</h2>
        <button type="button" disabled={tf === "day"} onClick={() => setTf("day")}>Ngày</button>
        <button type="button" disabled={tf === "1m"} onClick={() => setTf("1m")}>1 phút</button>
      </div>
      {error && <div className="panel">Lỗi tải biểu đồ: {error}</div>}
      {!data && !error && <div className="panel">Đang tải…</div>}
      {empty && <div className="panel">Chưa có dữ liệu giá.</div>}
      {data && !empty && <div ref={box} style={{ height: 420, width: "100%" }} />}
      {data?.today?.source === "scan" && <small className="muted">giá quét mỗi 2 phút</small>}
      {data && (
        <>
          <section className="panel">
            <h3>Mức giá</h3>
            <ul>
              <li>Cắt lỗ: {fmt(lv?.stop)}</li>
              <li>Chốt lời: {fmt(lv?.take_profit)}</li>
              <li>Giá vốn: {fmt(lv?.cost)}</li>
              <li>Vùng mua: {lv?.entry_zone ? `${fmt(lv.entry_zone[0])} – ${fmt(lv.entry_zone[1])}` : "—"}</li>
              <li>{data.held ? "Đang nắm giữ" : "Chưa nắm giữ"}</li>
            </ul>
          </section>
          <section className="panel">
            <h3>Lệnh</h3>
            {trades.length === 0 ? <p>Chưa có lệnh.</p> : (
              <ul>
                {trades.map((t, i) => (
                  <li key={i}>
                    {t.day} {t.time} {t.side === "buy" ? "Mua" : "Bán"} {t.shares}{t.odd ? " (lô lẻ)" : ""} @ {fmt(t.price)}
                    {t.paper ? " · GIẢ LẬP" : ""}
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section className="panel">
            <h3>Cảnh báo</h3>
            {alerts.length === 0 ? <p>Không có.</p> : (
              <ul>
                {alerts.map((a, i) => (
                  <li key={i} style={{ color: LEVEL_COLOR[a.level] }}>{a.at} {a.message}</li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}

import { useEffect, useRef } from "react";
import {
  createChart, LineSeries, LineStyle, type IChartApi, type IPriceLine, type ISeriesApi, type UTCTimestamp,
} from "lightweight-charts";

type Props = { day: string; points: [string, number][]; stop: number | null; zone: [number, number] | null };

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** Chart data from "HH:MM" points: sorted, one value per time (the later wins), bad points dropped. */
export function toData(day: string, points: [string, number][]): { time: UTCTimestamp; value: number }[] {
  const [y, m, d] = day.split("-").map(Number);
  const byTime = new Map<number, number>();
  for (const [hm, price] of points ?? []) {
    const [h, mi] = String(hm).split(":").map(Number);
    // A fake-UTC timestamp: used for ordering only, the time axis is hidden.
    const time = Date.UTC(y, m - 1, d, h, mi) / 1000;
    if (!Number.isFinite(time) || typeof price !== "number" || !Number.isFinite(price)) continue;
    byTime.set(time, price);
  }
  return [...byTime.entries()].sort((a, b) => a[0] - b[0]).map(([t, v]) => ({ time: t as UTCTimestamp, value: v }));
}

/** A listing's line in the session, with the plan's levels drawn across it. */
export default function Sparkline({ day, points, stop, zone }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<ISeriesApi<"Line"> | null>(null);
  const lines = useRef<IPriceLine[]>([]);

  useEffect(() => {
    if (!box.current) return;
    const c = createChart(box.current, {
      autoSize: true,
      layout: { background: { color: "transparent" }, textColor: cssVar("--muted"), attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { visible: false } },
      rightPriceScale: { visible: false }, leftPriceScale: { visible: false },
      timeScale: { visible: false }, crosshair: { vertLine: { visible: false }, horzLine: { visible: false } },
      handleScroll: false, handleScale: false,
    });
    chart.current = c;
    series.current = c.addSeries(LineSeries, { lineWidth: 2, priceLineVisible: false, lastValueVisible: false });
    return () => { c.remove(); chart.current = null; series.current = null; lines.current = []; };
  }, []);

  const key = JSON.stringify([day, points, stop, zone]);
  useEffect(() => {
    const s = series.current;
    if (!s || !chart.current) return;
    s.applyOptions({ color: cssVar("--text") });
    try { s.setData(toData(day, points)); } catch (e) { console.warn("sparkline data rejected", e); }
    for (const l of lines.current) s.removePriceLine(l);
    lines.current = [];
    if (stop != null) lines.current.push(s.createPriceLine({ price: stop, color: cssVar("--down"), lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: false }));
    for (const level of zone ?? []) {
      lines.current.push(s.createPriceLine({ price: level, color: cssVar("--up"), lineStyle: LineStyle.Dotted, lineWidth: 1, axisLabelVisible: false }));
    }
    chart.current.timeScale().fitContent();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return <div ref={box} style={{ height: 48, width: "100%" }} />;
}

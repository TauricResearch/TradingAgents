import { useEffect, useRef, useState } from "react";
import { LineSeries, createChart, type IChartApi, type UTCTimestamp } from "lightweight-charts";
import { getReplay, replayAction, type ReplaySnapshot } from "./api";

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const fmt = (n: number) => n.toLocaleString("vi-VN");
const pct = (n: number) => (n >= 0 ? "+" : "") + n.toFixed(1).replace(".", ",") + "%";

const SPEEDS = [1, 10, 50, 100];

type Action = (action: string, body?: object) => void;

export function ReplayView({ data, onAction }: { data: ReplaySnapshot; onAction: Action }) {
  const chartBox = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);

  useEffect(() => {
    if (!chartBox.current || data.equity_curve.length === 0) return;
    if (chartRef.current) { chartRef.current.remove(); chartRef.current = null; }

    const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    const chart = createChart(chartBox.current, {
      width: chartBox.current.clientWidth,
      height: 300,
      layout: { background: { color: "transparent" }, textColor: dark ? "#ccc" : "#333" },
      grid: { vertLines: { visible: false }, horzLines: { color: dark ? "#333" : "#e8e8e8" } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false },
    });
    chartRef.current = chart;

    const equitySeries = chart.addSeries(LineSeries, {
      color: cssVar("--up") || "#26a69a", lineWidth: 2,
    });
    const benchSeries = chart.addSeries(LineSeries, {
      color: cssVar("--muted") || "#888", lineWidth: 1, lineStyle: 2,
    });
    const equityData = data.equity_curve.map((p) => ({
      time: (Date.parse(p.day + "T00:00:00Z") / 1000) as UTCTimestamp, value: p.equity,
    }));
    const benchData = data.equity_curve.map((p) => ({
      time: (Date.parse(p.day + "T00:00:00Z") / 1000) as UTCTimestamp, value: p.vn30_benchmark,
    }));
    equitySeries.setData(equityData);
    benchSeries.setData(benchData);
    chart.timeScale().fitContent();

    const onResize = () => { if (chartBox.current) chart.applyOptions({ width: chartBox.current.clientWidth }); };
    window.addEventListener("resize", onResize);
    return () => { window.removeEventListener("resize", onResize); chart.remove(); chartRef.current = null; };
  }, [data.equity_curve]);

  const { status, days, day_index, speed, stats, positions, trades, error } = data;
  const totalDays = days.length;
  const isIdle = status === "idle";
  const isRunning = status === "running" || status === "starting";
  const isPaused = status === "paused";
  const isDone = status === "done";

  return (
    <div className="replay-screen">
      <div className="replay-banner">
        {totalDays > 0
          ? `Backtest trên ${totalDays} phiên dữ liệu (${days[0]} → ${days[totalDays - 1]}). Kết quả chỉ mang tính tham khảo.`
          : "Backtest dữ liệu 1 phút từ market.db. Kết quả chỉ mang tính tham khảo."}
      </div>

      {error && <div className="replay-error">Lỗi: {error}</div>}

      <div className="replay-controls">
        {isIdle && <button onClick={() => onAction("start", { capital: stats.capital || 10_000_000, speed: 100 })}>Bắt đầu</button>}
        {isRunning && <button onClick={() => onAction("pause")}>Dừng tạm</button>}
        {isPaused && <button onClick={() => onAction("resume")}>Tiếp tục</button>}
        {(isRunning || isPaused) && <button onClick={() => onAction("stop")}>Dừng hẳn</button>}
        {isDone && <button onClick={() => onAction("start", { capital: stats.capital || 10_000_000, speed: 100 })}>Chạy lại</button>}

        {!isIdle && (
          <>
            <select value={speed} onChange={(e) => onAction("speed", { speed: Number(e.target.value) })}>
              {SPEEDS.map((s) => <option key={s} value={s}>×{s}</option>)}
            </select>
            <span className="replay-progress">{day_index + 1}/{totalDays} — {data.current_day}</span>
          </>
        )}
      </div>

      {data.equity_curve.length > 0 && (
        <>
          <div className="replay-chart" ref={chartBox} />

          <div className="replay-stats">
            <span>Vốn: {fmt(stats.capital)}</span>
            <span>Tài sản: {fmt(stats.equity)}</span>
            <span>Lãi/lỗ: {pct(stats.return_pct)}</span>
            <span>VN30: {pct(stats.vn30_pct)}</span>
            <span>Alpha: {pct(stats.alpha)}</span>
            <span>Max DD: {stats.max_drawdown.toFixed(1).replace(".", ",")}%</span>
          </div>

          {positions.length > 0 && (
            <table className="replay-table">
              <thead><tr><th>Mã</th><th>SL</th><th>Giá vốn</th><th>Giá</th><th>Lãi/lỗ</th></tr></thead>
              <tbody>
                {positions.map((p) => (
                  <tr key={p.symbol}>
                    <td>{p.symbol}</td><td>{p.shares}</td>
                    <td>{fmt(p.cost)}</td><td>{fmt(p.price)}</td>
                    <td className={p.price >= p.cost ? "up" : "down"}>
                      {pct((p.price / p.cost - 1) * 100)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {trades.length > 0 && (
            <table className="replay-table">
              <thead><tr><th>Ngày</th><th>Giờ</th><th>Mã</th><th>L/B</th><th>SL</th><th>Giá</th></tr></thead>
              <tbody>
                {trades.map((t, i) => (
                  <tr key={i}>
                    <td>{t.day}</td><td>{t.time ?? ""}</td><td>{t.symbol}</td>
                    <td className={t.side === "buy" ? "up" : "down"}>{t.side === "buy" ? "Mua" : "Bán"}</td>
                    <td>{t.shares}</td><td>{fmt(t.price)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </div>
  );
}

export default function Replay() {
  const [data, setData] = useState<ReplaySnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getReplay()
      .then((d) => { if (alive) setData(d); })
      .catch((e: Error) => { if (alive) setError(e.message); });

    const events = new EventSource("/api/events");
    events.addEventListener("replay", (e) => {
      if (!alive) return;
      try { setData(JSON.parse((e as MessageEvent).data)); } catch { /* ignore */ }
    });
    events.onerror = () => { if (!alive) return; };
    return () => { alive = false; events.close(); };
  }, []);

  const onAction: Action = (action, body) => {
    replayAction(action, body)
      .then(setData)
      .catch((e: Error) => setError(e.message));
  };

  if (error) return <div className="panel">Lỗi: {error}</div>;
  if (!data) return <div className="panel">Đang tải…</div>;
  return <ReplayView data={data} onAction={onAction} />;
}

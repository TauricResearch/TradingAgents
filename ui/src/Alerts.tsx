import { useEffect, useState } from "react";
import type { Alert, Overview } from "./api";
import { useOverview } from "./api";

const ALL_LEVELS: Alert["level"][] = ["action", "watch", "info"];
const LEVEL_LABEL: Record<string, string> = { action: "action", watch: "watch", info: "info" };
const INDEX_SYMBOLS = new Set(["VNINDEX", "VN30", "HNX", "HNXINDEX", "UPCOM", "THỊ TRƯỜNG"]);

function isClickable(symbol: string): boolean {
  return /^[A-Z0-9]{1,10}$/.test(symbol) && !INDEX_SYMBOLS.has(symbol);
}

export function AlertsView({ data }: { data: Overview }) {
  const [levels, setLevels] = useState<Set<Alert["level"]>>(new Set(["action", "watch"]));
  const [symbols, setSymbols] = useState<Set<string>>(new Set());

  const toggleLevel = (l: Alert["level"]) => {
    setLevels(prev => {
      const next = new Set(prev);
      if (next.has(l)) next.delete(l);
      else next.add(l);
      if (next.size === 0) return new Set(ALL_LEVELS);
      return next;
    });
  };

  const toggleSymbol = (s: string) => {
    setSymbols(prev => {
      const next = new Set(prev);
      if (next.has(s)) next.delete(s);
      else next.add(s);
      return next;
    });
  };

  const clearSymbols = () => setSymbols(new Set());

  const alertSymbols = Array.from(new Set(data.alerts.map((a: Alert) => a.symbol))).sort();
  const filtered = data.alerts.filter(
    (a: Alert) => levels.has(a.level) && (symbols.size === 0 || symbols.has(a.symbol))
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") window.location.hash = "#/"; };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="alerts-screen">
      <div className="alerts-header">
        <a href="#/" className="back">← Tổng quan</a>
        <h2>Cảnh báo hôm nay</h2>
      </div>

      <div className="filter-bar">
        <div className="filter-group">
          {ALL_LEVELS.map(l => (
            <button key={l} className={`level-toggle level-${l}`} aria-pressed={levels.has(l)}
              onClick={() => toggleLevel(l)}>{LEVEL_LABEL[l]}</button>
          ))}
        </div>
        <div className="filter-group">
          <button className={"chip" + (symbols.size === 0 ? " on" : "")} onClick={clearSymbols}>Tất cả</button>
          {alertSymbols.map(s => (
            <button key={s} className={"chip" + (symbols.has(s) ? " on" : "")}
              onClick={() => toggleSymbol(s)}>{s}</button>
          ))}
        </div>
      </div>

      <div className="alert-list">
        {data.alerts.length === 0 && <div className="muted">Chưa có cảnh báo hôm nay.</div>}
        {data.alerts.length > 0 && filtered.length === 0 && <div className="muted">Không có cảnh báo phù hợp.</div>}
        {filtered.map((a: Alert, i: number) => {
          const content = (
            <>
              <span className="alert-time">{a.at}</span>
              <span className={`alert-badge level-${a.level}`}>{a.level}</span>
              <strong className="alert-symbol">{a.symbol}</strong>
              <span className="alert-msg">{a.message}</span>
              {isClickable(a.symbol) && <span className="alert-arrow">↗</span>}
            </>
          );
          return isClickable(a.symbol)
            ? <a key={i} href={`#/chart/${a.symbol}`} className="alert-row" data-testid="alert-row">{content}</a>
            : <div key={i} className="alert-row not-clickable" data-testid="alert-row">{content}</div>;
        })}
      </div>

      <div className="alert-footer muted">
        {filtered.length} cảnh báo{data.scan.last_ok ? ` · cập nhật lúc ${data.scan.last_ok}` : ""}
      </div>
    </div>
  );
}

export default function Alerts() {
  const { data, error } = useOverview();
  if (!data) return <p>{error ? `Không đọc được dữ liệu: ${error}` : "Đang tải…"}</p>;
  return <>{error && <div className="banner" role="status">{error}</div>}<AlertsView data={data} /></>;
}

import { useEffect, useState } from "react";
import Account from "./Account";
import Alerts from "./Alerts";
import Chart from "./Chart";
import ErrorBoundary from "./ErrorBoundary";
import Overview from "./Overview";
import Replay from "./Replay";
import Status from "./Status";

const SCREENS = [
  { hash: "#/", label: "Tổng quan" },
  { hash: "#/account", label: "Tài khoản" },
  { hash: "#/alerts", label: "Cảnh báo" },
  { hash: "#/replay", label: "Backtest" },
  { hash: "#/status", label: "Trạng thái" },
];

function useHash() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(window.location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return hash;
}

export default function App() {
  const raw = useHash();
  const chartMatch = raw.match(/^#\/chart\/([A-Z0-9]+)$/);
  const hash = chartMatch ? raw : (SCREENS.some((s) => s.hash === raw) ? raw : "#/");
  return (
    <div className="app">
      <nav className="nav">
        <strong>TradingAgents</strong>
        {SCREENS.map((s) => (
          <a key={s.hash} href={s.hash} className={hash === s.hash ? "on" : ""}>{s.label}</a>
        ))}
      </nav>
      <main>
        <ErrorBoundary key={hash} fallback={<div className="panel">Có lỗi khi hiển thị trang này. Tải lại trang (F5); nếu vẫn lỗi, xem console.</div>}>
          {chartMatch
            ? <Chart symbol={chartMatch[1]} />
            : hash === "#/account" ? <Account />
            : hash === "#/alerts" ? <Alerts />
            : hash === "#/replay" ? <Replay />
            : hash === "#/status" ? <Status />
            : <Overview />}
        </ErrorBoundary>
      </main>
    </div>
  );
}

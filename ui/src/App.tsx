import { useEffect, useState } from "react";
import Account from "./Account";
import Chart from "./Chart";
import Control from "./Control";
import Dashboard from "./Dashboard";
import ErrorBoundary from "./ErrorBoundary";
import Replay from "./Replay";
import StatusBar from "./StatusBar";

const SCREENS = [
  { hash: "#/", label: "Dashboard" },
  { hash: "#/control", label: "Điều khiển" },
  { hash: "#/replay", label: "Backtest" },
];

const REDIRECTS: Record<string, string> = {
  "#/status": "#/control",
  "#/alerts": "#/",
  "#/reports": "#/control",
};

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
  const base = raw.split("?")[0];

  const redirect = REDIRECTS[base];
  if (redirect) {
    window.location.hash = redirect;
    return null;
  }

  const hash = chartMatch ? raw : (SCREENS.some((s) => s.hash === base) || base === "#/account" ? base : "#/");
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
            : hash === "#/control" ? <Control />
            : hash === "#/replay" ? <Replay />
            : <Dashboard />}
        </ErrorBoundary>
      </main>
      <StatusBar />
    </div>
  );
}

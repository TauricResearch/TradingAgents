import { useCallback, useEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { flushSync } from "react-dom";
import Account from "./Account";
import Chart from "./Chart";
import Control from "./Control";
import Dashboard from "./Dashboard";
import ErrorBoundary from "./ErrorBoundary";
import { NAV } from "./nav";
import Office from "./Office";
import PageSearch from "./PageSearch";
import Replay from "./Replay";
import StatusBar from "./StatusBar";
import ThemeButton from "./ThemeButton";
import TopbarInfo from "./TopbarInfo";

const ROUTES = NAV.flatMap((g) => g.items.map((i) => i.href));
const NARROW = "(max-width: 899.98px)";

const REDIRECTS: Record<string, string> = {
  "#/status": "#/control",
  "#/alerts": "#/",
  "#/reports": "#/control",
};

function useHash() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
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

  const hash = chartMatch ? raw : ROUTES.includes(base) ? base : "#/office";
  return (
    <Shell route={hash}>
      <ErrorBoundary key={hash} fallback={<div className="panel">Có lỗi khi hiển thị trang này. Tải lại trang (F5); nếu vẫn lỗi, xem console.</div>}>
        {chartMatch
          ? <Chart symbol={chartMatch[1]} />
          : hash === "#/" ? <Dashboard />
          : hash === "#/account" ? <Account />
          : hash === "#/control" ? <Control />
          : hash === "#/replay" ? <Replay />
          : <Office />}
      </ErrorBoundary>
    </Shell>
  );
}

/** The frame around every screen: sidebar (a drawer on narrow windows), top bar and status bar. */
function Shell({ route, children }: { route: string; children: ReactNode }) {
  const [menu, setMenu] = useState(false);
  const sidebar = useRef<HTMLElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  const close = useCallback(() => setMenu(false), []);

  useEffect(() => {
    if (menu) {
      const nav = sidebar.current;
      (nav?.querySelector<HTMLElement>(".nav-item.on") ?? nav?.querySelector<HTMLElement>(".nav-item"))?.focus();
    } else if (wasOpen.current) {
      opener.current?.focus();
    }
    wasOpen.current = menu;
  }, [menu]);

  useEffect(() => {
    if (!menu) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    const narrow = window.matchMedia(NARROW);
    const onWidth = (e: MediaQueryListEvent) => { if (!e.matches) close(); };
    window.addEventListener("keydown", onKey);
    narrow.addEventListener("change", onWidth);
    return () => {
      window.removeEventListener("keydown", onKey);
      narrow.removeEventListener("change", onWidth);
    };
  }, [menu, close]);

  // "#main" as a hash would be read as a route, so the skip link only moves the focus.
  const skip = (e: MouseEvent) => {
    e.preventDefault();
    document.getElementById("main")?.focus();
  };

  return (
    <div className="shell">
      <a className="skip-link" href="#main" onClick={skip} inert={menu}>Bỏ qua tới nội dung</a>
      <aside ref={sidebar} className={menu ? "sidebar open" : "sidebar"} id="sidebar">
        <nav aria-label="Điều hướng chính">
          <div className="brand">
            TradingAgents
            <button type="button" className="icon-btn only-narrow" aria-label="Đóng menu" onClick={close}>✕</button>
          </div>
          {NAV.map((g) => (
            <div key={g.label}>
              <div className="nav-group label">{g.label}</div>
              {g.items.map((i) => (
                <a key={i.href} href={i.href} className={route === i.href ? "nav-item on" : "nav-item"}
                  aria-current={route === i.href ? "page" : undefined} onClick={close}>{i.label}</a>
              ))}
            </div>
          ))}
        </nav>
      </aside>
      {menu && <div className="scrim" data-testid="scrim" onClick={close} />}
      <div className="main-col" inert={menu}>
        <header className="topbar">
          <button ref={opener} type="button" className="icon-btn only-narrow" aria-label="Mở menu"
            aria-expanded={menu} aria-controls="sidebar" onClick={() => setMenu(true)}>☰</button>
          {/* the search sits in the inert column: close the drawer before it takes the focus */}
          <PageSearch onShortcut={() => { if (menu) flushSync(close); }} />
          <div className="topbar-right">
            <TopbarInfo><ThemeButton /></TopbarInfo>
          </div>
        </header>
        <main id="main" className="content" tabIndex={-1}>
          {children}
          <StatusBar />
        </main>
      </div>
    </div>
  );
}

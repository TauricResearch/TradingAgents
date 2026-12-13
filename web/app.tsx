// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import type {
  DashboardConfig,
  EquityHistory,
  EquitySnapshot,
  PriceHistory,
  SnapshotQuery,
} from "../src/contracts/web.js";
import { parseInstrument } from "../src/data/instrument-key.js";
import "./app.css";
import { CompanySearch } from "./company-search.js";
import { Funds } from "./funds.js";
import { Listings } from "./listings.js";
import { Research } from "./research.js";

const periods = ["1mo", "3mo", "6mo", "1y", "2y", "5y"] as const;
const initial: SnapshotQuery = { symbol: "RELIANCE.NS", market: "india", exchange: "XNSE", period: "3mo" };
const number = (value: number | null | undefined, digits = 2) =>
  value == null || !Number.isFinite(value)
    ? "Unavailable"
    : new Intl.NumberFormat("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(
        value,
      );
function money(value: number | null | undefined, currency?: string | null): string {
  if (value == null || !Number.isFinite(value)) return "Unavailable";
  if (!currency) return number(value);
  try {
    return new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 2 }).format(
      value,
    );
  } catch {
    return `${number(value)} ${currency}`;
  }
}
function time(value: string | null | undefined) {
  if (!value) return "Observation time unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : `${new Intl.DateTimeFormat("en-GB", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "UTC",
      }).format(date)} UTC`;
}
function compactMoney(value: number | null | undefined, currency?: string | null) {
  if (value == null || !Number.isFinite(value) || !currency) return money(value, currency);
  try {
    return new Intl.NumberFormat("en-GB", {
      style: "currency",
      currency,
      notation: "compact",
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return money(value, currency);
  }
}
async function read<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.message ?? "The request failed");
  return body as T;
}

function PriceChart({ history }: { history: Pick<PriceHistory, "dates" | "closes" | "currency"> }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const plot = useRef({ left: 14, right: 718 });
  const [selected, setSelected] = useState<number | null>(null);
  const [width, setWidth] = useState(800);
  useEffect(() => {
    if (!canvas.current) return;
    const observer = new ResizeObserver((entries) => setWidth(entries[0]?.contentRect.width ?? 800));
    observer.observe(canvas.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!element || !context) return;
    const height = 290;
    const ratio = window.devicePixelRatio || 1;
    element.width = width * ratio;
    element.height = height * ratio;
    context.scale(ratio, ratio);
    const values = history.closes.filter(
      (value): value is number => value !== null && Number.isFinite(value),
    );
    if (!values.length) return;
    const low = Math.min(...values),
      high = Math.max(...values);
    const padding = Math.max((high - low) * 0.18, Math.abs(high) * 0.002, 0.01);
    const bottom = low - padding,
      top = high + padding;
    context.font = "12px Inter, system-ui, sans-serif";
    const priceTicks = Array.from({ length: 5 }, (_, index) => bottom + ((top - bottom) * index) / 4);
    const labelWidth = Math.max(...priceTicks.map((value) => context.measureText(number(value)).width));
    const left = 14,
      right = Math.max(left + 1, width - labelWidth - 24),
      endY = height - 40;
    plot.current = { left, right };
    const x = (index: number) => left + (index / Math.max(history.dates.length - 1, 1)) * (right - left);
    const y = (value: number) => 20 + ((top - value) / (top - bottom)) * (endY - 20);
    for (const value of priceTicks) {
      const vertical = y(value);
      context.strokeStyle = "#e9eeee";
      context.beginPath();
      context.moveTo(left, vertical);
      context.lineTo(right, vertical);
      context.stroke();
      context.fillStyle = "#405c53";
      context.fillText(number(value), right + 12, vertical + 4);
    }
    context.strokeStyle = "#71887f";
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(left, endY);
    context.lineTo(right, endY);
    context.lineTo(right, 20);
    context.stroke();
    context.fillStyle = "#405c53";
    const tickCount = Math.min(
      history.dates.length,
      Math.max(2, Math.min(6, Math.floor((right - left) / 105) + 1)),
    );
    for (let tick = 0; tick < tickCount; tick++) {
      const index = Math.round((tick * (history.dates.length - 1)) / Math.max(tickCount - 1, 1));
      const horizontal = x(index);
      context.beginPath();
      context.moveTo(horizontal, endY);
      context.lineTo(horizontal, endY + 5);
      context.stroke();
      context.textAlign = tick === 0 ? "left" : tick === tickCount - 1 ? "right" : "center";
      context.fillText(history.dates[index] ?? "", horizontal, endY + 23);
    }
    context.textAlign = "left";
    context.strokeStyle = "#147863";
    context.lineWidth = 2;
    context.beginPath();
    let connected = false;
    history.closes.forEach((value, index) => {
      if (value === null || !Number.isFinite(value)) {
        connected = false;
        return;
      }
      if (connected) context.lineTo(x(index), y(value));
      else context.moveTo(x(index), y(value));
      connected = true;
    });
    context.stroke();
    if (selected !== null) {
      const value = history.closes[selected];
      context.setLineDash([3, 4]);
      context.strokeStyle = "#9ab8ae";
      context.beginPath();
      context.moveTo(x(selected), 20);
      context.lineTo(x(selected), endY);
      context.stroke();
      context.setLineDash([]);
      if (value != null) {
        context.fillStyle = "#147863";
        context.beginPath();
        context.arc(x(selected), y(value), 4, 0, Math.PI * 2);
        context.fill();
      }
    }
  }, [history, width, selected]);
  return (
    <div className="chart-container">
      <div className="chart-axis-title">Price ({history.currency ?? "source currency"})</div>
      <div className="chart-reading" aria-live="polite">
        {selected === null
          ? "Move across the chart to inspect a session"
          : `${history.dates[selected]} · ${money(history.closes[selected], history.currency)}`}
      </div>
      <canvas
        ref={canvas}
        className="price-chart"
        tabIndex={0}
        role="img"
        aria-label={`Closing prices in ${history.currency ?? "source currency"}. Use left and right arrow keys to inspect sessions. The data table follows.`}
        onPointerMove={(event) => {
          const bounds = event.currentTarget.getBoundingClientRect();
          const index = Math.round(
            ((event.clientX - bounds.left - plot.current.left) /
              Math.max(plot.current.right - plot.current.left, 1)) *
              (history.dates.length - 1),
          );
          setSelected(Math.max(0, Math.min(history.dates.length - 1, index)));
        }}
        onPointerLeave={() => setSelected(null)}
        onKeyDown={(event) => {
          if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
          event.preventDefault();
          setSelected((current) =>
            Math.max(
              0,
              Math.min(history.dates.length - 1, (current ?? 0) + (event.key === "ArrowRight" ? 1 : -1)),
            ),
          );
        }}
      />
      <div className="chart-date-title">Date</div>
    </div>
  );
}

function App() {
  const [config, setConfig] = useState<DashboardConfig | null>(null);
  const [configError, setConfigError] = useState("");
  const [query, setQuery] = useState(initial);
  const parsed = parseInstrument(query.symbol);
  const explicitVenue =
    parsed.kind === "security" && parsed.id.includes(":") ? parsed.id.split(":")[0] : undefined;
  const [snapshot, setSnapshot] = useState<EquitySnapshot | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [settings, setSettings] = useState(false);
  const [funds, setFunds] = useState(false);
  const [listing, setListing] = useState<"etfs" | "ipos" | null>(null);
  const [research, setResearch] = useState(false);
  const active = useRef<AbortController | null>(null);
  const historyActive = useRef<AbortController | null>(null);
  const [historyPeriod, setHistoryPeriod] = useState<SnapshotQuery["period"] | null>(null);
  const [historyError, setHistoryError] = useState("");
  const load = useCallback(async (input: SnapshotQuery) => {
    active.current?.abort();
    historyActive.current?.abort();
    setHistoryPeriod(null);
    setHistoryError("");
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError("");
    setSnapshot(null);
    const params = new URLSearchParams({
      symbol: input.symbol,
      market: input.market,
      exchange: input.exchange,
      period: input.period,
    });
    if (input.end) params.set("end", input.end);
    try {
      const data = await read<EquitySnapshot>(`/api/equities/snapshot?${params}`, controller.signal);
      if (!controller.signal.aborted) setSnapshot(data);
    } catch (failure) {
      if (!controller.signal.aborted)
        setError(failure instanceof Error ? failure.message : "The request failed");
    } finally {
      if (active.current === controller) setBusy(false);
    }
  }, []);
  async function loadHistory(period: SnapshotQuery["period"]) {
    if (!snapshot) return;
    historyActive.current?.abort();
    const controller = new AbortController();
    historyActive.current = controller;
    setHistoryPeriod(period);
    setHistoryError("");
    const params = new URLSearchParams({
      symbol: snapshot.instrument,
      market: "global",
      period,
      end: snapshot.end,
    });
    try {
      const data = await read<EquityHistory>(`/api/equities/history?${params}`, controller.signal);
      if (controller.signal.aborted) return;
      if (data.history.error) throw new Error(data.history.error.message);
      setSnapshot((current) =>
        current?.instrument === data.instrument
          ? { ...current, history: data.history, period: data.period, end: data.end }
          : current,
      );
      setQuery((current) => ({ ...current, period }));
    } catch (failure) {
      if (!controller.signal.aborted)
        setHistoryError(failure instanceof Error ? failure.message : "History could not be updated");
    } finally {
      if (historyActive.current === controller) setHistoryPeriod(null);
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    read<DashboardConfig>("/api/config", controller.signal)
      .then(setConfig)
      .catch((failure) => {
        if (!controller.signal.aborted)
          setConfigError(failure instanceof Error ? failure.message : "Configuration unavailable");
      });
    void load(initial);
    return () => {
      controller.abort();
      active.current?.abort();
      historyActive.current?.abort();
    };
  }, [load]);
  const quote = snapshot?.quote.data;
  const history = snapshot?.history.data;
  const currency = quote?.instrument?.currency;
  const change = quote?.change_percent;
  const changeClass = change == null ? "" : change < 0 ? "negative" : "positive";
  const venue = snapshot?.instrument.startsWith("XNSE:")
    ? "NSE"
    : snapshot?.instrument.startsWith("XBOM:")
      ? "BSE"
      : "Global";
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="/" aria-label="TradingAgents home">
          <span className="brand-mark">T</span>
          <span>
            TradingAgents<small>Market workspace</small>
          </span>
        </a>
        <div className="sidebar-label">WORKSPACE</div>
        <button
          type="button"
          className={`nav-button ${!settings && !funds && !listing && !research ? "active" : ""}`}
          onClick={() => {
            setSettings(false);
            setFunds(false);
            setListing(null);
            setResearch(false);
          }}
        >
          <span className="nav-symbol" aria-hidden="true">
            ▦
          </span>
          Equities
        </button>
        <button
          type="button"
          className={`nav-button ${settings ? "active" : ""}`}
          onClick={() => {
            setSettings(true);
            setFunds(false);
            setListing(null);
            setResearch(false);
          }}
        >
          <span className="nav-symbol" aria-hidden="true">
            ⚙
          </span>
          Configuration
        </button>
        <button
          type="button"
          className={`nav-button ${funds ? "active" : ""}`}
          onClick={() => {
            setSettings(false);
            setFunds(true);
            setListing(null);
            setResearch(false);
          }}
        >
          Mutual funds
        </button>
        {(["etfs", "ipos"] as const).map((kind) => (
          <button
            type="button"
            key={kind}
            className={`nav-button ${listing === kind ? "active" : ""}`}
            onClick={() => {
              setListing(kind);
              setResearch(false);
              setSettings(false);
              setFunds(false);
            }}
          >
            {kind === "etfs" ? "ETFs" : "IPOs"}
          </button>
        ))}
        <button
          type="button"
          className={`nav-button ${research ? "active" : ""}`}
          onClick={() => {
            setResearch(true);
            setListing(null);
            setSettings(false);
            setFunds(false);
          }}
        >
          Research
        </button>
        <div className="sidebar-bottom">
          <span className={`connection-dot ${config ? "connected" : ""}`} />
          {config ? "Local service connected" : "Connecting to local service"}
          <small>{config ? `TradingAgents v${config.version}` : configError}</small>
        </div>
      </aside>
      <main className="workspace">
        <header className="topbar">
          <span>
            Research workspace{" "}
            <span className="breadcrumb">
              /{" "}
              {research
                ? "Research"
                : listing
                  ? listing.toUpperCase()
                  : settings
                    ? "Configuration"
                    : funds
                      ? "Mutual funds"
                      : "Equities"}
            </span>
          </span>
          <span className="local-label">LOCAL WORKSPACE</span>
        </header>
        {research ? (
          <Research configured={Boolean(config?.model)} />
        ) : listing ? (
          <Listings
            key={listing}
            kind={listing}
            openEquity={(symbol) => {
              const next = { ...query, symbol, market: "india" as const };
              setQuery(next);
              setListing(null);
              void load(next);
            }}
          />
        ) : funds ? (
          <Funds chart={(history) => <PriceChart history={history} />} />
        ) : settings ? (
          <div className="content">
            <div className="page-heading">
              <div>
                <h1>Configuration</h1>
                <p>Effective model settings and configured data capabilities.</p>
              </div>
            </div>
            {configError && (
              <div className="notice error" role="alert">
                {configError}
              </div>
            )}
            <section className="panel settings-panel">
              <div className="section-heading">
                <h2>Model connection</h2>
              </div>
              <dl className="settings-grid">
                <div>
                  <dt>Provider</dt>
                  <dd>{config?.model?.provider ?? "No model configured"}</dd>
                </div>
                <div>
                  <dt>Model</dt>
                  <dd>{config?.model?.name ?? "Unavailable"}</dd>
                </div>
                <div>
                  <dt>Endpoint</dt>
                  <dd>{config?.model?.endpoint ?? "Provider managed"}</dd>
                </div>
                <div>
                  <dt>Configured context</dt>
                  <dd>
                    {config?.model?.contextWindow
                      ? `${number(config.model.contextWindow, 0)} tokens`
                      : "Determined at research startup"}
                  </dd>
                </div>
                <div>
                  <dt>Thinking mode</dt>
                  <dd>{config?.model?.thinking ?? "Provider default"}</dd>
                </div>
                <div>
                  <dt>Tauric credential</dt>
                  <dd>{config?.credentials.tauric ? "Configured" : "Not configured"}</dd>
                </div>
              </dl>
            </section>
            <section className="panel">
              <div className="section-heading">
                <h2>Data capabilities</h2>
                <span className="secondary">Provider coverage varies by instrument</span>
              </div>
              <div className="capabilities">
                {config?.capabilities.map((capability) => (
                  <div className="capability" key={capability.id}>
                    <span>{capability.label}</span>
                    <span className={capability.configured ? "available-text" : "secondary"}>
                      {capability.configured ? "Configured" : "Not configured"}
                    </span>
                  </div>
                ))}
              </div>
            </section>
          </div>
        ) : (
          <div className="content">
            <div className="page-heading">
              <div>
                <h1>Equities</h1>
                <p>Explore exchange-aware prices and completed-session history.</p>
              </div>
              <span className="view-label">Market data</span>
            </div>
            <form
              className="lookup panel equity-lookup"
              onSubmit={(event) => {
                event.preventDefault();
                void load(query);
              }}
            >
              <label className="market-field">
                Market
                <select
                  value={query.market}
                  onChange={(event) =>
                    setQuery({ ...query, market: event.target.value as SnapshotQuery["market"] })
                  }
                >
                  <option value="india">India</option>
                  <option value="global">Global</option>
                </select>
              </label>
              {query.market === "india" && (
                <label className="exchange-field">
                  Exchange
                  <select
                    value={explicitVenue ?? query.exchange}
                    disabled={Boolean(explicitVenue)}
                    onChange={(event) =>
                      setQuery({ ...query, exchange: event.target.value as SnapshotQuery["exchange"] })
                    }
                  >
                    <option value="XNSE">NSE</option>
                    <option value="XBOM">BSE</option>
                    {explicitVenue && !["XNSE", "XBOM"].includes(explicitVenue) && (
                      <option value={explicitVenue}>{explicitVenue}</option>
                    )}
                  </select>
                </label>
              )}
              <CompanySearch
                value={query.symbol}
                market={query.market}
                exchange={
                  explicitVenue === "XBOM" ? "XBOM" : explicitVenue === "XNSE" ? "XNSE" : query.exchange
                }
                onChange={(symbol) =>
                  setQuery((current) => {
                    const venue = parseInstrument(symbol).id.split(":")[0];
                    return {
                      ...current,
                      symbol,
                      ...(venue === "XNSE" || venue === "XBOM" ? { exchange: venue } : {}),
                    };
                  })
                }
              />
              <label className="date-field">
                History through
                <input
                  type="date"
                  value={query.end ?? ""}
                  max={new Date().toISOString().slice(0, 10)}
                  onChange={(event) => {
                    const { end: _end, ...rest } = query;
                    setQuery(event.target.value ? { ...rest, end: event.target.value } : rest);
                  }}
                />
              </label>
              <button className="primary-button" type="submit" disabled={busy}>
                {busy ? "Loading…" : "Load instrument"}
              </button>
            </form>
            <div className="lookup-hint">
              Qualified symbols retain their exchange. Current quotes and historical prices carry their own
              observation dates.
            </div>
            {error && (
              <div className="notice error" role="alert">
                {error}
              </div>
            )}
            {busy && (
              <div className="loading-state" role="status">
                <span className="spinner" />
                Retrieving quote and history…
                <button
                  type="button"
                  className="cancel-button"
                  onClick={() => {
                    active.current?.abort();
                    setBusy(false);
                  }}
                >
                  Cancel
                </button>
              </div>
            )}
            {snapshot && (
              <>
                <div className="instrument-heading">
                  <div>
                    <span className="exchange-tag">{venue}</span>
                    <h2>{quote?.instrument?.name ?? snapshot.instrument.split(":").at(-1)}</h2>
                    <span className="canonical">
                      {snapshot.instrument.replace(/^XNSE:(.+)$/, "$1.NS").replace(/^XBOM:(.+)$/, "$1.BO")}
                    </span>
                  </div>
                  <span className="secondary">Retrieved {time(snapshot.requestedAt)}</span>
                </div>
                <div className="metrics">
                  <section className="metric">
                    <div className="metric-label">Latest quote</div>
                    <div className="metric-value">{money(quote?.price, currency)}</div>
                    <div className="metric-detail">
                      {quote?.quote_kind?.replaceAll("_", " ") ?? "Quote unavailable"}
                    </div>
                  </section>
                  <section className="metric">
                    <div className="metric-label">Session change</div>
                    <div className={`metric-value ${changeClass}`}>
                      {change == null ? "Unavailable" : `${change > 0 ? "+" : ""}${number(change)}%`}
                    </div>
                    <div className="metric-detail">
                      {quote?.change == null
                        ? "Change unavailable"
                        : `${quote.change > 0 ? "+" : ""}${money(quote.change, currency)}`}
                    </div>
                  </section>
                  <section className="metric">
                    <div className="metric-label">Session range</div>
                    <div className="metric-value metric-small">
                      {quote?.day?.low == null || quote.day.high == null
                        ? "Unavailable"
                        : `${number(quote.day.low)} – ${number(quote.day.high)}`}
                    </div>
                    <div className="metric-detail">{currency ?? "Currency unavailable"}</div>
                  </section>
                  <section className="metric">
                    <div className="metric-label">Market capitalization</div>
                    <div className="metric-value metric-small" title={money(quote?.market_cap, currency)}>
                      {compactMoney(quote?.market_cap, currency)}
                    </div>
                    <div className="metric-detail">As reported by the quote provider</div>
                  </section>
                </div>
                {snapshot.quote.error && (
                  <div className="notice" role="status">
                    <strong>Quote unavailable</strong> {snapshot.quote.error.message}
                  </div>
                )}
                <section className="panel history-panel" aria-busy={historyPeriod !== null}>
                  <div className="section-heading">
                    <div>
                      <h2>Price history</h2>
                      <span className="secondary">
                        {history
                          ? `${history.from ?? "Unknown start"} to ${history.through ?? "unknown end"} · ${history.price_basis ?? "Price basis unavailable"}`
                          : "Completed daily sessions"}
                      </span>
                    </div>
                    <fieldset className="periods" aria-label="History period">
                      {periods.map((period) => (
                        <button
                          type="button"
                          key={period}
                          aria-pressed={snapshot.period === period}
                          className={snapshot.period === period ? "selected" : ""}
                          onClick={() => void loadHistory(period)}
                        >
                          {period.toUpperCase()}
                        </button>
                      ))}
                    </fieldset>
                  </div>
                  {historyPeriod && (
                    <div className="notice" role="status">
                      Updating {historyPeriod.toUpperCase()} history…
                      <button
                        type="button"
                        className="cancel-button"
                        onClick={() => {
                          historyActive.current?.abort();
                          setHistoryPeriod(null);
                        }}
                      >
                        Cancel history update
                      </button>
                    </div>
                  )}
                  {historyError && (
                    <div className="notice error" role="alert">
                      {historyError}
                    </div>
                  )}
                  {history?.closes.some((value) => value !== null) ? (
                    <>
                      <div className="chart-axis-label">
                        Closing price · {history.currency ?? "source currency"}
                      </div>
                      <PriceChart key={snapshot.period} history={history} />
                    </>
                  ) : (
                    <div className="empty-state">
                      <h3>History unavailable</h3>
                      <p>
                        {snapshot.history.error?.message ??
                          "The provider returned no completed sessions for this window."}
                      </p>
                    </div>
                  )}
                  {history?.incomplete_because && (
                    <div className="notice">Coverage {history.incomplete_because.replaceAll("_", " ")}</div>
                  )}
                  <div className="chart-footer">
                    <span>{snapshot.history.source ?? "Source unavailable"}</span>
                    <span>{history ? `${history.dates.length} observations` : "No observations"}</span>
                  </div>
                </section>
                <section className="panel provenance">
                  <div className="section-heading">
                    <h2>Sources and observations</h2>
                  </div>
                  <div className="source-grid">
                    <div>
                      <span className="metric-label">Quote provider</span>
                      <strong>{snapshot.quote.source ?? "Unavailable"}</strong>
                      <span>{time(quote?.price_time)}</span>
                      <span>
                        {quote?.price_basis ?? "Price basis unavailable"}
                        {quote?.stale ? " · Stale" : ""}
                      </span>
                    </div>
                    <div>
                      <span className="metric-label">History provider</span>
                      <strong>{snapshot.history.source ?? "Unavailable"}</strong>
                      <span>
                        {history?.through ? `Through ${history.through}` : "Observation date unavailable"}
                      </span>
                      <span>
                        {history?.currency ?? "Currency unavailable"} ·{" "}
                        {history?.price_basis ?? "Price basis unavailable"}
                      </span>
                    </div>
                  </div>
                  {[...snapshot.quote.notes, ...snapshot.history.notes].length > 0 && (
                    <ul className="source-notes">
                      {[...new Set([...snapshot.quote.notes, ...snapshot.history.notes])].map((note) => (
                        <li key={note}>{note}</li>
                      ))}
                    </ul>
                  )}
                  {[...snapshot.quote.after, ...snapshot.history.after].length > 0 && (
                    <p className="source-notes">
                      Fallback after{" "}
                      {[...new Set([...snapshot.quote.after, ...snapshot.history.after])].join(", ")}
                    </p>
                  )}
                </section>
                {history && (
                  <details className="panel history-table">
                    <summary>
                      Daily observations <span>{history.dates.length} sessions</span>
                    </summary>
                    <div className="table-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th scope="col">Date</th>
                            <th scope="col">Open</th>
                            <th scope="col">High</th>
                            <th scope="col">Low</th>
                            <th scope="col">Close</th>
                            <th scope="col">Volume</th>
                            <th scope="col">State</th>
                          </tr>
                        </thead>
                        <tbody>
                          {history.dates.map((date, index) => (
                            <tr key={date}>
                              <th scope="row">{date}</th>
                              <td>{number(history.opens[index])}</td>
                              <td>{number(history.highs[index])}</td>
                              <td>{number(history.lows[index])}</td>
                              <td>{number(history.closes[index])}</td>
                              <td>{number(history.volumes[index], 0)}</td>
                              <td>{history.states[index] ?? "Final"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </details>
                )}
              </>
            )}
          </div>
        )}
        <footer className="workspace-footer">
          TradingAgents{" "}
          <span className="footer-note">Prices retain their source, exchange and observation time.</span>
        </footer>
      </main>
    </div>
  );
}

const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);

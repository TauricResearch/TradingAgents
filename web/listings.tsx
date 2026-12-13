import { useCallback, useEffect, useRef, useState } from "react";
import type {
  EtfDetails,
  EtfScreen,
  IpoCatalog,
  IpoDossier,
  ListingStatus,
  Observation,
} from "../src/contracts/web.js";
import { IpoDetails } from "./ipo.js";

const value = (input: number | string | null | undefined) =>
  input == null
    ? "Unavailable"
    : typeof input === "number"
      ? input.toLocaleString("en-IN", { maximumFractionDigits: 2 })
      : input;
function ListingVerification({ openEquity }: { openEquity: (symbol: string) => void }) {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<Observation<ListingStatus> | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const verifiedTicker = result?.data?.is_listed === true ? result.data.listed_ticker : null;
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  return (
    <div>
      <form
        className="lookup"
        onSubmit={async (event) => {
          event.preventDefault();
          active.current?.abort();
          const controller = new AbortController();
          active.current = controller;
          setBusy(true);
          setResult(null);
          setError("");
          try {
            const response = await fetch(`/api/listings/status?${new URLSearchParams({ query })}`, {
              signal: controller.signal,
            });
            const body = await response.json();
            if (!response.ok) throw new Error(body.error?.message ?? "Verification failed");
            if (!controller.signal.aborted) setResult(body);
          } catch (failure) {
            if (!controller.signal.aborted)
              setError(failure instanceof Error ? failure.message : "Verification failed");
          } finally {
            if (active.current === controller) setBusy(false);
          }
        }}
      >
        <label>
          Exchange symbol or company alias
          <input required maxLength={200} value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <button type="submit" className="primary-button" disabled={busy}>
          Verify listing
        </button>
      </form>
      {busy && (
        <div role="status">
          Verifying…{" "}
          <button
            type="button"
            onClick={() => {
              active.current?.abort();
              setBusy(false);
            }}
          >
            Cancel
          </button>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      {result && (
        <div role="status">
          <p>
            {result.data?.is_listed === true ? "Listing verified" : "Listing remains unverified"} ·{" "}
            {result.source}
          </p>
          {result.error && <p>{result.error.message}</p>}
          {result.data?.checks.map((check) => (
            <p key={check.symbol}>
              {check.symbol} · {check.reason} · {check.source}
            </p>
          ))}
          {verifiedTicker && (
            <button type="button" onClick={() => openEquity(verifiedTicker)}>
              Open listed equity
            </button>
          )}
        </div>
      )}
    </div>
  );
}
export function Listings({
  kind,
  openEquity,
}: {
  kind: "etfs" | "ipos";
  openEquity: (symbol: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [directory, setDirectory] = useState<EtfScreen | IpoCatalog | null>(null);
  const [detail, setDetail] = useState<EtfDetails | IpoDossier | null>(null);
  const [source, setSource] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);
  const load = useCallback(
    async (identifier?: string) => {
      active.current?.abort();
      const controller = new AbortController();
      active.current = controller;
      setBusy(true);
      setError("");
      setDetail(null);
      setSource("");
      const params = new URLSearchParams(
        kind === "etfs" ? { symbol: identifier ?? "" } : { query: identifier ?? "" },
      );
      try {
        const response = await fetch(`/api/${kind}${identifier ? `/details?${params}` : ""}`, {
          signal: controller.signal,
        });
        const body = await response.json();
        if (!response.ok) throw new Error(body.error?.message ?? "Request failed");
        if (controller.signal.aborted) return;
        const result = body as Observation<EtfScreen | IpoCatalog | EtfDetails | IpoDossier>;
        if (result.error) throw new Error(result.error.message);
        setSource([result.source, ...result.notes, ...result.after].filter(Boolean).join(" · "));
        if (identifier) setDetail(result.data as EtfDetails | IpoDossier);
        else setDirectory(result.data as EtfScreen | IpoCatalog);
      } catch (failure) {
        if (!controller.signal.aborted)
          setError(failure instanceof Error ? failure.message : "Request failed");
      } finally {
        if (active.current === controller) setBusy(false);
      }
    },
    [kind],
  );
  // The parent remounts this view when the asset kind changes.
  useEffect(() => {
    void load();
    return () => active.current?.abort();
  }, [load]);
  const etf = detail && "canonical_symbol" in detail ? detail : null;
  const ipo = detail && "prospectus" in detail ? detail : null;
  return (
    <div className="content listings-content">
      <div className="page-heading">
        <div>
          <h1>{kind === "etfs" ? "Indian ETFs" : "Indian IPOs"}</h1>
          <p>
            {kind === "etfs"
              ? "NSE directory and exchange-qualified snapshots."
              : "Offering disclosures and unofficial grey-market observations."}
          </p>
        </div>
      </div>
      <form
        className="lookup panel"
        onSubmit={(event) => {
          event.preventDefault();
          void load(query.trim());
        }}
      >
        <label>
          {kind === "etfs" ? "ETF symbol" : "Offering name"}
          <input
            required
            maxLength={kind === "etfs" ? 80 : 200}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={kind === "etfs" ? "NIFTYBEES.NS" : "Company name"}
          />
        </label>
        <button type="submit" className="primary-button" disabled={busy}>
          Load details
        </button>
        <button
          type="button"
          className="secondary-button"
          onClick={() => {
            setDirectory(null);
            void load();
          }}
        >
          Refresh directory
        </button>
      </form>
      {busy && (
        <div role="status">
          Loading…{" "}
          <button
            type="button"
            onClick={() => {
              active.current?.abort();
              setBusy(false);
            }}
          >
            Cancel
          </button>
        </div>
      )}
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {source && !ipo && <p className="secondary">{source}</p>}
      {directory && !detail && (
        <section className="panel">
          <h2>Directory</h2>
          <p>
            {directory.stale ? "Stale cached observations" : "Provider observations"} ·{" "}
            {"retrieved_at" in directory
              ? directory.retrieved_at
              : (directory.observed_at ?? "Observation date unavailable")}
          </p>
          {!directory.listings.length && <p>No entries available.</p>}
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>{kind === "etfs" ? "ETF" : "Offering"}</th>
                  <th>{kind === "etfs" ? "Price (INR)" : "Status"}</th>
                  <th>{kind === "etfs" ? "NAV (INR)" : "GMP / %"}</th>
                  <th>{kind === "etfs" ? "Turnover (crore INR)" : "Bidding dates"}</th>
                </tr>
              </thead>
              <tbody>
                {directory.listings.map((row) =>
                  "ticker" in row ? (
                    <tr key={row.canonical_symbol}>
                      <th>
                        <button type="button" onClick={() => void load(row.canonical_symbol)}>
                          {row.ticker}
                        </button>
                      </th>
                      <td>{value(row.price)}</td>
                      <td>
                        {value(row.nav)}
                        <small> {row.nav_date}</small>
                      </td>
                      <td>{value(row.turnover_cr)}</td>
                    </tr>
                  ) : (
                    <tr key={row.symbol}>
                      <th>
                        <button type="button" onClick={() => void load(row.name)}>
                          {row.name}
                        </button>
                      </th>
                      <td>{row.status}</td>
                      <td>
                        <span>{row.gmp == null ? "Unavailable" : `₹${value(row.gmp)}`}</span>
                        <small className="ipo-directory-percent">
                          {row.gmp != null && row.cut_off_price != null && row.cut_off_price > 0
                            ? `${value((row.gmp / row.cut_off_price) * 100)}%`
                            : "Percentage unavailable"}
                        </small>
                      </td>
                      <td>{value(row.dates_summary)}</td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {etf && (
        <section className="panel">
          <h2>{etf.name}</h2>
          <button type="button" onClick={() => openEquity(etf.canonical_symbol)}>
            Open price history
          </button>
          <p>
            {etf.canonical_symbol} · {etf.currency} · {value(etf.cluster)}
          </p>
          <dl className="settings-grid">
            <div>
              <dt>Price (INR)</dt>
              <dd>{value(etf.current_price)}</dd>
            </div>
            <div>
              <dt>Price observed</dt>
              <dd>{value(etf.price_time)}</dd>
            </div>
            <div>
              <dt>NAV (INR)</dt>
              <dd>{value(etf.nav)}</dd>
            </div>
            <div>
              <dt>NAV date</dt>
              <dd>{value(etf.nav_date)}</dd>
            </div>
            <div>
              <dt>Premium/discount (%)</dt>
              <dd>{value(etf.nav_premium_discount_pct)}</dd>
            </div>
            <div>
              <dt>NAV availability</dt>
              <dd>{etf.nav_status}</dd>
            </div>
            <div>
              <dt>50-session average</dt>
              <dd>{value(etf.dma_50)}</dd>
            </div>
            <div>
              <dt>200-session average</dt>
              <dd>{value(etf.dma_200)}</dd>
            </div>
            <div>
              <dt>RSI (14 sessions)</dt>
              <dd>{value(etf.rsi_14)}</dd>
            </div>
            <div>
              <dt>History through</dt>
              <dd>{value(etf.history_through)}</dd>
            </div>
          </dl>
          <p>
            {etf.price_basis ?? "Price basis unavailable"} · {etf.rsi_method}
          </p>
          <h3>Trailing price returns (%)</h3>
          {Object.entries(etf.returns).map(([period, result]) => (
            <p key={period}>
              {period} · {value(result)}
            </p>
          ))}
          <h3>Category peers</h3>
          {etf.peers.length ? (
            etf.peers.map((peer) => (
              <button
                type="button"
                key={peer.canonical_symbol}
                onClick={() => void load(peer.canonical_symbol)}
              >
                {peer.ticker}{" "}
              </button>
            ))
          ) : (
            <p>Unavailable</p>
          )}
          <p>
            Price source {value(etf.price_source)} · NAV source {value(etf.nav_source)}
          </p>
          {etf.directory_stale && <p className="notice">Directory observations are stale.</p>}
          {etf.warnings.map((warning) => (
            <p className="notice" key={warning}>
              {warning}
            </p>
          ))}
        </section>
      )}
      {ipo && <IpoDetails ipo={ipo} verification={<ListingVerification openEquity={openEquity} />} />}
    </div>
  );
}

import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import type { z } from "zod";
import type { Observation } from "../src/contracts/web.js";
import type { fundDetails, scheme } from "../src/data/mutual-funds.js";

type Fund = z.infer<typeof fundDetails>;
type Scheme = z.infer<typeof scheme>;
export function Funds({
  chart,
}: {
  chart: (history: { dates: string[]; closes: number[]; currency: string }) => ReactNode;
}) {
  const [query, setQuery] = useState("");
  const [date, setDate] = useState("");
  const [matches, setMatches] = useState<Scheme[]>([]);
  const [fund, setFund] = useState<Fund | null>(null);
  const [source, setSource] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  async function load(code?: string) {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError("");
    setFund(null);
    setSource("");
    setMatches([]);
    const params = new URLSearchParams(code ? { scheme: code } : { query });
    if (code && date) params.set("as_of", date);
    try {
      const response = await fetch(`/api/funds/${code ? "nav" : "search"}?${params}`, {
        signal: controller.signal,
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error?.message ?? "Request failed");
      if (controller.signal.aborted) return;
      const result = body as Observation<Fund | Scheme[]>;
      if (result.error) throw new Error(result.error.message);
      setSource([result.source, ...result.notes, ...result.after].filter(Boolean).join(" · "));
      if (code) setFund(result.data as Fund);
      else setMatches(result.data as Scheme[]);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Request failed");
    } finally {
      if (active.current === controller) setBusy(false);
    }
  }
  return (
    <div className="content funds-content">
      <div className="page-heading">
        <h1>Mutual funds</h1>
      </div>
      <form
        className="lookup panel"
        onSubmit={(event) => {
          event.preventDefault();
          void load(/^\d+$/.test(query.trim()) ? query.trim() : undefined);
        }}
      >
        <label>
          Scheme name or AMFI code
          <input required maxLength={200} value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <label>
          NAV through
          <input
            type="date"
            value={date}
            max={new Date().toISOString().slice(0, 10)}
            onChange={(event) => setDate(event.target.value)}
          />
        </label>
        <button type="submit" className="primary-button" disabled={busy}>
          Search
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
        <div role="alert" className="notice error">
          {error}
        </div>
      )}
      {source && <p className="secondary">{source}</p>}
      {matches.map((match) => (
        <div className="panel" key={match.schemeCode}>
          <button type="button" onClick={() => void load(String(match.schemeCode))}>
            {match.schemeName} · {match.schemeCode}
          </button>
        </div>
      ))}
      {!busy && source && !fund && matches.length === 0 && <p>No matching schemes.</p>}
      {fund && (
        <>
          <section className="panel">
            <h2>{fund.scheme_name}</h2>
            <p>
              AMFI {fund.scheme_code} · {fund.category ?? "Category unavailable"} · {fund.plan_type}
            </p>
            <p className="metric-value">
              ₹{fund.latest_nav.toLocaleString("en-IN", { maximumFractionDigits: 4 })}
            </p>
            <p>NAV observed {fund.nav_date}</p>
            <p>Expense ratio unavailable · Exit load unavailable</p>
            <h3>Trailing annualized returns</h3>
            {Object.entries(fund.returns_cagr).map(([period, value]) => (
              <p key={period}>
                {period} · {value == null ? "Unavailable" : `${value.toFixed(2)}%`}
              </p>
            ))}
          </section>
          <section className="panel">
            <h2>NAV history</h2>
            {chart({
              dates: fund.nav_series.map((point) => point.date),
              closes: fund.nav_series.map((point) => point.nav),
              currency: "INR",
            })}
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>NAV (INR)</th>
                  </tr>
                </thead>
                <tbody>
                  {fund.nav_series.map((point) => (
                    <tr key={point.date}>
                      <th scope="row">{point.date}</th>
                      <td>{point.nav.toLocaleString("en-IN", { maximumFractionDigits: 4 })}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

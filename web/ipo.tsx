import type { ReactNode } from "react";
import type { IpoDossier } from "../src/contracts/web.js";

const number = (input: number | null | undefined) =>
  input == null ? "Not disclosed" : input.toLocaleString("en-IN", { maximumFractionDigits: 2 });
const rupees = (input: number | null | undefined) => (input == null ? "Not disclosed" : `₹${number(input)}`);
function observed(input: string | null | undefined) {
  if (!input) return "Observation time unavailable";
  const date = new Date(input);
  return Number.isNaN(date.getTime())
    ? input
    : `${new Intl.DateTimeFormat("en-IN", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "Asia/Kolkata",
      }).format(date)} IST`;
}
export function IpoDetails({ ipo, verification }: { ipo: IpoDossier; verification: ReactNode }) {
  const data = ipo.prospectus;
  const low = data?.min_price ?? ipo.listing.min_price;
  const high = data?.cut_off_price ?? ipo.listing.cut_off_price;
  const band =
    low != null && high != null && low !== high ? `${rupees(low)} – ${rupees(high)}` : rupees(high ?? low);
  const gmpClass =
    ipo.listing.gmp == null || ipo.listing.gmp === 0 ? "" : ipo.listing.gmp < 0 ? "negative" : "positive";
  const issueFacts = [
    ["Total issue", data?.issue_size_cr],
    ["Fresh issue", data?.fresh_issue_cr],
    ["Offer for sale", data?.ofs_cr],
  ] as const;
  const source =
    ipo.prospectus_source && /^https:\/\/ipowatch\.in\//i.test(ipo.prospectus_source)
      ? ipo.prospectus_source
      : null;
  return (
    <article className="ipo-detail">
      <header className="ipo-heading">
        <div>
          <h2>{ipo.listing.name}</h2>
          <p className="secondary">{ipo.listing.dates_summary ?? "Bidding dates not disclosed"}</p>
        </div>
        <span className="ipo-status">{ipo.listing.status}</span>
      </header>
      <div className="ipo-summary">
        <div>
          <span>Price band</span>
          <strong>{band}</strong>
          <small>Per equity share</small>
        </div>
        <div>
          <span>Grey market premium</span>
          <strong className={gmpClass}>{rupees(ipo.listing.gmp)}</strong>
          <small>Unofficial premium per share</small>
        </div>
        <div>
          <span>GMP percentage</span>
          <strong className={gmpClass}>
            {ipo.listing_gain_pct == null ? "Not disclosed" : `${number(ipo.listing_gain_pct)}%`}
          </strong>
          <small>GMP ÷ upper offer price</small>
        </div>
        <div>
          <span>Minimum investment</span>
          <strong>{rupees(ipo.min_investment)}</strong>
          <small>
            {data?.lot_size == null ? "Lot size not disclosed" : `${number(data.lot_size)} shares per lot`}
          </small>
        </div>
      </div>
      <p className="ipo-gmp-note">GMP is an unofficial grey-market observation and can change.</p>
      {ipo.stale && <p className="notice">Cached observations · Retrieved {observed(ipo.retrieved_at)}</p>}
      {!data && (
        <p className="notice">
          Offering disclosures could not be retrieved. Refresh the directory to try again.
        </p>
      )}
      <div className="ipo-columns">
        <section className="panel ipo-section">
          <h3>Issue structure</h3>
          <p className="secondary">Amounts in crore INR</p>
          <dl className="ipo-facts">
            {issueFacts.map(([label, amount]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{number(amount)}</dd>
              </div>
            ))}
            <div>
              <dt>Exchange</dt>
              <dd>{data?.exchange ?? "Not disclosed"}</dd>
            </div>
            <div>
              <dt>Lot size</dt>
              <dd>{data?.lot_size == null ? "Not disclosed" : `${number(data.lot_size)} shares`}</dd>
            </div>
          </dl>
        </section>
        <section className="panel ipo-section">
          <h3>Use of proceeds</h3>
          {data?.objects_of_issue.length ? (
            <ul className="ipo-proceeds">
              {data.objects_of_issue.map((item) => (
                <li key={item.description}>
                  <span>{item.description}</span>
                  <strong>
                    {item.amount_cr == null ? "Amount not disclosed" : `₹${number(item.amount_cr)} cr`}
                  </strong>
                </li>
              ))}
            </ul>
          ) : (
            <p className="ipo-empty">Use-of-proceeds disclosures are unavailable from the source.</p>
          )}
        </section>
      </div>
      <section className="panel ipo-section">
        <h3>Reported financials</h3>
        {data?.financials.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Period</th>
                  <th>Revenue / income</th>
                  <th>Profit after tax</th>
                  <th>Net worth</th>
                  <th>Assets</th>
                </tr>
              </thead>
              <tbody>
                {data.financials.map((row) => (
                  <tr key={row.period}>
                    <th scope="row">{row.period}</th>
                    <td>{row.revenue ?? "Not disclosed"}</td>
                    <td>{row.pat ?? "Not disclosed"}</td>
                    <td>{row.net_worth ?? "Not disclosed"}</td>
                    <td>{row.assets ?? "Not disclosed"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="ipo-empty">Financial periods are unavailable from the source.</p>
        )}
      </section>
      <details className="panel ipo-section ipo-verification">
        <summary>Verify an exchange listing</summary>
        <p className="secondary">Enter a listing symbol or known company alias to open its equity history.</p>
        {verification}
      </details>
      <footer className="ipo-source">
        <div>
          {source ? (
            <a href={source} target="_blank" rel="noreferrer">
              View IPOWatch disclosures ↗
            </a>
          ) : (
            <span>Disclosure source unavailable</span>
          )}
          <span>Disclosures checked {observed(ipo.prospectus_retrieved_at)}</span>
        </div>
        <span>Directory retrieved {observed(ipo.retrieved_at)}</span>
      </footer>
      {ipo.warnings.map((warning) => (
        <p key={warning} className="notice">
          {warning}
        </p>
      ))}
    </article>
  );
}

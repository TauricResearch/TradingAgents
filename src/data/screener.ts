// SPDX-License-Identifier: Apache-2.0
import { load } from "cheerio";
import type { Call, DataProvider } from "./capabilities.js";
import { DataError } from "./errors.js";
import { parseInstrument } from "./instrument-key.js";

const SOURCE = "Screener.in";
type Facts = Record<string, string | number>;
function numeric(raw: string): number | undefined {
  const text = raw.trim().replaceAll(",", "").replace(/%$/, "").trim();
  if (!/^-?\d+(?:\.\d+)?$/.test(text)) return undefined;
  const value = Number(text);
  return Number.isFinite(value) ? value : undefined;
}
function extract(html: string) {
  const $ = load(html);
  const name = $("h1").first().text().trim();
  const facts: Facts = {};
  const ratios: Record<string, [string, number]> = {
    "Stock P/E": ["pe_ratio", 1],
    "Book Value": ["book_value_per_share", 1],
    ROCE: ["return_on_capital_employed_pct", 1],
    ROE: ["return_on_equity", 0.01],
    "Dividend Yield": ["dividend_yield", 0.01],
    "Face Value": ["face_value", 1],
  };
  for (const el of $("#top-ratios li").toArray()) {
    const item = $(el),
      label = item.find(".name").text().trim();
    const value = numeric(item.find(".number").first().text());
    if (value === undefined) continue;
    if (label === "Market Cap" && /Cr\.?\s*$/i.test(item.text())) facts.market_cap = value * 10_000_000;
    const metric = ratios[label];
    if (metric) facts[metric[0]] = value * metric[1];
  }
  const book = facts.book_value_per_share;
  const price = numeric(
    $("#top-ratios li")
      .filter((_, el) => $(el).find(".name").text().trim() === "Current Price")
      .find(".number")
      .first()
      .text(),
  );
  if (typeof book === "number" && book > 0 && price !== undefined) facts.price_to_book = price / book;
  const peers = $("#peers p")
    .first()
    .find("a")
    .toArray()
    .map((el) => $(el).text().trim())
    .filter(Boolean);
  if (peers[0]) facts.sector = peers[0];
  if (peers[1]) facts.industry = peers[1];
  const table = $("#profit-loss table.data-table").first();
  const period = table.find("thead tr").last().children("th").last().text().trim();
  const rows: Record<string, [string, number]> = {
    Sales: ["sales_inr_crore", 1],
    "Operating Profit": ["operating_profit_inr_crore", 1],
    "OPM %": ["operating_margin", 0.01],
    "Net Profit": ["net_profit_inr_crore", 1],
  };
  for (const el of table.find("tbody tr").toArray()) {
    const cells = $(el).children("td");
    const label = cells
      .first()
      .text()
      .replace(/[+\s]+$/g, "")
      .trim();
    const metric = rows[label],
      value = numeric(cells.last().text());
    if (metric && value !== undefined && period) {
      facts[metric[0]] = value * metric[1];
      facts.financial_period = period;
    }
  }
  return { name, facts };
}
export function screenerProvider(fetchImpl: typeof fetch = fetch): DataProvider {
  async function read(url: string, call?: Call) {
    const timeout = AbortSignal.timeout(10_000);
    const response = await fetchImpl(url, {
      signal: call?.signal ? AbortSignal.any([timeout, call.signal]) : timeout,
    });
    if (!response.ok) return undefined;
    const page = extract(await response.text());
    return page.name && Object.keys(page.facts).length ? page : undefined;
  }
  async function profile(key: string, call?: Call) {
    const { kind, id } = parseInstrument(key);
    if (kind !== "security" || !/^(XNSE|XBOM):/.test(id))
      throw new DataError("unsupported", "Screener covers Indian equities", { source: SOURCE });
    const code = id.slice(5);
    const aliases: Record<string, string> = { TATAMOTORS: "TMPV", "TATA-MOTORS": "TMPV", "L&T": "LT" };
    const url = `https://www.screener.in/company/${encodeURIComponent(aliases[code] ?? code)}/`;
    const consolidated = await read(`${url}consolidated/`, call).catch(() => undefined);
    call?.signal?.throwIfAborted();
    const facts: Facts = { ...consolidated?.facts };
    let name = consolidated?.name;
    if (
      ["market_cap", "pe_ratio", "book_value_per_share", "return_on_equity", "sales_inr_crore"].some(
        (field) => facts[field] === undefined,
      )
    ) {
      const standalone = await read(url, call).catch(() => undefined);
      call?.signal?.throwIfAborted();
      if (standalone && (!name || name === standalone.name)) {
        name = standalone.name;
        for (const [field, value] of Object.entries(standalone.facts)) {
          if (
            facts.financial_period &&
            standalone.facts.financial_period !== facts.financial_period &&
            (field.endsWith("_inr_crore") || field === "operating_margin")
          )
            continue;
          facts[field] ??= value;
        }
      }
    }
    if (!name)
      throw new DataError("unavailable", "Screener.in could not supply a company profile", {
        source: SOURCE,
      });
    return {
      ...facts,
      instrument: { key: id, name, venue: id.slice(0, 4), currency: "INR" },
      country: "India",
      financial_currency: "INR",
    };
  }
  return { name: SOURCE, capabilities: { profiles: { profile } } };
}

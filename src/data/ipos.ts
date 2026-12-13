// SPDX-License-Identifier: Apache-2.0
import { load } from "cheerio";
import { z } from "zod";
import type { Call, DataProvider, Sourced } from "./capabilities.js";
import { DataError } from "./errors.js";

const SOURCE = "IPOWatch";
const FEED = "https://ipowatch.in/ipo-grey-market-premium-latest-ipo-gmp/";
const amount = z.number().nullable();
export const ipoListing = z.object({
  symbol: z.string(),
  name: z.string(),
  status: z.enum(["Open", "Closed", "Listed", "Upcoming"]),
  gmp: amount,
  min_price: amount,
  cut_off_price: amount,
  listing_gain_reported: z.string().nullable(),
  dates_summary: z.string().nullable(),
  detail_url: z.string().nullable(),
});
export const ipoCatalog = z.object({
  retrieved_at: z.string(),
  stale: z.boolean(),
  listings: z.array(ipoListing),
});
const financialPeriod = z.object({
  period: z.string(),
  revenue: z.string().nullable(),
  expense: z.string().nullable(),
  net_worth: z.string().nullable(),
  pat: z.string().nullable(),
  assets: z.string().nullable(),
});
export const ipoProspectus = z.object({
  min_price: amount,
  cut_off_price: amount,
  issue_size_cr: amount,
  fresh_issue_cr: amount,
  ofs_cr: amount,
  exchange: z.string().nullable(),
  lot_size: amount,
  post_ipo_shares: amount,
  market_cap_cr: amount,
  objects_of_issue: z.array(z.object({ description: z.string(), amount_cr: amount })),
  financials: z.array(financialPeriod),
  debt_to_equity: amount,
  net_asset_value_per_share: amount,
  ronw: z.string().nullable(),
  roe: z.string().nullable(),
  ebitda_margin: z.string().nullable(),
  peers: z.array(
    z.object({
      company: z.string(),
      pe: z.string().nullable(),
      ronw: z.string().nullable(),
      revenue: z.string().nullable(),
    }),
  ),
});
export const ipoDossier = z.object({
  listing: ipoListing,
  prospectus: ipoProspectus.nullable(),
  prospectus_source: z.string().nullable(),
  prospectus_retrieved_at: z.string().nullable(),
  retrieved_at: z.string(),
  stale: z.boolean(),
  min_investment: amount,
  estimated_listing_price: amount,
  listing_gain_pct: amount,
  fresh_pct: amount,
  ofs_pct: amount,
  promoter_exit_flag: z.boolean().nullable(),
  disclosure_status: z.record(z.string(), z.enum(["available", "undisclosed"])),
  warnings: z.array(z.string()),
});
export interface Ipos {
  list(call?: Call): Promise<Sourced<z.infer<typeof ipoCatalog>>>;
  details(query: string, call?: Call): Promise<Sourced<z.infer<typeof ipoDossier>>>;
}
function numeric(text: string | undefined): number | null {
  const match = text?.replaceAll(",", "").match(/-?\d+(?:\.\d+)?/);
  return match ? Number(match[0]) : null;
}
function detailUrl(href: string | undefined): string | null {
  if (!href) return null;
  const url = new URL(href, FEED);
  if (url.protocol !== "https:" || url.hostname !== "ipowatch.in") return null;
  return url.href
    .replace("-gmp-grey-market-premium/", "/")
    .replace("-gmp-today/", "/")
    .replace("-ipo-gmp/", "-ipo/");
}
export function parseIpoCatalog(html: string): z.infer<typeof ipoListing>[] {
  const $ = load(html);
  const current = $("table")
    .toArray()
    .flatMap((table) => {
      const headings = $(table)
        .find("tr")
        .first()
        .find("th")
        .toArray()
        .map((cell) => $(cell).text().trim().toUpperCase());
      if (!headings.includes("IPO NAME") || !headings.includes("IPO GMP") || !headings.includes("STATUS"))
        return [];
      return $(table)
        .find("tr")
        .toArray()
        .flatMap((row) => {
          const cells = $(row).find("td");
          const cell = (heading: string) => cells.filter((index) => index === headings.indexOf(heading));
          const link = cell("IPO NAME").find("a").first();
          const name = link.text().trim();
          const status = cell("STATUS").text().trim();
          if (!name || !["Open", "Closed", "Listed", "Upcoming"].includes(status)) return [];
          const prices =
            cell("PRICE BAND")
              .text()
              .replaceAll(",", "")
              .match(/\d+(?:\.\d+)?/g)
              ?.map(Number) ?? [];
          const low = prices[0] ?? null;
          const high = prices.at(-1) ?? null;
          return [
            {
              symbol: name.toUpperCase().replaceAll(" ", "").replaceAll("&", "").slice(0, 12),
              name,
              status: status as z.infer<typeof ipoListing>["status"],
              gmp: numeric(cell("IPO GMP").text()),
              min_price: low !== null && low > 0 ? low : null,
              cut_off_price: high !== null && high > 0 ? high : null,
              listing_gain_reported:
                cell("Unlisted Price".toUpperCase())
                  .text()
                  .match(/\(([^)]+)\)/)?.[1] ?? null,
              dates_summary: cell("DATE").text().trim() || null,
              detail_url: detailUrl(link.attr("href")),
            },
          ];
        });
    });
  if (current.length) return current;
  return $("table tr")
    .toArray()
    .flatMap((row) => {
      const first = $(row).find("td.column-1");
      if (!first.length) return [];
      const link = first.find("a").first();
      const name = (link.length ? link.text() : (first.text().split("\n")[0] ?? ""))
        .replace(/[\d₹🔴🟢🟡\s().%]+$/u, "")
        .trim();
      if (!name || /company/i.test(name)) return [];
      const status =
        (["Open", "Closed", "Listed", "Upcoming"] as const).find((candidate) =>
          first.text().includes(candidate),
        ) ?? "Upcoming";
      const price = numeric($(row).find("td.column-4").text());
      return [
        {
          symbol: name.toUpperCase().replaceAll(" ", "").replaceAll("&", "").slice(0, 12),
          name: /(?:limited|ltd)$/i.test(name) ? name : `${name} Limited`,
          status,
          gmp: numeric($(row).find("td.column-2").text()),
          min_price: price,
          cut_off_price: price,
          listing_gain_reported: $(row).find("td.column-5").text().trim() || null,
          dates_summary: $(row).find("td.column-6").text().trim() || null,
          detail_url: detailUrl(link.attr("href")),
        },
      ];
    });
}
function financialRows(rows: string[][]) {
  const headings = rows[0] ?? [];
  if (/period/i.test(headings[0] ?? "") && headings.slice(1).some((value) => /\b\d{4}\b/.test(value))) {
    const metric = (pattern: RegExp, index: number) =>
      rows.slice(1).find((row) => pattern.test(row[0] ?? ""))?.[index] || null;
    return headings.slice(1).map((period, index) => ({
      period,
      revenue: metric(/revenue|total income/i, index + 1),
      expense: metric(/expense/i, index + 1),
      pat: metric(/profit after tax|^pat$/i, index + 1),
      assets: metric(/^assets|total assets/i, index + 1),
      net_worth: metric(/net worth/i, index + 1),
    }));
  }
  const column = (row: string[], pattern: RegExp) => {
    const index = headings.findIndex((heading) => pattern.test(heading));
    return index < 0 ? null : row[index] || null;
  };
  return rows
    .slice(1)
    .filter((row) => row.length >= 2 && row[0])
    .map((row) => ({
      period: row[0] as string,
      revenue: column(row, /revenue|sales/i),
      expense: column(row, /expense/i),
      pat: column(row, /profit after tax|pat|net profit/i),
      assets: column(row, /assets/i),
      net_worth: column(row, /net worth/i),
    }));
}
export function parseIpoProspectus(html: string): z.infer<typeof ipoProspectus> | null {
  const $ = load(html);
  const tables = $("table")
    .toArray()
    .map((table) =>
      $(table)
        .find("tr")
        .toArray()
        .map((row) =>
          $(row)
            .find("th,td")
            .toArray()
            .map((cell) => $(cell).text().trim()),
        ),
    );
  const summaryTable = tables.find((rows) =>
    rows.some((row) => /^(price band|issue price)$/i.test(row[0] ?? "")),
  );
  if (!summaryTable) return null;
  const summary = Object.fromEntries(
    summaryTable
      .filter((row) => row.length >= 2)
      .map((row) => [(row[0] as string).toLowerCase(), row[1] as string]),
  );
  const summaryValue = (pattern: RegExp) =>
    Object.entries(summary).find(([label]) => pattern.test(label))?.[1];
  const crores = (pattern: RegExp) => {
    const text = summaryValue(pattern);
    const amount = text?.match(/([\d,]+(?:\.\d+)?)\s*(?:crores?|cr)(?![a-z])/i)?.[1];
    return amount ? numeric(amount) : null;
  };
  const prices =
    summaryValue(/price band|issue price/)
      ?.replaceAll(",", "")
      .match(/\d+(?:\.\d+)?/g) ?? [];
  const cutoff = prices[1] ?? prices[0];
  const issueSize = crores(/issue size/);
  const fresh = crores(/fresh issue/);
  const reportedOfs = crores(/offer for sale/);
  const postShares = numeric(
    tables
      .flat()
      .find(
        (row) => row.length >= 4 && /^total$/i.test(row[0] ?? "") && /equity shares/i.test(row[1] ?? ""),
      )?.[3],
  );
  const financials = tables.find((rows) => /period/i.test(rows[0]?.[0] ?? "")) ?? [];
  const objects = tables.find((rows) => /objects|use of proceeds/i.test(rows[0]?.[0] ?? "")) ?? [];
  const peers =
    tables.find(
      (rows) => /^company$/i.test(rows[0]?.[0] ?? "") && rows[0]?.some((cell) => /p\/?e/i.test(cell)),
    ) ?? [];
  const lots = tables.flat().find((row) => /retail/i.test(row[0] ?? "") && /min/i.test(row[0] ?? ""));
  const kpis = Object.fromEntries(
    (
      tables.find((rows) =>
        rows.some((row) => /^(kpi|debt to equity|net asset value)/i.test(row[0] ?? "")),
      ) ?? []
    )
      .filter((row) => row.length >= 2)
      .map((row) => [(row[0] as string).toLowerCase(), row[1] as string]),
  );
  const kpi = (pattern: RegExp) => Object.entries(kpis).find(([label]) => pattern.test(label))?.[1] ?? null;
  return {
    min_price: prices[0] ? Number(prices[0]) : null,
    cut_off_price: cutoff ? Number(cutoff) : null,
    issue_size_cr: issueSize,
    fresh_issue_cr: fresh,
    ofs_cr:
      reportedOfs ??
      (issueSize !== null && fresh !== null ? Math.max(0, Number((issueSize - fresh).toFixed(2))) : null),
    exchange: summaryValue(/^listing at$|listing exchange/i) ?? null,
    lot_size: numeric(summaryValue(/^lot size$/i)) ?? numeric(lots?.[2]),
    post_ipo_shares: postShares,
    market_cap_cr:
      postShares !== null && cutoff ? Number(((postShares * Number(cutoff)) / 1e7).toFixed(2)) : null,
    objects_of_issue: objects.length
      ? objects
          .slice(1)
          .filter((row) => row.length >= 2 && row[0])
          .map((row) => ({ description: row[0] as string, amount_cr: numeric(row[1]) }))
      : $(".ipo-objectives li")
          .toArray()
          .map((item) => {
            const row = $(item).clone();
            row.find("span").remove();
            const text = row.text().trim();
            const split = text.lastIndexOf(":");
            return {
              description: split < 0 ? text : text.slice(0, split).trim(),
              amount_cr: split < 0 ? null : numeric(text.slice(split + 1)),
            };
          }),
    financials: financialRows(financials),
    debt_to_equity: numeric(kpi(/debt to equity/) ?? undefined),
    net_asset_value_per_share: numeric(kpi(/net asset value|nav/) ?? undefined),
    ronw: kpi(/ronw/),
    roe: kpi(/roe/),
    ebitda_margin: kpi(/ebitda margin/),
    peers: peers
      .slice(1)
      .filter((row) => row.length >= 3 && row[0])
      .map((row) => ({
        company: row[0] as string,
        pe: row[2] || null,
        ronw: row[3] || null,
        revenue: row[5] || null,
      })),
  };
}
function metrics(listing: z.infer<typeof ipoListing>, prospectus: z.infer<typeof ipoProspectus> | null) {
  const cutoff = prospectus?.cut_off_price ?? listing.cut_off_price;
  const total = prospectus?.issue_size_cr;
  const fresh = prospectus?.fresh_issue_cr;
  const ofs = prospectus?.ofs_cr;
  const freshAmount = fresh ?? (total != null && ofs != null ? Math.max(0, total - ofs) : null);
  const ofsAmount = ofs ?? (total != null && fresh != null ? Math.max(0, total - fresh) : null);
  const freshPct =
    total != null && total > 0 && freshAmount != null
      ? Number(((freshAmount / total) * 100).toFixed(1))
      : null;
  const ofsPct =
    total != null && total > 0 && ofsAmount != null ? Number(((ofsAmount / total) * 100).toFixed(1)) : null;
  return {
    min_investment:
      cutoff != null && cutoff > 0 && prospectus?.lot_size != null
        ? Number((cutoff * prospectus.lot_size).toFixed(2))
        : null,
    estimated_listing_price:
      cutoff != null && cutoff > 0 && listing.gmp !== null ? Number((cutoff + listing.gmp).toFixed(2)) : null,
    listing_gain_pct:
      cutoff != null && cutoff > 0 && listing.gmp !== null
        ? Number(((listing.gmp / cutoff) * 100).toFixed(2))
        : null,
    fresh_pct: freshPct,
    ofs_pct: ofsPct,
    promoter_exit_flag: ofsPct === null ? null : ofsPct > 60,
  };
}
export function ipoProvider(
  fetchImpl: typeof fetch = fetch,
  now: () => Date = () => new Date(),
): DataProvider {
  let cached: z.infer<typeof ipoCatalog> | undefined;
  async function html(url: string, call?: Call) {
    const timeout = AbortSignal.timeout(10_000);
    const signal = call?.signal ? AbortSignal.any([timeout, call.signal]) : timeout;
    const response = await fetchImpl(url, {
      signal,
      headers: { "User-Agent": "Mozilla/5.0", Accept: "text/html" },
    });
    if (!response.ok)
      throw new DataError("unavailable", "IPOWatch request failed", {
        source: SOURCE,
        status: response.status,
      });
    return response.text();
  }
  async function list(call?: Call) {
    call?.signal?.throwIfAborted();
    if (cached && now().getTime() - Date.parse(cached.retrieved_at) < 1_800_000)
      return structuredClone(cached);
    try {
      const listings = parseIpoCatalog(await html(FEED, call));
      if (!listings.length) throw new Error("No IPO directory rows found");
      cached = { retrieved_at: now().toISOString(), stale: false, listings };
      return structuredClone(cached);
    } catch {
      call?.signal?.throwIfAborted();
      if (cached) return structuredClone({ ...cached, stale: true });
      throw new DataError("unavailable", "IPOWatch directory is unavailable", { source: SOURCE });
    }
  }
  async function details(query: string, call?: Call) {
    const catalog = await list(call);
    const normalize = (text: string) =>
      text
        .toUpperCase()
        .replace(/\b(?:LIMITED|LTD|IPO)\b/g, "")
        .replace(/[^A-Z0-9]/g, "");
    const listing = catalog.listings.find(
      (row) => normalize(row.symbol) === normalize(query) || normalize(row.name) === normalize(query),
    );
    if (!listing)
      throw new DataError("no_data", "IPO was not found in the current directory", { source: SOURCE });
    const warnings: string[] = [];
    let prospectus: z.infer<typeof ipoProspectus> | null = null;
    if (listing.detail_url) {
      try {
        prospectus = parseIpoProspectus(await html(listing.detail_url, call));
      } catch {
        call?.signal?.throwIfAborted();
        warnings.push("IPO detail page is unavailable");
      }
    }
    if (!prospectus) warnings.push("Awaiting prospectus disclosure");
    if (catalog.stale)
      warnings.push("Directory refresh failed. Cached observations retain their original retrieval date.");
    const disclosureStatus = Object.fromEntries(
      Object.keys(ipoProspectus.shape).map((field) => {
        const disclosed = prospectus?.[field as keyof z.infer<typeof ipoProspectus>];
        return [
          field,
          disclosed == null || (Array.isArray(disclosed) && !disclosed.length)
            ? ("undisclosed" as const)
            : ("available" as const),
        ];
      }),
    );
    return {
      listing,
      prospectus,
      prospectus_source: prospectus ? listing.detail_url : null,
      prospectus_retrieved_at: prospectus ? now().toISOString() : null,
      retrieved_at: catalog.retrieved_at,
      stale: catalog.stale,
      ...metrics(listing, prospectus),
      disclosure_status: disclosureStatus,
      warnings,
    };
  }
  return { name: SOURCE, capabilities: { ipos: { list, details } } };
}

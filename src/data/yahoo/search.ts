import { z } from "zod";
import { DataError } from "../errors.js";
import { isInstrumentKey } from "../instrument-key.js";
import { defaultClient, searchListingKey } from "./provider.js";
export type ListingSearchClient = (query: string, signal: AbortSignal) => Promise<unknown>;
const result = z.object({
  quotes: z.array(
    z.object({
      symbol: z.string().optional(),
      exchange: z.string().optional(),
      quoteType: z.string().optional(),
      shortname: z.string().optional(),
      longname: z.string().optional(),
      isYahooFinance: z.boolean().optional(),
    }),
  ),
});
export function listingSearch(client?: ListingSearchClient) {
  const yahoo = defaultClient();
  const search =
    client ??
    ((query, signal) =>
      yahoo.search(
        query,
        { quotesCount: 30, newsCount: 0, enableFuzzyQuery: true },
        { fetchOptions: { signal } },
      ));
  return async (
    query: string,
    market: "india" | "global",
    exchange: "XNSE" | "XBOM",
    signal: AbortSignal,
  ) => {
    try {
      const response = result.parse(
        await search(query, AbortSignal.any([signal, AbortSignal.timeout(8000)])),
      );
      signal.throwIfAborted();
      const matches = response.quotes.flatMap((row) => {
        if (
          !row.symbol ||
          !row.exchange ||
          row.isYahooFinance === false ||
          !["EQUITY", "ETF"].includes(row.quoteType ?? "")
        )
          return [];
        const key = searchListingKey(row.symbol, row.exchange);
        if (!key || !isInstrumentKey(`security:${key}`)) return [];
        const mic = key.split(":")[0] ?? "";
        if (market === "india" ? mic !== exchange : ["XNSE", "XBOM"].includes(mic)) return [];
        return [
          { key, symbol: row.symbol, name: row.longname ?? row.shortname ?? row.symbol, exchange: mic },
        ];
      });
      const unique = new Map<string, (typeof matches)[number]>();
      for (const match of matches) if (!unique.has(match.key)) unique.set(match.key, match);
      return [...unique.values()].slice(0, 10);
    } catch {
      signal.throwIfAborted();
      throw new DataError(
        "unavailable",
        "Company suggestions are temporarily unavailable. Enter an exchange symbol to continue.",
        { source: "Yahoo" },
      );
    }
  };
}

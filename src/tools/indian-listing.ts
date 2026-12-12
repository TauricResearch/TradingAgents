// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import { type Clock, errorText } from "../contracts/index.js";
import type { Quotes } from "../data/capabilities.js";
import { exchangeQuote } from "../data/indian-market.js";
import { parseInstrument } from "../data/instrument-key.js";
import { defineTool } from "./tool.js";

const aliases: Readonly<Record<string, string>> = {
  "JIO PLATFORMS": "JPL",
  JIO: "JPL",
  "NTPC GREEN": "NTPCGREEN",
  "TATA TECH": "TATATECH",
  INFOSYS: "INFY",
};
export function listingStatusTool(quotes: Quotes, clock: Clock) {
  return defineTool({
    name: "indian_listing_status",
    description:
      "Verify a live NSE/BSE listing before IPO research. Accepts an exact symbol, an exchange-qualified symbol or a known company alias. A failed lookup leaves listing status unverified. Verified listings should use stock analysis.",
    kind: "data",
    parallelSafe: true,
    input: z.object({ query: z.string().trim().min(1) }),
    output: z.object({
      query: z.string(),
      is_listed: z.boolean().nullable(),
      listed_ticker: z.string().nullable(),
      name: z.string().nullable(),
      price: z.number().nullable(),
      price_time: z.string().nullable(),
      route: z.enum(["stock_analysis", "verification_required"]),
      checks: z.array(z.object({ symbol: z.string(), source: z.string().nullable(), reason: z.string() })),
    }),
    async run({ query }, { signal }) {
      const cleaned = query
        .toUpperCase()
        .replace(/\s+(LIMITED|LTD|CORP|CORPORATION)$/, "")
        .trim();
      const symbol = aliases[cleaned] ?? cleaned;
      const parsed = parseInstrument(symbol);
      const candidates = /^(XNSE|XBOM):/.test(parsed.id)
        ? [parsed.id]
        : /^[A-Z0-9][A-Z0-9.&_-]{0,14}$/.test(parsed.id)
          ? [`XNSE:${parsed.id}`, `XBOM:${parsed.id}`]
          : [];
      const answers = await Promise.allSettled(
        candidates.map((candidate) => quotes.quote(candidate, { signal })),
      );
      signal.throwIfAborted();
      const checks: { symbol: string; source: string | null; reason: string }[] = [];
      for (const [index, answer] of answers.entries()) {
        const candidate = candidates[index] as string;
        if (answer.status === "rejected") {
          checks.push({ symbol: candidate, source: null, reason: errorText(answer.reason) });
          continue;
        }
        const quote = answer.value.data;
        const identity = quote.instrument?.key ? parseInstrument(quote.instrument.key) : null;
        const price = quote.price;
        if (
          identity?.id !== candidate ||
          typeof price !== "number" ||
          !Number.isFinite(price) ||
          price <= 0 ||
          !quote.price_time ||
          quote.stale === true
        ) {
          checks.push({
            symbol: candidate,
            source: answer.value.source,
            reason: "Listing identity, price or quote timestamp could not be verified",
          });
          continue;
        }
        try {
          exchangeQuote(candidate, price, quote.price_time, clock());
        } catch {
          checks.push({
            symbol: candidate,
            source: answer.value.source,
            reason: "Quote timestamp is stale or invalid",
          });
          continue;
        }
        return {
          payload: {
            query,
            is_listed: true,
            listed_ticker: candidate,
            name: quote.instrument?.name ?? null,
            price,
            price_time: quote.price_time,
            route: "stock_analysis" as const,
            checks,
          },
          provenance: { source: answer.value.source, subject: candidate },
          summary: `${candidate} verified for stock analysis`,
        };
      }
      return {
        payload: {
          query,
          is_listed: null,
          listed_ticker: null,
          name: null,
          price: null,
          price_time: null,
          route: "verification_required" as const,
          checks,
        },
        provenance: {
          source: "NSE/BSE listing verification",
          notes: candidates.length
            ? ["No listing could be verified"]
            : ["An exact exchange symbol is required for this company name"],
        },
        summary: `${query} listing remains unverified`,
      };
    },
  });
}

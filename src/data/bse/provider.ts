// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import { addDays, dayOf, daysBetween, isCalendarDate } from "../../contracts/index.js";
import type { Call, DailyBar, DailyBars, DataProvider, Quote } from "../capabilities.js";
import { DataError } from "../errors.js";
import type { ExchangeTool } from "../exchange-mcp.js";
import { cachedHistory, exchangeQuote, indiaTime, minutes, quoteBatch } from "../indian-market.js";
import { parseInstrument } from "../instrument-key.js";

export type BseSettings = { gateway?: string; token?: string; mcp?: string };
export function bseSettings(env: NodeJS.ProcessEnv): BseSettings | undefined {
  if (env.TRADINGAGENTS_BSE_DATA_URL)
    return {
      gateway: env.TRADINGAGENTS_BSE_DATA_URL.replace(/\/+$/, ""),
      ...(env.TRADINGAGENTS_BSE_DATA_TOKEN ? { token: env.TRADINGAGENTS_BSE_DATA_TOKEN } : {}),
    };
  if (env.TRADINGAGENTS_BSE_MCP_QUOTE_URL) return { mcp: env.TRADINGAGENTS_BSE_MCP_QUOTE_URL };
  return undefined;
}

const numeric = z
  .union([z.number(), z.string().trim().min(1)])
  .transform(Number)
  .pipe(z.number());
const httpQuote = z.object({
  exchange: z.literal("BSE"),
  symbol: z.string(),
  price: numeric,
  observed_at: z.union([z.number(), z.string()]),
});
const scripCode = z
  .union([z.string(), z.number()])
  .transform(String)
  .pipe(z.string().regex(/^\d{6}$/));
const mcpQuote = z.object({
  scripcode: scripCode,
  symbol: z.string().optional(),
  LTP: numeric,
  as_on: z.string(),
});
const ohlcvPrice = numeric.pipe(z.number().positive());
const bar = z.object({
  date: z.string().refine(isCalendarDate),
  open: ohlcvPrice,
  high: ohlcvPrice,
  low: ohlcvPrice,
  close: ohlcvPrice,
  volume: numeric.pipe(z.number().nonnegative()),
});
const history = z.object({
  exchange: z.literal("BSE"),
  symbol: z.string(),
  price_basis: z.enum(["adjusted", "unadjusted"]),
  data: z.array(z.unknown()),
});

function mcpTime(value: string): string {
  const match = /^(\d{2}) ([A-Za-z]{3}) (\d{2}) \| (\d{2}:\d{2})$/.exec(value);
  if (!match) throw new Error("Invalid BSE timestamp");
  const month =
    "jan feb mar apr may jun jul aug sep oct nov dec".split(" ").indexOf((match[2] as string).toLowerCase()) +
    1;
  return `20${match[3]}-${String(month).padStart(2, "0")}-${match[1]}T${match[4]}:00+05:30`;
}

export function bseProvider(
  settings: BseSettings,
  callTool: ExchangeTool,
  fetchImpl: typeof fetch,
  now: () => Date,
): DataProvider {
  const source = settings.gateway ? "Configured BSE feed" : "BSE website via local MCP";
  function ticker(key: string) {
    const { kind, id } = parseInstrument(key);
    if (kind !== "security" || !/^XBOM:[A-Z0-9][A-Z0-9.&_-]*$/.test(id)) {
      throw new DataError("unsupported", "BSE serves BSE listings", { source });
    }
    return id.slice(5);
  }
  async function gateway(path: string, params: Record<string, string>, call?: Call): Promise<unknown> {
    const url = new URL(`${settings.gateway}/${path}`);
    url.search = new URLSearchParams(params).toString();
    const timeout = AbortSignal.timeout(8000);
    const response = await fetchImpl(url, {
      headers: settings.token ? { Authorization: `Bearer ${settings.token}` } : {},
      signal: call?.signal ? AbortSignal.any([call.signal, timeout]) : timeout,
    });
    if (!response.ok) throw new Error("BSE gateway unavailable");
    return response.json();
  }
  async function quote(key: string, call?: Call): Promise<Quote> {
    const code = ticker(key);
    try {
      if (settings.gateway) {
        const stock = httpQuote.parse(await gateway("quote", { symbol: code }, call));
        if (stock.symbol !== code) throw new Error("Mismatched listing");
        return exchangeQuote(`XBOM:${code}`, stock.price, stock.observed_at, now());
      }
      if (!settings.mcp) throw new Error("Missing BSE source");
      const numericCode = /^\d{6}$/.test(code);
      const scrip = numericCode
        ? code
        : scripCode.parse(
            await callTool(settings.mcp, "bse_get_scrip_code", { scripname: code }, call?.signal),
          );
      const stock = mcpQuote.parse(
        await callTool(settings.mcp, "bse_quote", { scripcode: scrip }, call?.signal),
      );
      if (stock.scripcode !== scrip || (!numericCode && stock.symbol?.toUpperCase() !== code))
        throw new Error("Mismatched listing");
      return exchangeQuote(`XBOM:${code}`, stock.LTP, mcpTime(stock.as_on), now());
    } catch {
      throw new DataError("unavailable", "BSE could not supply a valid current quote", { source });
    }
  }
  const daily = cachedHistory(async (key, window, call): Promise<DailyBars> => {
    const code = ticker(key);
    try {
      const local = indiaTime(now());
      const today = dayOf(local);
      const last = minutes(local) < 930 ? addDays(today, -1) : today;
      const end = window.to.localeCompare(last) <= 0 ? window.to : last;
      const page = history.parse(await gateway("history", { symbol: code, start: window.from, end }, call));
      if (page.symbol !== code) throw new Error("Mismatched listing");
      const rows = new Map<string, DailyBar>();
      for (const raw of page.data) {
        const result = bar.safeParse(raw);
        if (!result.success) continue;
        const { date } = result.data;
        if (date >= window.from && date <= end && !rows.has(date))
          rows.set(date, { ...result.data, revision: date === today ? "provisional" : "final" });
      }
      const bars = [...rows.values()].sort((a, b) => a.date.localeCompare(b.date));
      const through = bars.at(-1)?.date;
      if (!through || daysBetween(through, end) > 10) throw new Error("Stale BSE history");
      return {
        instrument: { key: `XBOM:${code}`, venue: "XBOM", currency: "INR" },
        price_basis: page.price_basis,
        bars,
        coverage: { from: bars[0]?.date ?? null, through, complete: null, missing_sessions: 0 },
        earlier_end: null,
      };
    } catch {
      throw new DataError("unavailable", "BSE could not supply valid history for this window", { source });
    }
  }, now);
  return {
    name: source,
    capabilities: {
      quotes: { quote, many: (keys, call) => quoteBatch(quote, keys, call) },
      ...(settings.gateway
        ? {
            priceHistory: {
              daily,
              dailyPair: async ([a, b], window, call) => {
                ticker(a);
                ticker(b);
                return [await daily(a, window, call), await daily(b, window, call)];
              },
            },
          }
        : {}),
    },
  };
}

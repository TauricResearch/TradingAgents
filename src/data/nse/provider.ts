// SPDX-License-Identifier: Apache-2.0

import { z } from "zod";
import { addDays, dayOf, daysBetween, isCalendarDate } from "../../contracts/index.js";
import type { Call, DailyBar, DailyBars, DataProvider, Quote, QuoteBatch } from "../capabilities.js";
import { DataError } from "../errors.js";
import type { ExchangeTool } from "../exchange-mcp.js";
import { parseInstrument } from "../instrument-key.js";

export type NseSettings = { quoteUrl: string; historyUrl: string };

export function nseSettings(env: NodeJS.ProcessEnv): NseSettings | undefined {
  if (!/^(1|true|yes)$/i.test(env.TRADINGAGENTS_NSE_MCP_ENABLED ?? "")) return undefined;
  return {
    quoteUrl: env.TRADINGAGENTS_NSE_MCP_QUOTE_URL || "https://mcp.nseindia.in/cmmkt/mcp",
    historyUrl: env.TRADINGAGENTS_NSE_MCP_HISTORY_URL || "https://mcp.nseindia.in/bhavcopy/cm/mcp",
  };
}

const QUOTE = "NSE CM Market MCP";
const HISTORY = "NSE Bhavcopy MCP";
const INDIA_OFFSET = 330 * 60_000;
const number = z
  .union([z.number(), z.string().trim().min(1)])
  .transform(Number)
  .pipe(z.number());
const stockQuote = z.object({
  stock: z.object({
    symbol: z.string(),
    lastTradedPrice: number.pipe(z.number().positive()),
    latestTimestamp: z.union([z.string(), z.number()]),
  }),
});
const sessionDay = z.string().refine(isCalendarDate);
const rawBar = z.object({
  symbol: z.string(),
  date: sessionDay,
  open: number.pipe(z.number().positive()),
  high: number.pipe(z.number().positive()),
  low: number.pipe(z.number().positive()),
  close: number.pipe(z.number().positive()),
  volume: number.pipe(z.number().nonnegative()),
});
const historyPage = z.object({
  symbol: z.string(),
  data: z.array(z.object({ symbol: z.string(), date: sessionDay }).passthrough()).min(1),
  next_end_date: sessionDay.nullish(),
});

export function isNseInstrument(key: string): boolean {
  const { kind, id } = parseInstrument(key);
  return kind === "security" && id.startsWith("XNSE:");
}

function ticker(key: string, source: string): string {
  if (!isNseInstrument(key)) throw new DataError("unsupported", "NSE serves NSE listings", { source });
  return parseInstrument(key).id.slice(5);
}

function instrument(code: string) {
  return { key: `XNSE:${code}`, venue: "XNSE", currency: "INR" };
}

function indiaTime(timestamp: Date): Date {
  return new Date(timestamp.getTime() + INDIA_OFFSET);
}

function minutes(local: Date): number {
  return local.getUTCHours() * 60 + local.getUTCMinutes();
}

function quotedAt(value: string | number): Date {
  if (typeof value === "number") return new Date(value * 1_000);
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value);
  const time = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?$/i;
  return time.test(value) && isCalendarDate(value.slice(0, 10))
    ? new Date(hasZone ? value : `${value}+05:30`)
    : new Date(Number.NaN);
}

export function nseProviders(settings: NseSettings, callTool: ExchangeTool, now: () => Date) {
  async function quote(key: string, call?: Call): Promise<Quote> {
    const code = ticker(key, QUOTE);
    try {
      const { stock } = stockQuote.parse(
        await callTool(settings.quoteUrl, "cm_get_stock_quote", { symbol: code }, call?.signal),
      );
      const time = quotedAt(stock.latestTimestamp);
      const current = now();
      const local = indiaTime(current);
      const weekday = local.getUTCDay();
      const minute = minutes(local);
      const trading = weekday > 0 && weekday < 6 && minute >= 555 && minute <= 930;
      const age = current.getTime() - time.getTime();
      if (
        stock.symbol !== code ||
        !Number.isFinite(age) ||
        age < 0 ||
        age > (trading ? 900_000 : 345_600_000)
      ) {
        throw new Error("NSE quote is stale, invalid or for another listing");
      }
      return {
        instrument: instrument(code),
        price: stock.lastTradedPrice,
        price_basis: "unadjusted",
        price_time: time.toISOString(),
        session_date: dayOf(indiaTime(time)),
        quote_kind: trading ? "delayed" : "last_session",
      };
    } catch {
      throw new DataError("unavailable", "NSE could not supply a valid current quote", { source: QUOTE });
    }
  }

  async function many(keys: readonly string[], call?: Call): Promise<QuoteBatch> {
    const answers = await Promise.allSettled(keys.map((key) => quote(key, call)));
    const batch: QuoteBatch = { quotes: [], errors: [] };
    for (const [index, answer] of answers.entries()) {
      const key = keys[index] as string;
      if (answer.status === "fulfilled") batch.quotes.push({ instrument: key, quote: answer.value });
      else if (answer.reason instanceof DataError)
        batch.errors.push({ instrument: key, message: answer.reason.message, kind: answer.reason.kind });
      else throw answer.reason;
    }
    return batch;
  }

  async function daily(key: string, window: { from: string; to: string }, call?: Call): Promise<DailyBars> {
    const code = ticker(key, HISTORY);
    const local = indiaTime(now());
    const today = dayOf(local);
    const completedThrough = minutes(local) < 930 ? addDays(today, -1) : today;
    const end = window.to.localeCompare(completedThrough) < 0 ? window.to : completedThrough;
    const sessions = new Map<string, DailyBar>();
    let cursor = end;
    let sawOlderSession = false;
    try {
      while (cursor >= window.from) {
        const page = historyPage.parse(
          await callTool(
            settings.historyUrl,
            "get_stock_history",
            {
              symbol: code,
              months: 3,
              endDate: cursor,
            },
            call?.signal,
          ),
        );
        if (page.symbol !== code || page.data.some((row) => row.symbol !== code)) {
          throw new Error("NSE returned history for another listing");
        }
        let earliest = cursor;
        for (const row of page.data) {
          if (row.date < window.from) sawOlderSession = true;
          if (row.date <= cursor && row.date < earliest) earliest = row.date;
          if (row.date < window.from || row.date > cursor || sessions.has(row.date)) continue;
          const validated = rawBar.safeParse(row);
          if (validated.success) {
            const { date, open, high, low, close, volume } = validated.data;
            sessions.set(date, {
              date,
              open,
              high,
              low,
              close,
              volume,
              revision: date === today ? "provisional" : "final",
            });
          }
        }
        if (earliest <= window.from || (!page.next_end_date && daysBetween(earliest, cursor) < 60)) break;
        const next = page.next_end_date ?? addDays(earliest, -1);
        if (next >= cursor) throw new Error("NSE history pagination did not advance");
        cursor = next;
      }
      const bars = [...sessions.values()].sort((a, b) => a.date.localeCompare(b.date));
      const latest = bars.at(-1)?.date;
      if (!latest || daysBetween(latest, end) > 10) throw new Error("NSE history is missing or stale");
      return {
        instrument: instrument(code),
        price_basis: "unadjusted",
        bars,
        // The exchange answer does not report all missing sessions or guarantee completeness.
        coverage: { from: bars[0]?.date ?? null, through: latest, complete: null, missing_sessions: 0 },
        earlier_end: sawOlderSession ? addDays(window.from, -1) : null,
      };
    } catch {
      throw new DataError("unavailable", "NSE could not supply valid history for this window", {
        source: HISTORY,
      });
    }
  }

  return {
    nseQuote: { name: QUOTE, capabilities: { quotes: { quote, many } } } satisfies DataProvider,
    nseHistory: {
      name: HISTORY,
      capabilities: {
        priceHistory: {
          daily,
          dailyPair: async ([first, second], window, call) => {
            ticker(first, HISTORY);
            ticker(second, HISTORY);
            return [await daily(first, window, call), await daily(second, window, call)];
          },
        },
      },
    } satisfies DataProvider,
  };
}

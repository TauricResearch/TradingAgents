// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * NSE as a provider: quotes and daily price history of Indian cash-market listings, over MCP. Two
 * servers answer: the live one for a quote (cm-market), the bhavcopy one for history. Only a key
 * that names NSE is this source's ("NSE:RELIANCE"); a bare ticker belongs to another source, so it
 * is declined as unsupported and the router asks the next.
 *
 * Prices are raw bhavcopy values with no corporate-action adjustment, which every result states
 * through `price_basis`: a split or bonus shows as a step in the series, not as a restated past.
 */

import type {
  Call,
  DailyBar,
  DailyBars,
  DataProvider,
  Instrument,
  Quote,
  QuoteBatch,
} from "../capabilities.js";
import { DataError } from "../errors.js";
import { parseInstrument } from "../instrument-key.js";
import type { McpToolClient } from "./client.js";

const NAME = "NSE";
/** Exchange prefixes this source answers for; NSE's cash market is one venue. */
const VENUES = new Set(["NSE", "NSEI"]);
/** The most months one history call may ask for, as the server limits a chunk. */
const CHUNK_MONTHS = 3;
/** How many chunks one window may take, so a far window cannot ask without end. */
const MAX_CHUNKS = 24;
/** Bhavcopy prices are not adjusted for corporate actions, and every result says so. */
const BASIS = "unadjusted";
/** When the cash market's regular session ends, India Standard Time. */
const SESSION_END = "15:30";

/** The live server's quote, as cm-market answers it. */
type LiveQuote = {
  updatedAt?: string;
  stock?: {
    symbol?: string;
    series?: string;
    openPrice?: number;
    highPrice?: number;
    lowPrice?: number;
    preClosePrice?: number;
    lastTradedPrice?: number;
    change?: number;
    perChange?: number;
    volume?: number;
    fiftyTwoWeekHigh?: number;
    fiftyTwoWeekLow?: number;
    latestTimestamp?: string;
  } | null;
};

/** The bhavcopy server's history chunk. */
type HistoryChunk = {
  symbol?: string;
  data?: {
    date?: string;
    open?: number;
    high?: number;
    low?: number;
    close?: number;
    volume?: number;
  }[];
  next_end_date?: string | null;
};

export type NseServers = { live: McpToolClient; history: McpToolClient };

export function nseProvider(servers: NseServers, options: { now?: () => Date } = {}) {
  const now = options.now ?? (() => new Date());

  const single = async (key: string, call?: Call): Promise<Quote> => {
    const symbol = symbolOf(key);
    const answer = await servers.live.call<LiveQuote>("cm_get_stock_quote", { symbol }, call?.signal);
    const stock = answer.stock;
    if (!stock || stock.lastTradedPrice === undefined)
      throw new DataError("no_data", `NSE has no quote for ${symbol}`, { source: NAME });
    return quoteOf(stock, symbol, now(), answer.updatedAt);
  };

  const daily = async (
    key: string,
    window: { from: string; to: string },
    signal?: AbortSignal,
  ): Promise<DailyBars> => {
    const symbol = symbolOf(key);
    const collected = new Map<string, DailyBar>();
    const today = istDate(now());
    let end: string = window.to;
    let earlier: string | null = null;
    let ranOut = false;
    for (let chunk = 0; chunk < MAX_CHUNKS; chunk++) {
      const answer: HistoryChunk = await servers.history.call<HistoryChunk>(
        "get_stock_history",
        { symbol, months: CHUNK_MONTHS, endDate: end },
        signal,
      );
      const rows = answer.data ?? [];
      for (const row of rows) {
        if (!row.date || row.date < window.from || row.date > window.to) continue;
        collected.set(row.date, barOf(row, today));
      }
      earlier = answer.next_end_date ?? null;
      const oldest = rows.reduce<string | undefined>(
        (least, row) => (row.date && (!least || row.date < least) ? row.date : least),
        undefined,
      );
      // Done once this chunk reaches past the window, or the server has nothing older.
      if (!earlier || (oldest && oldest <= window.from)) {
        ranOut = !earlier;
        break;
      }
      // An empty chunk inside the window still pages back, by the date the server gives.
      end = earlier;
    }
    const bars = [...collected.values()].sort((a, b) => a.date.localeCompare(b.date));
    const first = bars[0]?.date ?? null;
    const last = bars[bars.length - 1]?.date ?? null;
    const complete = first !== null && first <= window.from;
    return {
      instrument: instrumentOf(symbol),
      price_basis: BASIS,
      bars,
      coverage: {
        from: first,
        through: last,
        complete,
        ...(complete ? {} : { complete_reason: ranOut ? "insufficient_history" : "window_truncated" }),
        // The source states no first date of its own; what it served is all this call knows.
        missing_sessions: 0,
      },
      earlier_end: earlier,
    };
  };

  return {
    name: NAME,
    capabilities: {
      quotes: {
        quote: single,
        // One by one: a listing without a quote is said, and the rest stand.
        many: async (keys, call?) => {
          const answers = await Promise.allSettled(keys.map((key) => single(key, call)));
          const first = answers[0];
          if (first?.status === "rejected" && answers.every((answer) => answer.status === "rejected"))
            throw first.reason;
          return {
            quotes: answers.flatMap((answer, i) =>
              answer.status === "fulfilled" ? [{ instrument: keys[i] as string, quote: answer.value }] : [],
            ),
            errors: answers.flatMap((answer, i) =>
              answer.status === "rejected"
                ? [
                    {
                      instrument: keys[i] as string,
                      message: answer.reason instanceof Error ? answer.reason.message : String(answer.reason),
                      ...(answer.reason instanceof DataError ? { kind: answer.reason.kind } : {}),
                    },
                  ]
                : [],
            ),
          } satisfies QuoteBatch;
        },
      },
      priceHistory: {
        daily: (symbol: string, window: { from: string; to: string }, call?: Call) =>
          daily(symbol, window, call?.signal),
        // Both listings from NSE, or neither: a comparison must not mix sources.
        dailyPair: async (
          [first, second]: readonly [string, string],
          window: { from: string; to: string },
          call?: Call,
        ) => [await daily(first, window, call?.signal), await daily(second, window, call?.signal)],
      },
    },
  } satisfies DataProvider;
}

/**
 * The NSE symbol a key names. Only a key that says NSE is this source's; anything else is another
 * source's, said as unsupported so the router asks the next one rather than ending the call.
 */
function symbolOf(key: string): string {
  const parsed = parseInstrument(key);
  if (parsed.kind !== "security")
    throw new DataError("unsupported", `NSE serves listed securities only, not ${key}`, {
      source: NAME,
    });
  const prefixed = /^([A-Z0-9]{2,6}):(.+)$/.exec(parsed.id);
  if (!prefixed || !VENUES.has(prefixed[1] as string))
    throw new DataError("unsupported", `NSE serves keys that name it ("NSE:${parsed.id}"), not ${key}`, {
      source: NAME,
    });
  return prefixed[2] as string;
}

function instrumentOf(symbol: string): Instrument {
  return {
    key: `NSE:${symbol}`,
    currency: "INR",
    venue: "NSE",
    classification: { instrument_type: "stock" },
  };
}

function quoteOf(
  stock: NonNullable<LiveQuote["stock"]>,
  symbol: string,
  at: Date,
  updatedAt?: string,
): Quote {
  const traded = istInstant(stock.latestTimestamp);
  // While the day's session has not ended, the last price is not a close, and the quote says so.
  // After it the price stays "last traded": NSE's official close is an average, not the last trade.
  const open = stock.latestTimestamp?.slice(0, 10) === istDate(at) && istTime(at) < SESSION_END;
  return {
    instrument: { ...instrumentOf(symbol), ...(stock.series ? { name: stock.series } : {}) },
    quote_kind: open ? "intraday" : "last_traded",
    market_state: open ? "open" : "closed",
    price: stock.lastTradedPrice ?? null,
    price_basis: BASIS,
    price_time: traded ?? updatedAt ?? null,
    // The server states no staleness of its own; outside market hours its last price stands.
    stale: null,
    session_date: stock.latestTimestamp?.slice(0, 10) ?? null,
    previous_close: stock.preClosePrice ?? null,
    change: stock.change ?? null,
    change_percent: stock.perChange ?? null,
    change_from: "previous_close",
    day: {
      low: stock.lowPrice ?? null,
      high: stock.highPrice ?? null,
      open: stock.openPrice ?? null,
      volume: stock.volume ?? null,
    },
    range_52w: { low: stock.fiftyTwoWeekLow ?? null, high: stock.fiftyTwoWeekHigh ?? null },
  };
}

/** A bhavcopy row as a bar: the running session's own row is provisional, a closed one final. */
function barOf(row: NonNullable<HistoryChunk["data"]>[number], today: string): DailyBar {
  return {
    date: row.date as string,
    open: row.open ?? null,
    high: row.high ?? null,
    low: row.low ?? null,
    close: row.close ?? null,
    volume: row.volume ?? null,
    revision: (row.date as string) < today ? "final" : "provisional",
  };
}

/** Today's date at the exchange, whose sessions are dated in India Standard Time (UTC+05:30). */
function istDate(at: Date): string {
  return new Date(at.getTime() + 5.5 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

/** The time of day at the exchange, as HH:MM. */
function istTime(at: Date): string {
  return new Date(at.getTime() + 5.5 * 60 * 60 * 1000).toISOString().slice(11, 16);
}

/** An NSE timestamp ("2026-12-29 16:00:27", India Standard Time) as an instant. */
function istInstant(stamp?: string): string | undefined {
  if (!stamp) return undefined;
  const parts = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})$/.exec(stamp.trim());
  if (!parts) return undefined;
  return `${parts[1]}T${parts[2]}+05:30`;
}

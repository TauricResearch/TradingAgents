// SPDX-License-Identifier: Apache-2.0
import { dayOf, isCalendarDate } from "../contracts/index.js";
import type { Call, DailyBars, Quote, QuoteBatch } from "./capabilities.js";
import { DataError } from "./errors.js";

const INDIA_OFFSET = 330 * 60_000;
export function indiaTime(timestamp: Date): Date {
  return new Date(timestamp.getTime() + INDIA_OFFSET);
}

export function minutes(local: Date): number {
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

export function exchangeQuote(key: string, price: number, timestamp: string | number, current: Date): Quote {
  const time = quotedAt(timestamp);
  const local = indiaTime(current);
  const weekday = local.getUTCDay();
  const minute = minutes(local);
  const trading = weekday > 0 && weekday < 6 && minute >= 555 && minute <= 930;
  const age = current.getTime() - time.getTime();
  if (
    !Number.isFinite(price) ||
    price <= 0 ||
    !Number.isFinite(age) ||
    age < 0 ||
    age > (trading ? 900_000 : 345_600_000)
  ) {
    throw new Error("Quote has an invalid price or timestamp");
  }
  return {
    instrument: { key, venue: key.slice(0, 4), currency: "INR" },
    price,
    price_basis: "unadjusted",
    price_time: time.toISOString(),
    session_date: dayOf(indiaTime(time)),
    quote_kind: trading ? "delayed" : "last_session",
  };
}
export async function quoteBatch(
  quote: (key: string, call?: Call) => Promise<Quote>,
  keys: readonly string[],
  call?: Call,
): Promise<QuoteBatch> {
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

type Window = { from: string; to: string };
type ReadHistory = (key: string, window: Window, call?: Call) => Promise<DailyBars>;

export function cachedHistory(read: ReadHistory, now: () => Date): ReadHistory {
  const cache = new Map<string, DailyBars>();
  let bucket: number | undefined;
  return async (key, window, call) => {
    call?.signal?.throwIfAborted();
    const current = Math.floor(now().getTime() / 300_000);
    if (current !== bucket) {
      cache.clear();
      bucket = current;
    }
    const id = JSON.stringify([key, window.from, window.to]);
    const cached = cache.get(id);
    if (cached) return structuredClone(cached);
    const result = await read(key, window, call);
    if (bucket === current) {
      if (cache.size >= 128) cache.delete(cache.keys().next().value as string);
      cache.set(id, structuredClone(result));
    }
    return result;
  };
}

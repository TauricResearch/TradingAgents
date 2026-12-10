// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import { dayOf, daysBetween, isCalendarDate } from "../contracts/index.js";
import type { Call, DataProvider, Sourced } from "./capabilities.js";
import { DataError } from "./errors.js";

const SOURCE = "MFAPI";
const BASE = "https://api.mfapi.in/mf/";
export const scheme = z.object({ schemeCode: z.number().int().positive(), schemeName: z.string() });
const point = z.object({ date: z.string(), nav: z.number().positive() });
export const fundDetails = z.object({
  scheme_code: z.string(),
  scheme_name: z.string(),
  fund_house: z.string().nullable(),
  category: z.string().nullable(),
  scheme_type: z.string().nullable(),
  isin_growth: z.string().nullable(),
  plan_type: z.string(),
  expense_ratio: z.null(),
  exit_load: z.null(),
  track_record_years: z.string(),
  latest_nav: z.number(),
  nav_date: z.string(),
  returns_cagr: z.record(z.string(), z.number().nullable()),
  history_bars_available: z.number(),
  nav_series: z.array(point),
  source_url: z.string(),
  provenance: z.record(
    z.string(),
    z.object({
      source: z.string(),
      observed_on: z.string(),
      status: z.enum(["missing", "available", "stale", "unverified"]),
    }),
  ),
});
export interface MutualFunds {
  search(query: string, limit: number, call?: Call): Promise<Sourced<z.infer<typeof scheme>[]>>;
  details(
    identifier: string,
    asOf: string | undefined,
    call?: Call,
  ): Promise<Sourced<z.infer<typeof fundDetails>>>;
}
const input = z.object({
  meta: z.object({
    scheme_code: z.union([z.string(), z.number()]).optional(),
    scheme_name: z.string(),
    fund_house: z.string().nullish(),
    scheme_category: z.string().nullish(),
    scheme_type: z.string().nullish(),
    isin_growth: z.string().nullish(),
  }),
  data: z.array(z.object({ date: z.string(), nav: z.unknown() })),
});
function isoDay(raw: string): string {
  const [day, month, year] = raw.split("-");
  return `${year}-${month}-${day}`;
}
function navValue(raw: unknown): number | null {
  if (typeof raw !== "number" && typeof raw !== "string") return null;
  const value = Number(raw);
  return Number.isFinite(value) && value > 0 ? value : null;
}
export function mutualFundProvider(
  fetchImpl: typeof fetch = fetch,
  now: () => Date = () => new Date(),
): DataProvider {
  async function read<T>(url: URL, schema: z.ZodType<T>, call?: Call): Promise<T> {
    try {
      const timeout = AbortSignal.timeout(10_000);
      const response = await fetchImpl(url, {
        signal: call?.signal ? AbortSignal.any([timeout, call.signal]) : timeout,
      });
      if (!response.ok) throw new Error("MFAPI unavailable");
      return schema.parse(await response.json());
    } catch {
      call?.signal?.throwIfAborted();
      throw new DataError("unavailable", "MFAPI could not supply a valid response", { source: SOURCE });
    }
  }
  async function search(query: string, limit: number, call?: Call) {
    const url = new URL("search", BASE);
    url.searchParams.set("q", query.trim());
    return (await read(url, z.array(scheme), call)).slice(0, limit);
  }
  async function details(identifier: string, asOf: string | undefined, call?: Call) {
    let code = identifier.trim();
    if (!/^\d+$/.test(code)) {
      const [first] = await search(code, 1, call);
      if (!first) throw new DataError("no_data", "No matching Indian mutual fund", { source: SOURCE });
      code = String(first.schemeCode);
    }
    const url = new URL(code, BASE);
    const { meta, data } = await read(url, input, call);
    if (meta.scheme_code !== undefined && String(meta.scheme_code) !== code)
      throw new DataError("unavailable", "MFAPI returned another scheme", { source: SOURCE });
    const rows = data
      .map((row) => ({ ...row, day: isoDay(row.date) }))
      .filter((row) => isCalendarDate(row.day) && (!asOf || row.day <= asOf))
      .sort((a, b) => b.day.localeCompare(a.day));
    const latest = rows[0],
      nav = navValue(latest?.nav);
    if (!latest || nav === null)
      throw new DataError("no_data", "No valid latest NAV for this scheme and date", { source: SOURCE });
    const returns: Record<string, number | null> = {};
    for (const [period, offset] of Object.entries({
      "1M": 21,
      "6M": 125,
      "1Y": 250,
      "3Y": 750,
      "5Y": 1250,
    })) {
      const past = navValue(rows[offset]?.nav);
      const rate = past === null ? null : ((nav / past) ** (offset > 250 ? 250 / offset : 1) - 1) * 100;
      returns[period] = rate !== null && Number.isFinite(rate) ? Number(rate.toFixed(2)) : null;
    }
    const age = daysBetween(latest.day, asOf ?? dayOf(now()));
    const observedStatus = age < 0 ? "unverified" : age > 10 ? "stale" : "available";
    const observation = (value: number | null) =>
      ({
        source: url.href,
        observed_on: latest.day,
        status: value === null ? ("missing" as const) : observedStatus,
      }) as const;
    const recent = rows.slice(0, 1250).reverse();
    const sampled =
      recent.length <= 500
        ? recent
        : Array.from({ length: 500 }, (_, i) => recent[Math.round((i * (recent.length - 1)) / 499)]);
    return {
      scheme_code: code,
      scheme_name: meta.scheme_name,
      fund_house: meta.fund_house ?? null,
      category: meta.scheme_category ?? null,
      scheme_type: meta.scheme_type ?? null,
      isin_growth: meta.isin_growth ?? null,
      plan_type: /direct/i.test(meta.scheme_name) ? "Direct Plan" : "Regular Plan",
      expense_ratio: null,
      exit_load: null,
      track_record_years: `~${(rows.length / 250).toFixed(1)} Years (${rows.length.toLocaleString("en-US")} daily NAV points)`,
      latest_nav: nav,
      nav_date: latest.date,
      returns_cagr: returns,
      history_bars_available: rows.length,
      nav_series: sampled.flatMap((row) => {
        if (!row) return [];
        const value = navValue(row.nav);
        return value === null ? [] : [{ date: row.date, nav: value }];
      }),
      source_url: url.href,
      provenance: {
        latest_nav: observation(nav),
        ...Object.fromEntries(
          Object.entries(returns).map(([period, value]) => [`return_${period}`, observation(value)]),
        ),
      },
    };
  }
  return { name: SOURCE, capabilities: { mutualFunds: { search, details } } };
}

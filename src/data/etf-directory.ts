// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import type { Call, DataProvider, Sourced } from "./capabilities.js";
import { DataError } from "./errors.js";

const SOURCE = "NSE ETF directory";
const FEED = "https://www.nseindia.com/api/etf";
const optionalValue = z.number().nullable();
export const etfListing = z.object({
  ticker: z.string(),
  canonical_symbol: z.string(),
  nav_date: z.string().nullable(),
  observed_at: z.string().nullable(),
  assets: z.string(),
  cluster: z.string(),
  price: optionalValue,
  nav: optionalValue,
  turnover_cr: optionalValue,
  day_change_pct: optionalValue,
  price_to_nav_ratio: optionalValue,
  nav_premium_discount_pct: optionalValue,
  volume: optionalValue,
  high_52_week: optionalValue,
  low_52_week: optionalValue,
  expense_ratio: z.null(),
  exit_load: z.null(),
});
export const etfScreen = z.object({
  observed_at: z.string().nullable(),
  nav_date: z.string().nullable(),
  stale: z.boolean(),
  listings: z.array(etfListing),
  selected: etfListing.nullable(),
});
export interface EtfDirectory {
  screen(symbol: string | undefined, limit: number, call?: Call): Promise<Sourced<z.infer<typeof etfScreen>>>;
}
const page = z.object({
  timestamp: z.string().nullish(),
  navDate: z.string().nullish(),
  data: z.array(z.looseObject({ symbol: z.string().trim().min(1), assets: z.string().nullish() })).min(1),
});
type GroupRule = readonly [string, RegExp, RegExp?];
const rules: GroupRule[] = [
  [
    "debt_liquid",
    /liquid|1d ?rate|overnight|gilt|treps|debt|bond|t-?bill|sdl|constant maturity/,
    /liquid|gilt|1drate|debt/,
  ],
  ["silver", /silver/, /silv/],
  ["gold", /gold/, /gold/],
  ["international", /nasdaq|s&p 500|sp500|hang seng|us top|nyse fang/, /mon100|fang|masptop50|mom100/],
  [
    "banking",
    /nifty bank|bank nifty|psu bank|private bank|financial services|fin service/,
    /bankbees|psubnk|bankietf|kotakbk/,
  ],
  ["it", /nifty it|infotech|technology/, /itbees|itietf|tech/],
  ["auto", /nifty auto|automobile/, /autobees|autoi|evindia|growwev/],
  ["pharma", /pharma|healthcare/, /pharmabees|healthietf|healthy|pharmai/],
  ["psu_cpse", /cpse|bharat 22|psu/, /cpseetf|icicib22/],
  ["smallcap", /small ?cap|small 250/, /small|sml/],
  ["midcap", /mid ?cap|mid 150|midselect/, /mid/],
  ["nifty_next_50", /next 50|junior/, /juniorbees|nn50|next50/],
  ["thematic_factor", /momentum|low vol|alpha|equal weight|quality|dividend/],
  ["sensex", /sensex|bse 30/, /sensex/],
  [
    "nifty_50",
    /nifty ?50|^nifty( index)?$/,
    /niftybees|^(niftyietf|niftyetf|sbinifty50|niftyaxis|nifty1|hdfcnifty|bslnifty|setfnif50)$/,
  ],
];
function cluster(ticker: string, benchmark: string) {
  const asset = benchmark.toLowerCase(),
    symbol = ticker.toLowerCase();
  const found = rules.find(([, assets, symbols]) => assets.test(asset) || symbols?.test(symbol));
  return (
    found?.[0] ??
    asset
      .match(/[a-z]{3,}/g)
      ?.find(
        (word) =>
          ![
            "index",
            "fund",
            "etf",
            "total",
            "return",
            "tri",
            "exchange",
            "traded",
            "based",
            "price",
            "daily",
            "domestic",
          ].includes(word),
      ) ??
    "general"
  );
}
function number(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value !== "string" || !value.trim()) return null;
  const n = Number(value.replaceAll(",", ""));
  return Number.isFinite(n) ? n : null;
}
function positive(value: unknown) {
  const n = number(value);
  return n !== null && n > 0 ? n : null;
}
function listing(raw: z.infer<typeof page>["data"][number]): z.infer<typeof etfListing> {
  const price = positive(raw.ltP),
    nav = positive(raw.nav),
    traded = number(raw.trdVal);
  const ratio = price !== null && nav !== null ? price / nav : null;
  return {
    ticker: raw.symbol.toUpperCase(),
    canonical_symbol: `${raw.symbol.toUpperCase()}.NS`,
    nav_date: typeof raw.navDate === "string" ? raw.navDate : null,
    observed_at: typeof raw.lastUpdateTime === "string" ? raw.lastUpdateTime : null,
    assets: raw.assets ?? "",
    cluster: cluster(raw.symbol, raw.assets ?? ""),
    price,
    nav,
    turnover_cr: traded !== null && traded >= 0 ? Number((traded / 10_000_000).toFixed(2)) : null,
    day_change_pct: number(raw.per),
    price_to_nav_ratio: ratio === null ? null : Number(ratio.toFixed(4)),
    nav_premium_discount_pct: ratio === null ? null : Number(((ratio - 1) * 100).toFixed(2)),
    volume: number(raw.qty),
    high_52_week: positive(raw.wkhi),
    low_52_week: positive(raw.wklo),
    expense_ratio: null,
    exit_load: null,
  };
}
export function etfProvider(
  fetchImpl: typeof fetch = fetch,
  now: () => Date = () => new Date(),
): DataProvider {
  let cached: { time: number; data: z.infer<typeof etfScreen> } | undefined;
  async function fetchPage(signal: AbortSignal) {
    const headers = {
      Accept: "application/json, text/plain, */*",
      "Accept-Language": "en-US,en;q=0.9",
      "User-Agent": "Mozilla/5.0",
      Referer: "https://www.nseindia.com/",
    };
    try {
      const response = await fetchImpl(FEED, { signal, headers });
      if (!response.ok) throw new Error("NSE directory unavailable");
      return page.parse(await response.json());
    } catch {
      signal.throwIfAborted();
      const home = await fetchImpl("https://www.nseindia.com", { signal, headers });
      const cookie = home.headers
        .getSetCookie()
        .map((value) => value.split(";", 1)[0])
        .join("; ");
      const response = await fetchImpl(FEED, { signal, headers: { ...headers, Cookie: cookie } });
      if (!response.ok) throw new Error("NSE directory unavailable");
      return page.parse(await response.json());
    }
  }
  async function directory(call?: Call) {
    call?.signal?.throwIfAborted();
    if (cached && now().getTime() - cached.time < 900_000) return cached.data;
    try {
      const timeout = AbortSignal.timeout(8000),
        signal = call?.signal ? AbortSignal.any([timeout, call.signal]) : timeout;
      const input = await fetchPage(signal);
      const rows = input.data
        .map((raw) => {
          const row = listing(raw);
          return {
            ...row,
            nav_date: row.nav_date ?? input.navDate ?? null,
            observed_at: row.observed_at ?? input.timestamp ?? null,
          };
        })
        .sort((a, b) => (b.turnover_cr ?? -1) - (a.turnover_cr ?? -1));
      const data = {
        observed_at: input.timestamp ?? null,
        nav_date: input.navDate ?? null,
        stale: false,
        selected: null,
        listings: rows,
      };
      cached = { time: now().getTime(), data };
      return data;
    } catch {
      call?.signal?.throwIfAborted();
      if (cached) return { ...cached.data, stale: true };
      throw new DataError("unavailable", "NSE ETF directory is unavailable", { source: SOURCE });
    }
  }
  async function screen(symbol: string | undefined, limit: number, call?: Call) {
    const result = await directory(call);
    const ticker = symbol
      ?.trim()
      .toUpperCase()
      .replace(/^(XNSE|XBOM):/, "")
      .replace(/\.(NS|BO)$/, "");
    const target = ticker ? result.listings.find((row) => row.ticker === ticker) : undefined;
    const targetCluster = ticker ? (target?.cluster ?? cluster(ticker, "")) : undefined;
    const rows = ticker
      ? result.listings.filter((row) => row.ticker !== ticker && row.cluster === targetCluster)
      : result.listings;
    return structuredClone({ ...result, selected: target ?? null, listings: rows.slice(0, limit) });
  }
  return { name: SOURCE, capabilities: { etfs: { screen } } };
}

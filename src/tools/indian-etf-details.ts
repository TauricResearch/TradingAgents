// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import type { Clock } from "../contracts/index.js";
import type { Capabilities, DailyBar } from "../data/capabilities.js";
import { etfListing } from "../data/etf-directory.js";
import { indiaTime } from "../data/indian-market.js";
import { parseInstrument } from "../data/instrument-key.js";
import { defineTool } from "./tool.js";

const nullableNumber = z.number().nullable();
const windows = { "1W": 5, "1M": 21, "3M": 63, "6M": 126, "1Y": 200 } as const;

function historyMetrics(bars: DailyBar[]) {
  const closes = bars
    .map((bar) => bar.close)
    .filter((value): value is number => typeof value === "number" && Number.isFinite(value) && value > 0);
  const last = closes.at(-1);
  const returns = Object.fromEntries(
    Object.entries(windows).map(([label, count]) => {
      const base = label === "1Y" ? closes[0] : closes.at(-count);
      return [
        label,
        closes.length >= count && last !== undefined && base !== undefined
          ? Number(((last / base - 1) * 100).toFixed(2))
          : null,
      ];
    }),
  );
  function average(count: number) {
    return closes.length >= count
      ? closes.slice(-count).reduce((total, close) => total + close, 0) / count
      : null;
  }
  let rsi: number | null = null;
  if (closes.length >= 15) {
    const recent = closes.slice(-15);
    const changes = recent.slice(1).map((close, index) => close - (recent[index] as number));
    const gain = changes.reduce((total, change) => total + Math.max(change, 0), 0);
    const loss = changes.reduce((total, change) => total + Math.max(-change, 0), 0);
    rsi = loss > 0 ? Number((100 - 100 / (1 + gain / loss)).toFixed(1)) : gain > 0 ? 100 : 50;
  }
  return { returns, dma_50: average(50), dma_200: average(200), rsi_14: rsi };
}

export function etfDetailsTool(data: Capabilities, clock: Clock) {
  return defineTool({
    name: "indian_etf_details",
    description:
      "Indian ETF snapshot, dated NAV comparison, turnover and peers, 50/200-session averages, trailing price returns and 14-session simple-average RSI. Reports unavailable components explicitly. Current snapshot only.",
    kind: "data",
    parallelSafe: true,
    input: z.object({
      symbol: z
        .string()
        .trim()
        .toUpperCase()
        .regex(/^(?:(?:XNSE|XBOM):)?[A-Z0-9][A-Z0-9.&_-]{0,14}(?:\.(?:NS|BO))?$/),
    }),
    output: z.object({
      symbol: z.string(),
      currency: z.literal("INR"),
      canonical_symbol: z.string(),
      name: z.string(),
      day_change: nullableNumber,
      day_change_percent: nullableNumber,
      day_high: nullableNumber,
      day_low: nullableNumber,
      prev_close: nullableNumber,
      volume: nullableNumber,
      average_volume: nullableNumber,
      price_source: z.string().nullable(),
      nav_source: z.string().nullable(),
      current_price: nullableNumber,
      price_time: z.string().nullable(),
      nav: nullableNumber,
      nav_date: z.string().nullable(),
      benchmark: z.string().nullable(),
      cluster: z.string().nullable(),
      nav_premium_discount_pct: nullableNumber,
      price_to_nav_ratio: nullableNumber,
      nav_status: z.string(),
      turnover_cr: nullableNumber,
      turnover_basis: z.string().nullable(),
      liquidity_rating: z.string().nullable(),
      high_52_week: nullableNumber,
      low_52_week: nullableNumber,
      range_52_week_pct: nullableNumber,
      dma_50: nullableNumber,
      dma_200: nullableNumber,
      dma_50_diff_pct: nullableNumber,
      dma_200_diff_pct: nullableNumber,
      rsi_14: nullableNumber,
      rsi_method: z.string(),
      trend_signal: z.string().nullable(),
      returns: z.record(z.string(), nullableNumber),
      history_through: z.string().nullable(),
      price_basis: z.string().nullable(),
      expense_ratio: z.null(),
      exit_load: z.null(),
      peers: z.array(etfListing),
      directory_stale: z.boolean().nullable(),
      sources: z.record(z.string(), z.string()),
      warnings: z.array(z.string()),
    }),
    async run({ symbol }, { signal }) {
      const parsed = parseInstrument(symbol);
      const key = /^(XNSE|XBOM):/.test(parsed.id) ? parsed.id : `XNSE:${parsed.id}`;
      const ticker = key.replace(/^(XNSE|XBOM):/, "");
      const today = indiaTime(clock()).toISOString().slice(0, 10);
      const from = new Date(`${today}T00:00:00Z`);
      from.setUTCFullYear(from.getUTCFullYear() - 1);
      const results = await Promise.allSettled([
        data.quotes.quote(key, { signal }),
        data.etfs.screen(ticker, 5, { signal }),
        data.priceHistory.daily(key, { from: from.toISOString().slice(0, 10), to: today }, { signal }),
      ] as const);
      signal.throwIfAborted();
      const [quoteResult, directoryResult, historyResult] = results;
      const quote = quoteResult.status === "fulfilled" ? quoteResult.value : null;
      const directory = directoryResult.status === "fulfilled" ? directoryResult.value : null;
      const history = historyResult.status === "fulfilled" ? historyResult.value : null;
      // NSE directory prices describe NSE listings, even when a BSE alias shares the symbol.
      const selected = key.startsWith("XNSE:") ? directory?.data.selected : null;
      const price = quote?.data.price ?? selected?.price ?? null;
      const nav = selected?.nav ?? null;
      const ratio = price !== null && price > 0 && nav !== null && nav > 0 ? price / nav : null;
      const premium = ratio === null ? null : Number(((ratio - 1) * 100).toFixed(2));
      const volume = quote?.data.day?.volume;
      const estimatedTurnover =
        typeof volume === "number" && volume >= 0 && price !== null ? (volume * price) / 10_000_000 : null;
      const turnover = selected?.turnover_cr ?? estimatedTurnover;
      const high = quote?.data.range_52w?.high ?? selected?.high_52_week ?? null;
      const low = quote?.data.range_52w?.low ?? selected?.low_52_week ?? null;
      const bars =
        history?.data.bars.filter(
          (bar) => bar.date >= from.toISOString().slice(0, 10) && bar.date <= today,
        ) ?? [];
      const metrics = historyMetrics(bars);
      const difference = (average: number | null) =>
        price !== null && average !== null && average > 0
          ? Number(((price / average - 1) * 100).toFixed(2))
          : null;
      const sources: Record<string, string> = {};
      if (quote) sources.quote = quote.source;
      if (directory) sources.directory = directory.source;
      if (history) sources.history = history.source;
      const warnings = results.flatMap((result, index) =>
        result.status === "rejected"
          ? [`${["Quote", "NSE directory", "Price history"][index]} unavailable`]
          : result.value.notes,
      );
      if (directory?.data.stale)
        warnings.push(
          "NSE directory refresh failed. Cached observations are shown with their original dates.",
        );
      if (history?.data.coverage.complete === false) warnings.push("Price history coverage is incomplete.");
      const trend =
        price !== null && metrics.dma_50 !== null && metrics.dma_200 !== null
          ? price >= metrics.dma_50 && metrics.dma_50 >= metrics.dma_200
            ? "Bullish Uptrend (Above 50 & 200 DMA)"
            : price >= metrics.dma_200
              ? "Moderate Bullish (Above 200 DMA)"
              : "Bearish / Correction Phase (Below 200 DMA)"
          : null;
      const payload = {
        symbol: key,
        currency: "INR" as const,
        canonical_symbol: `${ticker}.${key.startsWith("XNSE:") ? "NS" : "BO"}`,
        name: quote?.data.instrument?.name ?? ticker,
        day_change: quote?.data.change ?? null,
        day_change_percent: quote?.data.change_percent ?? selected?.day_change_pct ?? null,
        day_high: quote?.data.day?.high ?? null,
        day_low: quote?.data.day?.low ?? null,
        prev_close: typeof quote?.data.previous_close === "number" ? quote.data.previous_close : null,
        volume: volume ?? selected?.volume ?? null,
        average_volume: quote?.data.average_volume ?? null,
        price_source:
          quote?.data.price != null
            ? quote.source
            : selected?.price != null
              ? (directory?.source ?? null)
              : null,
        nav_source: nav !== null ? (directory?.source ?? null) : null,
        current_price: price,
        price_time:
          quote?.data.price != null
            ? (quote.data.price_time ?? null)
            : selected?.price != null
              ? (selected.observed_at ?? directory?.data.observed_at ?? null)
              : null,
        nav,
        nav_date: selected ? (selected.nav_date ?? directory?.data.nav_date ?? null) : null,
        benchmark: directory?.data.selected?.assets ?? null,
        cluster: directory?.data.selected?.cluster ?? null,
        nav_premium_discount_pct: premium,
        price_to_nav_ratio: ratio === null ? null : Number(ratio.toFixed(4)),
        nav_status:
          premium === null
            ? "Price or NAV unavailable"
            : premium > 0.2
              ? "Premium"
              : premium < -0.2
                ? "Discount"
                : "Fair Value (~NAV)",
        turnover_cr: turnover === null ? null : Number(turnover.toFixed(2)),
        turnover_basis:
          turnover === null
            ? null
            : selected?.turnover_cr !== null && selected?.turnover_cr !== undefined
              ? "NSE reported traded value"
              : "volume multiplied by latest price",
        liquidity_rating:
          turnover === null
            ? null
            : turnover >= 25
              ? "Tier-1 Institutional"
              : turnover >= 5
                ? "High Liquidity"
                : turnover >= 1
                  ? "Moderate Liquidity"
                  : "Low Liquidity",
        high_52_week: high,
        low_52_week: low,
        range_52_week_pct:
          price !== null && high !== null && low !== null && high > low
            ? Number((((price - low) / (high - low)) * 100).toFixed(1))
            : null,
        ...metrics,
        dma_50_diff_pct: difference(metrics.dma_50),
        dma_200_diff_pct: difference(metrics.dma_200),
        rsi_method: "14-session simple-average gains/losses",
        trend_signal: trend,
        history_through: bars.at(-1)?.date ?? null,
        price_basis: history?.data.price_basis ?? null,
        expense_ratio: null,
        exit_load: null,
        peers: directory?.data.listings ?? [],
        directory_stale: directory?.data.stale ?? null,
        sources,
        warnings,
      };
      return {
        payload,
        provenance: { source: Object.values(sources).join("; ") || "Unavailable", notes: warnings },
        summary: `${key} ETF details`,
      };
    },
  });
}

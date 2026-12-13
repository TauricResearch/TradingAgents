// SPDX-License-Identifier: Apache-2.0
import type { Settings } from "../config/settings.js";
import { dayOf, endpointOf, VERSION } from "../contracts/index.js";
import {
  companySearchQuery,
  type DashboardConfig,
  directoryQuery,
  type EquitySnapshot,
  etfQuery,
  fundNavQuery,
  fundSearchQuery,
  ipoQuery,
  type Observation,
  snapshotQuery,
} from "../contracts/web.js";
import type { Sourced } from "../data/capabilities.js";
import { DataError } from "../data/errors.js";
import { instrumentKey, isInstrumentKey, parseInstrument } from "../data/instrument-key.js";
import { CAPABILITY_LABELS, type Providers, route } from "../data/router.js";
import { type ListingSearchClient, listingSearch } from "../data/yahoo/search.js";
import { dataProviders } from "../engine/factory.js";
import { ollamaContext, ollamaURL } from "../models/ollama.js";
import { etfDetailsTool } from "../tools/indian-etf-details.js";
import { listingStatusTool } from "../tools/indian-listing.js";
import { BARS, priceHistoryTool } from "../tools/price-history.js";
import { webText } from "./sanitize.js";

export function equityInstrument(
  symbol: string,
  market: "india" | "global",
  exchange: "XNSE" | "XBOM",
): string {
  const parsed = parseInstrument(symbol);
  if (parsed.kind !== "security")
    throw new DataError("invalid", "Enter an equity or ETF listing", { source: "Input" });
  if (market === "india" && !parsed.id.includes(":")) parsed.id = `${exchange}:${parsed.id}`;
  const key = instrumentKey(parsed);
  if (!isInstrumentKey(key))
    throw new DataError("invalid", "Enter a valid exchange symbol", { source: "Input" });
  return parsed.id;
}

export function createDashboardService(
  settings: Settings,
  options: { providers?: Providers; clock?: () => Date; listingSearch?: ListingSearchClient } = {},
) {
  const clock = options.clock ?? (() => new Date());
  const searchCompanies = listingSearch(options.listingSearch);
  const routed = route(options.providers ?? dataProviders(settings, clock));
  const historyTool = priceHistoryTool(routed.capabilities.priceHistory, clock);
  const etfTool = etfDetailsTool(routed.capabilities, clock);
  const listingTool = listingStatusTool(routed.capabilities.quotes, clock);
  const clean = webText(settings);
  function failed<T>(error: unknown): Observation<T> {
    return {
      status: "unavailable",
      data: null,
      source: error instanceof DataError ? clean(error.details.source) : null,
      notes: [],
      after: [],
      error: {
        code: error instanceof DataError ? error.kind : "unavailable",
        message: clean(
          error instanceof Error ? error.message : "The provider could not supply this observation",
        ),
      },
    };
  }
  async function observe<T>(read: () => Promise<Sourced<T>>, signal: AbortSignal): Promise<Observation<T>> {
    try {
      const result = await read();
      signal.throwIfAborted();
      return {
        status: "available",
        data: result.data,
        source: clean(result.source),
        notes: result.notes.map(clean),
        after: result.after.map(clean),
        error: null,
      };
    } catch (error) {
      signal.throwIfAborted();
      return failed(error);
    }
  }
  function historyObservation(
    instrument: string,
    query: ReturnType<typeof snapshotQuery.parse>,
    signal: AbortSignal,
  ) {
    return observe(async () => {
      const args = historyTool.input.parse({
        symbol: instrument,
        period: query.period,
        ...(query.end ? { end: query.end } : {}),
      });
      const answer = await historyTool.run(args, { signal });
      if (!("payload" in answer)) throw new Error("History returned an invalid response");
      return {
        data: BARS.parse(answer.payload),
        source: answer.provenance.source,
        notes: answer.provenance.notes ?? [],
        after: answer.provenance.after ?? [],
      };
    }, signal);
  }
  return {
    async companies(input: unknown, signal: AbortSignal) {
      const query = companySearchQuery.parse(input);
      return observe(
        async () => ({
          data: await searchCompanies(query.query, query.market, query.exchange, signal),
          source: "Yahoo",
          notes: [],
          after: [],
        }),
        signal,
      );
    },
    async history(input: unknown, signal: AbortSignal) {
      const query = snapshotQuery.parse(input);
      const now = clock();
      if (query.end && query.end > dayOf(now))
        throw new DataError("invalid", "The history end date must be today or earlier", { source: "Input" });
      const instrument = equityInstrument(query.symbol, query.market, query.exchange);
      return {
        instrument,
        period: query.period,
        end: query.end ?? dayOf(now),
        requestedAt: now.toISOString(),
        history: await historyObservation(instrument, query, signal),
      };
    },
    async listingStatus(input: unknown, signal: AbortSignal) {
      const query = ipoQuery.parse(input);
      return observe(async () => {
        const answer = await listingTool.run(query, { signal });
        if (!("payload" in answer) || !listingTool.output)
          throw new Error("Listing verification returned an invalid response");
        return {
          data: listingTool.output.parse(answer.payload),
          source: answer.provenance.source,
          notes: answer.provenance.notes ?? [],
          after: answer.provenance.after ?? [],
        };
      }, signal);
    },
    async etfScreen(input: unknown, signal: AbortSignal) {
      directoryQuery.parse(input);
      return observe(() => routed.capabilities.etfs.screen(undefined, 100, { signal }), signal);
    },
    async etfDetails(input: unknown, signal: AbortSignal) {
      const query = etfTool.input.parse(etfQuery.parse(input));
      return observe(async () => {
        const answer = await etfTool.run(query, { signal });
        if (!("payload" in answer) || !etfTool.output) throw new Error("ETF returned an invalid response");
        return {
          data: etfTool.output.parse(answer.payload),
          source: answer.provenance.source,
          notes: answer.provenance.notes ?? [],
          after: answer.provenance.after ?? [],
        };
      }, signal);
    },
    async ipoList(input: unknown, signal: AbortSignal) {
      directoryQuery.parse(input);
      return observe(() => routed.capabilities.ipos.list({ signal }), signal);
    },
    async ipoDetails(input: unknown, signal: AbortSignal) {
      const query = ipoQuery.parse(input);
      return observe(() => routed.capabilities.ipos.details(query.query, { signal }), signal);
    },
    async fundSearch(input: unknown, signal: AbortSignal) {
      const query = fundSearchQuery.parse(input);
      return observe(() => routed.capabilities.mutualFunds.search(query.query, 20, { signal }), signal);
    },
    async fundNav(input: unknown, signal: AbortSignal) {
      const query = fundNavQuery.parse(input);
      if (query.as_of && query.as_of > dayOf(clock()))
        throw new DataError("invalid", "The NAV date must be today or earlier", { source: "Input" });
      return observe(
        () => routed.capabilities.mutualFunds.details(query.scheme, query.as_of, { signal }),
        signal,
      );
    },
    config(): DashboardConfig {
      const model = settings.model;
      const native = model?.provider === "openai-compatible" && ollamaURL(model.baseURL, model.api);
      const window =
        model?.provider === "openai-compatible" && model.numCtx
          ? Math.min(model.contextWindow ?? model.numCtx, model.numCtx)
          : (model?.contextWindow ??
            (native && model?.provider === "openai-compatible" ? ollamaContext(model) : null));
      return {
        version: VERSION,
        model: model
          ? {
              provider: model.provider,
              name: model.model,
              endpoint: model.provider === "openai-compatible" ? endpointOf(model.baseURL) : null,
              contextWindow: window,
              thinking: model.provider === "openai-compatible" ? model.thinking : (model.reasoning ?? null),
            }
          : null,
        credentials: {
          model: Boolean(model && "apiKey" in model && model.apiKey),
          tauric: Boolean(settings.tauricKey),
        },
        capabilities: Object.entries(CAPABILITY_LABELS).map(([id, label]) => ({
          id,
          label,
          configured: routed.available.has(id as keyof typeof CAPABILITY_LABELS),
        })),
      };
    },
    async snapshot(input: unknown, signal: AbortSignal): Promise<EquitySnapshot> {
      const query = snapshotQuery.parse(input);
      const now = clock();
      if (query.end && query.end > dayOf(now))
        throw new DataError("invalid", "The history end date must be today or earlier", { source: "Input" });
      const instrument = equityInstrument(query.symbol, query.market, query.exchange);
      const [quote, history] = await Promise.all([
        observe(() => routed.capabilities.quotes.quote(instrument, { signal }), signal),
        historyObservation(instrument, query, signal),
      ]);
      return {
        instrument,
        requestedAt: now.toISOString(),
        period: query.period,
        end: query.end ?? dayOf(now),
        quote,
        history,
      };
    },
  };
}
export type DashboardService = ReturnType<typeof createDashboardService>;

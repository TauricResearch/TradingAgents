// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * The one place that says which providers serve each capability, in order. NSE comes first where it
 * serves (quotes and daily price history) because it answers only a key that names NSE and declines
 * every other as unsupported, which sends the call on; asked after a source that answers `no_data`
 * for an Indian listing it would never be reached, since `no_data` ends a call. Then Tauric, then
 * Yahoo where Yahoo serves it; prediction-market odds come from Polymarket.
 * A provider that is not configured, or does not implement the method asked, is skipped.
 */
import type { Capability } from "./capabilities.js";

export type ProviderName = "tauric" | "yahoo" | "nse" | "polymarket";

export const ROUTES: { readonly [Name in Capability]: readonly ProviderName[] } = {
  quotes: ["nse", "tauric", "yahoo"],
  priceHistory: ["nse", "tauric", "yahoo"],
  statements: ["tauric"],
  filings: ["tauric"],
  news: ["tauric"],
  profiles: ["tauric"],
  ownership: ["tauric"],
  corporateActions: ["tauric"],
  technicals: ["tauric"],
  macroSeries: ["tauric"],
  instruments: ["tauric"],
  syntheses: ["tauric"],
  crossSections: ["tauric"],
  markets: ["tauric"],
  predictionMarkets: ["polymarket"],
};

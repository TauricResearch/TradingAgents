// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import type { Quote } from "../data/capabilities.js";
import type { etfScreen } from "../data/etf-directory.js";
import type { ipoCatalog, ipoDossier } from "../data/ipos.js";
import type { etfDetailsTool } from "../tools/indian-etf-details.js";
import type { listingStatusTool } from "../tools/indian-listing.js";
export type ListingStatus = z.output<NonNullable<ReturnType<typeof listingStatusTool>["output"]>>;

import type { BARS } from "../tools/price-history.js";
import { isCalendarDate } from "./dates.js";
import type { ModelSettingsView } from "./settings.js";
export type EtfScreen = z.output<typeof etfScreen>;
export type EtfDetails = z.output<NonNullable<ReturnType<typeof etfDetailsTool>["output"]>>;
export type IpoCatalog = z.output<typeof ipoCatalog>;
export type IpoDossier = z.output<typeof ipoDossier>;
export const directoryQuery = z.object({}).strict();
export const etfQuery = z.object({ symbol: z.string().trim().min(1).max(80) }).strict();
export const ipoQuery = z.object({ query: z.string().trim().min(1).max(200) }).strict();
export const companySearchQuery = z
  .object({
    query: z.string().trim().min(2).max(80),
    market: z.enum(["india", "global"]).default("india"),
    exchange: z.enum(["XNSE", "XBOM"]).default("XNSE"),
  })
  .strict();
export type CompanySuggestion = { key: string; symbol: string; name: string; exchange: string };
export const fundSearchQuery = z.object({ query: z.string().trim().min(1).max(200) }).strict();
export const fundNavQuery = z
  .object({
    scheme: z.string().trim().min(1).max(200),
    as_of: z.string().refine(isCalendarDate, "Enter a valid calendar date").optional(),
  })
  .strict();

export const snapshotQuery = z
  .object({
    symbol: z.string().trim().min(1).max(80),
    market: z.enum(["india", "global"]).default("india"),
    exchange: z.enum(["XNSE", "XBOM"]).default("XNSE"),
    period: z.enum(["1mo", "3mo", "6mo", "1y", "2y", "5y"]).default("3mo"),
    end: z.string().refine(isCalendarDate, "Enter a valid calendar date").optional(),
  })
  .strict();
export type SnapshotQuery = z.output<typeof snapshotQuery>;
export type Observation<T> = {
  status: "available" | "unavailable";
  data: T | null;
  source: string | null;
  notes: string[];
  after: string[];
  error: { code: string; message: string } | null;
};
export type PriceHistory = z.output<typeof BARS>;
export type EquitySnapshot = {
  instrument: string;
  requestedAt: string;
  period: SnapshotQuery["period"];
  end: string;
  quote: Observation<Quote>;
  history: Observation<PriceHistory>;
};
export type EquityHistory = Omit<EquitySnapshot, "quote">;
export type DashboardConfig = {
  editor?: ModelSettingsView;
  version: string;
  model: {
    provider: string;
    name: string;
    endpoint: string | null;
    contextWindow: number | null;
    thinking: string | null;
  } | null;
  credentials: { model: boolean; tauric: boolean };
  capabilities: { id: string; label: string; configured: boolean }[];
};

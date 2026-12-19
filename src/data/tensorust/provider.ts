// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/** A single public search chosen at startup. The model cannot change the query or destination. */
import { z } from "zod";
import { REQUEST_MS } from "../../contracts/limits.js";
import { bounded } from "../bounded.js";
import type { Call, DataProvider, HiringSample } from "../capabilities.js";
import { DataError } from "../errors.js";

const SOURCE = "Tensorust (public LinkedIn postings)";
const field = z
  .string()
  .trim()
  .min(1)
  .max(100)
  .regex(/^\P{Cc}+$/u);
const text = z.string().trim().max(300);
const sample = z.object({
  product: z.literal("linkedin-jobs"),
  observed_at: z.iso.datetime(),
  cap_reached: z.boolean(),
  warnings: z.array(z.string()).max(0),
  items: z
    .array(
      z.object({
        id: z.string().regex(/^linkedin:[0-9]{5,18}$/),
        title: text.min(1),
        employer: text,
        location: text,
        published_at: z.iso.datetime().nullable(),
      }),
    )
    .min(1)
    .max(10),
});

export type HiringSearch = { keywords: string; location: string };

export function hiringSearch(env: NodeJS.ProcessEnv): HiringSearch | undefined {
  const keywords = field.safeParse(env.TENSORUST_JOB_KEYWORDS);
  const location = field.safeParse(env.TENSORUST_JOB_LOCATION);
  return keywords.success && location.success
    ? { keywords: keywords.data, location: location.data }
    : undefined;
}

export function tensorustProvider(
  search: HiringSearch,
  fetchImpl: typeof globalThis.fetch = fetch,
): DataProvider {
  const { keywords, location } = search;
  const params = new URLSearchParams({ keywords, location, format: "json", channel: "tradingagents" });
  const url = `https://tools.tensorust.com/research-feeds/linkedin-jobs?${params}`;
  async function snapshot({ signal }: Call = {}): Promise<HiringSample> {
    try {
      const response = await fetchImpl(url, {
        redirect: "error",
        signal: AbortSignal.any([AbortSignal.timeout(REQUEST_MS.tensorust), ...(signal ? [signal] : [])]),
      });
      if (response.status === 429)
        throw new DataError("rate_limited", "Tensorust is limiting requests.", {
          source: SOURCE,
          status: 429,
        });
      if (!response.ok)
        throw new DataError("unavailable", "The job sample is unavailable.", {
          source: SOURCE,
          status: response.status,
        });
      const result = sample.parse(
        await bounded(response, 256_000, () => new Error("Oversized job sample")).json(),
      );
      const listings = new Map(result.items.map((item) => [item.id, item]));
      return {
        keywords,
        location,
        observed_at: result.observed_at,
        capped: result.cap_reached,
        listings: Array.from(listings.values(), ({ id, ...post }) => ({
          ...post,
          url: `https://www.linkedin.com/jobs/view/${id.slice("linkedin:".length)}/`,
        })),
      };
    } catch (error) {
      if (signal?.aborted || error instanceof DataError) throw error;
      throw new DataError("unavailable", "No reliable public job sample. Do not infer a hiring pause.", {
        source: SOURCE,
      });
    }
  }
  return { name: SOURCE, capabilities: { hiring: { snapshot } } };
}

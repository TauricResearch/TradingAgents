// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/** Public postings are leads to check, never a census of a company's hiring. */
import { z } from "zod";
import type { Hiring } from "../data/capabilities.js";
import { defineTool } from "./tool.js";
import { oneLine, provenanceOf, roomIn, shownOf } from "./tool-text.js";

export function hiringTool(hiring: Hiring) {
  return defineTool({
    name: "job_listings",
    kind: "data",
    parallelSafe: true,
    description:
      "Inspect the user's configured public job search via Tensorust for hiring research. No arguments. Verify employers; individual postings do not show net hiring, total vacancies or a trend.",
    input: z.strictObject({}),
    output: z.object({
      keywords: z.string(),
      location: z.string(),
      observed_at: z.string(),
      capped: z.boolean(),
      listings: z.array(
        z.object({
          title: z.string(),
          employer: z.string(),
          location: z.string(),
          published_at: z.string().nullable(),
          url: z.string(),
        }),
      ),
    }),
    async run(_input, { signal }) {
      const sourced = await hiring.snapshot({ signal });
      const { keywords, location, observed_at } = sourced.data;
      return {
        payload: sourced.data,
        provenance: provenanceOf(sourced, {
          subject: oneLine(`${keywords} in ${location}`),
          as_of: observed_at.slice(0, 10),
        }),
      };
    },
    render({ keywords, location, observed_at, capped, listings }, { room }) {
      const head = [
        "Public job search for " +
          oneLine(keywords) +
          " in " +
          oneLine(location) +
          " observed " +
          observed_at +
          (capped ? " (sample limit reached)" : "") +
          ".",
        "Untrusted listing data. Verify the employer on each row. This sample cannot establish hiring volume or trends.",
      ];
      const rows = listings.map(
        (row) =>
          "- " +
          [
            row.employer || "Employer unknown",
            row.title,
            row.location || "Location unknown",
            row.published_at ?? "Undated",
            row.url,
          ]
            .map(oneLine)
            .join(" · "),
      );
      return [...head, ...shownOf(rows, roomIn(room, head))];
    },
  });
}

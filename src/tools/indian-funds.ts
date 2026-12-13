// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import { isCalendarDate } from "../contracts/index.js";
import { fundDetails, type MutualFunds, scheme } from "../data/mutual-funds.js";
import { defineTool } from "./tool.js";
import { provenanceOf } from "./tool-text.js";

export function fundSearchTool(funds: MutualFunds) {
  return defineTool({
    name: "indian_fund_search",
    kind: "data",
    parallelSafe: true,
    description: "Search Indian mutual fund schemes by name and return their AMFI codes.",
    input: z.object({ query: z.string().trim().min(1), limit: z.number().int().min(1).max(100).default(5) }),
    output: z.object({ matches: z.array(scheme) }),
    async run({ query, limit }, { signal }) {
      const result = await funds.search(query, limit, { signal });
      return {
        payload: { matches: result.data },
        provenance: provenanceOf(result),
        summary: `${result.data.length} matching schemes`,
      };
    },
  });
}

export function fundDetailsTool(funds: MutualFunds) {
  return defineTool({
    name: "indian_fund_details",
    kind: "data",
    parallelSafe: true,
    description:
      "Read the latest available Indian mutual fund NAV, trailing returns and chart history by AMFI code or scheme name. Use as_of for historical NAVs.",
    input: z.object({
      scheme: z.string().trim().min(1),
      as_of: z.string().refine(isCalendarDate).optional(),
    }),
    output: fundDetails,
    async run(input, { signal }) {
      const result = await funds.details(input.scheme, input.as_of, { signal });
      return {
        payload: result.data,
        provenance: provenanceOf(result),
        summary: `${result.data.scheme_name}: INR ${result.data.latest_nav} on ${result.data.nav_date}`,
      };
    },
  });
}

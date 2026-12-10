// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import { type Ipos, ipoCatalog, ipoDossier } from "../data/ipos.js";
import { defineTool } from "./tool.js";
import { provenanceOf } from "./tool-text.js";
export function ipoListTool(ipos: Ipos) {
  return defineTool({
    name: "indian_ipo_list",
    description:
      "Current Indian IPO directory from IPOWatch, including status, reported GMP and price, bidding dates, retrieval time and stale-cache status. Directory symbols identify feed entries and require exchange verification before stock analysis.",
    kind: "data",
    parallelSafe: true,
    input: z.object({}),
    output: ipoCatalog,
    async run(_input, { signal }) {
      const answer = await ipos.list({ signal });
      return {
        payload: answer.data,
        provenance: provenanceOf(answer),
        summary: `${answer.data.listings.length} Indian IPO entries`,
      };
    },
  });
}
export function ipoDetailsTool(ipos: Ipos) {
  return defineTool({
    name: "indian_ipo_details",
    description:
      "Indian IPO pricing, issue structure, lot investment, proceeds, period-labelled financials, KPIs and peers parsed from IPOWatch tables. Includes source availability and derived GMP estimates. Search by the directory name or entry symbol.",
    kind: "data",
    parallelSafe: true,
    input: z.object({ query: z.string().trim().min(1) }),
    output: ipoDossier,
    async run({ query }, { signal }) {
      const answer = await ipos.details(query, { signal });
      return {
        payload: answer.data,
        provenance: provenanceOf(answer),
        summary: `${answer.data.listing.name} IPO disclosures`,
      };
    },
  });
}

// SPDX-License-Identifier: Apache-2.0
import { z } from "zod";
import { type EtfDirectory, etfScreen } from "../data/etf-directory.js";
import { defineTool } from "./tool.js";
import { provenanceOf } from "./tool-text.js";
export function etfScreenTool(etfs: EtfDirectory) {
  return defineTool({
    name: "indian_etf_screen",
    description:
      "List NSE ETFs ranked by reported turnover, or find same-category peers of a specified ETF. Includes price, NAV, premium or discount, and exchange observation dates.",
    kind: "data",
    parallelSafe: true,
    input: z.object({
      peers_of: z.string().trim().min(1).optional(),
      limit: z.number().int().min(1).max(100).default(10),
    }),
    output: etfScreen,
    async run(input, { signal }) {
      const result = await etfs.screen(input.peers_of, input.limit, { signal });
      return {
        payload: result.data,
        provenance: provenanceOf(result),
        summary: `${result.data.listings.length} NSE ETF listings${result.data.stale ? " (cached after a refresh failure)" : ""}`,
      };
    },
  });
}

// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { route } from "../src/data/router.js";
import { screenerProvider } from "../src/data/screener.js";
import { profileTool } from "../src/tools/company.js";

function page(ratios: string[][]) {
  return `<h1>Example Ltd</h1><ul id="top-ratios">${ratios.map(([name, value, unit]) => `<li><span class="name">${name}</span><span class="number">${value}</span>${unit}</li>`).join("")}</ul>`;
}
test("Indian profiles preserve consolidated values, units and standalone backfill", async () => {
  const urls: string[] = [];
  const screener = screenerProvider(async (input) => {
    const url = String(input);
    urls.push(url);
    return new Response(
      page(
        url.endsWith("consolidated/")
          ? [
              ["Market Cap", "12,345", "Cr."],
              ["ROE", "8.2", "%"],
            ]
          : [
              ["Market Cap", "700", "Cr."],
              ["Stock P/E", "15.5", ""],
            ],
      ),
    );
  });
  const { capabilities } = route({ screener });
  const tool = profileTool(capabilities.profiles);
  assert.ok(tool.kind === "data");
  const result = await tool.run(tool.input.parse({ symbol: "M&M.NS" }), {
    signal: new AbortController().signal,
  });
  assert.deepEqual(urls, [
    "https://www.screener.in/company/M%26M/consolidated/",
    "https://www.screener.in/company/M%26M/",
  ]);
  assert.equal(result.provenance.source, "Screener.in");
  assert.equal(result.payload.facts.market_cap, 123450000000);
  assert.equal(result.payload.facts.pe_ratio, 15.5);
  assert.ok(Math.abs(Number(result.payload.facts.return_on_equity) - 0.082) < 1e-12);
  assert.equal(result.payload.refreshed_at, null);
});
test("US profile requests skip the Indian provider", async () => {
  const screener = screenerProvider(async () => {
    throw new Error("Unexpected Indian lookup");
  });
  const { capabilities } = route({
    screener,
    tauric: { name: "Tauric", capabilities: { profiles: { profile: async () => ({ country: "US" }) } } },
  });
  const result = await capabilities.profiles.profile("AAPL");
  assert.equal(result.source, "Tauric");
  assert.deepEqual(result.after, []);
});

// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { mutualFundProvider } from "../src/data/mutual-funds.js";
import { route } from "../src/data/router.js";
import { fundDetailsTool, fundSearchTool } from "../src/tools/indian-funds.js";

test("search encodes a literal scheme name and distinguishes no matches from service failure", async () => {
  let status = 200;
  const { capabilities } = route({
    mfapi: mutualFundProvider(async (input) => {
      const url = new URL(String(input));
      assert.equal(url.searchParams.get("q"), "A&B");
      return Response.json([], { status });
    }),
  });
  const tool = fundSearchTool(capabilities.mutualFunds);
  assert.ok(tool.kind === "data");
  const input = tool.input.parse({ query: " A&B " });
  assert.deepEqual((await tool.run(input, { signal: new AbortController().signal })).payload.matches, []);
  status = 503;
  await assert.rejects(capabilities.mutualFunds.search("A&B", 5), /MFAPI could not supply/);
});

test("historical fund details use only published NAV rows through the requested date", async () => {
  const rows = Array.from({ length: 26 }, (_, i) => ({
    date: `${String(i + 1).padStart(2, "0")}-01-2026`,
    nav: String(100 + i),
  }));
  const provider = mutualFundProvider(async (input) => {
    const url = new URL(String(input));
    return Response.json(
      url.pathname.endsWith("/search")
        ? [{ schemeCode: 123, schemeName: "Fund Direct" }]
        : {
            meta: { scheme_code: 123, scheme_name: "Fund Direct" },
            data: rows,
          },
    );
  });
  const { capabilities } = route({ mfapi: provider });
  const tool = fundDetailsTool(capabilities.mutualFunds);
  assert.ok(tool.kind === "data");
  const { payload, provenance } = await tool.run(
    tool.input.parse({ scheme: "Fund Direct", as_of: "2026-01-22" }),
    { signal: new AbortController().signal },
  );
  assert.equal(provenance.source, "MFAPI");
  assert.equal(payload.latest_nav, 121);
  assert.equal(payload.returns_cagr["1M"], 21);
  assert.equal(payload.returns_cagr["1Y"], null);
  assert.equal(payload.nav_series.length, 22);
  assert.equal(payload.expense_ratio, null);
  assert.equal(payload.provenance.latest_nav?.status, "available");
  assert.equal(payload.provenance.return_1Y?.status, "missing");
});

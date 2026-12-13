// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Quote } from "../src/data/capabilities.js";
import { route } from "../src/data/router.js";
import { listingStatusTool } from "../src/tools/indian-listing.js";

const now = () => new Date("2026-12-10T06:30:00Z");
function listingTool(read: (key: string) => Promise<Quote>) {
  return listingStatusTool(
    route({ yahoo: { name: "Listing fixture", capabilities: { quotes: { quote: read } } } }).capabilities
      .quotes,
    now,
  );
}
const context = () => ({ signal: new AbortController().signal });

test("listed IPO aliases require a dated matching Indian quote and route to stock analysis", async () => {
  const tool = listingTool(async (key) => ({
    instrument: { key },
    price: 123,
    price_time: "2026-12-10T06:29:00Z",
  }));
  const result = await tool.run({ query: "NTPC Green Limited" }, context());
  assert.ok("payload" in result);
  assert.equal(result.payload.is_listed, true);
  assert.equal(result.payload.listed_ticker, "XNSE:NTPCGREEN");
  assert.equal(result.payload.route, "stock_analysis");
});

test("listing verification handles BSE-qualified symbols without inventing an NSE identity", async () => {
  const seen: string[] = [];
  const tool = listingTool(async (key) => {
    seen.push(key);
    return { instrument: { key }, price: 123, price_time: "2026-12-10T06:29:00Z" };
  });
  const result = await tool.run({ query: "500325.BO" }, context());
  assert.ok("payload" in result);
  assert.equal(result.payload.listed_ticker, "XBOM:500325");
  assert.deepEqual(seen, ["XBOM:500325"]);
});

test("stale, undated and mismatched listing quotes remain unverified", async () => {
  for (const quote of [
    { instrument: { key: "XNSE:WRONG" }, price: 100, price_time: "2026-12-10T06:29:00Z" },
    { instrument: { key: "XNSE:SWIGGY" }, price: 100 },
    { instrument: { key: "XNSE:SWIGGY" }, price: 100, price_time: "2026-12-09T06:30:00Z" },
  ]) {
    const tool = listingTool(async () => quote);
    const result = await tool.run({ query: "SWIGGY.NS" }, context());
    assert.ok("payload" in result);
    assert.equal(result.payload.is_listed, null);
    assert.equal(result.payload.route, "verification_required");
  }
});

test("company-name ambiguity, vendor failures and cancellation stay distinguishable", async () => {
  const tool = listingTool(async () => {
    throw new Error("offline");
  });
  const missing = await tool.run({ query: "Unknown Company" }, context());
  assert.ok("payload" in missing);
  assert.equal(missing.payload.is_listed, null);
  const failed = await tool.run({ query: "UNKNOWN" }, context());
  assert.ok("payload" in failed);
  assert.equal(failed.payload.checks.length, 2);
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(tool.run({ query: "SWIGGY" }, { signal: controller.signal }), { name: "AbortError" });
});

// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { bseProvider, bseSettings } from "../src/data/bse/provider.js";
import { route } from "../src/data/router.js";

const feed = "https://feed.test";
const mcp = "http://localhost:3000/mcp";
function unexpected(): never {
  throw new Error("Unexpected provider call");
}
const clock = () => new Date("2026-12-07T06:30:00Z");

test("configured BSE gateway wins over local MCP and serves authenticated quotes and cached history", async () => {
  let time = clock();
  let reads = 0;
  const settings = bseSettings({
    TRADINGAGENTS_BSE_DATA_URL: feed,
    TRADINGAGENTS_BSE_DATA_TOKEN: "fixture",
    TRADINGAGENTS_BSE_MCP_QUOTE_URL: mcp,
  });
  assert.deepEqual(settings, { gateway: feed, token: "fixture" });
  const bse = bseProvider(
    settings,
    unexpected,
    async (input, init) => {
      const url = new URL(String(input));
      assert.equal(url.origin, feed);
      assert.equal(url.searchParams.get("symbol"), "500325");
      assert.equal(new Headers(init?.headers).get("Authorization"), "Bearer fixture");
      if (url.pathname === "/quote")
        return Response.json({
          symbol: "500325",
          exchange: "BSE",
          price: 201,
          observed_at: "2026-12-07T11:57:00",
        });
      assert.equal(url.pathname, "/history");
      assert.equal(url.searchParams.get("end"), "2026-12-03");
      reads++;
      return Response.json({
        symbol: "500325",
        exchange: "BSE",
        price_basis: "adjusted",
        data: [{ date: "2026-12-03", open: 200, high: 230, low: 185, close: 225, volume: 100 }],
      });
    },
    () => time,
  );
  const { capabilities } = route({ bse });
  assert.equal((await capabilities.quotes.quote("500325.BO")).data.price, 201);
  const window = { from: "2026-12-01", to: "2026-12-03" };
  const first = await capabilities.priceHistory.daily("500325.BO", window);
  assert.equal(first.source, "Configured BSE feed");
  assert.equal(first.data.price_basis, "adjusted");
  first.data.bars.length = 0;
  const second = await capabilities.priceHistory.daily("500325.BO", window);
  assert.equal(second.data.bars[0]?.close, 225);
  assert.equal(reads, 1);
  time = new Date(time.getTime() + 300_000);
  await capabilities.priceHistory.daily("500325.BO", window);
  assert.equal(reads, 2);
});

test("BSE MCP resolves symbolic listings and falls back to Yahoo for stale or mismatched quotes", async () => {
  let stamp = "07 Dec 26 | 11:57";
  let symbol = "RELIANCE";
  const calls: string[] = [];
  const bse = bseProvider(
    { mcp },
    async (url, name, args) => {
      assert.equal(url, mcp);
      calls.push(name);
      if (name === "bse_get_scrip_code") {
        assert.equal(args.scripname, "RELIANCE");
        return 500325;
      }
      assert.deepEqual(args, { scripcode: "500325" });
      return { scripcode: 500325, symbol, LTP: "123.45", as_on: stamp };
    },
    unexpected,
    clock,
  );
  const yahoo = { name: "Yahoo", capabilities: { quotes: { quote: async () => ({ price: 124 }) } } };
  const { capabilities } = route({ bse, yahoo });
  const result = await capabilities.quotes.quote("RELIANCE.BO");
  assert.equal(result.data.price_time, "2026-12-07T06:27:00.000Z");
  assert.deepEqual(calls, ["bse_get_scrip_code", "bse_quote"]);
  calls.length = 0;
  stamp = "07 Dec 26 | 08:00";
  const fallback = await capabilities.quotes.quote("500325.BO");
  assert.equal(fallback.source, "Yahoo");
  assert.deepEqual(fallback.after, ["BSE website via local MCP"]);
  assert.deepEqual(calls, ["bse_quote"]);
  stamp = "07 Dec 26 | 11:57";
  symbol = "OTHER";
  assert.equal((await capabilities.quotes.quote("RELIANCE.BO")).source, "Yahoo");
});

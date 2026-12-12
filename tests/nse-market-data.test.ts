// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { test } from "node:test";
import { exchangeTool } from "../src/data/exchange-mcp.js";
import { nseProviders, nseSettings } from "../src/data/nse/provider.js";
import { route } from "../src/data/router.js";
import { yahooProvider } from "../src/data/yahoo/provider.js";

const settings = {
  quoteUrl: "https://nse.test/quote",
  historyUrl: "https://nse.test/history",
};
const now = () => new Date("2026-12-07T06:30:00Z");

test("NSE MCP is opt-in and keeps the Python endpoint overrides", () => {
  assert.equal(nseSettings({}), undefined);
  assert.deepEqual(
    nseSettings({
      TRADINGAGENTS_NSE_MCP_ENABLED: "true",
      TRADINGAGENTS_NSE_MCP_QUOTE_URL: settings.quoteUrl,
      TRADINGAGENTS_NSE_MCP_HISTORY_URL: settings.historyUrl,
    }),
    settings,
  );
});

test("the HTTP transport initializes and reads a structured tool result", async () => {
  const methods: string[] = [];
  const mockedFetch: typeof fetch = async (_url, init) => {
    const request = JSON.parse(String(init?.body));
    methods.push(request.method);
    if (request.method === "notifications/initialized") return new Response(null, { status: 202 });
    const result =
      request.method === "initialize"
        ? {
            protocolVersion: request.params.protocolVersion,
            capabilities: { tools: {} },
            serverInfo: { name: "test", version: "1" },
          }
        : { content: [], structuredContent: { stock: { symbol: "RELIANCE" } } };
    return Response.json({ jsonrpc: "2.0", id: request.id, result });
  };
  assert.deepEqual(
    await exchangeTool(mockedFetch)(settings.quoteUrl, "cm_get_stock_quote", { symbol: "RELIANCE" }),
    {
      stock: { symbol: "RELIANCE" },
    },
  );
  assert.deepEqual(methods, ["initialize", "notifications/initialized", "tools/call"]);
});

test("prefer a fresh NSE quote and route stale NSE quotes to Yahoo", async () => {
  let timestamp = "2026-12-07T11:55:00";
  const calls: string[] = [];
  const providers = nseProviders(
    settings,
    async (url, tool, args) => {
      assert.equal(url, settings.quoteUrl);
      assert.equal(tool, "cm_get_stock_quote");
      assert.equal(args.symbol, "RELIANCE");
      return { stock: { symbol: "RELIANCE", lastTradedPrice: "123.456", latestTimestamp: timestamp } };
    },
    now,
  );
  const yahoo = yahooProvider({
    now,
    client: {
      async quote(symbol) {
        calls.push(symbol);
        return {
          symbol,
          exchange: "NSI",
          currency: "INR",
          regularMarketPrice: 124,
          regularMarketTime: now(),
        };
      },
      async chart() {
        throw new Error("No history needed");
      },
    },
  });
  const { capabilities } = route({ ...providers, yahoo });
  const direct = await capabilities.quotes.quote("RELIANCE.NS");
  assert.equal(direct.source, "NSE CM Market MCP");
  assert.equal(direct.data.price, 123.456);
  assert.equal(direct.data.price_time, "2026-12-07T06:25:00.000Z");
  assert.deepEqual(calls, []);
  timestamp = "2026-12-07T11:00:00";
  const fallback = await capabilities.quotes.quote("RELIANCE.NS");
  assert.equal(fallback.source, "Yahoo");
  assert.deepEqual(fallback.after, ["NSE CM Market MCP"]);
  assert.deepEqual(calls, ["RELIANCE.NS"]);
});

test("Bhavcopy excludes the open session and preserves unadjusted source data", async () => {
  const providers = nseProviders(
    settings,
    async (url, tool, args) => {
      assert.equal(url, settings.historyUrl);
      assert.equal(tool, "get_stock_history");
      assert.deepEqual(args, { symbol: "RELIANCE", months: 3, endDate: "2026-12-06" });
      return {
        symbol: "RELIANCE",
        data: ["2026-12-07", "2026-12-02", "2026-12-04"].map((date) => ({
          symbol: "RELIANCE",
          date,
          open: 100,
          high: 105,
          low: 99,
          close: 101.23456,
          volume: 42,
        })),
      };
    },
    now,
  );
  const { capabilities } = route(providers);
  const result = await capabilities.priceHistory.daily("RELIANCE.NS", {
    from: "2026-12-01",
    to: "2026-12-07",
  });
  assert.equal(result.source, "NSE Bhavcopy MCP");
  assert.equal(result.data.price_basis, "unadjusted");
  assert.deepEqual(
    result.data.bars.map((bar) => bar.date),
    ["2026-12-02", "2026-12-04"],
  );
  assert.equal(result.data.bars[0]?.close, 101.23456);
});
test("a mixed quote batch preserves the NSE and US fallback chains", async () => {
  const providers = nseProviders(
    settings,
    async () => {
      throw new Error("Exchange unavailable");
    },
    now,
  );
  const yahoo = yahooProvider({
    now,
    client: {
      async quote(symbol) {
        assert.equal(symbol, "RELIANCE.NS");
        return {
          symbol,
          exchange: "NSI",
          currency: "INR",
          regularMarketPrice: 124,
          regularMarketTime: now(),
        };
      },
      async chart() {
        throw new Error("No history needed");
      },
    },
  });
  const { capabilities } = route({
    ...providers,
    yahoo,
    tauric: {
      name: "Tauric",
      capabilities: {
        quotes: {
          async many(keys) {
            assert.deepEqual(keys, ["AAPL"]);
            return { quotes: [{ instrument: "AAPL", quote: { price: 100 } }], errors: [] };
          },
        },
      },
    },
  });
  const result = await capabilities.quotes.many(["RELIANCE.NS", "AAPL"]);
  assert.deepEqual(
    result.data.quotes.map((row) => [row.instrument, row.source]),
    [
      ["RELIANCE.NS", "Yahoo"],
      ["AAPL", "Tauric"],
    ],
  );
  assert.deepEqual(result.data.errors, []);
});

test("Bhavcopy follows a backward cursor and rejects history for another listing", async () => {
  const cursors: unknown[] = [];
  const providers = nseProviders(
    settings,
    async (_url, _tool, args) => {
      cursors.push(args.endDate);
      const first = cursors.length === 1;
      return {
        symbol: "RELIANCE",
        next_end_date: first ? "2026-09-01" : null,
        data: [
          {
            symbol: first ? "RELIANCE" : "TCS",
            date: first ? "2026-12-04" : "2026-09-01",
            open: 100,
            high: 105,
            low: 99,
            close: 101,
            volume: 42,
          },
        ],
      };
    },
    now,
  );
  const { capabilities } = route(providers);
  await assert.rejects(
    capabilities.priceHistory.daily("RELIANCE.NS", { from: "2026-06-01", to: "2026-12-05" }),
    /NSE could not supply valid history/,
  );
  assert.deepEqual(cursors, ["2026-12-05", "2026-09-01"]);
});

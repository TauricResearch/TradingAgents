// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { test } from "node:test";
import { isInstrumentKey } from "../src/data/instrument-key.js";
import { route } from "../src/data/router.js";
import { yahooProvider } from "../src/data/yahoo/provider.js";
import { quoteTool } from "../src/tools/quote.js";
import { instrument, symbol } from "../src/tools/tool-text.js";

test("accept Indian Yahoo symbols at the instrument and statement inputs", () => {
  assert.equal(instrument.parse(" reliance.ns "), "XNSE:RELIANCE");
  assert.equal(instrument.parse("security:500325.bo"), "security:XBOM:500325");
  assert.equal(symbol.parse("RELIANCE.NS"), "XNSE:RELIANCE");
  assert.equal(symbol.parse("security:500325.BO"), "XBOM:500325");
  assert.equal(instrument.parse("XNSE:RELIANCE"), "XNSE:RELIANCE");
  assert.equal(instrument.parse("M&M.NS"), "XNSE:M&M");
  assert.equal(symbol.parse("XNSE:M&M"), "XNSE:M&M");
  assert.equal(symbol.safeParse("M&M").success, false);
  assert.equal(instrument.parse("AAPL"), "AAPL");
  assert.equal(instrument.parse("series:us.equity_index.sp500"), "series:us.equity_index.sp500");
  assert.equal(isInstrumentKey("ABCDEFGHIJKLMNOP.NS"), false);
});

test("send NSE and BSE quotes to Yahoo on the matching venue", async () => {
  const calls: string[] = [];
  const now = () => new Date("2026-12-07T06:30:00Z");
  const yahoo = yahooProvider({
    now,
    client: {
      async quote(key) {
        calls.push(key);
        return {
          symbol: key,
          exchange: key.endsWith(".NS") ? "NSI" : "BSE",
          currency: "INR",
          regularMarketPrice: 123.45,
          regularMarketTime: now(),
        };
      },
      async chart() {
        throw new Error("Quote requests should never read price history");
      },
    },
  });
  const { capabilities } = route({ yahoo });
  const tool = quoteTool(capabilities.quotes);
  assert.ok(tool.kind === "data");
  const answer = await tool.run(tool.input.parse({ symbols: ["RELIANCE.NS", "500325.BO"] }), {
    signal: new AbortController().signal,
  });
  assert.deepEqual(calls, ["RELIANCE.NS", "500325.BO"]);
  assert.equal(answer.provenance.source, "Yahoo");
  assert.deepEqual(
    answer.payload.quotes.map((quote) => [quote.symbol, quote.price]),
    [
      ["XNSE:RELIANCE", 123.45],
      ["XBOM:500325", 123.45],
    ],
  );
});

test("reject a different scrip returned from the requested venue", async () => {
  const yahoo = yahooProvider({
    client: {
      async quote() {
        return { symbol: "TCS.NS", exchange: "NSI", currency: "INR", regularMarketPrice: 123.45 };
      },
      async chart() {
        return { meta: { symbol: "TCS.NS", exchangeName: "NSI" }, quotes: [] };
      },
    },
  });
  await assert.rejects(yahoo.capabilities.quotes.quote("XNSE:RELIANCE"), /TCS\.NS for RELIANCE\.NS/);
  await assert.rejects(
    yahoo.capabilities.priceHistory.daily("XNSE:RELIANCE", { from: "2026-01-01", to: "2026-01-31" }),
    /TCS\.NS for RELIANCE\.NS/,
  );
});

test("stale and undated fallback values cannot reach the quote result", async () => {
  for (const regularMarketTime of [
    undefined,
    new Date("2026-12-07T05:30:00Z"),
    new Date("2026-12-07T06:45:00Z"),
  ]) {
    const yahoo = yahooProvider({
      now: () => new Date("2026-12-07T06:30:00Z"),
      client: {
        async quote() {
          return {
            symbol: "500325.BO",
            exchange: "BSE",
            regularMarketPrice: 123,
            ...(regularMarketTime ? { regularMarketTime } : {}),
          };
        },
        async chart() {
          throw new Error("Unexpected history request");
        },
      },
    });
    await assert.rejects(yahoo.capabilities.quotes.quote("500325.BO"), /no fresh, timestamped price/);
  }
});

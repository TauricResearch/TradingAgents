// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import type { DailyBars, Quote } from "../src/data/capabilities.js";
import { etfProvider } from "../src/data/etf-directory.js";
import { route } from "../src/data/router.js";
import { etfDetailsTool } from "../src/tools/indian-etf-details.js";

const now = () => new Date("2026-12-10T12:00:00Z");
function toolFor(closes: number[], quote: Quote = { price: 310, price_time: "2026-12-10T10:00:00Z" }) {
  const bars = closes.map((close, i) => ({
    date: new Date(Date.UTC(2026, 4, 1 + i)).toISOString().slice(0, 10),
    close,
    revision: "final" as const,
  }));
  const history: DailyBars = {
    price_basis: "unadjusted",
    bars,
    coverage: {
      from: bars[0]?.date ?? null,
      through: bars.at(-1)?.date ?? null,
      complete: true,
      missing_sessions: 0,
    },
    earlier_end: null,
  };
  const { capabilities } = route({
    nseEtfs: etfProvider(async () =>
      Response.json({
        timestamp: "10-Dec-2026 15:30:00",
        navDate: "09-Dec-2026",
        data: [
          {
            symbol: "GOLDBEES",
            assets: "Gold",
            ltP: 300,
            nav: 100,
            navDate: "08-Dec-2026",
            trdVal: 300_000_000,
            wkhi: 400,
            wklo: 100,
          },
          { symbol: "GOLDIETF", assets: "Gold", ltP: 90, nav: 100, trdVal: 100_000_000 },
        ],
      }),
    ),
    yahoo: {
      name: "Fixture quotes and history",
      capabilities: {
        quotes: { quote: async () => quote },
        priceHistory: { daily: async () => history },
      },
    },
  });
  return etfDetailsTool(capabilities, now);
}
const context = () => ({ signal: new AbortController().signal });

test("ETF details combine dated sources, Python trailing returns, simple RSI and actual turnover", async () => {
  const tool = toolFor(Array.from({ length: 220 }, (_, index) => 100 + index));
  const result = await tool.run(tool.input.parse({ symbol: "GOLDBEES" }), context());
  assert.ok("payload" in result);
  const value = result.payload;
  assert.equal(value.symbol, "XNSE:GOLDBEES");
  assert.equal(value.current_price, 310);
  assert.equal(value.price_time, "2026-12-10T10:00:00Z");
  assert.equal(value.nav_date, "08-Dec-2026");
  assert.equal(value.nav_premium_discount_pct, 210);
  assert.equal(value.turnover_cr, 30);
  assert.equal(value.turnover_basis, "NSE reported traded value");
  assert.equal(value.dma_50, 294.5);
  assert.equal(value.dma_200, 219.5);
  assert.equal(value.rsi_14, 100);
  assert.equal(value.returns["1Y"], 219);
  assert.equal(value.returns["1W"], 1.27);
  assert.equal(value.peers[0]?.ticker, "GOLDIETF");
  assert.equal(value.expense_ratio, null);
  assert.equal(value.sources.history, "Fixture quotes and history");
});

test("ETF details keep BSE prices separate from NSE NAV and turnover", async () => {
  const tool = toolFor([100, 100], { price: 200, day: { volume: 0 } });
  const result = await tool.run(tool.input.parse({ symbol: "GOLDBEES.BO" }), context());
  assert.ok("payload" in result);
  assert.equal(result.payload.symbol, "XBOM:GOLDBEES");
  assert.equal(result.payload.nav, null);
  assert.equal(result.payload.nav_premium_discount_pct, null);
  assert.equal(result.payload.turnover_cr, 0);
  assert.equal(result.payload.liquidity_rating, "Low Liquidity");
  assert.equal(result.payload.dma_50, null);
  assert.equal(result.payload.rsi_14, null);
  assert.equal(result.payload.trend_signal, null);
});

test("ETF RSI handles flat and falling closes with sufficient warm-up", async () => {
  for (const [closes, expected] of [
    [Array.from({ length: 15 }, () => 100), 50],
    [Array.from({ length: 15 }, (_, index) => 100 - index), 0],
  ] as const) {
    const tool = toolFor(closes);
    const result = await tool.run(tool.input.parse({ symbol: "GOLDBEES.NS" }), context());
    assert.ok("payload" in result);
    assert.equal(result.payload.rsi_14, expected);
  }
});

test("ETF details report source failures and preserve cancellation", async () => {
  const tool = etfDetailsTool(route({}).capabilities, now);
  const result = await tool.run(tool.input.parse({ symbol: "UNKNOWN" }), context());
  assert.ok("payload" in result);
  assert.equal(result.payload.current_price, null);
  assert.equal(result.payload.liquidity_rating, null);
  assert.equal(result.payload.warnings.length, 3);
  assert.deepEqual(result.payload.peers, []);
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(tool.run(tool.input.parse({ symbol: "UNKNOWN" }), { signal: controller.signal }), {
    name: "AbortError",
  });
});

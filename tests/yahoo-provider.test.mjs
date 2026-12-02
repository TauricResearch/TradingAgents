// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { DataError } from "../dist/data/errors.js";
import { route } from "../dist/data/router.js";
import { yahooProvider } from "../dist/data/yahoo/provider.js";

const now = () => new Date("2026-12-02T12:00:00Z");
const month = { from: "2026-11-02", to: "2026-12-02" };
const year = { from: "2025-12-02", to: "2026-12-02" };
const listings = [
  ["WDAY", "WDAY", "NMS", "USD", "America/New_York"],
  ["AAPL", "AAPL", "NMS", "USD", "America/New_York"],
  ["BRK.B", "BRK-B", "NYQ", "USD", "America/New_York"],
  ["XHKG:700", "0700.HK", "HKG", "HKD", "Asia/Hong_Kong"],
  ["XTSE:RCI.B", "RCI-B.TO", "TOR", "CAD", "America/Toronto"],
  ["510500.SS", "510500.SS", "SHH", "CNY", "Asia/Shanghai"],
  ["security:510300.ss", "510300.SS", "SHH", "CNY", "Asia/Shanghai"],
  ["159915.SZ", "159915.SZ", "SHZ", "CNY", "Asia/Shanghai"],
  ["XSHG:510500", "510500.SS", "SHH", "CNY", "Asia/Shanghai"],
  ["XSHE:159915", "159915.SZ", "SHZ", "CNY", "Asia/Shanghai"],
];

for (const [input, symbol, exchange, currency, exchangeTimezoneName] of listings) {
  test(`Yahoo quote and daily history for ${input}`, async () => {
    const meta = { symbol, currency, exchangeTimezoneName, fullExchangeName: exchange };
    const periodStarts = [];
    const provider = yahooProvider({
      now,
      client: {
        async quote(requested) {
          assert.equal(requested, symbol);
          return {
            ...meta,
            exchange,
            regularMarketPrice: 10,
            regularMarketVolume: 123400,
            regularMarketTime: new Date("2026-11-30T20:30:00Z"),
          };
        },
        async chart(requested, options) {
          assert.equal(requested, symbol);
          assert.equal(options.interval, "1d");
          assert.equal(options.period2, "2026-12-10");
          periodStarts.push(options.period1);
          const bar = { open: 10, high: 12, low: 9, close: 10, adjclose: 5, volume: 123400 };
          return {
            meta: { ...meta, exchangeName: exchange },
            quotes: [
              { ...bar, date: new Date("2026-01-05T12:00:00Z") },
              { ...bar, date: new Date("2026-11-27T12:00:00Z"), close: null },
              { ...bar, date: new Date("2026-11-30T12:00:00Z") },
              { ...bar, date: new Date("2026-12-01T12:00:00Z"), open: null },
              { ...bar, date: new Date("2026-12-02T12:00:00Z") },
            ],
          };
        },
      },
    });
    const { quotes, priceHistory } = provider.capabilities;
    const quote = await quotes.quote(input);
    assert.equal(provider.name, "Yahoo");
    assert.equal(quote.instrument.key, symbol);
    assert.equal(quote.instrument.currency, currency);
    assert.equal(quote.instrument.venue, exchange);
    assert.equal(quote.price_basis, "as traded");
    assert.equal(quote.price, 10);
    assert.equal(quote.day.volume, 123400);
    assert.equal(quote.session_date, currency === "CNY" || currency === "HKD" ? "2026-12-01" : "2026-11-30");

    const history = await priceHistory.daily(input, month);
    assert.deepEqual(
      history.bars.map((bar) => bar.date),
      ["2026-11-30", "2026-12-01"],
    );
    assert.equal(history.instrument.currency, currency);
    assert.equal(history.price_basis, "split_dividend_adjusted");
    assert.deepEqual(history.bars[0], {
      date: "2026-11-30",
      open: 5,
      high: 6,
      low: 4.5,
      close: 5,
      volume: 123400,
      revision: "final",
    });
    assert.equal(history.bars[1].open, null);
    assert.equal(history.coverage.missing_sessions, 1);

    const annual = await priceHistory.daily(input, year);
    assert.deepEqual(
      annual.bars.map((bar) => bar.date),
      ["2026-01-05", "2026-11-30", "2026-12-01"],
    );
    assert.deepEqual(periodStarts, [month.from, year.from]);
  });
}

test("Yahoo rejects the opposite mainland venue for both quote and history", async () => {
  const { quotes, priceHistory } = yahooProvider({
    now,
    client: {
      async quote() {
        return { symbol: "510500.SS", exchange: "SHZ" };
      },
      async chart() {
        return { meta: { symbol: "510500.SS", exchangeName: "SHZ" }, quotes: [] };
      },
    },
  }).capabilities;
  await assert.rejects(quotes.quote("510500.SS"), { kind: "unsupported" });
  await assert.rejects(priceHistory.daily("510500.SS", month), { kind: "unsupported" });
});

test("Yahoo reports no data for a missing listing", async () => {
  const { quotes, priceHistory } = yahooProvider({
    now,
    client: {
      async quote() {
        return undefined;
      },
      async chart() {
        throw Object.assign(new Error("HTTP 404"), { code: 404 });
      },
    },
  }).capabilities;
  await assert.rejects(quotes.quote("999999.SS"), { kind: "no_data" });
  await assert.rejects(priceHistory.daily("999999.SS", month), { kind: "no_data" });
});

test("Yahoo handles prices after a Tauric miss while lookup stays on Tauric", async () => {
  const symbol = "510500.SS";
  const unsupported = () => {
    throw new DataError("unsupported", "instrument not registered", { source: "Tauric" });
  };
  const { capabilities } = route({
    tauric: {
      name: "Tauric",
      capabilities: {
        quotes: { quote: unsupported },
        priceHistory: { daily: unsupported },
        instruments: { search: async () => [] },
      },
    },
    yahoo: yahooProvider({
      now,
      client: {
        quote: async (requested) => ({ symbol: requested, exchange: "SHH", regularMarketPrice: 10 }),
        chart: async (requested) => ({ meta: { symbol: requested, exchangeName: "SHH" }, quotes: [] }),
      },
    }),
  });
  const quote = await capabilities.quotes.quote(symbol);
  const history = await capabilities.priceHistory.daily(symbol, month);
  for (const result of [quote, history]) {
    assert.equal(result.source, "Yahoo");
    assert.deepEqual(result.after, ["Tauric"]);
    assert.equal(result.data.instrument.key, symbol);
  }
  const lookup = await capabilities.instruments.search(symbol);
  assert.equal(lookup.source, "Tauric");
  assert.deepEqual(lookup.data, []);
});

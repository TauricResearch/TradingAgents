// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { z } from "zod";
import { misuseOf, parse } from "../src/cli/args.js";
import type { Settings } from "../src/config/settings.js";
import { DEFAULT_LIMITS } from "../src/contracts/limits.js";
import type { DailyBars, DataProvider } from "../src/data/capabilities.js";
import { DataError } from "../src/data/errors.js";
import { startDashboard } from "../src/web/server.js";
import { createDashboardService, equityInstrument } from "../src/web/service.js";

const clock = () => new Date("2026-12-12T09:00:00Z");
const settings: Settings = {
  connected: [],
  sync: false,
  syncAsked: false,
  keys: [],
  keyFrom: {},
  problems: [],
  limits: structuredClone(DEFAULT_LIMITS),
};
const assets = {
  "/assets/app.js": { contentType: "text/javascript", body: "/* browser fixture */" },
  "/assets/app.css": { contentType: "text/css", body: "body { margin: 0 }" },
};
function history(key: string): DailyBars {
  return {
    instrument: { key, currency: "INR" },
    price_basis: "adjusted",
    bars: [
      { date: "2026-12-09", open: 100, high: 105, low: 99, close: 104, volume: 0, revision: "final" },
      { date: "2026-12-10", close: null, revision: "final" },
      { date: "2026-12-11", open: 104, high: 108, low: 101, close: 106, volume: 1000, revision: "final" },
    ],
    coverage: { from: "2026-12-09", through: "2026-12-11", complete: false, missing_sessions: 1 },
    earlier_end: null,
  };
}
function provider(calls: string[] = []): DataProvider {
  return {
    name: "Fixture source",
    capabilities: {
      quotes: {
        async quote(key) {
          calls.push(key);
          return {
            instrument: { key, currency: "INR", name: "Fixture listing" },
            price: 106,
            change: 0,
            change_percent: 0,
            price_time: "2026-12-11T10:00:00Z",
            price_basis: "unadjusted",
          };
        },
      },
      priceHistory: {
        async daily(key) {
          calls.push(key);
          return history(key);
        },
      },
    },
  };
}
const signal = () => new AbortController().signal;

test("company suggestions preserve listing identity and filter by market and exchange", async () => {
  const service = createDashboardService(settings, {
    providers: {},
    listingSearch: async () => ({
      quotes: [
        { symbol: "MSTCLTD.NS", exchange: "NSI", quoteType: "EQUITY", longname: "MSTC Limited" },
        { symbol: "MSTCLTD.BO", exchange: "BSE", quoteType: "EQUITY", shortname: "MSTC BSE" },
        { symbol: "MSFT", exchange: "NMS", quoteType: "EQUITY", shortname: "Microsoft" },
        { symbol: "0700.HK", exchange: "HKG", quoteType: "EQUITY", shortname: "Tencent" },
        { symbol: "ABC", exchange: "NMS", quoteType: "EQUITY", isYahooFinance: false },
        { symbol: "INVALID", exchange: "UNKNOWN", quoteType: "EQUITY" },
        { symbol: "BTC-USD", exchange: "CCC", quoteType: "CRYPTOCURRENCY" },
        { symbol: "MSTCLTD.NS", exchange: "NSI", quoteType: "EQUITY" },
      ],
    }),
  });
  const nse = await service.companies({ query: "MSTC" }, signal());
  assert.equal(nse.data?.length, 1);
  assert.equal(nse.data?.[0]?.key, "XNSE:MSTCLTD");
  assert.equal(nse.data?.[0]?.name, "MSTC Limited");
  assert.equal(
    (await service.companies({ query: "MSTC", exchange: "XBOM" }, signal())).data?.[0]?.key,
    "XBOM:MSTCLTD",
  );
  assert.deepEqual(
    (await service.companies({ query: "company", market: "global" }, signal())).data?.map((row) => row.key),
    ["XNAS:MSFT", "XHKG:0700"],
  );
  await assert.rejects(service.companies({ query: "x" }, signal()));
  await assert.rejects(service.companies({ query: "MSTC", extra: "value" }, signal()));
});

test("company suggestion outages and cancellation retain their distinct states", async () => {
  const service = createDashboardService(settings, {
    providers: {},
    listingSearch: async () => {
      throw new Error("Private upstream failure");
    },
  });
  const result = await service.companies({ query: "MSTC" }, signal());
  assert.equal(result.status, "unavailable");
  assert.doesNotMatch(result.error?.message ?? "", /Private upstream/);
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(service.companies({ query: "MSTC" }, controller.signal));
});

test("history refresh reads only the loaded listing's history and rejects future dates", async () => {
  let quotes = 0;
  const fixture = provider();
  const service = createDashboardService(settings, {
    clock,
    providers: {
      yahoo: {
        ...fixture,
        capabilities: {
          ...fixture.capabilities,
          quotes: {
            async quote() {
              quotes++;
              throw new Error("Quote should not run");
            },
          },
        },
      },
    },
  });
  const result = await service.history({ symbol: "XBOM:500325", market: "global", period: "6mo" }, signal());
  assert.equal(result.instrument, "XBOM:500325");
  assert.equal(result.period, "6mo");
  assert.equal(result.history.status, "available");
  assert.equal(quotes, 0);
  await assert.rejects(service.history({ symbol: "AAPL", end: "2027-01-01" }, signal()));
});

test("ETF and IPO HTTP routes reject invalid queries and expose provider outages", async (context) => {
  const service = createDashboardService(settings, { providers: {}, clock });
  const dashboard = await startDashboard(service, { port: 0, assets });
  context.after(() => dashboard.close());
  for (const path of ["/api/etfs", "/api/ipos", "/api/ipos/details?query=Example"]) {
    const response = await fetch(dashboard.url + path);
    assert.equal(response.status, 200);
    assert.equal(z.object({ status: z.string() }).parse(await response.json()).status, "unavailable");
  }
  for (const path of [
    "/api/etfs?extra=1",
    "/api/etfs/details?symbol=crypto:BTC",
    "/api/ipos/details?query=",
    "/api/ipos?query=a&query=b",
  ]) {
    assert.equal((await fetch(dashboard.url + path)).status, 400);
  }
  const details = await service.etfDetails({ symbol: "500325.BO" }, signal());
  assert.equal(details.data?.canonical_symbol, "500325.BO");
  assert.equal(details.data?.current_price, null);
  assert.equal(details.data?.nav, null);
});

test("fund dashboard validates queries and preserves routed search results and outages", async () => {
  const calls: string[] = [];
  const service = createDashboardService(settings, {
    clock,
    providers: {
      mfapi: {
        name: "Fund fixture",
        capabilities: {
          mutualFunds: {
            async search(query) {
              calls.push(query);
              return [{ schemeCode: 123, schemeName: "Fixture Fund" }];
            },
            async details() {
              throw new DataError("unavailable", "NAV unavailable", { source: "MFAPI" });
            },
          },
        },
      },
    },
  });
  const result = await service.fundSearch({ query: " Fixture " }, signal());
  assert.equal(result.data?.[0]?.schemeCode, 123);
  assert.deepEqual(calls, ["Fixture"]);
  assert.equal((await service.fundNav({ scheme: "123" }, signal())).status, "unavailable");
  await assert.rejects(service.fundNav({ scheme: "123", as_of: "2027-01-01" }, signal()));
  await assert.rejects(service.fundSearch({ query: "", extra: "ignored" }, signal()));
});

test("dashboard identity preserves qualified venues and separates India/global bare symbols", () => {
  assert.equal(equityInstrument("reliance", "india", "XNSE"), "XNSE:RELIANCE");
  assert.equal(equityInstrument("500325", "india", "XBOM"), "XBOM:500325");
  assert.equal(equityInstrument("RELIANCE.BO", "india", "XNSE"), "XBOM:RELIANCE");
  assert.equal(equityInstrument("security:RELIANCE.NS", "global", "XBOM"), "XNSE:RELIANCE");
  assert.equal(equityInstrument("AAPL", "global", "XNSE"), "AAPL");
  assert.equal(equityInstrument("XLON:VOD", "global", "XNSE"), "XLON:VOD");
  assert.throws(() => equityInstrument("crypto:BTC-USD", "global", "XNSE"));
  assert.throws(() => equityInstrument("<script>", "india", "XNSE"));
});

test("dashboard snapshots reuse history conversion and retain dates, zero values, gaps and price bases", async () => {
  const calls: string[] = [];
  const service = createDashboardService(settings, { providers: { yahoo: provider(calls) }, clock });
  const snapshot = await service.snapshot({ symbol: "RELIANCE.BO", period: "3mo" }, signal());
  assert.equal(snapshot.instrument, "XBOM:RELIANCE");
  assert.deepEqual(calls, ["XBOM:RELIANCE", "XBOM:RELIANCE"]);
  assert.equal(snapshot.quote.data?.change_percent, 0);
  assert.equal(snapshot.quote.source, "Fixture source");
  assert.equal(snapshot.quote.data?.price_basis, "unadjusted");
  assert.equal(snapshot.history.data?.price_basis, "adjusted");
  assert.deepEqual(snapshot.history.data?.closes, [104, null, 106]);
  assert.equal(snapshot.history.data?.volumes[0], 0);
  assert.equal(snapshot.history.data?.through, "2026-12-11");
});

test("data failures preserve available history and redact credentials and URL query parameters", async () => {
  const secret = "private-provider-key";
  const failing = provider();
  failing.capabilities.quotes = {
    async quote() {
      throw new DataError(
        "unavailable",
        `Provider ${secret} failed at https://user:password@example.test/data?token=query-secret`,
        { source: "Fixture source" },
      );
    },
  };
  const service = createDashboardService(
    { ...settings, keys: [secret] },
    { providers: { yahoo: failing }, clock },
  );
  const result = await service.snapshot({ symbol: "RELIANCE.NS" }, signal());
  assert.equal(result.quote.status, "unavailable");
  assert.equal(result.history.status, "available");
  const text = JSON.stringify(result);
  for (const value of [secret, "password", "query-secret"]) assert.ok(!text.includes(value));
  assert.equal(result.quote.error?.code, "unavailable");
});

test("config reports effective capabilities and context without credentials or endpoint query data", () => {
  const service = createDashboardService(
    {
      ...settings,
      keys: ["private-model-key"],
      tauricKey: "private-tauric-key",
      model: {
        provider: "openai-compatible",
        model: "local",
        baseURL: "http://user:password@localhost:11434/v1?token=query-secret",
        apiKey: "private-model-key",
        numCtx: 8192,
        contextWindow: 32768,
        thinking: "none",
        sampling: { thinking: {}, plain: {} },
      },
    },
    { providers: { yahoo: provider() }, clock },
  );
  const config = service.config();
  assert.equal(config.model?.contextWindow, 8192);
  assert.equal(config.model?.endpoint, "http://localhost:11434/v1");
  assert.equal(config.credentials.tauric, true);
  assert.equal(config.capabilities.find((capability) => capability.id === "quotes")?.configured, true);
  assert.equal(config.capabilities.find((capability) => capability.id === "news")?.configured, false);
  for (const value of ["private-model-key", "private-tauric-key", "password", "query-secret"])
    assert.ok(!JSON.stringify(config).includes(value));
});

test("input validation rejects invalid and future dates before contacting a provider", async () => {
  const calls: string[] = [];
  const service = createDashboardService(settings, { providers: { yahoo: provider(calls) }, clock });
  for (const input of [
    { symbol: "RELIANCE.NS", end: "2026-02-30" },
    { symbol: "RELIANCE.NS", end: "2027-01-01" },
    { symbol: "", period: "3mo" },
    { symbol: "RELIANCE.NS", period: "invalid" },
    { symbol: "RELIANCE.NS", unexpected: "value" },
  ])
    await assert.rejects(service.snapshot(input, signal()));
  assert.deepEqual(calls, []);
});

test("web and ui command flags are scoped and validated", () => {
  for (const command of ["web", "ui"]) {
    const args = parse([command, "--port", "8123", "--host", "127.0.0.1"]);
    assert.equal(misuseOf(command, [], args.values), undefined);
    assert.ok(misuseOf(command, [], parse([command, "--port", "0"]).values));
    assert.ok(misuseOf(command, [], parse([command, "--port", "1.5"]).values));
    assert.ok(misuseOf(command, [], parse([command, "--host", "0.0.0.0"]).values));
    assert.ok(misuseOf(command, [], parse([command, "-p", "Question"]).values));
  }
  assert.ok(misuseOf(undefined, [], parse(["--port", "8123"]).values));
});

test("disconnecting a browser request cancels its provider work", { timeout: 3000 }, async (context) => {
  let began = () => {};
  let stopped = () => {};
  const started = new Promise<void>((resolve) => {
    began = resolve;
  });
  const cancelled = new Promise<void>((resolve) => {
    stopped = resolve;
  });
  const slow = provider();
  slow.capabilities.quotes = {
    quote: async (_key, call) =>
      new Promise((_resolve, reject) => {
        const abort = () => {
          stopped();
          reject(new DOMException("cancelled", "AbortError"));
        };
        call?.signal?.addEventListener("abort", abort, { once: true });
        began();
      }),
  };
  const service = createDashboardService(settings, { providers: { yahoo: slow }, clock });
  const dashboard = await startDashboard(service, { port: 0, assets });
  context.after(() => dashboard.close());
  const controller = new AbortController();
  const pending = fetch(`${dashboard.url}/api/equities/snapshot?symbol=RELIANCE.NS`, {
    signal: controller.signal,
  });
  await started;
  controller.abort();
  await assert.rejects(pending);
  await cancelled;
});

test("HTTP routes serve the app, handle concurrent snapshots, validate requests and restrict origins", async (context) => {
  const service = createDashboardService(settings, { providers: { yahoo: provider() }, clock });
  const dashboard = await startDashboard(service, { port: 0, assets });
  context.after(() => dashboard.close());
  assert.match(await (await fetch(dashboard.url)).text(), /TradingAgents/);
  const asset = await fetch(`${dashboard.url}/assets/app.js`);
  assert.match(asset.headers.get("content-type") ?? "", /javascript/);
  assert.match(asset.headers.get("content-security-policy") ?? "", /default-src 'self'/);
  assert.equal((await fetch(`${dashboard.url}/api/health`)).status, 200);
  assert.equal((await fetch(`${dashboard.url}/api/config`)).headers.get("cache-control"), "no-store");
  const responses = await Promise.all(
    ["RELIANCE.NS", "500325.BO"].map(async (symbol) => {
      const response = await fetch(`${dashboard.url}/api/equities/snapshot?symbol=${symbol}`);
      assert.equal(response.status, 200);
      return response.json() as Promise<{ instrument: string }>;
    }),
  );
  assert.deepEqual(
    responses.map((response) => response.instrument),
    ["XNSE:RELIANCE", "XBOM:500325"],
  );
  assert.equal((await fetch(`${dashboard.url}/api/equities/snapshot?symbol=x&symbol=y`)).status, 400);
  assert.equal((await fetch(`${dashboard.url}/api/equities/snapshot?symbol=x&period=bad`)).status, 400);
  assert.equal(
    (await fetch(`${dashboard.url}/api/config`, { headers: { origin: "https://example.test" } })).status,
    403,
  );
  assert.equal((await fetch(`${dashboard.url}/api/config`, { method: "POST" })).status, 405);
  assert.equal((await fetch(`${dashboard.url}/missing`)).status, 404);
});

test("dashboard startup reports a busy port and rejects remote binding or missing assets", async (context) => {
  const service = createDashboardService(settings, { providers: {}, clock });
  const first = await startDashboard(service, { port: 0, assets });
  context.after(() => first.close());
  await assert.rejects(startDashboard(service, { port: Number(new URL(first.url).port), assets }), {
    code: "EADDRINUSE",
  });
  await assert.rejects(startDashboard(service, { host: "0.0.0.0", assets }), /loopback/);
  await assert.rejects(startDashboard(service, { assets: {} }), /assets are missing/);
});

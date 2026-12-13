// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { etfProvider } from "../src/data/etf-directory.js";
import { route } from "../src/data/router.js";
import { DATA_TOOLS } from "../src/tools/catalog.js";

const feed = {
  timestamp: "09-Dec-2026 15:30:00",
  navDate: "08-Dec-2026",
  data: [
    { symbol: "GOLDBEES", assets: "Gold", ltP: "102", nav: "100", trdVal: "20,000,000", per: "0", qty: "0" },
    { symbol: "GOLDIETF", assets: "Gold", ltP: "99", nav: "100", trdVal: "30,000,000" },
    { symbol: "LIQUIDCASE", assets: "Nifty 1D Rate Liquid ETF", ltP: "100", trdVal: "0" },
    { symbol: "MID150BEES", assets: "Nifty Midcap 150", ltP: "-", nav: "0" },
  ],
};
function setup(fetcher: typeof fetch, clock?: () => Date) {
  return route({ nseEtfs: etfProvider(fetcher, clock) }).capabilities;
}

test("ETF catalog tool ranks turnover and preserves dates, missing fields and genuine zeros", async () => {
  const data = setup(async () => Response.json(feed));
  const entry = DATA_TOOLS.find((tool) => tool.name === "indian_etf_screen");
  assert.ok(entry);
  const tool = entry.make(data, () => new Date());
  const result = await tool.run(tool.input.parse({}), { signal: new AbortController().signal });
  assert.ok("provenance" in result);
  assert.equal(result.provenance.source, "NSE ETF directory");
  const screen = await data.etfs.screen(undefined, 10);
  assert.equal(screen.data.observed_at, feed.timestamp);
  assert.equal(screen.data.nav_date, feed.navDate);
  assert.deepEqual(
    screen.data.listings.map((row) => row.ticker),
    ["GOLDIETF", "GOLDBEES", "LIQUIDCASE", "MID150BEES"],
  );
  const gold = screen.data.listings[1];
  assert.equal(gold?.canonical_symbol, "GOLDBEES.NS");
  assert.equal(gold?.nav_date, feed.navDate);
  assert.equal(gold?.observed_at, feed.timestamp);
  assert.equal(gold?.turnover_cr, 2);
  assert.equal(gold?.nav_premium_discount_pct, 2);
  assert.equal(gold?.day_change_pct, 0);
  assert.equal(gold?.volume, 0);
  assert.equal(gold?.expense_ratio, null);
  assert.equal(screen.data.listings[2]?.cluster, "debt_liquid");
  assert.equal(screen.data.listings[2]?.nav_premium_discount_pct, null);
  assert.equal(screen.data.listings[3]?.price, null);
});

test("ETF peers accept exchange aliases, exclude the target and infer absent symbols", async () => {
  const data = setup(async () => Response.json(feed));
  for (const symbol of ["GOLDBEES.NS", "XNSE:GOLDBEES", "GOLDBEES.BO"]) {
    assert.deepEqual(
      (await data.etfs.screen(symbol, 5)).data.listings.map((row) => row.ticker),
      ["GOLDIETF"],
    );
  }
  assert.equal((await data.etfs.screen("NEWGOLD", 1)).data.listings[0]?.ticker, "GOLDIETF");
  assert.deepEqual((await data.etfs.screen("UNKNOWN", 5)).data.listings, []);
});

test("NSE session fallback transfers cookies and retains source dates", async () => {
  const urls: string[] = [];
  const data = setup(async (url, options) => {
    urls.push(String(url));
    if (urls.length === 1) return new Response(null, { status: 403 });
    if (urls.length === 2)
      return new Response(null, { headers: { "Set-Cookie": "session=abc; Path=/; Secure" } });
    assert.equal(new Headers(options?.headers).get("Cookie"), "session=abc");
    return Response.json(feed);
  });
  assert.equal((await data.etfs.screen(undefined, 1)).data.nav_date, feed.navDate);
  assert.equal(urls.length, 3);
});

test("ETF cache expires, marks failed refresh stale, and isolates returned rows", async () => {
  let time = 0;
  let failed = false;
  let calls = 0;
  const data = setup(
    async () => {
      calls++;
      if (failed) throw new Error("offline");
      return Response.json(feed);
    },
    () => new Date(time),
  );
  const first = await data.etfs.screen(undefined, 5);
  const firstListing = first.data.listings[0];
  assert.ok(firstListing);
  firstListing.price = 999;
  assert.equal((await data.etfs.screen(undefined, 5)).data.listings[0]?.price, 99);
  assert.equal(calls, 1);
  time = 900_000;
  failed = true;
  const stale = await data.etfs.screen(undefined, 5);
  assert.equal(stale.data.stale, true);
  assert.equal(stale.data.observed_at, feed.timestamp);
});

test("ETF failures and cancellation propagate without invented listings", async () => {
  const data = setup(async () => Response.json({ data: [] }));
  await assert.rejects(data.etfs.screen(undefined, 5), /NSE ETF directory is unavailable/);
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(data.etfs.screen(undefined, 5, { signal: controller.signal }), { name: "AbortError" });
});

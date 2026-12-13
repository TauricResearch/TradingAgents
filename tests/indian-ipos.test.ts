// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { ipoProvider, parseIpoCatalog, parseIpoProspectus } from "../src/data/ipos.js";
import { route } from "../src/data/router.js";
import { ipoDetailsTool, ipoListTool } from "../src/tools/indian-ipos.js";

test("current IPOWatch headers parse unclassified cells and keep zero GMP and price bands", () => {
  const html = `<table><tr><th>IPO NAME</th><th>IPO GMP</th><th>TREND</th><th>PRICE BAND</th><th>Unlisted Price</th><th>DATE</th><th>TYPE</th><th>STATUS</th><th>LAST UPDATED</th></tr>
  <tr><td><a href="/example-ipo-details/">Example 2 Technologies</a></td><td>₹0</td><td>→</td><td>₹95 - ₹100</td><td>₹100 (0.00%)</td><td>15 Dec - 17 Dec</td><td>Mainboard</td><td>Upcoming</td><td>12 Dec 2026</td></tr>
  <tr><td><a href="/pending-ipo-details/">Pending</a></td><td>--</td><td></td><td>₹0</td><td></td><td>TBA</td><td>SME</td><td>Upcoming</td><td></td></tr></table>
  <table><tr><th>Company</th><th>Issue Price</th></tr><tr><td>Unrelated</td><td>₹500</td></tr></table>`;
  const rows = parseIpoCatalog(html);
  assert.equal(rows.length, 2);
  assert.equal(rows[0]?.name, "Example 2 Technologies");
  assert.equal(rows[0]?.gmp, 0);
  assert.equal(rows[0]?.min_price, 95);
  assert.equal(rows[0]?.cut_off_price, 100);
  assert.equal(rows[0]?.detail_url, "https://ipowatch.in/example-ipo-details/");
  assert.equal(rows[0]?.listing_gain_reported, "0.00%");
  assert.equal(rows[1]?.gmp, null);
  assert.equal(rows[1]?.cut_off_price, null);
});

// Shared disclosure fixtures from the Python IPO pipeline suite.
const feed = `
<table>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/bombay-coated-special-steels-ipo/">Bombay Coated and Special Steels Limited</a> Open</td>
    <td class="column-2">₹18</td>
    <td class="column-3">--</td>
    <td class="column-4">₹82</td>
    <td class="column-5">21.95%</td>
    <td class="column-6">29 Oct - 4 Nov</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/bls-polymers-ipo/">BLS Polymers Limited</a> Upcoming</td>
    <td class="column-2">₹25</td>
    <td class="column-3">--</td>
    <td class="column-4">₹150</td>
    <td class="column-5">16.67%</td>
    <td class="column-6">Nov 2026</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/c2c-advanced-systems-ipo/">C2C Advanced Systems Limited</a> Closed</td>
    <td class="column-2">₹120</td>
    <td class="column-3">--</td>
    <td class="column-4">₹226</td>
    <td class="column-5">53.10%</td>
    <td class="column-6">22 Nov - 26 Nov</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/enviro-infra-engineers-ipo/">Enviro Infra Engineers Limited</a> Listed</td>
    <td class="column-2">₹0</td>
    <td class="column-3">--</td>
    <td class="column-4">₹148</td>
    <td class="column-5">0.0%</td>
    <td class="column-6">Listed Nov 29</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/ntpc-green-energy-ipo/">NTPC Green Energy Limited</a> Listed</td>
    <td class="column-2">₹0</td>
    <td class="column-3">--</td>
    <td class="column-4">₹108</td>
    <td class="column-5">0.0%</td>
    <td class="column-6">Listed Nov 27</td>
  </tr>
  <tr>
    <td class="column-1"><a href="https://ipowatch.in/swiggy-ipo/">Swiggy Limited</a> Listed</td>
    <td class="column-2">₹0</td>
    <td class="column-3">--</td>
    <td class="column-4">₹390</td>
    <td class="column-5">0.0%</td>
    <td class="column-6">Listed Nov 13</td>
  </tr>
</table>
`;
const detail = `
<table>
  <tr><th>Price Band</th><td>₹78 to ₹82 Per Share</td></tr>
  <tr><th>Total Issue Size</th><td>₹183.06 Crore</td></tr>
  <tr><th>Fresh Issue</th><td>₹183.06 Crore</td></tr>
  <tr><th>Listing At</th><td>BSE SME</td></tr>
</table>
<table>
  <tr><td>Retail Min</td><td>1 Lot</td><td>182</td><td>₹14,924</td></tr>
</table>
<table><tr><td>Dates</td></tr></table>
<table><tr><td>Shares Offered</td></tr></table>
<table><tr><td>Reservation</td></tr></table>
<table>
  <tr><td>Total</td><td>Equity Shares</td><td>62,824,115</td><td>62,824,115</td></tr>
</table>
<table>
  <tr><th>Objects of the Issue</th><th>Amount (₹ Cr)</th></tr>
  <tr><td>Repayment or prepayment of certain borrowings availed by our Company</td><td>125.00</td></tr>
  <tr><td>Financing the acquisition of capital equipment under lease arrangement from Siemens Financial Services</td><td>15.77</td></tr>
  <tr><td>General corporate purposes</td><td>42.29</td></tr>
</table>
<table>
  <tr><th>Period Ended</th><th>Total Assets</th><th>Total Revenue</th><th>Profit After Tax</th><th>Net Worth</th></tr>
  <tr><td>31 Mar 2022</td><td>150.0</td><td>250.0</td><td>15.0</td><td>80.0</td></tr>
  <tr><td>31 Mar 2023</td><td>200.0</td><td>320.0</td><td>22.0</td><td>110.0</td></tr>
  <tr><td>31 Mar 2024</td><td>280.0</td><td>450.0</td><td>35.0</td><td>160.0</td></tr>
  <tr><td>30 Sep 2024</td><td>340.0</td><td>550.0</td><td>48.0</td><td>210.0</td></tr>
</table>
<table>
  <tr><td>Debt to Equity</td><td>2.78</td></tr>
  <tr><td>Net Asset Value (NAV)</td><td>₹22.50</td></tr>
  <tr><td>RoNW</td><td>18.5%</td></tr>
  <tr><td>EBITDA Margin</td><td>14.2%</td></tr>
</table>
<table>
  <tr><th>Company</th><th>Face Value</th><th>P/E</th><th>RoNW</th><th>EPS</th><th>Total Revenue</th></tr>
  <tr><td>BMW Industries Limited</td><td>1</td><td>14.98</td><td>12.5%</td><td>4.2</td><td>550.0</td></tr>
  <tr><td>Manaksia Coated Metals & Industries Limited</td><td>1</td><td>31.03</td><td>15.2%</td><td>2.1</td><td>420.0</td></tr>
  <tr><td>Shiv Aum Steels Limited</td><td>10</td><td>98.54</td><td>8.4%</td><td>1.1</td><td>180.0</td></tr>
</table>
`;

const fixed = () => new Date("2026-12-10T12:00:00Z");
const context = () => ({ signal: new AbortController().signal });

test("current reordered IPO disclosures distinguish financials, ownership, dates and proceeds", () => {
  const parsed = parseIpoProspectus(`
    <table><tr><td>Listing Date</td><td>18 Dec 2026</td></tr><tr><td>Listing At</td><td>BSE &amp; NSE</td></tr>
    <tr><td>Price Band</td><td>₹120 - ₹127</td></tr><tr><td>Lot Size</td><td>118 Shares</td></tr>
    <tr><td>Total Issue Size</td><td>Approx 1329.57 Cr10,46,90,222 Equity Shares</td></tr>
    <tr><td>Fresh Issue</td><td>Approx 425.00 Cr</td></tr><tr><td>Offer for Sale</td><td>904.57 Cr</td></tr></table>
    <table><tr><th>Particular</th><th>Pre IPO</th><th>Post IPO</th></tr><tr><td>Promoter</td><td>27.55%</td><td>25.93%</td></tr></table>
    <ul class="ipo-objectives"><li><span>01</span>Repayment : 90.00 Cr</li><li><span>02</span>General corporate purposes : - Cr</li></ul>
    <table><tr><th>Period Ended</th><th>31 MAR 2026</th><th>31 MAR 2025</th></tr>
    <tr><td>Total Income</td><td>1324.03</td><td>1000.65</td></tr><tr><td>Profit After Tax</td><td>-148.88</td><td>-117.41</td></tr>
    <tr><td>Assets</td><td>1194.64</td><td>951.12</td></tr><tr><td>NET Worth</td><td>222.04</td><td>107.91</td></tr></table>
    <table><tr><th>KPI</th><th>31 Mar 2026</th></tr><tr><td>ROE</td><td>-67.05%</td></tr></table>`);
  assert.equal(parsed?.exchange, "BSE & NSE");
  assert.equal(parsed?.lot_size, 118);
  assert.equal(parsed?.issue_size_cr, 1329.57);
  assert.equal(parsed?.fresh_issue_cr, 425);
  assert.equal(parsed?.ofs_cr, 904.57);
  assert.deepEqual(parsed?.objects_of_issue, [
    { description: "Repayment", amount_cr: 90 },
    { description: "General corporate purposes", amount_cr: null },
  ]);
  assert.equal(parsed?.financials[0]?.pat, "-148.88");
  assert.equal(parsed?.financials[1]?.revenue, "1000.65");
  assert.equal(parsed?.roe, "-67.05%");
  assert.equal(parsed?.post_ipo_shares, null);
  assert.equal(parseIpoProspectus("<table><tr><td>Unrelated</td><td>7</td></tr></table>"), null);
});

test("IPO directory preserves feed status, real zero GMP and source links", () => {
  const rows = parseIpoCatalog(feed);
  assert.equal(rows.length, 6);
  assert.equal(rows[0]?.status, "Open");
  assert.equal(rows[0]?.gmp, 18);
  assert.equal(rows[3]?.status, "Listed");
  assert.equal(rows[3]?.gmp, 0);
  assert.equal(rows[0]?.detail_url, "https://ipowatch.in/bombay-coated-special-steels-ipo/");
  const missing = parseIpoCatalog(feed.replace("₹18", "--"));
  assert.equal(missing[0]?.gmp, null);
});

test("IPO parser reads ten-table disclosures and follows financial column headings", () => {
  const parsed = parseIpoProspectus(detail);
  assert.ok(parsed);
  assert.equal(parsed.cut_off_price, 82);
  assert.equal(parsed.min_price, 78);
  assert.equal(parsed.issue_size_cr, 183.06);
  assert.equal(parsed.fresh_issue_cr, 183.06);
  assert.equal(parsed.ofs_cr, 0);
  assert.equal(parsed.lot_size, 182);
  assert.equal(parsed.market_cap_cr, 515.16);
  assert.equal(parsed.objects_of_issue.length, 3);
  assert.equal(parsed.debt_to_equity, 2.78);
  assert.equal(parsed.financials[0]?.period, "31 Mar 2022");
  assert.equal(parsed.financials[0]?.revenue, "250.0");
  assert.equal(parsed.financials[0]?.assets, "150.0");
  assert.equal(parsed.financials[0]?.net_worth, "80.0");
  assert.equal(parsed.peers[0]?.pe, "14.98");
  assert.equal(parseIpoProspectus("<p>No disclosure</p>"), null);
});

test("IPO tools expose derived metrics with source availability through the router", async () => {
  const capabilities = route({
    ipoWatch: ipoProvider(
      async (url) => new Response(String(url).includes("grey-market-premium-latest") ? feed : detail),
      fixed,
    ),
  }).capabilities;
  const tool = ipoDetailsTool(capabilities.ipos);
  const result = await tool.run(tool.input.parse({ query: "Bombay Coated and Special Steels" }), context());
  assert.ok("payload" in result);
  assert.equal(result.provenance.source, "IPOWatch");
  assert.equal(result.payload.min_investment, 14924);
  assert.equal(result.payload.estimated_listing_price, 100);
  assert.equal(result.payload.listing_gain_pct, 21.95);
  assert.equal(result.payload.fresh_pct, 100);
  assert.equal(result.payload.ofs_pct, 0);
  assert.equal(result.payload.promoter_exit_flag, false);
  assert.equal(result.payload.disclosure_status.fresh_issue_cr, "available");
  assert.equal(result.payload.prospectus_retrieved_at, fixed().toISOString());
  const listingTool = ipoListTool(capabilities.ipos);
  const listed = await listingTool.run({}, context());
  assert.ok("payload" in listed);
  assert.equal(listed.payload.listings.length, 6);
});

test("IPO source failures retain missing disclosures and unknown queries fail clearly", async () => {
  const capabilities = route({
    ipoWatch: ipoProvider(
      async (url) =>
        String(url).includes("grey-market-premium-latest")
          ? new Response(feed)
          : new Response(null, { status: 503 }),
      fixed,
    ),
  }).capabilities;
  const result = await capabilities.ipos.details("Bombay Coated and Special Steels");
  assert.equal(result.data.prospectus, null);
  assert.equal(result.data.fresh_pct, null);
  assert.equal(result.data.disclosure_status.fresh_issue_cr, "undisclosed");
  assert.ok(result.data.warnings.includes("Awaiting prospectus disclosure"));
  await assert.rejects(capabilities.ipos.details("MISSING COMPANY"), /not found/);
});

test("IPO cache expiry preserves original retrieval time after refresh failure", async () => {
  let time = fixed().getTime();
  let fail = false;
  const capabilities = route({
    ipoWatch: ipoProvider(
      async () => {
        if (fail) throw new Error("offline");
        return new Response(feed);
      },
      () => new Date(time),
    ),
  }).capabilities;
  const first = await capabilities.ipos.list();
  const name = first.data.listings[0]?.name;
  const row = first.data.listings[0];
  assert.ok(row);
  row.name = "Modified";
  assert.equal((await capabilities.ipos.list()).data.listings[0]?.name, name);
  time += 1_800_000;
  fail = true;
  const stale = await capabilities.ipos.list();
  assert.equal(stale.data.stale, true);
  assert.equal(stale.data.retrieved_at, first.data.retrieved_at);
});

test("IPO first-load failures and cancellation cannot supply a seed catalog", async () => {
  const capabilities = route({
    ipoWatch: ipoProvider(async () => new Response("<p>Unavailable</p>"), fixed),
  }).capabilities;
  await assert.rejects(capabilities.ipos.list(), /directory is unavailable/);
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(capabilities.ipos.list({ signal: controller.signal }), { name: "AbortError" });
});

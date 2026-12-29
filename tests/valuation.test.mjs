// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { dcfTool } from "../dist/tools/valuation.js";

const dcf = dcfTool();
const profile = {
  symbol: "ADR",
  instrument: "Example ADR",
  currency: "USD",
  facts: { financial_currency: "EUR", market_cap: 800, shares_outstanding: 100 },
};
const inputs = {
  profile,
  flows: [100],
  net_debt: 0,
  discount: { rate_pct: 10 },
  terminal_growth_pct: 0,
};

const run = (input) => dcf.run(dcf.input.parse(input));

test("a DCF with amounts given in the trading currency can use the listing's shares and market cap", async () => {
  const { payload } = await run(inputs);
  assert.equal(payload.currency, "USD");
  assert.equal(payload.dcf.per_share, 10);
  assert.equal(payload.dcf.vs_market_cap_pct, 25);
  assert.ok(payload.notes.some((note) => note.includes("EUR") && note.includes("USD")));

  const staged = await run({
    ...inputs,
    flows: undefined,
    base_fcf: 100,
    stages: [{ years: 1, growth_pct: 0 }],
    net_debt: 100,
  });
  assert.equal(staged.payload.dcf.per_share, 9);
});

test("a DCF cannot use reporting-currency figures with a different trading currency", async () => {
  const mismatch = /reports in EUR and trades in USD/;
  await assert.rejects(run({ ...inputs, net_debt: undefined }), mismatch);
  await assert.rejects(run({ ...inputs, flows: undefined, cash_flow: {} }), mismatch);
  const discount = {
    risk_free_pct: 4,
    beta: 1,
    equity_risk_premium_pct: 6,
    cost_of_debt_pct: 5,
    tax_rate_pct: 20,
  };
  await assert.rejects(run({ ...inputs, discount }), mismatch);
});

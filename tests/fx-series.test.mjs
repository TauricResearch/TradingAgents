// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { priceHistoryTool } from "../dist/tools/price-history.js";
import { oneCurrency, prepare } from "../dist/tools/series.js";
import { ToolRefusalError } from "../dist/tools/tool.js";

async function rates(symbol) {
  const history = priceHistoryTool(
    {
      async referenceRates() {
        return {
          source: "fixture",
          after: [],
          notes: [],
          data: {
            basis: "reference rates",
            rates: [{ date: "2026-01-30", value: 1.2 }],
            complete: true,
            earlier_end: null,
          },
        };
      },
    },
    () => new Date("2026-01-30"),
  );
  const result = await history.run(history.input.parse({ symbol }), { signal: new AbortController().signal });
  return prepare(history.output.parse(result.payload));
}

test("FX histories quoted in the same currency can share a portfolio", async () => {
  const eur = await rates("fx:EURUSD");
  const gbp = await rates("fx:GBPUSD");
  assert.equal(eur.label, "fx:EURUSD");
  assert.equal(eur.currency, "USD");
  assert.deepEqual(oneCurrency("portfolio_risk", [eur, gbp]), []);
});

test("FX histories with different quote currencies are still refused", async () => {
  const eur = await rates("fx:EURUSD");
  const yen = await rates("fx:USDJPY");
  assert.throws(() => oneCurrency("optimize_portfolio", [eur, yen]), ToolRefusalError);
});

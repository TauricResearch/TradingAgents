// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";

import { compsTool } from "../dist/tools/valuation.js";

async function compare(peers) {
  const calls = [];
  const tool = compsTool({
    profile: async (symbol) => {
      calls.push(symbol);
      return {
        data: { pe_ratio: { AAPL: 20, MSFT: 30, GOOG: 10, NVDA: 50 }[symbol] },
        source: "Tauric",
        notes: [],
        after: [],
        syncs: true,
      };
    },
  });
  const args = tool.input.parse({ symbol: "AAPL", peers });
  const { payload } = await tool.run(args, { signal: new AbortController().signal });
  return { calls, peers: payload.peers, row: payload.rows.find((r) => r.target === 20) };
}

test("repeating one peer does not satisfy the three-peer minimum", async () => {
  const { calls, peers, row } = await compare(["msft", "MSFT", "security:MSFT"]);
  assert.deepEqual(calls, ["AAPL", "MSFT"]);
  assert.deepEqual(peers, ["MSFT"]);
  assert.equal(row.peers, 1);
  assert.equal(row.median, null);
  assert.equal(row.implied_change_pct, null);
});
test("a repeated outlier cannot shift the median", async () => {
  const { row } = await compare(["MSFT", "GOOG", "NVDA", "NVDA", "AAPL"]);
  assert.equal(row.median, 30);
  assert.equal(row.peers, 3);
});

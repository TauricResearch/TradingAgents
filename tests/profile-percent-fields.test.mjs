// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";

import { profileTool } from "../dist/tools/company.js";
import { EvidenceStore } from "../dist/tools/evidence-store.js";
import { ToolRegistry } from "../dist/tools/registry.js";

async function profile(symbol, facts) {
  const tool = profileTool({
    profile: async () => ({
      data: { instrument: { key: `security:${symbol}`, name: "Example", currency: "USD" }, ...facts },
      source: "Tauric",
      notes: [],
      after: [],
      syncs: true,
    }),
  });
  const registry = new ToolRegistry([tool]);
  const store = new EvidenceStore();
  const signal = new AbortController().signal;
  const result = await registry.execute(
    { callId: "c1", name: "profile", args: { symbol } },
    new Set(["profile"]),
    { signal, evidence: store.scope("turn", "run", 1, signal) },
  );
  assert.equal(result.failure, undefined, result.output);
  return { lines: result.output.split("\n"), raw: store.get(result.evidence).payload.facts };
}

test("profile labels short interest and ownership like other fractions, keeping the raw evidence", async () => {
  const facts = {
    profit_margin: 0.2762,
    short_interest_of_float: 0.0063,
    institutional_ownership: 0.65,
    insider_ownership: 0.02,
    pe_ratio: 20,
  };
  const { lines, raw } = await profile("EXCO", facts);
  assert.deepEqual(raw, facts);
  assert.ok(lines.includes("profit_margin: 27.62% (fraction 0.2762)"));
  assert.ok(lines.includes("short_interest_of_float: 0.63% (fraction 0.0063)"));
  assert.ok(lines.includes("institutional_ownership: 65% (fraction 0.65)"));
  assert.ok(lines.includes("insider_ownership: 2% (fraction 0.02)"));
  assert.ok(lines.includes("pe_ratio: 20"));
});

test("profile labels fund yield and negative five-year returns, leaving NAV unscaled", async () => {
  const facts = { fund_yield: 0.0098, avg_return_5y: -0.05, nav_price: 23.45 };
  const { lines, raw } = await profile("EXFD", facts);
  assert.deepEqual(raw, facts);
  assert.ok(lines.includes("fund_yield: 0.98% (fraction 0.0098)"));
  assert.ok(lines.includes("avg_return_5y: -5% (fraction -0.05)"));
  assert.ok(lines.includes("nav_price: 23.45"));
});

test("profile distinguishes zero ownership from an unavailable value", async () => {
  const { lines, raw } = await profile("EXCO", { institutional_ownership: 0, insider_ownership: null });
  assert.deepEqual(raw, { institutional_ownership: 0 });
  assert.ok(lines.includes("institutional_ownership: 0% (fraction 0)"));
  assert.ok(!lines.some((line) => line.startsWith("insider_ownership:")));
});

// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { correlate } from "../dist/compute/correlation.js";
import { riskOf } from "../dist/compute/risk.js";
import { returnsRiskTool } from "../dist/tools/risk.js";

const dates = ["2026-01-05", "2026-01-06", "2026-01-06", "2026-01-07"];

test("conflicting closes cannot change risk depending on row order", () => {
  for (const values of [
    [100, 80, 120, 110],
    [100, 120, 80, 110],
  ]) {
    const result = riskOf({ label: "ABC", perYear: 252, dates, values });
    assert.match(result.error, /ABC has conflicting values for 2026-01-06/);
  }
});

test("returns_risk still reports the other series in the same request", async () => {
  const tool = returnsRiskTool();
  const input = tool.input.parse({
    series: [
      { label: "ABC", dates, values: [100, 80, 120, 110] },
      { label: "XYZ", dates, values: [100, 80, 80, 110] },
    ],
  });
  const { payload } = await tool.run(input);
  const { results } = tool.output.parse(payload);
  assert.match(results[0].error, /ABC.*2026-01-06/);
  assert.equal(results[1].max_drawdown.depth_pct, -20);
});

test("a zero level in the second series still counts as a value when checking for conflicts", () => {
  const result = correlate(
    [
      { label: "ABC", dates, values: [100, 80, 80, 110] },
      { label: "XYZ", dates, values: [10, 0, 12, 13] },
    ],
    "levels",
  );
  assert.match(result.error, /XYZ has conflicting values for 2026-01-06/);
});

test("identical and missing duplicate closes preserve the usable observation", () => {
  for (const values of [
    [100, 80, 80, 110],
    [100, null, 80, 110],
    [100, 80, null, 110],
  ]) {
    const result = riskOf({ label: "ABC", perYear: 252, dates, values });
    assert.equal(result.returns, 2);
    assert.equal(result.max_drawdown.depth_pct, -20);
  }
});

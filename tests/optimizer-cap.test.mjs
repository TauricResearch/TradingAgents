// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { optimizeOf } from "../dist/compute/optimize.js";

const dates = Array.from({ length: 21 }, (_, i) =>
  new Date(Date.UTC(2026, 0, i + 1)).toISOString().slice(0, 10),
);

test("the smallest cap suggested after a refusal works on retry", async () => {
  for (const n of [3, 4, 7]) {
    const series = Array.from({ length: n }, (_, i) => ({
      label: String(i),
      dates,
      values: dates.map((_, t) => 100 + ((t * (i + 1)) % 11)),
      perYear: 365,
    }));
    const optimize = (maxWeight) => optimizeOf(series, { method: "min_variance", maxWeight });
    const refused = await optimize(0.1);
    assert.match(refused.error, /cannot reach a total of 1/);

    const cap = Number(refused.error.match(/smallest cap .* is ([\d.]+)/)[1]);
    const result = await optimize(cap);
    assert.equal(result.error, undefined);
    for (const { weight } of result.portfolio.weights) assert.ok(Math.abs(weight - 1 / n) < 1e-12);
  }
});

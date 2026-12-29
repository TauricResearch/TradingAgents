// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { indicatorsOf } from "../dist/compute/indicators.js";

const dates = ["2026-06-01", "2026-06-02", "2026-06-03", "2026-06-04", "2026-06-05"];
const closes = [98.9, 99.9, 99.9, 99.9, 98.9];
const bars = { dates, closes, highs: closes, lows: closes };

test("equal closes only cross below the SMA when the price falls", () => {
  const { results } = indicatorsOf(bars, [{ name: "sma", periods: [3] }], 0);
  assert.deepEqual(results[0].crossings[0].events, [{ date: "2026-06-05", event: "below" }]);
});

test("a flat Bollinger window has zero bandwidth and no %B", () => {
  const { columns } = indicatorsOf(bars, [{ name: "bollinger", periods: [3] }], 0);
  assert.equal(columns.bb_percent_b_3[3], null);
  assert.equal(columns.bb_bandwidth_3[3], 0);
  assert.equal(columns.bb_middle_3[3], 99.9);
  assert.ok(columns.bb_bandwidth_3[4] > 0);
});

// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { correlationTool } from "../dist/tools/correlation.js";

async function runCorrelation(series, of = "levels") {
  const tool = correlationTool();
  const { payload, summary } = await tool.run(tool.input.parse({ series, of }));
  return { matrix: tool.output.parse(payload).matrix, summary };
}

test("constant decimal levels have no correlation, even with themselves", async () => {
  const { matrix } = await runCorrelation([
    { label: "flat", values: Array(6).fill(10.2) },
    { label: "rising", values: [2, 3, 4, 5, 6, 7] },
  ]);
  assert.deepEqual(matrix, [
    [null, null],
    [null, 1],
  ]);
});

for (const other of [0.1, 0.7]) {
  test(`constant levels of 10.2 and ${other} have no pairwise correlation`, async () => {
    const { matrix, summary } = await runCorrelation([
      { label: "A", values: Array(6).fill(10.2) },
      { label: "B", values: Array(6).fill(other) },
    ]);
    assert.deepEqual(matrix, [
      [null, null],
      [null, null],
    ]);
    assert.match(summary, /no movement/);
  });
}

test("constancy is determined on the observations left after alignment", async () => {
  const dates = ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"];
  const { matrix } = await runCorrelation([
    { label: "left", dates, values: [1, 0.1, 0.1, 0.1] },
    { label: "right", dates, values: [null, 1, 2, 3] },
  ]);
  assert.deepEqual(matrix, [
    [null, null],
    [null, 1],
  ]);
});

test("small changes still count, and constant returns remain undefined", async () => {
  const series = [
    { label: "small moves", values: [1, 1.00000001, 1.00000002, 1.00000003] },
    { label: "doubling", values: [1, 2, 4, 8] },
  ];
  assert.equal((await runCorrelation(series)).matrix[0][0], 1);
  assert.deepEqual((await runCorrelation(series, "returns")).matrix[1], [null, null]);
});

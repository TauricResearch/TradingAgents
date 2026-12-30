// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { alignRows, previewLines } from "../dist/cli/preview-rows.js";

test("a missing drawdown leaves room before the Sharpe ratio", () => {
  const rows = [
    ["A", "max drawdown -5%", "Sharpe 1"],
    ["B", "", "Sharpe 2"],
  ];
  const lines = previewLines({ rows, right: [1, 2] }, { width: 80, rows: 3 });
  assert.deepEqual(lines, [
    { text: "A  max drawdown -5%  Sharpe 1" },
    { text: "B                    Sharpe 2" },
  ]);
});

test("labels stay left and values line up by display width, with or without a label", () => {
  const rows = [
    ["fees 12%", "A"],
    ["100%", "B"],
    ["费 2%", "C"],
    ["fees 1%", "D"],
  ];
  assert.deepEqual(alignRows(rows, new Set([0])), [
    "fees 12%  A",
    "    100%  B",
    "费    2%  C",
    "fees  1%  D",
  ]);
});

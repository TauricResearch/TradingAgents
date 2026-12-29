// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { dcfOf } from "../dist/compute/valuation.js";
import { dcfTool } from "../dist/tools/valuation.js";

const inputs = { discount_pct: 10, terminal_growth_pct: 2, net_debt: 0 };

test("zero enterprise value has no terminal share", () => {
  const result = dcfOf({ ...inputs, flows: [0, 0] });
  assert.equal(result.enterprise_value, 0);
  assert.equal(result.terminal_share_pct, null);
  assert.deepEqual(JSON.parse(JSON.stringify(result)), result);
});

test("a zero terminal value still has a zero share of positive enterprise value", () => {
  const result = dcfOf({ ...inputs, flows: [100, 0] });
  assert.equal(result.terminal_share_pct, 0);
});

test("positive enterprise value keeps its terminal share and warning", () => {
  const result = dcfOf({ ...inputs, flows: [100, 100] });
  assert.equal(result.terminal_share_pct, 85.9);
  assert.match(result.notes.join("\n"), /rests mostly on the terminal/);
});

test("dcf renders an undefined terminal share without a percentage", async () => {
  const tool = dcfTool();
  const input = tool.input.parse({
    flows: [0, 0],
    terminal_growth_pct: 2,
    discount: { rate_pct: 10 },
    net_debt: 0,
  });
  const { payload } = await tool.run(input);
  const rendered = tool.render(payload).join("\n");
  assert.doesNotMatch(rendered, /NaN|Infinity|null%/);
  assert.match(rendered, /terminal share undefined: enterprise value is zero/);
});

// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";

import { priceHistoryTool } from "../dist/tools/price-history.js";
import { prepare } from "../dist/tools/series.js";

const limited = { volume: { reason: "temporarily_unavailable", retry: "later" } };

async function historyOf(bars) {
  const daily = async () => ({
    data: {
      bars,
      instrument: { key: "security:EXCO", currency: "USD", name: "Example" },
      price_basis: "split_dividend_adjusted",
      coverage: { from: bars[0].date, through: bars.at(-1).date, complete: true, missing_sessions: 0 },
    },
    source: "Tauric",
    notes: [],
    after: [],
    syncs: true,
  });
  const tool = priceHistoryTool({ daily }, () => new Date("2026-01-08T12:00:00Z"));
  const { payload } = await tool.run(
    { symbol: "EXCO", interval: "daily", period: "1mo" },
    { signal: new AbortController().signal },
  );
  return payload;
}

test("a volume note on a final bar stays in price_history without a revision warning", async () => {
  const bars = await historyOf([
    { date: "2026-01-02", close: 100, revision: "final", volume: null, field_states: limited },
    { date: "2026-01-05", close: 101, revision: "final", volume: 1200 },
  ]);
  const series = prepare(bars);

  assert.deepEqual(bars.states, ["volume: temporarily_unavailable, may change if asked later", null]);
  assert.deepEqual(series.dates, ["2026-01-02", "2026-01-05"]);
  assert.deepEqual(series.values, [100, 101]);
  assert.deepEqual(series.notes, []);
});

test("a field reason of provisional does not mark a final bar as provisional", async () => {
  const bars = await historyOf([
    {
      date: "2026-01-02",
      close: 100,
      revision: "final",
      field_states: { volume: { reason: "provisional", retry: "later" } },
    },
  ]);
  assert.match(bars.states[0], /^volume: provisional/);
  assert.deepEqual(prepare(bars).notes, []);
});

test("warn only for provisional dates, with or without a field note", async () => {
  const bars = await historyOf([
    { date: "2026-01-02", close: 100, revision: "final", field_states: limited },
    { date: "2026-01-05", close: 101, revision: "provisional" },
    { date: "2026-01-06", close: 104, revision: "provisional", field_states: limited },
  ]);
  const series = prepare(bars);
  assert.deepEqual(series.notes, ["EXCO: not final yet, so may still change: 2026-01-05, 2026-01-06"]);
  assert.deepEqual(series.values, [100, 101, 104]);
});

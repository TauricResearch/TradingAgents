// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import {
  initialPaperState,
  markPaperPortfolio,
  PaperTradeError,
  paperEquity,
  submitPaperTrade,
} from "./portfolio.js";

test("paper buy and sell update cash and positions", () => {
  let state = initialPaperState(10_000);
  state = submitPaperTrade(state, {
    date: "2026-12-28",
    instrument: "spy",
    side: "buy",
    quantity: 10,
    price: 100,
  });
  assert.equal(state.cash, 9_000);
  assert.equal(state.positions.SPY?.quantity, 10);

  state = submitPaperTrade(state, {
    date: "2026-12-29",
    instrument: "SPY",
    side: "sell",
    quantity: 4,
    price: 110,
  });
  assert.equal(state.cash, 9_440);
  assert.equal(state.positions.SPY?.quantity, 6);
});

test("paper portfolio rejects cash shortfall and overselling", () => {
  const state = initialPaperState(100);
  assert.throws(
    () =>
      submitPaperTrade(state, {
        date: "2026-12-28",
        instrument: "SPY",
        side: "buy",
        quantity: 2,
        price: 60,
      }),
    PaperTradeError,
  );

  assert.throws(
    () =>
      submitPaperTrade(state, {
        date: "2026-12-28",
        instrument: "SPY",
        side: "sell",
        quantity: 1,
        price: 60,
      }),
    PaperTradeError,
  );
});

test("paper position respects max weight", () => {
  const state = initialPaperState(1_000);
  assert.throws(
    () =>
      submitPaperTrade(state, {
        date: "2026-12-28",
        instrument: "SPY",
        side: "buy",
        quantity: 10,
        price: 100,
        max_weight: 0.25,
      }),
    /max_weight/,
  );
});

test("paper mark updates equity with completed closes", () => {
  let state = initialPaperState(1_000);
  state = submitPaperTrade(state, {
    date: "2026-12-28",
    instrument: "SPY",
    side: "buy",
    quantity: 2,
    price: 100,
  });
  state = markPaperPortfolio(state, "2026-12-29", { SPY: 125 });

  assert.equal(state.positions.SPY?.last_close, 125);
  assert.equal(paperEquity(state), 1_050);
});

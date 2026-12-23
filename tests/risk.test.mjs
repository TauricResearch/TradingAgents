// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { relativeOf, riskOf } from "../dist/compute/risk.js";

const dates = Array.from({ length: 121 }, (_, i) =>
  new Date(Date.UTC(2025, 0, i + 1)).toISOString().slice(0, 10),
);

function series(price, perYear = 365) {
  return { label: "asset", dates, values: dates.map((_, i) => price(i)), perYear };
}

test("constant growth has no Sharpe ratio or usable benchmark variance", () => {
  const variable = series((i) => 100 + (i % 3));
  for (const perYear of [252, 365]) {
    const smooth = series((i) => 100 * 1.001 ** i, perYear);
    const risk = riskOf(smooth);
    assert.equal(risk.volatility_pct, 0);
    assert.equal(risk.sharpe, null);
    assert.ok("error" in relativeOf(variable, smooth));
    const asset = relativeOf(smooth, variable);
    assert.equal(asset.beta, 0);
    assert.equal(asset.correlation, 0);
  }
});

test("small real variation survives even when displayed volatility rounds to zero", () => {
  const small = series((i) => 100 * 1.001 ** i * (1 + (i % 2) * 1e-10));
  const risk = riskOf(small);
  assert.equal(risk.volatility_pct, 0);
  assert.ok(Number.isFinite(risk.sharpe));
  assert.equal(relativeOf(small, small).beta, 1);
});

test("constant active returns have no information ratio", () => {
  function book(premium) {
    let price = 100;
    return series((i) => {
      if (i > 0) price *= 1 + premium + (i % 2 ? 0.015 : -0.01);
      return price;
    });
  }
  const relative = relativeOf(book(0.001), book(0));
  assert.equal(relative.beta, 1);
  assert.equal(relative.tracking_error_pct, 0);
  assert.equal(relative.information_ratio, null);
});

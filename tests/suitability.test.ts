// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0

import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  type SuitabilityEvidence,
  suitabilityMarkdown,
  suitabilityOf,
  withSuitability,
} from "../src/compute/suitability.ts";

const record = (tool: string, payload: unknown): SuitabilityEvidence => ({ tool, payload });

function risingBars(symbol: string, days: number, start = 100): SuitabilityEvidence {
  const closes = Array.from({ length: days }, (_, i) => start + i);
  return record("price_history", {
    symbol,
    quoted_as: "price",
    closes,
    volumes: closes.map(() => 1_000_000),
  });
}

describe("suitabilityOf", () => {
  it("fits a quality compounder that also pays a supported dividend", () => {
    const scored = suitabilityOf([
      record("profile", {
        symbol: "MSFT",
        facts: {
          market_cap: 3_000_000_000_000,
          pe_ratio: 32,
          profit_margin: 0.35,
          operating_margin: 0.31,
          return_on_equity: 0.28,
          revenue_growth: 0.08,
          debt_to_equity: 0.4,
          current_ratio: 1.4,
          dividend_yield: 0.021,
          payout_ratio: 0.32,
          beta: 0.9,
        },
      }),
      record("returns_risk", {
        results: [
          { label: "MSFT", volatility_pct: 18, max_drawdown: { depth_pct: 12, recovered: "2026-01-02" } },
        ],
      }),
      record("technicals", {
        symbol: "MSFT",
        price_vs_sma50: "below",
        price_vs_sma200: "below",
        sma50_vs_sma200: "below",
      }),
    ]);
    assert.ok(scored);
    const fits = scored.fits.map((fit) => fit.label);
    const less = scored.lessSuitable.map((fit) => fit.label);
    assert.ok(fits.includes("Quality compounder"));
    assert.ok(fits.includes("Income"));
    assert.ok(less.includes("Speculative"));
    assert.ok(less.includes("Momentum / tactical"));
    const markdown = suitabilityMarkdown([
      record("profile", {
        symbol: "MSFT",
        facts: {
          market_cap: 3_000_000_000_000,
          operating_margin: 0.31,
          return_on_equity: 0.28,
          debt_to_equity: 0.4,
          dividend_yield: 0.021,
          payout_ratio: 0.32,
        },
      }),
      record("returns_risk", {
        results: [
          { label: "MSFT", volatility_pct: 18, max_drawdown: { depth_pct: 12, recovered: "2026-01-02" } },
        ],
      }),
    ]);
    assert.match(markdown ?? "", /## Investor suitability/);
    assert.match(markdown ?? "", /Quality compounder/);
    assert.match(markdown ?? "", /dividend yield 2.1%/);
  });

  it("marks a high-volatility small-cap as speculative", () => {
    const scored = suitabilityOf([
      record("profile", {
        symbol: "SPEC",
        facts: {
          market_cap: 800_000_000,
          profit_margin: -0.12,
          debt_to_equity: 2.8,
          dividend_yield: 0,
          beta: 1.8,
        },
      }),
      record("returns_risk", {
        results: [
          {
            label: "SPEC",
            volatility_pct: 62,
            max_drawdown: { depth_pct: -48, recovered: null },
          },
        ],
      }),
    ]);
    assert.ok(scored);
    assert.ok(scored.fits.some((fit) => fit.label === "Speculative"));
    assert.ok(scored.lessSuitable.some((fit) => fit.label === "Capital preservation"));
    assert.ok(scored.lessSuitable.some((fit) => fit.label === "Income"));
  });

  it("reads a momentum streak from price history already recorded", () => {
    const scored = suitabilityOf([
      risingBars("MOMO", 12),
      record("technicals", {
        symbol: "MOMO",
        price_vs_sma50: "above",
        price_vs_sma200: "above",
        sma50_vs_sma200: "above",
      }),
      record("returns_risk", {
        results: [
          {
            label: "MOMO",
            volatility_pct: 28,
            max_drawdown: { depth_pct: 16, recovered: "2026-02-01" },
            windows: [{ window: "3 months", return_pct: 14 }],
          },
        ],
      }),
    ]);
    assert.ok(scored);
    const momentum = scored.fits.find((fit) => fit.label === "Momentum / tactical");
    assert.ok(momentum);
    assert.ok(momentum.reasons.some((reason) => reason.includes("rising days") || reason.includes("SMA")));
  });

  it("does not invent income or value claims when fundamentals were not fetched", () => {
    const markdown = suitabilityMarkdown([
      record("price_history", {
        symbol: "AAPL",
        quoted_as: "price",
        closes: [100, 101, 102, 101, 103, 104, 105, 104, 106, 107, 108],
        volumes: [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1].map((n) => n * 1_000_000),
      }),
      record("returns_risk", {
        results: [
          { label: "AAPL", volatility_pct: 24, max_drawdown: { depth_pct: 18, recovered: "2026-03-01" } },
        ],
      }),
    ]);
    assert.ok(markdown);
    assert.doesNotMatch(markdown, /dividend yield/);
    assert.doesNotMatch(markdown, /P\/E/);
    assert.doesNotMatch(markdown, /\bIncome\b/);
    assert.doesNotMatch(markdown, /\bValue\b/);
    assert.match(markdown, /Missing:.*profile/);
  });

  it("omits the section when there is no evidence, several companies, or only a benchmark", () => {
    assert.equal(suitabilityOf([]), undefined);
    assert.equal(
      suitabilityOf([
        record("profile", { symbol: "AAPL", facts: { market_cap: 1 } }),
        record("profile", { symbol: "MSFT", facts: { market_cap: 1 } }),
      ]),
      undefined,
    );
    assert.equal(
      suitabilityOf([
        record("price_history", { symbol: "SPY", quoted_as: "price", closes: [100, 101, 102] }),
      ]),
      undefined,
    );
    assert.equal(suitabilityMarkdown([]), undefined);
    assert.equal(withSuitability("The smoke answer.", []), "The smoke answer.");
  });

  it("still classifies one company when a benchmark series is also present", () => {
    const scored = suitabilityOf([
      record("profile", {
        symbol: "AAPL",
        facts: { market_cap: 3_000_000_000_000, dividend_yield: 0.005, beta: 1.1 },
      }),
      record("price_history", { symbol: "AAPL", quoted_as: "price", closes: [100, 101, 99, 100, 102] }),
      record("price_history", { symbol: "SPY", quoted_as: "price", closes: [400, 401, 402, 403, 404] }),
      record("returns_risk", {
        results: [
          { label: "AAPL", volatility_pct: 22, max_drawdown: { depth_pct: 15, recovered: "2026-01-01" } },
          { label: "SPY", volatility_pct: 14, max_drawdown: { depth_pct: 8, recovered: "2026-01-01" } },
        ],
      }),
    ]);
    assert.equal(scored?.symbol, "AAPL");
  });

  it("treats a negative returns_risk drawdown as a deep decline", () => {
    const scored = suitabilityOf([
      record("returns_risk", {
        results: [
          {
            label: "BFLY",
            volatility_pct: 110,
            max_drawdown: { depth_pct: -72.41, recovered: "2026-01-14" },
          },
        ],
      }),
      record("profile", { symbol: "BFLY", facts: { beta: 2.12, market_cap: 1_500_000_000 } }),
    ]);
    assert.ok(scored);
    const speculative = scored.fits.find((fit) => fit.label === "Speculative");
    assert.ok(speculative);
    assert.ok(speculative.reasons.some((reason) => reason.includes("volatility") || reason.includes("beta")));
    const preservation = scored.lessSuitable.find((fit) => fit.label === "Capital preservation");
    assert.ok(preservation);
    assert.ok(
      preservation.reasons.some((reason) => reason.includes("volatility") || reason.includes("drawdown")),
    );
  });

  it("cites the weak figures when a style is less suitable", () => {
    const scored = suitabilityOf([
      record("profile", {
        symbol: "BFLY",
        facts: {
          market_cap: 1_519_183_744,
          profit_margin: -0.4356,
          operating_margin: -0.3609,
          return_on_equity: -0.2765,
          revenue_growth: 0.517,
          debt_to_equity: 0.09983,
          dividend_yield: 0,
          beta: 2.123,
        },
      }),
    ]);
    assert.ok(scored);
    const quality = scored.lessSuitable.find((fit) => fit.label === "Quality compounder");
    assert.ok(quality);
    assert.ok(
      quality.reasons.some((reason) => /ROE|operating margin|profit margin|small market cap/.test(reason)),
    );
    assert.ok(!quality.reasons.some((reason) => reason.includes("debt/equity")));
  });
});

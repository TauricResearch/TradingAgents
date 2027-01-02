import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { evaluate } from "./expression.ts";

describe("evaluate expression edge cases", () => {
  it("computes min and max over large series without stack overflow", () => {
    const big = Array.from({ length: 200_000 }, (_, i) => i + 1);
    assert.deepEqual(evaluate("min(s)", { s: big }), { value: 1 });
    assert.deepEqual(evaluate("max(s)", { s: big }), { value: 200_000 });
  });

  it("rejects Object.prototype names as unknown functions and values", () => {
    const fnRes = evaluate("constructor()", {});
    assert.ok("error" in fnRes && fnRes.error.includes("there is no function named constructor"), JSON.stringify(fnRes));

    const toStrFn = evaluate("toString()", {});
    assert.ok("error" in toStrFn && toStrFn.error.includes("there is no function named toString"), JSON.stringify(toStrFn));

    const valRes = evaluate("toString + 1", {});
    assert.ok("error" in valRes && valRes.error.includes("there is no value named toString"), JSON.stringify(valRes));
  });
});

// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { estimateTokens, requestChars } from "../src/agents/budget.js";
import { type AgentSpec, runAgent } from "../src/agents/index.js";
import type { ModelClient, ModelRequest } from "../src/contracts/index.js";
import { ToolRegistry } from "../src/tools/registry.js";

const registry = new ToolRegistry();
const base: AgentSpec = {
  name: "context-test",
  system: "x".repeat(2500),
  tools: [],
  caps: { steps: 2 },
  contextWindow: 4096,
  maxOutputTokens: 1024,
};

async function run(spec: AgentSpec) {
  const requests: ModelRequest[] = [];
  const client: ModelClient = {
    model: "stub",
    async *stream(request) {
      requests.push(structuredClone(request));
      yield { type: "text", text: "Answer" };
      yield { type: "finish", reason: "stop", usage: { inputTokens: 1, outputTokens: 1 } };
    },
  };
  const outcome = await runAgent(spec, "Question", {
    client,
    registry,
    emit: () => {},
    signal: new AbortController().signal,
  });
  return { outcome, requests };
}

test("reduce the output budget when the first request can still fit the model context", async () => {
  const { outcome, requests } = await run(base);
  assert.equal(outcome.answer, "Answer");
  assert.equal(requests.length, 1);
  const request = requests[0];
  assert.ok(request?.maxOutputTokens && request.maxOutputTokens < 1024);
  assert.equal(
    estimateTokens(requestChars(request.system, request.messages, request.tools), request.maxOutputTokens),
    4096,
  );
});

test("keep the usual output budget when the request fits", async () => {
  const { requests } = await run({ ...base, system: "Short prompt" });
  assert.equal(requests[0]?.maxOutputTokens, 1024);
});

test("reject requests that exceed the input limit or leave too little space for output", async () => {
  for (const spec of [
    { ...base, inputLimit: 3000 },
    { ...base, system: "x".repeat(3900) },
  ]) {
    const { outcome, requests } = await run(spec);
    assert.equal(outcome.error?.kind, "context");
    assert.equal(requests.length, 0);
  }
});

// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { createOpenAICompatible } from "@ai-sdk/openai-compatible";
import { runAgent } from "../src/agents/loop.js";
import type { ModelChunk, ModelRequest } from "../src/contracts/index.js";
import { AiSdkModelClient } from "../src/models/ai-sdk.js";
import { openAICompatibleClient } from "../src/models/openai-compatible.js";
import { textToolCalls } from "../src/models/text-tool-calls.js";
import { calcTool } from "../src/tools/calc.js";
import { ToolRegistry } from "../src/tools/registry.js";

const registry = new ToolRegistry([calcTool()]);
const tools = registry.specs(["calc"]);
const call = { name: "calc", arguments: { expression: "1 + 2" } };
const json = JSON.stringify(call);

test("recover complete objects, arrays, fenced JSON and OpenAI-style call envelopes", () => {
  for (const text of [
    json,
    JSON.stringify([call, call]),
    `\n\`\`\`json\n${json}\n\`\`\`\n`,
    JSON.stringify({ tool_calls: [{ type: "function", function: call }] }),
    JSON.stringify({ function: { ...call, arguments: JSON.stringify(call.arguments) } }),
  ]) {
    const calls = textToolCalls(text, tools);
    assert.ok(calls.length > 0);
    assert.equal(new Set(calls.map((entry) => entry.callId)).size, calls.length);
    assert.ok(calls.every((entry) => entry.name === "calc"));
    assert.ok(calls.every((entry) => entry.args && typeof entry.args === "object"));
  }
});

test("leave malformed, quoted, unknown, invalid and mixed batches as text", () => {
  for (const text of [
    "{broken",
    JSON.stringify(json),
    `For example, use ${json}`,
    `Example\n\`\`\`json\n${json}\n\`\`\``,
    JSON.stringify({ name: "missing", arguments: {} }),
    JSON.stringify({ ...call, arguments: { expression: 123 } }),
    JSON.stringify({ ...call, arguments: [] }),
    JSON.stringify({ ...call, arguments: "{broken" }),
    JSON.stringify({ ...call, description: "example" }),
    JSON.stringify([call, { name: "missing", arguments: {} }]),
    "[]",
  ])
    assert.deepEqual(textToolCalls(text, tools), [], text);
});

function completion(deltas: Record<string, unknown>[], finish = "stop") {
  const events: { delta: Record<string, unknown>; finish_reason: string | null }[] = deltas.map((delta) => ({
    delta,
    finish_reason: null,
  }));
  events.push({ delta: {}, finish_reason: finish });
  const stream = events
    .map(
      (choice) =>
        `data: ${JSON.stringify({
          id: "test",
          object: "chat.completion.chunk",
          created: 0,
          model: "local",
          choices: [{ index: 0, ...choice }],
          ...(choice.finish_reason
            ? { usage: { prompt_tokens: 12, completion_tokens: 5, total_tokens: 17 } }
            : {}),
        })}\n\n`,
    )
    .join("");
  return new Response(`${stream}data: [DONE]\n\n`, {
    headers: { "content-type": "text/event-stream" },
  });
}

async function collect(stream: AsyncIterable<ModelChunk>): Promise<ModelChunk[]> {
  const chunks: ModelChunk[] = [];
  for await (const chunk of stream) chunks.push(chunk);
  return chunks;
}

const request: ModelRequest = {
  system: "Use calc for arithmetic.",
  messages: [{ role: "user", text: "What is 1 + 2?" }],
  tools,
};

test("compatible adapter recovers split text once and preserves usage and finish ordering", async () => {
  const client = openAICompatibleClient({
    baseURL: "https://example.test/v1",
    model: "local",
    fetch: async () => completion([{ content: json.slice(0, 12) }, { content: json.slice(12) }]),
  });
  const chunks = await collect(client.stream(request));
  assert.equal(chunks.filter((chunk) => chunk.type === "tool-call").length, 1);
  const finish = chunks.at(-1);
  assert.equal(finish?.type, "finish");
  assert.equal(finish?.type === "finish" && finish.reason, "tool-calls");
  assert.equal(finish?.type === "finish" && finish.usage.inputTokens, 12);
  assert.equal(finish?.type === "finish" && finish.usage.outputTokens, 5);
});

test("shared SDK clients keep text recovery disabled by default", async () => {
  const provider = createOpenAICompatible({
    name: "test",
    baseURL: "https://example.test/v1",
    fetch: async () => completion([{ content: json }]),
  });
  const client = new AiSdkModelClient(provider.chatModel("local"), "local");
  const chunks = await collect(client.stream(request));
  assert.equal(chunks.filter((chunk) => chunk.type === "tool-call").length, 0);
});

test("interrupted streams and reasoning text cannot produce recovered calls", async () => {
  for (const incomplete of [true, false]) {
    const client = openAICompatibleClient({
      baseURL: "https://example.test/v1",
      model: "local",
      fetch: async () =>
        incomplete
          ? new Response(
              `data: ${JSON.stringify({
                id: "test",
                object: "chat.completion.chunk",
                created: 0,
                model: "local",
                choices: [{ index: 0, delta: { content: json }, finish_reason: null }],
              })}\n\n`,
              { headers: { "content-type": "text/event-stream" } },
            )
          : completion([{ reasoning_content: json }, { content: "Answer" }]),
    });
    const chunks = await collect(client.stream(request));
    assert.equal(chunks.filter((chunk) => chunk.type === "tool-call").length, 0);
    if (incomplete) assert.equal(chunks.at(-1)?.type, "error");
  }
});

test("native calls take precedence over text and truncated or constrained outputs stay text", async () => {
  const native = {
    tool_calls: [
      {
        index: 0,
        id: "native",
        type: "function",
        function: {
          name: "calc",
          arguments: JSON.stringify(call.arguments),
        },
      },
    ],
  };
  const cases: {
    deltas: Record<string, unknown>[];
    finish: string;
    change?: Partial<ModelRequest>;
    count: number;
  }[] = [
    { deltas: [{ content: json }, native], finish: "tool_calls", count: 1 },
    { deltas: [{ content: json }], finish: "length", count: 0 },
    { deltas: [{ content: json }], finish: "content_filter", count: 0 },
    { deltas: [{ content: json }], finish: "stop", change: { toolChoice: "none" }, count: 0 },
    { deltas: [{ content: json }], finish: "stop", change: { tools: [] }, count: 0 },
    {
      deltas: [{ content: json }],
      finish: "stop",
      change: { responseFormat: { schema: { type: "object" } } },
      count: 0,
    },
  ];
  for (const fixture of cases) {
    const client = openAICompatibleClient({
      baseURL: "https://example.test/v1",
      model: "local",
      fetch: async () => completion(fixture.deltas, fixture.finish),
    });
    const chunks = await collect(client.stream({ ...request, ...fixture.change }));
    const calls = chunks.filter((chunk) => chunk.type === "tool-call");
    assert.equal(calls.length, fixture.count);
    if (fixture.count) assert.equal(calls[0]?.callId, "native");
  }
});

test("recovered calls execute through the agent loop and return their result in the next request", async () => {
  const bodies: { messages: { role: string; content?: string; tool_call_id?: string }[] }[] = [];
  const client = openAICompatibleClient({
    baseURL: "https://example.test/v1",
    model: "local",
    fetch: async (_input, init) => {
      bodies.push(JSON.parse(String(init?.body)));
      return completion([{ content: bodies.length === 1 ? json : "The answer is 3." }]);
    },
  });
  const outcome = await runAgent(
    {
      name: "test",
      system: request.system,
      tools: ["calc"],
      caps: { steps: 3 },
    },
    "What is 1 + 2?",
    {
      client,
      registry,
      emit: () => {},
      signal: new AbortController().signal,
    },
  );
  assert.equal(outcome.status, "completed");
  assert.equal(outcome.answer, "The answer is 3.");
  assert.equal(bodies.length, 2);
  const result = bodies[1]?.messages.find((message) => message.role === "tool");
  assert.ok(result?.tool_call_id);
  assert.match(result.content ?? "", /3/);
  assert.equal(outcome.messages.filter((message) => message.role === "tool").length, 1);
});

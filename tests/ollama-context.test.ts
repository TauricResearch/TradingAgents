// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { runAgent } from "../src/agents/loop.js";
import type { ModelChunk, ModelRequest, ModelRoute } from "../src/contracts/index.js";
import { resolveContextWindow } from "../src/engine/factory.js";
import { ollamaURL } from "../src/models/ollama.js";
import { openAICompatibleClient, serverContextWindow } from "../src/models/openai-compatible.js";
import { calcTool } from "../src/tools/calc.js";
import { ToolRegistry } from "../src/tools/registry.js";

const registry = new ToolRegistry([calcTool()]);
const request: ModelRequest = {
  system: "Use calc for arithmetic.",
  messages: [{ role: "user", text: "What is 123 * 456?" }],
  tools: registry.specs(["calc"]),
  maxOutputTokens: 128,
};
const route: Extract<ModelRoute, { provider: "openai-compatible" }> = {
  provider: "openai-compatible",
  baseURL: "http://127.0.0.1:11434",
  model: "qwen3:8b",
  thinking: "none",
  sampling: { thinking: {}, plain: {} },
};
function nativeResponse(frames: object[]) {
  const bytes = new TextEncoder().encode(frames.map((frame) => JSON.stringify(frame)).join("\n"));
  return new Response(
    new ReadableStream({
      start(controller) {
        // Exercise partial lines, split UTF-8 and a final frame without a trailing newline.
        for (let offset = 0; offset < bytes.length; offset += 7)
          controller.enqueue(bytes.slice(offset, offset + 7));
        controller.close();
      },
    }),
    { headers: { "content-type": "application/x-ndjson" } },
  );
}
async function collect(stream: AsyncIterable<ModelChunk>) {
  const chunks: ModelChunk[] = [];
  for await (const chunk of stream) chunks.push(chunk);
  return chunks;
}

test("native Ollama selection handles root, v1 and proxy prefixes with an explicit OpenAI override", () => {
  assert.equal(ollamaURL("http://127.0.0.1:11434/"), "http://127.0.0.1:11434");
  assert.equal(ollamaURL("http://localhost:11434/v1/"), "http://localhost:11434");
  assert.equal(ollamaURL("http://[::1]:11434/api"), "http://[::1]:11434");
  assert.equal(ollamaURL("https://example.test/proxy/v1", "ollama"), "https://example.test/proxy");
  assert.equal(ollamaURL("http://localhost:11434/v1", "openai"), undefined);
  assert.equal(ollamaURL("https://example.test/v1"), undefined);
});

test("native request allocation and engine budgeting agree for cold models and conflicting overrides", async () => {
  for (const fixture of [
    { override: {}, budget: 32768, allocation: 32768 },
    { override: { numCtx: 8192 }, budget: 8192, allocation: 8192 },
    { override: { contextWindow: 8192 }, budget: 8192, allocation: 8192 },
    { override: { contextWindow: 32768, numCtx: 8192 }, budget: 8192, allocation: 8192 },
    { override: { contextWindow: 4096, numCtx: 8192 }, budget: 4096, allocation: 8192 },
  ]) {
    const config = { ...route, ...fixture.override };
    assert.equal((await resolveContextWindow(config)).window, fixture.budget);
    let body: { options: { num_ctx: number } } | undefined;
    const client = openAICompatibleClient({
      ...config,
      fetch: async (input, init) => {
        assert.equal(String(input), "http://127.0.0.1:11434/api/chat");
        body = JSON.parse(String(init?.body));
        return nativeResponse([{ message: { content: "OK" }, done: true }]);
      },
    });
    await collect(client.stream(request));
    assert.equal(body?.options.num_ctx, fixture.allocation);
  }
});

test("other compatible servers retain model-window discovery and the configured endpoint", async () => {
  const calls: string[] = [];
  const window = await serverContextWindow({
    baseURL: "https://example.test/proxy/v1/",
    model: "local",
    fetch: async (input) => {
      calls.push(String(input));
      return Response.json({ data: [{ id: "local", max_model_len: 16384 }] });
    },
  });
  assert.equal(window, 16384);
  assert.deepEqual(calls, ["https://example.test/proxy/v1/models"]);
});

test("native chat preserves reasoning, tools, usage, authentication and multi-turn results", async () => {
  const bodies: {
    think: boolean;
    options: { num_ctx: number; num_predict: number };
    messages: {
      role: string;
      tool_name?: string;
      thinking?: string;
      content: string;
    }[];
  }[] = [];
  const client = openAICompatibleClient({
    baseURL: "http://localhost:11434/v1",
    model: "qwen3:8b",
    numCtx: 4096,
    thinkingSwitch: "ollama",
    apiKey: "test-key",
    fetch: async (_input, init) => {
      assert.equal(new Headers(init?.headers).get("authorization"), "Bearer test-key");
      bodies.push(JSON.parse(String(init?.body)));
      return nativeResponse(
        bodies.length === 1
          ? [
              { message: { thinking: "I need a calculation." }, done: false },
              {
                message: {
                  tool_calls: [{ function: { name: "calc", arguments: { expression: "123 * 456" } } }],
                },
                done: false,
              },
              { done: true, done_reason: "stop", prompt_eval_count: 100, eval_count: 20 },
            ]
          : [{ message: { content: "Résultat: 56088" }, done: true, prompt_eval_count: 150, eval_count: 10 }],
      );
    },
  });
  const outcome = await runAgent(
    {
      name: "test",
      system: request.system,
      tools: ["calc"],
      caps: { steps: 3 },
      sampling: { thinking: true },
      contextWindow: 4096,
    },
    "What is 123 * 456?",
    { client, registry, emit: () => {}, signal: new AbortController().signal },
  );
  assert.equal(outcome.status, "completed");
  assert.equal(outcome.answer, "Résultat: 56088");
  assert.equal(outcome.usage.inputTokens, 250);
  assert.equal(outcome.usage.outputTokens, 30);
  assert.equal(bodies.length, 2);
  assert.equal(bodies[0]?.think, true);
  assert.equal(bodies[0]?.options.num_ctx, 4096);
  assert.ok(
    bodies[1]?.messages.some(
      (message) => message.role === "assistant" && message.thinking === "I need a calculation.",
    ),
  );
  assert.equal(bodies[1]?.messages.find((message) => message.role === "tool")?.tool_name, "calc");
});

test("native structured output and final answers omit tools and default to non-thinking", async () => {
  const bodies: { tools?: unknown; format?: unknown; think: boolean; options: { num_predict: number } }[] =
    [];
  const schema = { type: "object", properties: { answer: { type: "number" } }, required: ["answer"] };
  const client = openAICompatibleClient({
    baseURL: "http://localhost:11434",
    model: "local",
    fetch: async (_input, init) => {
      bodies.push(JSON.parse(String(init?.body)));
      return nativeResponse([{ message: { content: '{"answer":3}' }, done: true }]);
    },
  });
  await collect(client.stream({ ...request, toolChoice: "none", responseFormat: { schema } }));
  assert.equal(bodies[0]?.tools, undefined);
  assert.deepEqual(bodies[0]?.format, schema);
  assert.equal(bodies[0]?.think, false);
  assert.equal(bodies[0]?.options.num_predict, 128);
});

test("native requests preserve proxy query parameters and propagate cancellation", async () => {
  const controller = new AbortController();
  const client = openAICompatibleClient({
    baseURL: "https://example.test/proxy/v1?token=test",
    api: "ollama",
    model: "local",
    fetch: async (input, init) => {
      assert.equal(String(input), "https://example.test/proxy/api/chat?token=test");
      assert.ok(init?.signal);
      controller.abort();
      init.signal.throwIfAborted();
      throw new Error("Expected cancellation");
    },
  });
  const chunks = await collect(client.stream(request, controller.signal));
  const error = chunks.at(-1);
  assert.equal(error?.type, "error");
  assert.equal(error?.type === "error" && error.error.kind, "aborted");
});

test("native HTTP and in-stream errors, malformed frames and interrupted streams stay failures", async () => {
  for (const response of [
    Response.json({ error: "model unavailable" }, { status: 404 }),
    nativeResponse([{ error: "runner failed" }]),
    new Response("{invalid}\n"),
    nativeResponse([{ message: { content: "Partial" }, done: false }]),
  ]) {
    const client = openAICompatibleClient({
      baseURL: "http://localhost:11434",
      model: "local",
      fetch: async () => response,
    });
    const chunks = await collect(client.stream(request));
    assert.equal(chunks.at(-1)?.type, "error");
  }
});

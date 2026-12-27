import { afterEach, describe, expect, it } from "bun:test";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";

import { join } from "node:path";
import { ENV } from "../src/config/env.ts";
import { resolvePaths } from "../src/config/paths.ts";
import { loadSettings } from "../src/config/settings.ts";
import { openAICompatibleClient } from "../src/models/openai-compatible.ts";

const dirs: string[] = [];
afterEach(() => {
  for (const d of dirs.splice(0)) rmSync(d, { recursive: true, force: true });
});

function mockServer(bodies: Record<string, unknown>[]) {
  const fetchImpl = (async (_url: unknown, init?: RequestInit) => {
    bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
    const sse = [
      'data: {"id":"r1","object":"chat.completion.chunk","created":1,"model":"m","choices":[{"index":0,"delta":{"content":"hi"}}]}',
      'data: {"id":"r1","object":"chat.completion.chunk","created":1,"model":"m","choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}',
      "data: [DONE]",
      "",
    ].join("\n");
    return new Response(sse, { headers: { "content-type": "text/event-stream" } });
  }) as typeof globalThis.fetch;
  return fetchImpl;
}

async function bodyFor(
  config: Parameters<typeof openAICompatibleClient>[0],
  thinking?: boolean,
): Promise<Record<string, unknown>> {
  const bodies: Record<string, unknown>[] = [];
  const client = openAICompatibleClient({ ...config, fetch: mockServer(bodies) });
  for await (const _chunk of client.stream({
    system: "s",
    messages: [{ role: "user", text: "u" }],
    tools: [],
    ...(thinking !== undefined ? { sampling: { thinking } } : {}),
  })) {
    // drain the stream so the request completes
  }
  const first = bodies[0];
  if (!first) throw new Error("no request body captured");
  return first;
}

describe("openai-compatible reasoning_effort", () => {
  const base = { baseURL: "http://localhost:8000/v1", model: "my-model" };

  it("sends reasoning_effort for openai-effort while thinking and none when asked not to think", async () => {
    const config = { ...base, thinkingSwitch: "openai-effort" as const, reasoning: "high" as const };
    expect((await bodyFor(config, true)).reasoning_effort).toBe("high");
    expect((await bodyFor(config, false)).reasoning_effort).toBe("none");
  });

  it("leaves reasoning_effort to the server when no level is configured", async () => {
    const body = await bodyFor({ ...base, thinkingSwitch: "openai-effort" }, true);
    expect("reasoning_effort" in body).toBe(false);
    const off = await bodyFor({ ...base, thinkingSwitch: "openai-effort" }, false);
    expect(off.reasoning_effort).toBe("none");
  });

  it("sends no reasoning_effort with the default thinking switch", async () => {
    const body = await bodyFor({ ...base, reasoning: "high" as const }, true);
    expect("reasoning_effort" in body).toBe(false);
    expect("chat_template_kwargs" in body).toBe(false);
  });

  it("loadSettings forwards reasoning and thinking=openai-effort onto the route", async () => {
    const tmp = mkdtempSync(join(process.cwd(), ".test-tmp-"));
    dirs.push(tmp);
    const paths = resolvePaths({ [ENV.home]: tmp });
    writeFileSync(
      paths.config,
      JSON.stringify({
        model: "openai-compatible/my-model",
        reasoning: "low",
        providers: { "openai-compatible": { baseURL: base.baseURL, thinking: "openai-effort" } },
      }),
    );
    const settings = await loadSettings({}, { paths });
    expect(settings.model).toMatchObject({
      provider: "openai-compatible",
      thinking: "openai-effort",
      reasoning: "low",
    });
  });
});

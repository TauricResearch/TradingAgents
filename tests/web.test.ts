import { afterEach, describe, expect, test } from "bun:test";
import type { Server } from "node:http";
import { createWebServer, type WebRuntime } from "../src/web/server.js";

const servers: Server[] = [];

afterEach(async () => {
  await Promise.all(
    servers.splice(0).map(
      (server) =>
        new Promise<void>((resolve) => {
          if (!server.listening) return resolve();
          server.close(() => resolve());
        }),
    ),
  );
});

async function start(runtime: WebRuntime): Promise<string> {
  const server = createWebServer(runtime);
  servers.push(server);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("Missing test server address.");
  return `http://127.0.0.1:${address.port}`;
}

function runtime(overrides: Partial<WebRuntime> = {}): WebRuntime {
  return {
    session: {
      ask: () => {
        const events = async function* () {
          yield {
            v: 1,
            seq: 1,
            ts: new Date().toISOString(),
            session: "session-1",
            turn: "t1",
            run: "t1.main",
            event: { type: "model.reasoning.delta", text: "private reasoning" },
          };
          yield {
            v: 1,
            seq: 2,
            ts: new Date().toISOString(),
            session: "session-1",
            turn: "t1",
            run: "t1.main",
            event: { type: "model.text.delta", text: "Evidence-backed answer." },
          };
          yield {
            v: 1,
            seq: 3,
            ts: new Date().toISOString(),
            session: "session-1",
            turn: "t1",
            event: {
              type: "turn.completed",
              answer: "Evidence-backed answer.",
              sources: [{ n: 1, id: "e1", tool: "quote", label: "ACME", source: "Example" }],
              usage: { inputTokens: 10, outputTokens: 5 },
              durationMs: 1200,
            },
          };
        };
        return {
          id: "t1",
          events: events(),
          outcome: Promise.resolve({
            status: "completed",
            answer: "Evidence-backed answer.",
            usage: { inputTokens: 10, outputTokens: 5 },
            messages: [],
            runs: [],
            history: { added: [] },
            evidence: [],
            durationMs: 1200,
          }),
          cancel() {},
        };
      },
    } as WebRuntime["session"],
    model: "openai/gpt-6.2-sol",
    models: [{ id: "openai/gpt-6.2-sol", label: "GPT · OpenAI" }],
    agents: ["Equity Research"],
    selectModel: async () => {},
    ...overrides,
  };
}

describe("local web interface", () => {
  test("serves the UI and only safe session metadata", async () => {
    const app = runtime();
    const base = await start(app);
    const page = await fetch(base);
    expect(page.status).toBe(200);
    expect(page.headers.get("content-security-policy")).toContain("connect-src 'self'");
    expect(await page.text()).toContain("AGENT GRAPH");

    const status = await fetch(`${base}/api/status`);
    const body = await status.text();
    expect(status.status).toBe(200);
    expect(body).toContain("openai/gpt-6.2-sol");
    expect(body).not.toContain("apiKey");
    expect(body).not.toContain("secret");
  });

  test("streams visible events and sources but never model reasoning", async () => {
    const base = await start(runtime());
    const response = await fetch(`${base}/api/turn`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: "Research ACME", mode: "auto" }),
    });
    const body = await response.text();
    expect(response.status).toBe(200);
    expect(body).toContain("Evidence-backed answer.");
    expect(body).toContain('"id":"e1"');
    expect(body).toContain("event: outcome");
    expect(body).not.toContain("private reasoning");
  });

  test("rejects foreign Host headers and unlisted models", async () => {
    const app = runtime();
    const base = await start(app);
    const denied = await fetch(base, { headers: { Host: "attacker.example" } });
    expect(denied.status).toBe(403);

    const model = await fetch(`${base}/api/model`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: "openai/unknown" }),
    });
    expect(model.status).toBe(400);
  });
});

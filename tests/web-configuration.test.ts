import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { promises as fs } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { type TestContext, test } from "node:test";
import { z } from "zod";
import { resolvePaths } from "../src/config/paths.js";
import type { ModelConnection } from "../src/contracts/settings.js";
import { DashboardConfiguration } from "../src/web/configuration.js";
import { openResearchJobs } from "../src/web/research.js";
import { startDashboard } from "../src/web/server.js";
import { createDashboardService } from "../src/web/service.js";

async function setup(context: TestContext, extra: NodeJS.ProcessEnv = {}) {
  const home = await fs.mkdtemp(join(tmpdir(), "tradex-web-config-"));
  context.after(() => fs.rm(home, { recursive: true, force: true }));
  const env = { TRADINGAGENTS_HOME: home, ...extra };
  const paths = resolvePaths(env);
  const configuration = await DashboardConfiguration.open(paths, env);
  return { paths, configuration, env };
}
const connection = {
  provider: "openai-compatible",
  model: "fixture-a",
  contextWindow: 32768,
  reasoning: "provider-default",
  server: {
    baseURL: "http://127.0.0.1:11434/v1",
    api: "auto",
    thinking: "none",
    numCtx: 32768,
    sampling: { thinking: { temperature: 0.2, topK: 20 }, plain: { topP: 0.9, presencePenalty: 0 } },
  },
} satisfies ModelConnection;
async function until(check: () => boolean) {
  const deadline = Date.now() + 10000;
  while (!check()) {
    if (Date.now() > deadline) throw new Error("Fixture timed out");
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

test("configuration saves every provider, compatible options and private credentials while preserving unrelated settings", async (context) => {
  const { paths, configuration, env } = await setup(context);
  await fs.writeFile(
    paths.config,
    JSON.stringify({
      limits: { question: { steps: 9 } },
      sync: "off",
      custom: "keep",
      providers: { openai: { contextWindow: 65536 } },
    }),
  );
  const initial = await configuration.read();
  assert.equal(initial.editor?.providers.length, 8);
  for (const provider of initial.editor?.providers ?? []) {
    const next =
      provider.id === "openai-compatible"
        ? connection
        : { ...provider.connection, model: provider.models[0]?.id ?? "fixture" };
    const result = await configuration.save(next);
    assert.equal(result.editor.connection.provider, provider.id);
    assert.equal(result.editor.connection.model, next.model);
    const known = provider.models[0];
    if (known?.reasoning[0]) {
      const reasoning = known.reasoning[0] as ModelConnection["reasoning"];
      assert.equal((await configuration.save({ ...next, reasoning })).editor.connection.reasoning, reasoning);
    }
  }
  await configuration.save(connection);
  for (const name of [
    "model",
    "tauric",
    "openai",
    "anthropic",
    "google",
    "deepseek",
    "openrouter",
  ] as const) {
    const result = await configuration.credential({ name, value: `fixture-secret-${name}` });
    assert.doesNotMatch(JSON.stringify(result), /fixture-secret-/);
    assert.equal(
      result.editor.providers.find(
        (provider) => provider.id === (name === "model" ? "openai-compatible" : name),
      )?.credentialConfigured,
      true,
    );
  }
  const saved = JSON.parse(await fs.readFile(paths.config, "utf8"));
  assert.equal(saved.custom, "keep");
  assert.equal(saved.limits.question.steps, 9);
  assert.equal(saved.providers.openai.contextWindow, 65536);
  assert.equal(saved.providers["openai-compatible"].sampling.plain.presencePenalty, 0);
  assert.equal(saved.providers["openai-compatible"].numCtx, 32768);
  const restarted = await DashboardConfiguration.open(paths, env);
  assert.equal(restarted.settings.model?.model, "fixture-a");
  assert.equal((await restarted.read()).editor.connection.server?.thinking, "none");
  await configuration.save({
    ...connection,
    server: { ...connection.server, baseURL: "http://127.0.0.1:12345/v1" },
  });
  assert.equal((await configuration.read()).credentials.model, false);
  assert.match(configuration.clean("old fixture-secret-model"), /redacted/);
});

test("invalid settings and failed writes preserve configuration, with environment overrides visible", async (context) => {
  const { paths, configuration } = await setup(context, {
    TRADINGAGENTS_MODEL: "openai-compatible/from-env",
    TRADINGAGENTS_BASE_URL: "http://127.0.0.1:11434",
  });
  await configuration.save(connection);
  const original = await fs.readFile(paths.config, "utf8");
  for (const input of [
    { ...connection, contextWindow: 1024 },
    { ...connection, server: undefined },
    { ...connection, provider: "unknown" },
    { ...connection, server: { ...connection.server, api: "openai", thinking: "ollama" } },
    { ...connection, server: { ...connection.server, baseURL: "file:///tmp/model" } },
    { ...connection, server: { ...connection.server, baseURL: "https://user:pass@example.test" } },
    { ...connection, server: { ...connection.server, sampling: { thinking: { topP: 0 }, plain: {} } } },
    { provider: "tauric", model: "tauric", reasoning: "high", contextWindow: null },
  ])
    await assert.rejects(async () => configuration.save(input));
  assert.equal(await fs.readFile(paths.config, "utf8"), original);
  const view = await configuration.read();
  assert.equal(view.model?.name, "from-env");
  assert.ok(view.editor.overrides.includes("TRADINGAGENTS_MODEL"));
  const failure = context.mock.method(fs, "open", async () => {
    throw new Error("Fixture write failure");
  });
  await assert.rejects(configuration.save({ ...connection, model: "failed" }));
  failure.mock.restore();
  assert.equal(await fs.readFile(paths.config, "utf8"), original);
  await fs.writeFile(paths.config, "invalid JSON");
  await assert.rejects(configuration.save(connection));
  assert.equal(await fs.readFile(paths.config, "utf8"), "invalid JSON");
});

test("concurrent connection and credential updates preserve both writes and URL query privacy", async (context) => {
  const { paths, configuration } = await setup(context);
  await configuration.save({
    ...connection,
    server: { ...connection.server, baseURL: "http://127.0.0.1:11434/v1?token=private-query" },
  });
  assert.doesNotMatch(JSON.stringify(await configuration.read()), /private-query/);
  await Promise.all([
    configuration.save(connection),
    configuration.credential({ name: "tauric", value: "first-secret" }),
  ]);
  assert.equal(
    JSON.parse(await fs.readFile(paths.config, "utf8")).providers["openai-compatible"].baseURL,
    "http://127.0.0.1:11434/v1?token=private-query",
  );
  assert.equal(configuration.settings.tauricKey, "first-secret");
  await configuration.credential({ name: "tauric", value: "second-secret" });
  assert.doesNotMatch(configuration.clean("first-secret second-secret"), /first-secret|second-secret/);
});

test("configuration HTTP validates writes and applies saved models to queued jobs without restarting", async (context) => {
  const { paths, configuration } = await setup(context);
  const bodies: Array<{ model: string; temperature?: number }> = [];
  let release = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const model = createServer(async (request, response) => {
    const chunks: Buffer[] = [];
    for await (const chunk of request) chunks.push(Buffer.from(chunk));
    bodies.push(JSON.parse(Buffer.concat(chunks).toString()));
    if (bodies.length === 1) await gate;
    response.writeHead(200, { "content-type": "text/event-stream" });
    response.end(
      `data: ${JSON.stringify({ choices: [{ delta: { content: "Fixture answer" }, finish_reason: "stop" }] })}\n\ndata: [DONE]\n\n`,
    );
  });
  await new Promise<void>((resolve) => model.listen(0, "127.0.0.1", resolve));
  context.after(() => new Promise<void>((resolve) => model.close(() => resolve())));
  const address = model.address();
  assert.ok(address && typeof address !== "string");
  await configuration.save({
    ...connection,
    server: { ...connection.server, api: "openai", baseURL: `http://127.0.0.1:${address.port}/v1` },
  });
  const jobs = await openResearchJobs(() => configuration.settings, paths, configuration.clean);
  const dashboard = await startDashboard(() => createDashboardService(configuration.settings), {
    port: 0,
    jobs,
    configuration,
    assets: { "/assets/app.js": { body: "fixture", contentType: "text/javascript" } },
  });
  context.after(async () => {
    release();
    await dashboard.close();
  });
  const put = (path: string, body: unknown, headers: Record<string, string> = {}) =>
    fetch(dashboard.url + path, {
      method: "PUT",
      headers: { "content-type": "application/json", ...headers },
      body: JSON.stringify(body),
    });
  const initial = z
    .object({ editor: z.object({ connection: z.looseObject({ model: z.string() }) }) })
    .parse(await (await fetch(`${dashboard.url}/api/config`)).json());
  assert.equal(initial.editor.connection.model, "fixture-a");
  assert.equal((await put("/api/config", connection, { origin: "https://example.test" })).status, 403);
  assert.equal((await put("/api/config", connection, { "content-type": "text/plain" })).status, 415);
  assert.equal((await put("/api/config?unexpected=1", connection)).status, 400);
  assert.equal((await put("/api/config", { ...connection, extra: 1 })).status, 400);
  assert.equal(
    (
      await fetch(`${dashboard.url}/api/config`, {
        method: "PUT",
        headers: { "content-type": "application/json" },
        body: "{",
      })
    ).status,
    400,
  );
  assert.equal((await put("/api/config", { padding: "x".repeat(17000) })).status, 413);
  assert.equal((await fetch(`${dashboard.url}/api/config`, { method: "DELETE" })).status, 405);
  const key = await put("/api/config/credentials", { name: "openai", value: "private-api-key" });
  assert.equal(key.status, 200);
  assert.doesNotMatch(await key.text(), /private-api-key/);
  const first = await jobs.create({ question: "Fixture first", idempotencyKey: randomUUID() });
  await until(() => bodies.length === 1);
  const second = await jobs.create({ question: "Fixture second", idempotencyKey: randomUUID() });
  const response = await put("/api/config", { ...initial.editor.connection, model: "fixture-b" });
  assert.equal(response.status, 200);
  release();
  await until(() => jobs.get(first.id).status === "completed" && jobs.get(second.id).status === "completed");
  assert.deepEqual(
    bodies.map((body) => body.model),
    ["fixture-a", "fixture-b"],
  );
  assert.equal(bodies[0]?.temperature, 0.2);
});

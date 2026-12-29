// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { loadCatalog } from "../dist/agents/catalog.js";
import { createEngine } from "../dist/engine/factory.js";
import { discoverMcpTools, readMcpServers } from "../dist/tools/mcp.js";
import { ToolRegistry } from "../dist/tools/registry.js";

let server;
let endpoint;
let directory;
let calls = 0;
let receivedHeader;

before(async () => {
  directory = await mkdtemp(join(tmpdir(), "tradingagents-mcp-"));
  server = createServer(async (req, res) => {
    if (req.method !== "POST") {
      res.writeHead(405).end();
      return;
    }
    receivedHeader = req.headers.authorization;
    let body = "";
    for await (const part of req) body += part;
    const message = JSON.parse(body);
    if (message.id === undefined) {
      res.writeHead(202).end();
      return;
    }
    let result;
    if (message.method === "initialize")
      result = {
        protocolVersion: message.params.protocolVersion,
        capabilities: { tools: {} },
        serverInfo: { name: "fixture", version: "1" },
      };
    else if (message.method === "tools/list")
      result = {
        tools: [
          {
            name: "lookup",
            description: "Find a filing",
            inputSchema: {
              type: "object",
              properties: { ticker: { type: "string" } },
              required: ["ticker"],
              additionalProperties: false,
            },
          },
          { name: "trade", description: "Not selected", inputSchema: { type: "object", properties: {} } },
        ],
      };
    else if (message.method === "tools/call") {
      calls++;
      result =
        message.params.arguments.ticker === "FAIL"
          ? { isError: true, content: [{ type: "text", text: "private upstream error" }] }
          : message.params.arguments.ticker === "DATED"
            ? { content: [], structuredContent: { as_of: "2026-01-03", value: "filing" } }
            : { content: [{ type: "text", text: `Filing ${message.params.arguments.ticker}` }] };
    } else {
      res.writeHead(400).end();
      return;
    }
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ jsonrpc: "2.0", id: message.id, result }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  endpoint = `http://127.0.0.1:${server.address().port}/mcp`;
});

after(async () => {
  await new Promise((resolve) => server.close(resolve));
  await rm(directory, { recursive: true, force: true });
});

test("MCP tools are opt-in, use environment headers, and reject invalid arguments", async () => {
  const path = join(directory, "config.json");
  await writeFile(
    path,
    JSON.stringify({
      mcpServers: { filings: { url: endpoint, headers: { Authorization: "MCP_AUTH" }, tools: ["lookup"] } },
    }),
  );
  const config = await readMcpServers(path, { MCP_AUTH: "Bearer test-secret" });
  assert.deepEqual(config.notices, []);
  const discovered = await discoverMcpTools(config.servers);
  assert.deepEqual(discovered.notices, []);
  assert.deepEqual(
    discovered.tools.map((tool) => tool.name),
    ["mcp_filings_lookup"],
  );
  assert.equal(receivedHeader, "Bearer test-secret");
  const registry = new ToolRegistry(discovered.tools);
  assert.deepEqual(registry.specs(["mcp_filings_lookup"])[0].inputSchema.required, ["ticker"]);
  const agents = join(directory, "agents");
  await mkdir(agents, { recursive: true });
  await writeFile(
    join(agents, "researcher.md"),
    "---\nname: researcher\nlabel: Researcher\ndescription: Searches the filing source\ntier: quick\ntools: [mcp_filings_*]\n---\nUse the filing tool.\n",
  );
  const catalog = await loadCatalog({ agents, skills: join(directory, "skills") }, ["mcp_filings_lookup"]);
  const engine = createEngine({
    model: {
      provider: "openai-compatible",
      baseURL: "http://localhost:1234",
      model: "test",
      thinking: "none",
      sampling: { thinking: {}, plain: {} },
    },
    version: "test",
    catalog,
    externalTools: discovered.tools,
  });
  assert.ok(engine.offered().agents.includes("researcher"));
  assert.deepEqual(engine.offered().mcpTools, ["mcp_filings_lookup"]);
  const allowed = new Set(["mcp_filings_lookup"]);
  const context = { signal: new AbortController().signal };
  const invalid = await registry.execute(
    { name: "mcp_filings_lookup", args: {}, callId: "bad" },
    allowed,
    context,
  );
  assert.equal(invalid.failure, "invalid_arguments");
  assert.equal(calls, 0);
  const answer = await registry.execute(
    { name: "mcp_filings_lookup", args: { ticker: "XYZ" }, callId: "good" },
    allowed,
    context,
  );
  assert.equal(answer.failure, undefined);
  assert.equal(answer.source, "filings");
  assert.match(answer.output, /Filing XYZ/);
  assert.equal(calls, 1);
  const failed = await registry.execute(
    { name: "mcp_filings_lookup", args: { ticker: "FAIL" }, callId: "fail" },
    allowed,
    context,
  );
  assert.equal(failed.failure, "refused");
  assert.doesNotMatch(failed.output, /private upstream error/);
  const dated = await registry.execute(
    { name: "mcp_filings_lookup", args: { ticker: "DATED" }, callId: "date" },
    allowed,
    context,
  );
  assert.equal(dated.asOf, "2026-01-03");
});

test("missing credentials and URLs with embedded credentials disable a server", async () => {
  const path = join(directory, "invalid.json");
  await writeFile(
    path,
    JSON.stringify({
      mcpServers: {
        missing: { url: endpoint, headers: { Authorization: "MISSING" }, tools: ["lookup"] },
        bad: { url: "https://user:secret@example.com/mcp", tools: ["lookup"] },
      },
    }),
  );
  const config = await readMcpServers(path, {});
  assert.equal(config.servers.length, 0);
  assert.equal(config.notices.length, 2);
  assert.doesNotMatch(JSON.stringify(config.notices), /secret/);
});

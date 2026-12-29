// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/** Opt-in MCP data tools. Only tools explicitly named in the configuration are offered. */
import { readFile } from "node:fs/promises";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { Ajv } from "ajv";
import { z } from "zod";
import { type Tool, ToolRefusalError } from "./tool.js";

type Server = { name: string; url: URL; headers: Record<string, string>; tools: string[] };
const TIMEOUT = 15_000;
const config = z.record(
  z.string().regex(/^[a-z][a-z0-9_]{0,23}$/),
  z
    .object({
      url: z.string().url(),
      headers: z.record(z.string(), z.string().regex(/^[A-Za-z_][A-Za-z0-9_]*$/)).optional(),
      tools: z.array(z.string().min(1)).min(1),
    })
    .strict(),
);

/** Parse settings without ever reporting an endpoint, header value, or credential. */
export async function readMcpServers(
  path: string,
  env: NodeJS.ProcessEnv,
): Promise<{ servers: Server[]; notices: string[] }> {
  let data: unknown;
  try {
    data = JSON.parse(await readFile(path, "utf8"));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return { servers: [], notices: [] };
    return { servers: [], notices: ["MCP settings could not be read."] };
  }
  if (!data || typeof data !== "object" || Array.isArray(data) || !("mcpServers" in data))
    return { servers: [], notices: [] };
  const parsed = config.safeParse(data.mcpServers);
  if (!parsed.success)
    return { servers: [], notices: ["Invalid mcpServers configuration; MCP tools are disabled."] };
  const servers: Server[] = [];
  const notices: string[] = [];
  for (const [name, entry] of Object.entries(parsed.data)) {
    const url = new URL(entry.url);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.hash ||
      url.search
    ) {
      notices.push(`MCP server ${name} has an invalid URL.`);
      continue;
    }
    if (
      entry.headers &&
      url.protocol !== "https:" &&
      !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)
    ) {
      notices.push(`MCP server ${name} requires HTTPS when headers are configured.`);
      continue;
    }
    const headers: Record<string, string> = Object.create(null);
    let valid = true;
    for (const [header, variable] of Object.entries(entry.headers ?? {})) {
      const value = env[variable];
      if (!value || /[\r\n]/.test(value)) {
        valid = false;
        break;
      }
      try {
        new Headers({ [header]: value });
      } catch {
        valid = false;
        break;
      }
      headers[header] = value;
    }
    if (!valid) {
      notices.push(`MCP server ${name} has an invalid or missing header environment variable.`);
      continue;
    }
    servers.push({ name, url, headers, tools: entry.tools });
  }
  return { servers, notices };
}

async function connect(server: Server, signal: AbortSignal): Promise<Client> {
  const client = new Client({ name: "tradingagents", version: "1.0.4" });
  try {
    await client.connect(
      new StreamableHTTPClientTransport(server.url, {
        requestInit: { headers: server.headers, redirect: "error" },
      }),
      { signal },
    );
    return client;
  } catch {
    await client.close().catch(() => {});
    throw new Error(`MCP server ${server.name} could not be connected.`);
  }
}

/** Connect only to configured servers and publish their explicitly selected tools. */
export async function discoverMcpTools(servers: Server[]): Promise<{ tools: Tool[]; notices: string[] }> {
  const tools: Tool[] = [];
  const notices: string[] = [];
  const names = new Set<string>();
  for (const server of servers) {
    let client: Client | undefined;
    try {
      const signal = AbortSignal.timeout(TIMEOUT);
      client = await connect(server, signal);
      const seen = new Set<string>();
      let cursor: string | undefined;
      const cursors = new Set<string>();
      do {
        const page = await client.listTools(cursor ? { cursor } : {}, { signal });
        for (const item of page.tools) {
          if (!server.tools.includes(item.name)) continue;
          seen.add(item.name);
          const name = `mcp_${server.name}_${item.name.replace(/[^a-zA-Z0-9_]/g, "_")}`.toLowerCase();
          if (name.length > 64 || names.has(name)) {
            notices.push(`MCP tool name collision or length limit on ${server.name}.`);
            continue;
          }
          try {
            const validate = new Ajv({ strict: false, allErrors: true }).compile(item.inputSchema);
            const input = z.record(z.string(), z.unknown()).superRefine((value, context) => {
              if (!validate(value))
                context.addIssue({ code: "custom", message: "Arguments do not match the MCP tool schema." });
            });
            names.add(name);
            tools.push({
              kind: "data",
              name,
              description: item.description ?? `Call ${item.name} on ${server.name}.`,
              input,
              jsonInputSchema: item.inputSchema,
              output: z.object({ result: z.unknown() }),
              parallelSafe: false,
              async run(args, context) {
                const callSignal = AbortSignal.any([context.signal, AbortSignal.timeout(TIMEOUT)]);
                const connection = await connect(server, callSignal);
                try {
                  const result = await connection.callTool(
                    { name: item.name, arguments: args as Record<string, unknown> },
                    undefined,
                    { signal: callSignal },
                  );
                  if (result.isError) throw new ToolRefusalError(`MCP tool ${name} returned an error.`);
                  const structured = result.structuredContent;
                  const asOf =
                    typeof structured === "object" && structured !== null && "as_of" in structured
                      ? structured.as_of
                      : undefined;
                  return {
                    payload: { result: result.structuredContent ?? result.content },
                    provenance: {
                      source: server.name,
                      ...(typeof asOf === "string" && /^\d{4}-\d{2}-\d{2}$/.test(asOf)
                        ? { as_of: asOf }
                        : {}),
                    },
                  };
                } catch (error) {
                  if (error instanceof ToolRefusalError) throw error;
                  throw new ToolRefusalError(`MCP tool ${name} could not be called.`);
                } finally {
                  await connection.close().catch(() => {});
                }
              },
            });
          } catch {
            notices.push(`MCP tool ${name} has an unsupported input schema.`);
          }
        }
        cursor = page.nextCursor;
        if (cursor && cursors.has(cursor)) throw new Error("Repeated cursor");
        if (cursor) cursors.add(cursor);
        if (cursors.size > 100) throw new Error("Too many MCP tool pages");
      } while (cursor);
      for (const wanted of server.tools)
        if (!seen.has(wanted)) notices.push(`A selected MCP tool was not found on ${server.name}.`);
    } catch {
      notices.push(`MCP server ${server.name} could not be loaded.`);
    } finally {
      await client?.close().catch(() => {});
    }
  }
  return { tools, notices };
}

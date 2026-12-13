// SPDX-License-Identifier: Apache-2.0

import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";

export type ExchangeTool = (
  endpoint: string,
  name: string,
  args: Record<string, string | number>,
  signal?: AbortSignal,
) => Promise<unknown>;

export function exchangeTool(fetchImpl: typeof fetch = fetch): ExchangeTool {
  return async (endpoint, name, args, signal) => {
    const timeout = AbortSignal.timeout(8_000);
    const deadline = signal ? AbortSignal.any([signal, timeout]) : timeout;
    const transport = new StreamableHTTPClientTransport(new URL(endpoint), {
      fetch: (input, init) =>
        fetchImpl(input, {
          ...init,
          signal: init?.signal ? AbortSignal.any([deadline, init.signal]) : deadline,
        }),
    });
    const client = new Client({ name: "TradingAgents", version: "1" });
    try {
      await client.connect(transport, { signal: deadline });
      const result = await client.callTool({ name, arguments: args }, undefined, { signal: deadline });
      if (result.isError) throw new Error("Exchange MCP tool reported an error");
      if (result.structuredContent !== undefined) return result.structuredContent;
      const text = Array.isArray(result.content)
        ? result.content.find((item) => item.type === "text")
        : undefined;
      if (text?.type !== "text") throw new Error("Exchange MCP tool returned no data");
      return JSON.parse(text.text) as unknown;
    } finally {
      try {
        if (transport.sessionId && !deadline.aborted)
          await transport.terminateSession().catch(() => undefined);
      } finally {
        await client.close();
      }
    }
  };
}

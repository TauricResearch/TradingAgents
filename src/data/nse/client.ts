// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * A thin MCP client for the NSE data servers: one connection per server, opened on first use and
 * kept, and one call that returns a tool's JSON payload. The protocol work (session ids, the
 * event-stream framing, version negotiation) is the official SDK's; this file only maps a failure
 * to the kind the router reacts to, so an NSE server that is down or refuses its token sends the
 * call on to the next source instead of ending it.
 */

import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import { DataError } from "../errors.js";

/** One MCP server: where it is, and the bearer token it is sent, when it takes one. */
export type McpServer = { url: string; token?: string | undefined };

/** What a tool call returns: the first text content parsed as JSON, as both NSE servers answer. */
type ToolResult = {
  content?: { type?: string; text?: string }[];
  isError?: boolean;
  structuredContent?: unknown;
};

const CLIENT = { name: "tradingagents", version: "1.0.4" };

export class McpToolClient {
  #client: Client | undefined;
  #opening: Promise<Client> | undefined;

  /** `source` names this server in an error, as people read it ("NSE live market"). */
  constructor(
    private readonly server: McpServer,
    private readonly source: string,
  ) {}

  /** The connection, opened once; a second caller waits for the first rather than opening another. */
  async #connected(): Promise<Client> {
    if (this.#client) return this.#client;
    this.#opening ??= this.#open();
    try {
      return await this.#opening;
    } catch (error) {
      // A failed attempt is not kept: the next call may find the server up.
      this.#opening = undefined;
      throw error;
    }
  }

  async #open(): Promise<Client> {
    const transport = new StreamableHTTPClientTransport(new URL(this.server.url), {
      ...(this.server.token
        ? { requestInit: { headers: { Authorization: `Bearer ${this.server.token}` } } }
        : {}),
    });
    const client = new Client(CLIENT, { capabilities: {} });
    try {
      await client.connect(transport);
    } catch (error) {
      throw this.#asDataError(error, "could not be reached");
    }
    this.#client = client;
    return client;
  }

  /**
   * One tool call's payload. `signal` ends the request; a tool the server does not have, or an
   * answer that is not this server's own JSON, is said as the kind that sends the call onward.
   */
  async call<T>(tool: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<T> {
    const client = await this.#connected();
    let answer: ToolResult;
    try {
      answer = (await client.callTool(
        { name: tool, arguments: args },
        undefined,
        signal ? { signal } : {},
      )) as ToolResult;
    } catch (error) {
      throw this.#asDataError(error, `could not answer ${tool}`);
    }
    const text = answer.content?.find((part) => part.type === "text")?.text;
    if (answer.isError)
      throw new DataError("no_data", `${this.source}: ${text ?? `${tool} failed`}`, {
        source: this.source,
      });
    if (text === undefined)
      throw new DataError("unavailable", `${this.source} returned no content for ${tool}`, {
        source: this.source,
      });
    try {
      return JSON.parse(text) as T;
    } catch {
      throw new DataError("unavailable", `${this.source} returned unreadable JSON for ${tool}`, {
        source: this.source,
      });
    }
  }

  /** Closes the connection; a later call opens a new one. */
  async close(): Promise<void> {
    const client = this.#client;
    this.#client = undefined;
    this.#opening = undefined;
    await client?.close().catch(() => {});
  }

  /**
   * A transport or protocol failure as the kind the router reacts to: a refused token is the
   * credential's (the next source is asked), a timeout or a dead endpoint the server's.
   */
  #asDataError(error: unknown, what: string): DataError {
    if (error instanceof DataError) return error;
    const text = error instanceof Error ? error.message : String(error);
    const status = /\b(4\d\d|5\d\d)\b/.exec(text)?.[1];
    const code = status ? Number(status) : undefined;
    if (code === 401 || code === 403)
      return new DataError("rejected", `${this.source} refused the token`, {
        source: this.source,
        ...(code ? { status: code } : {}),
      });
    if (code === 429)
      return new DataError("rate_limited", `${this.source} is limiting requests`, {
        source: this.source,
        status: code,
      });
    return new DataError("unavailable", `${this.source} ${what} (${text})`, {
      source: this.source,
      ...(code ? { status: code } : {}),
    });
  }
}

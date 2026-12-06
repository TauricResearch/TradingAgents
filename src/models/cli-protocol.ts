// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * Prompt serialization and incremental `<ta_tool_call>` parsing for local CLI providers.
 *
 * The wrapped CLI runs with all of its own built-in tools disabled and communicates TradingAgents tool
 * invocations as structured `<ta_tool_call>` blocks in assistant text.
 */
import { randomUUID } from "node:crypto";
import type { JsonValue, Message, ModelRequest } from "../contracts/index.js";

const OPEN_PREFIX = "<ta_tool_call";
const OPEN_TAG_RE = /^<ta_tool_call(?:\s[^>]*)?>$/;
const CLOSE_TAG = "</ta_tool_call>";
const STRUCTURAL_CLOSE_TAG_RE =
  /<\/(ta_tool_result|turn|conversation|system_instructions|tool_protocol|available_tools|output_format)>/gi;

function escapeStructuralTags(text: string): string {
  return text.replace(STRUCTURAL_CLOSE_TAG_RE, "<\\/$1>");
}

export type ParsedCliChunk =
  | { type: "text"; text: string }
  | { type: "tool-call"; callId: string; name: string; args: JsonValue };

/** Format a TradingAgents `ModelRequest` into a single prompt for a headless CLI turn. */
export function buildCliPrompt(request: ModelRequest): { prompt: string; hasTools: boolean } {
  const hasTools = request.tools.length > 0 && request.toolChoice !== "none";
  const sections: string[] = [];

  sections.push(`<system_instructions>\n${request.system}\n</system_instructions>`);

  if (hasTools) {
    const toolsJson = JSON.stringify(
      request.tools.map((tool) => ({
        name: tool.name,
        description: tool.description,
        inputSchema: tool.inputSchema,
      })),
    );
    sections.push(
      [
        "<tool_protocol>",
        "IMPORTANT: Do NOT call any host, IDE, shell, filesystem, browser, search, or MCP tools of your own runtime. They are disabled.",
        "To invoke a TradingAgents tool, output one or more blocks in this exact format:",
        "<ta_tool_call>",
        '{"name": "<tool_name>", "arguments": { ... }}',
        "</ta_tool_call>",
        "You may emit multiple <ta_tool_call> blocks in one response to call tools in parallel.",
        "After emitting your <ta_tool_call> block(s), STOP immediately and wait for <ta_tool_result> turns. Never fabricate tool results.",
        "When you are ready to give your final answer without calling any tool, reply normally with no <ta_tool_call> tags.",
        `</tool_protocol>`,
        `<available_tools>\n${toolsJson}\n</available_tools>`,
      ].join("\n"),
    );
  } else if (request.responseFormat) {
    sections.push(
      [
        "<output_format>",
        "Reply with ONLY valid JSON matching this JSON Schema (no markdown fences, no extra commentary):",
        JSON.stringify(request.responseFormat.schema),
        "</output_format>",
      ].join("\n"),
    );
  }

  sections.push(`<conversation>\n${formatMessages(request.messages)}\n</conversation>`);
  sections.push("Continue as the assistant for the next step.");

  return { prompt: sections.join("\n\n"), hasTools };
}

function formatMessages(messages: readonly Message[]): string {
  return messages
    .map((message) => {
      switch (message.role) {
        case "user":
          return `<turn role="user">\n${escapeStructuralTags(message.text)}\n</turn>`;
        case "assistant": {
          const body = message.parts
            .flatMap((part) => {
              if (part.type === "text") return part.text ? [part.text] : [];
              if (part.type === "tool-call") {
                return [
                  `<ta_tool_call id="${part.callId}">\n${JSON.stringify({ name: part.name, arguments: part.args })}\n</ta_tool_call>`,
                ];
              }
              return [];
            })
            .join("\n");
          return `<turn role="assistant">\n${body}\n</turn>`;
        }
        case "tool": {
          const body = message.results
            .map(
              (result) =>
                `<ta_tool_result call_id="${result.callId}" name="${result.name}" status="${result.isError ? "error" : "ok"}">\n${escapeStructuralTags(result.output)}\n</ta_tool_result>`,
            )
            .join("\n");
          return `<turn role="tool">\n${body}\n</turn>`;
        }
        default:
          return message satisfies never;
      }
    })
    .join("\n\n");
}

/**
 * Incremental parser for `<ta_tool_call>` blocks inside streamed assistant text.
 * Holds back only the shortest trailing prefix that could start `<ta_tool_call` so partial tags are
 * never leaked to callers while normal text streams with minimal buffering.
 */
export class CliToolCallParser {
  private buffer = "";
  private inCall = false;
  private rawOpenTag = "<ta_tool_call>";
  private count = 0;
  private readonly nextId: () => string;

  constructor(
    private readonly validTools: ReadonlySet<string>,
    nextId?: () => string,
  ) {
    let seq = 0;
    this.nextId = nextId ?? (() => `cli_${++seq}_${randomUUID().slice(0, 8)}`);
  }

  get toolCallCount(): number {
    return this.count;
  }

  push(delta: string): ParsedCliChunk[] {
    if (!delta) return [];
    this.buffer += delta;
    const out: ParsedCliChunk[] = [];

    while (this.buffer.length > 0) {
      if (!this.inCall) {
        const idx = this.buffer.indexOf(OPEN_PREFIX);
        if (idx === -1) {
          const hold = partialPrefixLength(this.buffer, OPEN_PREFIX);
          const emitLen = this.buffer.length - hold;
          if (emitLen > 0) {
            out.push({ type: "text", text: this.buffer.slice(0, emitLen) });
            this.buffer = this.buffer.slice(emitLen);
          }
          break;
        }
        if (idx > 0) {
          out.push({ type: "text", text: this.buffer.slice(0, idx) });
          this.buffer = this.buffer.slice(idx);
        }
        // `this.buffer` now starts with `<ta_tool_call`.
        if (this.buffer.length > OPEN_PREFIX.length) {
          const nextChar = this.buffer[OPEN_PREFIX.length];
          if (nextChar !== ">" && !/\s/.test(nextChar ?? "")) {
            out.push({ type: "text", text: OPEN_PREFIX });
            this.buffer = this.buffer.slice(OPEN_PREFIX.length);
            continue;
          }
        }
        const gt = this.buffer.indexOf(">");
        if (gt === -1) {
          if (this.buffer.length > 256) {
            out.push({ type: "text", text: OPEN_PREFIX });
            this.buffer = this.buffer.slice(OPEN_PREFIX.length);
            continue;
          }
          break;
        }
        const openTag = this.buffer.slice(0, gt + 1);
        if (OPEN_TAG_RE.test(openTag)) {
          this.inCall = true;
          this.rawOpenTag = openTag;
          this.buffer = this.buffer.slice(gt + 1);
        } else {
          out.push({ type: "text", text: OPEN_PREFIX });
          this.buffer = this.buffer.slice(OPEN_PREFIX.length);
        }
      } else {
        const closeIdx = this.buffer.indexOf(CLOSE_TAG);
        if (closeIdx === -1) break;
        const body = this.buffer.slice(0, closeIdx);
        this.buffer = this.buffer.slice(closeIdx + CLOSE_TAG.length);
        this.inCall = false;
        const parsed = this.parseCallBody(body);
        if (parsed) {
          this.count++;
          out.push(parsed);
        } else {
          out.push({ type: "text", text: `${this.rawOpenTag}${body}${CLOSE_TAG}` });
        }
      }
    }

    return out;
  }

  flush(): ParsedCliChunk[] {
    if (!this.buffer && !this.inCall) return [];
    const text = this.inCall ? `${this.rawOpenTag}${this.buffer}` : this.buffer;
    this.buffer = "";
    this.inCall = false;
    return text ? [{ type: "text", text }] : [];
  }

  private parseCallBody(body: string): ParsedCliChunk | undefined {
    let text = body.trim();
    const fence = /^```(?:json)?\s*([\s\S]*?)\s*```$/i.exec(text);
    if (fence?.[1] !== undefined) text = fence[1].trim();
    if (!text) return undefined;
    let parsed: unknown;
    try {
      parsed = JSON.parse(text);
    } catch {
      return undefined;
    }
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return undefined;
    const record = parsed as Record<string, unknown>;
    if (typeof record.name !== "string" || !this.validTools.has(record.name)) return undefined;
    const rawArgs = "arguments" in record ? record.arguments : "args" in record ? record.args : {};
    if (
      rawArgs !== undefined &&
      (typeof rawArgs !== "object" || rawArgs === null || Array.isArray(rawArgs))
    ) {
      return undefined;
    }
    const args = (rawArgs === undefined ? {} : rawArgs) as JsonValue;
    return { type: "tool-call", callId: this.nextId(), name: record.name, args };
  }
}

function partialPrefixLength(text: string, prefix: string): number {
  const max = Math.min(text.length, prefix.length - 1);
  for (let len = max; len >= 1; len--) {
    if (prefix.startsWith(text.slice(-len))) return len;
  }
  return 0;
}

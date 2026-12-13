// SPDX-License-Identifier: Apache-2.0
import { randomUUID } from "node:crypto";
import { Ajv2020 } from "ajv/dist/2020.js";
import { z } from "zod";
import type { JsonValue, ToolCall, ToolSpec } from "../contracts/index.js";

const callBody = z.object({ name: z.string().min(1), arguments: z.unknown() }).strict();
const callShape = z.union([
  callBody,
  z
    .object({ id: z.string().optional(), type: z.literal("function").optional(), function: callBody })
    .strict(),
]);
const responseShape = z.union([
  callShape.transform((call) => [call]),
  z.array(callShape).min(1),
  z
    .object({ tool_calls: z.array(callShape).min(1) })
    .strict()
    .transform((value) => value.tool_calls),
]);

/** Only a complete call response qualifies. Prose surrounding JSON leaves the response as text. */
export function textToolCalls(text: string, tools: readonly ToolSpec[]): ToolCall[] {
  const trimmed = text.trim();
  const fenced = /^```(?:json)?\s*\r?\n([\s\S]*?)\r?\n```$/i.exec(trimmed);
  const json = fenced?.[1] ?? trimmed;
  try {
    const parsed = responseShape.safeParse(JSON.parse(json));
    if (!parsed.success) return [];
    const ajv = new Ajv2020({ strict: false, validateFormats: false });
    return parsed.data.map((entry) => {
      const call = "function" in entry ? entry.function : entry;
      const tool = tools.find((candidate) => candidate.name === call.name);
      const args: unknown = typeof call.arguments === "string" ? JSON.parse(call.arguments) : call.arguments;
      if (!tool || !args || typeof args !== "object" || Array.isArray(args)) {
        throw new Error("Unrecognized tool call");
      }
      if (!ajv.validate(tool.inputSchema, args)) throw new Error("Invalid tool arguments");
      return { callId: randomUUID(), name: call.name, args: args as JsonValue };
    });
  } catch {
    // A mixed or invalid batch is left whole as text, so none of it executes partially.
    return [];
  }
}

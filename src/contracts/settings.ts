import { z } from "zod";
import { PROVIDER_IDS, REASONING_LEVELS } from "./model.js";

export const samplingSettings = z
  .object({
    temperature: z.number().min(0).max(2).optional(),
    topP: z.number().gt(0).max(1).optional(),
    topK: z.number().int().positive().optional(),
    presencePenalty: z.number().min(-2).max(2).optional(),
  })
  .strict();

const context = z.number().int().min(4096).max(Number.MAX_SAFE_INTEGER).nullable();
export const modelConnection = z
  .object({
    provider: z.enum(PROVIDER_IDS),
    model: z
      .string()
      .trim()
      .min(1)
      .max(200)
      .refine((value) => !/[\r\n\0]/.test(value)),
    contextWindow: context,
    reasoning: z.enum(["provider-default", ...REASONING_LEVELS]),
    server: z
      .object({
        baseURL: z.string().trim().min(1).max(2048),
        api: z.enum(["auto", "openai", "ollama"]),
        thinking: z.enum(["none", "chat-template", "ollama"]),
        numCtx: context,
        sampling: z.object({ thinking: samplingSettings, plain: samplingSettings }).strict(),
      })
      .strict()
      .optional(),
  })
  .strict()
  .superRefine((value, ctx) => {
    if (value.provider === "openai-compatible" && value.reasoning !== "provider-default")
      ctx.addIssue({
        code: "custom",
        path: ["reasoning"],
        message: "Use the server thinking mode for OpenAI-compatible connections",
      });
    if ((value.provider === "openai-compatible") !== Boolean(value.server))
      ctx.addIssue({
        code: "custom",
        path: ["server"],
        message: "Server options are required only for OpenAI-compatible connections",
      });
  });
export type ModelConnection = z.output<typeof modelConnection>;
export type ModelSettingsView = {
  connection: ModelConnection;
  providers: Array<{
    id: (typeof PROVIDER_IDS)[number];
    credentialConfigured: boolean;
    connection: ModelConnection;
    models: Array<{ id: string; name: string; context?: number; reasoning: string[] }>;
  }>;
  overrides: string[];
  problems: string[];
};

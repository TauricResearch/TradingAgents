// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * Models served through an OpenAI-compatible chat completions endpoint: vLLM, Ollama, LM Studio
 * and the hosted services that speak the same API. The endpoint comes from configuration.
 */

import { createOpenAICompatible } from "@ai-sdk/openai-compatible";
import { endpointOf, type ModelClient } from "../contracts/index.js";
import { REQUEST_MS } from "../contracts/limits.js";
import { AiSdkModelClient } from "./ai-sdk.js";
import { type CompatibleApi, ollamaChatFetch, ollamaContext, ollamaURL } from "./ollama.js";

/** The key a server's raw request options are sent under (the SDK reads it up to its first dot). */
const NAME = "model";

type OpenAICompatibleConfig = {
  baseURL: string;
  model: string;
  api?: CompatibleApi;
  contextWindow?: number;
  apiKey?: string;
  /**
   * How the server switches a model's thinking on and off. "chat-template" sends vLLM's
   * chat_template_kwargs.enable_thinking (Qwen and similar templates).
   */
  thinkingSwitch?: "chat-template" | "ollama" | "none";
  numCtx?: number;
  fetch?: typeof globalThis.fetch;
  /** How long a request may send nothing before it is ended as stalled. */
  stallMs?: number;
};

/** Who a server's replay data may be sent back to: its endpoint and model. */
export function compatibleReplayKey(server: { baseURL: string; model: string }): string {
  return `openai-compatible ${endpointOf(server.baseURL)} ${server.model}`;
}

export function openAICompatibleClient(config: OpenAICompatibleConfig): ModelClient {
  const ollama = ollamaURL(config.baseURL, config.api);
  const provider = createOpenAICompatible({
    name: NAME,
    baseURL: config.baseURL,
    includeUsage: true,
    ...(ollama ? { supportsStructuredOutputs: true } : {}),
    ...(config.apiKey ? { apiKey: config.apiKey } : {}),
    ...(ollama
      ? { fetch: ollamaChatFetch(ollama, ollamaContext(config), config.fetch ?? fetch) }
      : config.fetch
        ? { fetch: config.fetch }
        : {}),
  });
  return new AiSdkModelClient(
    provider.chatModel(config.model),
    config.model,
    (request) => {
      const { topK, thinking, ...sampling } = request.sampling ?? {};
      const raw: Record<string, number | boolean | { enable_thinking: boolean } | { num_ctx: number }> = {};
      if (config.numCtx !== undefined) {
        raw.num_ctx = config.numCtx;
        raw.options = { num_ctx: config.numCtx };
      }
      if (topK !== undefined) raw.top_k = topK; // the SDK maps no top_k for this provider
      if (thinking !== undefined && config.thinkingSwitch === "chat-template") {
        raw.chat_template_kwargs = { enable_thinking: thinking };
      }
      if (
        ollama &&
        config.thinkingSwitch !== "none" &&
        config.thinkingSwitch !== undefined &&
        thinking !== undefined
      )
        raw.think = thinking;
      return Object.keys(raw).length ? { sampling, providerOptions: { [NAME]: raw } } : { sampling };
    },
    config.stallMs,
    { replayKey: compatibleReplayKey(config), textToolCalls: true },
  );
}

/**
 * Ollama's enforced request allocation, or the context window the compatible server reports for
 * `model` (vLLM's max_model_len). An unavailable probe leaves the window unknown.
 */
export async function serverContextWindow(
  config: Pick<
    OpenAICompatibleConfig,
    "baseURL" | "model" | "apiKey" | "fetch" | "api" | "numCtx" | "contextWindow"
  >,
): Promise<number | undefined> {
  if (ollamaURL(config.baseURL, config.api)) return ollamaContext(config);
  try {
    const response = await (config.fetch ?? fetch)(`${config.baseURL.replace(/\/$/, "")}/models`, {
      headers: config.apiKey ? { Authorization: `Bearer ${config.apiKey}` } : {},
      signal: AbortSignal.timeout(REQUEST_MS.modelProbe),
    });
    if (!response.ok) return undefined;
    const body = (await response.json()) as { data?: { id?: unknown; max_model_len?: unknown }[] };
    const entry = body.data?.find((item) => item.id === config.model);
    const window = entry?.max_model_len;
    return typeof window === "number" && Number.isInteger(window) && window > 0 ? window : undefined;
  } catch {
    return undefined;
  }
}

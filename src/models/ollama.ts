// SPDX-License-Identifier: Apache-2.0
import { randomUUID } from "node:crypto";
import { MODEL } from "../contracts/limits.js";

export type CompatibleApi = "openai" | "ollama";

/** Local Ollama uses its native API. Remote/custom-port servers can select it explicitly. */
export function ollamaURL(baseURL: string, api?: CompatibleApi): string | undefined {
  const url = new URL(baseURL);
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (api !== "ollama" && (api === "openai" || !local || url.port !== "11434")) return undefined;
  url.pathname = url.pathname.replace(/\/(?:v1|api)\/?$/, "").replace(/\/$/, "");
  return url.toString().replace(/\/$/, "");
}

/** The allocation sent to every native request, also used by the engine's request budget. */
export function ollamaContext(config: { numCtx?: number; contextWindow?: number }): number {
  return config.numCtx ?? config.contextWindow ?? MODEL.fallbackContextWindow;
}

type FunctionCall = { id?: string; function: { name: string; arguments: string | object } };
type ChatMessage = {
  role: string;
  content?: string | null;
  reasoning_content?: string;
  tool_call_id?: string;
  tool_calls?: FunctionCall[];
};
type ChatRequest = {
  model: string;
  messages: ChatMessage[];
  tools?: unknown[];
  tool_choice?: string;
  max_tokens?: number;
  max_completion_tokens?: number;
  temperature?: number;
  top_p?: number;
  top_k?: number;
  presence_penalty?: number;
  think?: boolean;
  response_format?: { type: string; json_schema?: { schema: object } };
};
type ChatFrame = {
  error?: string;
  message?: { content?: string; thinking?: string; tool_calls?: FunctionCall[] };
  done?: boolean;
  done_reason?: string;
  prompt_eval_count?: number;
  eval_count?: number;
};

/** Adapt native Ollama chat streams to the existing SDK client, preserving its error and stall policy. */
export function ollamaChatFetch(baseURL: string, context: number, fetchImpl: typeof fetch): typeof fetch {
  const endpoint = new URL(baseURL);
  endpoint.pathname = `${endpoint.pathname.replace(/\/$/, "")}/api/chat`;
  endpoint.hash = "";
  return async (_input, init) => {
    const request = JSON.parse(String(init?.body)) as ChatRequest;
    const names = new Map(
      request.messages.flatMap((message) =>
        (message.tool_calls ?? []).map((call) => [call.id, call.function.name] as const),
      ),
    );
    const messages = request.messages.map((message) => ({
      role: message.role,
      content: message.content ?? "",
      ...(message.reasoning_content ? { thinking: message.reasoning_content } : {}),
      ...(message.tool_call_id ? { tool_name: names.get(message.tool_call_id) } : {}),
      ...(message.tool_calls
        ? {
            tool_calls: message.tool_calls.map((call) => ({
              function: {
                name: call.function.name,
                arguments:
                  typeof call.function.arguments === "string"
                    ? JSON.parse(call.function.arguments)
                    : call.function.arguments,
              },
            })),
          }
        : {}),
    }));
    const response = await fetchImpl(endpoint.toString(), {
      ...init,
      body: JSON.stringify({
        model: request.model,
        messages,
        stream: true,
        think: request.think ?? false,
        ...(request.tool_choice !== "none" && request.tools?.length ? { tools: request.tools } : {}),
        ...(request.response_format
          ? {
              format: request.response_format.json_schema?.schema ?? "json",
            }
          : {}),
        options: {
          num_ctx: context,
          num_predict: request.max_completion_tokens ?? request.max_tokens,
          temperature: request.temperature,
          top_p: request.top_p,
          top_k: request.top_k,
          presence_penalty: request.presence_penalty,
        },
      }),
    });
    if (!response.ok) {
      const text = await response.text();
      let message = text;
      try {
        message = (JSON.parse(text) as { error?: string }).error ?? text;
      } catch {
        /* plain HTTP error */
      }
      return Response.json({ error: { message } }, { status: response.status });
    }
    if (!response.body) return response;
    let pending = "";
    let calls = 0;
    const id = randomUUID();
    const frame = (line: string, controller: TransformStreamDefaultController<string>) => {
      if (!line.trim()) return;
      const value = JSON.parse(line) as ChatFrame;
      if (value.error) {
        controller.enqueue(`data: ${JSON.stringify({ error: { message: value.error } })}\n\n`);
        return;
      }
      const toolCalls = value.message?.tool_calls?.map((call) => ({
        index: calls++,
        id: call.id ?? randomUUID(),
        type: "function",
        function: {
          name: call.function.name,
          arguments:
            typeof call.function.arguments === "string"
              ? call.function.arguments
              : JSON.stringify(call.function.arguments),
        },
      }));
      controller.enqueue(
        `data: ${JSON.stringify({
          id,
          object: "chat.completion.chunk",
          created: 0,
          model: request.model,
          choices: [
            {
              index: 0,
              delta: {
                content: value.message?.content ?? "",
                ...(value.message?.thinking ? { reasoning_content: value.message.thinking } : {}),
                ...(toolCalls?.length ? { tool_calls: toolCalls } : {}),
              },
              finish_reason: value.done
                ? value.done_reason === "length"
                  ? "length"
                  : calls
                    ? "tool_calls"
                    : "stop"
                : null,
            },
          ],
          ...(value.done
            ? {
                usage: {
                  prompt_tokens: value.prompt_eval_count ?? 0,
                  completion_tokens: value.eval_count ?? 0,
                  total_tokens: (value.prompt_eval_count ?? 0) + (value.eval_count ?? 0),
                },
              }
            : {}),
        })}\n\n`,
      );
      if (value.done) controller.enqueue("data: [DONE]\n\n");
    };
    const body = response.body
      .pipeThrough(new TextDecoderStream())
      .pipeThrough(
        new TransformStream<string, string>({
          transform(chunk, controller) {
            pending += chunk;
            const lines = pending.split("\n");
            pending = lines.pop() ?? "";
            for (const line of lines) frame(line, controller);
          },
          flush(controller) {
            frame(pending, controller);
          },
        }),
      )
      .pipeThrough(new TextEncoderStream());
    return new Response(body, { headers: { "content-type": "text/event-stream" } });
  };
}

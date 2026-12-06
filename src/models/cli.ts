// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * ModelClient backed by a local subscription CLI (`claude`, `agy`, or `gemini`) invoked in
 * headless `stream-json` mode. Never reads or stores OAuth tokens itself; delegates auth and model
 * execution to the user's installed CLI binary.
 */
import { spawn } from "node:child_process";
import { tmpdir } from "node:os";
import {
  type CliProvider,
  errorText,
  type ModelChunk,
  type ModelClient,
  type ModelRequest,
  message,
  PROVIDER_LABELS,
  type ReasoningLevel,
  type Usage,
} from "../contracts/index.js";
import { CONTEXT, MODEL } from "../contracts/limits.js";
import { type CliFlavor, cliInstallHint, resolveCliCommand } from "./cli-detect.js";
import { buildCliPrompt, CliToolCallParser, type ParsedCliChunk } from "./cli-protocol.js";
import { stepReasoning } from "./hosted.js";

const STDERR_CAP = 16 * 1024;
const STRIPPED_ENV_VARS = [
  "TAURIC_API_KEY",
  "TRADINGAGENTS_MODEL_API_KEY",
  "OPENAI_API_KEY",
  "ANTHROPIC_API_KEY",
  "ANTHROPIC_AUTH_TOKEN",
  "ANTHROPIC_BASE_URL",
  "ANTHROPIC_FOUNDRY_API_KEY",
  "DEEPSEEK_API_KEY",
  "OPENROUTER_API_KEY",
  "GEMINI_API_KEY",
  "GOOGLE_API_KEY",
  "GOOGLE_GENERATIVE_AI_API_KEY",
  "CLAUDE_CODE_USE_BEDROCK",
  "CLAUDE_CODE_USE_VERTEX",
  "CLAUDE_CODE_USE_FOUNDRY",
  "CLAUDECODE",
  "CLAUDE_CODE_ENTRYPOINT",
] as const;
const AGY_STRICT_SETTINGS = JSON.stringify({
  toolPermission: "strict",
  permissions: {
    deny: [
      "read_file(*)",
      "write_file(*)",
      "command(*)",
      "read_url(*)",
      "execute_url(*)",
      "download_url(*)",
      "mcp(*)",
    ],
  },
});

export function cliReplayKey(provider: CliProvider, model: string): string {
  return `${provider} ${model}`;
}

export function cliClient({
  provider,
  model,
  command,
  reasoning,
  stallMs = MODEL.stallMs,
  env = process.env,
}: {
  provider: CliProvider;
  model: string;
  command?: string;
  reasoning?: ReasoningLevel;
  stallMs?: number;
  env?: NodeJS.ProcessEnv;
}): ModelClient {
  return {
    model,
    replayKey: cliReplayKey(provider, model),
    async *stream(request: ModelRequest, signal?: AbortSignal): AsyncIterable<ModelChunk> {
      const resolved = await resolveCliCommand(provider, command, env);
      if (!resolved) {
        yield {
          type: "error",
          error: {
            kind: "auth",
            message: message("session.cliMissing", {
              provider: PROVIDER_LABELS[provider],
              command: command ?? (provider === "claude-cli" ? "claude" : "agy/gemini"),
              install: cliInstallHint(provider),
            }),
            retryable: false,
          },
        };
        return;
      }

      if (signal?.aborted) {
        yield { type: "error", error: { kind: "aborted", message: "cancelled", retryable: false } };
        return;
      }

      const stepLevel = stepReasoning(
        { provider, model, ...(reasoning ? { reasoning } : {}) },
        request.sampling?.thinking,
      );
      const effort = mapCliEffort(resolved.flavor, model, stepLevel);
      const { prompt, hasTools } = buildCliPrompt(request);
      const invocation = buildInvocation(resolved.flavor, model, effort, prompt, request, hasTools, env);
      const validTools = new Set(hasTools ? request.tools.map((t) => t.name) : []);
      const parser = new CliToolCallParser(validTools);

      const queue: ModelChunk[] = [];
      let done = false;
      let wake: (() => void) | undefined;
      const push = (chunk: ModelChunk) => {
        queue.push(chunk);
        const notify = wake;
        wake = undefined;
        notify?.();
      };
      const finishQueue = () => {
        done = true;
        const notify = wake;
        wake = undefined;
        notify?.();
      };
      const nextChunk = async (): Promise<ModelChunk | undefined> => {
        while (queue.length === 0 && !done) {
          await new Promise<void>((resolve) => {
            wake = resolve;
          });
        }
        return queue.shift();
      };

      const child = spawn(resolved.command, invocation.args, {
        cwd: tmpdir(),
        env: invocation.env,
        stdio: ["pipe", "pipe", "pipe"],
        windowsHide: true,
      });
      child.stdin.on("error", () => {});
      child.stdin.end(invocation.stdin);

      let stderr = "";
      child.stderr.setEncoding("utf8");
      child.stderr.on("data", (chunk: string) => {
        if (stderr.length < STDERR_CAP) {
          stderr += chunk.slice(0, STDERR_CAP - stderr.length);
        }
      });

      let terminalEmitted = false;
      let stalled = false;
      let killTimer: ReturnType<typeof setTimeout> | undefined;
      const terminateChild = () => {
        if (child.exitCode === null && child.signalCode === null) {
          child.kill("SIGTERM");
          killTimer = setTimeout(() => {
            if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL");
          }, 2000);
          killTimer.unref?.();
        }
      };

      let watchdog = setTimeout(() => {
        stalled = true;
        terminateChild();
        if (!terminalEmitted) {
          terminalEmitted = true;
          push({
            type: "error",
            error: {
              kind: "provider",
              message: message("model.stalled", { durationMs: stallMs }),
              retryable: true,
            },
          });
        }
        finishQueue();
      }, stallMs);
      watchdog.unref?.();
      const armWatchdog = () => {
        clearTimeout(watchdog);
        watchdog = setTimeout(() => {
          stalled = true;
          terminateChild();
          if (!terminalEmitted) {
            terminalEmitted = true;
            push({
              type: "error",
              error: {
                kind: "provider",
                message: message("model.stalled", { durationMs: stallMs }),
                retryable: true,
              },
            });
          }
          finishQueue();
        }, stallMs);
        watchdog.unref?.();
      };

      const onAbort = () => {
        terminateChild();
        if (!terminalEmitted) {
          terminalEmitted = true;
          push({ type: "error", error: { kind: "aborted", message: "cancelled", retryable: false } });
        }
        finishQueue();
      };
      signal?.addEventListener("abort", onAbort, { once: true });

      const bound = request.maxOutputTokens;
      const promptTokens = Math.ceil(prompt.length / CONTEXT.charsPerToken);
      let written = 0;
      const allowed = (text: string): { kept: string; reached: boolean } => {
        if (bound === undefined) return { kept: text, reached: false };
        const room = Math.max(0, Math.floor((bound - written) * CONTEXT.charsPerToken));
        const kept = text.slice(0, room);
        written += kept.length / CONTEXT.charsPerToken;
        return { kept, reached: text.length >= room };
      };
      const emitLengthFinish = () => {
        if (terminalEmitted) return;
        terminalEmitted = true;
        terminateChild();
        push({
          type: "finish",
          reason: "length",
          usage: { inputTokens: promptTokens, outputTokens: Math.ceil(written) },
        });
        finishQueue();
      };
      const emitText = (text: string) => {
        if (terminalEmitted || !text) return;
        const { kept, reached } = allowed(text);
        if (kept) push({ type: "text", text: kept });
        if (reached) emitLengthFinish();
      };
      const emitReasoning = (text: string) => {
        if (terminalEmitted || !text) return;
        const { kept, reached } = allowed(text);
        if (kept) push({ type: "reasoning", text: kept });
        if (reached) emitLengthFinish();
      };
      const emitParsed = (items: ParsedCliChunk[]) => {
        for (const item of items) {
          if (terminalEmitted) break;
          if (item.type === "text") {
            emitText(item.text);
          } else {
            const { reached } = allowed(JSON.stringify(item.args));
            if (reached) {
              emitLengthFinish();
              break;
            }
            push({ type: "tool-call", callId: item.callId, name: item.name, args: item.args });
          }
        }
      };
      const pushAssistantText = (text: string) => {
        if (!text || terminalEmitted) return;
        if (hasTools) emitParsed(parser.push(text));
        else emitText(text);
      };

      const state: StreamState = {
        sawStreamDelta: false,
        sawAssistantText: false,
        lastUsage: { inputTokens: 0, outputTokens: 0 },
      };

      const handleLine = (line: string) => {
        const trimmed = line.trim();
        if (!trimmed) return;
        let event: Record<string, unknown>;
        try {
          const parsed = JSON.parse(trimmed);
          if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return;
          event = parsed as Record<string, unknown>;
        } catch {
          return;
        }
        if (terminalEmitted) return;

        const outcome = processEvent(resolved.flavor, event, state, {
          pushText: pushAssistantText,
          pushReasoning: emitReasoning,
          flush: () => {
            if (hasTools && !terminalEmitted) emitParsed(parser.flush());
          },
          toolCallCount: () => parser.toolCallCount,
        });

        if (outcome && !terminalEmitted) {
          terminalEmitted = true;
          push(outcome);
          finishQueue();
        }
      };

      let lineBuffer = "";
      child.stdout.setEncoding("utf8");
      child.stdout.on("data", (chunk: string) => {
        armWatchdog();
        lineBuffer += chunk;
        let newline = lineBuffer.indexOf("\n");
        while (newline !== -1) {
          const line = lineBuffer.slice(0, newline);
          lineBuffer = lineBuffer.slice(newline + 1);
          handleLine(line);
          newline = lineBuffer.indexOf("\n");
        }
      });

      child.on("error", (error) => {
        if (terminalEmitted) return;
        terminalEmitted = true;
        push({
          type: "error",
          error: signal?.aborted
            ? { kind: "aborted", message: "cancelled", retryable: false }
            : classifyCliFailure(errorText(error)),
        });
        finishQueue();
      });

      child.on("close", (code) => {
        if (lineBuffer.trim()) handleLine(lineBuffer);
        lineBuffer = "";
        if (!terminalEmitted) {
          terminalEmitted = true;
          if (signal?.aborted) {
            push({ type: "error", error: { kind: "aborted", message: "cancelled", retryable: false } });
          } else if (stalled) {
            push({
              type: "error",
              error: {
                kind: "provider",
                message: message("model.stalled", { durationMs: stallMs }),
                retryable: true,
              },
            });
          } else if (code !== 0) {
            const detail =
              state.apiError?.message || stderr.trim() || `${resolved.command} exited with code ${code}`;
            push({
              type: "error",
              error: classifyCliFailure(detail, state.apiError?.status, state.apiError?.code),
            });
          } else if (state.sawStreamDelta || state.sawAssistantText) {
            if (hasTools) emitParsed(parser.flush());
            push({
              type: "finish",
              reason: parser.toolCallCount > 0 ? "tool-calls" : "stop",
              usage: state.lastUsage,
            });
          } else {
            push({
              type: "error",
              error: { kind: "provider", message: message("model.streamUnfinished"), retryable: true },
            });
          }
        }
        finishQueue();
      });

      try {
        for (;;) {
          const chunk = await nextChunk();
          if (!chunk) break;
          yield chunk;
          if (chunk.type === "finish" || chunk.type === "error") break;
        }
      } finally {
        clearTimeout(watchdog);
        if (killTimer) clearTimeout(killTimer);
        signal?.removeEventListener("abort", onAbort);
        terminateChild();
      }
    },
  };
}

function mapCliEffort(
  flavor: CliFlavor,
  model: string,
  level: ReasoningLevel,
): "low" | "medium" | "high" | "xhigh" | "max" | undefined {
  if (flavor === "gemini" || level === "provider-default") return undefined;
  if (flavor === "agy" && /-(low|medium|high|xhigh|max)$/.test(model)) return undefined;
  if (level === "none" || level === "minimal") return "low";
  return level;
}

function buildInvocation(
  flavor: CliFlavor,
  model: string,
  effort: string | undefined,
  prompt: string,
  request: ModelRequest,
  hasTools: boolean,
  baseEnv: NodeJS.ProcessEnv,
): { args: string[]; stdin: string; env: NodeJS.ProcessEnv } {
  const childEnv = { ...baseEnv };
  for (const name of STRIPPED_ENV_VARS) delete childEnv[name];
  if (flavor === "claude") {
    return {
      env: childEnv,
      stdin: prompt,
      args: [
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--tools",
        "",
        "--setting-sources",
        "",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--strict-mcp-config",
        "--model",
        model,
        ...(effort ? ["--effort", effort] : []),
        "--system-prompt",
        "Follow the <system_instructions> in the user message precisely. Never call built-in tools.",
        ...(request.responseFormat && !hasTools
          ? ["--json-schema", JSON.stringify(request.responseFormat.schema)]
          : []),
      ],
    };
  }
  if (flavor === "agy") {
    return {
      env: childEnv,
      stdin: `${JSON.stringify({ event: "user", message: { content: prompt } })}\n`,
      args: [
        "--disable-slash-commands",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--model",
        model,
        ...(effort ? ["--effort", effort] : []),
        "--settings",
        AGY_STRICT_SETTINGS,
        ...(request.responseFormat && !hasTools
          ? ["--json-schema", JSON.stringify(request.responseFormat.schema)]
          : []),
      ],
    };
  }
  return {
    env: childEnv,
    stdin: prompt,
    args: ["--output-format", "stream-json", "--model", model, "-p", ""],
  };
}

type StreamState = {
  sawStreamDelta: boolean;
  sawAssistantText: boolean;
  lastUsage: Usage;
  apiError?: { message: string; status?: number; code?: string };
};

type EventCallbacks = {
  pushText: (text: string) => void;
  pushReasoning: (text: string) => void;
  flush: () => void;
  toolCallCount: () => number;
};

function processEvent(
  flavor: CliFlavor,
  event: Record<string, unknown>,
  state: StreamState,
  cb: EventCallbacks,
): ModelChunk | undefined {
  if (flavor === "claude") {
    if (event.type === "stream_event" && isObject(event.event)) {
      const inner = event.event;
      if (inner.type === "content_block_delta" && isObject(inner.delta)) {
        const delta = inner.delta;
        if (delta.type === "text_delta" && typeof delta.text === "string" && delta.text) {
          state.sawStreamDelta = true;
          cb.pushText(delta.text);
        } else if (delta.type === "thinking_delta" && typeof delta.thinking === "string" && delta.thinking) {
          cb.pushReasoning(delta.thinking);
        }
      }
      return undefined;
    }

    if (event.type === "assistant" && isObject(event.message)) {
      const content = Array.isArray(event.message.content) ? event.message.content : [];
      const text = content
        .filter((b): b is { type: string; text?: string } => isObject(b) && b.type === "text")
        .map((b) => (typeof b.text === "string" ? b.text : ""))
        .join("");
      if (event.is_api_error_message) {
        state.apiError = {
          message: text || String(event.error ?? "Claude CLI request failed"),
          ...(typeof event.api_error_status === "number" ? { status: event.api_error_status } : {}),
          ...(typeof event.api_error_code === "string" ? { code: event.api_error_code } : {}),
        };
        return undefined;
      }
      if (!state.sawStreamDelta) {
        for (const block of content) {
          if (!isObject(block)) continue;
          if (block.type === "thinking" && typeof block.thinking === "string" && block.thinking) {
            cb.pushReasoning(block.thinking);
          } else if (block.type === "text" && typeof block.text === "string" && block.text) {
            state.sawAssistantText = true;
            cb.pushText(block.text);
          }
        }
      }
      return undefined;
    }

    if (event.type === "result") {
      const usage = claudeUsage(event.usage);
      state.lastUsage = usage;
      if (event.is_error) {
        const text =
          (typeof event.result === "string" && event.result) ||
          state.apiError?.message ||
          "Claude CLI request failed";
        const status =
          typeof event.api_error_status === "number" ? event.api_error_status : state.apiError?.status;
        const code = typeof event.api_error_code === "string" ? event.api_error_code : state.apiError?.code;
        return { type: "error", error: classifyCliFailure(text, status, code) };
      }
      if (!state.sawStreamDelta && !state.sawAssistantText) {
        if (event.structured_output !== undefined) {
          cb.pushText(JSON.stringify(event.structured_output));
          state.sawAssistantText = true;
        } else if (typeof event.result === "string" && event.result) {
          cb.pushText(event.result);
          state.sawAssistantText = true;
        }
      }
      cb.flush();
      return {
        type: "finish",
        reason: cb.toolCallCount() > 0 ? "tool-calls" : "stop",
        usage,
      };
    }
    return undefined;
  }

  if (flavor === "agy") {
    if (event.event === "step_update" && isObject(event.step_update)) {
      const update = event.step_update;
      if (
        update.step_type === "agent_response" &&
        typeof update.text_delta === "string" &&
        update.text_delta
      ) {
        state.sawStreamDelta = true;
        cb.pushText(update.text_delta);
      }
      return undefined;
    }
    if (event.event === "result" && isObject(event.result)) {
      const res = event.result;
      const usage = agyUsage(res.usage);
      state.lastUsage = usage;
      if (res.status !== "SUCCESS") {
        if (res.status === "CANCELED" || res.status === "INTERRUPTED") {
          return { type: "error", error: { kind: "aborted", message: "cancelled", retryable: false } };
        }
        const detail =
          typeof res.error === "string" && res.error
            ? res.error
            : `agy ended with status ${String(res.status ?? "ERROR")}`;
        return { type: "error", error: classifyCliFailure(detail) };
      }
      if (!state.sawStreamDelta) {
        if (res.structured_output !== undefined) {
          cb.pushText(JSON.stringify(res.structured_output));
          state.sawAssistantText = true;
        } else if (typeof res.response === "string" && res.response) {
          cb.pushText(res.response);
          state.sawAssistantText = true;
        }
      }
      cb.flush();
      return {
        type: "finish",
        reason: cb.toolCallCount() > 0 ? "tool-calls" : "stop",
        usage,
      };
    }
    return undefined;
  }

  // flavor === "gemini"
  if (event.type === "message" && event.role === "assistant" && typeof event.content === "string") {
    if (event.content) {
      state.sawStreamDelta = true;
      cb.pushText(event.content);
    }
    return undefined;
  }
  if (event.type === "error") {
    const detail =
      typeof event.message === "string"
        ? event.message
        : isObject(event.error) && typeof event.error.message === "string"
          ? event.error.message
          : "Gemini CLI request failed";
    return { type: "error", error: classifyCliFailure(detail) };
  }
  if (event.type === "result") {
    const usage = geminiUsage(event.stats);
    state.lastUsage = usage;
    if (event.status === "error") {
      const detail =
        isObject(event.error) && typeof event.error.message === "string"
          ? event.error.message
          : "Gemini CLI request failed";
      return { type: "error", error: classifyCliFailure(detail) };
    }
    cb.flush();
    return {
      type: "finish",
      reason: cb.toolCallCount() > 0 ? "tool-calls" : "stop",
      usage,
    };
  }
  return undefined;
}

function claudeUsage(raw: unknown): Usage {
  if (!isObject(raw)) return { inputTokens: 0, outputTokens: 0 };
  const input = num(raw.input_tokens);
  const cacheRead = num(raw.cache_read_input_tokens);
  const cacheWrite = num(raw.cache_creation_input_tokens);
  const output = num(raw.output_tokens);
  const thinking = isObject(raw.output_tokens_details)
    ? optNum(raw.output_tokens_details.thinking_tokens)
    : undefined;
  return {
    inputTokens: input + cacheRead + cacheWrite,
    outputTokens: output,
    ...(thinking !== undefined ? { reasoningTokens: thinking } : {}),
    ...(cacheRead > 0 ? { cacheReadTokens: cacheRead } : {}),
    ...(cacheWrite > 0 ? { cacheWriteTokens: cacheWrite } : {}),
  };
}

function agyUsage(raw: unknown): Usage {
  if (!isObject(raw)) return { inputTokens: 0, outputTokens: 0 };
  const input = num(raw.input_tokens);
  const output = num(raw.output_tokens);
  const thinking = optNum(raw.thinking_tokens);
  const cacheRead = optNum(raw.cache_read_tokens);
  return {
    inputTokens: input,
    outputTokens: output,
    ...(thinking !== undefined ? { reasoningTokens: thinking } : {}),
    ...(cacheRead !== undefined && cacheRead > 0 ? { cacheReadTokens: cacheRead } : {}),
  };
}

function geminiUsage(raw: unknown): Usage {
  if (!isObject(raw)) return { inputTokens: 0, outputTokens: 0 };
  const input = num(raw.input_tokens);
  const output = num(raw.output_tokens);
  const cached = optNum(raw.cached);
  return {
    inputTokens: input,
    outputTokens: output,
    ...(cached !== undefined && cached > 0 ? { cacheReadTokens: cached } : {}),
  };
}

function classifyCliFailure(
  text: string,
  status?: number,
  code?: string,
): Extract<ModelChunk, { type: "error" }>["error"] {
  const combined = `${text} ${code ?? ""}`;
  if (
    status === 401 ||
    status === 403 ||
    /not logged in|authentication required|unauthorized|oauth|past due|subscription|sign in|login|api key/i.test(
      combined,
    )
  ) {
    return { kind: "auth", message: text, retryable: false };
  }
  if (status === 429 || /rate.?limit|usage.?limit|quota|too many requests|overloaded/i.test(combined)) {
    const cap = /usage.?limit|quota/i.test(combined);
    return { kind: "rate_limited", message: text, retryable: !cap };
  }
  if (/context|too long|maximum.*tokens|prompt is too long/i.test(combined)) {
    return { kind: "context", message: text, retryable: false };
  }
  return { kind: "provider", message: text, retryable: status !== undefined && status >= 500 };
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function num(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function optNum(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

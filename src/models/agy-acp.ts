// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * Model calls through Antigravity CLI's Agent Client Protocol (`agy acp --stdio`): spawns and
 * reuses an initialized `agy acp` process, isolates each TradingAgents model step into a short-lived
 * ACP session with workspace tools disabled, and streams reasoning, text and `<tool_call>` blocks
 * back as `ModelChunk`s.
 */

import { type ChildProcessWithoutNullStreams, spawn } from "node:child_process";
import { promises as fs, constants as fsConstants } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, extname, isAbsolute, join } from "node:path";
import { createInterface } from "node:readline";
import {
  APP_NAME,
  errorText,
  type FinishReason,
  type JsonValue,
  type Message,
  type ModelChunk,
  type ModelClient,
  type ModelRequest,
  message,
  REASONING_LEVELS,
  type ReasoningLevel,
  type ToolSpec,
  type Usage,
  VERSION,
} from "../contracts/index.js";
import { MODEL, REQUEST_MS } from "../contracts/limits.js";

export const DEFAULT_AGY_COMMAND = "agy";
export const DEFAULT_AGY_ARGS: readonly string[] = [
  "acp",
  "--stdio",
  "--include-default-customizations=false",
];

const DEFAULT_AGY_CONTEXT_WINDOW = 1_048_576;
const PROBE_TTL_MS = 60_000;
const STDERR_TAIL_BYTES = 4_096;
const OPEN_TAG = "<tool_call>";
const CLOSE_TAG = "</tool_call>";

export type AgyOptions = {
  command?: string;
  args?: readonly string[];
  reasoning?: ReasoningLevel;
  stallMs?: number;
  cwd?: string;
};

export type AgyProbeInfo = {
  models: { id: string; name: string; reasoning: ReasoningLevel[]; contextWindow?: number }[];
  availableModelIds: string[];
  contextWindow?: number;
};

type JsonRpcId = number | string;

type JsonRpcResponse = {
  jsonrpc?: string;
  id?: JsonRpcId;
  result?: unknown;
  error?: { code?: number; message?: string; data?: unknown };
  method?: string;
  params?: unknown;
};

type AcpSessionUpdate = {
  sessionUpdate?: string;
  content?: { type?: string; text?: string };
  used?: number;
  size?: number;
};

type AcpNewSessionResult = {
  sessionId?: string;
  models?: {
    availableModels?: { modelId?: string; name?: string }[];
    currentModelId?: string;
  };
  configOptions?: {
    id?: string;
    category?: string;
    options?: { value?: string; name?: string }[];
  }[];
};

type AcpPromptResult = {
  stopReason?: string;
  usage?: {
    inputTokens?: number;
    outputTokens?: number;
    cachedReadTokens?: number;
    cachedWriteTokens?: number;
    thoughtTokens?: number;
  };
};

class AcpRpcError extends Error {
  constructor(
    message: string,
    readonly code?: number,
    readonly data?: unknown,
  ) {
    super(message);
    this.name = "AcpRpcError";
  }
}

/** Whether `command` exists and is runnable on this machine (checks PATH when bare). */
export async function isAgyAvailable(
  command: string = DEFAULT_AGY_COMMAND,
  env: NodeJS.ProcessEnv = process.env,
): Promise<boolean> {
  const candidates = candidateExecutables(command, env);
  for (const candidate of candidates) {
    try {
      await fs.access(candidate, process.platform === "win32" ? fsConstants.F_OK : fsConstants.X_OK);
      return true;
    } catch {
      // keep checking
    }
  }
  return false;
}

function candidateExecutables(command: string, env: NodeJS.ProcessEnv): string[] {
  const extensions =
    process.platform === "win32" && !extname(command)
      ? (env.PATHEXT ?? ".EXE;.CMD;.BAT;.COM")
          .split(";")
          .map((ext) => ext.trim())
          .filter(Boolean)
      : [""];
  const withExts = (base: string) =>
    extensions.length === 1 && extensions[0] === ""
      ? [base]
      : [base, ...extensions.map((ext) => `${base}${ext}`)];

  if (isAbsolute(command) || command.includes("/") || command.includes("\\")) {
    return withExts(command);
  }
  const pathEnv = env.PATH ?? env.Path ?? "";
  const dirs = pathEnv.split(delimiter).filter(Boolean);
  return dirs.flatMap((dir) => withExts(join(dir, command)));
}

function needsShell(command: string): boolean {
  if (process.platform !== "win32") return false;
  const lower = command.toLowerCase();
  return lower.endsWith(".cmd") || lower.endsWith(".bat");
}

function defaultCwd(): string {
  return tmpdir();
}

/** Manages one initialized `agy acp` stdio subprocess shared across concurrent sessions. */
class AcpConnection {
  private child: ChildProcessWithoutNullStreams | undefined;
  private lines: ReturnType<typeof createInterface> | undefined;
  private initPromise: Promise<void> | undefined;
  private nextId = 1;
  private inFlight = 0;
  private closed = false;
  private stderrTail = "";
  private readonly pending = new Map<
    JsonRpcId,
    { resolve: (value: unknown) => void; reject: (error: Error) => void }
  >();
  private readonly listeners = new Map<string, (update: AcpSessionUpdate) => void>();

  constructor(
    private readonly command: string,
    private readonly args: readonly string[],
    private readonly onDead: () => void,
  ) {}

  acquireRef(): void {
    this.inFlight++;
    this.syncRef();
  }

  releaseRef(): void {
    this.inFlight = Math.max(0, this.inFlight - 1);
    this.syncRef();
  }

  private syncRef(): void {
    const child = this.child;
    if (!child) return;
    if (this.inFlight > 0) {
      child.ref();
      (child.stdin as { ref?: () => void }).ref?.();
      (child.stdout as { ref?: () => void }).ref?.();
      (child.stderr as { ref?: () => void }).ref?.();
    } else {
      child.unref();
      (child.stdin as { unref?: () => void }).unref?.();
      (child.stdout as { unref?: () => void }).unref?.();
      (child.stderr as { unref?: () => void }).unref?.();
    }
  }

  async ensureReady(signal?: AbortSignal): Promise<void> {
    if (this.closed) throw new Error("ACP connection closed");
    if (!this.initPromise) {
      this.initPromise = this.startAndInitialize().catch((error) => {
        this.failAll(error instanceof Error ? error : new Error(errorText(error)));
        throw error;
      });
    }
    if (!signal) {
      await this.initPromise;
      return;
    }
    if (signal.aborted) throw new Error("cancelled");
    await new Promise<void>((resolve, reject) => {
      const onAbort = () => reject(new Error("cancelled"));
      signal.addEventListener("abort", onAbort, { once: true });
      this.initPromise?.then(
        () => {
          signal.removeEventListener("abort", onAbort);
          resolve();
        },
        (error) => {
          signal.removeEventListener("abort", onAbort);
          reject(error);
        },
      );
    });
  }

  private async startAndInitialize(): Promise<void> {
    const child = spawn(this.command, [...this.args], {
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
      ...(needsShell(this.command) ? { shell: true } : {}),
    });
    this.child = child;
    this.syncRef();

    child.stderr.on("data", (chunk: Buffer) => {
      this.stderrTail = (this.stderrTail + chunk.toString("utf8")).slice(-STDERR_TAIL_BYTES);
    });

    child.on("error", (error) => {
      this.failAll(error);
    });

    child.on("exit", (code, sig) => {
      const detail = this.stderrTail.trim();
      const reason = detail
        ? `agy acp exited (${sig ?? code ?? "unknown"}): ${detail}`
        : `agy acp exited (${sig ?? code ?? "unknown"})`;
      this.failAll(new Error(reason));
    });

    const lines = createInterface({ input: child.stdout, crlfDelay: Infinity });
    this.lines = lines;
    lines.on("line", (line) => {
      const trimmed = line.trim();
      if (!trimmed) return;
      let msg: JsonRpcResponse;
      try {
        msg = JSON.parse(trimmed) as JsonRpcResponse;
      } catch {
        return;
      }
      if (msg.id !== undefined && msg.method === undefined) {
        const entry = this.pending.get(msg.id);
        if (!entry) return;
        this.pending.delete(msg.id);
        if (msg.error) {
          entry.reject(new AcpRpcError(msg.error.message ?? "ACP error", msg.error.code, msg.error.data));
        } else {
          entry.resolve(msg.result);
        }
        return;
      }
      if (msg.method && msg.id !== undefined) {
        // Server-to-client request: deny any tool permission requests so built-in IDE tools never run.
        if (msg.method === "session/request_permission") {
          this.write({ jsonrpc: "2.0", id: msg.id, result: { outcome: { outcome: "cancelled" } } });
        } else {
          this.write({
            jsonrpc: "2.0",
            id: msg.id,
            error: { code: -32601, message: `Method not found: ${msg.method}` },
          });
        }
        return;
      }
      if (msg.method === "session/update" && msg.params && typeof msg.params === "object") {
        const { sessionId, update } = msg.params as { sessionId?: string; update?: AcpSessionUpdate };
        if (sessionId && update) {
          this.listeners.get(sessionId)?.(update);
        }
      }
    });

    await this.request("initialize", {
      protocolVersion: 1,
      clientCapabilities: {
        fs: { readTextFile: false, writeTextFile: false },
        terminal: false,
      },
      clientInfo: { name: APP_NAME, version: VERSION },
    });
  }

  private write(payload: unknown): void {
    if (!this.child || this.closed || this.child.stdin.destroyed) return;
    this.child.stdin.write(`${JSON.stringify(payload)}\n`);
  }

  request<T = unknown>(method: string, params: unknown, signal?: AbortSignal): Promise<T> {
    if (this.closed || !this.child) return Promise.reject(new Error("ACP process is not running"));
    if (signal?.aborted) return Promise.reject(new Error("cancelled"));
    const id = this.nextId++;
    return new Promise<T>((resolve, reject) => {
      const onAbort = () => {
        this.pending.delete(id);
        reject(new Error("cancelled"));
      };
      signal?.addEventListener("abort", onAbort, { once: true });
      this.pending.set(id, {
        resolve: (value) => {
          signal?.removeEventListener("abort", onAbort);
          resolve(value as T);
        },
        reject: (error) => {
          signal?.removeEventListener("abort", onAbort);
          reject(error);
        },
      });
      this.write({ jsonrpc: "2.0", id, method, params });
    });
  }

  notify(method: string, params: unknown): void {
    this.write({ jsonrpc: "2.0", method, params });
  }

  subscribe(sessionId: string, listener: (update: AcpSessionUpdate) => void): () => void {
    this.listeners.set(sessionId, listener);
    return () => {
      if (this.listeners.get(sessionId) === listener) {
        this.listeners.delete(sessionId);
      }
    };
  }

  private failAll(error: Error): void {
    if (this.closed) return;
    this.closed = true;
    this.onDead();
    for (const [, entry] of this.pending) entry.reject(error);
    this.pending.clear();
    this.listeners.clear();
    try {
      this.lines?.close();
    } catch {
      // ignore
    }
    this.lines = undefined;
    try {
      this.child?.stdin.destroy();
      this.child?.stdout.destroy();
      this.child?.stderr.destroy();
      this.child?.kill();
    } catch {
      // ignore
    }
    this.child = undefined;
  }

  close(): void {
    this.failAll(new Error("ACP connection closed"));
  }
}

const connections = new Map<string, AcpConnection>();
const probeCache = new Map<string, { at: number; info: AgyProbeInfo }>();
let exitHookRegistered = false;

function connectionKey(command: string, args: readonly string[]): string {
  return JSON.stringify([command, args]);
}

function getConnection(command: string, args: readonly string[]): AcpConnection {
  if (!exitHookRegistered) {
    exitHookRegistered = true;
    process.once("exit", () => {
      closeAgyConnections();
    });
  }
  const key = connectionKey(command, args);
  let conn = connections.get(key);
  if (!conn) {
    conn = new AcpConnection(command, args, () => {
      if (connections.get(key) === conn) connections.delete(key);
    });
    connections.set(key, conn);
  }
  return conn;
}

/** Close all pooled `agy acp` child processes (used on exit and in tests). */
export function closeAgyConnections(): void {
  for (const conn of connections.values()) conn.close();
  connections.clear();
  probeCache.clear();
}

const LEVEL_SET = new Set<string>(REASONING_LEVELS);

/** Parse `availableModels` and `configOptions` returned by `agy acp` `session/new`. */
export function parseAgyModels(session: AcpNewSessionResult, contextWindow?: number): AgyProbeInfo {
  const available = (session.models?.availableModels ?? [])
    .map((m) => ({ id: m.modelId ?? "", name: m.name ?? m.modelId ?? "" }))
    .filter((m) => Boolean(m.id));
  const availableModelIds = available.map((m) => m.id);
  const configModels =
    session.configOptions?.find((opt) => opt.id === "model" || opt.category === "model")?.options ?? [];

  const levelsFor = (baseId: string): ReasoningLevel[] => {
    const prefix = `${baseId}-`;
    const found = new Set<ReasoningLevel>();
    for (const id of availableModelIds) {
      if (!id.startsWith(prefix)) continue;
      const suffix = id.slice(prefix.length);
      if (LEVEL_SET.has(suffix)) found.add(suffix as ReasoningLevel);
    }
    return REASONING_LEVELS.filter((level) => found.has(level));
  };

  const models: AgyProbeInfo["models"] = [];
  const covered = new Set<string>();
  for (const opt of configModels) {
    if (!opt.value) continue;
    const levels = levelsFor(opt.value);
    models.push({
      id: opt.value,
      name: opt.name ?? opt.value,
      reasoning: levels,
      ...(contextWindow ? { contextWindow } : {}),
    });
    covered.add(opt.value);
    for (const level of levels) covered.add(`${opt.value}-${level}`);
  }
  for (const entry of available) {
    if (covered.has(entry.id)) continue;
    models.push({
      id: entry.id,
      name: entry.name,
      reasoning: [],
      ...(contextWindow ? { contextWindow } : {}),
    });
  }
  return {
    models,
    availableModelIds,
    ...(contextWindow ? { contextWindow } : {}),
  };
}

/** Query `agy acp` once for its available models and context window; cached briefly. */
export async function probeAgyAcp(
  options: Pick<AgyOptions, "command" | "args" | "cwd"> & { force?: boolean; timeoutMs?: number } = {},
): Promise<AgyProbeInfo> {
  const command = options.command ?? DEFAULT_AGY_COMMAND;
  const args = options.args ?? DEFAULT_AGY_ARGS;
  const key = connectionKey(command, args);
  const cached = probeCache.get(key);
  if (!options.force && cached && Date.now() - cached.at < PROBE_TTL_MS) {
    return cached.info;
  }
  const signal = AbortSignal.timeout(options.timeoutMs ?? REQUEST_MS.modelProbe);
  const conn = getConnection(command, args);
  conn.acquireRef();
  let sessionId: string | undefined;
  let unsubscribe: (() => void) | undefined;
  try {
    await conn.ensureReady(signal);
    let reportedWindow: number | undefined;
    const created = await conn.request<AcpNewSessionResult>(
      "session/new",
      { cwd: options.cwd ?? defaultCwd(), mcpServers: [] },
      signal,
    );
    sessionId = created.sessionId;
    if (sessionId) {
      let resolveWindow: (() => void) | undefined;
      const gotWindow = new Promise<void>((resolve) => {
        resolveWindow = resolve;
      });
      unsubscribe = conn.subscribe(sessionId, (update) => {
        if (update.sessionUpdate === "usage_update" && typeof update.size === "number" && update.size > 0) {
          reportedWindow = update.size;
          resolveWindow?.();
        }
      });
      // `usage_update` normally arrives immediately after `session/new`.
      await Promise.race([gotWindow, new Promise<void>((resolve) => setTimeout(resolve, 150))]);
    }
    const info = parseAgyModels(created, reportedWindow ?? DEFAULT_AGY_CONTEXT_WINDOW);
    probeCache.set(key, { at: Date.now(), info });
    return info;
  } finally {
    unsubscribe?.();
    if (sessionId) {
      conn.request("session/close", { sessionId }).catch(() => {});
    }
    conn.releaseRef();
  }
}

/**
 * Resolve which ACP `modelId` to pass to `session/set_model`, combining the configured model name,
 * reasoning level, and whether the current step asked to skip thinking.
 */
export function resolveAgyModelId(
  configuredModel: string,
  availableIds: readonly string[],
  reasoning: ReasoningLevel | undefined,
  thinking: boolean | undefined,
  currentModelId?: string,
): string {
  if (!availableIds.length) return configuredModel;

  const variantsFor = (base: string) =>
    REASONING_LEVELS.filter((level) => availableIds.includes(`${base}-${level}`));

  const effective =
    configuredModel === "auto" &&
    !availableIds.includes("auto") &&
    currentModelId &&
    availableIds.includes(currentModelId)
      ? currentModelId
      : configuredModel;

  // Strip a trailing "-<level>" if the user selected a specific variant directly and a step overrides thinking.
  let base = effective;
  for (const level of REASONING_LEVELS) {
    const suffix = `-${level}`;
    if (effective.endsWith(suffix)) {
      const candidate = effective.slice(0, -suffix.length);
      if (variantsFor(candidate).length > 0) {
        base = candidate;
        break;
      }
    }
  }

  if (thinking === false) {
    const offered = variantsFor(base);
    if (offered.length > 0) return `${base}-${offered[0]}`;
    return availableIds.includes(effective) ? effective : (availableIds[0] ?? effective);
  }

  if (reasoning && reasoning !== "provider-default") {
    const exact = `${base}-${reasoning}`;
    if (availableIds.includes(exact)) return exact;
    const offered = variantsFor(base);
    if (offered.length > 0) {
      const targetIndex = REASONING_LEVELS.indexOf(reasoning);
      const nearest =
        offered.find((level) => REASONING_LEVELS.indexOf(level) >= targetIndex) ?? offered.at(-1);
      if (nearest) return `${base}-${nearest}`;
    }
  }

  if (availableIds.includes(effective)) return effective;
  const offered = variantsFor(base);
  if (offered.length > 0) {
    const preferred = offered.includes("high") ? "high" : offered[Math.floor(offered.length / 2)];
    if (preferred) return `${base}-${preferred}`;
  }
  return availableIds[0] ?? effective;
}

/** Format TradingAgents' system instructions, conversation messages, and tool specs for `agy acp`. */
export function formatAgyRequest(request: ModelRequest): {
  systemAppend: string;
  promptText: string;
  parsesToolCalls: boolean;
} {
  const allowsTools = request.tools.length > 0 && request.toolChoice !== "none" && !request.responseFormat;

  const systemParts: string[] = [
    [
      "IMPORTANT EXECUTION RULES (TradingAgents ACP Backend):",
      "You are serving strictly as the stateless language model step for TradingAgents.",
      "- NEVER call any Antigravity built-in tools (read_file, write_file, edit_file, run_command, search_web, browser, invoke_subagent, etc.) and NEVER run Antigravity skills or slash commands.",
      "- Follow ONLY the TradingAgents system prompt and tool definitions below.",
    ].join("\n"),
  ];

  if (request.system.trim()) {
    systemParts.push(request.system.trim());
  }

  if (allowsTools) {
    systemParts.push(formatToolsInstruction(request.tools));
  } else if (request.responseFormat) {
    systemParts.push(
      [
        "OUTPUT FORMAT REQUIREMENT:",
        `Reply with ONLY a single valid JSON value matching this JSON Schema${request.responseFormat.name ? ` (${request.responseFormat.name})` : ""}:`,
        JSON.stringify(request.responseFormat.schema, null, 2),
        "Do not wrap the JSON in markdown fences or add any explanation.",
      ].join("\n"),
    );
  } else {
    systemParts.push(
      "Do NOT emit <tool_call> tags and do NOT call any tools. Write your final answer directly.",
    );
  }

  const transcript = formatMessages(request.messages);
  const directive = allowsTools
    ? 'Produce the assistant\'s next step. Emit <tool_call>{"name":"...","arguments":{...}}</tool_call> blocks for any tools to call and stop immediately without fabricating results; otherwise provide the answer directly.'
    : request.responseFormat
      ? "Reply now with ONLY the valid JSON matching the schema."
      : "Provide the assistant's response directly.";

  const promptText = transcript ? `Conversation so far:\n\n${transcript}\n\n${directive}` : directive;

  return { systemAppend: systemParts.join("\n\n"), promptText, parsesToolCalls: allowsTools };
}

function formatToolsInstruction(tools: readonly ToolSpec[]): string {
  const defs = tools
    .map(
      (tool) =>
        `### ${tool.name}\n${tool.description}\nParameters JSON Schema:\n${JSON.stringify(tool.inputSchema)}`,
    )
    .join("\n\n");
  return [
    "TRADINGAGENTS TOOLS:",
    "To invoke one or more TradingAgents tools, output each call as an XML <tool_call> tag containing a single JSON object:",
    '<tool_call>{"name":"tool_name","arguments":{"param":"value"}}</tool_call>',
    "Rules:",
    "- You may emit multiple <tool_call> blocks in one step when parallel calls make sense.",
    "- After emitting <tool_call> blocks, STOP immediately. Never invent or simulate tool results.",
    "- If no tool call is needed, reply directly in plain prose/Markdown without <tool_call> tags.",
    "",
    defs,
  ].join("\n");
}

function formatMessages(messages: readonly Message[]): string {
  return messages
    .map((msg) => {
      switch (msg.role) {
        case "user":
          return `[User]\n${msg.text}`;
        case "assistant": {
          const blocks: string[] = [];
          for (const part of msg.parts) {
            if (part.type === "text" && part.text) blocks.push(part.text);
            else if (part.type === "tool-call") {
              blocks.push(
                `${OPEN_TAG}${JSON.stringify({ name: part.name, arguments: part.args })}${CLOSE_TAG}`,
              );
            }
          }
          return `[Assistant]\n${blocks.join("\n")}`;
        }
        case "tool": {
          const results = msg.results
            .map(
              (result) =>
                `<tool_result name="${result.name}" call_id="${result.callId}" status="${result.isError ? "error" : "ok"}">\n${result.output}\n</tool_result>`,
            )
            .join("\n");
          return `[Tool Results]\n${results}`;
        }
        default:
          return msg satisfies never;
      }
    })
    .join("\n\n");
}

export type ParsedChunk =
  | { type: "text"; text: string }
  | { type: "tool-call"; callId: string; name: string; args: JsonValue };

/**
 * Incrementally separates normal assistant text from `<tool_call>{"name":...,"arguments":...}</tool_call>`
 * blocks across arbitrary streaming chunk boundaries without leaking partial `<tool_call>` prefixes.
 */
export class ToolCallStreamParser {
  private buffer = "";
  private inCall = false;
  private callCounter = 0;

  push(chunk: string): ParsedChunk[] {
    this.buffer += chunk;
    return this.drain(false);
  }

  flush(): ParsedChunk[] {
    return this.drain(true);
  }

  private drain(final: boolean): ParsedChunk[] {
    const out: ParsedChunk[] = [];
    for (;;) {
      if (!this.inCall) {
        const at = this.buffer.indexOf(OPEN_TAG);
        if (at >= 0) {
          const before = this.buffer.slice(0, at);
          if (before) out.push({ type: "text", text: before });
          this.buffer = this.buffer.slice(at + OPEN_TAG.length);
          this.inCall = true;
          continue;
        }
        if (final) {
          if (this.buffer) out.push({ type: "text", text: this.buffer });
          this.buffer = "";
          break;
        }
        const hold = partialSuffixLength(this.buffer, OPEN_TAG);
        const safe = this.buffer.slice(0, this.buffer.length - hold);
        if (safe) out.push({ type: "text", text: safe });
        this.buffer = this.buffer.slice(this.buffer.length - hold);
        break;
      }

      const endAt = this.buffer.indexOf(CLOSE_TAG);
      if (endAt >= 0) {
        const raw = this.buffer.slice(0, endAt);
        this.buffer = this.buffer.slice(endAt + CLOSE_TAG.length);
        this.inCall = false;
        const parsed = parseToolCallPayload(raw);
        if (parsed) {
          this.callCounter++;
          out.push({
            type: "tool-call",
            callId: `agy_call_${this.callCounter}`,
            name: parsed.name,
            args: parsed.args,
          });
        } else {
          out.push({ type: "text", text: `${OPEN_TAG}${raw}${CLOSE_TAG}` });
        }
        continue;
      }

      if (final) {
        // Unclosed `<tool_call>` at EOF: try parsing if valid JSON was written, else emit as text.
        const parsed = parseToolCallPayload(this.buffer);
        if (parsed) {
          this.callCounter++;
          out.push({
            type: "tool-call",
            callId: `agy_call_${this.callCounter}`,
            name: parsed.name,
            args: parsed.args,
          });
        } else if (this.buffer) {
          out.push({ type: "text", text: `${OPEN_TAG}${this.buffer}` });
        }
        this.buffer = "";
        this.inCall = false;
      }
      break;
    }
    return out;
  }
}

function partialSuffixLength(text: string, tag: string): number {
  const max = Math.min(text.length, tag.length - 1);
  for (let len = max; len > 0; len--) {
    if (tag.startsWith(text.slice(text.length - len))) return len;
  }
  return 0;
}

function parseToolCallPayload(raw: string): { name: string; args: JsonValue } | undefined {
  let trimmed = raw.trim();
  if (trimmed.startsWith("```")) {
    trimmed = trimmed
      .replace(/^```(?:json)?\s*/i, "")
      .replace(/\s*```$/, "")
      .trim();
  }
  try {
    const parsed = JSON.parse(trimmed) as {
      name?: unknown;
      arguments?: unknown;
      args?: unknown;
      input?: unknown;
    };
    if (!parsed || typeof parsed !== "object" || typeof parsed.name !== "string" || !parsed.name.trim()) {
      return undefined;
    }
    const rawArgs = parsed.arguments ?? parsed.args ?? parsed.input ?? {};
    if (typeof rawArgs === "string") {
      try {
        return { name: parsed.name.trim(), args: JSON.parse(rawArgs) as JsonValue };
      } catch {
        return undefined;
      }
    }
    if (rawArgs === null || typeof rawArgs !== "object" || Array.isArray(rawArgs)) return undefined;
    return { name: parsed.name.trim(), args: rawArgs as JsonValue };
  } catch {
    return undefined;
  }
}

export class AgyAcpClient implements ModelClient {
  readonly replayKey: string;
  readonly keepsReasoning = "turn" as const;
  private readonly command: string;
  private readonly args: readonly string[];
  private readonly reasoning: ReasoningLevel | undefined;
  private readonly stallMs: number;
  private readonly cwd: string;

  constructor(
    readonly model: string,
    options: AgyOptions = {},
  ) {
    this.command = options.command ?? DEFAULT_AGY_COMMAND;
    this.args = options.args ?? DEFAULT_AGY_ARGS;
    this.reasoning = options.reasoning;
    this.stallMs = options.stallMs ?? MODEL.stallMs;
    this.cwd = options.cwd ?? defaultCwd();
    this.replayKey = `agy ${this.model}`;
  }

  async *stream(request: ModelRequest, signal?: AbortSignal): AsyncIterable<ModelChunk> {
    if (signal?.aborted) {
      yield { type: "error", error: { kind: "aborted", message: "cancelled", retryable: false } };
      return;
    }

    const conn = getConnection(this.command, this.args);
    conn.acquireRef();

    const stalled = new AbortController();
    let watchdog = setTimeout(() => stalled.abort(), this.stallMs);
    const arm = () => {
      clearTimeout(watchdog);
      watchdog = setTimeout(() => stalled.abort(), this.stallMs);
    };
    const combined = AbortSignal.any([...(signal ? [signal] : []), stalled.signal]);

    let sessionId: string | undefined;
    let unsubscribe: (() => void) | undefined;

    try {
      await conn.ensureReady(combined);
      arm();

      const { systemAppend, promptText, parsesToolCalls } = formatAgyRequest(request);
      const created = await conn.request<AcpNewSessionResult>(
        "session/new",
        {
          cwd: this.cwd,
          mcpServers: [],
          _meta: { antigravity: { systemPrompt: { append: systemAppend } } },
        },
        combined,
      );
      arm();

      sessionId = created.sessionId;
      if (!sessionId) {
        yield {
          type: "error",
          error: { kind: "provider", message: "agy acp returned no sessionId", retryable: true },
        };
        return;
      }

      const availableIds = (created.models?.availableModels ?? [])
        .map((m) => m.modelId ?? "")
        .filter(Boolean);
      const targetModel = resolveAgyModelId(
        this.model,
        availableIds,
        this.reasoning,
        request.sampling?.thinking,
        created.models?.currentModelId,
      );
      if (targetModel && targetModel !== created.models?.currentModelId) {
        await conn.request("session/set_model", { sessionId, modelId: targetModel }, combined);
        arm();
      }

      // Async queue bridging `session/update` notifications and completion into an async generator.
      const queue: ModelChunk[] = [];
      let wake: (() => void) | undefined;
      let done = false;
      let sawToolCall = false;
      let promptError: Error | undefined;
      let promptResult: AcpPromptResult | undefined;
      const parser = parsesToolCalls ? new ToolCallStreamParser() : undefined;

      const push = (chunk: ModelChunk) => {
        queue.push(chunk);
        wake?.();
        wake = undefined;
      };

      const emitText = (text: string) => {
        if (!text) return;
        if (!parser) {
          push({ type: "text", text });
          return;
        }
        for (const parsed of parser.push(text)) {
          if (parsed.type === "tool-call") sawToolCall = true;
          push(parsed);
        }
      };

      unsubscribe = conn.subscribe(sessionId, (update) => {
        arm();
        if (update.sessionUpdate === "agent_thought_chunk" && update.content?.text) {
          push({ type: "reasoning", text: update.content.text });
        } else if (update.sessionUpdate === "agent_message_chunk" && update.content?.text) {
          emitText(update.content.text);
        }
      });

      const onAbort = () => {
        if (sessionId) conn.notify("session/cancel", { sessionId });
        wake?.();
        wake = undefined;
      };
      combined.addEventListener("abort", onAbort, { once: true });

      void conn
        .request<AcpPromptResult>(
          "session/prompt",
          { sessionId, prompt: [{ type: "text", text: promptText }] },
          combined,
        )
        .then(
          (res) => {
            promptResult = res;
            done = true;
            wake?.();
            wake = undefined;
          },
          (err) => {
            promptError = err instanceof Error ? err : new Error(errorText(err));
            done = true;
            wake?.();
            wake = undefined;
          },
        );

      try {
        while (!done || queue.length > 0) {
          if (queue.length > 0) {
            yield queue.shift() as ModelChunk;
            continue;
          }
          if (combined.aborted && !done) break;
          await new Promise<void>((resolve) => {
            wake = resolve;
          });
        }
      } finally {
        combined.removeEventListener("abort", onAbort);
      }

      if (signal?.aborted) {
        yield { type: "error", error: { kind: "aborted", message: "cancelled", retryable: false } };
        return;
      }
      if (stalled.signal.aborted) {
        yield {
          type: "error",
          error: {
            kind: "provider",
            message: message("model.stalled", { durationMs: this.stallMs }),
            retryable: true,
          },
        };
        return;
      }
      if (promptError) {
        yield { type: "error", error: classifyAgyError(promptError, this.command) };
        return;
      }

      if (parser) {
        for (const flushed of parser.flush()) {
          if (flushed.type === "tool-call") sawToolCall = true;
          yield flushed;
        }
      }

      const rawUsage = promptResult?.usage;
      const usage: Usage = {
        inputTokens: rawUsage?.inputTokens ?? 0,
        outputTokens: rawUsage?.outputTokens ?? 0,
        ...(rawUsage?.thoughtTokens !== undefined ? { reasoningTokens: rawUsage.thoughtTokens } : {}),
        ...(rawUsage?.cachedReadTokens !== undefined ? { cacheReadTokens: rawUsage.cachedReadTokens } : {}),
        ...(rawUsage?.cachedWriteTokens !== undefined
          ? { cacheWriteTokens: rawUsage.cachedWriteTokens }
          : {}),
      };
      yield {
        type: "finish",
        reason: mapStopReason(promptResult?.stopReason, sawToolCall),
        usage,
      };
    } catch (error) {
      if (signal?.aborted) {
        yield { type: "error", error: { kind: "aborted", message: "cancelled", retryable: false } };
      } else if (stalled.signal.aborted) {
        yield {
          type: "error",
          error: {
            kind: "provider",
            message: message("model.stalled", { durationMs: this.stallMs }),
            retryable: true,
          },
        };
      } else {
        yield { type: "error", error: classifyAgyError(error, this.command) };
      }
    } finally {
      clearTimeout(watchdog);
      unsubscribe?.();
      if (sessionId) {
        conn.request("session/close", { sessionId }).catch(() => {});
      }
      conn.releaseRef();
    }
  }
}

function mapStopReason(stopReason: string | undefined, sawToolCall: boolean): FinishReason {
  if (sawToolCall) return "tool-calls";
  switch (stopReason) {
    case "end_turn":
      return "stop";
    case "max_tokens":
      return "length";
    case "refusal":
      return "content-filter";
    case "cancelled":
      return "other";
    default:
      return "stop";
  }
}

function classifyAgyError(error: unknown, command: string): Extract<ModelChunk, { type: "error" }>["error"] {
  const code = (error as NodeJS.ErrnoException)?.code;
  if (code === "ENOENT") {
    return { kind: "provider", message: message("agy.notFound", { command }), retryable: false };
  }
  const text = errorText(error);
  const rpcCode = error instanceof AcpRpcError ? error.code : undefined;
  if (
    rpcCode === -32000 ||
    /unauthenticated|auth(?:entication)?\s*required|not\s*logged\s*in|sign\s*in|invalid.*credentials/i.test(
      text,
    )
  ) {
    return { kind: "auth", message: text, retryable: false };
  }
  if (/rate[_ ]limit|quota|resource[_ ]exhausted|429|capacity/i.test(text)) {
    return { kind: "rate_limited", message: text, retryable: true };
  }
  if (/context[_ ]length|context window|maximum context|too many tokens|prompt is too long/i.test(text)) {
    return { kind: "context", message: text, retryable: false };
  }
  return { kind: "provider", message: text, retryable: true };
}

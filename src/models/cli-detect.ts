// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * Discovery of locally installed subscription CLIs (`claude` for Claude CLI, `agy` or `gemini` for
 * Google CLI) and their user-facing install/sign-in hints.
 */
import { constants } from "node:fs";
import { access, stat } from "node:fs/promises";
import { basename, delimiter, join } from "node:path";
import { ENV } from "../config/env.js";
import type { CliProvider } from "../contracts/index.js";

export type CliFlavor = "claude" | "agy" | "gemini";
export type ResolvedCli = { command: string; flavor: CliFlavor };

async function canExecuteFile(filePath: string): Promise<boolean> {
  try {
    const info = await stat(filePath);
    if (!info.isFile()) return false;
    await access(filePath, process.platform === "win32" ? constants.F_OK : constants.X_OK);
    return true;
  } catch {
    return false;
  }
}

/** Whether `candidate` resolves to an executable file on disk or on `env.PATH`. */
export async function isExecutable(
  candidate: string,
  env: NodeJS.ProcessEnv = process.env,
): Promise<boolean> {
  const trimmed = candidate.trim();
  if (!trimmed) return false;
  if (trimmed.includes("/") || trimmed.includes("\\")) {
    return canExecuteFile(trimmed);
  }
  const pathValue = env.PATH ?? "";
  const dirs = pathValue.split(delimiter).filter(Boolean);
  const extensions =
    process.platform === "win32" ? (env.PATHEXT ?? ".EXE;.CMD;.BAT;.COM").split(";").filter(Boolean) : [""];
  for (const dir of dirs) {
    for (const ext of extensions) {
      const target = join(
        dir,
        ext && !trimmed.toLowerCase().endsWith(ext.toLowerCase()) ? `${trimmed}${ext}` : trimmed,
      );
      if (await canExecuteFile(target)) return true;
    }
  }
  return false;
}

/** Resolve the executable and protocol flavor for a CLI-backed provider, or undefined if missing. */
export async function resolveCliCommand(
  provider: CliProvider,
  configured?: string,
  env: NodeJS.ProcessEnv = process.env,
): Promise<ResolvedCli | undefined> {
  if (provider === "claude-cli") {
    const command = configured ?? env[ENV.claudeCli]?.trim() ?? "claude";
    return (await isExecutable(command, env)) ? { command, flavor: "claude" } : undefined;
  }
  const explicit = configured ?? env[ENV.googleCli]?.trim();
  if (explicit) {
    if (!(await isExecutable(explicit, env))) return undefined;
    const flavor: CliFlavor = basename(explicit).toLowerCase().startsWith("gemini") ? "gemini" : "agy";
    return { command: explicit, flavor };
  }
  if (await isExecutable("agy", env)) return { command: "agy", flavor: "agy" };
  if (await isExecutable("gemini", env)) return { command: "gemini", flavor: "gemini" };
  return undefined;
}

/** Check which local CLI providers currently have an installed binary available. */
export async function detectCliReady(
  commands: Partial<Record<CliProvider, string>> = {},
  env: NodeJS.ProcessEnv = process.env,
): Promise<Record<CliProvider, boolean>> {
  const [claudeReady, googleReady] = await Promise.all([
    resolveCliCommand("claude-cli", commands["claude-cli"], env).then(Boolean),
    resolveCliCommand("google-cli", commands["google-cli"], env).then(Boolean),
  ]);
  return { "claude-cli": claudeReady, "google-cli": googleReady };
}

export function cliInstallHint(provider: CliProvider): string {
  return provider === "claude-cli"
    ? "Install Claude Code (`claude`) or set providers.claude-cli.command in config.json."
    : "Install Antigravity CLI (`agy`) or Gemini CLI (`gemini`), or set providers.google-cli.command in config.json.";
}

export function cliLoginHint(provider: CliProvider): string {
  return provider === "claude-cli" ? "`claude auth login`" : "`agy` or `gemini`";
}

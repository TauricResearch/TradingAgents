// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import { expect, test } from "bun:test";
import { mkdtemp, readFile, rm, rmdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { runAgent } from "../src/agents/loop.js";
import { MEMORY_DIR } from "../src/config/paths.js";
import type { ModelClient } from "../src/contracts/model.js";
import { Memory } from "../src/engine/memory.js";
import { ToolRegistry } from "../src/tools/registry.js";

const decision = {
  instrument: "XYZ",
  rating: "Hold",
  horizon: "12 months",
  thesis: "Fixture for a previously recorded research decision.",
};
const tool = "record_decision";
const signal = new AbortController().signal;
const emit = () => {};

test("a repeated decision tells the model to finish its answer", async () => {
  const dir = await mkdtemp(join(tmpdir(), "tradingagents-decision-"));
  const log = join(dir, MEMORY_DIR, "decisions.jsonl");
  try {
    let calls = 0;
    const client: ModelClient = {
      model: "fixture",
      async *stream(request) {
        const last = request.messages.at(-1);
        const acknowledged =
          last?.role === "tool" && last.results.some(({ output }) => output.includes("Already recorded"));
        if (acknowledged || request.toolChoice === "none") {
          yield { type: "text", text: "Finished the research memo." };
          yield { type: "finish", reason: "stop", usage: { inputTokens: 0, outputTokens: 0 } };
          return;
        }
        calls += 1;
        const instrument = calls === 1 ? decision.instrument : " xyz ";
        yield { type: "tool-call", name: tool, callId: `call[${calls}]`, args: { ...decision, instrument } };
        yield { type: "finish", reason: "tool-calls", usage: { inputTokens: 0, outputTokens: 0 } };
      },
    };
    const memory = new Memory(dir, { client, clock: () => new Date("2026-12-04T00:00:00Z") });
    const turn = memory.turnTools({ session: "session", turn: "t1", emit });
    const result = await runAgent(
      { name: "main", system: "Write a research memo.", tools: [tool], caps: { steps: 4 } },
      "Record one decision and write the memo.",
      { client, registry: new ToolRegistry(turn.tools), signal, emit },
    );

    expect(result.status).toBe("completed");
    expect(calls).toBe(2);
    expect(result.answer).toBe("Finished the research memo.");
    await turn.commit();
    expect(JSON.parse((await readFile(log, "utf8")).trim())).toMatchObject(decision);
  } finally {
    await rm(log, { force: true });
    await rmdir(join(dir, MEMORY_DIR)).catch((error: NodeJS.ErrnoException) => {
      if (error.code !== "ENOENT") throw error;
    });
    await rmdir(dir);
  }
});

test("a revised decision replaces the staged one in the same turn", async () => {
  const dir = await mkdtemp(join(tmpdir(), "tradingagents-decision-"));
  const log = join(dir, MEMORY_DIR, "decisions.jsonl");
  try {
    const memory = new Memory(dir, {
      client: { model: "fixture", async *stream() {} },
      clock: () => new Date("2026-12-04T00:00:00Z"),
    });
    const turn = memory.turnTools({ session: "session", turn: "t2", emit });
    const registry = new ToolRegistry(turn.tools);
    const allowed = new Set([tool]);
    const first = await registry.execute({ name: tool, callId: "first", args: decision }, allowed, {
      signal,
    });
    const revised = { ...decision, thesis: "Fixture for revised evidence on this decision." };
    const second = await registry.execute({ name: tool, callId: "second", args: revised }, allowed, {
      signal,
    });

    expect(first.output).toContain("Recorded:");
    expect(second.output).toContain("Recorded:");
    await turn.commit();
    expect(JSON.parse((await readFile(log, "utf8")).trim())).toMatchObject(revised);
  } finally {
    await rm(log, { force: true });
    await rmdir(join(dir, MEMORY_DIR)).catch((error: NodeJS.ErrnoException) => {
      if (error.code !== "ENOENT") throw error;
    });
    await rmdir(dir);
  }
});

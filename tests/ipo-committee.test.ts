// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { builtinCatalog, matchTools } from "../src/agents/catalog.js";
import type { ModelClient, ModelRequest } from "../src/contracts/index.js";
import { DEFAULT_LIMITS } from "../src/contracts/limits.js";
import { route } from "../src/data/router.js";
import { TurnRuntime } from "../src/engine/delegation.js";
import { dataTools } from "../src/tools/catalog.js";
import { EvidenceStore } from "../src/tools/evidence-store.js";
import { ToolRegistry } from "../src/tools/registry.js";

const clock = () => new Date("2026-12-10T12:00:00Z");

test("IPO committee roles run through normal delegation and hand both memo records to the manager", async () => {
  const catalog = builtinCatalog();
  const agents = catalog.agents.filter((agent) => agent.name.startsWith("ipo-"));
  assert.equal(agents.length, 3);
  assert.ok(catalog.skills.some((skill) => skill.name === "ipo-analysis"));
  const tools = dataTools(route({}).capabilities, clock).map(([, tool]) => tool);
  for (const agent of agents)
    assert.deepEqual(
      matchTools(
        agent.tools,
        tools.map((tool) => tool.name),
      ).missing,
      [],
    );
  const requests: ModelRequest[] = [];
  const client: ModelClient = {
    model: "offline-committee",
    async *stream(request) {
      requests.push(request);
      yield { type: "text", text: `Memo from ${request.cacheKey}. Disclosure gaps remain explicit.` };
      yield { type: "finish", reason: "stop", usage: { inputTokens: 10, outputTokens: 10 } };
    },
  };
  const evidence = new EvidenceStore();
  const runtime = new TurnRuntime({
    session: "s",
    turn: "t",
    main: "main",
    client,
    data: tools,
    core: [],
    evidence,
    agents,
    skills: catalog.skills,
    calendar: "10 December 2026",
    model: {},
    emit: () => {},
    limits: DEFAULT_LIMITS,
    spentTokens: () => 0,
    clock,
  });
  const registry = new ToolRegistry(runtime.tools());
  const signal = new AbortController().signal;
  const allowed = new Set(registry.list().map((tool) => tool.name));
  function run(agent: string, step: number, ids: string[] = []) {
    return registry.execute(
      {
        callId: agent,
        name: "run_agent",
        args: {
          agent,
          title: "IPO committee memo",
          brief: "Review the IPO disclosure evidence and report missing information.",
          evidence: ids,
        },
      },
      allowed,
      { signal, evidence: evidence.scope("t", "main", step, signal) },
    );
  }
  const memos = await Promise.all([run("ipo-auditor", 1), run("ipo-debate", 1)]);
  for (const memo of memos) {
    assert.equal(memo.failure, undefined);
    assert.ok(memo.evidence);
  }
  const ids = memos.map((memo) => {
    assert.ok(memo.evidence);
    return memo.evidence;
  });
  const manager = await run("ipo-manager", 2, ids);
  assert.equal(manager.failure, undefined);
  const managerRequest = requests.find((request) => request.cacheKey === "s:ipo-manager");
  assert.ok(managerRequest);
  const managerInput = JSON.stringify(managerRequest.messages);
  assert.ok(managerInput.includes("Memo from s:ipo-auditor"));
  assert.ok(managerInput.includes("Memo from s:ipo-debate"));
  assert.equal((await runtime.close()).filter((run) => run.status === "completed").length, 3);
});

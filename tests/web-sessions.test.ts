import assert from "node:assert/strict";
import { promises as fs } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { z } from "zod";
import type { EventEnvelope } from "../src/contracts/index.js";
import { DEFAULT_LIMITS } from "../src/contracts/limits.js";
import { newSessionId } from "../src/engine/engine.js";
import { fileOf } from "../src/engine/session.js";
import { LogWriter } from "../src/store/index.js";
import { webText } from "../src/web/sanitize.js";
import { startDashboard } from "../src/web/server.js";
import { createDashboardService } from "../src/web/service.js";
import { savedSessions } from "../src/web/sessions.js";

const settings = {
  connected: [],
  sync: false,
  syncAsked: false,
  keys: ["secret-value"],
  keyFrom: {},
  problems: [],
  limits: structuredClone(DEFAULT_LIMITS),
};
async function fixture(home: string, title: string, complete = true) {
  const id = newSessionId();
  const log = await LogWriter.open(fileOf(home, id), {
    kind: "session",
    id,
    created: "2026-12-12T00:00:00.000Z",
  });
  let seq = 0;
  const event = (value: EventEnvelope["event"], parent?: string) => ({
    kind: "event",
    envelope: {
      v: 1,
      seq: ++seq,
      ts: "2026-12-12T00:00:01.000Z",
      session: id,
      turn: "t1",
      ...(parent ? { parent } : {}),
      event: value,
    },
  });
  await log.append(event({ type: "turn.started", question: title, mode: "auto" }));
  await log.append(event({ type: "model.reasoning.delta", text: "PRIVATE REASONING" }));
  await log.append(event({ type: "model.text.delta", text: "Subagent private output" }, "t1.main"));
  await log.append(event({ type: "model.text.delta", text: "Partial answer" }));
  if (complete) {
    await log.append(
      event({
        type: "turn.completed",
        answer: "Answer [e1]",
        sources: [{ n: 1, id: "e1", label: "Fixture", tool: "quote", source: "Fixture source" }],
        usage: { inputTokens: 1, outputTokens: 1 },
        durationMs: 1,
      }),
    );
    await log.append({
      kind: "turn",
      turn: "t1",
      model: "fixture",
      status: "completed",
      added: [{ role: "assistant", private: "COMMIT PRIVATE DATA" }],
      runs: [],
    });
  }
  await log.close();
  return id;
}
test("saved sessions include CLI logs and expose sanitized conversation and citations", async (context) => {
  const home = await fs.mkdtemp(join(tmpdir(), "tradex-session-read-"));
  context.after(() => fs.rm(home, { recursive: true, force: true }));
  const id = await fixture(home, "CLI secret-value question\nAdditional context");
  const reader = savedSessions(home, webText(settings));
  const signal = new AbortController().signal;
  const page = await reader.list({}, signal);
  assert.equal(page.sessions[0]?.id, id);
  assert.equal(page.sessions[0]?.title, "CLI [redacted] question");
  assert.equal(page.sessions[0]?.turns, 1);
  const transcript = await reader.read(id, signal);
  assert.equal(transcript.messages.length, 2);
  assert.equal(transcript.messages[1]?.text, "Answer [1]");
  assert.equal(transcript.messages[1]?.sources[0]?.source, "Fixture source");
  assert.equal(transcript.pendingTurn, false);
  assert.doesNotMatch(
    JSON.stringify(transcript),
    /secret-value|PRIVATE REASONING|Subagent private output|COMMIT PRIVATE DATA/,
  );
  const unfinished = await fixture(home, "Interrupted fixture", false);
  await fs.appendFile(fileOf(home, unfinished), '{"kind":"turn"');
  const partial = await reader.read(unfinished, signal);
  assert.equal(partial.pendingTurn, true);
  assert.equal(partial.messages.at(-1)?.partial, true);
  assert.equal(partial.messages.at(-1)?.text, "Partial answer");
});
test("saved-session HTTP browsing paginates and validates reads without starting a model", async (context) => {
  const home = await fs.mkdtemp(join(tmpdir(), "tradex-session-http-"));
  const ids = await Promise.all(["First", "Second", "Third"].map((title) => fixture(home, title)));
  const dashboard = await startDashboard(createDashboardService(settings, { providers: {} }), {
    port: 0,
    sessions: savedSessions(home, webText(settings)),
    assets: { "/assets/app.js": { body: "fixture", contentType: "text/javascript" } },
  });
  context.after(async () => {
    await dashboard.close();
    await fs.rm(home, { recursive: true, force: true });
  });
  const page = z.object({
    sessions: z.array(z.object({ id: z.string() })),
    nextOffset: z.number().nullable(),
  });
  const first = page.parse(await (await fetch(`${dashboard.url}/api/sessions?limit=1`)).json());
  assert.equal(first.sessions.length, 1);
  assert.equal(first.nextOffset, 1);
  const second = page.parse(await (await fetch(`${dashboard.url}/api/sessions?offset=1&limit=2`)).json());
  assert.equal(second.sessions.length, 2);
  assert.equal(second.nextOffset, null);
  assert.equal(new Set([...first.sessions, ...second.sessions].map((row) => row.id)).size, 3);
  assert.equal((await fetch(`${dashboard.url}/api/sessions/${ids[0]}`)).status, 200);
  assert.equal((await fetch(`${dashboard.url}/api/sessions/${newSessionId()}`)).status, 404);
  assert.equal((await fetch(`${dashboard.url}/api/sessions/bad-id`)).status, 400);
  assert.equal((await fetch(`${dashboard.url}/api/sessions?limit=0`)).status, 400);
  assert.equal((await fetch(`${dashboard.url}/api/sessions?offset=0&offset=1`)).status, 400);
  assert.equal((await fetch(`${dashboard.url}/api/sessions`, { method: "POST" })).status, 405);
  assert.equal(
    (await fetch(`${dashboard.url}/api/sessions`, { headers: { origin: "https://example.test" } })).status,
    403,
  );
  await fs.appendFile(fileOf(home, ids[0] ?? ""), "not-json\n");
  assert.equal((await fetch(`${dashboard.url}/api/sessions/${ids[0]}`)).status, 409);
});

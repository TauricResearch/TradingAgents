import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { promises as fs } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { z } from "zod";
import type { EventEnvelope } from "../src/contracts/index.js";
import type { ResearchContext } from "../src/contracts/jobs.js";
import { DEFAULT_LIMITS } from "../src/contracts/limits.js";
import type { Turn, TurnOutcome } from "../src/engine/engine.js";
import { type OpenJobSession, ResearchJobs } from "../src/web/jobs.js";
import { researchDate, researchQuestion } from "../src/web/research-question.js";
import { startDashboard } from "../src/web/server.js";
import { createDashboardService } from "../src/web/service.js";

async function until(check: () => boolean) {
  const end = Date.now() + 5000;
  while (!check()) {
    if (Date.now() > end) throw new Error("Fixture did not reach the expected state");
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}
function runner() {
  let active = 0,
    peak = 0,
    consumers = 0;
  const finish: Array<() => void> = [];
  const resumed: Array<string | undefined> = [];
  const questions: string[] = [];
  const open: OpenJobSession = async (previous, signal, notice) => {
    resumed.push(previous);
    active++;
    peak = Math.max(peak, active);
    notice("Session fixture notice");
    const id = previous ?? randomUUID();
    return {
      id,
      close: async () => {
        active--;
      },
      ask(question): Turn {
        questions.push(question);
        let release = () => {};
        const gate = new Promise<void>((resolve) => {
          release = resolve;
        });
        let complete: (value: TurnOutcome) => void = () => {};
        const outcome = new Promise<TurnOutcome>((resolve) => {
          complete = resolve;
        });
        let cancelled = false;
        const cancel = () => {
          cancelled = true;
          release();
        };
        signal.addEventListener("abort", cancel, { once: true });
        finish.push(release);
        const envelope = (event: EventEnvelope["event"]): EventEnvelope => ({
          v: 1,
          session: id,
          turn: "t1",
          seq: 1,
          ts: new Date().toISOString(),
          event,
        });
        const usage = { inputTokens: 1, outputTokens: 1 };
        return {
          id: "t1",
          outcome,
          cancel,
          events: {
            async *[Symbol.asyncIterator]() {
              consumers++;
              yield envelope({
                type: "tool.called",
                call: "c1",
                name: "quote",
                args: {},
                label: "Quote secret-value",
                kind: "data",
              });
              await gate;
              const status = cancelled ? "cancelled" : question === "cap" ? "capped" : "completed";
              yield envelope({
                type: "turn.completed",
                answer: "Result [e1]",
                sources: [{ n: 1, id: "e1", tool: "quote", label: "Fixture", source: "Fixture source" }],
                usage,
                durationMs: 1,
              });
              signal.removeEventListener("abort", cancel);
              complete({
                status,
                answer: "Result [e1]",
                usage,
                messages: [],
                runs: [],
                history: { added: [] },
                evidence: [],
                durationMs: 1,
              });
            },
          },
        };
      },
    };
  };
  return {
    open,
    questions,
    finish,
    resumed,
    get peak() {
      return peak;
    },
    get consumers() {
      return consumers;
    },
  };
}
async function temporary() {
  return fs.mkdtemp(join(tmpdir(), "tradex-web-jobs-"));
}

test("structured research reaches the engine, validates dates and distinguishes retry context", async (context) => {
  const dir = await temporary(),
    fixture = runner();
  const manager = await ResearchJobs.start(dir, fixture.open);
  context.after(async () => {
    await manager.close();
    await fs.rm(dir, { recursive: true, force: true });
  });
  const research: ResearchContext = {
    instrument: "500325.BO",
    market: "india",
    exchange: "XNSE",
    asset: "stock",
    date: "2020-01-01",
    focus: ["market", "fundamentals"],
    detail: "detailed",
  };
  const request = { question: "Assess the risks", idempotencyKey: "context", research };
  assert.equal(
    researchDate(research, new Date("2026-12-12T10:00:00Z"))?.toISOString(),
    "2020-01-01T18:29:59.999Z",
  );
  assert.equal(
    researchDate({ ...research, date: "2026-12-12" }, new Date("2026-12-12T10:00:00Z"))?.toISOString(),
    "2026-12-12T10:00:00.000Z",
  );
  const job = await manager.create(request);
  await until(() => fixture.questions.length === 1);
  assert.match(fixture.questions[0] ?? "", /XBOM:500325/);
  assert.match(fixture.questions[0] ?? "", /as of 2020-01-01/);
  assert.match(fixture.questions[0] ?? "", /detailed report/);
  assert.equal(manager.get(job.id).request.research?.asset, "stock");
  await assert.rejects(
    manager.create({ ...request, research: { ...research, detail: "brief" } }),
    /different request/,
  );
  await assert.rejects(
    manager.create({ ...request, idempotencyKey: "future", research: { ...research, date: "2100-01-01" } }),
    /today or earlier/,
  );
  await assert.rejects(
    manager.create({ ...request, idempotencyKey: "invalid", research: { ...research, date: "2026-02-30" } }),
  );
  await assert.rejects(
    manager.create({
      ...request,
      idempotencyKey: "symbol",
      research: { ...research, instrument: "not a ticker" },
    }),
  );
  assert.match(
    researchQuestion({ ...request, research: { ...research, asset: "mutual_fund", instrument: "120503" } }),
    /AMFI scheme code/,
  );
  assert.match(
    researchQuestion({ ...request, research: { ...research, asset: "ipo", instrument: "Example Limited" } }),
    /listing status first/,
  );
  fixture.finish[0]?.();
  await until(() => manager.get(job.id).status === "completed");
});

test("research queue serializes sessions, deduplicates retries and retains citations", async (context) => {
  const dir = await temporary(),
    fixture = runner();
  const manager = await ResearchJobs.start(dir, fixture.open, (text) =>
    text.replaceAll("secret-value", "[redacted]"),
  );
  context.after(async () => {
    await manager.close();
    await fs.rm(dir, { recursive: true, force: true });
  });
  const [first, retry] = await Promise.all([
    manager.create({ question: "First", idempotencyKey: "same" }),
    manager.create({ question: "First", idempotencyKey: "same" }),
  ]);
  assert.equal(first.id, retry.id);
  await assert.rejects(manager.create({ question: "Changed", idempotencyKey: "same" }), /different request/);
  const second = await manager.create({ question: "cap", idempotencyKey: "next" });
  await until(() => fixture.finish.length === 1);
  assert.equal(manager.get(second.id).status, "queued");
  fixture.finish[0]?.();
  await until(() => fixture.finish.length === 2);
  fixture.finish[1]?.();
  await until(() => manager.get(second.id).status === "capped");
  assert.equal(fixture.peak, 1);
  assert.equal(fixture.consumers, 2);
  const done = manager.get(first.id);
  assert.equal(done.answer, "Result [1]");
  assert.equal(done.sources[0]?.source, "Fixture source");
  assert.match(done.events[0]?.text ?? "", /redacted/);
  assert.equal(done.saved, true);
  const followup = await manager.create({
    question: "Follow up",
    session: done.session,
    idempotencyKey: "follow",
  });
  await until(() => fixture.finish.length === 3);
  assert.equal(fixture.resumed[2], done.session);
  await manager.cancel(followup.id);
  await until(() => manager.get(followup.id).status === "cancelled");
});

test("job cancellation, restart recovery and exclusive storage keep queue state consistent", async (context) => {
  const dir = await temporary(),
    fixture = runner();
  const manager = await ResearchJobs.start(dir, fixture.open);
  context.after(() => fs.rm(dir, { recursive: true, force: true }));
  await assert.rejects(ResearchJobs.start(dir, fixture.open), /another dashboard/);
  const active = await manager.create({ question: "Active", idempotencyKey: "active" });
  const queued = await manager.create({ question: "Queued", idempotencyKey: "queued" });
  await until(() => fixture.finish.length === 1);
  await manager.cancel(queued.id);
  await manager.cancel(queued.id);
  await manager.cancel(active.id);
  await manager.close();
  assert.equal(fixture.consumers, 1);
  const path = join(dir, `${active.id}.json`);
  const stored = JSON.parse(await fs.readFile(path, "utf8"));
  stored.status = "running";
  await fs.writeFile(path, JSON.stringify(stored));
  const restored = await ResearchJobs.start(dir, fixture.open);
  try {
    assert.equal(restored.get(active.id).status, "interrupted");
    assert.equal(restored.get(queued.id).status, "cancelled");
    assert.equal((await restored.create({ question: "Active", idempotencyKey: "active" })).id, active.id);
  } finally {
    await restored.close();
  }
});

test("research startup failure releases the queue for subsequent work", async (context) => {
  const dir = await temporary(),
    fixture = runner();
  let attempts = 0;
  const manager = await ResearchJobs.start(dir, async (...args) => {
    if (attempts++ === 0) throw new Error("Startup failed with a private credential");
    return fixture.open(...args);
  });
  context.after(async () => {
    await manager.close();
    await fs.rm(dir, { recursive: true, force: true });
  });
  const first = await manager.create({ question: "First", idempotencyKey: "a" });
  const second = await manager.create({ question: "Second", idempotencyKey: "b" });
  await until(() => fixture.finish.length === 1);
  assert.equal(manager.get(first.id).status, "failed");
  assert.doesNotMatch(manager.get(first.id).error ?? "", /private credential/);
  fixture.finish[0]?.();
  await until(() => manager.get(second.id).status === "completed");
});

test("job metadata write failures remain visible while research can finish", async (context) => {
  const dir = await temporary(),
    fixture = runner();
  const jobs = await ResearchJobs.start(dir, fixture.open);
  context.after(async () => {
    await jobs.close();
    await fs.rm(dir, { recursive: true, force: true });
  });
  const failure = context.mock.method(fs, "open", async () => {
    throw new Error("Fixture disk failure");
  });
  const job = await jobs.create({ question: "Unsaved fixture", idempotencyKey: "unsaved" });
  failure.mock.restore();
  assert.equal(job.saved, false);
  assert.match(job.notices.join(" "), /persistence failed/);
  await until(() => fixture.finish.length === 1);
  fixture.finish[0]?.();
  await until(() => jobs.get(job.id).status === "completed");
});

test("research HTTP streams reconnectable snapshots and survives tab disconnect", async (context) => {
  const dir = await temporary(),
    fixture = runner();
  const jobs = await ResearchJobs.start(dir, fixture.open);
  const service = createDashboardService(
    {
      connected: [],
      sync: false,
      syncAsked: false,
      keys: [],
      keyFrom: {},
      problems: [],
      limits: structuredClone(DEFAULT_LIMITS),
    },
    { providers: {} },
  );
  const dashboard = await startDashboard(service, {
    port: 0,
    jobs,
    assets: { "/assets/app.js": { body: "fixture", contentType: "text/javascript" } },
  });
  context.after(async () => {
    await dashboard.close();
    await fs.rm(dir, { recursive: true, force: true });
  });
  const post = (body: string, headers: Record<string, string> = {}) =>
    fetch(`${dashboard.url}/api/jobs`, {
      method: "POST",
      headers: { "content-type": "application/json", ...headers },
      body,
    });
  assert.equal((await post("{")).status, 400);
  assert.equal((await post("x".repeat(65537))).status, 413);
  assert.equal((await post(JSON.stringify({ question: "A", idempotencyKey: "a", extra: 1 }))).status, 400);
  assert.equal((await post("{}", { origin: "https://example.test" })).status, 403);
  const response = await post(JSON.stringify({ question: "Research", idempotencyKey: "job" }));
  assert.equal(response.status, 202);
  const jobIdentity = z.object({ id: z.string().uuid() });
  const job = jobIdentity.parse(await response.json());
  await until(() => fixture.finish.length === 1);
  assert.equal((await fetch(`${dashboard.url}/api/jobs/${job.id}/report`)).status, 409);
  const stream = await fetch(`${dashboard.url}/api/jobs/${job.id}/events`);
  assert.match(stream.headers.get("content-type") ?? "", /event-stream/);
  const reader = stream.body?.getReader();
  assert.ok(reader);
  assert.match(new TextDecoder().decode((await reader.read()).value), /event: job/);
  await reader.cancel();
  assert.equal(jobs.get(job.id).status, "running");
  fixture.finish[0]?.();
  await until(() => jobs.get(job.id).status === "completed");
  const reportUrl = `${dashboard.url}/api/jobs/${job.id}/report`;
  const report = await fetch(reportUrl);
  assert.equal(report.status, 200);
  assert.match(report.headers.get("content-type") ?? "", /text\/html/);
  assert.match(report.headers.get("content-security-policy") ?? "", /default-src 'none'/);
  assert.match(await report.text(), /Result \[1\]/);
  const markdown = await fetch(`${reportUrl}?format=md&download=1`);
  assert.equal(markdown.status, 200);
  assert.match(markdown.headers.get("content-type") ?? "", /text\/markdown/);
  assert.equal(markdown.headers.get("content-disposition"), `attachment; filename="research-${job.id}.md"`);
  assert.match(await markdown.text(), /Fixture source/);
  const htmlDownload = await fetch(`${reportUrl}?download=1`);
  assert.match(htmlDownload.headers.get("content-disposition") ?? "", /attachment.*\.html/);
  await htmlDownload.text();
  for (const query of ["format=pdf", "format=md&format=html", "unknown=1", "download=0"])
    assert.equal((await fetch(`${reportUrl}?${query}`)).status, 400);
  assert.equal((await fetch(reportUrl, { method: "POST" })).status, 405);
  assert.equal((await fetch(reportUrl, { headers: { origin: "https://example.test" } })).status, 403);
  const replay = await fetch(`${dashboard.url}/api/jobs/${job.id}/events`, {
    headers: { "last-event-id": "1" },
  });
  const replayReader = replay.body?.getReader();
  assert.ok(replayReader);
  assert.match(new TextDecoder().decode((await replayReader.read()).value), /Result \[1\]/);
  await replayReader.cancel();
  assert.equal(
    (await fetch(`${dashboard.url}/api/jobs/${job.id}/events`, { headers: { "last-event-id": "bad" } }))
      .status,
    400,
  );
  assert.equal((await fetch(`${dashboard.url}/api/jobs/${randomUUID()}`)).status, 404);
  const running = jobIdentity.parse(
    await (
      await post(JSON.stringify({ question: "Shutdown running", idempotencyKey: "shutdown-running" }))
    ).json(),
  );
  const queued = jobIdentity.parse(
    await (
      await post(JSON.stringify({ question: "Shutdown queued", idempotencyKey: "shutdown-queued" }))
    ).json(),
  );
  await until(() => fixture.finish.length === 2);
  const shutdownStream = await fetch(`${dashboard.url}/api/jobs/${running.id}/events`);
  const shutdownReader = shutdownStream.body?.getReader();
  assert.ok(shutdownReader);
  await shutdownReader.read();
  await dashboard.close();
  await shutdownReader.cancel();
  assert.equal(jobs.get(running.id).status, "cancelled");
  assert.equal(jobs.get(queued.id).status, "interrupted");
});

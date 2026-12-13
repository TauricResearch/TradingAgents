import { randomUUID } from "node:crypto";
import { promises as fs } from "node:fs";
import { join } from "node:path";
import { numberCitations } from "../contracts/citations.js";
import { dayOf } from "../contracts/dates.js";
import type { EventEnvelope } from "../contracts/index.js";
import { activeJob, type JobRequest, jobRequest, type ResearchJob, researchJob } from "../contracts/jobs.js";
import type { Turn } from "../engine/engine.js";
import { Lock, readPrivate, writePrivate } from "../store/index.js";
import { researchQuestion } from "./research-question.js";

export type JobSession = { id: string; ask(question: string): Turn; close(): Promise<void> };
export type OpenJobSession = (
  session: string | undefined,
  signal: AbortSignal,
  notice: (text: string) => void,
  request: JobRequest,
) => Promise<JobSession>;
export class JobError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}
export class ResearchJobs {
  private readonly jobs = new Map<string, ResearchJob>();
  private readonly listeners = new Set<(job: ResearchJob) => void>();
  private mutations: Promise<unknown> = Promise.resolve();
  private pumping: Promise<void> | undefined;
  private controller: AbortController | undefined;
  private turn: Turn | undefined;
  private running: string | undefined;
  private closed = false;
  private constructor(
    private readonly dir: string,
    private readonly lock: Lock,
    private readonly open: OpenJobSession,
    private readonly clean: (text: string) => string,
  ) {}

  static async start(dir: string, open: OpenJobSession, clean: (text: string) => string = (text) => text) {
    const lock = await Lock.acquire(join(dir, "manager.lock"));
    if (!(lock instanceof Lock)) throw new JobError(503, "Research jobs are open in another dashboard");
    const manager = new ResearchJobs(dir, lock, open, clean);
    try {
      for (const file of await fs.readdir(dir)) {
        if (!/^[0-9a-f-]{36}\.json$/.test(file)) continue;
        const text = await readPrivate(join(dir, file));
        const job = researchJob.parse(JSON.parse(text ?? ""));
        if (file !== `${job.id}.json`) throw new Error("Job identifier does not match its file");
        manager.jobs.set(job.id, job);
        if (activeJob(job)) {
          job.status = "interrupted";
          job.error = "The dashboard stopped before this job finished";
          await manager.publish(job);
        }
      }
      return manager;
    } catch (error) {
      await lock.release();
      throw error;
    }
  }
  list() {
    return [...this.jobs.values()]
      .sort((a, b) => b.created.localeCompare(a.created))
      .map((job) => structuredClone(job));
  }
  get(id: string) {
    const job = this.jobs.get(id);
    if (!job) throw new JobError(404, "Research job was not found");
    return structuredClone(job);
  }
  subscribe(listener: (job: ResearchJob) => void) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
  private exclusive<T>(action: () => Promise<T>): Promise<T> {
    const next = this.mutations.then(action);
    this.mutations = next.catch(() => {});
    return next;
  }
  async create(input: unknown) {
    const request = jobRequest.parse(input);
    if (request.research?.date && request.research.date > dayOf(new Date()))
      throw new JobError(400, "The research date must be today or earlier");
    researchQuestion(request);
    const result = await this.exclusive(async () => {
      if (this.closed) throw new JobError(503, "Research jobs are shutting down");
      const previous = [...this.jobs.values()].find(
        (job) => job.request.idempotencyKey === request.idempotencyKey,
      );
      if (previous) {
        if (
          previous.request.question !== request.question ||
          previous.request.session !== request.session ||
          JSON.stringify(previous.request.research) !== JSON.stringify(request.research)
        )
          throw new JobError(409, "This submission key already belongs to a different request");
        return structuredClone(previous);
      }
      if ([...this.jobs.values()].filter(activeJob).length >= 32)
        throw new JobError(429, "The research queue is full");
      const now = new Date().toISOString();
      const job: ResearchJob = {
        id: randomUUID(),
        request,
        status: "queued",
        session: null,
        turn: null,
        created: now,
        updated: now,
        revision: 0,
        answer: "",
        sources: [],
        error: null,
        saved: true,
        notices: [],
        events: [],
      };
      this.jobs.set(job.id, job);
      await this.publish(job);
      return structuredClone(job);
    });
    this.pump();
    return result;
  }
  cancel(id: string) {
    return this.exclusive(async () => {
      const job = this.jobs.get(id);
      if (!job) throw new JobError(404, "Research job was not found");
      if (activeJob(job)) {
        job.status = "cancelled";
        if (this.running === id) {
          this.controller?.abort();
          this.turn?.cancel();
        }
        await this.publish(job);
      }
      return structuredClone(job);
    });
  }
  private async publish(job: ResearchJob) {
    job.revision++;
    job.updated = new Date().toISOString();
    try {
      await writePrivate(join(this.dir, `${job.id}.json`), JSON.stringify(job));
    } catch {
      job.saved = false;
      if (!job.notices.includes("Job persistence failed. This job is available in this process only."))
        job.notices.push("Job persistence failed. This job is available in this process only.");
    }
    for (const listener of this.listeners) {
      try {
        listener(structuredClone(job));
      } catch {
        this.listeners.delete(listener);
      }
    }
  }
  private event(job: ResearchJob, envelope: EventEnvelope) {
    const event = envelope.event;
    if (event.type === "turn.completed" && !envelope.parent)
      job.sources = (event.sources ?? []).map((source) => ({
        ...source,
        label: this.clean(source.label),
        source: this.clean(source.source),
        ...(source.subject ? { subject: this.clean(source.subject) } : {}),
      }));
    if (["model.text.delta", "model.reasoning.delta", "usage.updated"].includes(event.type)) return false;
    let text: string = event.type.replaceAll(".", " ");
    if (event.type === "tool.called") text = event.label || event.name;
    if (event.type === "tool.completed") text = event.summary;
    if (event.type === "agent.started") text = event.label ?? event.agent;
    if (event.type === "notice") text = event.text;
    if ("error" in event) text = event.error.message;
    const sequence = (job.events.at(-1)?.sequence ?? 0) + 1;
    job.events.push({ sequence, type: event.type, text: this.clean(text) });
    if (job.events.length > 500) job.events.shift();
    return true;
  }
  private pump() {
    if (this.pumping || this.closed) return;
    this.pumping = this.drain().finally(() => {
      this.pumping = undefined;
      if (!this.closed && [...this.jobs.values()].some((job) => job.status === "queued")) this.pump();
    });
  }
  private async drain() {
    while (!this.closed) {
      const job = [...this.jobs.values()].find((candidate) => candidate.status === "queued");
      if (!job) return;
      this.running = job.id;
      const controller = new AbortController();
      this.controller = controller;
      let session: JobSession | undefined;
      try {
        await this.exclusive(async () => {
          if (job.status === "queued") {
            job.status = "running";
            await this.publish(job);
          }
        });
        if (job.status !== "running") continue;
        session = await this.open(
          job.request.session,
          controller.signal,
          (text) => job.notices.push(this.clean(text)),
          job.request,
        );
        controller.signal.throwIfAborted();
        job.session = session.id;
        const turn = session.ask(researchQuestion(job.request));
        this.turn = turn;
        job.turn = turn.id;
        // Observe rejection immediately while the one event consumer drains.
        const outcome = turn.outcome.then(
          (value) => ({ value }),
          (error) => ({ error }),
        );
        for await (const envelope of turn.events) {
          await this.exclusive(async () => {
            if (job.status !== "running") return;
            if (this.event(job, envelope)) await this.publish(job);
          });
        }
        const result = await outcome;
        if ("error" in result) throw result.error;
        await this.exclusive(async () => {
          if (job.status === "running") {
            job.status = result.value.status;
            job.answer = this.clean(numberCitations(result.value.answer ?? "", job.sources));
            job.error = result.value.error ? this.clean(result.value.error.message) : null;
            await this.publish(job);
          }
        });
      } catch (error) {
        await this.exclusive(async () => {
          if (job.status !== "cancelled") {
            job.status = controller.signal.aborted ? "cancelled" : "failed";
            job.error = controller.signal.aborted
              ? null
              : error instanceof JobError
                ? this.clean(error.message)
                : "Research could not finish. Check the configured model connection and saved session.";
            await this.publish(job);
          }
        });
      } finally {
        await session?.close().catch(() => {});
        this.running = undefined;
        this.controller = undefined;
        this.turn = undefined;
      }
    }
  }
  async close() {
    this.closed = true;
    this.controller?.abort();
    this.turn?.cancel();
    await this.pumping;
    await this.exclusive(async () => {
      for (const job of this.jobs.values())
        if (activeJob(job)) {
          job.status = "interrupted";
          job.error = "The dashboard shut down before this job finished";
          await this.publish(job);
        }
    });
    this.listeners.clear();
    await this.lock.release();
  }
}

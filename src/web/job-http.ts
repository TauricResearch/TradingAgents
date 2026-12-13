import type { IncomingMessage, ServerResponse } from "node:http";
import { z } from "zod";
import { DataError } from "../data/errors.js";
import { JobError, type ResearchJobs } from "./jobs.js";
import { researchReport } from "./reports.js";

export async function handleJobs(
  request: IncomingMessage,
  response: ServerResponse,
  url: URL,
  jobs: ResearchJobs | undefined,
  signal: AbortSignal,
): Promise<boolean> {
  if (url.pathname !== "/api/jobs" && !url.pathname.startsWith("/api/jobs/")) return false;
  const send = (status: number, body: unknown) => {
    response.writeHead(status, { "content-type": "application/json; charset=utf-8" });
    response.end(JSON.stringify(body));
  };
  try {
    if (!jobs) throw new JobError(503, "Research jobs are unavailable in this dashboard");
    const parts = url.pathname.split("/");
    const id = parts[3];
    const action = parts[4];
    if (url.search && action !== "report")
      throw new JobError(400, "This endpoint does not accept query parameters");
    if (id) z.uuid().parse(id);
    const collection = url.pathname === "/api/jobs";
    const valid =
      collection ||
      (id && parts.length === 4) ||
      (id && parts.length === 5 && ["events", "cancel", "report"].includes(action ?? ""));
    if (!valid) throw new JobError(404, "Research endpoint was not found");
    const allowed = collection ? ["GET", "POST"] : action === "cancel" ? ["POST"] : ["GET"];
    if (!allowed.includes(request.method ?? "")) {
      response.setHeader("Allow", allowed.join(", "));
      throw new JobError(405, "This endpoint does not accept that method");
    }
    if (collection && request.method === "GET") {
      send(200, jobs.list());
      return true;
    }
    if (collection) {
      if (request.headers["content-type"]?.split(";")[0]?.trim() !== "application/json")
        throw new JobError(415, "Send a JSON request");
      const chunks: Buffer[] = [];
      let size = 0;
      for await (const chunk of request.iterator({ destroyOnReturn: false })) {
        size += Buffer.byteLength(chunk);
        if (size > 65536) throw new JobError(413, "Research request is too large");
        chunks.push(Buffer.from(chunk));
      }
      signal.throwIfAborted();
      let body: unknown;
      try {
        body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
      } catch {
        throw new JobError(400, "Enter a valid JSON request");
      }
      send(202, await jobs.create(body));
      return true;
    }
    if (!id) throw new JobError(404, "Research job was not found");
    if (action === "report") {
      const values: Record<string, string> = {};
      for (const [key, value] of url.searchParams) {
        if (Object.hasOwn(values, key)) throw new JobError(400, "Query parameters must appear once");
        values[key] = value;
      }
      const options = z
        .object({
          format: z.enum(["html", "md"]).default("html"),
          download: z.literal("1").optional(),
        })
        .strict()
        .parse(values);
      const report = researchReport(jobs.get(id), options.format);
      response.setHeader(
        "Content-Security-Policy",
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
      );
      response.setHeader("Referrer-Policy", "no-referrer");
      response.setHeader(
        "Content-Disposition",
        `${options.download ? "attachment" : "inline"}; filename="research-${id}.${options.format}"`,
      );
      response.writeHead(200, {
        "content-type":
          options.format === "html" ? "text/html; charset=utf-8" : "text/markdown; charset=utf-8",
      });
      response.end(report);
      return true;
    }
    if (action === "cancel") {
      send(200, await jobs.cancel(id));
      return true;
    }
    if (action !== "events") {
      send(200, jobs.get(id));
      return true;
    }
    jobs.get(id);
    const cursor = request.headers["last-event-id"];
    if (
      cursor !== undefined &&
      (typeof cursor !== "string" || !/^\d+$/.test(cursor) || !Number.isSafeInteger(Number(cursor)))
    )
      throw new JobError(400, "Invalid event cursor");
    response.writeHead(200, {
      "content-type": "text/event-stream",
      connection: "keep-alive",
      "x-accel-buffering": "no",
    });
    response.flushHeaders();
    await new Promise<void>((resolve) => {
      const write = (job: ReturnType<ResearchJobs["get"]>) => {
        if (job.id !== id || response.destroyed || response.writableEnded) return;
        if (!response.write(`id: ${job.revision}\nevent: job\ndata: ${JSON.stringify(job)}\n\n`))
          response.end();
      };
      const unsubscribe = jobs.subscribe(write);
      const heartbeat = setInterval(() => response.write(": heartbeat\n\n"), 15000);
      const close = () => {
        clearInterval(heartbeat);
        unsubscribe();
        signal.removeEventListener("abort", close);
        response.off("close", close);
        if (!response.writableEnded) response.end();
        resolve();
      };
      response.on("close", close);
      signal.addEventListener("abort", close, { once: true });
      write(jobs.get(id));
      if (signal.aborted) close();
    });
    return true;
  } catch (error) {
    if (signal.aborted || response.destroyed) return true;
    if (error instanceof JobError) send(error.status, { error: { message: error.message } });
    else if (error instanceof DataError && error.kind === "invalid")
      send(400, { error: { message: error.message } });
    else if (error instanceof z.ZodError) send(400, { error: { message: "Invalid research request" } });
    else send(500, { error: { message: "Research request could not be completed" } });
    return true;
  }
}

import type { IncomingMessage, ServerResponse } from "node:http";
import { z } from "zod";
import { JobError } from "./jobs.js";
import type { SavedSessions } from "./sessions.js";
export async function handleSessions(
  request: IncomingMessage,
  response: ServerResponse,
  url: URL,
  sessions: SavedSessions | undefined,
  signal: AbortSignal,
) {
  if (url.pathname !== "/api/sessions" && !url.pathname.startsWith("/api/sessions/")) return false;
  const send = (status: number, body: unknown) => {
    response.writeHead(status, { "content-type": "application/json; charset=utf-8" });
    response.end(JSON.stringify(body));
  };
  try {
    if (request.method !== "GET") {
      response.setHeader("Allow", "GET");
      throw new JobError(405, "This endpoint accepts GET requests");
    }
    if (!sessions) throw new JobError(503, "Saved sessions are unavailable in this dashboard");
    if (url.pathname === "/api/sessions") {
      const values: Record<string, string> = {};
      for (const [key, value] of url.searchParams) {
        if (Object.hasOwn(values, key)) throw new JobError(400, "Query parameters must appear once");
        values[key] = value;
      }
      send(200, await sessions.list(values, signal));
    } else {
      if (url.search) throw new JobError(400, "This endpoint does not accept query parameters");
      const parts = url.pathname.split("/");
      if (parts.length !== 4 || !parts[3]) throw new JobError(404, "Saved session endpoint was not found");
      send(200, await sessions.read(parts[3], signal));
    }
  } catch (error) {
    if (signal.aborted || response.destroyed) return true;
    if (error instanceof JobError) send(error.status, { error: { message: error.message } });
    else if (error instanceof z.ZodError) send(400, { error: { message: "Invalid saved session query" } });
    else send(500, { error: { message: "Saved sessions could not be read" } });
  }
  return true;
}

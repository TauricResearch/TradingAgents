import type { IncomingMessage, ServerResponse } from "node:http";
import { ZodError } from "zod";
import type { DashboardConfiguration } from "./configuration.js";
import { JobError } from "./jobs.js";

export async function handleConfiguration(
  request: IncomingMessage,
  response: ServerResponse,
  url: URL,
  configuration: DashboardConfiguration | undefined,
  signal: AbortSignal,
) {
  if (url.pathname !== "/api/config" && url.pathname !== "/api/config/credentials") return false;
  if (!configuration && request.method === "GET" && url.pathname === "/api/config") return false;
  const send = (status: number, body: unknown) => {
    response.writeHead(status, { "content-type": "application/json; charset=utf-8" });
    response.end(JSON.stringify(body));
  };
  try {
    if (url.search) throw new JobError(400, "Configuration endpoints do not accept query parameters");
    const method = url.pathname === "/api/config" ? ["GET", "PUT"] : ["PUT"];
    if (!method.includes(request.method ?? "")) {
      response.setHeader("Allow", method.join(", "));
      throw new JobError(405, "This endpoint does not accept that method");
    }
    if (!configuration) throw new JobError(503, "Configuration editing is unavailable");
    if (request.method === "GET") {
      send(200, await configuration.read());
      return true;
    }
    if (request.headers["content-type"]?.split(";")[0]?.trim() !== "application/json")
      throw new JobError(415, "Send a JSON request");
    const chunks: Buffer[] = [];
    let bytes = 0;
    for await (const chunk of request.iterator({ destroyOnReturn: false })) {
      bytes += Buffer.byteLength(chunk);
      if (bytes > 16384) throw new JobError(413, "Configuration request is too large");
      chunks.push(Buffer.from(chunk));
    }
    signal.throwIfAborted();
    let input: unknown;
    try {
      input = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    } catch {
      throw new JobError(400, "Send valid JSON settings");
    }
    const result = url.pathname.endsWith("/credentials")
      ? await configuration.credential(input)
      : await configuration.save(input);
    send(200, result);
  } catch (error) {
    if (signal.aborted || response.destroyed) return true;
    if (error instanceof JobError) send(error.status, { error: { message: error.message } });
    else if (error instanceof ZodError)
      send(400, { error: { message: "Invalid settings. Check the selected provider and field values." } });
    else
      send(500, {
        error: {
          message: "Settings could not be saved. Check that the settings files are valid and writable.",
        },
      });
  }
  return true;
}

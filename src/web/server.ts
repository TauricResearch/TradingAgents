// SPDX-License-Identifier: Apache-2.0
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { ZodError } from "zod";
import { VERSION } from "../contracts/product.js";
import { DataError } from "../data/errors.js";
import { dashboardAssets } from "./assets.js";
import { handleConfiguration } from "./config-http.js";
import type { DashboardConfiguration } from "./configuration.js";
import { handleJobs } from "./job-http.js";
import type { ResearchJobs } from "./jobs.js";
import type { DashboardService } from "./service.js";
import { handleSessions } from "./session-http.js";
import type { SavedSessions } from "./sessions.js";

const page = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TradingAgents | Market workspace</title><link rel="stylesheet" href="/assets/app.css"></head><body><div id="root"></div><script type="module" src="/assets/app.js"></script></body></html>`;

export async function startDashboard(
  service: DashboardService | (() => DashboardService),
  {
    port = 8000,
    host = "127.0.0.1",
    assets = dashboardAssets,
    jobs,
    sessions,
    configuration,
  }: {
    port?: number;
    host?: string;
    assets?: typeof dashboardAssets;
    jobs?: ResearchJobs;
    sessions?: SavedSessions;
    configuration?: DashboardConfiguration;
  } = {},
) {
  if (!["127.0.0.1", "localhost", "::1"].includes(host))
    throw new Error("The dashboard host must be a loopback address");
  if (!assets["/assets/app.js"]) throw new Error("Dashboard assets are missing. Run npm run build first.");
  const requests = new Set<AbortController>();
  let closing = false;
  let shutdown: Promise<void> | undefined;
  const server = createServer(async (request, response) => {
    response.setHeader("X-Content-Type-Options", "nosniff");
    response.setHeader("Cache-Control", "no-store");
    response.setHeader(
      "Content-Security-Policy",
      "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    );
    function send(status: number, body: unknown) {
      response.writeHead(status, { "content-type": "application/json; charset=utf-8" });
      response.end(JSON.stringify(body));
    }
    if (closing) {
      send(503, { error: { message: "The dashboard is shutting down" } });
      return;
    }
    const controller = new AbortController();
    requests.add(controller);
    const abort = () => {
      if (!response.writableEnded) controller.abort();
    };
    response.on("close", abort);
    try {
      const address = server.address() as AddressInfo;
      const url = new URL(request.url ?? "/", `http://${request.headers.host ?? "invalid"}`);
      if (
        !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname) ||
        Number(url.port || 80) !== address.port ||
        (request.headers.origin && request.headers.origin !== url.origin) ||
        request.headers["sec-fetch-site"] === "cross-site"
      ) {
        send(403, { error: { code: "forbidden", message: "Use the dashboard's local address" } });
        return;
      }
      if (await handleJobs(request, response, url, jobs, controller.signal)) return;
      if (await handleSessions(request, response, url, sessions, controller.signal)) return;
      if (await handleConfiguration(request, response, url, configuration, controller.signal)) return;
      const currentService = typeof service === "function" ? service() : service;
      if (request.method !== "GET") {
        response.setHeader("Allow", "GET");
        send(405, { error: { code: "method_not_allowed", message: "This endpoint accepts GET requests" } });
        return;
      }
      if (url.pathname === "/api/health") {
        send(200, { status: "ok", version: VERSION });
        return;
      }
      if (url.pathname === "/api/config") {
        send(200, currentService.config());
        return;
      }
      if (url.pathname === "/api/capabilities") {
        send(200, currentService.config().capabilities);
        return;
      }
      const handlers = {
        "/api/equities/snapshot": currentService.snapshot,
        "/api/equities/search": currentService.companies,
        "/api/equities/history": currentService.history,
        "/api/funds/search": currentService.fundSearch,
        "/api/funds/nav": currentService.fundNav,
        "/api/etfs": currentService.etfScreen,
        "/api/etfs/details": currentService.etfDetails,
        "/api/ipos": currentService.ipoList,
        "/api/ipos/details": currentService.ipoDetails,
        "/api/listings/status": currentService.listingStatus,
      };
      const handler = Object.hasOwn(handlers, url.pathname)
        ? handlers[url.pathname as keyof typeof handlers]
        : undefined;
      if (handler) {
        const values: Record<string, string> = {};
        for (const [key, value] of url.searchParams) {
          if (key in values) {
            send(400, { error: { code: "invalid", message: "Query parameters must appear once" } });
            return;
          }
          values[key] = value;
        }
        send(200, await handler(values, controller.signal));
        return;
      }
      if (url.pathname === "/") {
        response.writeHead(200, { "content-type": "text/html; charset=utf-8" });
        response.end(page);
        return;
      }
      if (url.pathname === "/favicon.ico") {
        response.writeHead(204);
        response.end();
        return;
      }
      const asset = assets[url.pathname];
      if (asset) {
        response.writeHead(200, { "content-type": asset.contentType });
        response.end(asset.body);
        return;
      }
      send(404, { error: { code: "not_found", message: "The requested resource was not found" } });
    } catch (error) {
      if (controller.signal.aborted || response.destroyed) return;
      if (error instanceof ZodError)
        send(400, {
          error: {
            code: "invalid",
            message: error.issues
              .map((issue) => `${issue.path.join(".") || "request"} ${issue.message}`)
              .join(". "),
          },
        });
      else if (error instanceof DataError && error.kind === "invalid")
        send(400, { error: { code: "invalid", message: error.message } });
      else send(500, { error: { code: "internal", message: "The request could not be completed" } });
    } finally {
      requests.delete(controller);
      response.off("close", abort);
    }
  });
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, host, () => {
      server.off("error", reject);
      resolve();
    });
  });
  const address = server.address() as AddressInfo;
  return {
    url: `http://${address.family === "IPv6" ? `[${address.address}]` : address.address}:${address.port}`,
    server,
    async close() {
      shutdown ??= (async () => {
        closing = true;
        const stopped = new Promise<void>((resolve, reject) =>
          server.close((error) => (error ? reject(error) : resolve())),
        );
        for (const controller of requests) controller.abort();
        await jobs?.close();
        await stopped;
      })();
      return shutdown;
    },
  };
}

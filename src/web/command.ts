// SPDX-License-Identifier: Apache-2.0

import { resolvePaths } from "../config/paths.js";
import { loadSettings } from "../config/settings.js";
import type { ResearchJobs } from "./jobs.js";
import { openResearchJobs } from "./research.js";
import { webText } from "./sanitize.js";
import { startDashboard } from "./server.js";
import { createDashboardService } from "./service.js";
import { savedSessions } from "./sessions.js";

export async function runDashboard(options: { host?: string; port?: string }): Promise<number> {
  const settings = await loadSettings();
  const paths = resolvePaths();
  const jobs: ResearchJobs | undefined = await openResearchJobs(settings, paths).catch(() => {
    console.log("Research job storage could not be opened.");
    return undefined;
  });
  let dashboard: Awaited<ReturnType<typeof startDashboard>>;
  try {
    dashboard = await startDashboard(createDashboardService(settings), {
      ...(jobs ? { jobs } : {}),
      sessions: savedSessions(paths.home, webText(settings)),
      ...(options.host ? { host: options.host } : {}),
      ...(options.port ? { port: Number(options.port) } : {}),
    });
  } catch (error) {
    await jobs?.close();
    throw error;
  }
  console.log(`TradingAgents dashboard ${dashboard.url}\nPress Ctrl+C to stop.`);
  await new Promise<void>((resolve, reject) => {
    const stop = () => {
      process.off("SIGINT", stop);
      process.off("SIGTERM", stop);
      void dashboard.close().then(resolve, reject);
    };
    process.once("SIGINT", stop);
    process.once("SIGTERM", stop);
  });
  return 0;
}

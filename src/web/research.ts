import { join } from "node:path";
import type { Paths } from "../config/paths.js";
import type { Settings } from "../config/settings.js";
import { VERSION } from "../contracts/index.js";
import { createEngine, modelReplayKey, resolveContextWindow } from "../engine/factory.js";
import { Session } from "../engine/session.js";
import { JobError, ResearchJobs } from "./jobs.js";
import { researchDate } from "./research-question.js";
import { webText } from "./sanitize.js";

export function openResearchJobs(
  settingsSource: Settings | (() => Settings),
  paths: Paths,
  sanitize?: (text: string) => string,
) {
  const getSettings = () => (typeof settingsSource === "function" ? settingsSource() : settingsSource);
  const clean = sanitize ?? ((text: string) => webText(getSettings())(text));
  return ResearchJobs.start(
    join(paths.home, "web-jobs"),
    async (id, signal, notice, request) => {
      const settings = getSettings();
      const model = settings.model;
      if (!model) throw new JobError(503, "Configure a model before starting research");
      const context = await resolveContextWindow(model, {
        chatgptAuthPath: paths.chatgptAuth,
        fetch: (input, init) =>
          fetch(input, {
            ...init,
            signal: init?.signal ? AbortSignal.any([init.signal, signal]) : signal,
          }),
      });
      signal.throwIfAborted();
      const today = researchDate(request.research);
      const build: Parameters<typeof Session.start>[1] = (init) =>
        createEngine({
          model,
          limits: settings.limits,
          version: VERSION,
          contextWindow: context.window,
          modelLimits: {
            ...(context.input ? { input: context.input } : {}),
            ...(context.output ? { output: context.output } : {}),
          },
          ...(settings.tauricKey ? { tauricKey: settings.tauricKey } : {}),
          ...(settings.nse ? { nse: settings.nse } : {}),
          ...(settings.bse ? { bse: settings.bse } : {}),
          dataDir: paths.home,
          chatgptAuthPath: paths.chatgptAuth,
          secrets: settings.keys,
          asks: false,
          ...(today ? { today } : {}),
          ...init,
        });
      if (context.notice) notice(context.notice);
      const session = id
        ? await Session.resume(paths.home, id, modelReplayKey(model), build, notice)
        : await Session.start(paths.home, build, notice);
      if (signal.aborted) {
        await session.close();
        signal.throwIfAborted();
      }
      return session;
    },
    clean,
  );
}

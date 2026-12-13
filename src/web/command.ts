// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0

import { setupHelp } from "../cli/startup.js";
import { loadSettings, type Paths } from "../config/index.js";
import { VERSION } from "../contracts/index.js";
import {
  type Catalog,
  chatgptAuth,
  createEngine,
  dataToolNames,
  defaultModel,
  type EngineBuilder,
  loadCatalog,
  modelReplayKey,
  modelsOf,
  resolveContextWindow,
  routeOf,
  Session,
} from "../engine/index.js";
import { createWebServer, type WebModel } from "./server.js";

export async function runWeb(paths: Paths): Promise<number> {
  const initial = await loadSettings(process.env, { paths });
  const signedIn = await chatgptAuth(paths.chatgptAuth)
    .canUsePlan()
    .catch(() => false);
  const usable = [...initial.connected, ...(signedIn ? (["chatgpt"] as const) : [])].filter(
    (provider, index, all) => all.indexOf(provider) === index,
  );
  const configuredRoute = initial.model ? routeOf(initial.model) : undefined;
  const named = initial.choice
    ? `${initial.choice.provider}/${initial.choice.model}`
    : configuredRoute
      ? `${configuredRoute.provider}/${configuredRoute.model}`
      : undefined;
  let initialModel = named;
  if (!initialModel) {
    const fallback = defaultModel(usable);
    if ("model" in fallback) initialModel = fallback.model;
    else if (fallback.choices[0]) {
      const firstChoice = defaultModel([fallback.choices[0]]);
      if ("model" in firstChoice) initialModel = firstChoice.model;
    }
  }
  if (!initialModel) throw new Error(setupHelp());

  let catalog: Catalog | undefined;
  try {
    catalog = await loadCatalog(
      { agents: paths.agents, skills: paths.skills, shared: paths.sharedSkills },
      dataToolNames(),
    );
  } catch {
    catalog = undefined;
  }
  const prepare = async (choice: string) => {
    const settings = await loadSettings(process.env, { paths, flags: { model: choice } });
    const model = settings.model;
    if (!model) throw new Error(settings.problems.join("\n") || `Model is not available: ${choice}`);
    if (model.provider === "chatgpt" && !signedIn)
      throw new Error("Sign in to your ChatGPT plan with `tradingagents login chatgpt` first.");
    const context = await resolveContextWindow(model, { chatgptAuthPath: paths.chatgptAuth });
    const build: EngineBuilder = (init) =>
      createEngine({
        model,
        limits: settings.limits,
        ...(settings.tauricKey ? { tauricKey: settings.tauricKey } : {}),
        version: VERSION,
        contextWindow: context.window,
        modelLimits: {
          ...(context.input ? { input: context.input } : {}),
          ...(context.output ? { output: context.output } : {}),
        },
        dataDir: paths.home,
        chatgptAuthPath: paths.chatgptAuth,
        secrets: settings.keys,
        asks: false,
        ...(catalog ? { catalog } : {}),
        ...init,
      });
    return { settings, model, build };
  };
  const first = await prepare(initialModel);
  for (const problem of first.settings.problems) console.warn(`TradingAgents: ${problem}`);
  const session = await Session.start(paths.home, first.build, (problem) =>
    console.warn(`TradingAgents: ${problem}`),
  );
  const models: WebModel[] = usable.flatMap((provider) =>
    modelsOf(provider).map((model) => ({
      id: `${provider}/${model.id}`,
      label: `${model.name} · ${provider}`,
    })),
  );
  if (!models.some((item) => item.id === initialModel))
    models.unshift({ id: initialModel, label: `${initialModel} · configured` });
  const agents = (catalog?.agents ?? []).map((agent) => agent.label ?? agent.name);
  const runtime = {
    session,
    model: initialModel,
    models,
    agents,
    async selectModel(choice: string) {
      const next = await prepare(choice);
      session.switchTo({
        build: next.build,
        route: routeOf(next.model),
        replayKey: modelReplayKey(next.model),
      });
    },
  };
  const server = createWebServer(runtime);
  const port = parsePort(process.env.PORT);
  try {
    await new Promise<void>((resolve, reject) => {
      server.once("error", reject);
      server.listen(port, "127.0.0.1", resolve);
    });
    const address = server.address();
    const actualPort = typeof address === "object" && address ? address.port : port;
    console.log(`TradingAgents web interface: http://127.0.0.1:${actualPort}`);
    console.log("This server is bound to loopback; press Ctrl+C to stop.");
    await new Promise<void>((resolve) => {
      const stop = () => server.close(() => resolve());
      process.once("SIGINT", stop);
      process.once("SIGTERM", stop);
      server.once("close", () => {
        process.off("SIGINT", stop);
        process.off("SIGTERM", stop);
        resolve();
      });
    });
    return 0;
  } finally {
    if (server.listening) await new Promise<void>((resolve) => server.close(() => resolve()));
    await session.close();
  }
}

function parsePort(value: string | undefined): number {
  if (value === undefined || value.trim() === "") return 3000;
  const port = Number(value);
  if (!Number.isInteger(port) || port < 1 || port > 65_535)
    throw new Error("PORT must be an integer between 1 and 65535.");
  return port;
}

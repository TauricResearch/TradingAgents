import { join } from "node:path";
import { z } from "zod";
import { CREDENTIAL_NAMES, credentialKey, readCredentials } from "../config/credentials.js";
import { ENV, KEY_VARS } from "../config/env.js";
import type { Paths } from "../config/paths.js";
import {
  checkEndpoint,
  loadSettings,
  readConfigFile,
  type Settings,
  saveCredential,
  saveModelConnection,
} from "../config/settings.js";
import { endpointOf, PROVIDER_IDS, type ProviderId, REASONING_LEVELS } from "../contracts/index.js";
import { type ModelSettingsView, modelConnection } from "../contracts/settings.js";
import { ChatGPTAuth } from "../models/chatgpt-auth.js";
import { modelsOf } from "../models/model-default.js";
import { ollamaURL } from "../models/ollama.js";
import { Lock } from "../store/index.js";
import { JobError } from "./jobs.js";
import { webText } from "./sanitize.js";
import { createDashboardService, type DashboardService } from "./service.js";

const credentialChange = z
  .object({
    name: z.enum(CREDENTIAL_NAMES),
    value: credentialKey,
    endpoint: z.string().trim().min(1).max(2048).optional(),
  })
  .strict()
  .refine(
    (value) => value.name === "model" || value.endpoint === undefined,
    "An endpoint applies only to a server API key",
  );

export class DashboardConfiguration {
  private dashboard: DashboardService;
  private pending: Promise<unknown> = Promise.resolve();
  private readonly secrets = new Set<string>();
  private constructor(
    private current: Settings,
    private readonly paths: Paths,
    private readonly env: NodeJS.ProcessEnv,
  ) {
    this.dashboard = createDashboardService(current);
    this.remember();
  }
  static async open(paths: Paths, env: NodeJS.ProcessEnv = process.env) {
    return new DashboardConfiguration(await loadSettings(env, { paths }), paths, env);
  }
  get settings() {
    return this.current;
  }
  get service() {
    return this.dashboard;
  }
  clean = (text: string) => webText({ ...this.current, keys: [...this.secrets] })(text);
  private remember() {
    for (const secret of this.current.keys) this.secrets.add(secret);
    if (this.current.bse?.token) this.secrets.add(this.current.bse.token);
  }
  private async reload() {
    this.current = await loadSettings(this.env, { paths: this.paths });
    this.dashboard = createDashboardService(this.current);
    this.remember();
  }
  private async view() {
    const problems: string[] = [];
    const file = await readConfigFile(this.paths.config, problems);
    const provider = this.current.choice?.provider ?? "openai-compatible";
    const server = file.providers?.["openai-compatible"];
    const model = this.current.model;
    const credentials = await readCredentials(this.paths.credentials, problems);
    const compatibleCredential = Boolean(
      credentialKey.safeParse(this.env[ENV.modelKey]).success ||
        (credentials.model && server?.baseURL && credentials.modelEndpoint === endpointOf(server.baseURL)) ||
        (model?.provider === "openai-compatible" && model.apiKey),
    );
    const signedIn = await new ChatGPTAuth({ path: this.paths.chatgptAuth }).canUsePlan().catch(() => false);
    const connectionFor = (id: ProviderId): ModelSettingsView["connection"] => ({
      provider: id,
      model: id === provider ? (this.current.choice?.model ?? "") : (modelsOf(id)[0]?.id ?? ""),
      contextWindow: file.providers?.[id]?.contextWindow ?? null,
      reasoning:
        id !== "openai-compatible" &&
        id === provider &&
        REASONING_LEVELS.includes(file.reasoning as (typeof REASONING_LEVELS)[number])
          ? (file.reasoning as (typeof REASONING_LEVELS)[number])
          : "provider-default",
      ...(id === "openai-compatible"
        ? {
            server: {
              baseURL:
                model?.provider === "openai-compatible"
                  ? endpointOf(model.baseURL)
                  : endpointOf(server?.baseURL ?? "http://127.0.0.1:11434/v1"),
              api: server?.api ?? "auto",
              thinking: server?.thinking ?? "none",
              numCtx: server?.numCtx ?? null,
              sampling: { thinking: server?.sampling?.thinking ?? {}, plain: server?.sampling?.plain ?? {} },
            },
          }
        : {}),
    });
    const editor: ModelSettingsView = {
      connection: connectionFor(provider),
      providers: PROVIDER_IDS.map((id) => ({
        id,
        models: modelsOf(id),
        connection: connectionFor(id),
        credentialConfigured:
          id === "chatgpt"
            ? signedIn
            : id === "openai-compatible"
              ? compatibleCredential
              : this.current.connected.includes(id),
      })),
      overrides: [ENV.model, ENV.baseURL, ENV.modelKey, ...Object.values(KEY_VARS).flat()].filter((name) =>
        Boolean(this.env[name]?.trim()),
      ),
      problems: [...new Set([...this.current.problems, ...problems])].map(this.clean),
    };
    return { ...this.dashboard.config(), editor };
  }
  read() {
    const operation = this.pending.then(async () => {
      await this.reload();
      return this.view();
    });
    this.pending = operation.catch(() => {});
    return operation;
  }
  private update(change: () => Promise<unknown>) {
    const operation = this.pending.then(async () => {
      const lock = await Lock.acquire(join(this.paths.home, "web-settings.lock"));
      if (!(lock instanceof Lock))
        throw new JobError(409, "Another settings update is in progress. Try again.");
      try {
        await change();
        await this.reload();
        return await this.view();
      } finally {
        await lock.release();
      }
    });
    this.pending = operation.catch(() => {});
    return operation;
  }
  save(input: unknown) {
    const connection = modelConnection.parse(input);
    if (connection.server) {
      const problem = checkEndpoint(connection.server.baseURL);
      if (problem) throw new JobError(400, problem);
      if (
        connection.server.thinking === "ollama" &&
        !ollamaURL(
          connection.server.baseURL,
          connection.server.api === "auto" ? undefined : connection.server.api,
        )
      )
        throw new JobError(400, "Select Native Ollama to use Ollama thinking on this endpoint");
    } else {
      const known = modelsOf(connection.provider).find((model) => model.id === connection.model);
      if (
        known &&
        connection.reasoning !== "provider-default" &&
        !known.reasoning.includes(connection.reasoning)
      )
        throw new JobError(400, "Choose a reasoning level offered by this model");
    }
    return this.update(() => saveModelConnection(connection, this.paths));
  }
  credential(input: unknown) {
    const change = credentialChange.parse(input);
    const problem = change.endpoint && checkEndpoint(change.endpoint);
    if (problem) throw new JobError(400, problem);
    this.secrets.add(change.value);
    return this.update(() =>
      saveCredential(change.name, change.value, this.paths, {
        env: this.env,
        ...(change.endpoint ? { endpoint: change.endpoint } : {}),
      }),
    );
  }
}

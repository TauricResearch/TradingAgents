import { useRef, useState } from "react";
import { type ProviderId, REASONING_LEVELS } from "../src/contracts/model.js";
import type { ModelConnection, ModelSettingsView } from "../src/contracts/settings.js";
import type { DashboardConfig } from "../src/contracts/web.js";

async function save(url: string, input: unknown): Promise<DashboardConfig> {
  const response = await fetch(url, {
    method: "PUT",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(input),
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.message ?? "Settings could not be saved");
  return body;
}

function CredentialForm({
  name,
  label,
  configured,
  endpoint,
  help,
  onSaved,
}: {
  name: string;
  label: string;
  configured: boolean;
  endpoint?: string;
  help?: string;
  onSaved: (config: DashboardConfig) => void;
}) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  return (
    <form
      className="credential-form"
      onSubmit={async (event) => {
        event.preventDefault();
        setBusy(true);
        setError("");
        setMessage("");
        try {
          const config = await save("/api/config/credentials", {
            name,
            value,
            ...(endpoint ? { endpoint } : {}),
          });
          setValue("");
          onSaved(config);
          setMessage(`${label} saved.`);
        } catch (failure) {
          setError(failure instanceof Error ? failure.message : "Credential could not be saved");
        } finally {
          setBusy(false);
        }
      }}
    >
      <label className="config-field">
        <span>{label}</span>
        <input
          type="password"
          aria-label={label}
          autoComplete="new-password"
          value={value}
          minLength={8}
          required
          placeholder={configured ? "Enter a replacement key" : "Enter API key"}
          onChange={(event) => {
            setValue(event.target.value);
            setMessage("");
          }}
        />
        <small>{configured ? "Configured" : "Not configured"}</small>
        {help && <small>{help}</small>}
      </label>
      <button type="submit" className="secondary-button" disabled={busy}>
        {busy ? "Saving…" : `Save ${label}`}
      </button>
      {message && <p role="status">{message}</p>}
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

function ConnectionForm({
  editor,
  onSaved,
}: {
  editor: ModelSettingsView;
  onSaved: (config: DashboardConfig) => void;
}) {
  const [connection, setConnection] = useState<ModelConnection>(editor.connection);
  const drafts = useRef(new Map<ProviderId, ModelConnection>());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const selected = editor.providers.find((provider) => provider.id === connection.provider);
  const knownModel = selected?.models.find((model) => model.id === connection.model);
  const levels = knownModel?.reasoning ?? REASONING_LEVELS;
  const server = connection.server;
  const updateServer = (change: Partial<NonNullable<ModelConnection["server"]>>) => {
    setConnection((current) =>
      current.server ? { ...current, server: { ...current.server, ...change } } : current,
    );
  };
  return (
    <>
      <form
        className="configuration-form"
        onSubmit={async (event) => {
          event.preventDefault();
          setBusy(true);
          setError("");
          setMessage("");
          try {
            const config = await save("/api/config", connection);
            if (config.editor) setConnection(config.editor.connection);
            onSaved(config);
            setMessage("Connection settings saved. New research jobs use the effective configuration.");
          } catch (failure) {
            setError(failure instanceof Error ? failure.message : "Settings could not be saved");
          } finally {
            setBusy(false);
          }
        }}
      >
        <fieldset disabled={busy}>
          <div className="settings-grid">
            <label className="config-field">
              <span>Provider</span>
              <select
                aria-label="Provider"
                value={connection.provider}
                onChange={(event) => {
                  const provider = event.target.value as ProviderId;
                  drafts.current.set(connection.provider, connection);
                  const next =
                    drafts.current.get(provider) ??
                    editor.providers.find((item) => item.id === provider)?.connection;
                  if (next) setConnection(next);
                  setMessage("");
                  setError("");
                }}
              >
                {editor.providers.map((provider) => (
                  <option key={provider.id} value={provider.id}>
                    {provider.id}
                  </option>
                ))}
              </select>
            </label>
            <label className="config-field">
              <span>Model</span>
              <input
                aria-label="Model"
                value={connection.model}
                list="provider-models"
                required
                maxLength={200}
                autoComplete="off"
                onChange={(event) =>
                  setConnection({ ...connection, model: event.target.value, reasoning: "provider-default" })
                }
              />
              <datalist id="provider-models">
                {selected?.models.map((model) => (
                  <option key={model.id} value={model.id}>
                    {model.name}
                  </option>
                ))}
              </datalist>
              <small>
                {connection.provider === "openai-compatible"
                  ? "Use the model name served by your endpoint."
                  : "Choose a catalog model or enter a model ID."}
              </small>
            </label>
            {server && (
              <label className="config-field">
                <span>Endpoint</span>
                <input
                  aria-label="Endpoint"
                  type="url"
                  required
                  value={server.baseURL}
                  onChange={(event) => updateServer({ baseURL: event.target.value })}
                />
              </label>
            )}
            <label className="config-field">
              <span>Configured context</span>
              <input
                aria-label="Configured context"
                type="number"
                min={4096}
                step={1}
                value={connection.contextWindow ?? ""}
                placeholder="Automatic"
                onChange={(event) =>
                  setConnection({
                    ...connection,
                    contextWindow: event.target.value === "" ? null : Number(event.target.value),
                  })
                }
              />
              <small>
                {knownModel?.context
                  ? `Catalog context ${knownModel.context.toLocaleString()} tokens. Leave blank for automatic.`
                  : "Tokens. Leave blank for automatic detection or the application default."}
              </small>
            </label>
            {server ? (
              <>
                <label className="config-field">
                  <span>API protocol</span>
                  <select
                    aria-label="API protocol"
                    value={server.api}
                    onChange={(event) =>
                      updateServer({
                        api: event.target.value as typeof server.api,
                        thinking:
                          event.target.value === "openai" && server.thinking === "ollama"
                            ? "none"
                            : server.thinking,
                      })
                    }
                  >
                    <option value="auto">Automatic</option>
                    <option value="openai">OpenAI chat completions</option>
                    <option value="ollama">Native Ollama</option>
                  </select>
                  <small>Choose Native Ollama for remote or Colab Ollama endpoints.</small>
                </label>
                <label className="config-field">
                  <span>Thinking mode</span>
                  <select
                    aria-label="Thinking mode"
                    value={server.thinking}
                    onChange={(event) =>
                      updateServer({ thinking: event.target.value as typeof server.thinking })
                    }
                  >
                    <option value="none">None</option>
                    <option value="chat-template">Chat template</option>
                    <option value="ollama" disabled={server.api === "openai"}>
                      Ollama thinking
                    </option>
                  </select>
                </label>
                <label className="config-field">
                  <span>Ollama context allocation</span>
                  <input
                    aria-label="Ollama context allocation"
                    type="number"
                    min={4096}
                    step={1}
                    value={server.numCtx ?? ""}
                    placeholder="Use configured context"
                    onChange={(event) =>
                      updateServer({ numCtx: event.target.value === "" ? null : Number(event.target.value) })
                    }
                  />
                  <small>Sent as num_ctx to Ollama. The request budget respects this allocation.</small>
                </label>
              </>
            ) : (
              <label className="config-field">
                <span>Reasoning level</span>
                <select
                  aria-label="Reasoning level"
                  value={connection.reasoning}
                  onChange={(event) =>
                    setConnection({
                      ...connection,
                      reasoning: event.target.value as ModelConnection["reasoning"],
                    })
                  }
                >
                  <option value="provider-default">Provider default</option>
                  {levels.map((level) => (
                    <option key={level} value={level}>
                      {level}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          {server && (
            <details className="sampling-settings">
              <summary>Sampling settings</summary>
              {(["thinking", "plain"] as const).map((mode) => (
                <fieldset key={mode}>
                  <legend>{mode === "thinking" ? "Research steps" : "Final answers and summaries"}</legend>
                  <div className="settings-grid">
                    {(
                      [
                        { field: "temperature", label: "Temperature", min: 0, max: 2, step: 0.05 },
                        { field: "topP", label: "Top P", min: 0.000001, max: 1, step: 0.01 },
                        { field: "topK", label: "Top K", min: 1, step: 1 },
                        { field: "presencePenalty", label: "Presence penalty", min: -2, max: 2, step: 0.05 },
                      ] as const
                    ).map((item) => (
                      <label className="config-field" key={item.field}>
                        <span>{item.label}</span>
                        <input
                          type="number"
                          min={item.min}
                          max={"max" in item ? item.max : undefined}
                          step={item.step}
                          aria-label={`${mode} ${item.label}`}
                          placeholder="Server default"
                          value={server.sampling[mode][item.field] ?? ""}
                          onChange={(event) => {
                            const values = { ...server.sampling[mode] };
                            if (event.target.value === "") delete values[item.field];
                            else values[item.field] = Number(event.target.value);
                            updateServer({ sampling: { ...server.sampling, [mode]: values } });
                          }}
                        />
                      </label>
                    ))}
                  </div>
                </fieldset>
              ))}
            </details>
          )}
          <div className="config-actions">
            <button type="submit" className="primary-button">
              {busy ? "Saving…" : "Save connection"}
            </button>
          </div>
        </fieldset>
        {message && (
          <p className="config-feedback" role="status">
            {message}
          </p>
        )}
        {error && (
          <p className="notice error" role="alert">
            {error}
          </p>
        )}
      </form>
      <div className="configuration-credentials">
        {connection.provider === "chatgpt" ? (
          <p className="notice">
            {selected?.credentialConfigured ? (
              "ChatGPT account signed in."
            ) : (
              <>
                Sign in from the terminal with <code>tradingagents login chatgpt</code>, then refresh
                configuration.
              </>
            )}
          </p>
        ) : (
          connection.provider !== "tauric" && (
            <CredentialForm
              key={connection.provider}
              name={connection.provider === "openai-compatible" ? "model" : connection.provider}
              label="Model API key"
              configured={selected?.credentialConfigured ?? false}
              help={
                server
                  ? "Optional for servers without API-key authentication."
                  : "Used to authenticate with the selected provider."
              }
              onSaved={onSaved}
              {...(server ? { endpoint: server.baseURL } : {})}
            />
          )
        )}
        <CredentialForm
          name="tauric"
          label="Tauric credential"
          help="Used for Tauric data and model access."
          configured={editor.providers.find((item) => item.id === "tauric")?.credentialConfigured ?? false}
          onSaved={onSaved}
        />
      </div>
    </>
  );
}

export function Configuration({
  config,
  onSaved,
}: {
  config: DashboardConfig | null;
  onSaved: (config: DashboardConfig) => void;
}) {
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  return (
    <div className="content">
      <div className="page-heading">
        <div>
          <h1>Configuration</h1>
          <p>Configure your model connection and data credentials.</p>
        </div>
        <button
          type="button"
          className="secondary-button"
          onClick={async () => {
            try {
              const response = await fetch("/api/config");
              if (!response.ok) throw new Error("Configuration could not be refreshed");
              onSaved(await response.json());
              setRevision((value) => value + 1);
              setError("");
            } catch (failure) {
              setError(failure instanceof Error ? failure.message : "Configuration unavailable");
            }
          }}
        >
          Refresh configuration
        </button>
      </div>
      {error && (
        <p className="notice error" role="alert">
          {error}
        </p>
      )}
      {config?.editor?.overrides.length ? (
        <p className="notice">
          Environment settings take precedence over saved values. Active overrides{" "}
          {config.editor.overrides.join(", ")}.
        </p>
      ) : null}
      {config?.editor?.problems.map((problem) => (
        <p className="notice" key={problem}>
          {problem}
        </p>
      ))}
      <section className="panel settings-panel">
        <div className="section-heading">
          <h2>Model connection</h2>
        </div>
        {config?.editor ? (
          <ConnectionForm key={revision} editor={config.editor} onSaved={onSaved} />
        ) : (
          <p className="notice">Loading configuration editor…</p>
        )}
      </section>
      <section className="panel">
        <div className="section-heading">
          <h2>Data capabilities</h2>
          <span className="secondary">Provider coverage varies by instrument</span>
        </div>
        <div className="capabilities">
          {config?.capabilities.map((capability) => (
            <div className="capability" key={capability.id}>
              <span>{capability.label}</span>
              <span className={capability.configured ? "available-text" : "secondary"}>
                {capability.configured ? "Configured" : "Not configured"}
              </span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

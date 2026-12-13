import { useEffect, useRef, useState } from "react";
import { sourceLine } from "../src/contracts/citations.js";
import { activeJob, type ResearchContext, type ResearchJob } from "../src/contracts/jobs.js";
import { parseInstrument } from "../src/data/instrument-key.js";
import { CompanySearch } from "./company-search.js";
import { SavedSessions } from "./saved-sessions.js";

const initialContext: ResearchContext = {
  instrument: "",
  market: "india",
  exchange: "XNSE",
  asset: "stock",
  focus: ["market", "news", "fundamentals"],
  detail: "standard",
};

async function read<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.message ?? "Research request failed");
  return body as T;
}
function mergeJobs(current: ResearchJob[], incoming: ResearchJob[]) {
  const merged = new Map(current.map((job) => [job.id, job]));
  for (const job of incoming) {
    const previous = merged.get(job.id);
    if (!previous || job.revision >= previous.revision) merged.set(job.id, job);
  }
  return [...merged.values()].sort((a, b) => b.created.localeCompare(a.created));
}
export function Research({ configured }: { configured: boolean }) {
  const [jobs, setJobs] = useState<ResearchJob[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [session, setSession] = useState<string | undefined>();
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [useContext, setUseContext] = useState(false);
  const [controls, setControls] = useState<ResearchContext>(initialContext);
  const submission = useRef<{
    question: string;
    session: string | undefined;
    context: string | undefined;
    key: string;
  } | null>(null);
  const job = jobs.find((item) => item.id === selected);
  const update = (next: ResearchJob) => setJobs((current) => mergeJobs(current, [next]));
  useEffect(() => {
    const controller = new AbortController();
    const load = () =>
      read<ResearchJob[]>("/api/jobs", { signal: controller.signal })
        .then((data) => {
          setJobs((current) => mergeJobs(current, data));
          setSelected((current) => current ?? data[0]?.id ?? null);
        })
        .catch((failure) => {
          if (!controller.signal.aborted) setError(failure.message);
        });
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, []);
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    const stream = new EventSource(`/api/jobs/${selected}/events`);
    let poll: ReturnType<typeof setInterval> | undefined;
    let finished = false;
    const accept = (next: ResearchJob) => {
      setJobs((current) => mergeJobs(current, [next]));
      if (!activeJob(next)) {
        finished = true;
        stream.close();
        clearInterval(poll);
      }
    };
    const refresh = () =>
      read<ResearchJob>(`/api/jobs/${selected}`, { signal: controller.signal })
        .then(accept)
        .catch((failure) => {
          if (!controller.signal.aborted) setError(failure.message);
        });
    stream.addEventListener("job", (event) => {
      try {
        accept(JSON.parse((event as MessageEvent).data));
      } catch {
        void refresh();
      }
    });
    stream.onerror = () => {
      if (!finished && !poll) poll = setInterval(() => void refresh(), 1500);
    };
    void refresh();
    return () => {
      controller.abort();
      stream.close();
      clearInterval(poll);
    };
  }, [selected]);
  async function submit() {
    const prompt = question.trim();
    if (!prompt || sending) return;
    if (useContext && !controls.focus.length) {
      setError("Choose at least one research focus");
      return;
    }
    setSending(true);
    setError("");
    const research = useContext ? controls : undefined;
    const context = JSON.stringify(research);
    if (
      submission.current?.question !== prompt ||
      submission.current.session !== session ||
      submission.current.context !== context
    )
      submission.current = { question: prompt, session, context, key: crypto.randomUUID() };
    try {
      const next = await read<ResearchJob>("/api/jobs", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          question: prompt,
          idempotencyKey: submission.current.key,
          ...(session ? { session } : {}),
          ...(research ? { research } : {}),
        }),
      });
      update(next);
      setSelected(next.id);
      setQuestion("");
      setSession(undefined);
      submission.current = null;
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not submit research");
    } finally {
      setSending(false);
    }
  }
  return (
    <div className="content research-content">
      <div className="page-heading">
        <div>
          <h1>Research</h1>
          <p>Ask a research question using the configured model and data providers.</p>
        </div>
      </div>
      <form
        className="panel research-form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <label htmlFor="research-question">Research question</label>
        <textarea
          id="research-question"
          required
          maxLength={12000}
          rows={4}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Research RELIANCE.NS using the latest available fundamentals and price history."
        />
        <label className="research-context-toggle">
          <input
            type="checkbox"
            checked={useContext}
            onChange={(event) => setUseContext(event.target.checked)}
          />
          Add asset and research preferences
        </label>
        {useContext && (
          <fieldset className="research-controls">
            <legend>Research context</legend>
            <label>
              Market
              <select
                aria-label="Research market"
                value={controls.market}
                onChange={(event) =>
                  setControls((current) => ({
                    ...current,
                    market: event.target.value as ResearchContext["market"],
                    ...(event.target.value === "global" && ["mutual_fund", "ipo"].includes(current.asset)
                      ? { asset: "stock", instrument: "" }
                      : {}),
                  }))
                }
              >
                <option value="india">India</option>
                <option value="global">Global</option>
              </select>
            </label>
            <label>
              Asset
              <select
                aria-label="Research asset"
                value={controls.asset}
                onChange={(event) =>
                  setControls((current) => ({
                    ...current,
                    asset: event.target.value as ResearchContext["asset"],
                    instrument: "",
                  }))
                }
              >
                <option value="stock">Stock</option>
                <option value="etf">ETF</option>
                {controls.market === "india" && (
                  <>
                    <option value="mutual_fund">Mutual fund</option>
                    <option value="ipo">IPO</option>
                  </>
                )}
              </select>
            </label>
            {["stock", "etf"].includes(controls.asset) ? (
              <>
                {controls.market === "india" && (
                  <label>
                    Exchange
                    <select
                      aria-label="Research exchange"
                      value={controls.exchange}
                      onChange={(event) =>
                        setControls((current) => ({
                          ...current,
                          exchange: event.target.value as ResearchContext["exchange"],
                          instrument: "",
                        }))
                      }
                    >
                      <option value="XNSE">NSE</option>
                      <option value="XBOM">BSE</option>
                    </select>
                  </label>
                )}
                <CompanySearch
                  value={controls.instrument}
                  market={controls.market}
                  exchange={controls.exchange}
                  onChange={(instrument) =>
                    setControls((current) => {
                      const mic = parseInstrument(instrument).id.split(":")[0];
                      return {
                        ...current,
                        instrument,
                        ...(mic === "XNSE" || mic === "XBOM" ? { exchange: mic } : {}),
                      };
                    })
                  }
                />
              </>
            ) : (
              <label>
                {controls.asset === "mutual_fund" ? "AMFI code or scheme name" : "Offering name"}
                <input
                  required
                  maxLength={80}
                  value={controls.instrument}
                  onChange={(event) =>
                    setControls((current) => ({ ...current, instrument: event.target.value }))
                  }
                />
              </label>
            )}
            <label>
              As-of date
              <input
                type="date"
                max={new Date().toISOString().slice(0, 10)}
                value={controls.date ?? ""}
                onChange={(event) =>
                  setControls((current) => {
                    const { date: _date, ...rest } = current;
                    return event.target.value ? { ...rest, date: event.target.value } : rest;
                  })
                }
              />
            </label>
            <label>
              Report detail
              <select
                aria-label="Report detail"
                value={controls.detail}
                onChange={(event) =>
                  setControls((current) => ({
                    ...current,
                    detail: event.target.value as ResearchContext["detail"],
                  }))
                }
              >
                <option value="brief">Brief</option>
                <option value="standard">Standard</option>
                <option value="detailed">Detailed</option>
              </select>
            </label>
            <fieldset className="research-focus">
              <legend>Research focus</legend>
              {(["market", "news", "fundamentals", "social"] as const).map((focus) => (
                <label key={focus}>
                  <input
                    type="checkbox"
                    checked={controls.focus.includes(focus)}
                    onChange={(event) =>
                      setControls((current) => ({
                        ...current,
                        focus: event.target.checked
                          ? [...current.focus, focus]
                          : current.focus.filter((value) => value !== focus),
                      }))
                    }
                  />
                  {focus === "market"
                    ? "Price / technicals"
                    : focus === "news"
                      ? "News"
                      : focus === "fundamentals"
                        ? "Fundamentals"
                        : "Sentiment"}
                </label>
              ))}
            </fieldset>
            <p className="secondary">
              Focus and detail guide the research request. Configured execution limits apply.
            </p>
          </fieldset>
        )}
        <div className="research-actions">
          <button type="submit" className="primary-button" disabled={sending || !configured}>
            {sending ? "Submitting…" : "Start research"}
          </button>
          {session && (
            <span>
              Continuing session {session.slice(0, 8)}{" "}
              <button type="button" onClick={() => setSession(undefined)}>
                Start a new session
              </button>
            </span>
          )}
          {!configured && <span>A model must be configured to start research.</span>}
        </div>
        <p className="secondary">
          Jobs run one at a time. You can leave this view and return to their progress.
        </p>
      </form>
      <SavedSessions
        onContinue={(id) => {
          setSession(id);
          setUseContext(false);
          document.getElementById("research-question")?.focus();
        }}
      />
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      <div className="research-layout">
        <section className="panel research-list">
          <h2>Runs</h2>
          {!jobs.length && <p>No research jobs yet.</p>}
          {jobs.map((item) => (
            <button
              type="button"
              key={item.id}
              className={selected === item.id ? "selected" : ""}
              aria-pressed={selected === item.id}
              onClick={() => setSelected(item.id)}
            >
              <strong>{item.request.question}</strong>
              <span>
                {item.status} · {new Date(item.created).toLocaleString()}
              </span>
            </button>
          ))}
        </section>
        {job && (
          <section className="panel research-result">
            <div className="section-heading">
              <h2>{job.status.replaceAll("_", " ")}</h2>
              {activeJob(job) && (
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() =>
                    void read<ResearchJob>(`/api/jobs/${job.id}/cancel`, { method: "POST" })
                      .then(update)
                      .catch((failure) => setError(failure.message))
                  }
                >
                  Cancel research
                </button>
              )}
            </div>
            <p>{job.request.question}</p>
            {job.request.research && (
              <p className="secondary">
                {job.request.research.asset.replaceAll("_", " ")} · {job.request.research.instrument}
                {job.request.research.date ? ` · As of ${job.request.research.date}` : ""}
              </p>
            )}
            {job.session && (
              <p className="secondary">
                Session {job.session} {job.turn ? `· ${job.turn}` : ""}
              </p>
            )}
            {!job.saved && <p className="notice">Job metadata could not be saved.</p>}
            {[...new Set(job.notices)].map((notice) => (
              <p className="notice" key={notice}>
                {notice}
              </p>
            ))}
            {job.error && (
              <p className="notice error" role="alert">
                {job.error}
              </p>
            )}
            <details open={activeJob(job)} className="research-progress">
              <summary>Progress</summary>
              <ol>
                {job.events.map((event) => (
                  <li key={event.sequence}>{event.text}</li>
                ))}
              </ol>
            </details>
            {job.answer && (
              <>
                <div className="research-answer">{job.answer}</div>
                {!activeJob(job) && !job.sources.length && (
                  <p className="notice">No source citations were recorded for this answer.</p>
                )}
                {!activeJob(job) && (
                  <div className="research-actions">
                    <a href={`/api/jobs/${job.id}/report`} target="_blank" rel="noreferrer">
                      Preview report
                    </a>
                    <a href={`/api/jobs/${job.id}/report?format=md&download=1`}>Download Markdown</a>
                    <a href={`/api/jobs/${job.id}/report?format=html&download=1`}>Download HTML</a>
                  </div>
                )}
              </>
            )}
            {job.sources.length > 0 && (
              <section>
                <h3>Sources</h3>
                <ul>
                  {job.sources.map((source) => (
                    <li key={source.id}>{sourceLine(source)}</li>
                  ))}
                </ul>
              </section>
            )}
            {job.session && !activeJob(job) && (
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setSession(job.session ?? undefined);
                  setUseContext(Boolean(job.request.research));
                  setControls(job.request.research ?? initialContext);
                  document.getElementById("research-question")?.focus();
                }}
              >
                Continue session
              </button>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
